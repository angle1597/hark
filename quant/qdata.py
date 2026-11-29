"""数据层：只用免费源（akshare + 腾讯/新浪公开接口）。东方财富 push2 在海外机房常被限流，失败即降级并记录。"""
import datetime as dt
import json
import time
import concurrent.futures as cf

import pandas as pd
import requests

UA = {"User-Agent": "Mozilla/5.0"}
DEGRADED = []  # 全局降级记录


def degrade(msg):
    if msg not in DEGRADED:
        DEGRADED.append(msg)
        print("[降级]", msg, flush=True)


def retry(fn, tries=3, wait=3, label=""):
    last = None
    for i in range(tries):
        try:
            return fn()
        except Exception as e:  # noqa
            last = e
            print(f"[重试 {i+1}/{tries}] {label}: {repr(e)[:160]}", flush=True)
            time.sleep(wait * (i + 1))
    raise last


# ---------------- 交易日历 ----------------
def trade_calendar():
    import akshare as ak
    try:
        df = retry(lambda: ak.calendar_trade_date_hist_sina(), label="交易日历")
        days = sorted(pd.to_datetime(df["trade_date"]).dt.date.tolist())
        return days
    except Exception:
        degrade("交易日历(新浪)获取失败，按周一至周五近似")
        return None


def is_trade_day(d, cal):
    if cal is None or d > cal[-1]:
        if cal is not None and d > cal[-1]:
            degrade(f"交易日历只覆盖到{cal[-1]}，之后按周一至周五近似")
        return d.weekday() < 5
    return d in set(cal)


def prev_trade_day(d, cal):
    x = d - dt.timedelta(days=1)
    while not is_trade_day(x, cal):
        x -= dt.timedelta(days=1)
    return x


def next_trade_day(d, cal):
    x = d + dt.timedelta(days=1)
    while not is_trade_day(x, cal):
        x += dt.timedelta(days=1)
    return x


# ---------------- 代码工具 ----------------
def mkt(code):
    return "sh" if code.startswith(("6", "5", "9")) else "sz"


def is_main_board(code):
    return code.startswith(("60", "000", "001", "002", "003"))


