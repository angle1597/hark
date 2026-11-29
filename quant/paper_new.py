"""新增两个纸面账户（2026-11-30 起，各 10 万），挂在 run_daily.py 之后独立运行，不影响 TA-23/TA-36。
- TA-40 技术因子（5 只等权）：只在每月最后一个交易日收盘后出信号；持有排名前 5，持仓跌出前 20% 卖出；
  因子与市值中性化直接复用 quant/tournament/strats.py 的 ta40；股票池按 TOURNAMENT.md 接入说明收紧到上市≥250 交易日。
- TA-32 RRG 行业 ETF 轮动（用户口径：同时只持 1 只）：复用 strats.ta32，14 只行业 ETF 对 510300；每日收盘后出信号。
撮合/费用沿用 broker.py：买入限价 = min(收盘×1.02, 涨停价)，卖出开盘市价；结算规则与 run_daily 相同。"""
import datetime as dt
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "tournament"))
import broker as B  # noqa
import data as TD  # noqa  (tournament/data.py：ETF 名单)
import strats as TS  # noqa

START = dt.date(2026, 11, 30)          # 首个可执行(决策)日
CAPITAL = 100000
ACCTS = ("TA-40", "TA-32")
SCHOOL = {"TA-40": "技术因子派（反转+换手+波动，5只等权，月度）", "TA-32": "RRG 行业ETF轮动派（同时持1只）"}
MAXN = {"TA-40": 5, "TA-32": 1}
TA32_ETFS = ["510300"] + list(TD.SECTOR_ETFS)


def _load(state_dir, aid):
    p = os.path.join(state_dir, f"{aid}.json")
    if os.path.exists(p):
        return json.load(open(p, encoding="utf-8"))
    return None


def _new(aid):
    return {"agent_id": aid, "initial_capital": CAPITAL, "cash": CAPITAL, "positions": {}, "pending": [],
            "nav_history": [], "trades": [], "violations": 0, "hs300_base": None, "start_date": str(START)}


def extra_codes(state_dir):
    """需要额外拉日线的代码：TA-32 的 ETF + 新账户持仓/挂单。"""
    out = set(TA32_ETFS)
    for aid in ACCTS:
        st = _load(state_dir, aid)
        if st:
            out |= set(st["positions"]) | {o["code"] for o in st["pending"]}
    return out


class _Ctx40(TS.Ctx):
    def universe(s):
        def f():
            C = s.S(s.C)
            n = C.notna().cumsum()
            return (n >= 250) & (s.S(s.A) >= 1e8) & C.notna()
        return s.cache("U", f)


def _panel(hist, stocks, etfs, asof):
    dates = sorted({d for c in list(stocks) + list(etfs) if c in hist for d in hist[c]["date"] if d <= asof})
    P = {}
    cols = [c for c in list(stocks) + list(etfs) if c in hist]
    for f in ("open", "high", "low", "close", "vol", "turn", "amount"):
        P[f] = pd.DataFrame({c: hist[c].set_index("date")[f].astype(float) for c in cols}).reindex(dates)
    return {"P": P, "dates": dates, "stocks": [c for c in stocks if c in hist], "etfs": [c for c in etfs if c in hist],
            "idx": {}, "names": {}}


