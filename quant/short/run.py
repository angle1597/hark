"""短线策略研究：开发期 2016-01~2021-11 挑参，留出期 2021-12~2026-11 只评估一次。
候选 a~e 各 12 组 + 每族开发期最优再叠加大盘择时（沪深300<MA20 / <MA60 空仓）各 2 组 = 70 组。
每族的"正式候选" = 开发期按规则选出的那一组（含是否择时），留出期只用来检验，不再挑。
输出 quant/short/out/*.csv|json 与 REPORT_AUTO.md。研究观察，不构成投资建议。"""
import argparse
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
import signals as SG  # noqa
import engine as EN  # noqa

OUT = os.path.join(HERE, "out")
DEV = ("2016-01-01", "2021-11-30")
HOLD = ("2021-12-01", "2026-11-30")
T0 = time.time()


def log(*a):
    print(f"[{time.time()-T0:6.0f}s]", *a, flush=True)


def grid():
    G = []
    # a 放量突破
    for look in (20, 60):
        for vr in (1.5, 2.0):
            for ex in ({"max_hold": 5, "ma5_exit": True}, {"max_hold": 10, "ma5_exit": True, "sl": 0.07},
                       {"max_hold": 10, "sl": 0.05, "tp": 0.15}):
                G.append(("a放量突破", f"新高{look}|量比>{vr}", ("breakout", {"look": look, "vr": vr}), ex, "limit2"))
    # b 首板次日
    for mh in (1, 2, 3):
        for sl, tp in ((None, None), (0.05, None), (0.05, 0.10), (0.07, 0.15)):
            G.append(("b首板次日", "首板|换手3-15%|高开≤3%", ("first_board", {}), {"max_hold": mh, "sl": sl, "tp": tp}, "open3"))
    # c 强势回踩
    for top in (0.05, 0.10):
        for m in (5, 10):
            for ex in ({"max_hold": 5, "sl": 0.05}, {"max_hold": 10, "sl": 0.07, "tp": 0.15}, {"max_hold": 10, "ma5_exit": True}):
                G.append(("c强势回踩", f"20日涨幅前{int(top*100)}%|回踩MA{m}|缩量", ("pullback", {"top": top, "m": m}), ex, "limit2"))
    # d 短期反转+过滤
    for cap in (8.0, 15.0):
        for mh in (3, 5, 10):
            for sl, tp in ((None, None), (0.07, 0.10)):
                G.append(("d反转过滤", f"5日最弱|MA60上|换手1-{int(cap)}%", ("reversal", {"turn_cap": cap}), {"max_hold": mh, "sl": sl, "tp": tp}, "limit2"))
    # e 行业领涨
    for how in ("ret", "amt"):
        for mh in (3, 5):
            for sl, tp in ((None, None), (0.05, None), (0.07, 0.15)):
                G.append(("e行业领涨", f"最强行业|{'涨幅龙头' if how == 'ret' else '成交额龙头'}", ("sector_leader", {"how": how}),
                          {"max_hold": mh, "sl": sl, "tp": tp}, "limit2"))
    return G


def exit_txt(ex):
    s = [f"最长{ex['max_hold']}日"]
    if ex.get("ma5_exit"):
        s.append("破5日线走")
    if ex.get("sl"):
        s.append(f"止损-{int(ex['sl']*100)}%")
    if ex.get("tp"):
        s.append(f"止盈+{int(ex['tp']*100)}%")
    if ex.get("timing"):
        s.append(f"沪深300<MA{ex['timing']}空仓")
    return "|".join(s)


def dev_score(m):
    """开发期选参：交易≥30 笔、去掉最好5笔仍为正者优先；再按 年化/|回撤| 排。"""
    if m["n"] < 30:
        return (0, -1e9)
    ok = m["ann_ex5"] > 0
    return (1 if ok else 0, m["ann"] / max(abs(m["mdd"]), 0.05))


def hyears(nv):
    """留出期按 12 月~次年 11 月切成 5 个"留出年"。"""
    out = {}
    for y in range(2021, 2026):
        s = nv[(nv.index >= f"{y}-12-01") & (nv.index <= f"{y+1}-11-30")]
        p = nv[nv.index < f"{y}-12-01"]
        base = p.iloc[-1] if len(p) else 100000.0
        if len(s):
            out[f"{y}-12~{y+1}-11"] = float(s.iloc[-1] / base - 1)
    return out


