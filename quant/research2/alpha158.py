"""Qlib Alpha158 特征（按 qlib.contrib.data.loader.Alpha158DL 默认配置逐条用 pandas 重写，158 个）。
输入复权 OHLC + 成交量宽表；只在采样点 (date_idx, col_idx) 取值，降低内存。"""
import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

EPS = 1e-12
WINS = [5, 10, 20, 30, 60]


def _rank_last(df, d):
    return df.rolling(d, min_periods=d).rank(pct=True)


def _idx(df, d, fn):
    v = df.values.astype("float32")
    out = np.full(v.shape, np.nan, dtype="float32")
    for j0 in range(0, v.shape[1], 400):
        blk = v[:, j0:j0 + 400]
        sw = sliding_window_view(blk, d, axis=0)  # (T-d+1, n, d)
        bad = np.isnan(sw).any(-1)
        a = fn(np.nan_to_num(sw, nan=-np.inf if fn is np.argmax else np.inf), axis=-1).astype("float32") + 1
        a[bad] = np.nan
        out[d - 1:, j0:j0 + 400] = a
    return pd.DataFrame(out, index=df.index, columns=df.columns)


def _slope_stats(y, d):
    t = pd.Series(np.arange(len(y), dtype="float64"), index=y.index)
    Sy = y.rolling(d, min_periods=d).sum()
    Sty = y.mul(t, axis=0).rolling(d, min_periods=d).sum()
    Syy = (y * y).rolling(d, min_periods=d).sum()
    t0 = t - (d - 1)
    Sxy = Sty - Sy.mul(t0, axis=0)
    mx, vx = (d - 1) / 2, (d * d - 1) / 12
    my = Sy / d
    cov = Sxy / d - mx * my
    vy = Syy / d - my * my
    slope = cov / vx
    rsq = cov * cov / (vx * vy.where(vy > 0))
    inter = my - slope * mx
    resi = y - (inter + slope * (d - 1))
    return slope, rsq, resi


def _corr(x, y, d):
    mx, my = x.rolling(d, min_periods=d).mean(), y.rolling(d, min_periods=d).mean()
    cxy = (x * y).rolling(d, min_periods=d).mean() - mx * my
    vx = (x * x).rolling(d, min_periods=d).mean() - mx * mx
    vy = (y * y).rolling(d, min_periods=d).mean() - my * my
    return cxy / np.sqrt((vx * vy).where((vx > 1e-12) & (vy > 1e-12)))


def features(O, H, L, C, V, VWAP, take):
    """take(df)->1d array：在采样点取值。返回 (names, list of arrays)。"""
    O, H, L, C = [x.astype("float64") for x in (O, H, L, C)]
    V = V.astype("float64")
    names, cols = [], []

    def add(n, df):
        df = df.replace([np.inf, -np.inf], np.nan)
        names.append(n)
        cols.append(take(df).astype("float32"))

    hl = H - L + EPS
    add("KMID", (C - O) / O); add("KLEN", (H - L) / O); add("KMID2", (C - O) / hl)
    mx, mn = np.maximum(O, C), np.minimum(O, C)
    add("KUP", (H - mx) / O); add("KUP2", (H - mx) / hl)
    add("KLOW", (mn - L) / O); add("KLOW2", (mn - L) / hl)
    add("KSFT", (2 * C - H - L) / O); add("KSFT2", (2 * C - H - L) / hl)
    add("OPEN0", O / C); add("HIGH0", H / C); add("LOW0", L / C); add("VWAP0", VWAP / C)
    C1 = C.shift(1)
    dC = C - C1
    up, dn, adC = dC.clip(lower=0), (-dC).clip(lower=0), dC.abs()
    V1 = V.shift(1)
    dV = V - V1
    vup, vdn, adV = dV.clip(lower=0), (-dV).clip(lower=0), dV.abs()
    lv = np.log(V + 1)
    rc = C / C1
    lvr = np.log(V / V1.where(V1 > 0) + 1)
    wv = (rc - 1).abs() * V
    for d in WINS:
        r = lambda df: df.rolling(d, min_periods=d)  # noqa
        add(f"ROC{d}", C.shift(d) / C)
        add(f"MA{d}", r(C).mean() / C)
        add(f"STD{d}", r(C).std() / C)
        sl, rsq, resi = _slope_stats(C, d)
        add(f"BETA{d}", sl / C); add(f"RSQR{d}", rsq); add(f"RESI{d}", resi / C)
        hmax, lmin = r(H).max(), r(L).min()
        add(f"MAX{d}", hmax / C); add(f"MIN{d}", lmin / C)
        add(f"QTLU{d}", r(C).quantile(0.8) / C); add(f"QTLD{d}", r(C).quantile(0.2) / C)
        add(f"RANK{d}", _rank_last(C, d))
        add(f"RSV{d}", (C - lmin) / (hmax - lmin + EPS))
        imx, imn = _idx(H, d, np.argmax), _idx(L, d, np.argmin)
        add(f"IMAX{d}", imx / d); add(f"IMIN{d}", imn / d); add(f"IMXD{d}", (imx - imn) / d)
        add(f"CORR{d}", _corr(C, lv, d)); add(f"CORD{d}", _corr(rc, lvr, d))
        cp, cn = r((C > C1).astype(float)).mean(), r((C < C1).astype(float)).mean()
        add(f"CNTP{d}", cp); add(f"CNTN{d}", cn); add(f"CNTD{d}", cp - cn)
        sa = r(adC).sum() + EPS
        sp, sn = r(up).sum() / sa, r(dn).sum() / sa
        add(f"SUMP{d}", sp); add(f"SUMN{d}", sn); add(f"SUMD{d}", sp - sn)
        add(f"VMA{d}", r(V).mean() / (V + EPS)); add(f"VSTD{d}", r(V).std() / (V + EPS))
        add(f"WVMA{d}", r(wv).std() / (r(wv).mean() + EPS))
        sva = r(adV).sum() + EPS
        vp, vn = r(vup).sum() / sva, r(vdn).sum() / sva
        add(f"VSUMP{d}", vp); add(f"VSUMN{d}", vn); add(f"VSUMD{d}", vp - vn)
        print(f"  Alpha158 窗口 {d} 完成，累计 {len(names)} 个", flush=True)
    return names, cols
