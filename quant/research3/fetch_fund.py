"""第三轮基本面数据（含已退市股，避免幸存者偏差）。
东方财富 F10「主要财务指标」RPT_F10_FINANCE_MAINFINADATA 逐股拉全部报告期（已退市公司也保留历史，
数据中心截面表 RPT_LICO_FN_CPD 只含当前在市公司，故不用）。行业取 F10 基本资料 EM2016 一级行业（当前/最后分类）。
现金分红取 F10 分红 RPT_F10_DIVIDEND_MAIN（除息日 + 每股派现）。
股票清单 = research2 缓存 meta.csv（在市 + 已退市主板股）。输出 quant/research3/cache/fund.parquet、industry.csv。
字段：EPSJB 基本每股收益(累计)、EPSKCJB 扣非每股收益、BPS 每股净资产、PARENTNETPROFIT 归母净利润(累计)、
KCFJCXSYJLR 扣非净利润(累计)、ROEJQ 加权ROE、MGJYXJJE 每股经营现金流、NOTICE_DATE 公告日。"""
import concurrent.futures as cf
import json
import os
import re
import time
import urllib.parse
import urllib.request

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
R2C = os.path.join(os.path.dirname(HERE), "research2", "cache")
OUT = os.path.join(HERE, "cache")
URL = "https://datacenter.eastmoney.com/securities/api/data/get"
FIELDS = "SECUCODE,REPORT_DATE,NOTICE_DATE,EPSJB,EPSKCJB,BPS,PARENTNETPROFIT,KCFJCXSYJLR,ROEJQ,MGJYXJJE,TOTALOPERATEREVE"


def get(params):
    for i in range(4):
        try:
            with urllib.request.urlopen(URL + "?" + urllib.parse.urlencode(params), timeout=25) as r:
                j = json.loads(r.read())
            return (j.get("result") or {}).get("data") or []
        except Exception:  # noqa
            time.sleep(1.5 + 2.5 * i)
    return None


def secu(code):
    c6 = code[-6:]
    return f"{c6}.{'SH' if c6.startswith('6') else 'SZ'}"


def one(code):
    s = secu(code)
    fin = get({"type": "RPT_F10_FINANCE_MAINFINADATA", "sty": FIELDS, "filter": f'(SECUCODE="{s}")',
               "p": 1, "ps": 200, "sr": -1, "st": "REPORT_DATE"})
    org = get({"type": "RPT_F10_BASIC_ORGINFO", "sty": "SECUCODE,EM2016", "filter": f'(SECUCODE="{s}")', "p": 1, "ps": 5})
    div = get({"type": "RPT_F10_DIVIDEND_MAIN", "sty": "SECUCODE,EX_DIVIDEND_DATE,IMPL_PLAN_PROFILE,ASSIGN_PROGRESS,REPORT_DATE",
               "filter": f'(SECUCODE="{s}")', "p": 1, "ps": 200})
    return code, fin, org, div


def main():
    os.makedirs(OUT, exist_ok=True)
    meta = pd.read_csv(os.path.join(R2C, "meta.csv"), dtype=str)
    codes = meta["code"].tolist()
    t0, rows, ind, fail, divs = time.time(), [], {}, [], []
    with cf.ThreadPoolExecutor(10) as ex:
        for n, (code, fin, org, div) in enumerate(ex.map(one, codes)):
            for r in div or []:
                m = re.search(r"派([0-9.]+)元", str(r.get("IMPL_PLAN_PROFILE") or ""))
                if r.get("EX_DIVIDEND_DATE") and m:
                    divs.append({"code": code, "ex": str(r["EX_DIVIDEND_DATE"])[:10], "dps": float(m.group(1)) / 10,
                                 "fy": str(r.get("REPORT_DATE") or "")[:4]})
            if fin is None:
                fail.append(code)
            elif fin:
                d = pd.DataFrame(fin)
                d["code"] = code
                rows.append(d)
            if org:
                ind[code] = str(org[0].get("EM2016") or "").split("-")[0]
            if n % 400 == 0:
                print(f"  {n}/{len(codes)} 有财报 {len(rows)} 失败 {len(fail)} {time.time()-t0:.0f}s", flush=True)
    df = pd.concat(rows, ignore_index=True)
    for c in ("REPORT_DATE", "NOTICE_DATE"):
        df[c] = pd.to_datetime(df[c].astype(str).str[:10], errors="coerce")
    df = df.drop(columns=["SECUCODE"])
    df.to_parquet(os.path.join(OUT, "fund.parquet"), index=False)
    pd.DataFrame(divs).to_csv(os.path.join(OUT, "dividends.csv"), index=False)
    print(f"现金分红记录 {len(divs)} 条，{len(set(d['code'] for d in divs))} 只", flush=True)
    pd.Series(ind, name="industry").rename_axis("code").to_csv(os.path.join(OUT, "industry.csv"))
    dl = set(meta.loc[meta["status"] == "0", "code"])
    print(f"财报 {len(df)} 行，{df['code'].nunique()} 只（其中已退市 {len(set(df['code']) & dl)}/{len(dl)}），"
          f"行业 {len(ind)} 只，失败 {len(fail)}，{time.time()-t0:.0f}s", flush=True)
    if len(fail) > 0.05 * len(codes):
        raise SystemExit("失败过多")


if __name__ == "__main__":
    main()
