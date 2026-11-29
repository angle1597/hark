"""撮合与费用：总纲 v1.1 §3（替换原第六节）+ 第八节判罚。"""
import math

COMMISSION = 0.00025
COMMISSION_MIN = 5.0
TRANSFER = 0.00001
STAMP_SELL = 0.0005          # 仅 A 股，ETF 免
SLIP_STOCK = 0.0010
SLIP_ETF = 0.0003            # 权益类 ETF
LOT = 100


def is_etf(code):
    return code.startswith(("51", "52", "56", "58", "15", "16"))


def fees(side, value, code):
    f = max(value * COMMISSION, COMMISSION_MIN) + value * TRANSFER
    if side == "sell" and not is_etf(code):
        f += value * STAMP_SELL
    return f


def slip(code):
    return SLIP_ETF if is_etf(code) else SLIP_STOCK


def tick(code):
    return 3 if is_etf(code) else 2


def limit_up(prev_close, code):
    return round(prev_close * 1.10, tick(code))


def limit_down(prev_close, code):
    return round(prev_close * 0.90, tick(code))


def fill_price(order, bar, prev_close):
    """bar: dict(open,high,low,close)，决策日行情，仅用于结算。
    限价单：开盘优于限价→开盘价；否则盘中触及→限价；否则 unfilled。市价单：开盘价。
    一字涨停买入/一字跌停卖出：免费源无封单金额，排队模型无法计算，按未成交处理（保守）。"""
    o, h, l = bar["open"], bar["high"], bar["low"]
    code = order["code"]
    if order["side"] == "buy" and o == h == l and o >= limit_up(prev_close, code) - 10 ** -tick(code):
        return None, "一字涨停，未成交(排队模型缺封单数据，保守处理)"
    if order["side"] == "sell" and o == h == l and o <= limit_down(prev_close, code) + 10 ** -tick(code):
        return None, "一字跌停，未成交"
    if order["type"] == "market":
        px = o
    else:
        lp = order["price"]
        if order["side"] == "buy":
            px = o if o <= lp else (lp if l <= lp else None)
        else:
            px = o if o >= lp else (lp if h >= lp else None)
        if px is None:
            return None, "全天未触及限价，收盘撤销(unfilled)"
    s = slip(code)
    px = px * (1 + s) if order["side"] == "buy" else px * (1 - s)
    return px, None


def lots_for_value(value, price):
    if price <= 0:
        return 0
    return int(math.floor(value / price / LOT)) * LOT


def validate(orders, universe, positions, decision_date, caps, nav, prices):
    """第八节判罚：超池/非整手→该笔作废；T+1→作废+违规；超仓→按上限缩减。返回(有效订单, 日志, 违规数)。"""
    ok, log, viol = [], [], 0
    single_cap, total_cap = caps
    for o in orders:
        if o["code"] not in universe and not (o["side"] == "sell" and o["code"] in positions):
            log.append(f"{o['code']} 超出标的池→该笔作废")
            continue
        if o["qty"] <= 0 or (o["qty"] % LOT != 0 and not (o["side"] == "sell" and o["qty"] == positions.get(o["code"], {}).get("shares"))):
            log.append(f"{o['code']} 非整手({o['qty']})→该笔作废")
            continue
        if o["side"] == "sell":
            p = positions.get(o["code"])
            if not p or p.get("buy_date") >= decision_date:
                log.append(f"{o['code']} T+1 违规→该笔作废")
                viol += 1
                continue
        if o["side"] == "buy" and o["target_weight"] > single_cap + 1e-9:
            log.append(f"{o['code']} 目标仓位{o['target_weight']:.0%}超上限→缩减至{single_cap:.0%}")
            o["target_weight"] = single_cap
        ok.append(o)
    return ok, log, viol
