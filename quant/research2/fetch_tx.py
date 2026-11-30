"""第二轮数据层 v2（baostock 服务器 2026-11-30 起连不上，改用腾讯日线）。
- 股票池：当前在市沪深主板（腾讯实时列表）∪ 已退市主板股（akshare：上交所/深交所终止上市名单、东财两网及退市，能拿到哪个用哪个）。
- 日线：腾讯不复权 OHLC（交易、整手、涨跌停判断用）+ 后复权收盘（算复权系数，收益含分红送转），含已退市股票，2010-01 起分页拉全。
- 历史 ST：免费源无逐日 ST 标记，用涨跌停幅度推断（见 panel.py），报告中说明。
- 指数/510300：同腾讯。输出 cache/stocks.parquet、cache/meta.csv、cache/idx.parquet。"""
import concurrent.futures as cf
import datetime as dt
import os
import sys
import time

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import qdata as Q  # noqa
from fetch import SECTOR_IDX  # noqa

CACHE = os.path.join(HERE, "cache")
S, E = dt.date(2010, 1, 1), dt.date(2026, 11, 27)


def main6(c):
    return c.startswith(("60", "000", "001", "002", "003"))


def delisted_codes():
    import akshare as ak
    out = {}
    tries = [
        ("上交所终止上市", lambda: ak.stock_info_sh_delist(symbol="全部"), ["公司代码", "证券代码"], ["公司简称", "证券简称"]),
        ("深交所终止上市", lambda: ak.stock_info_sz_delist(symbol="终止上市公司"), ["证券代码"], ["证券简称"]),
        ("东财两网及退市", lambda: ak.stock_zh_a_stop_em(), ["代码"], ["名称"]),
    ]
    for nm, fn, cc, nc in tries:
        try:
            d = fn()
            c = next(x for x in cc if x in d.columns)
            n = next((x for x in nc if x in d.columns), None)
            k = 0
            for _, r in d.iterrows():
                code = str(r[c]).zfill(6)
                if main6(code):
                    out.setdefault(code, str(r[n]) if n else ""); k += 1
            print(f"{nm}: {len(d)} 条，主板 {k}", flush=True)
        except Exception as e:  # noqa
            print(f"{nm} 失败: {e}", flush=True)
    return out


def kline_full(code, sym=None, adjust="qfq"):
    sym = sym or (Q.mkt(code) + code)
    allrows, e = [], E
    for _ in range(14):
        rows = Q._tx_rows(sym, max(S, e - dt.timedelta(days=900)), e, adjust)
        rows = [x for x in rows if str(x[0]) <= str(e)]
        if not rows:
            break
        allrows = rows + allrows
        first = dt.date.fromisoformat(rows[0][0])
        if first <= S + dt.timedelta(days=7):
            break
        e = first - dt.timedelta(days=1)
        if e < S:
            break
    cols = ["date", "open", "close", "high", "low", "vol", "turn", "amount"]
    df = pd.DataFrame(allrows, columns=cols)
    if not len(df):
        return df
    for c in cols[1:]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["turn"] = df["turn"]          # 百分数
    df["amount"] = df["amount"] * 1e4
    return df.drop_duplicates("date").sort_values("date")


def one(c):
    """不复权日线 + 后复权收盘（用于算复权系数）。"""
    raw = kline_full(c, adjust="")
    if not len(raw):
        return raw
    h = kline_full(c, adjust="hfq")[["date", "close"]].rename(columns={"close": "hfq"})
    return raw.merge(h, on="date", how="left")


