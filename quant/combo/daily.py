"""综合策略每日输出（交易日北京 16:40）：增量更新 research2 缓存 → 四派打分 → 综合第 1 名 → 纸面账户。
写 quant/combo/latest.json、quant/combo/state.json、quant/combo/history.csv。研究观察，不构成投资建议。
纸面账户（10 万，2026-12-02 起）规则与回测一致：单只；每周最后一个交易日检查，持仓综合排名跌出前 5% 才换；
大盘过滤开启时沪深300<MA120 次日清仓、不买；股价<2 元不买。T 日收盘决策，T+1：卖出按开盘价（市价），
买入按限价=T 日收盘×1.02（开盘≤限价按开盘、盘中触及按限价、否则不成交，下一交易日按新的第 1 名重下）。
费用按 quant/broker.py（选手手册 v1.1）。"""
import argparse
import concurrent.futures as cf
import datetime as dt
import json
import os
import shutil
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import scores as S  # noqa
import qdata as Q  # noqa
import broker as B  # noqa

CFG = json.load(open(os.path.join(HERE, "config.json")))
SRC = os.path.join(S.R2, "cache")
DST = os.path.join(HERE, "cache")
STATE = os.path.join(HERE, "state.json")
T0 = time.time()


def log(*a):
    print(f"[{time.time()-T0:5.0f}s]", *a, flush=True)


def main6(c):
    return c.startswith(("60", "000", "001", "002", "003"))


def frame(rows):
    cols = ["date", "open", "close", "high", "low", "vol", "turn", "amount"]
    df = pd.DataFrame(rows, columns=cols)
    for c in cols[1:]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["amount"] = df["amount"] * 1e4
    return df.drop_duplicates("date").sort_values("date")


def refresh(since, today):
    """把缓存里 since 之后的数据换成最新拉取的（在市主板 + 指数），写到 quant/combo/cache。"""
    os.makedirs(DST, exist_ok=True)
    spot = Q.spot_tx()
    spot = spot[spot["code6"].map(main6)]
    names = dict(zip(spot["code6"], spot["name"].astype(str)))
    s, e = dt.date.fromisoformat(since), today

    def one(c):
        sym = Q.mkt(c) + c
        for i in range(3):
            try:
                raw = frame(Q._tx_rows(sym, s, e, ""))
                if not len(raw):
                    return c, raw
                h = frame(Q._tx_rows(sym, s, e, "hfq"))[["date", "close"]].rename(columns={"close": "hfq"})
                return c, raw.merge(h, on="date", how="left")
            except Exception:
                time.sleep(2 * (i + 1))
        return c, None

    res, fail = {}, []
    with cf.ThreadPoolExecutor(16) as ex:
        for n, (c, df) in enumerate(ex.map(one, sorted(names))):
            if df is None:
                fail.append(c)
            elif len(df):
                df.insert(1, "code", ("sh." if c.startswith("6") else "sz.") + c)
                res[c] = df
            if n % 500 == 0:
                log(f"  增量日线 {n}/{len(names)}")
    log(f"增量：{len(res)} 只，失败 {len(fail)}")
    old = pd.read_parquet(os.path.join(SRC, "stocks.parquet"))
    old["date"] = pd.to_datetime(old["date"]).dt.strftime("%Y-%m-%d")
    new = pd.concat(res.values())
    new["date"] = pd.to_datetime(new["date"]).dt.strftime("%Y-%m-%d")
    got = set(new["code"])
    old = old[~(old["code"].isin(got) & (old["date"] >= since))]
    df = pd.concat([old, new], ignore_index=True)
    nd = int(df.duplicated(["code", "date"]).sum())
    if nd:
        log(f"去重 {nd} 行（同一代码同一日期，保留最新拉取）")
    df = df.drop_duplicates(["code", "date"], keep="last")
    for f in ["open", "close", "high", "low", "vol", "turn"]:
        df[f] = df[f].astype("float32")
    df.to_parquet(os.path.join(DST, "stocks.parquet"))
    meta = pd.read_csv(os.path.join(SRC, "meta.csv"), dtype=str)
    meta["c6"] = meta["code"].str[-6:]
    add = [c for c in names if c not in set(meta["c6"])]
    meta = pd.concat([meta, pd.DataFrame({"code": [("sh." if c.startswith("6") else "sz.") + c for c in add], "c6": add,
                                          "status": "1"})], ignore_index=True)
    meta["name"] = [names.get(c, n) for c, n in zip(meta["c6"], meta["name"])]
    meta.drop(columns="c6").to_csv(os.path.join(DST, "meta.csv"), index=False)
    idx = pd.read_parquet(os.path.join(SRC, "idx.parquet")).sort_index()
    upd = {}
    for sym in ["sh000300"] + list(S.SECTOR_IDX):
        try:
            d = frame(Q._tx_rows(sym, s, e, ""))
            upd[sym] = d.set_index("date")["close"].astype(float)
        except Exception as x:  # noqa
            log("指数失败", sym, x)
    d = frame(Q._tx_rows("sh510300", s, e, "hfq"))
    upd["510300"] = d.set_index("date")["close"].astype(float)
    up = pd.DataFrame(upd)
    up.index = pd.to_datetime(up.index)
    idx = up.combine_first(idx).sort_index()
    idx.to_parquet(os.path.join(DST, "idx.parquet"))
    return names, len(fail)


