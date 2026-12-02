"""第三轮每日选股（不接定时工作流，等用户决定）：读前一交易日（含）收盘数据，按 out/final.json 里选定的方案
输出当日第 1 名与前 5 名到 quant/research3/latest.json。默认方案 = 留出期合格的单只方案中留出年化最高者（6多因子等权）；
可用 --family 指定任一族的最终方案。数据：research2 缓存 + 腾讯增量日线（在市主板）+ 重新拉取 F10 财报/分红。
执行规则见 REPORT.md「每日执行规则」。研究观察，不构成投资建议。"""
import argparse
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
    sc = FX.build_score(spec, U, F, IND).iloc[k].dropna().sort_values(ascending=False)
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
    json.dump(out, open(os.path.join(HERE, "latest.json"), "w"), ensure_ascii=False, indent=1)
    log("完成", out["date"], out["top1"])


if __name__ == "__main__":
    main()
