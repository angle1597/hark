"""把腾讯前复权长表转成宽表（日×股），推断历史 ST，定义可交易股票池。"""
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
        s.C = w("close")
        bad = s.C <= 0                                  # 前复权早期可能出现非正价格，剔除
        s.n_bad_price = int(bad.values.sum())
        s.C = s.C.mask(bad)
        s.O, s.H, s.L = w("open").mask(bad), w("high").mask(bad), w("low").mask(bad)
        s.cols = list(s.C.columns)
        s.V = (w("vol") * 100).mask(bad)                # 手→股
        s.A, s.T = w("amount", "float64").mask(bad), w("turn").mask(bad)   # turn 为百分数
        del df
        s.TS = s.C.notna() & (s.V > 0) & s.O.notna()
        # 前复权价同时作交易价与复权价（与第一轮一致）；早期价格被前复权压低，整手约束略偏松
        s.adjC = s.C.astype("float64")
        s.a = pd.DataFrame(1.0, index=s.dates, columns=s.cols, dtype="float32")
        s.adjO, s.adjH, s.adjL = s.O, s.H, s.L
        # 历史 ST 推断（免费源无逐日 ST 标记）：主板 ST 涨跌幅 5%。过去 60 个交易日内
        # 没有任何一天涨跌幅 >5.5%，且至少一天以涨跌幅≈5% 收在最高/最低价（触及 5% 板）→ 视为 ST。
        prev = s.C.ffill().shift(1)
        r = s.C / prev - 1
        n = s.C.notna().cumsum()
        big = (r.abs() > 0.055) & (n > 5)
        ra = r.abs()
        hit = (ra >= 0.045) & (ra <= 0.0515) & (((r > 0) & (s.C >= s.H * 0.999)) | ((r < 0) & (s.C <= s.L * 1.001)))
        s.ST = (big.astype("float32").rolling(60, min_periods=20).sum() == 0) & (hit.astype("float32").rolling(60, min_periods=20).sum() >= 1)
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
