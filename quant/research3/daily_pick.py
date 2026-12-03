"""第三轮每日选股（2026-12-03 起接入 quant-research3.yml 定时：交易日 16:50，兜底 18:20/22:20）：读前一交易日（含）收盘数据，按 out/final.json 里选定的方案
输出当日第 1 名与前 5 名到 quant/research3/latest.json。默认方案 = 留出期合格的单只方案中留出年化最高者（6多因子等权）；
可用 --family 指定任一族的最终方案。数据：research2 缓存 + 腾讯增量日线（在市主板）+ 重新拉取 F10 财报/分红。
执行规则见 REPORT.md「每日执行规则」。研究观察，不构成投资建议。"""
import argparse
import copy
import concurrent.futures as cf
import datetime as dt
import json
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
QD = os.path.dirname(HERE)
R2 = os.path.join(QD, "research2")
sys.path[:0] = [HERE, R2, QD]
import panel as PN  # noqa
import qdata as Q  # noqa
import factors as FX  # noqa
import engine3 as E  # noqa
import paper as PA  # noqa

SRC = os.path.join(R2, "cache")
DST = os.path.join(HERE, "cache_daily")
T0 = time.time()


def log(*a):
    print(f"[{time.time()-T0:5.0f}s]", *a, flush=True)


def frame(rows):
    cols = ["date", "open", "close", "high", "low", "vol", "turn", "amount"]
    df = pd.DataFrame(rows, columns=cols)
    for c in cols[1:]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["amount"] = df["amount"] * 1e4
    return df.drop_duplicates("date").sort_values("date")


