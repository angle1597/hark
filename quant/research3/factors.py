"""第三轮因子（全部"越大越好"，只用 T 日及以前可知的数据；财报按首次公告日对齐，公告日之后第一个交易日才可用）。"""
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")


def _events_to_panel(P, ev, field, stale=300):
    """ev: DataFrame(code, k, field)，k = 可用的第一个交易日下标。同一 k 取最后一条。前向填充，最多 stale 个交易日。"""
    arr = np.full((len(P.dates), len(P.cols)), np.nan, dtype="float64")
    cj = {c: i for i, c in enumerate(P.cols)}
    e = ev.dropna(subset=[field])
    e = e[e["code"].isin(cj)]
    arr[e["k"].values, e["code"].map(cj).values] = e[field].values
    df = pd.DataFrame(arr, index=P.dates, columns=P.cols)
    return df.ffill(limit=stale)


def fundamentals(P):
    f = pd.read_parquet(os.path.join(CACHE, "fund.parquet"))
    f = f.dropna(subset=["REPORT_DATE", "NOTICE_DATE"]).sort_values(["code", "REPORT_DATE", "NOTICE_DATE"])
    f = f.drop_duplicates(["code", "REPORT_DATE"], keep="first")
    f["y"] = f["REPORT_DATE"].dt.year
    f["q"] = f["REPORT_DATE"].dt.month // 3
    key = f.set_index(["code", "y", "q"])

    def lag(col, dy, q=None):
        idx = pd.MultiIndex.from_arrays([f["code"].values, (f["y"] + dy).values, f["q"].values if q is None else np.full(len(f), q)])
        return key[col].reindex(idx).values

    out = pd.DataFrame({"code": f["code"].values, "notice": f["NOTICE_DATE"].values})
    for col, nm in (("PARENTNETPROFIT", "np"), ("KCFJCXSYJLR", "kcf"), ("EPSJB", "eps")):
        x = f[col].values.astype(float)
        ann_prev = lag(col, -1, 4)
        same_prev = lag(col, -1)
        out[nm + "_ttm"] = np.where(f["q"].values == 4, x, x + ann_prev - same_prev)
        # 单季度值
        prevq = key[col].reindex(pd.MultiIndex.from_arrays([f["code"].values, f["y"].values, (f["q"] - 1).values])).values
        out[nm + "_q"] = np.where(f["q"].values == 1, x, x - prevq)
    out["bps"] = f["BPS"].values.astype(float)
    out["y"], out["q"] = f["y"].values, f["q"].values
    # SUE：单季归母净利润同比差 / 过去 8 个季度同比差的标准差（至少 4 个）
    out = out.sort_values(["code", "y", "q"]).reset_index(drop=True)
    qi = out["y"] * 4 + out["q"]
    s = out.set_index(["code", qi])["np_q"]
    lag4 = s.reindex(pd.MultiIndex.from_arrays([out["code"], qi - 4])).values
    out["dnp"] = out["np_q"].values - lag4
    g = out.groupby("code")["dnp"]
    sd = g.transform(lambda x: x.shift(1).rolling(8, min_periods=4).std())
    out["sue"] = out["dnp"] / sd.replace(0, np.nan)
    # 可用日：公告日之后的第一个交易日
    out["k"] = np.searchsorted(P.dates.values, pd.to_datetime(out["notice"]).values, side="right")
    out = out[out["k"] < len(P.dates)]
    a_at = P.a.ffill().values
    cj = {c: i for i, c in enumerate(P.cols)}
    jj = out["code"].map(cj)
    ok = jj.notna()
    out = out[ok]
    jj = jj[ok].astype(int).values
    ak = a_at[out["k"].values, jj]
    out["eps_adj"] = out["eps_ttm"] * ak      # 换算到后复权口径：EP = eps_adj / adjC
    out["bps_adj"] = out["bps"] * ak
    F = {}
    for fld in ("eps_adj", "bps_adj", "np_ttm", "kcf_ttm", "sue"):
        F[fld] = _events_to_panel(P, out, fld)
    kk = pd.DataFrame(np.nan, index=P.dates, columns=P.cols)
    ev = out.assign(kpos=out["k"].astype(float))
    F["k_ann"] = _events_to_panel(P, ev, "kpos")
    F["EP"] = F["eps_adj"] / P.adjC
    F["BP"] = F["bps_adj"] / P.adjC
    F["ROE"] = F["eps_adj"] / F["bps_adj"].where(F["bps_adj"] > 0)
    F["quality"] = (F["ROE"] > 0) & (F["kcf_ttm"] > 0) & (F["np_ttm"] > 0)
    kidx = pd.DataFrame(np.arange(len(P.dates))[:, None].repeat(len(P.cols), 1), index=P.dates, columns=P.cols)
    F["days_since_ann"] = kidx - F["k_ann"]
    del kk
    return F