def load_state():
    if os.path.exists(STATE):
        return json.load(open(STATE))
    return {"start": CFG["paper_start"], "capital": 100000.0, "cash": 100000.0, "pos": None, "pending": [],
            "nav": [], "trades": [], "retry_buy": False}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    now = dt.datetime.now()
    today = now.date()
    cal = Q.trade_calendar()
    # 数据截至：交易日 15:30 后取当日，否则取上一交易日（避免延迟触发时混入盘中半根K线）
    if Q.is_trade_day(today, cal) and now.hour * 60 + now.minute >= 15 * 60 + 30:
        cutoff = today
    else:
        cutoff = Q.prev_trade_day(today, cal)
    # 兜底：GitHub 定时任务可能延迟/重复触发，该交易日已生成就跳过（--force 不跳过）
    if not a.force:
        try:
            done = json.load(open(os.path.join(HERE, "latest.json"))).get("date")
        except Exception:
            done = None
        if done == str(cutoff):
            log(f"{cutoff} 已生成，跳过")
            return
    names, nfail = refresh(CFG["refresh_since"], cutoff)
    S.PN.CACHE = DST
    P = S.PN.Panel()
    T = P.dates[-1]
    k = len(P.dates) - 1
    log("面板", P.C.shape, "最后交易日", T.date())
    U = P.universe()
    # 实盘：ST 直接用当前简称（历史推断只用于回测）
    cur_st = pd.Series([("ST" in names.get(c[-6:], "")) for c in P.cols], index=P.cols)
    U.iloc[k] = U.iloc[k] & ~cur_st
    P._u = U
    rows = np.array([k])
    raw = {"TA-23": S.score_ta23(P), "TA-36": S.score_ta36(P), "TA-40": S.score_ta40(P, rows)}
    samp = P.rebal_mask("W").copy()
    samp[k] = True
    si, sj, X, lab, labr = S.lgb_features(P, samp)
    m = S.lgb_train_year(P, si, X, labr, T.year, log)
    L = np.full(P.C.shape, np.nan, dtype="float32")
    te = si == k
    L[si[te], sj[te]] = m.predict(X[te], num_iteration=m.best_iteration)
    raw["LGB"] = pd.DataFrame(L, index=P.dates, columns=P.cols)
    del X
    ranks = {s: S.pct_rank(v, U, rows) for s, v in raw.items()}
    comb = S.combine(ranks, CFG["combine"])
    sc = comb.iloc[k]
    if CFG["min_price"]:
        sc = sc.where(P.C.iloc[k] >= CFG["min_price"])
    hs = P.hs
    ma120 = float(hs.rolling(120).mean().iloc[k])
    weak = bool(CFG["market_filter"] and hs.iloc[k] < ma120)
    order = sc.dropna().sort_values(ascending=False)
    n = len(order)
    afford = [c for c in order.index if P.C.iloc[k][c] * 100 * 1.002 <= 100000]
    meta = P.meta.set_index("code")["name"].to_dict()

    def card(c):
        close = float(P.C.iloc[k][c])
        return {"name": meta.get(c, names.get(c[-6:], "")), "code": c[-6:], "close": round(close, 2),
                "limit_price": round(close * 1.02, 2), "combined_score": round(float(sc[c]), 4),
                "combined_rank": int(list(order.index).index(c)) + 1,
                "components": {s: {"school": S.SCHOOL_CN[s], "pct_rank": None if not np.isfinite(ranks[s].iloc[k][c]) else round(float(ranks[s].iloc[k][c]), 4),
                                   "raw": None if not np.isfinite(raw[s].iloc[k][c]) else round(float(raw[s].iloc[k][c]), 5)} for s in S.SCHOOLS}}
    top = afford[0] if afford else None

    # ---------------- 纸面账户 ----------------
    st = load_state()
    start = dt.date.fromisoformat(st["start"])
    nxt = Q.next_trade_day(T.date(), cal)
    week_end = nxt.isocalendar()[1] != T.date().isocalendar()[1]
    fills = []
    if T.date() >= start:
        Tstr = str(T.date())
        for o in st["pending"]:
            if o["date_exec"] > Tstr:
                continue
            c = o["code"]
            bar = {"open": float(P.O.iloc[k][c]), "high": float(P.H.iloc[k][c]), "low": float(P.L.iloc[k][c])}
            prev = float(P.C.iloc[k - 1][c])
            if not np.isfinite(bar["open"]):
                fills.append({**o, "status": "停牌未成交"}); continue
            px, why = B.fill_price({"code": c[-6:], "side": o["side"], "type": o["type"], "price": o.get("limit_price")}, bar, prev)
            if px is None:
                fills.append({**o, "status": why})
                if o["side"] == "buy":
                    st["retry_buy"] = True
                continue
            if o["side"] == "sell" and st["pos"]:
                p = st["pos"]
                v = p["shares"] * px
                f = B.fees("sell", v, c[-6:])
                st["cash"] += v - f
                st["trades"].append({"date": Tstr, "side": "sell", "name": p["name"], "shares": p["shares"], "price": round(px, 3),
                                     "fee": round(f, 2), "ret": round((v - f) / p["cost"] - 1, 4)})
                st["pos"] = None
                fills.append({**o, "status": "成交", "price": round(px, 3)})
            elif o["side"] == "buy" and not st["pos"]:
                sh = B.lots_for_value(st["cash"] / 1.0004, px)
                while sh > 0 and sh * px + B.fees("buy", sh * px, c[-6:]) > st["cash"]:
                    sh -= 100
                if sh <= 0:
                    fills.append({**o, "status": "资金不足一手"}); continue
                f = B.fees("buy", sh * px, c[-6:])
                st["cash"] -= sh * px + f
                st["pos"] = {"code": c, "name": o["name"], "shares": sh, "cost": sh * px + f, "buy_price": round(px, 3), "buy_date": Tstr}
                st["trades"].append({"date": Tstr, "side": "buy", "name": o["name"], "shares": sh, "price": round(px, 3), "fee": round(f, 2)})
                st["retry_buy"] = False
                fills.append({**o, "status": "成交", "price": round(px, 3), "shares": sh})
        st["pending"] = []
        mv = 0.0
        if st["pos"]:
            mv = st["pos"]["shares"] * float(P.C.iloc[k][st["pos"]["code"]] if np.isfinite(P.C.iloc[k][st["pos"]["code"]]) else st["pos"]["buy_price"])
        nav = st["cash"] + mv
        st["nav"] = [x for x in st["nav"] if x["date"] != Tstr] + [{"date": Tstr, "nav": round(nav, 2), "hs300": float(hs.iloc[k])}]
        # T 日收盘决策 → T+1 订单
        first_day = len(st["nav"]) == 1
        pos = st["pos"]
        if pos:
            rk = list(order.index).index(pos["code"]) + 1 if pos["code"] in order.index else None
            pos["combined_rank"] = rk
            out = rk is None or rk > max(1, CFG["exit_pct"] * n)
            if weak or (week_end and out):
                st["pending"].append({"side": "sell", "type": "market", "code": pos["code"], "name": pos["name"], "date_exec": str(nxt),
                                      "reason": "沪深300收盘<MA120，大盘过滤清仓" if weak else f"周末检查：综合排名第{rk}，跌出前{CFG['exit_pct']:.0%}"})
        will_flat = (pos is None) or any(o["side"] == "sell" for o in st["pending"])
        if will_flat and not weak and top and (week_end or first_day or st.get("retry_buy") or pos is not None):
            if top != (pos or {}).get("code"):
                st["pending"].append({"side": "buy", "type": "limit", "code": top, "name": meta.get(top, ""), "limit_price": round(float(P.C.iloc[k][top]) * 1.02, 2),
                                      "date_exec": str(nxt), "reason": f"综合排名第1/{n}"})
        json.dump(st, open(STATE, "w"), ensure_ascii=False, indent=1)
    navv = st["nav"][-1]["nav"] if st["nav"] else 100000.0
    hs0 = st["nav"][0]["hs300"] if st["nav"] else None
    out = {
        "date": str(T.date()), "generated_at": now.strftime("%Y-%m-%d %H:%M 北京"), "disclaimer": "研究观察，不构成投资建议",
        "strategy": f"综合策略 {CFG['variant']}：{CFG['variant_desc']}",
        "market_filter": {"enabled": CFG["market_filter"], "hs300": round(float(hs.iloc[k]), 2), "ma120": round(ma120, 2), "weak": weak},
        "top1": card(top) if top else None,
        "top5": [{"name": meta.get(c, ""), "score": round(float(sc[c]), 4)} for c in afford[:5]],
        "universe_size": int(n),
        "next_trade_day": str(nxt), "week_end_check": bool(week_end),
        "paper": {"start": st["start"], "capital": st["capital"], "nav": round(navv, 2), "cum_return": round(navv / st["capital"] - 1, 4),
                  "hs300_cum_return": round(float(hs.iloc[k]) / hs0 - 1, 4) if hs0 else None,
                  "cash": round(st["cash"], 2), "position": st["pos"], "orders_next_day": st["pending"], "fills_today": fills,
                  "status": "未开始" if T.date() < start else "运行中"},
        "data": {"as_of": str(T.date()), "refresh_failed_codes": nfail,
                 "notes": ["TA-23 资金流用『成交额×涨跌方向』降级估算（与回测同口径），不是腾讯真实主力数据",
                           f"LightGBM 每日用 {T.year-5}~{T.year-2} 训练、{T.year-1} 早停后预测当日"]},
    }
    json.dump(out, open(os.path.join(HERE, "latest.json"), "w"), ensure_ascii=False, indent=1)
    hist = os.path.join(HERE, "history.csv")
    row = pd.DataFrame([{"date": out["date"], "top1": out["top1"]["name"] if top else "", "limit": out["top1"]["limit_price"] if top else "",
                         "weak": weak, "paper_nav": round(navv, 2), "orders": ";".join(f"{o['side']} {o['name']}" for o in st["pending"])}])
    if os.path.exists(hist):
        h = pd.read_csv(hist, dtype=str)
        row = pd.concat([h[h["date"] != out["date"]], row.astype(str)])
    row.to_csv(hist, index=False)
    log("完成", json.dumps(out["top1"], ensure_ascii=False)[:300])
    shutil.rmtree(DST, ignore_errors=True)


if __name__ == "__main__":
    main()