def refresh(cutoff):
    """research2 缓存最后日期之后（回看 10 天重叠）的在市主板日线换成腾讯最新数据，写到 cache_daily。"""
    os.makedirs(DST, exist_ok=True)
    old = pd.read_parquet(os.path.join(SRC, "stocks.parquet"))
    old["date"] = pd.to_datetime(old["date"]).dt.strftime("%Y-%m-%d")
    since = (pd.Timestamp(old["date"].max()) - pd.Timedelta(days=10)).date()
    spot = Q.spot_tx()
    spot = spot[spot["code6"].str.startswith(("60", "000", "001", "002", "003"))]
    names = dict(zip(spot["code6"], spot["name"].astype(str)))

    def one(c):
        sym = Q.mkt(c) + c
        for i in range(3):
            try:
                raw = frame(Q._tx_rows(sym, since, cutoff, ""))
                if not len(raw):
                    return c, raw
                h = frame(Q._tx_rows(sym, since, cutoff, "hfq"))[["date", "close"]].rename(columns={"close": "hfq"})
                return c, raw.merge(h, on="date", how="left")
            except Exception:
                time.sleep(2 * (i + 1))
        return c, None

    res, fail = {}, 0
    with cf.ThreadPoolExecutor(16) as ex:
        for c, df in ex.map(one, sorted(names)):
            if df is None:
                fail += 1
            elif len(df):
                df.insert(1, "code", ("sh." if c.startswith("6") else "sz.") + c)
                res[c] = df
    new = pd.concat(res.values())
    new["date"] = pd.to_datetime(new["date"]).dt.strftime("%Y-%m-%d")
    old = old[~(old["code"].isin(set(new["code"])) & (old["date"] >= str(since)))]
    df = pd.concat([old, new], ignore_index=True).drop_duplicates(["code", "date"], keep="last")
    for f in ["open", "close", "high", "low", "vol", "turn"]:
        df[f] = df[f].astype("float32")
    df.to_parquet(os.path.join(DST, "stocks.parquet"))
    meta = pd.read_csv(os.path.join(SRC, "meta.csv"), dtype=str)
    meta["c6"] = meta["code"].str[-6:]
    add = [c for c in names if c not in set(meta["c6"])]
    meta = pd.concat([meta, pd.DataFrame({"code": [("sh." if c.startswith("6") else "sz.") + c for c in add], "c6": add, "status": "1"})],
                     ignore_index=True)
    meta["name"] = [names.get(c, n) for c, n in zip(meta["c6"], meta["name"])]
    meta.drop(columns="c6").to_csv(os.path.join(DST, "meta.csv"), index=False)
    idx = pd.read_parquet(os.path.join(SRC, "idx.parquet")).sort_index()
    upd = {"sh000300": frame(Q._tx_rows("sh000300", since, cutoff, "")).set_index("date")["close"].astype(float),
           "510300": frame(Q._tx_rows("sh510300", since, cutoff, "hfq")).set_index("date")["close"].astype(float)}
    up = pd.DataFrame(upd)
    up.index = pd.to_datetime(up.index)
    up.combine_first(idx).sort_index().to_parquet(os.path.join(DST, "idx.parquet"))
    log(f"增量日线 {len(res)} 只，失败 {fail}，自 {since}")
    return names


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default=None)
    ap.add_argument("--no-fund", action="store_true", help="不重拉财报（用缓存）")
    ap.add_argument("--force", action="store_true", help="当期数据已生成也重跑")
    a = ap.parse_args()
    fin = json.load(open(os.path.join(HERE, "out", "final.json")))
    fam = a.family
    if fam is None:
        q = fin.get("qualified_single") or []
        if not q:
            json.dump({"date": None, "note": "留出期没有合格的单只方案，未输出选股（研究观察，不构成投资建议）"},
                      open(os.path.join(HERE, "latest.json"), "w"), ensure_ascii=False, indent=1)
            log("无合格方案")
            return
        fam = max(q, key=lambda r: r["留出_ann"])["family"]   # 合格方案中留出期年化最高者（目前为 6多因子等权）
    spec = fin["final_specs"][fam]["spec"]
    name = fin["final_specs"][fam]["name"]
    now = dt.datetime.now()
    cal = Q.trade_calendar()
    today = now.date()
    cutoff = today if (Q.is_trade_day(today, cal) and now.hour * 60 + now.minute >= 15 * 60 + 30) else Q.prev_trade_day(today, cal)
    LP = os.path.join(HERE, "latest.json")
    prev_out = {}
    try:
        prev_out = json.load(open(LP))
    except Exception:
        pass
    # 兜底：GitHub 定时可能延迟/重复触发，该收盘日已生成就跳过（--force 不跳过）
    if not a.force and prev_out.get("data_date") == str(cutoff):
        log(f"{cutoff} 收盘数据已生成，跳过")
        return
    names = refresh(cutoff)
    if not a.no_fund:
        import fetch_fund
        fetch_fund.R2C = DST
        fetch_fund.main()
    PN.CACHE = DST
    P = PN.Panel()
    k = len(P.dates) - 1
    T = P.dates[k]
    U = P.universe() & (P.C >= 2)
    cur_st = pd.Series([("ST" in names.get(c[-6:], "")) | ("退" in names.get(c[-6:], "")) for c in P.cols], index=P.cols)
    U.iloc[k] = U.iloc[k] & ~cur_st
    F = FX.price_factors(P)
    F.update(FX.fundamentals(P))
    IND = FX.industry(P)
    SCORE = FX.build_score(spec, U, F, IND)
    sc = SCORE.iloc[k].dropna().sort_values(ascending=False)
    weak = bool(P.hs.iloc[k] < P.hs.rolling(120).mean().iloc[k])
    nxt = Q.next_trade_day(T.date(), cal)
    if spec["freq"] == "W":
        reb = nxt.isocalendar()[1] != T.date().isocalendar()[1]
    elif spec["freq"] == "M":
        reb = nxt.month != T.date().month
    else:
        reb = True
    meta = P.meta.set_index("code")["name"].to_dict()

    def card(i, c):
        close = float(P.C.iloc[k][c])
        return {"rank": i + 1, "name": meta.get(c, names.get(c[-6:], "")), "code": c[-6:], "close": round(close, 2),
                "buy_limit": round(close * E.BUY_LIMIT, 2), "score": round(float(sc[c]), 4),
                "industry": IND.get(c, ""), "affordable_100k_one_lot": bool(close * E.BUY_LIMIT * 100 <= 100000)}
    order = [c for c in sc.index if P.C.iloc[k][c] * E.BUY_LIMIT * 100 * 1.001 <= 100000]
    exit_n = None if spec["exit"] is None else max(1, int(spec["exit"] * len(sc)))
    out = {"date": str(T.date()), "next_trade_day": str(nxt), "family": fam, "scheme": name,
           "rebalance_tomorrow_decision": bool(reb), "market_weak_ma120": weak, "uses_ma120_filter": bool(spec.get("ma")),
           "pool_size": int(len(sc)), "hold_while_rank_within": exit_n,
           "top1": card(0, order[0]) if order else None, "top5": [card(i, c) for i, c in enumerate(order[:5])],
           "rule": "T 日收盘后看本文件；调仓日（或持仓空/上次未成交）次日买第1名，限价=T收盘×1.02，开盘即涨停不买；"
                   "持仓排名跌出阈值（见 hold_while_rank_within，空=跌出第1即换）则次日开盘卖出；开启大盘过滤时沪深300<MA120 次日清仓不买。",
           "disclaimer": "研究观察，不构成投资建议"}
    out.update(paper_step(P, SCORE, cal, meta, names, T, cutoff, out))
    json.dump(out, open(LP, "w"), ensure_ascii=False, indent=1, default=float)
    log("完成", out["data_date"], out["action"], out["target"], out["limit_price"], out["note"])


