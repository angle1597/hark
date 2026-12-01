"""综合策略回测：2013-01 起连续跑，报告 2016-01~2026-11（逐年 walk-forward：参数事先固定，LightGBM 逐年滚动训练，
每一年都是样本外；另给一行『每年按过去 3 年夏普在 4 个变体里选一个』的 walk-forward 选择）。
撮合复用 research2/engine.py：T 日收盘决策、T+1 开盘成交、100 股整手、先卖后买、费用与一字板规则同 broker.py（手册 v1.1）。
单只持仓、10 万、每周最后一个交易日调仓，持仓综合排名跌出前 5% 才换（事先固定，不调）。"""
import json
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import scores as S  # noqa

OUT = os.path.join(HERE, "out")
os.makedirs(OUT, exist_ok=True)
T0 = time.time()
WF_YEARS = list(range(2016, 2027))
EXIT_PCT = 0.05


def log(*a):
    print(f"[{time.time()-T0:6.0f}s]", *a, flush=True)


P = S.PN.Panel()
E = S.E
log("面板", P.C.shape, P.dates[0].date(), "~", P.dates[-1].date())
U = P.universe()
k0 = int(np.searchsorted(P.dates, pd.Timestamp("2013-01-04")))
k1 = len(P.dates) - 1
rebW = P.rebal_mask("W")
rows = np.where(rebW)[0]
rows = rows[rows >= k0 - 5]
hs = P.hs
mf = (hs < hs.rolling(120).mean()).values

raw = {"TA-23": S.score_ta23(P), "TA-36": S.score_ta36(P)}
log("TA-23/TA-36 打分完成")
raw["TA-40"] = S.score_ta40(P, rows)
log("TA-40 打分完成")
raw["LGB"], ics = S.score_lgb(P, rebW, list(range(2013, 2027)), log)
log("LightGBM 完成", {k: round(v, 4) for k, v in ics.items()})
ranks = {k: S.pct_rank(v, U, rows) for k, v in raw.items()}
log("百分位完成")

# 诊断：各派分数的周度 RankIC（对下周开盘到开盘 5 日收益）与派间相关
fwd = (P.adjO.shift(-(1 + 5)) / P.adjO.shift(-1) - 1)
diag = []
rr = [i for i in rows if pd.Timestamp("2016-01-01") <= P.dates[i]]
for k, rk in ranks.items():
    ic = [pd.Series(rk.values[i]).corr(pd.Series(fwd.values[i]), method="spearman") for i in rr]
    diag.append({"school": k, "rank_ic_mean": float(np.nanmean(ic)), "ic_ir": float(np.nanmean(ic) / np.nanstd(ic))})
corr = {}
names = list(ranks)
for a in range(len(names)):
    for b in range(a + 1, len(names)):
        cs = [pd.Series(ranks[names[a]].values[i]).corr(pd.Series(ranks[names[b]].values[i]), method="spearman") for i in rr[::4]]
        corr[f"{names[a]}~{names[b]}"] = float(np.nanmean(cs))
log("诊断", diag, corr)

avg = S.combine(ranks, "avg")
vote = S.combine(ranks, "vote")
pok = P.C >= 2.0
for nm, sc in (("avg", avg), ("vote", vote)):
    ic = [pd.Series(sc.values[i]).corr(pd.Series(fwd.values[i]), method="spearman") for i in rr]
    diag.append({"school": f"综合({nm})", "rank_ic_mean": float(np.nanmean(ic)), "ic_ir": float(np.nanmean(ic) / np.nanstd(ic))})

RUNS = {
    "单派 TA-23 资金流向(降级估算)": (raw["TA-23"], None),
    "单派 TA-36 MACD": (raw["TA-36"], None),
    "单派 TA-40 技术因子": (raw["TA-40"], None),
    "单派 Alpha158+LightGBM": (raw["LGB"], None),
    "V1 综合：四派排名平均": (avg, None),
    "V2 综合：排名平均+股价≥2元+大盘MA120过滤": (avg.where(pok), mf),
    "V3 综合：投票(进各派前10%票数)+股价≥2元+大盘过滤": (vote.where(pok), mf),
}
NAV, RND = {}, {}
for nm, (sc, filt) in RUNS.items():
    t = time.time()
    st = E.RankStrat(P, sc, "W", EXIT_PCT)
    NAV[nm], RND[nm] = E.run_rank(P, st, k0, k1, 1, mfilter=filt)
    log("回测", nm, f"{time.time()-t:.0f}s", f"终值 {NAV[nm].iloc[-1]:.0f}")