def _settle(st, hist, asof):
    def bar_of(code, d):
        df = hist.get(code)
        if df is None:
            return None, None
        m = df.index[df["date"] == d]
        if not len(m):
            return None, None
        i = m[0]
        return df.iloc[i].to_dict(), (float(df["close"].iloc[i - 1]) if i > 0 else None)

    keep = []
    pend = sorted(st["pending"], key=lambda o: o["side"] != "sell")   # 先卖后买
    for o in pend:
        ed = dt.date.fromisoformat(o["exec_date"])
        if ed > asof:
            keep.append(o); continue
        bar, prev = bar_of(o["code"], ed)
        px, why = (None, "执行日无行情(停牌或数据缺失)") if bar is None else B.fill_price(o, bar, prev or bar["open"])
        if px is None:
            st["trades"].append({**o, "status": "unfilled", "note": why})
            if o["side"] == "sell" and o["code"] in st["positions"]:
                st["positions"][o["code"]]["exit_pending"] = True    # 卖不掉，下一交易日继续卖
            continue
        qty = o["qty"]
        if o["side"] == "buy":
            while qty > 0 and qty * px + B.fees("buy", qty * px, o["code"]) > st["cash"]:
                qty -= B.LOT
            if qty <= 0:
                st["trades"].append({**o, "status": "unfilled", "note": "现金不足"}); continue
            val = qty * px; fee = B.fees("buy", val, o["code"])
            st["cash"] -= val + fee
            p = st["positions"].get(o["code"])
            if p:
                tot = p["shares"] + qty
                p["cost"] = (p["cost"] * p["shares"] + val + fee) / tot; p["shares"] = tot; p["buy_date"] = str(ed)
            else:
                st["positions"][o["code"]] = {"code": o["code"], "name": o["name"], "shares": qty,
                                              "cost": (val + fee) / qty, "buy_date": str(ed)}
        else:
            p = st["positions"].get(o["code"])
            if not p:
                continue
            qty = min(qty, p["shares"]); val = qty * px; fee = B.fees("sell", val, o["code"])
            st["cash"] += val - fee
            p["shares"] -= qty
            if p["shares"] <= 0:
                del st["positions"][o["code"]]
        st["trades"].append({**o, "status": "filled", "fill_price": round(px, 4), "qty": qty, "fee": round(fee, 2)})
    st["pending"] = keep


def _mark(st, hist, asof, hs300):
    mv = 0.0
    for c, p in st["positions"].items():
        df = hist.get(c)
        last = float(df["close"].iloc[-1]) if df is not None and len(df) else p.get("last", p["cost"])
        p["last"] = last
        mv += last * p["shares"]
    nav = st["cash"] + mv
    if st["hs300_base"] is None:
        st["hs300_base"] = hs300
    st["nav_history"] = [x for x in st["nav_history"] if x["date"] != str(asof)]
    st["nav_history"].append({"date": str(asof), "nav": round(nav, 2), "nav_ratio": round(nav / st["initial_capital"], 6),
                              "hs300": hs300, "hs300_ratio": round(hs300 / st["hs300_base"], 6)})
    return nav


def _buy_order(c, name, last, alloc, cash_avail, tgt, reason):
    tk = B.tick(c)
    lp = min(round(last * 1.02, tk), B.limit_up(last, c))
    unit = lp * (1 + B.slip(c)) * (1 + B.COMMISSION + B.TRANSFER)
    qty = B.lots_for_value(min(alloc, cash_avail), unit)
    while qty > 0 and qty * lp * (1 + B.slip(c)) + B.fees("buy", qty * lp, c) > cash_avail:
        qty -= B.LOT
    if qty <= 0:
        return None
    return {"code": c, "name": name, "side": "buy", "type": "limit", "price": lp, "qty": int(qty),
            "target_weight": round(tgt, 4), "reason": reason,
            "invalid_if": f"开盘价>{lp}且全天未触及则撤单"}


def _sell_order(c, p, last, reason):
    return {"code": c, "name": p["name"], "side": "sell", "type": "market", "price": round(last, B.tick(c)),
            "qty": int(p["shares"]), "target_weight": 0.0, "reason": reason, "invalid_if": "无（离场，开盘市价执行）"}