# ---------------- 实时/收盘快照（腾讯） ----------------
def spot_tx():
    """腾讯全A快照：ltsz 流通市值(亿)，turnover 成交额(万)，zljlr 今日主力净流入(万)，
    zllr_d5/zllc_d5 5日主力流入/流出(万)。"""
    import akshare as ak
    df = retry(lambda: ak.stock_zh_a_spot_tx(), label="腾讯快照")
    df = df.copy()
    df["code6"] = df["code"].str[-6:]
    for c in ["ltsz", "turnover", "zljlr", "zllr_d5", "zllc_d5", "zdf", "zxj", "zdf_d20", "zdf_d5"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["net5d_yuan"] = (df["zllr_d5"] - df["zllc_d5"]) * 1e4
    df["net1d_yuan"] = df["zljlr"] * 1e4
    df["amount_yuan"] = df["turnover"] * 1e4
    df["float_mv_yuan"] = df["ltsz"] * 1e8
    return df


# ---------------- 日线（腾讯，前复权） ----------------
def kline_tx(code, start, end, adjust="qfq", sym=None):
    sym = sym or (mkt(code) + code)
    out = []
    s = start
    while s <= end:
        e = min(end, s + dt.timedelta(days=800))
        url = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
        p = {"param": f"{sym},day,{s},{e},640,{adjust}"}
        r = requests.get(url, params=p, headers=UA, timeout=15)
        js = r.json()["data"][sym]
        rows = js.get(adjust + "day") or js.get("day") or []
        out += [x[:6] for x in rows]
        s = e + dt.timedelta(days=1)
    if not out:
        return pd.DataFrame(columns=["date", "open", "close", "high", "low", "vol"])
    df = pd.DataFrame(out, columns=["date", "open", "close", "high", "low", "vol"])
    df["date"] = pd.to_datetime(df["date"]).dt.date
    for c in ["open", "close", "high", "low", "vol"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.drop_duplicates("date").sort_values("date").reset_index(drop=True)


def kline_many(codes, start, end, threads=12, time_budget=1500):
    res, fail = {}, []
    t0 = time.time()

    def job(c):
        for i in range(3):
            try:
                return c, kline_tx(c, start, end)
            except Exception:
                time.sleep(1.5 * (i + 1))
        return c, None

    with cf.ThreadPoolExecutor(threads) as ex:
        futs = [ex.submit(job, c) for c in codes]
        for n, f in enumerate(cf.as_completed(futs)):
            c, df = f.result()
            if df is None or df.empty:
                fail.append(c)
            else:
                res[c] = df
            if n % 300 == 0:
                print(f"  日线 {n}/{len(codes)} 用时{time.time()-t0:.0f}s", flush=True)
            if time.time() - t0 > time_budget:
                degrade(f"日线抓取超时，仅完成{len(res)}/{len(codes)}只")
                for g in futs:
                    g.cancel()
                break
    if fail:
        print(f"  日线失败 {len(fail)} 只: {fail[:10]}", flush=True)
    return res, fail


def index_kline(sym="sh000300", start=None, end=None):
    return kline_tx("000300", start, end, adjust="", sym=sym)


# ---------------- 资金流（东方财富，海外易限流） ----------------
_EM_BLOCKED = {"flag": False}


def em_daily_flow(code):
    """逐日主力净流入（近100交易日）。返回 DataFrame[date, main_net] 或 None。"""
    if _EM_BLOCKED["flag"]:
        return None
    import akshare as ak
    try:
        df = retry(lambda: ak.stock_fund_flow_individual_hist_em(symbol=code, market=mkt(code)),
                   tries=2, wait=4, label=f"东财逐日资金流{code}")
        df = df.rename(columns={"日期": "date", "主力净流入-净额": "main_net", "涨跌幅": "pct"})
        df["date"] = pd.to_datetime(df["date"]).dt.date
        df["main_net"] = pd.to_numeric(df["main_net"], errors="coerce")
        return df[["date", "main_net"]].sort_values("date").reset_index(drop=True)
    except Exception:
        _EM_BLOCKED["flag"] = True
        degrade("东方财富逐日个股资金流不可用(海外IP限流)，连续净流入天数改用『成交额与涨跌幅估算』(原文降级方案)，5日累计主力净流入仍用腾讯真实主力数据")
        return None


def em_industry_of(code):
    import akshare as ak
    try:
        df = retry(lambda: ak.stock_individual_info_em(symbol=code), tries=2, wait=3, label=f"个股行业{code}")
        m = dict(zip(df["item"], df["value"]))
        return str(m.get("行业", "")) or None
    except Exception:
        degrade("个股所属行业(东财)获取失败，行业资金流加仓条件跳过")
        return None


def industry_flow_rank():
    """行业资金流排名（今日）。返回 [行业名...] 按主力净流入降序。"""
    import akshare as ak
    try:
        df = retry(lambda: ak.stock_fund_flow_sector_rank_em(indicator="今日", sector_type="行业资金流"),
                   tries=2, wait=4, label="行业资金流排名(东财)")
        df["主力净流入-净额"] = pd.to_numeric(df["主力净流入-净额"], errors="coerce")
        return df.sort_values("主力净流入-净额", ascending=False)["名称"].tolist(), "东方财富"
    except Exception:
        pass
    try:
        df = retry(lambda: ak.stock_fund_flow_industry_ths(symbol="即时"), tries=2, wait=3, label="行业资金流(同花顺)")
        df["净额"] = pd.to_numeric(df["净额"], errors="coerce")
        degrade("行业资金流排名改用同花顺口径")
        return df.sort_values("净额", ascending=False)["行业"].tolist(), "同花顺"
    except Exception:
        degrade("行业资金流排名不可用，行业前20%加仓条件跳过")
        return None, None


def lhb_today(d):
    import akshare as ak
    try:
        s = d.strftime("%Y%m%d")
        df = retry(lambda: ak.stock_lhb_detail_em(start_date=s, end_date=s), tries=2, wait=3, label="龙虎榜")
        return df
    except Exception:
        degrade("龙虎榜数据缺失，龙虎榜判断跳过")
        return None


def lhb_inst_share(code, d):
    """机构专用席位买入占比。"""
    import akshare as ak
    try:
        df = retry(lambda: ak.stock_lhb_stock_detail_em(symbol=code, date=d.strftime("%Y%m%d"), flag="买入"),
                   tries=2, wait=3, label=f"龙虎榜席位{code}")
        namecol = [c for c in df.columns if "营业部" in c or "名称" in c][0]
        buycol = [c for c in df.columns if "买入金额" in c][0]
        df[buycol] = pd.to_numeric(df[buycol], errors="coerce")
        tot = df[buycol].sum()
        inst = df[df[namecol].astype(str).str.contains("机构专用")][buycol].sum()
        return (inst / tot) if tot > 0 else None
    except Exception:
        degrade("龙虎榜席位明细获取失败，机构占比跳过")
        return None
