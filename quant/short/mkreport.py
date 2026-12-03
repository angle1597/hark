"""从 out/final.json、out/grid.csv 生成 REPORT.md 中的表格段（REPORT_TABLES.md）。"""
import json, os
import pandas as pd
H = os.path.dirname(os.path.abspath(__file__))
d = json.load(open(os.path.join(H, "out", "final.json")))
for v in d["official"].values():
    v["signal"], v["exit"] = v["signal"].replace("|", "·"), v["exit"].replace("|", "·")
T = pd.read_csv(os.path.join(H, "out", "grid.csv"))
T["signal"] = T["signal"].str.replace("|", "·", regex=False)
T["exit"] = T["exit"].str.replace("|", "·", regex=False)
pc = lambda x: "—" if x is None or x != x else f"{x*100:+.1f}%"  # noqa
f2 = lambda x: "—" if x is None or x != x else f"{x:.2f}"  # noqa
L = []
L.append("### 正式候选（每族开发期选出的那一组）两段核心指标\n")
L.append("| 族 | 信号 | 出场/择时 | 段 | 年化 | 最大回撤 | 胜率 | 平均持有(日) | 交易次数 | 盈亏比 | 去掉最好5笔年化 | 零费用年化(诊断) |")
L.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
for f, v in d["official"].items():
    for per, nm in (("dev", "开发期"), ("hold", "留出期")):
        m = v[per]
        L.append(f"| {f} | {v['signal']} | {v['exit']} | {nm} | {pc(m['ann'])} | {pc(m['mdd'])} | {pc(m['win'])} | {f2(m['avg_days'])} | {m['n']} | {f2(m['pl_ratio'])} | {pc(m['ann_ex5'])} | {pc(v[per+'_nocost']['ann'])} |")
b, r3 = d["bench_510300"], d["research3_main_holdout"]
for nm, m in (("510300 持有", b["dev"]),):
    L.append(f"| 基准 | 510300 持有 | — | 开发期 | {pc(m['ann'])} | {pc(m['mdd'])} | — | — | — | — | — | — |")
L.append(f"| 基准 | 510300 持有 | — | 留出期 | {pc(b['hold']['ann'])} | {pc(b['hold']['mdd'])} | — | — | — | — | — | — |")
L.append(f"| 对照 | 第三轮主策略（多因子等权单只月末调仓） | — | 留出期 | {pc(r3['ann'])} | {pc(r3['mdd'])} | — | — | 14 | — | — | — |")
L.append("\n### 过关检查（留出期）\n")
L.append("| 族 | 年化>10% | 回撤<30% | 去掉最好5笔>0 | ≥3/5年为正 | 开发期不亏 | 结论 |")
L.append("|---|---|---|---|---|---|---|")
for f, v in d["official"].items():
    c = v["checks"]
    yn = lambda x: "✓" if x else "✗"  # noqa
    L.append(f"| {f} | {yn(c['ann>10%'])} | {yn(c['mdd<30%'])} | {yn(c['ex5>0'])} | {yn(c['3/5年为正'])} | {yn(c['开发期不亏'])} | {'过关' if v['pass'] else '不过关'} |")
L.append("\n### 留出期逐年（12月~次年11月）\n")
ks = list(b["hold"]["hyears"].keys())
L.append("| 族 | " + " | ".join(ks) + " |")
L.append("|---|" + "---|" * len(ks))
for f, v in d["official"].items():
    L.append(f"| {f} | " + " | ".join(pc(v["hold"]["hyears"].get(k)) for k in ks) + " |")
L.append("| 510300 | " + " | ".join(pc(b["hold"]["hyears"].get(k)) for k in ks) + " |")
L.append("| 第三轮主策略 | " + " | ".join(pc(r3["hyears"].get(k)) for k in ks) + " |")
L.append("\n### 开发期逐年（自然年）\n")
ys = sorted({y for v in d["official"].values() for y in v["dev"]["yearly"]})
L.append("| 族 | " + " | ".join(ys) + " |")
L.append("|---|" + "---|" * len(ys))
for f, v in d["official"].items():
    L.append(f"| {f} | " + " | ".join(pc(v["dev"]["yearly"].get(y)) for y in ys) + " |")
L.append("| 510300 | " + " | ".join(pc(b["dev"]["yearly"].get(y)) for y in ys) + " |")
L.append("\n### 全部 70 组（开发期 / 留出期；留出期只看不挑）\n")
L.append("| # | 族 | 信号 | 出场/择时 | 开发年化 | 开发回撤 | 开发笔数 | 留出年化 | 留出回撤 | 留出笔数 | 留出去5笔 | 正式候选 |")
L.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
for _, r in T.iterrows():
    L.append(f"| {r.id} | {r.family} | {r.signal} | {r.exit} | {pc(r.dev_ann)} | {pc(r.dev_mdd)} | {r.dev_n} | {pc(r.hold_ann)} | {pc(r.hold_mdd)} | {r.hold_n} | {pc(r.hold_ann_ex5)} | {'★' if r.official else ''} |")
open(os.path.join(H, "REPORT_TABLES.md"), "w").write("\n".join(L) + "\n")
print("\n".join(L[:40]))