def price_factors(P):
    F = {}
    ret = P.adjC.pct_change(fill_method=None)
    for L in (5, 10, 20):
        F[f"rev{L}"] = -(P.adjC / P.adjC.shift(L) - 1)
    for W in (20, 60):
        F[f"lowvol{W}"] = -ret.rolling(W, min_periods=W // 2).std()
        F[f"lowturn{W}"] = -P.T.rolling(W, min_periods=W // 2).mean()
    F["amt20"] = P.A.rolling(20, min_periods=10).mean()
    fmv = (P.A / (P.T / 100).where(P.T > 0)).rolling(20, min_periods=10).median()   # 流通市值 ≈ 成交额/换手率
    F["size"] = -np.log(fmv)
    F["DY"] = dividend_yield(P)
    return F


def dividend_yield(P):
    """股息率 = 最近一个会计年度的每股派现合计（该年度派现次数少于上一年度时与上一年度取大者） / 各次除息前一日不复权收盘（按次相加）。
    只计除息日 ≤ T 的分红（除息日当天起可用，方案早已公告）；会计年度早于 T 年份-2 的视为不再分红 → 0。"""
    d = pd.read_csv(os.path.join(CACHE, "dividends.csv"), dtype={"code": str, "fy": str})
    cj = {c: i for i, c in enumerate(P.cols)}
    d = d[d["code"].isin(cj) & d["fy"].str.match(r"^\d{4}$", na=False)].drop_duplicates(["code", "ex", "dps"]).copy()
    d["k"] = np.searchsorted(P.dates.values, pd.to_datetime(d["ex"]).values, side="left")
    d = d[(d["k"] >= 1) & (d["k"] < len(P.dates))]
    d["j"] = d["code"].map(cj)
    Cf = P.C.ffill().values
    px = Cf[d["k"].values - 1, d["j"].values]
    d["dy"] = np.where(px > 0, d["dps"].values / px, np.nan)
    d["fy"] = d["fy"].astype(int)
    val = np.full((len(P.dates), len(P.cols)), np.nan)
    fyp = np.full((len(P.dates), len(P.cols)), np.nan)
    for j, g in d.dropna(subset=["dy"]).sort_values("k").groupby("j"):
        acc, cnt = {}, {}
        for k, fy, dy in zip(g["k"].values, g["fy"].values, g["dy"].values):
            acc[fy] = acc.get(fy, 0.0) + dy
            cnt[fy] = cnt.get(fy, 0) + 1
            m = max(acc)
            # 最新年度派现次数少于上一年度（只派了中期、年末未派）→ 两年取大者；否则用最新年度
            val[k, j] = acc[m] if cnt[m] >= cnt.get(m - 1, 0) else max(acc[m], acc.get(m - 1, 0.0))
            fyp[k, j] = m
    v = pd.DataFrame(val, index=P.dates, columns=P.cols).ffill()
    f = pd.DataFrame(fyp, index=P.dates, columns=P.cols).ffill()
    yr = pd.Series(P.dates.year, index=P.dates)
    fresh = f.ge(yr - 2, axis=0)
    return v.where(fresh, 0.0).fillna(0.0).where(P.C.notna())


def industry(P):
    s = pd.read_csv(os.path.join(CACHE, "industry.csv"), dtype=str).set_index("code")["industry"]
    return s.reindex(P.cols).fillna("")


def rank_pct(df, U):
    return df.where(U).rank(axis=1, pct=True)


def build_score(spec, U, F, IND, cache=None):
    """按方案 spec 生成日×股打分（越大越好），run.py 与 daily_pick.py 共用。
    parts：因子名列表，在过滤后的池内各自截面百分位再等权平均；sub：若干子方案打分的等权平均（缺失按 0.5）；
    quality：ROE>0 且扣非净利润TTM>0 且归母净利润TTM>0；amt：20 日均成交额下限；sue_win：公告后 N 个交易日内且 SUE>0；
    dy_pos：股息率>0；ind_top：只在 20 日等权涨幅前 K 的行业（EM2016 一级）内选。freq/exit/ma 是交易参数，不影响打分。"""
    import json
    cache = {} if cache is None else cache
    key = json.dumps({k: v for k, v in spec.items() if k not in ("freq", "exit", "ma")}, sort_keys=True, default=str)
    if key in cache:
        return cache[key]
    if "sub" in spec:
        subs = [build_score(s, U, F, IND, cache) for s in spec["sub"]]
        cnt = sum(s.notna().astype("float32") for s in subs)
        sc = sum(s.rank(axis=1, pct=True).fillna(0.5) for s in subs) / len(subs)
        sc = sc.where(cnt > 0)
    else:
        mask = U.copy()
        if spec.get("quality"):
            mask &= F["quality"]
        if spec.get("amt"):
            mask &= F["amt20"] >= spec["amt"]
        if spec.get("sue_win"):
            mask &= (F["days_since_ann"] < spec["sue_win"]) & (F["sue"] > 0)
        if spec.get("dy_pos"):
            mask &= F["DY"] > 0
        sc = sum(F[n].where(mask).rank(axis=1, pct=True) for n in spec["parts"]) / len(spec["parts"])
    if spec.get("ind_top"):
        r20 = (-F["rev20"]).where(U)
        g = r20.T.groupby(IND.values).mean().T
        g = g.drop(columns=[""], errors="ignore")
        top = g.rank(axis=1, ascending=False) <= spec["ind_top"]
        allow = top.reindex(columns=IND.values).fillna(False).values
        sc = sc.where(allow)
    sc = sc.astype("float32")
    cache[key] = sc
    return sc
