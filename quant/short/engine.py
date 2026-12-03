"""短线单只撮合引擎（每个策略同一时间只持一只，10 万本金，100 股整手）。
时序（第 t 日）：
 1. 开盘：执行 t-1 收盘生成的卖单（开盘价×(1-滑点)）；停牌/一字跌停 → 顺延；开盘跌停但非一字 → 按当日收盘价卖出（保守）。
 2. 盘中：持仓非当日买入（T+1）时检查止损/止盈：开盘已越过止损/止盈价按开盘价成交，否则最低价≤止损价按止损价、
    最高价≥止盈价按止盈价成交；同一天两者都触及按止损算（保守）。一字跌停/停牌不能卖。
 3. 开盘买入：执行 t-1 收盘生成的买单（空仓才买）。限价 = 前收×1.02：开盘≤限价按开盘价，盘中最低≤限价按限价，
    否则不成交；buy_mode='open3'（首板策略）只在开盘≤前收×1.03 时按开盘价买，否则放弃。开盘涨停/一字/停牌不买。
 4. 收盘：计值；持仓满 max_hold 日、跌破5日线（可选）、大盘择时转弱（可选）→ 次日开盘卖；
    空仓（或已挂卖单）且择时允许 → 选当日信号分数最高、买得起的一只，次日挂买单。未成交不追，次日重新按信号选。
费用：佣金0.025%最低5元、卖印花税0.05%、过户0.001%（quant/broker.py），滑点按 0.15%/边。
价格：撮合比较用后复权价（含分红送转），股数用不复权价算整手。退市股持有到最后一个交易日按最后收盘清算（偏乐观）。"""
import os
import sys

import numpy as np
import pandas as pd

QD = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, QD)
import broker as B  # noqa

SLIP = 0.0015
LIMIT_PCT = 0.095          # 主板涨跌停判定（后复权涨跌幅，留出除权/四舍五入余量）


def fee(side, value):
    f = max(value * B.COMMISSION, B.COMMISSION_MIN) + value * B.TRANSFER
    if side == "sell":
        f += value * B.STAMP_SELL
    return f


class Mkt:
    """把 Panel 转成 numpy，供多次回测复用。"""

    def __init__(s, P):
        s.dates = P.dates
        s.cols = P.cols
        s.O, s.H, s.L, s.C = (P.adjO.values.astype("float64"), P.adjH.values.astype("float64"),
                              P.adjL.values.astype("float64"), P.adjC.values.astype("float64"))
        s.a = P.a.values.astype("float64")
        s.rawC = P.C.values.astype("float64")
        s.TS = P.TS.values
        valid = np.isfinite(s.C)
        s.lastk = len(s.dates) - 1 - valid[::-1].argmax(0)
        s.Cprev = np.vstack([np.full((1, s.C.shape[1]), np.nan), s.C[:-1]])
        # 前一有效收盘（停牌后复牌用）
        s.Cprev_ff = pd.DataFrame(s.C).ffill().shift(1).values
        s.ma5 = pd.DataFrame(s.C).rolling(5, min_periods=5).mean().values
        s.hs = P.hs.values.astype("float64")
        s.hs_ma = {n: pd.Series(s.hs).rolling(n, min_periods=n).mean().values for n in (20, 60)}


def topk(score, k=5):
    """每天分数前 k 的列号（-1 补位）。"""
    sc = np.where(np.isfinite(score), score, -np.inf)
    n = sc.shape[1]
    kk = min(k, n)
    idx = np.argpartition(-sc, kk - 1, axis=1)[:, :kk]
    vals = np.take_along_axis(sc, idx, 1)
    o = np.argsort(-vals, axis=1)
    idx = np.take_along_axis(idx, o, 1)
    vals = np.take_along_axis(vals, o, 1)
    idx[~np.isfinite(vals)] = -1
    return idx


