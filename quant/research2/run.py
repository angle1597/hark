"""第二轮：2016-01~2026-11 walk-forward。候选 a) TA-40 技术因子 b) Alpha158+LightGBM 逐年滚动 c) TA-32 行业轮动 d) 以上 + 沪深300<MA120 空仓。
主结果：同时只持 1 只、10 万；稳健性：等权 5 只、10 万。输出 quant/research2/out/*.csv 与 REPORT_AUTO.md。"""
import json
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from panel import Panel  # noqa
import engine as E  # noqa
from fetch import SECTOR_IDX  # noqa

OUT = os.path.join(HERE, "out")
os.makedirs(OUT, exist_ok=True)
T0 = time.time()
BT_START = "2013-01-04"     # 连续回测起点（给 2016 年的滚动选参留 3 年历史）
WF_YEARS = list(range(2016, 2027))
LOOKBACK_Y = 3


def log(*a):
    print(f"[{time.time()-T0:6.0f}s]", *a, flush=True)


P = Panel()
log("面板", P.C.shape, "日期", P.dates[0].date(), "~", P.dates[-1].date())
U = P.universe()
k0 = int(np.searchsorted(P.dates, pd.Timestamp(BT_START)))
k1 = len(P.dates) - 1
hs = P.hs
mf = (hs < hs.rolling(120).mean()).values  # T 日沪深300收盘<MA120 → 大盘弱

meta = P.meta.set_index("code")
dl = set(meta.index[meta["status"] == "0"])
surv = {"stocks_total": int(len(P.cols)), "stocks_delisted": int(len([c for c in P.cols if c in dl])),
        "delisted_ever_in_universe": int(U[[c for c in P.cols if c in dl]].any().sum()),
        "universe_avg_2016": float(U.loc["2016"].sum(1).mean()), "universe_avg_2025": float(U.loc["2025"].sum(1).mean())}
last = P.dates[-1]
cur_st = [c for c in P.cols if c in meta.index and "ST" in str(meta.loc[c, "name"]) and P.TS.loc[last, c]]
cur_ok = [c for c in P.cols if c in meta.index and meta.loc[c, "status"] == "1" and "ST" not in str(meta.loc[c, "name"]) and P.TS.loc[last, c]]
chk = P.dates[P.dates < pd.Timestamp("2026-07-06")][-1]
surv["st_infer_check_date"] = str(chk.date())
surv["st_infer_recall_vs_current_ST_names"] = float(P.ST_inf.loc[chk, cur_st].mean()) if cur_st else None
surv["st_infer_flag_rate_on_current_nonST"] = float(P.ST_inf.loc[chk, cur_ok].mean()) if cur_ok else None
surv["n_current_st"] = len(cur_st)
surv["nonpositive_qfq_prices_dropped"] = P.n_bad_price
log("幸存者偏差检查", surv)

# ---------------------------------------------------------------- a) TA-40
def zs(df):
    return df.sub(df.mean(1), axis=0).div(df.std(1), axis=0)


fmv = np.log((P.A / (P.T / 100).where(P.T > 0)).rolling(20, min_periods=10).median())
ret = P.adjC.pct_change(fill_method=None)
rebW = P.rebal_mask("W")


