"""每日收盘后运行：结算上一份订单 → 记净值 → 用截至 T-1(=as_of) 收盘的数据出下一交易日信号。
用法：python quant/run_daily.py [--force] [--asof YYYY-MM-DD]"""
import argparse
import datetime as dt
import json
import math
import os
import sys
import time
from zoneinfo import ZoneInfo

import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import qdata as Q  # noqa
import strategies as S  # noqa
import broker as B  # noqa
try:
    import paper_new as PN  # noqa  新增纸面账户 TA-40 / TA-32（独立，失败不影响 TA-23/36）
except Exception as _e:  # noqa
    PN, PN_IMPORT_ERR = None, repr(_e)

ROOT = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
STATE_DIR = os.path.join(ROOT, "state")
SIG_DIR = os.path.join(ROOT, "signals")
if os.environ.get("QUANT_OUT"):
    STATE_DIR = os.path.join(os.environ["QUANT_OUT"], "state"); SIG_DIR = os.path.join(os.environ["QUANT_OUT"], "signals")
CAPS = {"TA-23": (0.80, 0.80), "TA-36": (0.85, 0.85)}   # 用户分级下的单票=总仓上限
MONTH_LIMIT = {"TA-23": 10, "TA-36": 8}
SCHOOL = {"TA-23": "资金流向派", "TA-36": "MACD / 趋势指标派"}
DISC = CFG["disclaimer"]


def jdump(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, default=str)


def load_state(aid):
    p = os.path.join(STATE_DIR, f"{aid}.json")
    if os.path.exists(p):
        return json.load(open(p, encoding="utf-8"))
    cap = CFG["initial_capital"][aid]
    return {"agent_id": aid, "initial_capital": cap, "cash": cap, "position": None, "pending": [],
            "nav_history": [], "trades": [], "violations": 0, "fuse": {}, "div_checks": [],
            "inflow_noup": 0, "hs300_base": None}


