"""第三轮：A股单只选股（文献因子）开发期挑参数 → 最近五年留出期一次性检验。
开发期 2016-01-04 ~ 2021-11-30（所有参数/方案只在这里挑）；留出期 2021-12-01 ~ 数据最后一日（每个最终方案只跑一次）。
主结果：单只 10 万；对照：前 5 等权。输出 quant/research3/out/ 与 REPORT_AUTO.md。研究观察，不构成投资建议。"""
import json
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "research2"))
from panel import Panel  # noqa
import engine3 as E  # noqa
import factors as FX  # noqa

OUT = os.path.join(HERE, "out")
os.makedirs(OUT, exist_ok=True)
T0 = time.time()
DEV = ("2016-01-04", "2021-11-30")
HO_START = "2021-12-01"
MINN = int(os.environ.get("R3_MIN", "100"))
SELECT_RULE = "开发期 (单只夏普 + 前5等权夏普) / 2 最大"


def log(*a):
    print(f"[{time.time()-T0:6.0f}s]", *a, flush=True)


# ---------------------------------------------------------------- 数据
P = Panel()
U = P.universe() & (P.C >= 2)
log("面板", P.C.shape, P.dates[0].date(), "~", P.dates[-1].date(), "池均值2016", float(U.loc["2016"].sum(1).mean()))
F = FX.price_factors(P)
log("价格因子完成")
F.update(FX.fundamentals(P))
log("财报因子完成")
IND = FX.industry(P)
for _k in list(F):
    if F[_k].dtypes.iloc[0] == "float64":
        F[_k] = F[_k].astype("float32")
meta = P.meta.set_index("code")
dl = set(meta.index[meta["status"] == "0"])
cov = {"fund_coverage_universe_2016": float(F["EP"].where(U).loc["2016"].notna().sum(1).mean() / U.loc["2016"].sum(1).mean()),
       "fund_coverage_universe_2024": float(F["EP"].where(U).loc["2024"].notna().sum(1).mean() / U.loc["2024"].sum(1).mean()),
       "delisted_with_fund": int(F["EP"][[c for c in P.cols if c in dl]].notna().any().sum()),
       "delisted_in_universe": int(U[[c for c in P.cols if c in dl]].any().sum()),
       "industry_known_share": float((IND != "").mean()),
       "dy_positive_share_2024": float((F["DY"].where(U).loc["2024"] > 0).sum(1).mean() / U.loc["2024"].sum(1).mean())}
log("覆盖率", cov)
DATES = P.dates
kd0, kd1 = int(np.searchsorted(DATES, pd.Timestamp(DEV[0]))), int(np.searchsorted(DATES, pd.Timestamp(DEV[1]), side="right")) - 1
kh0, kh1 = int(np.searchsorted(DATES, pd.Timestamp(HO_START))), len(DATES) - 1
hs = P.hs
MA_WEAK = (hs < hs.rolling(120).mean()).values
ETF = P.idx["510300"].reindex(DATES).ffill()

# ---------------------------------------------------------------- 打分
_cache = {}


def score(spec):
    return FX.build_score(spec, U, F, IND, _cache)


def yearly_windows(k0, k1, dev):
    if dev:
        out = []
        for y in range(2016, 2022):
            a = max(k0, int(np.searchsorted(DATES, pd.Timestamp(f"{y}-01-01"))))
            b = min(k1, int(np.searchsorted(DATES, pd.Timestamp(f"{y+1}-01-01"))) - 1)
            out.append((str(y) + ("(1-11月)" if y == 2021 else ""), a, b))
        return out
    out = []
    for i in range(5):
        a = int(np.searchsorted(DATES, pd.Timestamp(f"{2021+i}-12-01")))
        b = min(k1, int(np.searchsorted(DATES, pd.Timestamp(f"{2022+i}-12-01"))) - 1)
        out.append((f"{2021+i}-12~{2022+i}-11", a, b))
    return out


def wret(s, a, b, k0):
    # 窗口收益：用窗口前一日净值作基数（首窗口用起始本金）
    base = s.iloc[a - k0 - 1] if a > k0 else 100000.0
    return s.iloc[b - k0] / base - 1


