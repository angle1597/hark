"""回测 TA-23 / TA-36（单票、用户分级仓位、总纲 v1.1 撮合与费用）。
区间默认 2023-01-03 ~ 2026-11-27。决策只用 T-1 及以前数据，T 日按限价/市价规则撮合。
已知偏差（如实写进报告）：
- 幸存者偏差：股票池用当前在市的沪深主板股票，退市股不在内；ST 按当前名称剔除。
- TA-23：2023-2026 逐日主力净流入无免费历史（东财仅近100日），全程按档案降级『成交额与涨跌幅估算』：
  估算主力净额 = 成交额 × clip(涨跌幅/10%, -1, 1)；流通市值 = 成交额 ÷ 换手率；行业资金流排名、龙虎榜全程缺失跳过。
- 前复权价格撮合，分红视同再投入；一字涨停买入按未成交（无封单数据）。
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
import concurrent.futures as cf

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import qdata as Q  # noqa
import strategies as S  # noqa
import broker as B  # noqa

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "backtest")
ETFS = [c for c, _ in json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))["etfs"]]


def fetch_all(codes, start, end, threads=16):
    res = {}

    def job(c):
        for i in range(3):
            try:
                df = Q.kline_tx(c, start, end)
                return c, (df if len(df) else None)
            except Exception:
                time.sleep(2 * (i + 1))
        return c, None

    t0 = time.time()
    with cf.ThreadPoolExecutor(threads) as ex:
        for n, (c, df) in enumerate(ex.map(job, codes)):
            if df is not None and len(df) > 0:
                res[c] = df
            if n % 500 == 0:
                print(f"  {n}/{len(codes)} {time.time()-t0:.0f}s", flush=True)
    return res


def prep(df, is_etf):
    d = df.copy()
    c = d["close"]
    d["dif"], d["dea"], d["hist"] = S.macd(c)
    d["ma20"] = c.rolling(20).mean()
    d["hi20_prev"] = d["high"].shift(1).rolling(20).max()
    d["pct"] = c.pct_change()
    # TA-36 向量化入场条件
    ep = (d["dif"] <= 0).cumsum()
    gx = (d["dif"].shift(1) <= d["dea"].shift(1)) & (d["dif"] > d["dea"]) & (d["dif"] > 0) & (d["dea"] > 0)
    d["gx_n"] = gx.astype(int).groupby(ep).cumsum()
    d["second_cross"] = gx & (d["gx_n"] == 2)
    h = d["hist"]
    d["turn_expand3"] = (h.shift(3) <= 0) & (h.shift(2) > 0) & (h.shift(1) > h.shift(2)) & (h > h.shift(1))
    d["entry36"] = d["second_cross"] & (c > d["ma20"])
    d["rank36"] = d["dif"] / c
    # TA-23 降级估算
    if not is_etf:
        d["est_flow"] = d["amount"] * (d["pct"] / 0.10).clip(-1, 1)
        fmv = (d["amount"] / d["turn"].replace(0, np.nan))
        d["fmv"] = fmv.rolling(5, min_periods=1).median()
        d["net5"] = d["est_flow"].rolling(5).sum()
        d["strength"] = d["net5"] / d["fmv"]
        pos = (d["est_flow"] > 0).astype(int)
        d["consec"] = pos.groupby((pos == 0).cumsum()).cumsum()
        d["brk20"] = c > d["hi20_prev"]
        d["entry23"] = (d["consec"] >= 3) & (d["strength"] > 0.005) & d["brk20"]
        f, n5 = d["est_flow"], d["net5"]
        pul = pd.Series(False, index=d.index)
        for j in range(4):
            a_, b_ = f.shift(4 - j), f.shift(3 - j)
            pul |= (a_ > 0) & (a_ > n5) & (b_ < 0)
        d["pulse"] = pul
    d["n"] = np.arange(len(d))
    return d


class Acct:
    def __init__(s, aid, cap):
        s.aid, s.cash, s.cap0 = aid, cap, cap
        s.pos = None
        s.pending = []
        s.nav = []
        s.trades = []
        s.rounds = []
        s.fuse = {}
        s.div_checks = []
        s.inflow_noup = 0
        s.expo = []


def run(start, end, cap=100000, threads=16):
    t0 = time.time()
    os.makedirs(OUT, exist_ok=True)
    spot = Q.spot_tx()
    spot["code6"] = spot["code"].str[-6:]
    main = spot[spot["code6"].map(Q.is_main_board) & ~spot["name"].astype(str).str.contains("ST|退")]
    names = dict(zip(main["code6"], main["name"]))
    names.update({c: n for c, n in json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))["etfs"]})
    codes = sorted(main["code6"].tolist()) + ETFS
    if os.environ.get("BT_LIMIT"):
        codes = codes[: int(os.environ["BT_LIMIT"])] + ETFS
    fstart = start - dt.timedelta(days=420)
    raw = fetch_all(codes, fstart, end, threads)
    print(f"日线 {len(raw)}/{len(codes)} 只，用时 {time.time()-t0:.0f}s", flush=True)
    data = {c: prep(df, c in ETFS) for c, df in raw.items()}
    idx = {c: dict(zip(df["date"], range(len(df)))) for c, df in data.items()}
    # 每日最佳候选（向量化预计算）
    C36, C23 = {}, {}
    for c, df in data.items():
        ok = (df["n"] >= 149) & (df["amount"] >= 1e8)
        e = df[ok & df["entry36"]]
        for r in e.itertuples():
            if r.date not in C36 or r.rank36 > C36[r.date][0]:
                C36[r.date] = (r.rank36, c, {"turn_expand3": r.turn_expand3})
        if c in ETFS:
            continue
        e = df[(df["n"] >= 119) & (df["amount"] >= 1e8) & df["entry23"] & ~df["pulse"]]
        for r in e.itertuples():
            if r.date not in C23 or r.strength > C23[r.date][0]:
                C23[r.date] = (r.strength, c, {"hi20_prev": r.hi20_prev})
    print(f"预计算完成 {time.time()-t0:.0f}s", flush=True)
    hs = Q.index_kline("sh000300", fstart, end)
    days = [d for d in hs["date"] if start <= d <= end]
    hsmap = dict(zip(hs["date"], hs["close"]))
    accts = {"TA-23": Acct("TA-23", cap), "TA-36": Acct("TA-36", cap)}
    MONTH = {"TA-23": 10, "TA-36": 8}

    def row(c, d):
        i = idx[c].get(d)
        return None if i is None else data[c].iloc[i]

    def settle(a, d):
        keep = []
        for o in a.pending:
            r = row(o["code"], d)
            if r is None:
                a.trades.append({**o, "status": "unfilled", "note": "停牌"})
                continue
            i = idx[o["code"]][d]
            prev = float(data[o["code"]]["close"].iloc[i - 1]) if i > 0 else float(r["open"])
            px, why = B.fill_price(o, {"open": r["open"], "high": r["high"], "low": r["low"]}, prev)
            if px is None:
                a.trades.append({**o, "status": "unfilled", "note": why})
                continue
            qty = o["qty"]
            if o["side"] == "buy":
                while qty > 0 and qty * px + B.fees("buy", qty * px, o["code"]) > a.cash:
                    qty -= 100
                if qty <= 0:
                    continue
                v = qty * px
                f = B.fees("buy", v, o["code"])
                a.cash -= v + f
                if a.pos:
                    a.pos["cost_total"] += v + f
                    a.pos["shares"] += qty
                    a.pos["buy_date"] = d
                else:
                    a.pos = {"code": o["code"], "shares": qty, "cost_total": v + f, "buy_date": d, "entry": d,
                             "brk": o.get("brk"), "proceeds": 0.0}
            else:
                if not a.pos or a.pos["buy_date"] >= d:
                    continue  # T+1
                qty = min(qty, a.pos["shares"])
                v = qty * px
                f = B.fees("sell", v, o["code"])
                a.cash += v - f
                a.pos["shares"] -= qty
                a.pos["proceeds"] += v - f
                if o.get("div"):
                    a.div_checks.append((o["code"], d, px))
                if a.pos["shares"] <= 0:
                    pnl = a.pos["proceeds"] - a.pos["cost_total"]
                    a.rounds.append({"code": a.pos["code"], "entry": str(a.pos["entry"]), "exit": str(d),
                                     "pnl": round(pnl, 2), "ret": round(pnl / a.pos["cost_total"], 4)})
                    a.pos = None
                    a.inflow_noup = 0
                    a.fuse.pop("cap30", None)
            a.trades.append({"date": str(d), "code": o["code"], "side": o["side"], "qty": qty, "px": round(px, 4),
                             "reason": o["reason"], "status": "filled"})
        a.pending = keep

    def mtm(a, d):
        mv = 0.0
        if a.pos:
            r = row(a.pos["code"], d)
            if r is not None:
                a.pos["last"] = float(r["close"])
            mv = a.pos["shares"] * a.pos.get("last", a.pos["cost_total"] / max(a.pos["shares"], 1))
        return a.cash + mv, mv

    def make_orders(a, d_next, c, tgt, cur_w, nav, why, extra=None):
        last = float(data[c]["close"].iloc[idx[c][dprev]])
        if tgt > cur_w:
            lp = min(round(last * 1.02, B.tick(c)), B.limit_up(last, c))
            q = B.lots_for_value((tgt - cur_w) * nav, lp * (1 + B.slip(c)) * 1.0003)
            if q > 0:
                a.pending.append({"code": c, "side": "buy", "type": "limit", "price": lp, "qty": q, "reason": why,
                                  "target_weight": tgt, **(extra or {})})
        else:
            sh = a.pos["shares"]
            q = sh if tgt <= 0 else max(0, ((sh - B.lots_for_value(tgt * nav, last)) // 100) * 100)
            if q > 0:
                a.pending.append({"code": c, "side": "sell", "type": "market", "price": last, "qty": q, "reason": why,
                                  "target_weight": tgt, **(extra or {})})

    dprev = None
    for k, d in enumerate(days):
        # 1) 结算 T 日订单（订单生成于 T-1 收盘后）
        for a in accts.values():
            settle(a, d)
            nav, mv = mtm(a, d)
            a.nav.append((d, nav, hsmap.get(d)))
            a.expo.append(mv > 0)
        dprev = d
        if k == len(days) - 1:
            break
        d_next = days[k + 1]
        ym = str(d_next)[:7]
        # 2) 用截至 d 收盘的数据为 d_next 出信号
        for aid, a in accts.items():
            nav, mv = mtm(a, d)
            cur_w = mv / nav if nav else 0
            mcount = sum(1 for t in a.trades if t["status"] == "filled" and t["date"][:7] == ym)
            a.fuse["month_over"] = mcount > MONTH[aid]
            if a.fuse["month_over"] and a.fuse.get("cut_month") != ym and a.pos:
                pass
            if aid == "TA-36":
                rem = []
                for (c, sd, px) in a.div_checks:
                    i0 = idx[c].get(sd)
                    i = idx[c].get(d)
                    if i is not None and i0 is not None and i - i0 >= 10:
                        a.fuse["div_fail"] = a.fuse.get("div_fail", 0) + 1 if float(data[c]["close"].iloc[i0 + 10]) > px else 0
                    else:
                        rem.append((c, sd, px))
                a.div_checks = rem
                if a.fuse.get("div_fail", 0) >= 3:
                    a.fuse["zero_only"] = True
            if a.pos:
                c = a.pos["code"]
                i = idx[c].get(d)
                if i is None:
                    continue
                sl = data[c].iloc[: i + 1]
                if aid == "TA-36":
                    ev = S.ta36_eval(sl)
                    tgt, why, _ = S.ta36_target(ev, cur_w, a.fuse)
                    extra = {"div": "背离" in (why or "")}
                else:
                    if c in ETFS:
                        continue
                    r = sl.iloc[-1]
                    fl = sl["est_flow"].tail(10).tolist()
                    ev = S.ta23_eval(sl, float(r["net5"]), float(r["fmv"]), fl)
                    if ev["flow_today"] > 0 and ev["pct_today"] <= 0:
                        a.inflow_noup += 1
                    else:
                        a.inflow_noup = 0
                    if a.inflow_noup >= 3:
                        a.fuse["cap30"] = True
                    tgt, why, _ = S.ta23_target(ev, cur_w, False, a.fuse, a.pos.get("brk"))
                    extra = {}
                if a.fuse.get("month_over") and a.fuse.get("cut_month") == ym:
                    a.fuse["month_cut_done"] = True
                if why and (tgt < cur_w or abs(tgt - cur_w) > 0.02):  # 离场/减仓信号一律执行；加仓差<2%不动
                    if "强制降仓" in why:
                        a.fuse["cut_month"] = ym
                    make_orders(a, d_next, c, tgt, cur_w, nav, why, extra)
                a.fuse["month_cut_done"] = a.fuse.get("cut_month") == ym
            else:
                if a.fuse.get("month_over"):
                    continue
                best = None
                tb = C36 if aid == "TA-36" else C23
                if d in tb:
                    sc, c, r = tb[d]
                    best = (sc, c, r)
                if best:
                    sc, c, r = best
                    if aid == "TA-36":
                        w = 0.70 if bool(r["turn_expand3"]) else 0.50
                        why = "水上二次金叉+站上MA20"
                        make_orders(a, d_next, c, w, 0.0, nav, why)
                    else:
                        make_orders(a, d_next, c, 0.40, 0.0, nav, "连续3日估算净流入+强度>0.5%+突破20日高", {"brk": float(r["hi20_prev"])})
        if k % 50 == 0:
            print(f"  {d} " + " ".join(f"{aid}:{a.nav[-1][1]:.0f}" for aid, a in accts.items()), flush=True)

    # ---------------- 统计 ----------------
    res = {"period": f"{days[0]}~{days[-1]}", "initial_capital": cap, "universe_size": len(data),
           "runtime_seconds": round(time.time() - t0), "strategies": {}}
    hs0 = hsmap[days[0]]
    hs_ret = hsmap[days[-1]] / hs0 - 1
    yrs = len(days) / 244

    def stats(navs):
        v = np.array(navs, dtype=float)
        dd = (v / np.maximum.accumulate(v) - 1).min()
        tot = v[-1] / v[0] - 1
        ann = (v[-1] / v[0]) ** (1 / yrs) - 1
        r = np.diff(v) / v[:-1]
        sh = (r.mean() / r.std() * np.sqrt(244)) if r.std() > 0 else 0
        return tot, ann, dd, sh

    hst = stats([hsmap[d] for d in days])
    res["hs300"] = {"total_return": round(hst[0], 4), "annualized": round(hst[1], 4), "max_drawdown": round(hst[2], 4), "sharpe": round(hst[3], 2)}
    if "510300" in data:
        e = data["510300"]
        ev = [float(e["close"].iloc[idx["510300"][d]]) for d in days if d in idx["510300"]]
        b = stats(ev)
        res["BM-01_510300_buy_hold"] = {"total_return": round(b[0], 4), "annualized": round(b[1], 4), "max_drawdown": round(b[2], 4)}
    for aid, a in accts.items():
        tot, ann, dd, sh = stats([x[1] for x in a.nav])
        wins = [x for x in a.rounds if x["pnl"] > 0]
        fills = [t for t in a.trades if t["status"] == "filled"]
        res["strategies"][aid] = {
            "final_nav": round(a.nav[-1][1], 2), "total_return": round(tot, 4), "annualized": round(ann, 4),
            "max_drawdown": round(dd, 4), "sharpe": round(sh, 2), "round_trips": len(a.rounds),
            "win_rate": round(len(wins) / len(a.rounds), 4) if a.rounds else None,
            "avg_round_return": round(float(np.mean([x["ret"] for x in a.rounds])), 4) if a.rounds else None,
            "fills": len(fills), "unfilled": sum(1 for t in a.trades if t["status"] == "unfilled"),
            "excess_vs_hs300": round(tot - hs_ret, 4),
            "exposure_days_pct": round(sum(1 for x in a.expo if x) / max(len(a.expo), 1), 4),
        }
        pd.DataFrame(a.nav, columns=["date", "nav", "hs300"]).to_csv(os.path.join(OUT, f"nav_{aid}.csv"), index=False)
        pd.DataFrame(a.trades).to_csv(os.path.join(OUT, f"trades_{aid}.csv"), index=False)
        pd.DataFrame(a.rounds).to_csv(os.path.join(OUT, f"rounds_{aid}.csv"), index=False)
        # 年度
        nv = pd.DataFrame(a.nav, columns=["date", "nav", "hs300"])
        nv["y"] = [str(x)[:4] for x in nv["date"]]
        yr = {}
        for y, g in nv.groupby("y"):
            yr[y] = {"strategy": round(g["nav"].iloc[-1] / g["nav"].iloc[0] - 1, 4), "hs300": round(g["hs300"].iloc[-1] / g["hs300"].iloc[0] - 1, 4)}
        res["strategies"][aid]["by_year"] = yr
    res["caveats"] = [x.strip() for x in __doc__.split("已知偏差（如实写进报告）：")[1].strip().split("\n- ")]
    with open(os.path.join(OUT, "result.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2, default=str)
    print(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    for aid, a in accts.items():
        print(f"===== {aid} 成交明细")
        for t in a.trades:
            print(t)
        print(f"===== {aid} 回合")
        for r in a.rounds:
            print(r)
        print("期末持仓", a.pos)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2023-01-03")
    ap.add_argument("--end", default="2026-11-27")
    ap.add_argument("--capital", type=float, default=100000)
    a = ap.parse_args()
    run(dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end), a.capital)