def ta40_score(L):
    f1 = -(P.adjC / P.adjC.shift(L) - 1)
    f2 = -P.T.rolling(L, min_periods=L // 2).mean()
    f3 = -ret.rolling(L, min_periods=L // 2).std()
    comp = zs(f1.where(U)) + zs(f2.where(U)) + zs(f3.where(U))
    rows = np.where(rebW | P.rebal_mask("M"))[0]
    cv, zv = comp.values, fmv.values
    out = np.full(comp.shape, np.nan)
    for i in rows:
        y, z = cv[i], zv[i]
        ok = np.isfinite(y) & np.isfinite(z)
        if ok.sum() > 50:
            b = np.polyfit(z[ok], y[ok], 1)
            out[i, ok] = y[ok] - (b[0] * z[ok] + b[1])
    return pd.DataFrame(out, index=P.dates, columns=P.cols)


COMBOS = {}
for L in (10, 20, 60):
    sc = ta40_score(L)
    for fq in ("W", "M"):
        for ex in (None, 0.2):
            COMBOS[f"A|L{L}-{fq}-{'strict' if ex is None else 'buf20'}"] = ("rank", sc, fq, ex)
log("TA-40 打分完成")

# ---------------------------------------------------------------- b) Alpha158 + LightGBM
import lightgbm as lgb  # noqa
import alpha158  # noqa

samp = rebW | P.rebal_mask("M")
Uv = U.values
si, sj = np.where(Uv & samp[:, None])
log("Alpha158 样本点", len(si))
vwap = (P.A / P.V.where(P.V > 0)) * P.a


def take(df):
    return df.values[si, sj]


names, cols = alpha158.features(P.adjO, P.adjH, P.adjL, P.adjC, P.V, vwap, take)
X = np.column_stack(cols).astype("float32")
del cols
log("Alpha158 特征", X.shape, f"{X.nbytes/1e9:.2f}GB")
sd = P.dates[si]
LGB = dict(objective="regression", colsample_bytree=0.8879, learning_rate=0.2, subsample=0.8789, subsample_freq=1,
           lambda_l1=205.6999, lambda_l2=580.9768, max_depth=8, num_leaves=210, num_threads=4, verbose=-1)  # Qlib Alpha158 LGBModel 默认
lgb_scores, imp = {}, {}
for h in (5, 20):
    lab = (P.adjO.shift(-(1 + h)) / P.adjO.shift(-1) - 1).values[si, sj]
    labr = pd.Series(lab).groupby(si).rank(pct=True).values - 0.5   # 截面排名标签（Qlib CSRankNorm）
    pred = np.full(len(si), np.nan, dtype="float32")
    for Y in range(2013, 2027):
        ys = int(np.searchsorted(P.dates, pd.Timestamp(f"{Y}-01-01")))
        vs = int(np.searchsorted(P.dates, pd.Timestamp(f"{Y-1}-01-01")))
        ts_ = int(np.searchsorted(P.dates, pd.Timestamp(f"{Y-5}-01-01")))
        tr = (si >= ts_) & (si + 1 + h < vs) & np.isfinite(labr)          # 训练：Y-5~Y-2，标签不跨入验证期
        va = (si >= vs) & (si + 1 + h < ys) & np.isfinite(labr)           # 验证：Y-1，标签不跨入测试年
        te = (si >= ys) & (sd < pd.Timestamp(f"{Y+1}-01-01"))
        if tr.sum() < 1000 or te.sum() == 0:
            continue
        m = lgb.train(LGB, lgb.Dataset(X[tr], labr[tr]), 1000, valid_sets=[lgb.Dataset(X[va], labr[va])],
                      callbacks=[lgb.early_stopping(50, verbose=False)])
        pred[te] = m.predict(X[te], num_iteration=m.best_iteration)
        ic = pd.DataFrame({"d": si[te], "p": pred[te], "y": lab[te]}).dropna().groupby("d").apply(lambda g: g["p"].corr(g["y"], method="spearman")).mean()
        imp[(h, Y)] = {"best_iter": m.best_iteration, "n_train": int(tr.sum()), "rank_ic": float(ic)}
        log(f"  LGB h={h} {Y}: 训练 {tr.sum()} 验证 {va.sum()} 测试 {te.sum()} 轮数 {m.best_iteration} RankIC {ic:.4f}")
    S = np.full(P.C.shape, np.nan, dtype="float32")
    S[si, sj] = pred
    lgb_scores[h] = pd.DataFrame(S, index=P.dates, columns=P.cols)
del X
pd.DataFrame([{"h": h, "year": y, **v} for (h, y), v in imp.items()]).to_csv(os.path.join(OUT, "lgb_years.csv"), index=False)
for h, fq in ((5, "W"), (20, "M")):
    for ex in (None, 0.1):
        COMBOS[f"B|h{h}-{fq}-{'strict' if ex is None else 'buf10'}"] = ("rank", lgb_scores[h], fq, ex)
log("LightGBM 完成")

# ---------------------------------------------------------------- c) TA-32 行业指数轮动
sec = [c for c in SECTOR_IDX if c in P.idx and P.idx[c].loc[:"2015-12-31"].notna().sum() > 250]
SP = P.idx[sec]
log("TA-32 行业指数", len(sec), sec)


def ta32(n, m):
    rs = SP.div(P.hs, axis=0)
    rsr = rs.rolling(n).mean()
    mom = rsr.pct_change(m, fill_method=None)
    lead = (rs > rsr) & (mom > 0)
    impr = (rs < rsr) & (mom > 0)
    lag = (rs < rsr) & (mom < 0)
    run = lead.apply(lambda s: s.groupby((~s).cumsum()).cumsum())
    entry = lead & impr.shift(1, fill_value=False) & (run <= 40)
    return E.SigStrat(entry, lag, mom)


for n in (10, 20, 40):
    for m in (5, 10):
        COMBOS[f"C|n{n}-m{m}"] = ("sig", ta32(n, m))

# ---------------------------------------------------------------- 全部组合连续回测
DEFAULT = {"A": "A|L20-M-buf20", "B": "B|h20-M-strict", "C": "C|n20-m5"}
NAV, RND, rows = {}, {}, []
for name, spec in COMBOS.items():
    for filt in (False, True):
        for maxn in (1, 5):
            t = time.time()
            if spec[0] == "rank":
                st = E.RankStrat(P, spec[1], spec[2], spec[3])
                nv, rd = E.run_rank(P, st, k0, k1, maxn, mfilter=mf if filt else None)
            else:
                nv, rd = E.run_sig(P, SP, spec[1], k0, k1, maxn, mfilter=mf if filt else None)
            key = (name + ("+F" if filt else ""), maxn)
            NAV[key], RND[key] = nv, rd
            s = E.stats(nv.loc["2016":])
            rows.append({"combo": key[0], "maxn": maxn, **s, "rounds": sum(1 for r in rd if r["exit"] >= pd.Timestamp("2016-01-01").date())})
    log("回测", name, f"{time.time()-t:.1f}s/次")
sens = pd.DataFrame(rows)
sens.to_csv(os.path.join(OUT, "sensitivity_2016_2026.csv"), index=False)
pd.DataFrame({f"{k[0]}#{k[1]}": v for k, v in NAV.items()}).to_csv(os.path.join(OUT, "navs_all.csv.gz"))

# ---------------------------------------------------------------- 基准
bench = {"沪深300指数": P.hs, "510300买入持有": P.idx["510300"]}


def yret(s, Y):
    x = s.loc[str(Y)]
    prev = s.loc[:f"{Y-1}-12-31"]
    base = prev.iloc[-1] if len(prev) else x.iloc[0]
    return x.iloc[-1] / base - 1


# ---------------------------------------------------------------- walk-forward 拼接
def sharpe(r):
    return r.mean() / r.std() * np.sqrt(244) if r.std() > 0 else -9


families = {"A": "a) TA-40 技术因子", "B": "b) Alpha158+LightGBM", "C": "c) TA-32 行业轮动"}
WF, wf_rows, year_rows, pick_rows = {}, [], [], []
for fam, label in families.items():
    for filt in (False, True):
        for maxn in (1, 5):
            cands = [k for k in NAV if k[1] == maxn and k[0].startswith(fam + "|") and k[0].endswith("+F") == filt]
            rets = {k: NAV[k].pct_change().fillna(0) for k in cands}
            parts, prev, rds = [], None, []
            for Y in WF_YEARS:
                hist = {k: sharpe(r.loc[f"{Y-LOOKBACK_Y}":f"{Y-1}"]) for k, r in rets.items()}
                if fam == "B" and Y < 2016 + 0:  # LightGBM 预测从 2013 起，均为样本外
                    pass
                pick = max(hist, key=hist.get)
                r = rets[pick].loc[str(Y)].copy()
                if prev is not None and pick != prev and len(r):
                    r.iloc[0] -= 0.003  # 换参数近似成本
                parts.append(r)
                prev = pick
                yr = [x for x in RND[pick] if x["exit"].year == Y]
                rds += yr
                pick_rows.append({"family": fam, "filter": filt, "maxn": maxn, "year": Y, "pick": pick[0], "trailing_sharpe": round(hist[pick], 2)})
            r = pd.concat(parts)
            nv = (1 + r).cumprod() * 1e5
            name = f"{label}{' + 大盘MA120过滤' if filt else ''}"
            WF[(name, maxn)] = nv
            s = E.stats(pd.concat([pd.Series([1e5], index=[nv.index[0] - pd.Timedelta(days=1)]), nv]))
            top = sorted([x["ret"] for x in rds], reverse=True)[:3]
            adj = np.prod([1 + (t / maxn) for t in top]) if top else 1.0
            yrs = (len(nv)) / 244
            ex3 = (max(nv.iloc[-1] / 1e5 / adj, 1e-9)) ** (1 / yrs) - 1
            yr = {Y: (1 + r.loc[str(Y)]).prod() - 1 for Y in WF_YEARS}
            beat = sum(yr[Y] > yret(bench["510300买入持有"], Y) for Y in WF_YEARS)
            beat_hs = sum(yr[Y] > yret(bench["沪深300指数"], Y) for Y in WF_YEARS)
            wf_rows.append({"candidate": name, "maxn": maxn, "ann": s["ann"], "mdd": s["mdd"], "sharpe": s["sharpe"], "total": s["total"],
                            "rounds": len(rds), "win_rate": np.mean([x["ret"] > 0 for x in rds]) if rds else np.nan,
                            "ann_ex_top3": ex3, "top3": ";".join(f"{t:+.0%}" for t in top),
                            "years_beat_510300": beat, "years_beat_hs300": beat_hs})
            for Y in WF_YEARS:
                x = nv.loc[str(Y)]
                base = nv.loc[:f"{Y-1}"].iloc[-1] if Y > WF_YEARS[0] else 1e5
                ser = pd.concat([pd.Series([base]), x.reset_index(drop=True)])
                year_rows.append({"candidate": name, "maxn": maxn, "year": Y, "ret": yr[Y],
                                  "mdd": float((ser / ser.cummax() - 1).min()),
                                  "rounds": sum(1 for z in rds if z["exit"].year == Y),
                                  "win_rate": np.mean([z["ret"] > 0 for z in rds if z["exit"].year == Y]) if any(z["exit"].year == Y for z in rds) else np.nan,
                                  "hs300": yret(bench["沪深300指数"], Y), "etf510300": yret(bench["510300买入持有"], Y)})
# 默认参数（不选参）也给出
for fam, ck in DEFAULT.items():
    for filt in (False, True):
        for maxn in (1, 5):
            k = (ck + ("+F" if filt else ""), maxn)
            nv = NAV[k].loc["2016":]
            s = E.stats(nv)
            rds = [x for x in RND[k] if x["exit"].year >= 2016]
            top = sorted([x["ret"] for x in rds], reverse=True)[:3]
            adj = np.prod([1 + t / maxn for t in top]) if top else 1.0
            ex3 = (max(nv.iloc[-1] / nv.iloc[0] / adj, 1e-9)) ** (244 / len(nv)) - 1
            yr = {Y: yret(NAV[k], Y) for Y in WF_YEARS}
            wf_rows.append({"candidate": f"[固定默认参数] {ck}{' + 大盘过滤' if filt else ''}", "maxn": maxn, "ann": s["ann"], "mdd": s["mdd"], "sharpe": s["sharpe"],
                            "total": s["total"], "rounds": len(rds), "win_rate": np.mean([x["ret"] > 0 for x in rds]) if rds else np.nan,
                            "ann_ex_top3": ex3, "top3": ";".join(f"{t:+.0%}" for t in top),
                            "years_beat_510300": sum(yr[Y] > yret(bench["510300买入持有"], Y) for Y in WF_YEARS),
                            "years_beat_hs300": sum(yr[Y] > yret(bench["沪深300指数"], Y) for Y in WF_YEARS)})
for bn, s in bench.items():
    x = s.loc["2016":].dropna()
    st = E.stats(pd.concat([pd.Series([s.loc[:"2015-12-31"].iloc[-1]]), x]))
    wf_rows.append({"candidate": f"基准：{bn}", "maxn": "-", "ann": st["ann"], "mdd": st["mdd"], "sharpe": st["sharpe"], "total": st["total"]})
wf = pd.DataFrame(wf_rows)
wf.to_csv(os.path.join(OUT, "walkforward_summary.csv"), index=False)
pd.DataFrame(year_rows).to_csv(os.path.join(OUT, "walkforward_by_year.csv"), index=False)
pd.DataFrame(pick_rows).to_csv(os.path.join(OUT, "walkforward_picks.csv"), index=False)
# 主候选的逐笔交易（单票、walk-forward 用到的组合）
trs = []
for (k, mx), rd in RND.items():
    if mx == 1:
        for x in rd:
            if x["exit"].year >= 2016:
                trs.append({"combo": k, **x, "delisted_later": x["code"] in dl})
pd.DataFrame(trs).to_csv(os.path.join(OUT, "rounds_single.csv.gz"), index=False)
json.dump({"survivorship": surv, "sector_indices": sec, "elapsed_s": time.time() - T0,
           "data_end": str(P.dates[-1].date())}, open(os.path.join(OUT, "meta.json"), "w"), ensure_ascii=False, indent=1)


def pct(v):
    return "" if pd.isna(v) else f"{v:+.1%}"


lines = ["# 第二轮 walk-forward 自动结果表（脚本生成，结论见 REPORT.md）", "",
         f"数据 {P.dates[0].date()}~{P.dates[-1].date()}，walk-forward 2016~2026，逐年用过去 {LOOKBACK_Y} 年夏普选参。幸存者偏差检查：{surv}", ""]
for mx in (1, 5):
    lines += [f"## 汇总（{'单只持仓' if mx == 1 else '等权5只'}，10 万）", "",
              "| 候选 | 年化 | 最大回撤 | 夏普 | 交易笔数 | 胜率 | 去掉最大3笔后年化 | 最大3笔 | 跑赢510300年数/11 | 跑赢沪深300年数/11 |", "|---|---|---|---|---|---|---|---|---|---|"]
    for _, r in wf[(wf["maxn"] == mx) | (wf["maxn"] == "-")].iterrows():
        lines.append(f"| {r['candidate']} | {pct(r['ann'])} | {pct(r['mdd'])} | {r['sharpe']:.2f} | {'' if pd.isna(r.get('rounds')) else int(r['rounds'])} | {pct(r.get('win_rate'))} | {pct(r.get('ann_ex_top3'))} | {r.get('top3','') if isinstance(r.get('top3'), str) else ''} | {'' if pd.isna(r.get('years_beat_510300')) else int(r['years_beat_510300'])} | {'' if pd.isna(r.get('years_beat_hs300')) else int(r['years_beat_hs300'])} |")
    lines.append("")
yr = pd.DataFrame(year_rows)
for mx in (1, 5):
    sub = yr[yr["maxn"] == mx]
    lines += [f"## 逐年收益（{'单只' if mx == 1 else '5只'}）", ""]
    piv = sub.pivot(index="year", columns="candidate", values="ret")
    piv["510300"] = sub.groupby("year")["etf510300"].first()
    piv["沪深300"] = sub.groupby("year")["hs300"].first()
    lines += ["| 年 | " + " | ".join(piv.columns) + " |", "|---" * (len(piv.columns) + 1) + "|"]
    for Y, r in piv.iterrows():
        lines.append(f"| {Y} | " + " | ".join(pct(v) for v in r.values) + " |")
    lines.append("")
lines += ["## 参数敏感性（各组合 2016-01~2026-11 连续跑，固定参数）", "", "| 组合 | 持仓数 | 年化 | 最大回撤 | 夏普 | 笔数 |", "|---|---|---|---|---|---|"]
for _, r in sens.sort_values(["maxn", "combo"]).iterrows():
    lines.append(f"| {r['combo']} | {r['maxn']} | {pct(r['ann'])} | {pct(r['mdd'])} | {r['sharpe']:.2f} | {r['rounds']} |")
open(os.path.join(HERE, "REPORT_AUTO.md"), "w").write("\n".join(lines) + "\n")
log("全部完成")