def metrics(nv, rounds, traded, k0, k1, dev):
    st = E.stats(pd.concat([pd.Series([100000.0]), nv.reset_index(drop=True)]))
    n = len(nv)
    yrs = n / 244
    rs = sorted([r["ret"] for r in rounds], reverse=True)[:3]
    ex3 = (nv.iloc[-1] / 100000.0) / np.prod([1 + r for r in rs]) if rs else nv.iloc[-1] / 100000.0
    etf = ETF.iloc[k0 - 1:k1 + 1]
    etf_s = etf.iloc[1:] / etf.iloc[0] * 100000.0
    beat, yr = 0, {}
    for nm, a, b in yearly_windows(k0, k1, dev):
        r1 = wret(nv, a, b, k0)
        r2 = wret(etf_s, a, b, k0)
        yr[nm] = r1
        beat += int(r1 > r2)
    return {"ann": st["ann"], "mdd": st["mdd"], "sharpe": st["sharpe"], "total": st["total"], "beat_years": beat,
            "n_years": len(yr), "ann_ex3": max(ex3, 1e-9) ** (1 / yrs) - 1, "trades": len(rounds),
            "turnover": traded / nv.mean() / yrs, "yearly": yr}


def bench(k0, k1, dev):
    etf = ETF.iloc[k0 - 1:k1 + 1]
    s = etf.iloc[1:] / etf.iloc[0] * 100000.0
    m = metrics(s, [], 0.0, k0, k1, dev)
    m.update(trades=0, turnover=0.0, ann_ex3=m["ann"], beat_years=None)
    return m


def backtest(spec, k0, k1, maxn):
    sc = score(spec)
    st = E.Strat(P, U, sc, spec["freq"], spec["exit"])
    mf = MA_WEAK if spec.get("ma") else None
    nv, rounds, traded = E.run(P, st, k0, k1, maxn, mfilter=mf)
    return nv, rounds, traded


# ---------------------------------------------------------------- 1) 开发期因子 IC / 分组
def ic_test():
    rows = []
    for h, rebf in ((5, "W"), (20, "M")):
        fr = (P.adjO.shift(-(1 + h)) / P.adjO.shift(-1) - 1)
        reb = E.rebal_mask(DATES, rebf)
        ks = [k for k in range(kd0, kd1 + 1) if reb[k] and k + 1 + h <= kd1]
        frv = fr.values
        Uv = U.values
        tests = {"rev5": "rev5", "rev10": "rev10", "rev20": "rev20", "lowvol20": "lowvol20", "lowvol60": "lowvol60",
                 "lowturn20": "lowturn20", "lowturn60": "lowturn60", "size(小市值)": "size", "EP": "EP", "BP": "BP",
                 "ROE": "ROE", "DY股息率": "DY", "SUE(近20日公告)": "sue"}
        for nm, f in tests.items():
            X = F[f].values
            if f == "sue":
                X = np.where((F["days_since_ann"].values < 20), X, np.nan)
            ics, spread, topx = [], [], []
            for k in ks:
                ok = Uv[k] & np.isfinite(X[k]) & np.isfinite(frv[k])
                if ok.sum() < MINN:
                    continue
                x, y = X[k, ok], frv[k, ok]
                rx, ry = pd.Series(x).rank().values, pd.Series(y).rank().values
                ics.append(np.corrcoef(rx, ry)[0, 1])
                q = pd.qcut(rx, 5, labels=False, duplicates="drop")
                spread.append(y[q == q.max()].mean() - y[q == 0].mean())
                topx.append(y[q == q.max()].mean() - y.mean())
            ics = np.array(ics)
            per = 244 / h
            rows.append({"factor": nm, "horizon": f"{h}日({rebf})", "n": len(ics), "IC均值": ics.mean(),
                         "ICIR": ics.mean() / ics.std() if len(ics) > 2 else np.nan, "IC>0比例": (ics > 0).mean(),
                         "多空(Q5-Q1)年化": np.mean(spread) * per, "最高组超额年化": np.mean(topx) * per})
        log("IC", h)
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, "ic_dev.csv"), index=False, float_format="%.4f")
    return df


ICDF = ic_test()

# ---------------------------------------------------------------- 2) 开发期网格
FAM = {}
EXITS = [None, 0.05]
FREQS = ["W", "M"]


def add(fam, name, base):
    for fq in FREQS:
        for ex in EXITS:
            s = dict(base, freq=fq, exit=ex)
            FAM.setdefault(fam, []).append((f"{name}|{fq}|{'严格' if ex is None else '前5%才换'}", s))


for L in (5, 10, 20):
    for amt in (None, 3e8):
        add("1短期反转", f"rev{L}{'+成交额≥3亿' if amt else ''}", {"parts": [f"rev{L}"], "amt": amt})