def passes(m):
    yrs = list(m["hyears"].values())
    pos = sum(1 for v in yrs if v > 0)
    return {"ann>10%": m["ann"] > 0.10, "mdd<30%": m["mdd"] > -0.30, "ex5>0": m["ann_ex5"] > 0, "3/5年为正": pos >= 3}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", default="all")
    ap.add_argument("--cache", default=None)
    a = ap.parse_args()
    if a.cache:
        PN.CACHE = a.cache
    os.makedirs(OUT, exist_ok=True)
    P = PN.Panel(start="2015-01-01")
    log("panel", P.C.shape, P.dates[0].date(), P.dates[-1].date())
    ind_path = os.path.join(a.cache or os.path.join(QD, "research3", "cache"), "industry.csv")
    if not os.path.exists(ind_path):
        ind_path = os.path.join(QD, "research3", "cache", "industry.csv")
    IND = pd.read_csv(ind_path, dtype=str).set_index("code")["industry"] if os.path.exists(ind_path) else None
    F = SG.Feat(P, IND)
    M = EN.Mkt(P)
    pos = {d: i for i, d in enumerate(P.dates)}

    def rng(a_, b_):
        ix = np.where((P.dates >= a_) & (P.dates <= b_))[0]
        return int(ix[0]), int(ix[-1])
    kd, kh = rng(*DEV), rng(*HOLD)
    log("dev", P.dates[kd[0]].date(), P.dates[kd[1]].date(), "hold", P.dates[kh[0]].date(), P.dates[kh[1]].date())
    G = grid()
    tops = {}

    def get_tops(sig):
        key = json.dumps(sig, sort_keys=True)
        if key not in tops:
            fn, kw = sig
            if fn == "sector_leader" and IND is None:
                return None
            sc = getattr(SG, fn)(F, **kw)
            tops[key] = EN.topk(sc, 5)
            log("signal", fn, kw, "有信号天数", int((tops[key][:, 0] >= 0).sum()))
        return tops[key]

    rows, trades_all = [], {}

    def one(fam, desc, sig, ex, bm, tag):
        tp_ = get_tops(sig)
        if tp_ is None:
            return None
        kw = {k: v for k, v in ex.items() if v is not None}
        r = {"family": fam, "signal": desc, "exit": exit_txt(ex), "tag": tag, "sig": sig, "ex": ex, "buy_mode": bm}
        for per, (k0, k1) in (("dev", kd), ("hold", kh)):
            nv, tr = EN.run(M, tp_, k0, k1, buy_mode=bm, **kw)
            m = EN.metrics(nv, tr)
            r[per] = m
            r[per + "_nav"] = nv
            r[per + "_tr"] = tr
        rows.append(r)
        return r

    for g in G:
        one(*g, tag="base")
    log("基础网格完成", len(rows))
    # 每族开发期最优 + 择时叠加
    fams = sorted(set(r["family"] for r in rows))
    for f in fams:
        rs = [r for r in rows if r["family"] == f and r["tag"] == "base"]
        best = max(rs, key=lambda r: dev_score(r["dev"]))
        for t in (20, 60):
            ex = dict(best["ex"], timing=t)
            one(f, best["signal"], best["sig"], ex, best["buy_mode"], tag=f"timing{t}")
    log("择时叠加完成", len(rows))
    # 正式候选：每族在 base + 择时 中按开发期规则选一个
    official = {}
    for f in fams:
        rs = [r for r in rows if r["family"] == f]
        official[f] = max(rs, key=lambda r: dev_score(r["dev"]))
    # 基准
    idx = pd.read_parquet(os.path.join(PN.CACHE, "idx.parquet")).sort_index()
    bench = {}
    for per, (k0, k1) in (("dev", kd), ("hold", kh)):
        e = idx["510300"].reindex(P.dates[k0:k1 + 1]).ffill().dropna()
        nv = e / e.iloc[0] * 100000
        bench[per] = EN.metrics(nv, pd.DataFrame())
        if per == "hold":
            bench[per]["hyears"] = hyears(nv)
    r3 = None
    try:
        h = pd.read_csv(os.path.join(QD, "research3", "out", "holdout_navs.csv.gz"), index_col=0, parse_dates=True)["6多因子等权|单只"]
        r3 = EN.metrics(h.dropna(), pd.DataFrame())
        r3["hyears"] = hyears(h.dropna())
    except Exception as e:  # noqa
        log("research3 对照读取失败", e)

    def flat(r, per):
        m = r[per]
        d = {f"{per}_{k}": m[k] for k in ("ann", "mdd", "win", "avg_days", "n", "pl_ratio", "ann_ex5")}
        for y, v in m["yearly"].items():
            d[f"{per}_y{y}"] = v
        return d
    tab = []
    for i, r in enumerate(rows):
        d = {"id": i, "family": r["family"], "signal": r["signal"], "exit": r["exit"], "tag": r["tag"],
             "official": official[r["family"]] is r}
        d.update(flat(r, "dev"))
        d.update(flat(r, "hold"))
        tab.append(d)
    T = pd.DataFrame(tab)
    T.to_csv(os.path.join(OUT, "grid.csv"), index=False)
    res = {"dev": DEV, "hold": HOLD, "n_configs": len(rows), "bench_510300": bench, "research3_main_holdout": r3, "official": {}}
    for f, r in official.items():
        r["hold"]["hyears"] = hyears(r["hold_nav"])
        p = passes(r["hold"])
        p["开发期不亏"] = r["dev"]["ann"] > 0
        res["official"][f] = {"signal": r["signal"], "exit": r["exit"], "tag": r["tag"], "sig": r["sig"], "ex": r["ex"],
                              "buy_mode": r["buy_mode"], "dev": r["dev"], "hold": r["hold"], "checks": p, "pass": all(p.values())}
        tr = r["hold_tr"].copy()
        if len(tr):
            tr["code"] = [P.cols[j] for j in tr["j"]]
            tr["buy_date"] = [str(P.dates[k].date()) for k in tr["buy"]]
            tr["sell_date"] = [str(P.dates[k].date()) for k in tr["sell"]]
            tr.drop(columns=["j", "buy", "sell"]).to_csv(os.path.join(OUT, f"hold_trades_{f}.csv"), index=False)
        # 诊断：零费用零滑点（不参与选择）
        kw = {k: v for k, v in r["ex"].items() if v is not None}
        for per, (k0, k1) in (("dev", kd), ("hold", kh)):
            nv0, tr0 = EN.run(M, get_tops(r["sig"]), k0, k1, buy_mode=r["buy_mode"], cost=False, **kw)
            m0 = EN.metrics(nv0, tr0)
            res["official"][f][per + "_nocost"] = {"ann": m0["ann"], "mdd": m0["mdd"], "avg_trade": float(tr0["ret"].mean()) if len(tr0) else None}
        res["official"][f]["hold_avg_trade"] = float(r["hold_tr"]["ret"].mean()) if len(r["hold_tr"]) else None
    navs = pd.DataFrame({f: r["hold_nav"] for f, r in official.items()})
    navs.to_csv(os.path.join(OUT, "holdout_navs_official.csv.gz"))
    # 选中：过关者里留出期最稳（回撤最小，再看正收益年数）；都没过关 → 全部正式候选里最稳的做试验版
    q = [f for f, v in res["official"].items() if v["pass"]]
    pool = q if q else list(res["official"])

    def stab(f):
        h = res["official"][f]["hold"]
        pos_y = sum(1 for v in h["yearly"].values() if v > 0)
        return (h["ann"] > 0, pos_y, h["mdd"], h["ann_ex5"])
    pick = max(pool, key=stab)
    res["qualified"] = q
    res["selected"] = pick
    res["experimental"] = not q
    json.dump(res, open(os.path.join(OUT, "final.json"), "w"), ensure_ascii=False, indent=1, default=lambda x: x.item() if hasattr(x, 'item') else str(x))
    log("完成：过关", q, "选中", pick)
    for f, v in res["official"].items():
        log(f, v["signal"], v["exit"], "dev年化%.1f%% 回撤%.1f%% | hold年化%.1f%% 回撤%.1f%% ex5 %.1f%% n=%d pass=%s" % (
            v["dev"]["ann"] * 100, v["dev"]["mdd"] * 100, v["hold"]["ann"] * 100, v["hold"]["mdd"] * 100,
            v["hold"]["ann_ex5"] * 100, v["hold"]["n"], v["pass"]))


if __name__ == "__main__":
    main()
