"""TA-23 资金流向派 / TA-36 MACD 趋势指标派 —— 规则严格按档案④⑤⑥⑧实现。
所有函数只接收截至 as_of（T-1 收盘）的数据，不含决策日任何 OHLC（总纲 v1.1 §2.3）。
档案未定义、必须由实现补足的细节，统一写在 INTERPRETATIONS 里，随信号一起输出。"""
import numpy as np
import pandas as pd

INTERPRETATIONS = {
    "TA-36": [
        "水上二次金叉：自 DIF 最近一次由≤0 转>0 起，统计 DIF>0 且 DEA>0 时 DIF 上穿 DEA 的次数，当日恰为第 2 次才算",
        "柱由负转正且连续3日放大：hist[t-3]≤0<hist[t-2]<hist[t-1]<hist[t]",
        "回踩不破MA20：当日最低价≤MA20×1.01 且收盘>MA20",
        "柱状线连续5日缩窄：|hist| 连续 5 日递减",
        "顶背离：近20日收盘创出高于前40日(t-60~t-21)的新高，而该新高日 DIF 低于前40日 DIF 峰值的 90%（差距>10%）",
        "背离失败：背离减半后 10 个交易日收盘价高于减半成交价；连续 3 次失败→只用零轴穿越（忽略背离减半）",
        "单月交易>8次→强制降仓：当月不再加仓/开仓，并把持仓降到一半",
        "多只合格时排名：DIF/收盘价 由高到低（用户要求单票）",
    ],
    "TA-23": [
        "主力净流入=超大单+大单；5日累计用腾讯快照 zllr_d5−zllc_d5（真实主力数据）",
        "连续净流入天数：优先东财逐日主力净额；不可得时按原文降级『成交额与涨跌幅估算』（当日涨→估流入，跌→估流出）并置 data_degraded",
        "突破20日高点：T-1 收盘价 > 之前 20 个交易日最高价",
        "回踩不破突破位：最低价≤突破位×1.02 且收盘≥突破位",
        "单日脉冲：近5日中单日净流入>5日累计净流入，且其次日为净流出 → 否决",
        "一日游游资：免费源无游资席位库，跳过并标降级；机构专用席位买入占比>50%记为机构主导",
        "资金流入但价格不涨：持仓期间当日主力净流入>0 且涨跌幅≤0，连续 3 次→仓位上限降至30%",
        "单月交易>10次→强制降仓：当月不再加仓/开仓，并把持仓降到一半",
        "多只合格时排名：资金强度由高到低（用户要求单票）",
        "减半后剩余不足 1 手→全部卖出（整手约束）；离场/减仓信号无论幅度一律执行",
    ],
    "common": [
        "用户要求：每个策略同一时间只持有 1 只，仓位按档案分级(TA-23 40→60→80%，TA-36 50→70→+10%，总仓≤85%)全压在这一只上；与档案『单标的≤40%/50%』冲突，按用户分级执行",
        "资金：每策略 10 万元（用户设定；总纲为 100 万）",
        "标的池：总纲允许主板/创业板/科创板/北交所/ETF 等；按用户偏好只做沪深主板(60/000/001/002/003)+10只主流ETF，剔除ST、上市<120交易日、T-1成交额<1亿",
    ],
}


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def macd(close):
    dif = ema(close, 12) - ema(close, 26)
    dea = ema(dif, 9)
    hist = 2 * (dif - dea)
    return dif, dea, hist


