"""统一组合撮合：沿用 quant/broker.py 的费用、滑点、一字板规则。
信号在 T 日收盘后生成（只用 ≤T 的数据），T+1 开盘市价成交；先卖后买；T+1 由「次日才卖」天然满足。
口径 a：10 万，同时只持 1 只，满仓。口径 b：100 万，等权最多 5 只（每只≈净值/5）。"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import broker as B  # noqa

MODES = {"a": dict(cap=100000, maxn=1), "b": dict(cap=1000000, maxn=5)}


class Sig:
    """把策略输出整理成 numpy，便于逐日取用。"""
    def __init__(s, x, out):
        s.x, s.o = x, out
        s.monthly = out.get("monthly", False)
        sc = out["score"]
        s.cols = list(sc.columns)
        s.ci = {c: i for i, c in enumerate(s.cols)}
        s.score = sc.reindex(x.dates).values.astype(np.float32)
        if s.monthly:
            U = x.universe()[s.cols].values
            s.U = U
            s.score = None
            sc2 = np.where(U, sc.reindex(x.dates).values, np.nan)
            s.rank = pd.DataFrame(sc2).rank(1, ascending=False).values.astype(np.float32)
            s.n = U.sum(1)
            s.me = x.month_end()
        else:
            s.entry = out["entry"].reindex(x.dates).fillna(False).values.astype(bool)
            if out.get("etf"):
                s.U = np.isfinite(x.C[s.cols].values)
            else:
                s.U = x.universe()[s.cols].values
            ex = out.get("exit")
            s.exit = ex.reindex(x.dates).fillna(False).values.astype(bool) if ex is not None else None
            lv = out.get("level")
            s.level = lv.reindex(x.dates).values.astype(np.float32) if lv is not None else None
            l2 = out.get("lvl2")
            s.lvl2 = l2.reindex(x.dates).values.astype(np.float32) if l2 is not None else None
            s.N = out["N"].values.astype(np.float32) if "N" in out else None
        s.rule = out.get("exit_rule")
        key = tuple(s.cols)
        s.Cm = x.cache(("Cm", key), lambda: x.C[s.cols].values)
        s.Vm = x.cache(("Vm", key), lambda: x.V[s.cols].values)

    def candidates(s, k, maxn):
        if s.monthly:
            if not s.me[k]:
                return []
            r = s.rank[k]
            top = s.o.get("top_max")
            ok = np.where(np.isfinite(r) & (r <= maxn))[0]
            return [s.cols[j] for j in ok[np.argsort(r[ok])]]
        e = s.entry[k] & s.U[k]
        js = np.where(e)[0]
        if not len(js):
            return []
        sc = np.nan_to_num(s.score[k, js], nan=-1e18)
        return [s.cols[j] for j in js[np.argsort(-sc)]]

    def should_exit(s, k, c, pos, maxn):
        j = s.ci[c]
        C = s.Cm[k, j]
        if s.monthly:
            if not s.me[k]:
                return False
            r = s.rank[k, j]
            thr = s.o["exit_pct"] * s.n[k] if "exit_pct" in s.o else maxn
            return not (np.isfinite(r) and r <= thr)
        if s.exit is not None and s.exit[k, j]:
            return True
        sk = pos["sig_k"]
        if s.rule in ("close_below_level", "close_le_level", "close_below_level_or_exit") and s.level is not None:
            lv = s.level[sk, j]
            if np.isfinite(lv) and (C < lv if s.rule != "close_le_level" else C <= lv):
                return True
        if s.rule == "turtle":
            N = s.N[sk, j]
            if np.isfinite(N) and C < pos["px"] - 2 * N:
                return True
        if s.rule == "ta51":
            lv, gv = s.level[sk, j], s.lvl2[sk, j]
            if np.isfinite(lv) and C < lv and s.Vm[k, j] >= 0.8 * gv:
                return True
        return False


def run(x, sig, k0, k1, mode, improved=False, hs_ma60_below=None):
    cfg = MODES[mode]
    maxn = min(cfg["maxn"], sig.o.get("max_override", cfg["maxn"]))
    cash = float(cfg["cap"])
    pos = {}
    psell, pbuy = set(), []
    O, H, L, C = x.O, x.H, x.L, x.C
    Ov, Hv, Lv, Cv = O.values, H.values, L.values, C.values
    col = {c: i for i, c in enumerate(C.columns)}
    navs, rounds, fills = [], [], 0
    last = {}

    def px_of(c, k, side):
        j = col[c]
        o, h, l = Ov[k, j], Hv[k, j], Lv[k, j]
        if not np.isfinite(o):
            return None
        prev = Cv[k - 1, j] if k > 0 and np.isfinite(Cv[k - 1, j]) else o
        p, _ = B.fill_price({"code": c, "side": side, "type": "market"}, {"open": o, "high": h, "low": l}, prev)
        return p

    def decide(k):
        nav = cash + sum(p["sh"] * last.get(c, p["px"]) for c, p in pos.items())
        for c, p in pos.items():
            if c in psell:
                continue
            if sig.should_exit(k, c, p, maxn):
                psell.add(c); continue
            if improved:
                if Cv[k, col[c]] <= p["px"] * 0.92 or hs_ma60_below[k]:
                    psell.add(c)
        if improved and hs_ma60_below[k]:
            return
        free = maxn - (len(pos) - len(psell))
        if free <= 0:
            return
        for c in sig.candidates(k, maxn):
            if free <= 0:
                break
            if c in pos and c not in psell:
                continue
            if c in pos:  # 本日待卖又入选：取消卖出
                psell.discard(c); free -= 1; continue
            pbuy.append(c); free -= 1
        return nav

    # 期初前一日收盘做第一次决策
    decide(k0 - 1) if k0 > 0 else None
    for k in range(k0, k1 + 1):
        nav_prev = cash + sum(p["sh"] * last.get(c, p["px"]) for c, p in pos.items())
        for c in list(psell):
            p = pos.get(c)
            if p is None:
                psell.discard(c); continue
            px = px_of(c, k, "sell")
            if px is None:
                continue  # 停牌/一字跌停，次日再卖
            v = p["sh"] * px
            cash += v - B.fees("sell", v, c)
            fills += 1
            rounds.append({"code": c, "entry": str(x.dates[p["k"]]), "exit": str(x.dates[k]),
                           "ret": (v - B.fees("sell", v, c)) / p["cost"] - 1})
            del pos[c]; psell.discard(c)
        for c in pbuy:
            if len(pos) >= maxn:
                break
            px = px_of(c, k, "buy")
            if px is None:
                continue
            alloc = cash if maxn == 1 else min(cash, nav_prev / maxn)
            sh = B.lots_for_value(alloc / 1.0004, px)
            while sh > 0 and sh * px + B.fees("buy", sh * px, c) > cash:
                sh -= 100
            if sh <= 0:
                continue
            cost = sh * px + B.fees("buy", sh * px, c)
            cash -= cost
            fills += 1
            pos[c] = {"sh": sh, "px": px, "cost": cost, "k": k, "sig_k": k - 1}
        pbuy.clear()
        for c in pos:
            v = Cv[k, col[c]]
            if np.isfinite(v):
                last[c] = v
        nav = cash + sum(p["sh"] * last.get(c, p["px"]) for c, p in pos.items())
        navs.append(nav)
        if k < k1:
            decide(k)
    nv = pd.Series(navs, index=x.dates[k0:k1 + 1])
    return nv, rounds, fills, len(pos)


def stats(nv, rounds=None, fills=None):
    v = nv.values.astype(float)
    r = np.diff(v) / v[:-1]
    n = len(v)
    out = {
        "total_return": v[-1] / v[0] - 1,
        "annualized": (v[-1] / v[0]) ** (244 / max(n - 1, 1)) - 1,
        "max_drawdown": (v / np.maximum.accumulate(v) - 1).min(),
        "sharpe": (r.mean() / r.std() * np.sqrt(244)) if r.std() > 0 else 0.0,
    }
    if rounds is not None:
        out["round_trips"] = len(rounds)
        out["win_rate"] = (np.mean([z["ret"] > 0 for z in rounds]) if rounds else np.nan)
        out["avg_trade"] = (np.mean([z["ret"] for z in rounds]) if rounds else np.nan)
        out["fills"] = fills
    return out
