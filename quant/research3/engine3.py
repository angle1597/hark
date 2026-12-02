"""第三轮撮合（在 research2/engine.py 的 run_rank 基础上改，原文件不动）：
- T 日收盘决策（只用 ≤T 数据），T+1 成交；先卖后买；100 股整手；费用/滑点复用 quant/broker.py。
- 卖出：T+1 开盘市价；开盘即跌停（开盘价≤跌停价）视为卖不出，次日再卖。
- 买入：限价 = T 日收盘 × 1.02；开盘≤限价按开盘，盘中最低≤限价按限价，否则不成交；开盘即涨停（≥涨停价）一律视为买不进。
  未成交 → 下一交易日收盘按当日最新排名重新挑（与每日执行规则一致）。
- 股票池：Panel.universe()（主板、非ST、上市≥120日、当日成交额≥1亿、正常交易）且当日收盘≥2 元。
- 持仓按后复权计值（分红再投资）；退市股持有到最后交易日按最后收盘清算（偏乐观，见报告）。
- 额外记录成交额（算换手）与每笔往返收益。"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
QD = os.path.dirname(HERE)
sys.path.insert(0, QD)
sys.path.insert(0, os.path.join(QD, "research2"))
import broker as B  # noqa
from engine import fee, stats  # noqa  复用 research2 的费用与统计

BUY_LIMIT = 1.02


def rebal_mask(dates, freq):
    ds = pd.Series(dates)
    if freq == "D":
        return np.ones(len(ds), bool)
    key = ds.dt.to_period("M") if freq == "M" else ds.dt.to_period("W")
    return (key != key.shift(-1)).values


class Strat:
    def __init__(s, P, U, score, freq, exit_pct):
        sc = score.reindex(index=P.dates, columns=P.cols).where(U)
        s.sc = sc.values.astype("float32")
        s.reb = rebal_mask(P.dates, freq)
        s.exit_pct = exit_pct
        s.n = np.isfinite(s.sc).sum(1)
        s.rk = {}

    def rank_row(s, k):
        if k not in s.rk:
            s.rk[k] = pd.Series(s.sc[k]).rank(ascending=False, method="first").values
        return s.rk[k]


def run(P, st, k0, k1, maxn, cap=100000.0, mfilter=None):
    Ov, Hv, Lv, Cv = P.O.values, P.H.values, P.L.values, P.C.values
    a, TS = P.a.values, P.TS.values
    lastv = P.C.notna().values[::-1].argmax(0)
    lastk = len(P.dates) - 1 - lastv
    cols = P.cols
    cash, pos, rounds, navs = cap, {}, [], []
    psell, pbuy = set(), []
    val = {}
    traded = [0.0]
    need = [False]

    def nav_now():
        return cash + sum(val[j] for j in pos)

    def sell(j, k, px_raw):
        nonlocal cash
        p = pos.pop(j)
        v = p["u"] * px_raw * a[k, j] / p["a0"]
        f = fee("sell", v, False)
        cash += v - f
        traded[0] += v
        val.pop(j, None)
        rounds.append({"code": cols[j], "entry": P.dates[p["k"]].date(), "exit": P.dates[k].date(),
                       "ret": (v - f) / p["cost"] - 1, "pnl": v - f - p["cost"]})

    def decide(k, buy_only=False):
        if mfilter is not None and mfilter[k]:
            psell.update(pos.keys())
            return
        if not (st.reb[k] or buy_only):
            return
        r = st.rank_row(k)
        nav = nav_now()
        budget = nav / maxn
        order = np.argsort(np.where(np.isfinite(r), r, 1e9))[: maxn + 80]
        ok = [j for j in order if np.isfinite(r[j]) and (j in pos or Cv[k, j] * BUY_LIMIT * 100 * 1.001 <= budget)]
        target = ok[:maxn]
        if not buy_only:
            thr = None if st.exit_pct is None else max(maxn, st.exit_pct * st.n[k])
            for j in pos:
                keep = (j in target) if thr is None else (np.isfinite(r[j]) and r[j] <= thr)
                if not keep:
                    psell.add(j)
        free = maxn - (len(pos) - len(psell))
        for j in ok:
            if free <= 0:
                break
            if j in pos:
                if j in psell and j in target:
                    psell.discard(j)
                    free -= 1
                continue
            pbuy.append(j)
            free -= 1

    decide(k0 - 1)
    for k in range(k0, k1 + 1):
        for j in list(psell):
            if j not in pos:
                psell.discard(j)
                continue
            if not TS[k, j]:
                continue
            o = Ov[k, j]
            prev = Cv[k - 1, j] if np.isfinite(Cv[k - 1, j]) else o
            if o <= B.limit_down(prev, cols[j][-6:]) + 0.005:
                continue
            sell(j, k, o * (1 - B.SLIP_STOCK))
            psell.discard(j)
        for j in list(pos):
            if k > lastk[j]:
                kk = lastk[j]
                sell(j, kk, Cv[kk, j])
                psell.discard(j)
        nav_prev = nav_now()
        unfilled = False
        for j in pbuy:
            if len(pos) >= maxn:
                break
            if not TS[k, j]:
                unfilled = True
                continue
            o, l = Ov[k, j], Lv[k, j]
            prev = Cv[k - 1, j]
            if not np.isfinite(prev) or o >= B.limit_up(prev, cols[j][-6:]) - 0.005:
                unfilled = True
                continue
            lp = prev * BUY_LIMIT
            px = o if o <= lp else (lp if l <= lp else None)
            if px is None:
                unfilled = True
                continue
            px *= 1 + B.SLIP_STOCK
            alloc = cash if maxn == 1 else min(cash, nav_prev / maxn)
            sh = B.lots_for_value(alloc / 1.0004, px)
            while sh > 0 and sh * px + fee("buy", sh * px, False) > cash:
                sh -= 100
            if sh <= 0:
                continue
            cost = sh * px + fee("buy", sh * px, False)
            cash -= cost
            traded[0] += sh * px
            pos[j] = {"u": float(sh), "a0": a[k, j], "cost": cost, "k": k}
        pbuy.clear()
        for j, p in pos.items():
            if np.isfinite(Cv[k, j]):
                val[j] = p["u"] * Cv[k, j] * a[k, j] / p["a0"]
            elif j not in val:
                val[j] = p["cost"]
        navs.append(nav_now())
        if k < k1:
            decide(k)
            if unfilled and not pbuy and len(pos) - len(psell) < maxn:
                decide(k, buy_only=True)
    return pd.Series(navs, index=P.dates[k0:k1 + 1]), rounds, traded[0]
