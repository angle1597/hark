"""锦标赛数据层：沪深主板当前在市非ST股票 + ETF + 指数，前复权日线（腾讯），中证2000 来自中证指数官网(akshare)。
输出宽表 panels: dict[field] -> DataFrame(index=交易日, columns=代码)。"""
import datetime as dt
import os
import pickle
import sys
import time
import concurrent.futures as cf

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import qdata as Q  # noqa

ETFS = {
    "510300": "沪深300ETF", "512100": "中证1000ETF", "510880": "红利ETF", "159915": "创业板ETF",
    "512890": "红利低波ETF", "511010": "国债ETF",
    # 行业 ETF（TA-32 RRG 用，均 2021 年前上市）
    "512880": "证券ETF", "512480": "半导体ETF", "512010": "医药ETF", "512690": "酒ETF", "515030": "新能源车ETF",
    "512800": "银行ETF", "512660": "军工ETF", "515220": "煤炭ETF", "512400": "有色金属ETF", "159928": "消费ETF",
    "515880": "通信ETF", "512980": "传媒ETF", "512200": "房地产ETF", "515210": "钢铁ETF", "159825": "农业ETF",
}
SECTOR_ETFS = [c for c in ETFS if c not in ("510300", "512100", "510880", "159915", "512890", "511010")]
FIELDS = ["open", "high", "low", "close", "vol", "turn", "amount"]


def fetch(codes, start, end, threads=16):
    res = {}

    def job(c):
        for i in range(3):
            try:
                df = Q.kline_tx(c, start, end)
                return c, (df if len(df) else None)
            except Exception:
                time.sleep(2 * (i + 1))
        return c, None

    t0 = time.time()
    with cf.ThreadPoolExecutor(threads) as ex:
        for n, (c, df) in enumerate(ex.map(job, codes)):
            if df is not None:
                res[c] = df
            if n % 500 == 0:
                print(f"  日线 {n}/{len(codes)} {time.time()-t0:.0f}s", flush=True)
    return res


def index_long(sym, start, end):
    parts, s = [], start
    while s <= end:
        e = min(end, s + dt.timedelta(days=850))
        d = Q.kline_tx("x", s, e, adjust="", sym=sym)
        if len(d):
            parts.append(d)
        s = e + dt.timedelta(days=1)
    df = pd.concat(parts).drop_duplicates("date").sort_values("date")
    return df.set_index("date")


def csi2000(start, end):
    import akshare as ak
    d = Q.retry(lambda: ak.index_hist_csindex(symbol="932000", start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d")), label="中证2000")
    d["date"] = pd.to_datetime(d["日期"]).dt.date
    return d.set_index("date")["收盘"].astype(float)


def load(start=dt.date(2021, 6, 1), end=dt.date(2026, 11, 27), cache=os.path.join(HERE, "cache", "panels.pkl"), limit=None):
    if os.path.exists(cache) and not limit:
        return pickle.load(open(cache, "rb"))
    spot = Q.spot_tx()
    spot["code6"] = spot["code"].str[-6:]
    main = spot[spot["code6"].map(Q.is_main_board) & ~spot["name"].astype(str).str.contains("ST|退")]
    codes = sorted(main["code6"].tolist())
    if limit:
        codes = codes[:limit]
    names = dict(zip(main["code6"], main["name"]))
    names.update(ETFS)
    raw = fetch(codes + list(ETFS), start, end)
    print(f"日线 {len(raw)}/{len(codes)+len(ETFS)}", flush=True)
    hs = index_long("sh000300", dt.date(2005, 1, 1), end)
    dates = [d for d in hs.index if start <= d <= end]
    P = {}
    for f in FIELDS:
        P[f] = pd.DataFrame({c: df.set_index("date")[f] for c, df in raw.items()}).reindex(dates)
    idx = {"hs300": hs["close"].astype(float), "hs300_full": hs}
    for nm, sym in [("csi1000", "sh000852"), ("dividend", "sh000015"), ("chinext", "sz399006")]:
        idx[nm] = Q.kline_tx("x", start, end, adjust="", sym=sym).set_index("date")["close"].astype(float)
    try:
        idx["csi2000"] = csi2000(start, end)
    except Exception as e:  # noqa
        print("[降级] 中证2000 不可得，用中证1000 替代", e)
        idx["csi2000"] = idx["csi1000"]
    out = {"P": P, "idx": idx, "names": names, "stocks": [c for c in codes if c in raw], "etfs": [c for c in ETFS if c in raw], "dates": dates}
    if not limit:
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        pickle.dump(out, open(cache, "wb"))
    return out
