"""综合策略：四派每日候选打分（只用 T 日及以前数据，T+1 下单）。
复用 quant/research2 的 Panel / engine / alpha158，不改动它们。

四个分数（越大越好），全部在「可交易池」(沪深主板、非ST、上市≥120日、当日成交额≥1亿) 内做横截面百分位：
  TA-23 资金流向：5 日估算主力净流入 / 流通市值。免费源无 2016-2026 逐日主力资金历史，按档案降级方案
          『成交额与涨跌幅估算』：当日涨 → 成交额记流入，跌 → 记流出，平 → 0。流通市值 = 成交额/换手率（20 日中位）。
  TA-36 MACD：DIF/收盘价（后复权价计算 MACD 12/26/9），即档案的排名口径，越强越靠前。
  TA-40 技术因子：20 日反转 + 低换手 + 低波动三因子 z 分数之和，对 log 流通市值做截面回归取残差（市值中性），同 research2。
  Alpha158+LightGBM：Qlib Alpha158 特征 + LightGBM（Qlib 默认参数），预测未来 5 日开盘到开盘收益的截面排名；
          逐年滚动训练：测试年 Y 用 Y-5~Y-2 训练、Y-1 早停验证，标签不跨入测试年。
TA-32 行业轮动（RRG，n=20,m=5 档案原参数）单独作为『大盘弱时的替代仓位』变体使用。
"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
R2 = os.path.join(os.path.dirname(HERE), "research2")
sys.path.insert(0, R2)
import panel as PN  # noqa
import engine as E  # noqa
import alpha158  # noqa
from fetch import SECTOR_IDX  # noqa

SCHOOLS = ["TA-23", "TA-36", "TA-40", "LGB"]
SCHOOL_CN = {"TA-23": "资金流向派", "TA-36": "MACD趋势派", "TA-40": "技术因子派", "LGB": "Alpha158+LightGBM"}
LGB_PARAMS = dict(objective="regression", colsample_bytree=0.8879, learning_rate=0.2, subsample=0.8789, subsample_freq=1,
                  lambda_l1=205.6999, lambda_l2=580.9768, max_depth=8, num_leaves=210, num_threads=4, verbose=-1, seed=7,
                  deterministic=True, force_row_wise=True)
H = 5


def zs(df):
    return df.sub(df.mean(1), axis=0).div(df.std(1), axis=0)


def fmv_of(P):
    return (P.A / (P.T / 100).where(P.T > 0)).rolling(20, min_periods=10).median()


def score_ta23(P):
    r = P.adjC.pct_change(fill_method=None)
    flow = P.A * np.sign(r).fillna(0)
    return flow.rolling(5, min_periods=5).sum() / fmv_of(P)


def score_ta36(P):
    c = P.adjC.ffill()
    dif = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    return (dif / c).where(P.C.notna())


def score_ta40(P, rows, L=20):
    U = P.universe()
    ret = P.adjC.pct_change(fill_method=None)
    fmv = np.log(fmv_of(P))
    f1 = -(P.adjC / P.adjC.shift(L) - 1)
    f2 = -P.T.rolling(L, min_periods=L // 2).mean()
    f3 = -ret.rolling(L, min_periods=L // 2).std()
    comp = zs(f1.where(U)) + zs(f2.where(U)) + zs(f3.where(U))
    cv, zv = comp.values, fmv.values
    out = np.full(comp.shape, np.nan)
    for i in rows:
        y, z = cv[i], zv[i]
        ok = np.isfinite(y) & np.isfinite(z)
        if ok.sum() > 50:
            b = np.polyfit(z[ok], y[ok], 1)
            out[i, ok] = y[ok] - (b[0] * z[ok] + b[1])
    return pd.DataFrame(out, index=P.dates, columns=P.cols)


def lgb_features(P, samp_mask):
    U = P.universe().values
    si, sj = np.where(U & samp_mask[:, None])
    vwap = (P.A / P.V.where(P.V > 0)) * P.a

    def take(df):
        return df.values[si, sj]
    names, cols = alpha158.features(P.adjO, P.adjH, P.adjL, P.adjC, P.V, vwap, take)
    X = np.column_stack(cols).astype("float32")
    lab = (P.adjO.shift(-(1 + H)) / P.adjO.shift(-1) - 1).values[si, sj]
    labr = pd.Series(lab).groupby(si).rank(pct=True).values - 0.5
    return si, sj, X, lab, labr


def lgb_train_year(P, si, X, labr, Y, log=print):
    import lightgbm as lgb
    ys = int(np.searchsorted(P.dates, pd.Timestamp(f"{Y}-01-01")))
    vs = int(np.searchsorted(P.dates, pd.Timestamp(f"{Y-1}-01-01")))
    ts_ = int(np.searchsorted(P.dates, pd.Timestamp(f"{Y-5}-01-01")))
    tr = (si >= ts_) & (si + 1 + H < vs) & np.isfinite(labr)
    va = (si >= vs) & (si + 1 + H < ys) & np.isfinite(labr)
    if tr.sum() < 1000:
        return None
    m = lgb.train(LGB_PARAMS, lgb.Dataset(X[tr], labr[tr]), 1000, valid_sets=[lgb.Dataset(X[va], labr[va])],
                  callbacks=[lgb.early_stopping(50, verbose=False)])
    log(f"  LGB {Y}: 训练 {tr.sum()} 验证 {va.sum()} 轮数 {m.best_iteration}")
    return m


def score_lgb(P, samp_mask, years, log=print):
    si, sj, X, lab, labr = lgb_features(P, samp_mask)
    sd = P.dates[si]
    pred = np.full(len(si), np.nan, dtype="float32")
    ics = {}
    for Y in years:
        te = (sd >= pd.Timestamp(f"{Y}-01-01")) & (sd < pd.Timestamp(f"{Y+1}-01-01"))
        if te.sum() == 0:
            continue
        m = lgb_train_year(P, si, X, labr, Y, log)
        if m is None:
            continue
        pred[te] = m.predict(X[te], num_iteration=m.best_iteration)
        ics[Y] = float(pd.DataFrame({"d": si[te], "p": pred[te], "y": lab[te]}).dropna()
                       .groupby("d").apply(lambda g: g["p"].corr(g["y"], method="spearman")).mean())
    S = np.full(P.C.shape, np.nan, dtype="float32")
    S[si, sj] = pred
    return pd.DataFrame(S, index=P.dates, columns=P.cols), ics


def pct_rank(df, U, rows):
    """只在 rows 行、池内做横截面百分位（1=最好）。"""
    v = df.where(U).values
    out = np.full(v.shape, np.nan, dtype="float32")
    for i in rows:
        x = v[i]
        ok = np.isfinite(x)
        if ok.sum() > 20:
            out[i, ok] = pd.Series(x[ok]).rank(pct=True).values
    return pd.DataFrame(out, index=df.index, columns=df.columns)


def combine(ranks, mode="avg", min_n=3, top=0.10):
    """ranks: {school: 百分位 DataFrame}。avg=四派百分位平均；vote=进入各派前10%的票数 + 平均百分位作并列裁决。"""
    st = np.stack([r.values for r in ranks.values()])
    n = np.isfinite(st).sum(0)
    with np.errstate(all="ignore"):
        avg = np.nanmean(st, axis=0)
    avg = np.where(n >= min_n, avg, np.nan)
    if mode == "avg":
        out = avg
    else:
        votes = (np.nan_to_num(st, nan=0) >= 1 - top).sum(0)
        out = np.where(np.isfinite(avg), votes + avg, np.nan)
    ref = next(iter(ranks.values()))
    return pd.DataFrame(out, index=ref.index, columns=ref.columns)


def ta32_strat(P, n=20, m=5):
    sec = [c for c in SECTOR_IDX if c in P.idx and P.idx[c].loc[:"2015-12-31"].notna().sum() > 250]
    SP = P.idx[sec]
    rs = SP.div(P.hs, axis=0)
    rsr = rs.rolling(n).mean()
    mom = rsr.pct_change(m, fill_method=None)
    lead = (rs > rsr) & (mom > 0)
    impr = (rs < rsr) & (mom > 0)
    lag = (rs < rsr) & (mom < 0)
    run = lead.apply(lambda s: s.groupby((~s).cumsum()).cumsum())
    entry = lead & impr.shift(1, fill_value=False) & (run <= 40)
    return SP, E.SigStrat(entry, lag, mom), {"lead": lead, "lag": lag, "mom": mom, "entry": entry}