for nm, parts in (("lowvol20", ["lowvol20"]), ("lowvol60", ["lowvol60"]), ("lowturn20", ["lowturn20"]), ("lowturn60", ["lowturn60"]),
                  ("lowvol20+lowturn20", ["lowvol20", "lowturn20"]), ("lowvol60+lowturn60", ["lowvol60", "lowturn60"])):
    add("2低波低换手", nm, {"parts": parts})
for nm, parts in (("小市值", ["size"]), ("小市值+EP+BP", ["size", "EP", "BP"]), ("小市值+EP", ["size", "EP"]), ("EP+BP", ["EP", "BP"])):
    add("3小市值价值质量", nm + "+质量", {"parts": parts, "quality": True})
for N in (5, 20, 60):
    add("4SUE财报漂移", f"SUE近{N}日公告", {"parts": ["sue"], "sue_win": N})
for nm, parts in (("股息率", ["DY"]), ("股息率+EP", ["DY", "EP"]), ("股息率+EP+BP", ["DY", "EP", "BP"])):
    add("5高股息低估值", nm + "+质量", {"parts": parts, "quality": True, "dy_pos": True})

grid_rows = []


def eval_dev(fam, name, spec):
    res = {}
    for maxn in (1, 5):
        nv, rounds, traded = backtest(spec, kd0, kd1, maxn)
        res[maxn] = metrics(nv, rounds, traded, kd0, kd1, True)
    crit = (res[1]["sharpe"] + res[5]["sharpe"]) / 2
    grid_rows.append({"family": fam, "scheme": name, "crit": crit,
                      **{f"单只_{k}": v for k, v in res[1].items() if k != "yearly"},
                      **{f"前5_{k}": v for k, v in res[5].items() if k != "yearly"}})
    return crit, res


best = {}
for fam in list(FAM):
    for name, spec in FAM[fam]:
        crit, res = eval_dev(fam, name, spec)
        if fam not in best or crit > best[fam][0]:
            best[fam] = (crit, name, spec, res)
    log("开发期", fam, "最佳", best[fam][1], f"{best[fam][0]:.2f}")
    _cache.clear()

# 6) 多因子：1-5 各族开发期最佳打分的等权排名
def fam_ic(spec):
    sc = score(spec)
    fr = (P.adjO.shift(-21) / P.adjO.shift(-1) - 1).values
    reb = E.rebal_mask(DATES, "M")
    X = sc.values
    ics = []
    for k in range(kd0, kd1 - 21):
        if not reb[k]:
            continue
        ok = np.isfinite(X[k]) & np.isfinite(fr[k])
        if ok.sum() >= MINN // 2:
            ics.append(np.corrcoef(pd.Series(X[k, ok]).rank().values, pd.Series(fr[k, ok]).rank().values)[0, 1])
    return float(np.mean(ics) / np.std(ics)) if len(ics) > 2 else -9


base5 = ["1短期反转", "2低波低换手", "3小市值价值质量", "4SUE财报漂移", "5高股息低估值"]
famicir = {f: fam_ic(best[f][2]) for f in base5}
log("各族最佳打分开发期月度ICIR", famicir)
top3 = sorted(base5, key=lambda f: -famicir[f])[:3]
for nm, fams in (("五族等权", base5), ("ICIR前三族(" + "/".join(top3) + ")", top3)):
    subs = [{k: v for k, v in best[f][2].items() if k not in ("freq", "exit", "ma")} for f in fams]
    add("6多因子等权", nm, {"sub": subs})
for name, spec in FAM["6多因子等权"]:
    crit, res = eval_dev("6多因子等权", name, spec)
    if "6多因子等权" not in best or crit > best["6多因子等权"][0]:
        best["6多因子等权"] = (crit, name, spec, res)
log("开发期 6 最佳", best["6多因子等权"][1])

# 7) 择时叠加：在 1-6 中开发期最佳方案上叠加
f_star = max(best, key=lambda f: best[f][0])
b_name, b_spec = best[f_star][1], best[f_star][2]
for nm, extra in (("沪深300<MA120空仓", {"ma": True}), ("强行业前3内选股", {"ind_top": 3}), ("强行业前5内选股", {"ind_top": 5}),
                  ("MA120+强行业前3", {"ma": True, "ind_top": 3})):
    s = dict(b_spec, **extra)
    name = f"[{f_star}:{b_name}] + {nm}"
    FAM.setdefault("7择时叠加", []).append((name, s))
    crit, res = eval_dev("7择时叠加", name, s)
    if "7择时叠加" not in best or crit > best["7择时叠加"][0]:
        best["7择时叠加"] = (crit, name, s, res)
