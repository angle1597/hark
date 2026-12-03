"""短线纸面账户（10 万，自 2026-12-04 起）。
做法：每次运行都用 engine.run 从开户前一交易日收盘（首次决策）一路模拟到最新收盘（final=True），
保证纸面规则与回测逐字一致；结果写 state.json（持仓、挂单、逐日净值、成交）。
研究观察，不构成投资建议。"""
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "state.json")
START = "2026-12-04"
CAPITAL = 100000.0


def load():
    if os.path.exists(STATE):
        return json.load(open(STATE))
    return {"start": START, "capital": CAPITAL}


def save(st):
    json.dump(st, open(STATE, "w"), ensure_ascii=False, indent=1, default=lambda x: x.item() if hasattr(x, "item") else str(x))


def simulate(EN, M, tops, k_first, k_last, ex, buy_mode, name_of, rules):
    """k_first = 开户前一交易日（只决策，不成交）。返回 state dict 与期末引擎状态。"""
    kw = {k: v for k, v in ex.items() if v is not None}
    nv, tr, fin = EN.run(M, tops, k_first, k_last, buy_mode=buy_mode, cap=CAPITAL, final=True, **kw)
    d = lambda k: str(M.dates[k].date())  # noqa
    trades = []
    for _, t in tr.iterrows():
        c = M.cols[int(t["j"])]
        trades.append({"buy_date": d(int(t["buy"])), "sell_date": d(int(t["sell"])), "name": name_of(c), "code": c[-6:],
                       "shares": int(t["sh"]), "buy_price": round(float(t["bpx"]), 3), "sell_price": round(float(t["spx"]), 3),
                       "pnl": round(float(t["pnl"]), 2), "ret": round(float(t["ret"]), 4), "days": int(t["days"]), "why": t["why"]})
    pos = fin["pos"]
    k = k_last
    P = None
    if pos is not None:
        j = pos["j"]
        c = M.cols[j]
        kk = min(k, M.lastk[j])
        P = {"code": c, "name": name_of(c), "shares": int(pos["sh"]), "buy_date": d(pos["b"]),
             "cost_per_share": round(pos["cost"] / pos["sh"], 3),
             "buy_price": round(pos["px"] / M.a[pos["b"], j], 3),
             "holding_days": int(k - pos["b"] + 1),
             "last_close": round(float(M.rawC[kk, j]), 3),
             "stop_price": round(pos["px"] * (1 - ex["sl"]) / M.a[kk, j], 2) if ex.get("sl") else None,
             "take_profit_price": round(pos["px"] * (1 + ex["tp"]) / M.a[kk, j], 2) if ex.get("tp") else None,
             "value": round(float(nv.iloc[-1] - fin["cash"]), 2)}
    pend = None
    if fin["psell"] or fin["pbuy"] is not None:
        pend = {"sell": P["code"] if (fin["psell"] and P) else None, "buy": None, "limit": None, "buy_name": None,
                "decided_on": d(k)}
        if fin["pbuy"] is not None:
            c = M.cols[fin["pbuy"]]
            pend.update(buy=c, buy_name=name_of(c), limit=round(float(M.rawC[k, fin["pbuy"]]) * 1.02, 2))
    navs = [{"date": str(i.date()), "nav": round(float(v), 2), "hs300": round(float(M.hs[k_first + n]), 2)}
            for n, (i, v) in enumerate(nv.items())]
    st = {"start": START, "capital": CAPITAL, "cash": round(float(fin["cash"]), 2), "pos": P, "pending": pend,
          "last_date": d(k), "market_weak": bool(fin["weak"]), "nav": navs, "trades": trades, "rules": rules}
    return st
