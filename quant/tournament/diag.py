"""诊断（不参与选拔、不调参）：胜出候选的逐笔交易、分年收益、持仓数敏感性。产出 diag_*.csv。"""
import datetime as dt
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import data as Dm  # noqa
import strats as S  # noqa
import engine as E  # noqa
from run import IS, OOS, FULL, kr  # noqa

D = Dm.load()
x = S.Ctx(D)
names = {f.sname: f for f in S.ALL}
want = ["TA-40 技术因子", "TA-32 相对强弱RRG", "TA-17 季节性", "TA-46 TD序列", "BL-2 低波动", "BL-3 20日反转", "TA-55 Renko", "BL-5 红利低波ETF动量轮动"]
rows, yrs, sens = [], [], []
for nm in want:
    sg = E.Sig(x, names[nm](x))
    for mode in ("a", "b"):
        k0, k1 = kr(x.dates, *FULL)
        nv, rd, fl, op = E.run(x, sg, k0, k1, mode)
        for z in rd:
            rows.append({"strategy": nm, "mode": mode, **z, "name": D["names"].get(z["code"], "")})
        s = pd.Series(nv.values, index=pd.to_datetime(nv.index))
        for y, g in s.groupby(s.index.year):
            yrs.append({"strategy": nm, "mode": mode, "year": y, "ret": g.iloc[-1] / g.iloc[0] - 1})
    print("done", nm, flush=True)
# 持仓数敏感性：同一规则，只改同时持仓上限（诊断集中度运气，不用于选拔）
for nm in ["TA-40 技术因子", "BL-3 20日反转", "BL-2 低波动", "TA-32 相对强弱RRG"]:
    sg = E.Sig(x, names[nm](x))
    for n in (1, 2, 3, 5, 10):
        E.MODES[f"n{n}"] = dict(cap=1000000, maxn=n)
        for pn, per in {"IS": IS, "OOS": OOS}.items():
            k0, k1 = kr(x.dates, *per)
            nv, rd, fl, op = E.run(x, sg, k0, k1, f"n{n}")
            sens.append({"strategy": nm, "maxn": n, "period": pn, **E.stats(nv, rd, fl)})
pd.DataFrame(rows).to_csv(os.path.join(HERE, "diag_rounds.csv"), index=False, float_format="%.4f")
pd.DataFrame(yrs).to_csv(os.path.join(HERE, "diag_by_year.csv"), index=False, float_format="%.4f")
pd.DataFrame(sens).to_csv(os.path.join(HERE, "diag_maxn_sensitivity.csv"), index=False, float_format="%.4f")
print(pd.DataFrame(sens).round(3).to_string())
