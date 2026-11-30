"""把 baostock 长表转成宽表（日×股），并构造后复权价。"""
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")


class Panel:
    def __init__(s, start="2010-01-01"):
        df = pd.read_parquet(os.path.join(CACHE, "stocks.parquet"))
        df["date"] = pd.to_datetime(df["date"])
        df = df[df["date"] >= start]
        idx = pd.read_parquet(os.path.join(CACHE, "idx.parquet")).sort_index()
        s.meta = pd.read_csv(os.path.join(CACHE, "meta.csv"), dtype=str)
        hs = idx["sh000300"].dropna()
        s.dates = pd.DatetimeIndex(sorted(set(df["date"]) & set(hs.index)))
        s.idx = idx.reindex(s.dates).ffill()

        def w(f, dtype="float32"):
            return df.pivot(index="date", columns="code", values=f).reindex(s.dates).astype(dtype)
        s.O, s.H, s.L, s.C, s.PC = w("open"), w("high"), w("low"), w("close"), w("preclose")
        s.cols = list(s.C.columns)
        s.V, s.A, s.T = w("volume"), w("amount", "float64"), w("turn")
        s.ST = w("isST").fillna(1) > 0
        s.TS = (w("tradestatus").fillna(0) > 0) & s.C.notna() & (s.V > 0)
        del df
        # 后复权（分红再投资）：adjC_t = adjC_{t-1} * close_t / preclose_t
        r = (s.C / s.PC)
        r = r.where((r > 0.2) & (r < 5)).fillna(1.0)
        lr = np.log(r.astype("float64"))
        listed = s.C.notna().cummax()
        first = listed & ~listed.shift(1, fill_value=False)
        lr = lr.mask(first | ~listed, 0.0)
        c0 = s.C.where(first).max()                       # 上市首日（或样本首日）收盘作基准
        s.adjC = (np.exp(lr.cumsum()) * c0).where(s.C.notna()).astype("float64")
        s.a = (s.adjC / s.C).astype("float64")          # 当日 原始价→复权价 系数
        s.adjO = (s.O * s.a).astype("float32")
        s.adjH = (s.H * s.a).astype("float32")
        s.adjL = (s.L * s.a).astype("float32")
        s.k = {d: i for i, d in enumerate(s.dates)}
        s.hs = s.idx["sh000300"]
        s._u = None

    def universe(s):
        """沪深主板、当日非ST（历史 isST）、正常交易、上市≥120 个交易日、当日成交额≥1 亿。T 日收盘后可知，用于 T+1 下单。"""
        if s._u is None:
            n = s.C.notna().cumsum()
            s._u = (n >= 120) & (s.A >= 1e8) & s.TS & ~s.ST
        return s._u

    def rebal_mask(s, freq):
        ds = pd.Series(s.dates)
        key = ds.dt.to_period("M") if freq == "M" else ds.dt.to_period("W")
        return (key != key.shift(-1)).values