log("开发期 7 最佳", best["7择时叠加"][1])
grid = pd.DataFrame(grid_rows)
grid.to_csv(os.path.join(OUT, "dev_grid.csv"), index=False, float_format="%.4f")
n_tried = grid.groupby("family").size().to_dict()

# ---------------------------------------------------------------- 3) 留出期：每族最终方案只跑一次
final_rows, yearly_rows, rounds_out, navs = [], [], [], {}
bd, bh = bench(kd0, kd1, True), bench(kh0, kh1, False)
for fam in sorted(best):
    crit, name, spec, dres = best[fam]
    for maxn, lab in ((1, "单只"), (5, "前5等权")):
        nv, rounds, traded = backtest(spec, kh0, kh1, maxn)
        m = metrics(nv, rounds, traded, kh0, kh1, False)
        d = dres[maxn]
        final_rows.append({"family": fam, "scheme": name, "版本": lab, "开发期参数组数": n_tried[fam],
                           **{f"开发_{k}": v for k, v in d.items() if k != "yearly"},
                           **{f"留出_{k}": v for k, v in m.items() if k != "yearly"}})
        yearly_rows.append({"family": fam, "版本": lab, **m["yearly"]})
        navs[f"{fam}|{lab}"] = nv
        for r in rounds:
            rounds_out.append({"family": fam, "版本": lab, **r})
    log("留出", fam, name)
yearly_rows.append({"family": "510300", "版本": "基准", **bh["yearly"]})
fin = pd.DataFrame(final_rows)
fin.to_csv(os.path.join(OUT, "final.csv"), index=False, float_format="%.4f")
pd.DataFrame(yearly_rows).to_csv(os.path.join(OUT, "holdout_yearly.csv"), index=False, float_format="%.4f")
pd.DataFrame(rounds_out).to_csv(os.path.join(OUT, "holdout_rounds.csv.gz"), index=False, float_format="%.4f")
pd.DataFrame(navs).to_csv(os.path.join(OUT, "holdout_navs.csv.gz"), float_format="%.1f")

qual = fin[(fin["版本"] == "单只") & (fin["留出_ann"] > bh["ann"]) & (fin["留出_mdd"] > -0.40)]
meta_out = {"dev": DEV, "holdout": [HO_START, str(DATES[-1].date())], "select_rule": SELECT_RULE, "coverage": cov,
            "n_tried": n_tried, "total_tried": int(sum(n_tried.values())), "famicir_dev": famicir,
            "bench_dev": {k: v for k, v in bd.items()}, "bench_holdout": {k: v for k, v in bh.items()},
            "final_specs": {f: {"name": best[f][1], "spec": best[f][2]} for f in best},
            "qualified_single": qual[["family", "scheme", "留出_ann", "留出_mdd"]].to_dict("records")}
json.dump(meta_out, open(os.path.join(OUT, "final.json"), "w"), ensure_ascii=False, indent=1, default=str)


def pct(x):
    return "" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x*100:+.1f}%"


L = [f"# 第三轮自动结果（{time.strftime('%Y-%m-%d %H:%M')}）", "",
     f"开发期 {DEV[0]}~{DEV[1]}；留出期 {HO_START}~{DATES[-1].date()}；挑选规则：{SELECT_RULE}；开发期共试 {sum(n_tried.values())} 组。", "",
     f"510300 开发期年化 {pct(bd['ann'])} 回撤 {pct(bd['mdd'])}；留出期年化 {pct(bh['ann'])} 回撤 {pct(bh['mdd'])}", "",
     "| 族 | 方案 | 版本 | 试参组数 | 开发年化 | 开发回撤 | 开发夏普 | 留出年化 | 留出回撤 | 留出夏普 | 留出跑赢年数/5 | 留出去最大3笔年化 | 留出交易次数 | 留出年换手 |",
     "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
for _, r in fin.iterrows():
    L.append(f"| {r.family} | {r.scheme} | {r['版本']} | {r['开发期参数组数']} | {pct(r['开发_ann'])} | {pct(r['开发_mdd'])} | {r['开发_sharpe']:.2f} | "
             f"{pct(r['留出_ann'])} | {pct(r['留出_mdd'])} | {r['留出_sharpe']:.2f} | {r['留出_beat_years']} | {pct(r['留出_ann_ex3'])} | {r['留出_trades']} | {r['留出_turnover']:.1f} |")
L += ["", "合格（单只、留出年化>510300 且回撤<40%）：" + (json.dumps(meta_out["qualified_single"], ensure_ascii=False, default=str) if len(qual) else "无"), ""]
open(os.path.join(HERE, "REPORT_AUTO.md"), "w").write("\n".join(L))
log("完成")
