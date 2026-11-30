"""第二轮研究数据层（免费、尽量无幸存者偏差）。
- 个股：baostock 全部沪深主板 A 股（含已退市），2010-01 起不复权日线 + 当日 isST/停牌标记；
  复权用 baostock 的 preclose（除权后昨收）自行连乘，得到含分红再投资的后复权价。
- 指数/ETF：腾讯日线（沪深300、510300 前复权、中证全指一级行业等长历史行业指数，供 TA-32 用）。
用法：python fetch.py --shard i --n N   （拉第 i 份个股）
      python fetch.py --merge            （合并个股分片 + 拉指数，写 cache/）"""
import argparse
import datetime as dt
import glob
import os
import sys
import time

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
START, END = "2010-01-01", "2026-11-27"
FIELDS = "date,code,open,high,low,close,preclose,volume,amount,turn,tradestatus,isST"
BUDGET = float(os.environ.get("FETCH_BUDGET_MIN", "150")) * 60
MAIN = ("sh.60", "sz.000", "sz.001", "sz.002", "sz.003")

# 长历史行业指数（2016 年前已发布），TA-32 用指数近似行业 ETF（按 ETF 费率：免印花、滑点 0.03%）
SECTOR_IDX = {
    "sh000986": "全指能源", "sh000987": "全指材料", "sh000988": "全指工业", "sh000989": "全指可选",
    "sh000990": "全指消费", "sh000991": "全指医药", "sh000992": "全指金融", "sh000993": "全指信息",
    "sh000994": "全指电信", "sh000995": "全指公用", "sz399975": "证券公司", "sz399986": "中证银行",
    "sz399967": "中证军工", "sz399997": "中证白酒", "sz399998": "中证煤炭", "sh000819": "有色金属",
    "sz399989": "中证医疗", "sz399971": "中证传媒", "sz399393": "国证地产", "sz399440": "国证钢铁",
}


def q(rs):
    out = []
    while rs.error_code == "0" and rs.next():
        out.append(rs.get_row_data())
    return out, rs.error_code, rs.error_msg


def stock_list(bs):
    rows, _, _ = q(bs.query_stock_basic())
    df = pd.DataFrame(rows, columns=["code", "name", "ipoDate", "outDate", "type", "status"])
    df = df[(df["type"] == "1") & df["code"].str.startswith(MAIN)]
    df = df[(df["outDate"] == "") | (df["outDate"] >= START)]
    return df.sort_values("code").reset_index(drop=True)


def shard(i, n):
    import baostock as bs
    bs.login()
    meta = stock_list(bs)
    codes = meta["code"].tolist()[i::n]
    print(f"shard {i}/{n}: {len(codes)} 只（全表 {len(meta)}，其中已退市 {(meta.status=='0').sum()}）", flush=True)
    parts, fail, t0 = [], [], time.time()
    skipped = []
    for j, c in enumerate(codes):
        if time.time() - t0 > BUDGET:
            skipped = codes[j:]
            print(f"  时间到，剩余 {len(skipped)} 只未拉", flush=True)
            break
        ok = False
        for k in range(4):
            try:
                rows, ec, em = q(bs.query_history_k_data_plus(c, FIELDS, start_date=START, end_date=END, frequency="d", adjustflag="3"))
                if ec != "0":
                    raise RuntimeError(em)
                if rows:
                    parts.append(pd.DataFrame(rows, columns=FIELDS.split(",")))
                ok = True
                break
            except Exception as e:  # noqa
                print("  retry", c, e, flush=True)
                time.sleep(3 * (k + 1))
                try:
                    bs.logout(); bs.login()
                except Exception:
                    pass
        if not ok:
            fail.append(c)
        if j % 20 == 0:
            print(f"  {j}/{len(codes)} {time.time()-t0:.0f}s", flush=True)
    df = pd.concat(parts)
    for f in ["open", "high", "low", "close", "preclose", "volume", "amount", "turn"]:
        df[f] = pd.to_numeric(df[f], errors="coerce").astype("float32" if f != "amount" else "float64")
    df["tradestatus"] = pd.to_numeric(df["tradestatus"], errors="coerce").fillna(0).astype("int8")
    df["isST"] = pd.to_numeric(df["isST"], errors="coerce").fillna(0).astype("int8")
    os.makedirs(CACHE, exist_ok=True)
    df.to_parquet(os.path.join(CACHE, f"shard_{i}.parquet"))
    meta.to_csv(os.path.join(CACHE, "meta.csv"), index=False)
    pd.Series(fail + skipped, dtype=str).to_csv(os.path.join(CACHE, f"missing_{i}.csv"), index=False)
    print(f"shard {i} 完成 {len(df)} 行，未拉到 {len(skipped)}，失败 {len(fail)}: {fail[:20]} 用时 {time.time()-t0:.0f}s", flush=True)


def merge():
    sys.path.insert(0, os.path.dirname(HERE))
    import qdata as Q
    fs = sorted(glob.glob(os.path.join(CACHE, "**", "shard_*.parquet"), recursive=True))
    df = pd.concat([pd.read_parquet(f) for f in fs])
    df = df.drop_duplicates(["code", "date"])
    df.to_parquet(os.path.join(CACHE, "stocks.parquet"))
    metas = glob.glob(os.path.join(CACHE, "**", "meta.csv"), recursive=True)
    pd.read_csv(metas[0], dtype=str).to_csv(os.path.join(CACHE, "meta.csv"), index=False)
    print(f"个股合并 {len(fs)} 片，{df['code'].nunique()} 只，{len(df)} 行", flush=True)
    ms = glob.glob(os.path.join(CACHE, "**", "missing_*.csv"), recursive=True)
    miss = pd.concat([pd.read_csv(f, dtype=str) for f in ms]) if ms else pd.DataFrame()
    miss.to_csv(os.path.join(CACHE, "missing.csv"), index=False)
    print(f"未拉到的股票 {len(miss)} 只", flush=True)
    for f in fs + ms:
        os.remove(f)
    s, e = dt.date(2009, 1, 1), dt.date.fromisoformat(END)
    out = {}
    for sym in ["sh000300"] + list(SECTOR_IDX):
        try:
            d = Q.kline_tx("x", s, e, adjust="", sym=sym)
            out[sym] = d.set_index("date")["close"].astype(float)
            print(sym, SECTOR_IDX.get(sym, ""), d["date"].min(), len(d), flush=True)
        except Exception as ex:  # noqa
            print("指数失败", sym, ex, flush=True)
    d = Q.kline_tx("510300", s, e, adjust="qfq")
    out["510300"] = d.set_index("date")["close"].astype(float)
    print("510300", d["date"].min(), len(d), flush=True)
    idx = pd.DataFrame(out)
    idx.index = pd.to_datetime(idx.index)
    idx.to_parquet(os.path.join(CACHE, "idx.parquet"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", type=int)
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--merge", action="store_true")
    a = ap.parse_args()
    if a.merge:
        merge()
    else:
        shard(a.shard, a.n)
