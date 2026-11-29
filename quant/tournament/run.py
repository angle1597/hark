"""锦标赛主程序：python quant/tournament/run.py [--limit N]
产出 results.csv / meta.csv / segments.csv / summary.json / navs_full_{a,b}.csv。"""
import argparse
import datetime as dt
import json
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import data as Dm  # noqa
import strats as S  # noqa
import engine as E  # noqa

IS = (dt.date(2023, 1, 3), dt.date(2025, 6, 30))
OOS = (dt.date(2025, 7, 1), dt.date(2026, 11, 27))
FULL = (IS[0], OOS[1])
META_START = dt.date(2024, 1, 1)
SWITCH_COST = 0.003   # 元策略换策略时扣一次往返成本（近似：股票往返≈0.28%）


def kr(dates, a, b):
    ks = [i for i, d in enumerate(dates) if a <= d <= b]
    return ks[0], ks[-1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", default=HERE)
    a = ap.parse_args()
    t0 = time.time()
    D = Dm.load(limit=a.limit)
    print(f"数据就绪 股票{len(D['stocks'])} ETF{len(D['etfs'])} 交易日{len(D['dates'])} {time.time()-t0:.0f}s", flush=True)
    x = S.Ctx(D)
    hs = D["idx"]["hs300"].reindex(x.dates)
    below = (hs < hs.rolling(60).mean()).values
    sigs = {}
    for f in S.ALL:
        t1 = time.time()
        try:
            sigs[f.sname] = E.Sig(x, f(x))
            print(f"信号 {f.sname} {time.time()-t1:.0f}s", flush=True)
        except Exception as e:  # noqa
            import traceback; traceback.print_exc()
            print(f"[失败] {f.sname}: {e}", flush=True)
    rows, navfull = [], {"a": {}, "b": {}}
    periods = {"IS": IS, "OOS": OOS, "FULL": FULL}
    for name, sg in sigs.items():
        for mode in ("a", "b"):
            for pn, (pa, pb) in periods.items():
                k0, k1 = kr(x.dates, pa, pb)
                nv, rd, fl, op = E.run(x, sg, k0, k1, mode)
                st = E.stats(nv, rd, fl)
                rows.append({"strategy": name, "category": S.CAT[name], "mode": mode, "period": pn, "variant": "原版", **st})
                if pn == "FULL":
                    navfull[mode][name] = nv
        print(f"回测 {name} {time.time()-t0:.0f}s", flush=True)
    # 基准：沪深300 指数
    for pn, (pa, pb) in periods.items():
        k0, k1 = kr(x.dates, pa, pb)
        st = E.stats(hs.iloc[k0:k1 + 1])
        for mode in ("a", "b"):
            rows.append({"strategy": "沪深300指数", "category": "基准", "mode": mode, "period": pn, "variant": "原版", **st})
    res = pd.DataFrame(rows)
    # 样本内前 5（按夏普；排除基准）
    top5 = {}
    for mode in ("a", "b"):
        r = res[(res["mode"] == mode) & (res["period"] == "IS") & (res["category"] != "基准")].sort_values("sharpe", ascending=False)
        top5[mode] = r["strategy"].head(5).tolist()
        for name in top5[mode]:
            for pn in ("IS", "OOS", "FULL"):
                k0, k1 = kr(x.dates, *periods[pn])
                nv, rd, fl, op = E.run(x, sigs[name], k0, k1, mode, improved=True, hs_ma60_below=below)
                st = E.stats(nv, rd, fl)
                rows.append({"strategy": name, "category": S.CAT[name], "mode": mode, "period": pn, "variant": "改良(-8%止损+HS300<MA60空仓)", **st})
    res = pd.DataFrame(rows)
    res.to_csv(os.path.join(a.out, "results.csv"), index=False, float_format="%.4f")
    # ---------- 滚动再选元策略 ----------
    meta_rows, meta_navs = [], {}
    for mode in ("a", "b"):
        nvdf = pd.DataFrame(navfull[mode])
        pd.DataFrame(nvdf).to_csv(os.path.join(a.out, f"navs_full_{mode}.csv"), float_format="%.2f")
        rets = nvdf.pct_change().fillna(0)
        pool = [c for c in nvdf.columns if S.CAT[c] != "基准"]
        ds = pd.Series(nvdf.index)
        me_idx = [i for i in range(len(ds) - 1) if (ds[i].year, ds[i].month) != (ds[i + 1].year, ds[i + 1].month)]
        for topn in (1, 2):
            choice, daily = [], pd.Series(0.0, index=nvdf.index)
            prev = None
            started = False
            for mi, i in enumerate(me_idx):
                d = ds[i]
                if ds[i + 1] < META_START:
                    continue
                lb = d - pd.DateOffset(months=6)
                win = rets[(nvdf.index > lb.date()) & (nvdf.index <= d)][pool]
                if len(win) < 100:
                    continue
                sh = win.mean() / win.std().replace(0, np.nan) * np.sqrt(244)
                tot = (1 + win).prod() - 1
                order = pd.DataFrame({"sh": sh, "tot": tot}).sort_values(["sh", "tot"], ascending=False)
                pick = order.index[:topn].tolist()
                nxt = me_idx[mi + 1] if mi + 1 < len(me_idx) else len(ds) - 1
                seg = rets.iloc[i + 1:nxt + 1][pick].mean(1)
                if prev is not None:
                    turn = len(set(pick) - set(prev)) / topn
                    if turn > 0 and len(seg):
                        seg.iloc[0] -= SWITCH_COST * turn
                daily.iloc[i + 1:nxt + 1] = seg.values
                choice.append({"mode": mode, "topn": topn, "month": str(ds[i + 1])[:7], "picked": "+".join(pick),
                               "trail6m_sharpe": "+".join(f"{sh[p]:.2f}" for p in pick)})
                prev = pick
                started = True
            st_i = [i for i, d in enumerate(nvdf.index) if d >= META_START][0]
            nv = (1 + daily.iloc[st_i:]).cumprod()
            meta_navs[f"{mode}_top{topn}"] = nv
            meta_rows += choice
    meta = pd.DataFrame(meta_rows)
    meta.to_csv(os.path.join(a.out, "meta_choices.csv"), index=False)
    # 元策略与对照的统计：2024-01~2026-11 全段 与 2025-07 起样本外段
    cmp_rows = []
    k_meta = [i for i, d in enumerate(x.dates) if d >= META_START][0]
    for mode in ("a", "b"):
        best = top5[mode][0]
        series = {f"滚动再选 top1": meta_navs[f"{mode}_top1"], f"滚动再选 top2等权": meta_navs[f"{mode}_top2"],
                  f"固定最优({best})": navfull[mode][best][navfull[mode][best].index >= META_START],
                  "BM-01 买入持有510300": navfull[mode]["BM-01 买入持有510300"][navfull[mode]["BM-01 买入持有510300"].index >= META_START],
                  "沪深300指数": hs[hs.index >= META_START].dropna()}
        for nm, s in series.items():
            for seg, (pa, pb) in {"2024-01~2026-11": (META_START, FULL[1]), "OOS 2025-07~2026-11": OOS}.items():
                ss = s[(s.index >= pa) & (s.index <= pb)]
                cmp_rows.append({"mode": mode, "series": nm, "segment": seg, **E.stats(ss)})
    cmp = pd.DataFrame(cmp_rows)
    cmp.to_csv(os.path.join(a.out, "meta.csv"), index=False, float_format="%.4f")
    # ---------- 2025-07 前后分段 ----------
    seg = res[(res["variant"] == "原版") & res["period"].isin(["IS", "OOS"])].pivot_table(
        index=["strategy", "category", "mode"], columns="period", values=["annualized", "sharpe", "max_drawdown"]).reset_index()
    seg.columns = [" ".join(c).strip() for c in seg.columns]
    seg["annualized 变化"] = seg["annualized OOS"] - seg["annualized IS"]
    seg.to_csv(os.path.join(a.out, "segments.csv"), index=False, float_format="%.4f")
    cat = seg.groupby(["mode", "category"])[["annualized IS", "annualized OOS", "sharpe IS", "sharpe OOS"]].mean().reset_index()
    cat.to_csv(os.path.join(a.out, "segments_by_category.csv"), index=False, float_format="%.4f")
    summ = {"universe_stocks": len(D["stocks"]), "etfs": D["etfs"], "top5_IS": top5, "runtime_s": round(time.time() - t0),
            "IS": [str(z) for z in IS], "OOS": [str(z) for z in OOS], "built_at": str(dt.datetime.now())}
    json.dump(summ, open(os.path.join(a.out, "summary.json"), "w"), ensure_ascii=False, indent=1)
    pd.set_option("display.width", 250); pd.set_option("display.max_rows", 500)
    print(res[res["period"] != "FULL"].round(3).to_string())
    print(cmp.round(3).to_string())
    print(cat.round(3).to_string())
    print(json.dumps(summ, ensure_ascii=False))


if __name__ == "__main__":
    main()