def _ta40(st, hist, names, stock_codes, asof, month_end, nav, veto):
    orders, cands = [], []
    held = st["positions"]
    # 上次未成交的卖单继续卖
    for c, p in held.items():
        if p.get("exit_pending"):
            df = hist.get(c)
            last = float(df["close"].iloc[-1]) if df is not None else p.get("last", p["cost"])
            orders.append(_sell_order(c, p, last, "上一交易日卖单未成交，继续清仓"))
    if not month_end:
        veto.append("非月末交易日：TA-40 只在每月最后一个交易日收盘后调仓")
        return orders, cands, {}
    x = _Ctx40(_panel(hist, sorted(set(stock_codes) | set(held)), [], asof))
    sc = TS.ta40(x)["score"]
    U = x.universe()
    row = sc.iloc[-1].where(U.iloc[-1]).dropna()
    n = len(row)
    if n < 50:
        veto.append(f"TA-40 有效截面仅 {n} 只(<50)，本月不调仓")
        return orders, cands, {}
    rk = row.rank(ascending=False)
    thr = 0.20 * n
    sig = {"universe_n": n, "exit_rank_threshold": round(thr, 1)}
    selling = {o["code"] for o in orders}
    for c, p in held.items():
        if c in selling:
            continue
        r = rk.get(c, np.nan)
        if not (np.isfinite(r) and r <= thr):
            df = hist.get(c)
            last = float(df["close"].iloc[-1]) if df is not None else p.get("last", p["cost"])
            why = f"月末排名{int(r)}/{n}，跌出前20%→清仓" if np.isfinite(r) else "月末不在股票池(成交额<1亿/停牌/上市<250日)→清仓"
            orders.append(_sell_order(c, p, last, why)); selling.add(c)
    top = rk[rk <= MAXN["TA-40"]].sort_values()
    cands = list(top.index)
    free = MAXN["TA-40"] - (len(held) - len(selling))
    cash_avail = st["cash"] + sum(held[o["code"]]["shares"] * held[o["code"]].get("last", 0) * (1 - B.slip(o["code"]) - 0.0011)
                                  for o in orders if o["side"] == "sell")
    for c in cands:
        if free <= 0:
            break
        if c in held:
            continue
        last = float(hist[c]["close"].iloc[-1])
        o = _buy_order(c, names.get(c, ""), last, nav / MAXN["TA-40"], cash_avail, 1 / MAXN["TA-40"],
                       f"月末技术因子(20日反转+低换手+低波动，市值中性)排名第{int(rk[c])}/{n}→等权买入20%")
        if o is None:
            veto.append(f"{names.get(c,'')}：资金不足一手→不下单"); continue
        orders.append(o); free -= 1
        cash_avail -= o["qty"] * o["price"] * 1.0015
    return orders, cands, sig


def _ta32(st, hist, asof, nav, veto):
    orders = []
    etfs = [c for c in TA32_ETFS if c in hist]
    if "510300" not in etfs:
        veto.append("510300 日线缺失，TA-32 本日不出信号")
        return orders, [], {}
    names = TD.ETFS
    x = TS.Ctx(_panel(hist, [], etfs, asof))
    out = TS.ta32(x)
    E_, X_, M_ = out["entry"].iloc[-1], out["exit"].iloc[-1], out["score"].iloc[-1]
    ok = lambda c: c in hist and len(hist[c]) and hist[c]["date"].iloc[-1] == asof  # noqa
    held = st["positions"]
    selling = set()
    for c, p in held.items():
        last = float(hist[c]["close"].iloc[-1]) if c in hist else p.get("last", p["cost"])
        if p.get("exit_pending"):
            orders.append(_sell_order(c, p, last, "上一交易日卖单未成交，继续清仓")); selling.add(c)
        elif bool(X_.get(c, False)):
            orders.append(_sell_order(c, p, last, "RRG 进入落后象限(RS<20日均值且RS动量<0)→清仓")); selling.add(c)
    cands = [c for c in M_.sort_values(ascending=False).index if bool(E_.get(c, False)) and ok(c)]
    sig = {"leading_entry": [names.get(c, c) for c in cands],
           "rs_momentum_5d": {names.get(c, c): round(float(M_[c]), 5) for c in M_.index if np.isfinite(M_[c])}}
    free = MAXN["TA-32"] - (len(held) - len(selling))
    if free > 0:
        if not cands:
            veto.append("今日无『由改善象限进入领先象限』的行业ETF→不开仓")
        else:
            c = cands[0]
            cash_avail = st["cash"] + sum(held[s]["shares"] * held[s].get("last", 0) * 0.998 for s in selling)
            last = float(hist[c]["close"].iloc[-1])
            o = _buy_order(c, names.get(c, ""), last, cash_avail, cash_avail, 1.0,
                           f"RRG 由改善象限进入领先象限、RS 5日动量{float(M_[c]):.2%}(候选中最高)→满仓")
            if o:
                orders.append(o)
            else:
                veto.append(f"{names.get(c,'')}：资金不足一手→不下单")
    return orders, cands, sig


