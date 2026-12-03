"""第三轮「多因子等权 · 单只 · 月末调仓 · 跌出前5%才换」纸面账户（10 万，2026-12-04 起）。
规则与 engine3.run 一致（REPORT.md「每日执行规则」）：
- T 日收盘决策，T+1 成交；先卖后买；100 股整手；费用同 quant/broker.py（佣金0.025%最低5元、卖印花税0.05%、过户0.001%、滑点0.10%）。
- 卖出：T+1 开盘市价×(1-滑点)；停牌或开盘≤跌停价 → 顺延到下一交易日。
- 买入：限价 = T 收盘×1.02；开盘≤限价按开盘，盘中最低≤限价按限价，否则不成交；开盘≥涨停价或停牌不买。
  没成交 → 当天收盘按新的第 1 名重下。
- 空仓 → 次日买第 1 名；月末（下一交易日跨月）检查：持仓排名 ≤ 池子×5% 继续拿，否则次日开盘卖出并买新第 1 名。
- 无止损、不补仓。持仓按后复权计值（含分红，与研究口径一致）。
与回测引擎的唯一差别：卖出因跌停顺延后，回测里现金会闲置到下一个月末；这里按“空仓时次日买第1名”，卖出成交当天收盘即重下第1名。
研究观察，不构成投资建议。"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
QD = os.path.dirname(HERE)
sys.path.insert(0, QD)
import broker as B  # noqa

STATE = os.path.join(HERE, "state.json")
BUY_LIMIT = 1.02
EXIT_PCT = 0.05


def init_state():
    return {"start": "2026-12-04", "capital": 100000.0, "cash": 100000.0, "pos": None, "pending": None,
            "last_date": None, "nav": [], "trades": [],
            "rules": "单只；空仓次日限价(前收×1.02)买第1名，开盘涨停不买，未成交下一交易日按新第1名重下；"
                     "每月最后一个交易日收盘检查，持仓仍在前5%继续拿，跌出则次日开盘卖出并买新第1名；跌停顺延；无止损。"
                     "费用：佣金0.025%最低5元、卖印花税0.05%、过户0.001%、滑点0.10%。"}


def load():
    if os.path.exists(STATE):
        return json.load(open(STATE))
    return init_state()


def save(st):
    json.dump(st, open(STATE, "w"), ensure_ascii=False, indent=1, default=float)


class Book:
    """P: research2 Panel；score: 日×股 打分（已按股票池 where）；cal: 交易日历；name_of(code)->名称。"""

    def __init__(s, P, score, cal, name_of, next_td):
        s.P, s.cal, s.name_of, s.next_td = P, cal, name_of, next_td
        s.sc = score.reindex(index=P.dates, columns=P.cols)
        s.col = {c: i for i, c in enumerate(P.cols)}
        s.O, s.H, s.L, s.C, s.a, s.TS = (P.O.values, P.H.values, P.L.values, P.C.values, P.a.values, P.TS.values)

    # ---------- 排名 ----------
    def ranking(s, k):
        r = s.sc.iloc[k].dropna().sort_values(ascending=False)
        return r

    def top_affordable(s, k, cash, n=5):
        r = s.ranking(k)
        out = []
        for c in r.index:
            px = s.C[k, s.col[c]]
            if np.isfinite(px) and px * BUY_LIMIT * 100 * 1.001 <= cash:
                out.append(c)
                if len(out) >= n:
                    break
        return out, r

    def rank_of(s, k, code):
        r = s.ranking(k)
        if code not in r.index:
            return None, len(r)
        return int(list(r.index).index(code)) + 1, len(r)

    def is_rebalance(s, k):
        d = s.P.dates[k].date()
        return s.next_td(d, s.cal).month != d.month

    # ---------- 撮合 ----------
    def execute(s, st, k):
        """用第 k 日真实行情撮合 st['pending']（在 k-1 日收盘生成）。返回本日事件列表。"""
        ev = []
        pend = st.get("pending")
        if not pend:
            return ev
        d = str(s.P.dates[k].date())
        # 卖
        if pend.get("sell") and st["pos"]:
            pos = st["pos"]
            j = s.col.get(pos["code"])
            o = s.O[k, j] if j is not None else np.nan
            prev = s.C[k - 1, j] if j is not None else np.nan
            if j is None or not s.TS[k, j] or not np.isfinite(o):
                ev.append(f"{pos['name']} 停牌，卖出顺延")
            elif np.isfinite(prev) and o <= B.limit_down(prev, pos["code"][-6:]) + 0.005:
                ev.append(f"{pos['name']} 开盘跌停，卖出顺延")
            else:
                px = o * (1 - B.SLIP_STOCK)
                v = pos["shares"] * px
                f = B.fees("sell", v, pos["code"][-6:])
                st["cash"] += v - f
                st["trades"].append({"date": d, "side": "sell", "name": pos["name"], "code": pos["code"][-6:],
                                     "shares": pos["shares"], "price": round(px, 3), "fee": round(f, 2),
                                     "pnl": round(v - f - pos["cost"], 2), "ret": round((v - f) / pos["cost"] - 1, 4)})
                ev.append(f"卖出 {pos['name']} {pos['shares']}股 @{px:.3f}")
                st["pos"] = None
                pend["sell"] = None
        # 买（持仓已清空才买）
        if pend.get("buy") and st["pos"] is None:
            c = pend["buy"]
            j = s.col.get(c)
            nm = pend.get("buy_name") or s.name_of(c)
            lp = pend["limit"]
            o = s.O[k, j] if j is not None else np.nan
            l = s.L[k, j] if j is not None else np.nan
            prev = s.C[k - 1, j] if j is not None else np.nan
            px = None
            if j is None or not s.TS[k, j] or not np.isfinite(o):
                why = "停牌"
            elif np.isfinite(prev) and o >= B.limit_up(prev, c[-6:]) - 0.005:
                why = "开盘涨停"
            else:
                px = o if o <= lp else (lp if l <= lp else None)
                why = None if px is not None else f"全天最低{l:.2f}未到限价{lp:.2f}"
            if px is None:
                ev.append(f"{nm} 未成交（{why}）")
            else:
                px *= 1 + B.SLIP_STOCK
                sh = B.lots_for_value(st["cash"] / 1.0004, px)
                while sh > 0 and sh * px + B.fees("buy", sh * px, c[-6:]) > st["cash"]:
                    sh -= 100
                if sh > 0:
                    f = B.fees("buy", sh * px, c[-6:])
                    cost = sh * px + f
                    st["cash"] -= cost
                    st["pos"] = {"code": c, "name": nm, "shares": sh, "cost": round(cost, 2),
                                 "cost_per_share": round(cost / sh, 4), "buy_date": d, "a0": float(s.a[k, j])}
                    st["trades"].append({"date": d, "side": "buy", "name": nm, "code": c[-6:], "shares": sh,
                                         "price": round(px, 3), "fee": round(f, 2)})
                    ev.append(f"买入 {nm} {sh}股 @{px:.3f}")
                else:
                    ev.append(f"{nm} 资金不足一手")
        if st["pos"] is not None and pend.get("sell"):
            st["pending"] = {"sell": pend["sell"], "buy": None, "decided_on": pend.get("decided_on")}
        else:
            st["pending"] = None
        return ev

    def mark(s, st, k):
        v = 0.0
        pos = st["pos"]
        if pos:
            j = s.col[pos["code"]]
            c = s.C[k, j]
            if np.isfinite(c) and np.isfinite(s.a[k, j]):
                pos["last_close"] = round(float(c), 3)
                pos["value"] = round(pos["shares"] * c * s.a[k, j] / pos["a0"], 2)
            v = pos.get("value", pos["cost"])
        return round(st["cash"] + v, 2)

    # ---------- 决策 ----------
    def decide(s, st, k):
        """第 k 日收盘后决策，生成次日挂单。返回 (action, info)。"""
        reb = s.is_rebalance(k)
        pos = st["pos"]
        tops, r = s.top_affordable(k, st["cash"] + (pos.get("value", pos["cost"]) if pos else 0))
        n = len(r)
        thr = max(1.0, EXIT_PCT * n)
        info = {"rebalance": reb, "pool": n, "thr": thr, "holding_rank": None, "tops": tops}
        if pos:
            rk, _ = s.rank_of(k, pos["code"])
            info["holding_rank"] = rk
            pend = st.get("pending")
            if pend and pend.get("sell"):          # 跌停/停牌顺延中的卖单
                buy = next((c for c in tops if c != pos["code"]), None)
                st["pending"] = {"sell": pos["code"], "carry": True, "buy": buy, "limit": s._lim(k, buy), "buy_name": s.name_of(buy) if buy else None,
                                 "decided_on": str(s.P.dates[k].date())}
                return "switch", info
            if reb and not (rk is not None and rk <= thr):
                buy = next((c for c in tops if c != pos["code"]), None)
                st["pending"] = {"sell": pos["code"], "buy": buy, "limit": s._lim(k, buy), "buy_name": s.name_of(buy) if buy else None,
                                 "decided_on": str(s.P.dates[k].date())}
                return "switch", info
            st["pending"] = None
            return "hold", info
        if not tops:
            st["pending"] = None
            return "wait", info
        st["pending"] = {"sell": None, "buy": tops[0], "limit": s._lim(k, tops[0]), "buy_name": s.name_of(tops[0]),
                         "decided_on": str(s.P.dates[k].date())}
        return "buy", info

    def _lim(s, k, c):
        if c is None:
            return None
        return round(float(s.C[k, s.col[c]]) * BUY_LIMIT, 2)