# ------------------------------------------------------------ TA-36
def ta36_eval(df):
    """df: 截至 T-1 的前复权日线。返回指标与各条件布尔值。"""
    c = df["close"].reset_index(drop=True)
    lo = df["low"].reset_index(drop=True)
    dif, dea, hist = macd(c)
    ma20 = c.rolling(20).mean()
    t = len(c) - 1
    r = {"dif": float(dif[t]), "dea": float(dea[t]), "hist": float(hist[t]), "close": float(c[t]),
         "ma20": float(ma20[t]), "above_zero": bool(dif[t] > 0 and dea[t] > 0)}
    # 水上二次金叉
    below = np.where(dif.values <= 0)[0]
    start = int(below[-1]) + 1 if len(below) else 1
    n_cross, last_cross_is_today = 0, False
    for i in range(max(start, 1), t + 1):
        if dif[i - 1] <= dea[i - 1] and dif[i] > dea[i] and dif[i] > 0 and dea[i] > 0:
            n_cross += 1
            last_cross_is_today = (i == t)
    r["water_cross_n"] = n_cross
    r["second_cross_today"] = bool(last_cross_is_today and n_cross == 2)
    r["above_ma20"] = bool(c[t] > ma20[t])
    r["hist_turn_expand3"] = bool(t >= 4 and hist[t - 3] <= 0 < hist[t - 2] < hist[t - 1] < hist[t])
    r["pullback_hold_ma20"] = bool(lo[t] <= ma20[t] * 1.01 and c[t] > ma20[t] and dif[t] > 0)
    ah = hist.abs()
    r["hist_shrink5"] = bool(t >= 5 and all(ah[t - k] < ah[t - k - 1] for k in range(5)))
    r["dif_cross_down_dea"] = bool(dif[t - 1] >= dea[t - 1] and dif[t] < dea[t])
    r["dif_below_zero"] = bool(dif[t] < 0)
    r["both_below_zero"] = bool(dif[t] < 0 and dea[t] < 0)
    # 顶背离
    div = False
    if t >= 60:
        recent = c[t - 19:t + 1]
        prior = c[t - 59:t - 19]
        pidx = int(recent.idxmax())
        pd_max = float(dif[t - 59:t - 19].max())
        if recent.max() > prior.max() and pd_max > 0 and dif[pidx] < pd_max * 0.9:
            div = True
    r["top_divergence"] = div
    r["rank_score"] = float(dif[t] / c[t]) if c[t] else 0.0
    return r


def ta36_target(ev, holding_w, fuse):
    """返回 (目标仓位, 理由, 否决列表)。holding_w=None 表示空仓（候选开仓）。"""
    veto = []
    if holding_w is None:
        if ev["both_below_zero"]:
            return 0.0, None, ["DIF与DEA均在零轴下方→禁止开新仓"]
        if not (ev["second_cross_today"] and ev["above_ma20"]):
            return 0.0, None, []
        if fuse.get("month_over"):
            return 0.0, None, ["单月交易>8次→当月禁止开仓"]
        w, why = 0.50, "零轴上方二次金叉且收盘在MA20之上→建仓50%"
        if ev["hist_turn_expand3"]:
            w, why = 0.70, why + "；柱由负转正且连续3日放大→加至70%"
        return w, why, veto
    # 持仓中：先出场
    if ev["dif_below_zero"]:
        return 0.0, "DIF跌破零轴→清仓", veto
    if ev["top_divergence"] and ev["dif_cross_down_dea"] and not fuse.get("zero_only"):
        return round(holding_w / 2, 4), "顶背离成立且DIF下穿DEA→减半", veto
    if fuse.get("month_over"):
        return round(holding_w / 2, 4) if not fuse.get("month_cut_done") else holding_w, "单月交易>8次→强制降仓", ["单月交易>8次"]
    tgt = holding_w
    why = None
    if ev["hist_shrink5"]:
        veto.append("柱状线连续5日缩窄→不加仓")
        return holding_w, None, veto
    if holding_w < 0.70 - 1e-6 and ev["hist_turn_expand3"]:
        tgt, why = 0.70, "柱由负转正且连续3日放大→加至70%"
    elif ev["pullback_hold_ma20"] and holding_w >= 0.70 - 1e-6:
        tgt, why = min(holding_w + 0.10, 0.85), "回踩不破MA20且DIF在零轴上→加仓10%"
    return min(tgt, 0.85), why, veto


# ------------------------------------------------------------ TA-23
def consecutive_inflow(flows):
    n = 0
    for v in reversed(list(flows)):
        if v > 0:
            n += 1
        else:
            break
    return n