def paper_step(P, SCORE, cal, meta, names, T, cutoff, out):
    """更新纸面账户 state.json（逐日：用当日真实行情撮合前一日挂单→收盘计值→收盘决策），返回 latest.json 新字段。"""
    def name_of(c):
        return None if c is None else meta.get(c, names.get(c[-6:], ""))
    bk = PA.Book(P, SCORE, cal, name_of, Q.next_trade_day)
    st = PA.load()
    start = dt.date.fromisoformat(st["start"])
    d0 = Q.prev_trade_day(start, cal)                      # 首次决策日（开户前一交易日收盘）
    k = len(P.dates) - 1
    dpos = {d.date(): i for i, d in enumerate(P.dates)}
    preview = False
    hs = lambda i: round(float(P.hs.iloc[i]), 2)  # noqa
    if st["last_date"] is None:
        if T.date() < d0:
            preview = True                                   # 数据还没到开户前一日：只预览，不写账户
            st = copy.deepcopy(st)
            act, info = bk.decide(st, k)
            st["last_action"] = act
        else:
            k0 = max(i for d, i in dpos.items() if d <= d0)
            act, info = bk.decide(st, k0)
            st["last_date"] = str(P.dates[k0].date())
            st["last_action"] = act
            st["nav"].append({"date": st["last_date"], "nav": st["capital"], "hs300": hs(k0), "action": act,
                              "events": ["开户（纸面 10 万）"]})
    if not preview:
        last = dt.date.fromisoformat(st["last_date"])
        for i in range(len(P.dates)):
            if P.dates[i].date() <= last:
                continue
            ev = bk.execute(st, i)
            nav = bk.mark(st, i)
            act, info = bk.decide(st, i)
            st["last_date"] = str(P.dates[i].date())
            st["last_action"] = act
            st["nav"].append({"date": st["last_date"], "nav": nav, "hs300": hs(i), "action": act, "events": ev})
            log("纸面", st["last_date"], nav, act, ev)
        PA.save(st)
    pos, pend = st["pos"], st.get("pending") or {}
    act = st.get("last_action") or "wait"
    nav = st["nav"][-1]["nav"] if st["nav"] else st["capital"]
    nxt = Q.next_trade_day(T.date(), cal)
    if preview:
        nxt = start
    stale = T.date() < cutoff
    if stale:
        act = "wait"
    tgt = {"name": pend.get("buy_name"), "code": pend["buy"][-6:]} if pend.get("buy") else None
    reb = bk.is_rebalance(k)
    rk = bk.rank_of(k, pos["code"])[0] if pos else None
    thr = int(max(1, PA.EXIT_PCT * out["pool_size"]))
    if stale:
        note = f"行情只更新到 {T.date()}（应为 {cutoff}），本次不下新单，等下一次运行补上。"
    elif preview:
        note = (f"预览：{d0} 收盘数据尚未出，暂用 {T.date()} 收盘数据；账户 {start} 开户空仓，按规则开户日限价买第1名 "
                f"{tgt['name'] if tgt else '—'}（限价按 {T.date()} 收盘×1.02）。正式挂单以 {d0} 收盘后的定时运行为准，第1名与限价可能变。")
    elif act == "buy":
        note = f"空仓，{nxt} 限价 {pend['limit']} 元买入 {tgt['name']}（开盘涨停不买，未成交下一交易日按新第1名重下）。"
    elif act == "switch" and pend.get("carry"):
        note = f"上次卖出未成交顺延，{nxt} 继续开盘卖出 {pos['name']}，并限价 {pend.get('limit')} 元买入 {tgt['name'] if tgt else '—'}。"
    elif act == "switch":
        note = (f"月末检查：持仓 {pos['name']} 排名{'第 %d 名' % rk if rk else '已出池'}，跌出前5%（前 {thr} 名），"
                f"{nxt} 开盘卖出（跌停顺延），并限价 {pend.get('limit')} 元买入 {tgt['name'] if tgt else '—'}。")
    elif act == "hold":
        note = (f"继续持有 {pos['name']}（当前排名第 {rk if rk else '池外'} 名）；" +
                ("今天是月末检查日，仍在前5%，不换。" if reb else "非月末调仓日，不动。"))
    else:
        note = "没有买得起的候选，明天不下单。"
    return {"data_date": str(T.date()), "next_trade_date": str(nxt), "action": act,
            "holding": pos["name"] if pos else None, "holding_cost": pos["cost_per_share"] if pos else None,
            "holding_shares": pos["shares"] if pos else None, "holding_rank": rk,
            "target": tgt, "limit_price": pend.get("limit") if pend.get("buy") else None,
            "sell": pos["name"] if (pos and pend.get("sell")) else None,
            "is_rebalance_day": bool(reb), "nav": nav, "cash": round(st["cash"], 2),
            "account_start": st["start"], "preview": preview, "note": note}


if __name__ == "__main__":
    main()