SP, st32, _ = S.ta32_strat(P)
NAV["单派 TA-32 行业轮动(原参数20/5)"], RND["单派 TA-32 行业轮动(原参数20/5)"] = E.run_sig(P, SP, st32, k0, k1, 1)

# V4：V2 在大盘弱（沪深300<MA120，次日起）时改持 TA-32 行业轮动的仓位（收益拼接近似，切换各扣 0.3%）
v2 = "V2 综合：排名平均+股价≥2元+大盘MA120过滤"
t32 = "单派 TA-32 行业轮动(原参数20/5)"
use32 = pd.Series(np.r_[False, mf[:-1]], index=P.dates).loc[NAV[v2].index]
r = NAV[v2].pct_change().fillna(0).where(~use32, NAV[t32].pct_change().fillna(0))
sw = use32.astype(int).diff().abs().fillna(0) > 0
r = r - sw * 0.003
v4 = "V4 综合：V2，大盘弱时改持TA-32行业ETF"
NAV[v4] = (1 + r).cumprod() * 1e5
weak_days = set(use32.index[use32.values].date)
RND[v4] = [x for x in RND[v2] if x["exit"] not in weak_days] + [x for x in RND[t32] if x["entry"] in weak_days]
log("V4 拼接完成")


def yret(s, Y):
    x = s.loc[str(Y)]
    prev = s.loc[:f"{Y-1}-12-31"]
    base = prev.iloc[-1] if len(prev) else x.iloc[0]
    return x.iloc[-1] / base - 1


def sharpe(x):
    return x.mean() / x.std() * np.sqrt(244) if x.std() > 0 else -9


# 逐年选变体（walk-forward 选择）：每年初按过去 3 年夏普在 V1~V4 里选一个
VAR = [k for k in NAV if k.startswith("V")]
parts, prev, picks, rds = [], None, [], []
for Y in WF_YEARS:
    h = {k: sharpe(NAV[k].pct_change().loc[f"{Y-3}":f"{Y-1}"]) for k in VAR}
    pk = max(h, key=h.get)
    x = NAV[pk].pct_change().loc[str(Y)].fillna(0).copy()
    if prev is not None and pk != prev:
        x.iloc[0] -= 0.003
    parts.append(x)
    prev = pk
    picks.append({"year": Y, "pick": pk})
    rds += [z for z in RND[pk] if z["exit"].year == Y]
wfn = "V5 逐年按过去3年夏普在V1~V4中选"
NAV[wfn] = pd.concat([pd.Series([0.0], index=[NAV[v2].loc[:"2015"].index[-1]]), pd.concat(parts)])
NAV[wfn] = (1 + NAV[wfn]).cumprod() * 1e5
RND[wfn] = rds

bench = P.idx["510300"]
rows_out, yrows = [], []
for nm, nv in NAV.items():
    base = nv.loc[:"2015-12-31"].iloc[-1]
    x = pd.concat([pd.Series([base]), nv.loc["2016":]])
    s = E.stats(x)
    rd = [z for z in RND[nm] if z["exit"].year >= 2016]
    top = sorted([z["ret"] for z in rd], reverse=True)[:3]
    adj = float(np.prod([1 + t for t in top])) if top else 1.0
    yrs = (len(x) - 1) / 244
    ex3 = max(x.iloc[-1] / x.iloc[0] / adj, 1e-9) ** (1 / yrs) - 1
    yr = {Y: yret(nv, Y) for Y in WF_YEARS}
    beat = sum(yr[Y] > yret(bench, Y) for Y in WF_YEARS)
    rows_out.append({"name": nm, "ann": s["ann"], "mdd": s["mdd"], "sharpe": s["sharpe"], "total": s["total"],
                     "beat_510300": beat, "ann_ex_top3": ex3, "top3": ";".join(f"{t:+.0%}" for t in top),
                     "trades": len(rd), "win_rate": float(np.mean([z["ret"] > 0 for z in rd])) if rd else np.nan})
    for Y in WF_YEARS:
        yrows.append({"name": nm, "year": Y, "ret": yr[Y]})
