"""短线策略每日运行（quant-short.yml：交易日北京 17:05，兜底 18:25/22:25）。
1) 用 research2 缓存 + 腾讯增量日线（在市沪深主板）更新到最新收盘；
2) 按 out/final.json 的选中方案算当日信号；
3) 纸面账户（paper.py，10 万，2026-12-04 起）从开户前一交易日收盘模拟到最新收盘；
4) 写 latest.json（data_date/next_trade_date/action/holding/.../note）。当期数据已生成则跳过（--force 重跑）。
研究观察，不构成投资建议。"""
import argparse
import concurrent.futures as cf
import datetime as dt
import importlib.util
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
import signals as SG  # noqa
import engine as EN  # noqa

_spec = importlib.util.spec_from_file_location("short_paper", os.path.join(HERE, "paper.py"))
PA = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(PA)

SRC = os.path.join(R2, "cache")
DST = os.path.join(HERE, "cache_daily")
LP = os.path.join(HERE, "latest.json")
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
    """与 research3/daily_pick.refresh 相同做法（复制，不改原文件）：缓存最后日期回看 10 天起换成腾讯最新日线。"""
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
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--cache", default=None, help="本地调试：直接用这个目录的缓存，不联网刷新")
    ap.add_argument("--cutoff", default=None)
    a = ap.parse_args()
    fin = json.load(open(os.path.join(HERE, "out", "final.json")))
    sel = fin["selected"]
    spec = fin["official"][sel]
    experimental = bool(fin.get("experimental", True))
    now = dt.datetime.now()
    if a.cache:
        cal = None
        cutoff = dt.date.fromisoformat(a.cutoff) if a.cutoff else None
    else:
        cal = Q.trade_calendar()
        today = now.date()
        cutoff = today if (Q.is_trade_day(today, cal) and now.hour * 60 + now.minute >= 15 * 60 + 30) else Q.prev_trade_day(today, cal)
    prev = {}
    try:
        prev = json.load(open(LP))
    except Exception:
        pass
    if not a.force and cutoff is not None and prev.get("data_date") == str(cutoff) and not prev.get("preview"):
        log(f"{cutoff} 收盘数据已生成，跳过")
        return
    if a.cache:
        PN.CACHE = a.cache
        names = {}
    else:
        names = refresh(cutoff)
        PN.CACHE = DST
    P = PN.Panel(start="2025-06-01")              # 信号最多用 60 日均线/20 日涨幅，留足预热
    meta = P.meta.set_index("code")["name"].to_dict()
    name_of = lambda c: meta.get(c, names.get(c[-6:], c[-6:]))  # noqa
    F = SG.Feat(P)
    if names:                                     # 当前简称含 ST/退 的整段排除（与面板 2026-07 后口径一致）
        bad = np.array([("ST" in names.get(c[-6:], "")) or ("退" in names.get(c[-6:], "")) for c in P.cols])
        F.U = F.U & ~bad[None, :]
    fn, kw = spec["sig"]
    score = getattr(SG, fn)(F, **kw)
    tops = EN.topk(score, 5)
    M = EN.Mkt(P)
    k = len(P.dates) - 1
    T = P.dates[k].date()
    start = dt.date.fromisoformat(PA.START)
    d0 = Q.prev_trade_day(start, cal) if cal is not None else dt.date(2026, 12, 3)
    ex = dict(spec["ex"])
    rules = (f"信号：{spec['signal']}（20日涨幅处于股票池前5%，当日最低触及5日线、收盘守住，量缩到前5日均量八成以下，按20日涨幅取第1名）；"
             f"出场：{spec['exit']}；次日限价=前收×1.02（开盘≤限价按开盘，盘中触及按限价，开盘涨停/一字/停牌不买）；"
             "止损/止盈盘中触价成交（开盘已越过按开盘价），一字跌停/停牌顺延；单只满仓、100股整手；"
             "费用：佣金0.025%最低5元、卖印花税0.05%、过户0.001%、滑点0.15%。")
    preview = T < d0
    if preview:
        k_first = k
    else:
        k_first = max(i for i, x in enumerate(P.dates) if x.date() <= d0)
    st = PA.simulate(EN, M, tops, k_first, k, ex, spec["buy_mode"], name_of, rules)
    if preview:
        st["preview_note"] = f"数据只到 {T}，开户前一交易日 {d0} 收盘尚未出，仅预览"
    else:
        PA.save(st)
    pos, pend = st["pos"], st["pending"] or {}
    nxt = Q.next_trade_day(T, cal) if cal is not None else None
    if preview:
        nxt = start
    hs = float(P.hs.iloc[k])
    ma60 = float(P.hs.rolling(60).mean().iloc[k])
    weak = st["market_weak"]
    stale = cutoff is not None and T < cutoff
    if pend.get("sell"):
        action = "sell"
    elif pend.get("buy"):
        action = "buy"
    elif pos:
        action = "hold"
    else:
        action = "wait"
    if stale:
        action = "wait"
    lim = pend.get("limit")
    slp, tpp = ex.get("sl"), ex.get("tp")
    if pos:
        stop_loss, take_profit = pos["stop_price"], pos["take_profit_price"]
    elif lim:
        stop_loss = round(lim * (1 - slp), 2) if slp else None
        take_profit = round(lim * (1 + tpp), 2) if tpp else None
    else:
        stop_loss = take_profit = None
    top5 = []
    for i, j in enumerate(tops[k]):
        if j < 0:
            break
        c = P.cols[j]
        top5.append({"rank": i + 1, "name": name_of(c), "code": c[-6:], "close": round(float(P.C.iloc[k, j]), 2),
                     "buy_limit": round(float(P.C.iloc[k, j]) * 1.02, 2),
                     "ret20": round(float(P.adjC.iloc[k, j] / P.adjC.iloc[k - 20, j] - 1), 4)})
    tgt = {"name": pend.get("buy_name"), "code": pend["buy"][-6:]} if pend.get("buy") else None
    mkt = f"沪深300 {hs:.0f}，60日线 {ma60:.0f}，{'在均线下方→择时空仓' if weak else '在均线上方→允许开仓'}"
    if stale:
        note = f"行情只更新到 {T}（应为 {cutoff}），本次不下新单，等下一次运行补上。"
    elif action == "sell":
        why = "沪深300跌破60日线" if weak else (f"持满 {ex['max_hold']} 日" if pos and pos["holding_days"] >= ex["max_hold"] else "触发出场/顺延")
        note = f"{why}：{nxt} 开盘卖出 {pos['name'] if pos else ''}（跌停顺延）。" + (
            f"同时限价 {lim} 元买入 {tgt['name']}。" if tgt else "")
    elif action == "buy":
        note = (f"空仓，{nxt} 限价 {lim} 元买入 {tgt['name']}（开盘涨停不买；未成交不追，收盘按新信号重选）。"
                f"成交后止损为成交价-7%（约 {stop_loss}）、止盈+15%（约 {take_profit}），最长持有 {ex['max_hold']} 个交易日。")
    elif action == "hold":
        note = (f"继续持有 {pos['name']}（第 {pos['holding_days']} 天/最长 {ex['max_hold']} 天）；盘中跌到 {stop_loss} 止损、"
                f"涨到 {take_profit} 止盈。")
    else:
        note = ("大盘择时：" + mkt + "，明天不开仓。") if weak else "今天没有符合条件的信号，明天不下单。"
    if experimental:
        note += "【试验版：回测未过关（留出期年化约-5%、最大回撤约-55%），只做纸面观察，不建议真钱。】"
    if preview:
        note = f"预览（{st.get('preview_note')}）。" + note
    out = {"data_date": str(T), "next_trade_date": str(nxt) if nxt else None, "action": action,
           "holding": pos["name"] if pos else None, "holding_cost": pos["cost_per_share"] if pos else None,
           "holding_days": pos["holding_days"] if pos else None, "target": tgt, "limit_price": lim,
           "sell": pos["name"] if (pos and pend.get("sell")) else None,
           "stop_loss": stop_loss, "take_profit": take_profit, "max_hold_days": ex["max_hold"],
           "nav": st["nav"][-1]["nav"], "top5": top5, "note": note,
           "experimental": experimental, "strategy": f"{sel}：{spec['signal']}｜{spec['exit']}",
           "market": mkt, "account_start": PA.START, "preview": preview,
           "generated_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M 北京"),
           "disclaimer": "研究观察，不构成投资建议"}
    json.dump(out, open(LP, "w"), ensure_ascii=False, indent=1, default=lambda x: x.item() if hasattr(x, "item") else str(x))
    log("完成", out["data_date"], action, tgt, lim, note)


if __name__ == "__main__":
    main()