def main():
    t0 = time.time()
    spot = Q.spot_tx()
    spot["code6"] = spot["code"].str[-6:]
    cur = spot[spot["code6"].map(main6)]
    names = dict(zip(cur["code6"], cur["name"].astype(str)))
    dl = delisted_codes()
    # 深交所退市名单接口在海外常连不上：直接枚举深市主板代码段，向腾讯要历史，有历史但已停止交易的即退市股
    probe = [f"{i:06d}" for i in list(range(1, 1000)) + list(range(2001, 3000))]
    probe = [c for c in probe if c not in names and c not in dl]
    codes = sorted(set(names) | set(dl) | set(probe))
    print(f"在市主板 {len(names)}，上交所退市名单 {len(dl)}，深市探测 {len(probe)}，合计 {len(codes)}", flush=True)
    res, fail = {}, []

    def job(c):
        for i in range(3):
            try:
                return c, one(c)
            except Exception:
                time.sleep(2 * (i + 1))
        return c, None

    with cf.ThreadPoolExecutor(16) as ex:
        for n, (c, df) in enumerate(ex.map(job, codes)):
            if df is None:
                fail.append(c)
            elif len(df) and (c in names or str(df["date"].max()) < str(E - dt.timedelta(days=20))):
                df.insert(1, "code", ("sh." if c.startswith("6") else "sz.") + c)
                res[c] = df
            if n % 300 == 0:
                print(f"  日线 {n}/{len(codes)} 有数据 {len(res)} {time.time()-t0:.0f}s", flush=True)
    df = pd.concat(res.values())
    for f in ["open", "close", "high", "low", "vol", "turn"]:
        df[f] = df[f].astype("float32")
    os.makedirs(CACHE, exist_ok=True)
    df.to_parquet(os.path.join(CACHE, "stocks.parquet"))
    last = df.groupby("code")["date"].max()
    keep = sorted(res)
    meta = pd.DataFrame({"code": [("sh." if c.startswith("6") else "sz.") + c for c in keep],
                         "name": [names.get(c, dl.get(c, "")) for c in keep],
                         "status": ["1" if c in names else "0" for c in keep]})
    meta["last_date"] = meta["code"].map(last)
    meta.to_csv(os.path.join(CACHE, "meta.csv"), index=False)
    dly = [str(res[c]["date"].max())[:4] for c in keep if c not in names]
    print(f"个股 {len(res)} 只有数据：在市 {sum(1 for c in keep if c in names)}，已退市 {len(dly)}（按退市年份 {pd.Series(dly).value_counts().sort_index().to_dict()}），失败 {len(fail)}，{len(df)} 行，{time.time()-t0:.0f}s", flush=True)
    out = {}
    for sym in ["sh000300"] + list(SECTOR_IDX):
        try:
            d = kline_full("x", sym=sym, adjust="")
            out[sym] = d.set_index("date")["close"].astype(float)
            print(sym, SECTOR_IDX.get(sym, ""), d["date"].min(), len(d), flush=True)
        except Exception as ex:  # noqa
            print("指数失败", sym, ex, flush=True)
    d = kline_full("510300", adjust="hfq")
    out["510300"] = d.set_index("date")["close"].astype(float)
    print("510300(后复权)", d["date"].min(), len(d), flush=True)
    idx = pd.DataFrame(out)
    idx.index = pd.to_datetime(idx.index)
    idx.sort_index().to_parquet(os.path.join(CACHE, "idx.parquet"))


def supplement():
    """深交所退市名单接口在 Actions 上连不上：直接枚举深市主板代码段（000001-000999、002001-002999），
    对当前不在市、也不在已有数据里的代码逐个向腾讯要历史日线，有数据的即为已退市（或已转板）深市主板股。"""
    t0 = time.time()
    df0 = pd.read_parquet(os.path.join(CACHE, "stocks.parquet"))
    meta = pd.read_csv(os.path.join(CACHE, "meta.csv"), dtype=str)
    have = set(meta["code"].str[-6:])
    probe = [f"{i:06d}" for i in list(range(1, 1000)) + list(range(2001, 3000))]
    probe = [c for c in probe if c not in have]
    print(f"深市主板代码段待探测 {len(probe)} 个", flush=True)
    res = {}

    def job(c):
        for i in range(3):
            try:
                return c, kline_full(c)
            except Exception:
                time.sleep(2 * (i + 1))
        return c, None

    with cf.ThreadPoolExecutor(16) as ex:
        for n, (c, df) in enumerate(ex.map(job, probe)):
            if df is not None and len(df) and str(df["date"].max()) < str(E - dt.timedelta(days=20)):
                df.insert(1, "code", "sz." + c)
                res[c] = df
            if n % 300 == 0:
                print(f"  探测 {n}/{len(probe)} 命中 {len(res)} {time.time()-t0:.0f}s", flush=True)
    if res:
        add = pd.concat(res.values())
        for f in ["open", "close", "high", "low", "vol", "turn"]:
            add[f] = add[f].astype("float32")
        df0 = pd.concat([df0, add])
        df0.to_parquet(os.path.join(CACHE, "stocks.parquet"))
        last = add.groupby("code")["date"].max()
        m2 = pd.DataFrame({"code": list(last.index), "name": "", "status": "0", "last_date": list(last.values)})
        meta = pd.concat([meta, m2])
        meta.to_csv(os.path.join(CACHE, "meta.csv"), index=False)
    print(f"深市退市补充 {len(res)} 只，最后交易日分布：{pd.Series([str(d.date.max())[:4] for d in res.values()]).value_counts().sort_index().to_dict()}，{time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