def pulse_veto(flows5):
    f = list(flows5)[-5:]
    tot = sum(f)
    for i in range(len(f) - 1):
        if f[i] > 0 and f[i] > tot and f[i + 1] < 0:
            return True
    return False


def ta23_eval(df, net5d, float_mv, daily_flows):
    """df 截至 T-1；net5d 5日主力净流入(元)；daily_flows 近若干日逐日主力净额(真实或估算)。"""
    c = df["close"].reset_index(drop=True)
    h = df["high"].reset_index(drop=True)
    lo = df["low"].reset_index(drop=True)
    t = len(c) - 1
    ma20 = c.rolling(20).mean()
    hi20_prev = float(h[t - 20:t].max())
    strength = net5d / float_mv if float_mv else 0.0
    r = {"close": float(c[t]), "ma20": float(ma20[t]), "hi20_prev": hi20_prev,
         "net_inflow_5d": float(net5d), "flow_strength": float(strength),
         "consecutive_days": consecutive_inflow(daily_flows),
         "breakout20": bool(c[t] > hi20_prev),
         "pulse": pulse_veto(daily_flows[-5:]) if len(daily_flows) >= 2 else False,
         "out2": bool(len(daily_flows) >= 2 and daily_flows[-1] < 0 and daily_flows[-2] < 0),
         "gain2_lt1": bool(t >= 2 and c[t] / c[t - 2] - 1 < 0.01),
         "below_ma20": bool(c[t] < ma20[t]),
         "pct_today": float(c[t] / c[t - 1] - 1),
         "low": float(lo[t]),
         "flow_today": float(daily_flows[-1]) if len(daily_flows) else 0.0}
    r["rank_score"] = r["flow_strength"]
    return r


def ta23_target(ev, holding_w, ind_top20, fuse, breakout_level=None):
    veto = []
    cap = 0.30 if fuse.get("cap30") else 0.80
    if holding_w is None:
        if ev["pulse"]:
            return 0.0, None, ["单日脉冲式流入(次日即流出)→不交易"]
        if ev.get("lhb_youzi"):
            return 0.0, None, ["龙虎榜一日游游资→不追"]
        if not (ev["consecutive_days"] >= 3 and ev["flow_strength"] > 0.005 and ev["breakout20"]):
            return 0.0, None, []
        if fuse.get("month_over"):
            return 0.0, None, ["单月交易>10次→当月禁止开仓"]
        w, why = 0.40, f"连续{ev['consecutive_days']}日主力净流入、资金强度{ev['flow_strength']*100:.2f}%>0.5%、突破20日高点→建仓40%"
        if ind_top20:
            w, why = 0.60, why + "；所属行业资金流排名前20%→加至60%"
        return min(w, cap), why, veto
    if ev["flow_strength"] < 0 and ev["below_ma20"]:
        return 0.0, "资金强度转负且跌破MA20→清仓", veto
    if ev["out2"] and ev["gain2_lt1"]:
        return round(holding_w / 2, 4), "连续2日主力净流出且价格滞涨(<1%)→减半", veto
    if fuse.get("month_over"):
        return (round(holding_w / 2, 4) if not fuse.get("month_cut_done") else holding_w), "单月交易>10次→强制降仓", ["单月交易>10次"]
    if holding_w > cap + 1e-6:
        return cap, "熔断：连续3次资金流入但价格不涨→仓位上限降至30%", veto
    tgt, why = holding_w, None
    if holding_w < 0.60 - 1e-6 and ind_top20:
        tgt, why = 0.60, "所属行业资金流排名前20%→加至60%"
    elif breakout_level and holding_w >= 0.40 - 1e-6 and ev["flow_today"] > 0 and \
            ev["close"] >= breakout_level and ev.get("low", ev["close"]) <= breakout_level * 1.02:
        tgt, why = 0.80, "回踩不破突破位且资金仍净流入→加至80%"
    return min(tgt, cap), why, veto
