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
        bad = s.C <= 0
        s.n_bad_price = int(bad.values.sum())
        s.C = s.C.mask(bad)
        s.O, s.H, s.L = w("open").mask(bad), w("high").mask(bad), w("low").mask(bad)
        s.cols = list(s.C.columns)
        s.V = (w("vol") * 100).mask(bad)                # 手→股
        s.A, s.T = w("amount", "float64").mask(bad), w("turn").mask(bad)   # turn 为百分数
        hfq = w("hfq", "float64").mask(bad)
        del df
        s.TS = s.C.notna() & (s.V > 0) & s.O.notna()
        # 复权系数 a=后复权/不复权；交易与整手用不复权价，收益与因子用后复权价（含分红送转）
        s.a = (hfq / s.C).ffill().where(s.C.notna())
        s.adjC = (s.C * s.a).astype("float64")
        s.adjO, s.adjH, s.adjL = (s.O * s.a).astype("float32"), (s.H * s.a).astype("float32"), (s.L * s.a).astype("float32")
        # 历史 ST 推断（免费源无逐日 ST 标记）：2026-07-06 前主板 ST 涨跌幅 5%。过去 60 个交易日内
        # 没有任何一天涨跌幅 >5.5%，且至少一天以涨跌幅≈5% 收在最高/最低价（触及 5% 板）→ 视为 ST。
        # 2026-07-06 起 ST 涨跌幅改为 10%，推断失效，改用当前简称含 ST（近似）。
        prev = s.adjC.ffill().shift(1)
        r = s.adjC / prev - 1
        n = s.C.notna().cumsum()
        ra = r.abs()
        big = (ra > 0.055) & (n > 5)
        hit = (ra >= 0.045) & (ra <= 0.0515) & (((r > 0) & (s.C >= s.H * 0.999)) | ((r < 0) & (s.C <= s.L * 1.001)))
        s.ST_inf = (big.astype("float32").rolling(60, min_periods=20).sum() == 0) & (hit.astype("float32").rolling(60, min_periods=20).sum() >= 1)
        nm = s.meta.set_index("code")["name"].reindex(s.cols).fillna("").astype(str)
        name_st = pd.Series(nm.str.contains("ST").values, index=s.cols)
        after = pd.Series(s.dates >= pd.Timestamp("2026-07-06"), index=s.dates)
        s.ST = s.ST_inf.copy()
        s.ST.loc[after.values] = s.ST.loc[after.values] | name_st.values
        s.name_st = name_st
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