def run(hist, names, stock_codes, asof, decision, hs300, state_dir, sig_dir, disclaimer, now):
    """返回 {aid: latest.json 条目}。决策日早于 START 时不建账户。"""
    res = {}
    if decision < START:
        return res
    month_end = decision.month != asof.month
    names = {**names, **TD.ETFS}
    for aid in ACCTS:
        st = _load(state_dir, aid) or _new(aid)
        veto = []
        _settle(st, hist, asof)
        nav = _mark(st, hist, asof, hs300)
        try:
            if aid == "TA-40":
                orders, cands, sig = _ta40(st, hist, names, stock_codes, asof, month_end, nav, veto)
            else:
                orders, cands, sig = _ta32(st, hist, asof, nav, veto)
        except Exception as e:  # noqa
            orders, cands, sig = [], [], {}
            veto.append(f"信号计算失败：{type(e).__name__}: {e}")
        # 下单后持仓估算（按 as_of 收盘价）
        sh = {c: p["shares"] for c, p in st["positions"].items()}
        for o in orders:
            sh[o["code"]] = sh.get(o["code"], 0) + (o["qty"] if o["side"] == "buy" else -o["qty"])
        pos_after = []
        for c, s in sh.items():
            if s <= 0:
                continue
            last = float(hist[c]["close"].iloc[-1]) if c in hist else st["positions"].get(c, {}).get("last", 0)
            p = st["positions"].get(c)
            pos_after.append({"code": c, "name": names.get(c, p["name"] if p else ""), "weight": round(s * last / nav, 4),
                              "shares": int(s), "cost": round(p["cost"], 3) if p else None})
        st["pending"] = [{**o, "exec_date": str(decision), "agent_id": aid} for o in orders]
        if orders:
            one = "；".join(f"{'买入' if o['side']=='buy' else '卖出'} {o['name']} {o['qty']}{'份' if B.is_etf(o['code']) else '股'}"
                           for o in orders)
        else:
            one = "不交易；" + ("持有 " + "、".join(p["name"] for p in pos_after) if pos_after else "空仓")
        nh = st["nav_history"][-1]
        mview = {"regime": "n/a", "confidence": 0.0,
                 "note": ("月末调仓日" if month_end else "非月末，仅持有") if aid == "TA-40" else "每日检查 RRG 象限"}
        doc = {"date": str(decision), "agent_id": aid, "school": SCHOOL[aid], "data_as_of": str(asof), "signal": sig,
               "orders": orders, "positions_after": pos_after, "cash_weight": round(1 - sum(p["weight"] for p in pos_after), 4),
               "veto_log": veto, "one_line": one, "disclaimer": disclaimer}
        os.makedirs(sig_dir, exist_ok=True)
        with open(os.path.join(sig_dir, f"{decision}_{aid}.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2, default=str)
        plist = [dict(p) for p in st["positions"].values()]
        res[aid] = {
            "school": SCHOOL[aid], "market_view": mview, "orders": orders, "positions": pos_after,
            "position_now": plist[0] if plist else None, "positions_now": plist,
            "cash": round(st["cash"], 2), "nav": nh["nav"], "cum_return": round(nh["nav_ratio"] - 1, 6),
            "hs300_cum_return": round(nh["hs300_ratio"] - 1, 6), "excess_vs_hs300": round(nh["nav_ratio"] - nh["hs300_ratio"], 6),
            "veto_log": veto, "data_degraded": [], "violations": st["violations"],
            "candidates_top5": list(cands[:5]), "candidates_top5_names": [names.get(c, "") for c in cands[:5]],
            "signal_file": f"quant/signals/{decision}_{aid}.json", "one_line": one, "paper_start": str(START),
        }
        with open(os.path.join(state_dir, f"{aid}.json"), "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=2, default=str)
    return res
