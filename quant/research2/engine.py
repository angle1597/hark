"""第二轮撮合：T 日收盘后决策（只用 ≤T 数据），T+1 开盘市价成交；先卖后买；100 股整手；
费用与一字板规则复用 quant/broker.py（佣金0.025%最低5元、卖出印花0.05%、过户0.001%、股票滑点0.10%；ETF 免印花、滑点0.03%）。
持仓按后复权计值（分红再投资）；退市股持有到最后一个交易日按最后收盘强制清算（保守口径见报告）。
行业指数代理 ETF：只有收盘价，T 日信号 → T+1 收盘成交，按 ETF 费率，不受整手限制。"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import broker as B  # noqa


def fee(side, v, etf):
    f = max(v * B.COMMISSION, B.COMMISSION_MIN) + v * B.TRANSFER
    if side == "sell" and not etf:
        f += v * B.STAMP_SELL
    return f


class RankStrat:
    """截面打分型：在调仓日按分数取前 maxn；持仓排名跌出阈值才卖（exit_pct=None 表示跌出前 maxn 就卖）。"""
    def __init__(s, P, score, freq, exit_pct):
        U = P.universe()
        sc = score.reindex(index=P.dates, columns=P.cols).where(U)
        s.reb = P.rebal_mask(freq)
        s.sc = sc.values.astype("float32")
        s.exit_pct = exit_pct
        s.n = np.isfinite(s.sc).sum(1)
        s.rk = {}

    def rank_row(s, k):
        if k not in s.rk:
            r = pd.Series(s.sc[k]).rank(ascending=False).values
            s.rk[k] = r
        return s.rk[k]


def run_rank(P, st, k0, k1, maxn, cap=100000.0, mfilter=None):
    """返回 (nav Series, rounds list)。mfilter: bool 数组，T 日为 True 表示大盘弱，次日清仓且不买。"""
    Ov, Hv, Lv, Cv = P.O.values, P.H.values, P.L.values, P.C.values
    adjC, a = P.adjC.values, P.a.values
    TS = P.TS.values
    lastv = P.C.notna().values[::-1].argmax(0)
    lastk = len(P.dates) - 1 - lastv
    delisted = set(P.meta.loc[P.meta["status"] == "0", "code"])
    cols = P.cols
    cash, pos, rounds, navs = cap, {}, [], []
    psell, pbuy = set(), []
    lastadj = {}

    def nav_now():
        return cash + sum(p["u"] * lastadj[j] for j, p in pos.items())

    def sell(j, k, px_raw):
        nonlocal cash
        p = pos.pop(j)
        v = p["u"] * px_raw * a[k, j] / p["a0"]
        f = fee("sell", v, False)
        cash += v - f
        rounds.append({"code": cols[j], "entry": P.dates[p["k"]].date(), "exit": P.dates[k].date(),
                       "ret": (v - f) / p["cost"] - 1})

    def decide(k):
        weak = mfilter is not None and mfilter[k]
        if weak:
            psell.update(pos.keys())
            return
        if not st.reb[k]:
            return
        r = st.rank_row(k)
        nav = nav_now() if pos or cash > 0 else cap
        budget = nav / maxn
        order = np.argsort(np.where(np.isfinite(r), r, 1e9))[: maxn + 60]
        # 只考虑 100 股买得起的（10 万本金下高价股买不起一手）；已持有的不受此限
        ok = [j for j in order if np.isfinite(r[j]) and (j in pos or Cv[k, j] * 100 * 1.002 <= budget)]
        target = ok[:maxn]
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
                    psell.discard(j); free -= 1
                continue
            pbuy.append(j); free -= 1

    decide(k0 - 1)
    for k in range(k0, k1 + 1):
        nav_prev = nav_now()
        for j in list(psell):
            if j not in pos:
                psell.discard(j); continue
            if not TS[k, j]:
                continue
            o, h, l = Ov[k, j], Hv[k, j], Lv[k, j]
            prev = Cv[k - 1, j] if np.isfinite(Cv[k - 1, j]) else o
            px, _ = B.fill_price({"code": cols[j][-6:], "side": "sell", "type": "market"}, {"open": o, "high": h, "low": l}, prev)
            if px is None:
                continue
            sell(j, k, px); psell.discard(j)
        # 退市/数据终止：最后交易日之后仍持有 → 按最后收盘清算（退市股后续三板价值按此近似，偏乐观）
        for j in list(pos):
            if k > lastk[j]:
                kk = lastk[j]
                sell(j, kk, Cv[kk, j]); psell.discard(j)
        for j in pbuy:
            if len(pos) >= maxn or not TS[k, j]:
                continue
            o, h, l = Ov[k, j], Hv[k, j], Lv[k, j]
            prev = Cv[k - 1, j] if np.isfinite(Cv[k - 1, j]) else o
            px, _ = B.fill_price({"code": cols[j][-6:], "side": "buy", "type": "market"}, {"open": o, "high": h, "low": l}, prev)
            if px is None:
                continue
            alloc = cash if maxn == 1 else min(cash, nav_prev / maxn)
            sh = B.lots_for_value(alloc / 1.0004, px)
            while sh > 0 and sh * px + fee("buy", sh * px, False) > cash:
                sh -= 100
            if sh <= 0:
                continue
            cost = sh * px + fee("buy", sh * px, False)
            cash -= cost
            pos[j] = {"u": float(sh), "a0": a[k, j], "cost": cost, "k": k}  # u=买入股数；送转/分红用 a_t/a0 折算
            lastadj[j] = Cv[k, j] * 1.0
        pbuy.clear()
        for j, p in pos.items():
            if np.isfinite(adjC[k, j]):
                # 以买入日系数折算：价值 = 股数 * close_t * a_t / a_buy
                lastadj[j] = Cv[k, j] * a[k, j] / p["a0"]
        navs.append(nav_now())
        if k < k1:
            decide(k)
    return pd.Series(navs, index=P.dates[k0:k1 + 1]), rounds


class SigStrat:
    """信号型（TA-32 行业指数代理 ETF）：entry/exit/score 为 DataFrame（日×指数）。"""
    def __init__(s, entry, exitm, score):
        s.E, s.X, s.S = entry.values, exitm.values, score.values
        s.cols = list(entry.columns)


def run_sig(P, px, st, k0, k1, maxn, cap=100000.0, mfilter=None):
    Pv = px.values
    cash, pos, rounds, navs = cap, {}, [], []
    psell, pbuy = set(), []

    def nav_now(k):
        return cash + sum(p["u"] * Pv[k, j] for j, p in pos.items())

    def decide(k):
        if mfilter is not None and mfilter[k]:
            psell.update(pos.keys()); return
        for j in pos:
            if st.X[k, j]:
                psell.add(j)
        free = maxn - (len(pos) - len(psell))
        js = np.where(st.E[k] & np.isfinite(Pv[k]))[0]
        js = js[np.argsort(-np.nan_to_num(st.S[k, js], nan=-1e9))]
        for j in js:
            if free <= 0:
                break
            if j in pos:
                continue
            pbuy.append(j); free -= 1

    decide(k0 - 1)
    for k in range(k0, k1 + 1):
        nav_prev = nav_now(k - 1)
        for j in list(psell):
            p = pos.pop(j)
            v = p["u"] * Pv[k, j] * (1 - B.SLIP_ETF)
            f = fee("sell", v, True)
            cash += v - f
            rounds.append({"code": st.cols[j], "entry": P.dates[p["k"]].date(), "exit": P.dates[k].date(), "ret": (v - f) / p["cost"] - 1})
        psell.clear()
        for j in pbuy:
            if len(pos) >= maxn:
                break
            alloc = cash if maxn == 1 else min(cash, nav_prev / maxn)
            pxb = Pv[k, j] * (1 + B.SLIP_ETF)
            v = alloc / 1.0004
            cost = v + fee("buy", v, True)
            if cost > cash:
                v = (cash - 5) / 1.0003; cost = v + fee("buy", v, True)
            if v <= 0:
                continue
            cash -= cost
            pos[j] = {"u": v / pxb, "cost": cost, "k": k}
        pbuy.clear()
        navs.append(nav_now(k))
        if k < k1:
            decide(k)
    return pd.Series(navs, index=P.dates[k0:k1 + 1]), rounds


def stats(nv):
    v = np.maximum(nv.values.astype(float), 1e-9)
    r = np.diff(v) / v[:-1]
    n = len(v)
    return {"total": v[-1] / v[0] - 1, "ann": (v[-1] / v[0]) ** (244 / max(n - 1, 1)) - 1,
            "mdd": (v / np.maximum.accumulate(v) - 1).min(),
            "sharpe": (r.mean() / r.std() * np.sqrt(244)) if r.std() > 0 else 0.0}