def run(M, tops, k0, k1, max_hold=5, sl=None, tp=None, ma5_exit=False, timing=None, buy_mode="limit2", cap=100000.0, cost=True, final=False):
    """cost=False：零费用零滑点（只用于诊断信号本身有没有优势）。
    final=True：最后一天收盘也决策，并额外返回期末状态（纸面账户用）。"""
    O, H, L, C, a, TS = M.O, M.H, M.L, M.C, M.a, M.TS
    SLIP = globals()["SLIP"] if cost else 0.0
    fee = globals()["fee"] if cost else (lambda side, v: 0.0)
    cash = cap
    pos = None            # dict(j, sh, px(后复权成交价), val0(买入金额), b(买入日序号), cost)
    psell = False
    pbuy = None
    navs, trades = [], []

    def sell(k, px_adj, why):
        nonlocal cash, pos
        v = pos["val0"] * px_adj / pos["px"]
        f = fee("sell", v)
        cash += v - f
        j = pos["j"]
        kk = min(k, M.lastk[j])
        trades.append({"j": j, "buy": pos["b"], "sell": k, "ret": (v - f) / pos["cost"] - 1,
                       "days": k - pos["b"], "why": why, "sh": pos["sh"], "bpx": pos["px"] / a[pos["b"], j],
                       "spx": px_adj / a[kk, j], "pnl": v - f - pos["cost"]})
        pos = None

    for k in range(k0, k1 + 1):
        # 1 开盘卖
        if pos is not None and psell:
            j = pos["j"]
            if k > M.lastk[j]:
                sell(k, C[M.lastk[j], j], "退市清算")
                psell = False
            elif TS[k, j] and np.isfinite(O[k, j]):
                pc = M.Cprev_ff[k, j]
                dn = O[k, j] <= pc * (1 - LIMIT_PCT)
                if dn and O[k, j] == H[k, j] == L[k, j]:
                    pass                                    # 一字跌停：顺延
                elif dn:
                    sell(k, C[k, j] * (1 - SLIP), "开盘跌停→收盘卖")
                    psell = False
                else:
                    sell(k, O[k, j] * (1 - SLIP), "开盘卖")
                    psell = False
        # 2 盘中止损/止盈（T+1）
        if pos is not None and not psell and k > pos["b"] and (sl or tp):
            j = pos["j"]
            if k > M.lastk[j]:
                sell(k, C[M.lastk[j], j], "退市清算")
            elif TS[k, j] and np.isfinite(O[k, j]):
                pc = M.Cprev_ff[k, j]
                o, h, l = O[k, j], H[k, j], L[k, j]
                yz_dn = (o == h == l) and o <= pc * (1 - LIMIT_PCT)
                sp = pos["px"] * (1 - sl) if sl else -1
                tpp = pos["px"] * (1 + tp) if tp else np.inf
                if sl and l <= sp and not yz_dn:
                    if o <= sp:
                        px = C[k, j] if o <= pc * (1 - LIMIT_PCT) else o     # 开盘跌停非一字→收盘
                        sell(k, px * (1 - SLIP), "止损(跳空)")
                    else:
                        sell(k, sp * (1 - SLIP), "止损")
                elif sl and yz_dn and l <= sp:
                    psell = True                                    # 一字跌停卖不出，次日开盘再卖
                elif tp and h >= tpp:
                    sell(k, max(o, tpp) * (1 - SLIP), "止盈")
        # 3 开盘买
        if pbuy is not None and pos is None and not psell:
            j = pbuy
            px = None
            if k <= M.lastk[j] and TS[k, j] and np.isfinite(O[k, j]):
                pc = M.Cprev[k, j]
                o, h, l = O[k, j], H[k, j], L[k, j]
                if np.isfinite(pc) and o < pc * (1 + LIMIT_PCT) and not (o == h == l):
                    if buy_mode == "open3":
                        px = o if o <= pc * 1.03 else None
                    else:
                        lp = pc * 1.02
                        px = o if o <= lp else (lp if l <= lp else None)
            if px is not None:
                px *= 1 + SLIP
                raw = px / a[k, j]
                sh = int(cash / 1.0004 / raw / 100) * 100
                while sh > 0 and sh * raw + fee("buy", sh * raw) > cash:
                    sh -= 100
                if sh > 0:
                    v = sh * raw
                    f = fee("buy", v)
                    cash -= v + f
                    pos = {"j": j, "sh": sh, "px": px, "val0": v, "b": k, "cost": v + f}
        pbuy = None
        # 4 收盘
        nav = cash
        if pos is not None:
            j = pos["j"]
            cj = C[min(k, M.lastk[j]), j]
            if not np.isfinite(cj):
                cj = M.Cprev_ff[k, j]
            nav += pos["val0"] * cj / pos["px"]
        navs.append(nav)
        weak = False
        if timing:
            mv = M.hs_ma[timing][k]
            weak = bool(np.isfinite(mv) and M.hs[k] < mv)
        if pos is not None and not psell:
            j = pos["j"]
            held = k - pos["b"] + 1
            if k >= M.lastk[j] and k < len(M.dates) - 1:      # 该股之后再无行情（退市）
                psell = True
            elif held >= max_hold or weak:
                psell = True
            elif ma5_exit and k > pos["b"] - 1 and np.isfinite(M.ma5[k, j]) and C[k, j] < M.ma5[k, j]:
                psell = True
        if (k < k1 or final) and not weak and (pos is None or psell):
            # 卖单当天若卖不出不会买（见步骤 3）；买得起：100 股×前收×1.02 ≤ 现金(含将卖出的持仓)
            budget = nav
            for j in tops[k]:
                if j < 0:
                    break
                if pos is not None and j == pos["j"]:
                    continue
                rc = M.rawC[k, j]
                if np.isfinite(rc) and rc * 1.03 * 100 * 1.001 <= budget:
                    pbuy = int(j)
                    break
    nv = pd.Series(navs, index=M.dates[k0:k1 + 1])
    tr = pd.DataFrame(trades)
    if final:
        return nv, tr, {"pos": pos, "psell": psell, "pbuy": pbuy, "cash": cash, "weak": weak}
    return nv, tr


def metrics(nv, tr):
    v = nv.values
    days = (nv.index[-1] - nv.index[0]).days
    yrs = max(days / 365.25, 1e-9)
    ann = (v[-1] / v[0]) ** (1 / yrs) - 1
    mdd = float((v / np.maximum.accumulate(v) - 1).min())
    out = {"ann": ann, "mdd": mdd, "total": v[-1] / v[0] - 1, "n": int(len(tr))}
    if len(tr):
        r = tr["ret"].values
        w, l = r[r > 0], r[r <= 0]
        out["win"] = float((r > 0).mean())
        out["avg_days"] = float(tr["days"].mean())
        out["pl_ratio"] = float(w.mean() / -l.mean()) if len(w) and len(l) and l.mean() < 0 else np.nan
        best = np.sort(r)[-5:]
        adj = v[-1] / v[0] / np.prod(1 + best)
        out["ann_ex5"] = adj ** (1 / yrs) - 1
    else:
        out.update(win=np.nan, avg_days=np.nan, pl_ratio=np.nan, ann_ex5=np.nan)
    yr = nv.groupby(nv.index.year).last()
    first = nv.iloc[0]
    prev = pd.concat([pd.Series([first], index=[yr.index[0] - 1]), yr]).shift(1).dropna()
    out["yearly"] = {int(y): float(yr[y] / prev[y] - 1) for y in yr.index}
    return out
