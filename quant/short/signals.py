"""短线候选信号（T 日收盘后可知，只用 ≤T 数据）。每个函数返回 日×股 的打分矩阵（np.float32，NaN=无信号），
分数越高越优先；引擎每天在空仓时取分数最高、买得起的一只，次日挂单。
所有价格比较用后复权价（含分红送转，避免除权日误判），整手/费用在引擎里用不复权价。"""
import numpy as np
import pandas as pd


class Feat:
    """缓存常用中间量。P: research2 Panel。"""

    def __init__(s, P, IND=None):
        s.P = P
        s.U = (P.universe() & (P.C >= 2)).values               # 主板/非ST/上市≥120日/成交额≥1亿/正常交易/≥2元
        s.C = P.adjC
        s.r1 = (s.C / s.C.shift(1) - 1)
        s.V = P.V
        s.turn = P.T
        s.amt = P.A
        s._ma, s._vma = {}, {}
        s.IND = IND
        # 涨停收盘（主板 10%，用后复权涨幅≥9.5% 且收在最高价）；一字板 = 开=高=低
        s.lu_close = ((s.r1 >= 0.095) & (P.C >= P.H * 0.999)).values
        s.yizi = ((P.O == P.H) & (P.H == P.L)).values

    def ma(s, n):
        if n not in s._ma:
            s._ma[n] = s.C.rolling(n, min_periods=n).mean()
        return s._ma[n]

    def vma_prev(s, n):
        """前 n 日平均成交量（不含当日）。"""
        if n not in s._vma:
            s._vma[n] = s.V.shift(1).rolling(n, min_periods=n).mean()
        return s._vma[n]


def _out(df, U):
    a = df.values.astype("float32") if hasattr(df, "values") else df.astype("float32")
    a = np.where(U & np.isfinite(a), a, np.nan).astype("float32")
    return a


def breakout(F, look=20, vr=1.5):
    """a 放量突破：收盘创 look 日新高（高于前 look 日最高收盘）且 量比（当日量/前5日均量）>vr，当日上涨。按量比排序。"""
    prior_max = F.C.shift(1).rolling(look, min_periods=look).max()
    ratio = F.V / F.vma_prev(5)
    ok = (F.C > prior_max) & (ratio > vr) & (F.r1 > 0)
    return _out(ratio.where(ok), F.U)


def first_board(F, turn_lo=3.0, turn_hi=15.0, quiet=10):
    """b 首板：当日涨停收盘、非一字、前 quiet 日内无涨停、换手 turn_lo~turn_hi(%)。按成交额排序（流动性优先）。
    次日开盘高开不超 3% 才买（引擎 buy_mode='open3'）。"""
    lu = pd.DataFrame(F.lu_close, index=F.C.index, columns=F.C.columns)
    prior = lu.shift(1).rolling(quiet, min_periods=1).max().fillna(0).astype(bool)
    ok = lu & ~prior & ~pd.DataFrame(F.yizi, index=F.C.index, columns=F.C.columns) & (F.turn >= turn_lo) & (F.turn <= turn_hi)
    return _out(F.amt.where(ok), F.U)


def pullback(F, top=0.05, m=5, shrink=0.8):
    """c 强势回踩：近20日涨幅处于股票池前 top；当日最低触及 m 日线（≤MA×1.01）且收盘守住（≥MA×0.99）；
    当日量 < 前5日均量×shrink（缩量）。按20日涨幅排序。"""
    r20 = F.C / F.C.shift(20) - 1
    rk = r20.where(F.U).rank(axis=1, pct=True)
    ma = F.ma(m)
    adjL = F.P.adjL
    ok = (rk >= 1 - top) & (adjL <= ma * 1.01) & (F.C >= ma * 0.99) & (F.V < F.vma_prev(5) * shrink)
    return _out(r20.where(ok), F.U)


def reversal(F, turn_cap=8.0, turn_lo=1.0):
    """d 短期反转+过滤：5日跌幅最大（分数=-5日收益），要求收盘在60日均线上方、换手 turn_lo~turn_cap(%)，
    且当日不是跌停收盘。"""
    r5 = F.C / F.C.shift(5) - 1
    ld = (F.r1 <= -0.095)
    ok = (F.C > F.ma(60)) & (F.turn >= turn_lo) & (F.turn <= turn_cap) & ~ld & (r5 < 0)
    return _out((-r5).where(ok), F.U)


def sector_leader(F, how="ret", min_n=5):
    """e 行业动量领涨股：当日（股票池内、成员≥min_n）等权涨幅最高的行业；
    how='ret'：该行业里成交额不低于行业中位数的股票中涨幅最大者；
    how='amt'：该行业当日上涨股票中成交额最大者（流动性龙头）。行业分类为当前东财行业（近似，见报告）。"""
    ind = F.IND.reindex(F.C.columns).fillna("").values
    codes, inv = np.unique(ind, return_inverse=True)
    valid_ind = codes != ""
    r = F.r1.values
    A = F.amt.values
    U = F.U
    out = np.full(r.shape, np.nan, dtype="float32")
    G = len(codes)
    for k in range(r.shape[0]):
        m = U[k] & np.isfinite(r[k])
        if m.sum() < 50:
            continue
        g = inv[m]
        cnt = np.bincount(g, minlength=G)
        sm = np.bincount(g, weights=r[k][m], minlength=G)
        mean = np.where((cnt >= min_n) & valid_ind, sm / np.maximum(cnt, 1), -np.inf)
        best = int(np.argmax(mean))
        if not np.isfinite(mean[best]) or mean[best] <= 0:
            continue
        idx = np.where(m & (inv == best))[0]
        if how == "ret":
            med = np.median(A[k, idx])
            idx = idx[A[k, idx] >= med]
            sc = r[k, idx]
        else:
            idx = idx[r[k, idx] > 0]
            sc = A[k, idx]
        if len(idx):
            out[k, idx] = sc
    return out