def r2(x, n=2):
    return None if x is None else round(float(x), n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--asof")
    a = ap.parse_args()
    t0 = time.time()
    now = dt.datetime.now(ZoneInfo("Asia/Shanghai"))
    today = now.date()
    cal = Q.trade_calendar()
    if a.asof:
        asof = dt.date.fromisoformat(a.asof)
    else:
        if Q.is_trade_day(today, cal) and now.hour * 60 + now.minute >= 15 * 60 + 30:
            asof = today
        else:
            asof = Q.prev_trade_day(today, cal)
        # 兜底：GitHub 定时任务可能延迟/重复触发，最近一个已收盘交易日的数据已生成就跳过（--force 不跳过）
        if not a.force:
            try:
                done = json.load(open(os.path.join(os.environ.get("QUANT_OUT", ROOT), "latest.json"))).get("data_as_of")
            except Exception:
                done = None
            if done == str(asof):
                print(f"{asof} 收盘数据已生成，跳过。")
                return
    decision = Q.next_trade_day(asof, cal)
    print(f"as_of(数据截至)={asof}  决策日={decision}  运行时间={now:%Y-%m-%d %H:%M} 北京", flush=True)

    # ---------------- 数据 ----------------
    spot = Q.spot_tx()
    spot = spot[spot["code6"].str.len() == 6]
    spot_by = spot.set_index("code6")
    main = spot[spot["code6"].map(Q.is_main_board)]
    main = main[~main["name"].astype(str).str.contains("ST|退")]
    main = main[main["amount_yuan"] >= CFG["min_amount_yuan"]]
    print(f"主板非ST且成交额≥1亿：{len(main)} 只", flush=True)
    etf_names = {c: n for c, n in CFG["etfs"]}
    states = {aid: load_state(aid) for aid in ("TA-23", "TA-36")}
    held = [s["position"]["code"] for s in states.values() if s["position"]]
    pend = [o["code"] for s in states.values() for o in s["pending"]]
    extra = set()
    if PN:
        try:
            extra = PN.extra_codes(STATE_DIR)
        except Exception as e:  # noqa
            print("[新账户] extra_codes 失败", e)
    codes = sorted(set(main["code6"]) | set(etf_names) | set(held) | set(pend) | extra)
    if os.environ.get("QUANT_LIMIT"):
        codes = codes[: int(os.environ["QUANT_LIMIT"])] + list(etf_names)
    start = asof - dt.timedelta(days=CFG["hist_days"])
    hist, failed = Q.kline_many(codes, start, asof, threads=CFG["threads"])
    # 不含 as_of 之后任何数据（总纲 §2.3）
    for c in list(hist):
        hist[c] = hist[c][hist[c]["date"] <= asof].reset_index(drop=True)
    names = {**{r.code6: r.name for r in spot.itertuples()}, **etf_names}
    universe = {}
    for c in codes:
        df = hist.get(c)
        if df is None or len(df) < 120:
            continue
        if df["date"].iloc[-1] != asof:      # 停牌/数据未更新
            continue
        if c in etf_names or c in set(main["code6"]):
            universe[c] = df
    print(f"标的池(上市≥120交易日、as_of 有成交)：{len(universe)} 只，日线失败 {len(failed)}，用时 {time.time()-t0:.0f}s", flush=True)
    idx = Q.index_kline("sh000300", asof - dt.timedelta(days=200), asof)
    idx = idx[idx["date"] <= asof].reset_index(drop=True)
    hs300 = float(idx["close"].iloc[-1])

    # ---------------- 结算 & 净值 ----------------
    def bar_of(code, d):
        df = hist.get(code)
        if df is None:
            return None, None
        m = df.index[df["date"] == d]
        if not len(m):
            return None, None
        i = m[0]
        prev = float(df["close"].iloc[i - 1]) if i > 0 else None
        return df.iloc[i].to_dict(), prev

    for aid, st in states.items():
        keep = []
        for o in st["pending"]:
            ed = dt.date.fromisoformat(o["exec_date"])
            if ed > asof:
                keep.append(o)
                continue
            bar, prev = bar_of(o["code"], ed)
            if bar is None:
                st["trades"].append({**o, "status": "unfilled", "note": "执行日无行情(停牌或数据缺失)"})
                continue
            px, why = B.fill_price(o, bar, prev or bar["open"])
            if px is None:
                st["trades"].append({**o, "status": "unfilled", "note": why})
                continue
            qty = o["qty"]
            pos = st["position"]
            if o["side"] == "buy":
                while qty > 0 and qty * px + B.fees("buy", qty * px, o["code"]) > st["cash"]:
                    qty -= B.LOT
                if qty <= 0:
                    st["trades"].append({**o, "status": "unfilled", "note": "现金不足"})
                    continue
                val = qty * px
                fee = B.fees("buy", val, o["code"])
                st["cash"] -= val + fee
                if pos and pos["code"] == o["code"]:
                    tot = pos["shares"] + qty
                    pos["cost"] = (pos["cost"] * pos["shares"] + val + fee) / tot
                    pos["shares"] = tot
                    pos["buy_date"] = str(ed)
                    pos["weight_stage"] = o["target_weight"]
                else:
                    st["position"] = {"code": o["code"], "name": o["name"], "shares": qty, "cost": (val + fee) / qty,
                                      "buy_date": str(ed), "entry_date": str(ed), "weight_stage": o["target_weight"],
                                      "breakout_level": o.get("breakout_level")}
            else:
                if not pos or pos["code"] != o["code"]:
                    continue
                qty = min(qty, pos["shares"])
                val = qty * px
                fee = B.fees("sell", val, o["code"])
                st["cash"] += val - fee
                pos["shares"] -= qty
                pos["weight_stage"] = o["target_weight"]
                if o.get("divergence"):
                    st["div_checks"].append({"date": str(ed), "price": px, "code": o["code"]})
                if pos["shares"] <= 0:
                    st["position"] = None
                    st["inflow_noup"] = 0
                    st["fuse"].pop("cap30", None)
            st["trades"].append({**o, "status": "filled", "fill_price": round(px, 4), "qty": qty, "fee": round(fee, 2)})
        st["pending"] = keep
        # 净值
        mv = 0.0
        if st["position"]:
            df = hist.get(st["position"]["code"])
            last = float(df["close"].iloc[-1]) if df is not None else st["position"]["cost"]
            st["position"]["last"] = last
            mv = last * st["position"]["shares"]
        nav = st["cash"] + mv
        if st["hs300_base"] is None:
            st["hs300_base"] = hs300
        st["nav_history"] = [x for x in st["nav_history"] if x["date"] != str(asof)]
        st["nav_history"].append({"date": str(asof), "nav": round(nav, 2), "nav_ratio": round(nav / st["initial_capital"], 6),
                                  "hs300": hs300, "hs300_ratio": round(hs300 / st["hs300_base"], 6)})
        st["_nav"], st["_mv"] = nav, mv

    # ---------------- 市场判断 ----------------
    idif, idea, ihist = S.macd(idx["close"])
    if idif.iloc[-1] > 0 and idea.iloc[-1] > 0:
        mv36 = {"regime": "up", "confidence": 0.6, "note": f"沪深300 DIF={idif.iloc[-1]:.1f}、DEA={idea.iloc[-1]:.1f} 均在零轴上方，多头格局"}
    elif idif.iloc[-1] < 0 and idea.iloc[-1] < 0:
        mv36 = {"regime": "down", "confidence": 0.6, "note": f"沪深300 DIF={idif.iloc[-1]:.1f}、DEA={idea.iloc[-1]:.1f} 均在零轴下方，只做减仓"}
    else:
        mv36 = {"regime": "range", "confidence": 0.4, "note": f"沪深300 DIF={idif.iloc[-1]:.1f}、DEA={idea.iloc[-1]:.1f} 跨零轴，方向未定"}
    mk_net1 = float(main["net1d_yuan"].sum())
    mk_net5 = float(main["net5d_yuan"].sum())
    ma20i = idx["close"].rolling(20).mean().iloc[-1]
    if mk_net5 > 0 and hs300 > ma20i:
        reg = "up"
    elif mk_net5 < 0 and hs300 < ma20i:
        reg = "down"
    else:
        reg = "range"
    mv23 = {"regime": reg, "confidence": 0.5,
            "note": f"主板(成交额≥1亿)主力净流入：T-1 {mk_net1/1e8:.0f}亿、5日 {mk_net5/1e8:.0f}亿；沪深300 {'站上' if hs300>ma20i else '跌破'}MA20"}

    # ---------------- 信号 ----------------
    out = {}
    lhb = None
    resonance_23, resonance_36 = set(), set()

    def month_trades(st):
        ym = str(decision)[:7]
        return sum(1 for t in st["trades"] if t.get("status") == "filled" and str(t["exec_date"])[:7] == ym)

    # TA-36
    st = states["TA-36"]
    veto36, notes36 = [], []
    nav = st["_nav"]
    fuse = st["fuse"]
    # 背离失败统计
    remain = []
    for chk in st["div_checks"]:
        df = hist.get(chk["code"])
        if df is None:
            remain.append(chk)
            continue
        after = df[df["date"] > dt.date.fromisoformat(chk["date"])]
        if len(after) >= 10:
            if float(after["close"].iloc[9]) > chk["price"]:
                fuse["div_fail_streak"] = fuse.get("div_fail_streak", 0) + 1
            else:
                fuse["div_fail_streak"] = 0
        else:
            remain.append(chk)
    st["div_checks"] = remain
    fuse["month_over"] = month_trades(st) > MONTH_LIMIT["TA-36"]
    if fuse.get("div_fail_streak", 0) >= 3:
        fuse["zero_only"] = True
    evs36 = {}
    for c, df in universe.items():
        if len(df) < 150:
            continue
        try:
            evs36[c] = S.ta36_eval(df)
        except Exception:
            continue
    cands36 = []
    for c, ev in evs36.items():
        w, why, v = S.ta36_target(ev, None, {})
        if w > 0:
            cands36.append((ev["rank_score"], c, w, why))
    cands36.sort(reverse=True)
    resonance_36 = {c for _, c, _, _ in cands36} | {c for c, ev in evs36.items() if ev["above_zero"] and ev["above_ma20"]}
    orders36, sig36 = [], {}
    pos = st["position"]
    if pos:
        ev = evs36.get(pos["code"]) or (S.ta36_eval(hist[pos["code"]]) if pos["code"] in hist else None)
        cur_w = st["_mv"] / nav if nav else 0
        tgt, why, v = S.ta36_target(ev, cur_w, fuse)
        veto36 += v
        sig36 = ev
        if why and (tgt < cur_w or abs(tgt - cur_w) > 0.02):
            orders36.append(("adj", pos["code"], tgt, why, ev))
    else:
        if mv36["regime"] == "down":
            notes36.append("大盘 DIF/DEA 在零轴下方（仅供参考，档案否决条件针对个股）")
        for score, c, w, why in cands36:
            ev = evs36[c]
            orders36.append(("open", c, w, why, ev))
            sig36 = ev
            break
        if not cands36:
            veto36.append("全池无『零轴上方二次金叉且站上MA20』的标的→空仓")
    out["TA-36"] = (orders36, sig36, veto36, cands36)

    # TA-23
    st = states["TA-23"]
    veto23 = []
    fuse23 = st["fuse"]
    fuse23["month_over"] = month_trades(st) > MONTH_LIMIT["TA-23"]
    pool = main[main["code6"].isin(universe.keys())].copy()
    pool["strength"] = pool["net5d_yuan"] / pool["float_mv_yuan"]
    pre = pool[(pool["net5d_yuan"] > 0) & (pool["strength"] > 0.005)].copy()
    pre["brk"] = pre["code6"].map(lambda c: bool(universe[c]["close"].iloc[-1] > universe[c]["high"].iloc[-21:-1].max()))
    pre = pre[pre["brk"]].sort_values("strength", ascending=False)
    print(f"TA-23 粗筛(5日主力净流入>0、强度>0.5%、突破20日高)：{len(pre)} 只", flush=True)

    def flows_for(c):
        f = Q.em_daily_flow(c)
        if f is not None and len(f):
            f = f[f["date"] <= asof]
            if len(f) and f["date"].iloc[-1] == asof:
                return f["main_net"].tolist()[-10:], False
        df = hist[c].tail(11).reset_index(drop=True)
        est = []
        for i in range(1, len(df)):
            pct = df["close"][i] / df["close"][i - 1] - 1
            est.append(1.0 if pct > 0 else (-1.0 if pct < 0 else 0.0))
        return est, True

    cands23, degraded_flow = [], False
    for r in pre.head(CFG["ta23_flow_candidates"]).itertuples():
        fl, est = flows_for(r.code6)
        degraded_flow |= est
        ev = S.ta23_eval(universe[r.code6], r.net5d_yuan, r.float_mv_yuan, fl)
        w, why, v = S.ta23_target(ev, None, False, {})
        if v:
            veto23 += [f"{r.code6}{r.name}：{x}" for x in v]
        if w > 0:
            cands23.append((ev["flow_strength"], r.code6, ev))
    resonance_23 = {c for _, c, _ in cands23}
    ind_rank, ind_src = None, None
    orders23, sig23 = [], {}
    pos = st["position"]

    def industry_top20(c):
        nonlocal ind_rank, ind_src
        if ind_rank is None:
            ind_rank, ind_src = Q.industry_flow_rank()
            if ind_rank is None:
                ind_rank = []
        if not ind_rank:
            return False, None
        ind = Q.em_industry_of(c)
        if not ind:
            return False, None
        top = ind_rank[: max(1, math.ceil(len(ind_rank) * 0.2))]
        return (ind in top), ind

    def dragon(c):
        nonlocal lhb
        if lhb is None:
            lhb = Q.lhb_today(asof)
            if lhb is None:
                lhb = pd.DataFrame()
        if lhb.empty or "代码" not in lhb.columns:
            return "龙虎榜数据缺失(跳过)"
        if c not in set(lhb["代码"].astype(str)):
            return "T-1 未上龙虎榜"
        sh = Q.lhb_inst_share(c, asof)
        Q.degrade("一日游游资席位识别：免费源无游资席位库，跳过")
        if sh is None:
            return "上榜，席位明细缺失"
        return f"上榜，机构专用买入占比{sh:.0%}" + ("→机构主导" if sh > 0.5 else "")

    if pos and pos["code"] in hist:
        c = pos["code"]
        srow = spot_by.loc[c] if c in spot_by.index else None
        fl, est = flows_for(c)
        degraded_flow |= est
        ev = S.ta23_eval(hist[c], float(srow["net5d_yuan"]) if srow is not None else 0.0,
                         float(srow["float_mv_yuan"]) if srow is not None else 0.0, fl)
        # 熔断：资金流入但价格不涨
        if ev["flow_today"] > 0 and ev["pct_today"] <= 0:
            st["inflow_noup"] = st.get("inflow_noup", 0) + 1
        else:
            st["inflow_noup"] = 0
        if st["inflow_noup"] >= 3:
            fuse23["cap30"] = True
        top, ind = industry_top20(c) if (st["_mv"] / st["_nav"]) < 0.6 - 1e-6 else (False, None)
        ev["dragon_tiger"] = dragon(c)
        cur_w = st["_mv"] / st["_nav"]
        tgt, why, v = S.ta23_target(ev, cur_w, top, fuse23, pos.get("breakout_level"))
        veto23 += v
        sig23 = ev
        if why and (tgt < cur_w or abs(tgt - cur_w) > 0.02):
            orders23.append(("adj", c, tgt, why, ev))
    else:
        for strength, c, ev in sorted(cands23, reverse=True):
            top, ind = industry_top20(c)
            ev["industry"] = ind
            ev["dragon_tiger"] = dragon(c)
            w, why, v = S.ta23_target(ev, None, top, fuse23)
            if w > 0:
                orders23.append(("open", c, w, why, ev))
                sig23 = ev
                break
        if not orders23:
            veto23.append("前{}名资金强度候选中无『连续3日主力净流入+强度>0.5%+突破20日高』同时成立的标的→空仓".format(CFG["ta23_flow_candidates"]))
    if degraded_flow:
        Q.degrade("TA-23 连续净流入天数为『涨跌幅估算』(原文降级方案)")
    out["TA-23"] = (orders23, sig23, veto23, cands23)

    # ---------------- 生成订单 JSON ----------------
    latest = {"date": str(decision), "data_as_of": str(asof), "generated_at": now.strftime("%Y-%m-%d %H:%M 北京"),
              "disclaimer": DISC, "strategies": {}, "resonance": [], "data_degraded": list(Q.DEGRADED),
              "interpretations": S.INTERPRETATIONS}
    for aid in ("TA-23", "TA-36"):
        st = states[aid]
        raw, sig, veto, cands = out[aid]
        nav = st["_nav"]
        orders = []
        for kind, c, tgt, why, ev in raw:
            last = float(hist[c]["close"].iloc[-1])
            tk = B.tick(c)
            cur_sh = st["position"]["shares"] if st["position"] and st["position"]["code"] == c else 0
            cur_w = cur_sh * last / nav if nav else 0
            if tgt > cur_w:
                lp = min(round(last * 1.02, tk), B.limit_up(last, c))
                qty = B.lots_for_value((tgt - cur_w) * nav, lp * (1 + B.slip(c)) * (1 + B.COMMISSION + B.TRANSFER))
                while qty > 0 and qty * lp * (1 + B.slip(c)) + B.fees("buy", qty * lp, c) > st["cash"]:
                    qty -= B.LOT
                if qty <= 0:
                    veto.append(f"{c}{names.get(c,'')}：资金不足一手→不下单")
                    continue
                inv = f"决策日开盘价>{lp}且盘中未回落到{lp}则不成交；" + (
                    "开盘后若跌破MA20({:.2f})需重新评估".format(ev.get("ma20", 0)))
                if aid == "TA-36":
                    inv = f"开盘价>{lp}且全天未触及则撤单；DIF跌破零轴即清仓；收盘跌破MA20({ev['ma20']:.2f})视为信号失效"
                else:
                    inv = f"开盘价>{lp}且全天未触及则撤单；资金强度转负且跌破MA20({ev['ma20']:.2f})即清仓；次日主力即流出视为脉冲失效"
                orders.append({"code": c, "name": names.get(c, ""), "side": "buy", "type": "limit", "price": lp,
                               "qty": qty, "target_weight": round(tgt, 4), "reason": why, "invalid_if": inv,
                               "breakout_level": ev.get("hi20_prev")})
            else:
                if tgt <= 0:
                    qty = cur_sh
                else:
                    qty = cur_sh - B.lots_for_value(tgt * nav, last)
                    qty = max(0, (qty // B.LOT) * B.LOT)
                if qty <= 0:
                    continue
                orders.append({"code": c, "name": names.get(c, ""), "side": "sell", "type": "market",
                               "price": round(last, tk), "qty": int(qty), "target_weight": round(max(tgt, 0), 4),
                               "reason": why, "invalid_if": "无（风控离场，开盘市价执行）",
                               "divergence": "背离" in (why or "")})
        valid, vlog, viol = B.validate(orders, set(universe), {st["position"]["code"]: st["position"]} if st["position"] else {},
                                       str(decision), CAPS[aid], nav, None)
        st["violations"] += viol
        veto = veto + vlog
        # 下单后持仓（按 as_of 收盘价估算）
        shares, code = 0, None
        if st["position"]:
            code, shares = st["position"]["code"], st["position"]["shares"]
        for o in valid:
            code = o["code"]
            shares = shares + o["qty"] if o["side"] == "buy" else shares - o["qty"]
        pos_after = []
        if code and shares > 0:
            last = float(hist[code]["close"].iloc[-1])
            w = round(shares * last / nav, 4)
            df = hist[code]
            stop = round(float(df["close"].rolling(20).mean().iloc[-1]), B.tick(code))
            pos_after.append({"code": code, "name": names.get(code, ""), "weight": w, "stop": stop, "shares": int(shares)})
        cash_w = round(1 - sum(p["weight"] for p in pos_after), 4)
        if aid == "TA-36":
            signal = {"dif": r2(sig.get("dif"), 4), "dea": r2(sig.get("dea"), 4), "hist": r2(sig.get("hist"), 4),
                      "divergence": "顶背离成立" if sig.get("top_divergence") else "无顶背离",
                      "above_zero": bool(sig.get("above_zero", False))}
        else:
            signal = {"net_inflow_5d": r2(sig.get("net_inflow_5d"), 0), "flow_strength": r2(sig.get("flow_strength"), 5),
                      "consecutive_days": int(sig.get("consecutive_days", 0)),
                      "dragon_tiger": sig.get("dragon_tiger", "未评估")}
        mview = mv23 if aid == "TA-23" else mv36
        deg = [d for d in Q.DEGRADED if (aid == "TA-23") or ("TA-23" not in d and "资金" not in d and "龙虎榜" not in d and "行业" not in d)]
        if valid:
            o = valid[0]
            one = f"{'买入' if o['side']=='buy' else '卖出'} {o['code']} {o['name']} {o['qty']}股，目标仓位{o['target_weight']:.0%}"
        else:
            one = f"不交易；{'持有 '+pos_after[0]['code']+' '+pos_after[0]['name'] if pos_after else '空仓'}"
        conf = 0.5 if valid else 0.4
        doc = {
            "date": str(decision), "agent_id": aid, "school": SCHOOL[aid], "market_view": mview, "signal": signal,
            "orders": [{k: v for k, v in o.items() if k not in ("breakout_level", "divergence")} for o in valid],
            "positions_after": [{"code": p["code"], "weight": p["weight"], "stop": p["stop"]} for p in pos_after],
            "cash_weight": cash_w, "data_degraded": bool(deg), "veto_log": veto,
            "self_check": {"data_date": str(asof), "no_future_data": True,
                           "within_universe": all(o["code"] in universe for o in valid if o["side"] == "buy"),
                           "lot_size_ok": all(o["qty"] % 100 == 0 or o["side"] == "sell" for o in valid)},
            "confidence": conf, "one_line": one, "disclaimer": DISC,
        }
        # 档案⑧盘前自检
        if aid == "TA-23":
            doc["precheck"] = {"多日数据而非单日": True, "资金强度除以流通市值": True, "未用北向实时数据": True}
        else:
            doc["precheck"] = {"EMA参数12/26/9": True, "背离设10%最小差距": True, "未在零轴下方开仓": True}
        jdump(doc, os.path.join(SIG_DIR, f"{decision}_{aid}.json"))
        # 挂单进入模拟盘
        st["pending"] = [{**o, "exec_date": str(decision), "agent_id": aid} for o in valid]
        nh = st["nav_history"][-1]
        latest["strategies"][aid] = {
            "school": SCHOOL[aid], "market_view": mview, "orders": doc["orders"],
            "positions": [{**p, "cost": r2(st["position"]["cost"], 3) if st["position"] and st["position"]["code"] == p["code"] else None} for p in pos_after],
            "position_now": st["position"], "cash": round(st["cash"], 2), "nav": nh["nav"],
            "cum_return": round(nh["nav_ratio"] - 1, 6), "hs300_cum_return": round(nh["hs300_ratio"] - 1, 6),
            "excess_vs_hs300": round(nh["nav_ratio"] - nh["hs300_ratio"], 6), "veto_log": veto,
            "data_degraded": deg, "violations": st["violations"],
            "candidates_top5": [c for _, c, *_ in (out[aid][3][:5])],
            "signal_file": f"quant/signals/{decision}_{aid}.json", "one_line": one,
        }
    h23 = {states["TA-23"]["position"]["code"]} if states["TA-23"]["position"] else set()
    h36 = {states["TA-36"]["position"]["code"]} if states["TA-36"]["position"] else set()
    both = (resonance_23 | h23) & (resonance_36 | h36)
    latest["resonance"] = [{"code": c, "name": names.get(c, "")} for c in sorted(both)]
    latest["resonance_rule"] = "TA-23 入场条件全部成立的候选(或持仓) ∩ TA-36 看多(DIF/DEA均在零轴上方且收盘站上MA20，或持仓)"
    # ---------------- 新增纸面账户 TA-40 / TA-32（独立运行，异常只记录不中断） ----------------
    try:
        if PN is None:
            raise RuntimeError(PN_IMPORT_ERR)
        latest["strategies"].update(PN.run(hist, names, set(main["code6"]), asof, decision, hs300, STATE_DIR, SIG_DIR, DISC, now))
    except Exception as e:  # noqa
        import traceback; traceback.print_exc()
        latest["new_accounts_error"] = f"{type(e).__name__}: {e}"
    # ---------------- AI漫剧股票异动（独立，异常只记录 error 字段，不影响订单） ----------------
    try:
        import manju as MJ  # noqa
        latest["manju_alerts"] = MJ.run(asof, spot, now)
    except Exception as e:  # noqa
        latest["manju_alerts"] = {"date": str(asof), "alerts": [], "error": f"{type(e).__name__}: {e}"}
    latest["runtime_seconds"] = round(time.time() - t0)
    for aid, st in states.items():
        for k in ("_nav", "_mv"):
            st.pop(k, None)
        jdump(st, os.path.join(STATE_DIR, f"{aid}.json"))
    jdump(latest, os.path.join(os.environ.get("QUANT_OUT", ROOT), "latest.json"))
    # 资金流快照（自建逐日主力净额历史，供以后不依赖东财）
    snap = main[["code6", "net1d_yuan", "net5d_yuan"]]
    os.makedirs(os.path.join(STATE_DIR, "flow"), exist_ok=True)  # noqa
    snap.to_csv(os.path.join(STATE_DIR, "flow", f"{asof}.csv"), index=False)
    print(json.dumps(latest, ensure_ascii=False, indent=1, default=str)[:6000])
    print(f"完成，用时 {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