x = pd.concat([pd.Series([bench.loc[:"2015-12-31"].iloc[-1]]), bench.loc["2016":]])
s = E.stats(x)
rows_out.append({"name": "基准 510300 买入持有", "ann": s["ann"], "mdd": s["mdd"], "sharpe": s["sharpe"], "total": s["total"]})
for Y in WF_YEARS:
    yrows.append({"name": "基准 510300 买入持有", "year": Y, "ret": yret(bench, Y)})
summ = pd.DataFrame(rows_out)
summ.to_csv(os.path.join(OUT, "summary.csv"), index=False)
yr = pd.DataFrame(yrows).pivot(index="year", columns="name", values="ret")
yr.to_csv(os.path.join(OUT, "by_year.csv"))
pd.DataFrame({k: v for k, v in NAV.items()}).to_csv(os.path.join(OUT, "navs.csv.gz"))
meta = P.meta.set_index("code")["name"].to_dict()
trs = []
for nm in VAR:
    for z in RND[nm]:
        if z["exit"].year >= 2016:
            trs.append({"variant": nm, **z, "name": meta.get(z["code"], "")})
pd.DataFrame(trs).to_csv(os.path.join(OUT, "trades.csv.gz"), index=False)
json.dump({"diag": diag, "school_rank_corr": corr, "lgb_rank_ic_by_year": ics, "wf_picks": picks, "exit_pct": EXIT_PCT,
           "data_end": str(P.dates[-1].date()), "elapsed_s": time.time() - T0}, open(os.path.join(OUT, "meta.json"), "w"),
          ensure_ascii=False, indent=1)


def pct(v):
    return "" if pd.isna(v) else f"{v:+.1%}"


L = ["# 综合策略自动结果表（脚本生成，结论见 REPORT.md）", "", f"数据 ~{P.dates[-1].date()}，报告区间 2016-01~2026-11，单只、10 万、周频、跌出前{EXIT_PCT:.0%}才换。", "",
     "| 策略 | 年化 | 最大回撤 | 夏普 | 跑赢510300年数/11 | 去掉最大3笔后年化 | 最大3笔 | 交易笔数 | 胜率 |", "|---|---|---|---|---|---|---|---|---|"]
for _, r in summ.iterrows():
    L.append(f"| {r['name']} | {pct(r['ann'])} | {pct(r['mdd'])} | {r['sharpe']:.2f} | {'' if pd.isna(r.get('beat_510300')) else int(r['beat_510300'])} | "
             f"{pct(r.get('ann_ex_top3'))} | {r.get('top3') if isinstance(r.get('top3'), str) else ''} | {'' if pd.isna(r.get('trades')) else int(r['trades'])} | {pct(r.get('win_rate'))} |")
L += ["", "## 逐年收益", "", "| 年 | " + " | ".join(yr.columns) + " |", "|---" * (len(yr.columns) + 1) + "|"]
for Y, r in yr.iterrows():
    L.append(f"| {Y} | " + " | ".join(pct(v) for v in r.values) + " |")
L += ["", "## 诊断", "", "| 分数 | 周度RankIC均值 | IC_IR |", "|---|---|---|"]
for d in diag:
    L.append(f"| {d['school']} | {d['rank_ic_mean']:.4f} | {d['ic_ir']:.3f} |")
L += ["", "派间排名相关（截面 Spearman 均值）：" + "，".join(f"{k} {v:+.2f}" for k, v in corr.items()), "",
      "V5 逐年选择：" + "，".join(f"{p['year']}:{p['pick'][:2]}" for p in picks)]
open(os.path.join(HERE, "REPORT_AUTO.md"), "w").write("\n".join(L) + "\n")
log("全部完成")
