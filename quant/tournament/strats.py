"""锦标赛策略定义。每个策略 = 入场矩阵 entry(日×码, 收盘后可知) + 排序分 score + 离场判定。
统一约定（档案未写清处，见 TOURNAMENT.md「口径记录」）：
- 组合口径由锦标赛统一（单票满仓 / 等权≤5只），档案里的分级仓位(建仓40%→加至70%)不复现，只取「首次建仓」条件为入场。
- 离场取档案的「清仓/止损」规则；档案无清仓规则时，用第一条减仓规则作离场。「减半」类规则不复现。
- 同日多只候选：档案未规定排序的，统一按当日成交额从大到小（流动性优先）。
"""
import numpy as np
import pandas as pd

CAT = {}  # 策略 -> 类别（趋势/反转/小盘/低波/红利/形态/量价/季节/轮动/基准）


def reg(name, cat):
    def deco(f):
        f.sname, f.cat = name, cat
        CAT[name] = cat
        return f
    return deco


class Ctx:
    def __init__(s, D):
        P = D["P"]
        s.D, s.dates = D, D["dates"]
        s.O, s.H, s.L, s.C = P["open"], P["high"], P["low"], P["close"]
        s.V, s.A, s.T = P["vol"], P["amount"], P["turn"]
        s.stocks, s.etfs = D["stocks"], D["etfs"]
        s.k = {d: i for i, d in enumerate(s.dates)}
        s._c = {}

    def S(s, df):
        return df[s.stocks]

    def cache(s, key, fn):
        if key not in s._c:
            s._c[key] = fn()
        return s._c[key]

    def atr(s, n=14, cols=None):
        def f():
            pc = s.C.shift(1)
            tr = pd.concat([(s.H - s.L), (s.H - pc).abs(), (s.L - pc).abs()]).groupby(level=0).max().reindex(s.dates)
            return tr.rolling(n).mean()
        return s.cache(f"atr{n}", f)

    def month_end(s):
        def f():
            ds = pd.Series(s.dates)
            m = ds.map(lambda d: (d.year, d.month))
            return (m != m.shift(-1)).values
        return s.cache("me", f)

    def universe(s):
        """主板非ST(按当前名称)、上市≥120交易日（按有数据的K线计数）、当日成交额≥1亿。"""
        def f():
            C = s.S(s.C)
            n = C.notna().cumsum()
            return (n >= 120) & (s.S(s.A) >= 1e8) & C.notna()
        return s.cache("U", f)


def _lim_up_oneword(x):
    C, O, H, L = x.C, x.O, x.H, x.L
    return (O == H) & (H == L) & (C >= (C.shift(1) * 1.10).round(2) - 0.011)


def _swing(series_mat, w, kind):
    """左右各 w 根的极值点，在 i+w 根收盘后才确认。返回 (最近确认值, 上一个确认值) 两个宽表。"""
    roll = series_mat.rolling(2 * w + 1, center=True)
    ext = roll.max() if kind == "high" else roll.min()
    isx = (series_mat == ext)
    val = series_mat.where(isx).shift(w)  # 确认日
    last1 = val.ffill()
    last2 = val.apply(lambda col: col.dropna().shift(1).reindex(col.index).ffill())
    return last1, last2


# ---------------------------------------------------------------- TA 流派
@reg("TA-01 道氏理论", "趋势")
def ta01(x):
    C, H, L, V = x.S(x.C), x.S(x.H), x.S(x.L), x.S(x.V)
    sh1, sh2 = _swing(H, 5, "high")
    sl1, sl2 = _swing(L, 5, "low")
    up = (sh1 > sh2) & (sl1 > sl2)
    ma60 = C.rolling(60).mean()
    volok = V.rolling(5).mean() / V.rolling(20).mean() >= 0.9

    def idx_state(s):
        df = s.to_frame("c")
        a1, a2 = _swing(df["c"].to_frame(), 5, "high")
        b1, b2 = _swing(df["c"].to_frame(), 5, "low")
        st = np.where((a1 > a2) & (b1 > b2), "up", np.where((a1 < a2) & (b1 < b2), "down", "range"))
        return pd.Series(st[:, 0], index=s.index)
    hs = x.D["idx"]["hs300"].reindex(x.dates)
    c2 = x.D["idx"]["csi2000"].reindex(x.dates).ffill()
    s1, s2 = idx_state(hs), idx_state(c2)
    confirmed = (s1 == s2)
    crash = (s1 == "down") & (hs / hs.shift(20) - 1 < -0.08)
    gate = (confirmed & ~crash).values[:, None]
    entry = up & (C > ma60) & volok & gate
    lh = sh1 < sh2
    exit_ = (lh & (C < sl1)) | pd.DataFrame(np.repeat(crash.values[:, None], C.shape[1], 1), index=C.index, columns=C.columns)
    score = C / C.shift(60) - 1  # 档案：选 60 日涨幅排名靠前
    return dict(entry=entry, score=score, exit=exit_)


@reg("TA-05 蜡烛图", "形态")
def ta05(x):
    C, O, H, L = x.S(x.C), x.S(x.O), x.S(x.H), x.S(x.L)
    rng = (H - L).replace(0, np.nan)
    body = (C - O).abs()
    br = body / rng
    lower = (np.minimum(O, C) - L) / rng
    upper = (H - np.maximum(O, C)) / rng
    hammer = (br < 0.3) & (lower >= 0.6) & (upper <= 0.1)
    pO, pC = O.shift(1), C.shift(1)
    engulf = (pC < pO) & (C > O) & (C >= pO) & (O <= pC)
    harami = (pC < pO) & ((pO - pC) / rng.shift(1) > 0.5) & (C > O) & (C < pO) & (O > pC)
    ppO, ppC = O.shift(2), C.shift(2)
    star = (ppC < ppO) & (br.shift(2) > 0.5) & (br.shift(1) < 0.3) & (C > O) & (C > (ppO + ppC) / 2)
    pat = hammer | engulf | harami | star
    atr = x.atr(14)[x.stocks]
    low60 = L.shift(1).rolling(60).min()
    ma60 = C.rolling(60).mean()
    near = ((L - low60).abs() <= atr) | ((L - ma60).abs() <= atr)
    entry = pat & near & (br <= 0.8) & ~_lim_up_oneword(x)[x.stocks]
    return dict(entry=entry, score=x.S(x.A), level=L, exit_rule="close_below_level")  # 收盘跌破信号K低点清仓


@reg("TA-06 缺口理论", "形态")
def ta06(x):
    C, O, H, L, V = x.S(x.C), x.S(x.O), x.S(x.H), x.S(x.L), x.S(x.V)
    pH = H.shift(1)
    gap = (L > pH) & ((L - pH) / C.shift(1) >= 0.01)
    brk = C > H.shift(1).rolling(20).max()
    vol = V > 1.5 * V.shift(1).rolling(20).mean()
    oneword = (O == H) & (H == L)
    g = gap & brk & vol & ~oneword
    lvl = pH.where(g)  # 缺口下沿
    # 3 个交易日内未回补（收盘未跌回下沿）后入场
    ok = g.shift(3, fill_value=False)
    l3 = lvl.shift(3)
    minc = C.rolling(3).min()
    entry = ok & (minc > l3)
    return dict(entry=entry, score=x.S(x.A), level=l3, exit_rule="close_le_level")


@reg("TA-07 点数图", "趋势")
def ta07(x):
    C = x.S(x.C)
    atr20 = x.atr(20)[x.stocks]
    k0 = max(0, x.k.get(min(d for d in x.dates if d.year == 2023)) - 1)
    E = np.zeros(C.shape, bool)
    X = np.zeros(C.shape, bool)
    for j, c in enumerate(C.columns):
        a = atr20[c].iloc[k0]
        if not np.isfinite(a):
            a = atr20[c].dropna().iloc[0] if atr20[c].notna().any() else np.nan
        if not np.isfinite(a):
            continue
        box = max(round(0.5 * a, 2), 0.02)
        cs = C[c].values
        cols = []  # [dir, hi, lo]
        for i, p in enumerate(cs):
            if not np.isfinite(p):
                continue
            if not cols:
                cols.append([1, p, p]); continue
            d, hi, lo = cols[-1]
            if d == 1:
                if p >= hi + box:
                    cols[-1][1] = hi + box * np.floor((p - hi) / box)
                    xs = [cc for cc in cols[:-1] if cc[0] == 1]
                    if xs and cols[-1][1] > xs[-1][1] and hi <= xs[-1][1] and len(cols) >= 3:
                        os_ = [cc for cc in cols if cc[0] == -1]
                        stop = os_[-1][2] if os_ else lo
                        base_lo = min(cc[2] for cc in cols[-6:])
                        ncol = len(cols[-6:])
                        risk = cols[-1][1] - stop
                        if risk > 0 and ncol * box * 3 >= 2 * risk:  # 水平计数：列数×格值×转向格数 ≥ 2 倍风险
                            E[i, j] = True
                elif p <= hi - 3 * box:
                    cols.append([-1, hi - box, hi - box * np.floor((hi - p) / box)])
            else:
                if p <= lo - box:
                    cols[-1][2] = lo - box * np.floor((lo - p) / box)
                    os_ = [cc for cc in cols[:-1] if cc[0] == -1]
                    if os_ and cols[-1][2] < os_[-1][2] and lo >= os_[-1][2]:
                        X[i, j] = True
                elif p >= lo + 3 * box:
                    cols.append([1, lo + box * np.floor((p - lo) / box), lo + box])
    entry = pd.DataFrame(E, index=C.index, columns=C.columns)
    ex = pd.DataFrame(X, index=C.index, columns=C.columns)
    return dict(entry=entry, score=x.S(x.A), exit=ex)


@reg("TA-10 一目均衡表", "趋势")
def ta10(x):
    C, H, L = x.S(x.C), x.S(x.H), x.S(x.L)
    tk = (H.rolling(9).max() + L.rolling(9).min()) / 2
    kj = (H.rolling(26).max() + L.rolling(26).min()) / 2
    sa = ((tk + kj) / 2).shift(26)
    sb = ((H.rolling(52).max() + L.rolling(52).min()) / 2).shift(26)
    top, bot = np.maximum(sa, sb), np.minimum(sa, sb)
    atr = x.atr(14)[x.stocks]
    cond = (C > top) & (tk > kj) & (C > C.shift(26))
    entry = cond & ~cond.shift(1, fill_value=False) & ((sa - sb).abs() >= atr)
    return dict(entry=entry, score=x.S(x.A), exit=C < bot)


@reg("TA-17 季节性", "季节")
def ta17(x):
    hs = x.D["idx"]["hs300_full"]["close"].astype(float)
    me = hs.groupby([pd.Index([d.year for d in hs.index]), pd.Index([d.month for d in hs.index])]).last()
    mret = me.pct_change().dropna()
    dates = x.dates
    sig = pd.Series(False, index=dates)
    sell = pd.Series(False, index=dates)
    ds = pd.Series(dates)
    first_idx = ds.groupby(ds.map(lambda d: (d.year, d.month))).apply(lambda s: s.index[0])
    for (y, m), i0 in first_idx.items():
        hist = mret[[(yy < y) and (yy >= y - 15) and mm == m for (yy, mm) in mret.index]]
        if len(hist) < 15:
            continue
        win = (hist > 0).mean()
        t = hist.mean() / (hist.std() / np.sqrt(len(hist)))
        if win > 0.65 and t > 1.5:
            j = i0 - 4  # 信号日收盘 → 次日开盘＝月初前 3 个交易日
            if j >= 0:
                sig.iloc[j] = True
            # 月末清仓：本月最后交易日收盘发出，次月首日开盘卖
            nxt = [v for (yy, mm), v in first_idx.items() if (yy, mm) > (y, m)]
            if nxt:
                sell.iloc[nxt[0] - 1] = True
    cny = {2023: "2023-01-22", 2024: "2024-02-10", 2025: "2025-01-29", 2026: "2026-02-17", 2022: "2022-02-01"}
    for y, s in cny.items():
        d0 = pd.Timestamp(s).date()
        pre = [i for i, d in enumerate(dates) if d < d0]
        post = [i for i, d in enumerate(dates) if d > d0]
        if len(pre) >= 6 and len(post) >= 5:
            sig.iloc[pre[-6]] = True
            sell.iloc[post[4]] = True
    e = pd.DataFrame(False, index=dates, columns=["510300"])
    e["510300"] = sig.values
    ex = pd.DataFrame(False, index=dates, columns=["510300"])
    C = x.C["510300"]
    atr = x.atr(14)["510300"]
    ex["510300"] = sell.values | ((C.shift(1) - C) > 2 * atr).values
    return dict(entry=e, score=e.astype(float), exit=ex, etf=True, max_override=1)


@reg("TA-20 OBV量价", "量价")
def ta20(x):
    C, V = x.S(x.C), x.S(x.V)
    sgn = np.sign(C.diff()).fillna(0)
    obv = (sgn * V.fillna(0)).cumsum()
    entry = (obv > obv.shift(1).rolling(20).max()) & (C <= C.shift(1).rolling(20).max()) & ~_lim_up_oneword(x)[x.stocks]
    ex = (obv < obv.rolling(20).mean()) & (C < C.rolling(20).mean())
    return dict(entry=entry, score=x.S(x.A), exit=ex)


@reg("TA-32 相对强弱RRG", "轮动")
def ta32(x):
    cs = [c for c in x.D["etfs"] if c in __import__("data").SECTOR_ETFS]
    C = x.C[cs]
    rs = C.div(x.C["510300"], axis=0)
    rsr = rs.rolling(20).mean()
    mom = rsr.pct_change(5)
    lead = (rs > rsr) & (mom > 0)
    impr = (rs < rsr) & (mom > 0)
    lag = (rs < rsr) & (mom < 0)
    run = lead.astype(int).groupby((~lead).cumsum()).cumsum() if False else lead.apply(lambda s: s.groupby((~s).cumsum()).cumsum())
    entry = lead & impr.shift(1, fill_value=False) & (run <= 40)
    return dict(entry=entry, score=mom, exit=lag, etf=True, max_override=2)  # 档案：最多 2 个行业


@reg("TA-33 风格轮动", "轮动")
def ta33(x):
    I = x.D["idx"]
    d = x.dates
    r1 = (I["hs300"].reindex(d) / I["csi2000"].reindex(d).ffill()).rolling(20).mean()
    r2 = (I["dividend"].reindex(d) / I["chinext"].reindex(d)).rolling(20).mean()
    E = pd.DataFrame(False, index=d, columns=["510300", "512100", "510880", "159915"])
    X = E.copy()
    for r, a, b in [(r1, "510300", "512100"), (r2, "510880", "159915")]:
        m = r.rolling(60).mean()
        above = r > m
        p5a = above.rolling(5).sum() == 5
        p5b = (~above).rolling(5).sum() == 5
        E[a] = (p5a & ~p5a.shift(1, fill_value=False)).values
        E[b] = (p5b & ~p5b.shift(1, fill_value=False)).values
        X[a] = (~above).values
        X[b] = above.values
    sc = pd.DataFrame(0.0, index=d, columns=E.columns)
    return dict(entry=E, score=sc, exit=X, etf=True, max_override=2)  # 两组比值各选一个风格


@reg("TA-35 均线系统", "趋势")
def ta35(x):
    C, L = x.S(x.C), x.S(x.L)
    m = {n: C.rolling(n).mean() for n in (5, 10, 20, 60)}
    bull = (m[5] > m[10]) & (m[10] > m[20]) & (m[20] > m[60]) & (m[20] > m[20].shift(1))
    pull = (L <= m[20]) & (C >= m[20])
    mx = np.maximum(np.maximum(m[5], m[10]), m[20])
    mn = np.minimum(np.minimum(m[5], m[10]), m[20])
    glue = mx / mn - 1 < 0.02
    bias = (C - m[20]) / m[20] > 0.15
    entry = bull & pull & ~glue & ~bias
    ex = (m[20] < m[60]) & (m[20].shift(1) >= m[60].shift(1))
    ex = ex | (m[20] < m[60])  # 空头排列已形成即清仓
    return dict(entry=entry, score=x.S(x.A), exit=ex)


def _rsi(C, n=14):
    d = C.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


@reg("TA-37 摆动指标", "反转")
def ta37(x):
    C, H, L = x.S(x.C), x.S(x.H), x.S(x.L)
    rsi = _rsi(C)
    pc = C.shift(1)
    tr = np.maximum(np.maximum(H - L, (H - pc).abs()), (L - pc).abs())
    upm, dnm = H.diff(), -L.diff()
    pdm = upm.where((upm > dnm) & (upm > 0), 0.0)
    ndm = dnm.where((dnm > upm) & (dnm > 0), 0.0)
    a = 1 / 14
    atr = tr.ewm(alpha=a, adjust=False).mean()
    pdi = 100 * pdm.ewm(alpha=a, adjust=False).mean() / atr
    ndi = 100 * ndm.ewm(alpha=a, adjust=False).mean() / atr
    adx = (100 * (pdi - ndi).abs() / (pdi + ndi)).ewm(alpha=a, adjust=False).mean()
    ma20 = C.rolling(20).mean()
    trend = (adx > 25) | ((ma20 / ma20.shift(5) - 1).abs() > 0.02)
    rng_entry = (rsi > 40) & (rsi.shift(1) <= 40) & (rsi.rolling(10).min() < 30)
    tr_entry = (C < C.shift(1).rolling(20).min()) & (rsi > rsi.shift(1).rolling(20).min())
    entry = (~trend & rng_entry) | (trend & tr_entry)
    ex = (~trend & (rsi > 80)) | (trend & (C > C.shift(1).rolling(20).max()) & (rsi < rsi.shift(1).rolling(20).max()))
    return dict(entry=entry, score=x.S(x.A), exit=ex)


@reg("TA-38 布林带", "趋势")
def ta38(x):
    C = x.S(x.C)
    mid = C.rolling(20).mean()
    sd = C.rolling(20).std()
    up = mid + 2 * sd
    bw = 4 * sd / mid
    pct = bw.rolling(250).rank(pct=True)
    entry = (pct.shift(1) < 0.2) & (C > up)
    return dict(entry=entry, score=x.S(x.A), exit=C < mid)


@reg("TA-39 海龟", "趋势")
def ta39(x):
    C, H, L = x.S(x.C), x.S(x.H), x.S(x.L)
    pc = C.shift(1)
    tr = np.maximum(np.maximum(H - L, (H - pc).abs()), (L - pc).abs())
    N = tr.ewm(span=20, adjust=False).mean()
    entry = C > H.shift(1).rolling(20).max()
    ex = C < L.shift(1).rolling(10).min()
    return dict(entry=entry, score=x.S(x.A), exit=ex, N=N, exit_rule="turtle")


def _zs(df):
    return df.sub(df.mean(1), axis=0).div(df.std(1), axis=0)


def _monthly_rank(x, raw, pct_exit=None):
    """月末截面打分（越大越好）。入场=月末截面排名；离场=月末跌出阈值。"""
    U = x.universe()
    sc = raw.where(U)
    me = x.month_end()
    rk = sc.rank(1, ascending=False)
    n = U.sum(1)
    return sc, rk, n, me


@reg("TA-40 技术因子", "反转")
def ta40(x):
    C, T = x.S(x.C), x.S(x.T)
    r = C.pct_change()
    f1 = -(C / C.shift(20) - 1)
    f2 = -T.rolling(20).mean()
    f3 = -r.rolling(20).std()
    U = x.universe()
    comp = (_zs(f1.where(U)) + _zs(f2.where(U)) + _zs(f3.where(U)))
    # 市值中性化（行业历史分类无免费来源，行业中性化降级跳过）
    fmv = np.log((x.S(x.A) / x.S(x.T).replace(0, np.nan)).rolling(20).median())
    res = comp.copy()
    for i in range(len(res)):
        y, z = comp.iloc[i].values, fmv.iloc[i].values
        ok = np.isfinite(y) & np.isfinite(z)
        if ok.sum() > 50:
            b = np.polyfit(z[ok], y[ok], 1)
            res.iloc[i, ok] = y[ok] - (b[0] * z[ok] + b[1])
    return dict(monthly=True, score=res, exit_pct=0.20, top_pct=0.10, top_max=20)


# ---------------------------------------------------------------- 文献基线
def _fmv(x):
    return (x.S(x.A) / x.S(x.T).replace(0, np.nan)).rolling(20).median()


@reg("BL-1 小市值", "小盘")
def bl1(x):
    return dict(monthly=True, score=-_fmv(x))


@reg("BL-2 低波动", "低波")
def bl2(x):
    return dict(monthly=True, score=-x.S(x.C).pct_change().rolling(60).std())


@reg("BL-3 20日反转", "反转")
def bl3(x):
    C = x.S(x.C)
    return dict(monthly=True, score=-(C / C.shift(20) - 1))


@reg("BL-4 动量(120-20)", "趋势")
def bl4(x):
    C = x.S(x.C)
    return dict(monthly=True, score=C.shift(20) / C.shift(120) - 1)


@reg("BL-5 红利低波ETF动量轮动", "红利")
def bl5(x):
    cs = ["510880", "512890", "510300", "159915", "511010"]
    C = x.C[cs]
    m = C / C.shift(20) - 1
    best = m.fillna(-9).idxmax(1).where(m.notna().any(axis=1))
    E = pd.DataFrame({c: (best == c) for c in cs})
    X = ~E
    return dict(entry=E, score=m, exit=X, etf=True, max_override=1)


@reg("BM-01 买入持有510300", "基准")
def bm01(x):
    E = pd.DataFrame(True, index=x.dates, columns=["510300"])
    return dict(entry=E, score=E.astype(float), exit=~E, etf=True, max_override=1)


@reg("TA-46 TD序列", "反转")
def ta46(x):
    C, O, H, L = x.S(x.C), x.S(x.O), x.S(x.H), x.S(x.L)
    atr = x.atr(14)[x.stocks]
    Cv, Hv, Lv = C.values, H.values, L.values
    n, m = Cv.shape
    setup_done = np.zeros((n, m), bool)
    risk = np.full((n, m), np.nan)
    sell13 = np.zeros((n, m), bool)
    for j in range(m):
        bc = sc = 0
        cd_active, cd = False, 0
        for i in range(4, n):
            c, c4 = Cv[i, j], Cv[i - 4, j]
            if not (np.isfinite(c) and np.isfinite(c4)):
                bc = sc = 0
                continue
            bc = bc + 1 if c < c4 else 0
            sc = sc + 1 if c > c4 else 0
            if bc == 9:
                setup_done[i, j] = True
                risk[i, j] = np.nanmin(Lv[i - 8:i + 1, j])
            if sc == 9:
                cd_active, cd = True, 0
            if bc == 9:
                cd_active = False
            if cd_active and i >= 2 and c > Hv[i - 2, j]:
                cd += 1
                if cd == 13:
                    sell13[i, j] = True
                    cd_active = False
    sd = pd.DataFrame(setup_done, index=C.index, columns=C.columns)
    rk = pd.DataFrame(risk, index=C.index, columns=C.columns).ffill(limit=3)
    recent = sd.rolling(3, min_periods=1).max().astype(bool)
    sup = L.shift(1).rolling(60).min()
    near = (C / sup - 1).abs() <= 0.02
    rev = (C > O) & (C > C.shift(1))
    entry = recent & near & rev
    return dict(entry=entry, score=x.S(x.A), exit=pd.DataFrame(sell13, index=C.index, columns=C.columns),
                level=rk - atr, exit_rule="close_below_level_or_exit")


@reg("TA-50 分形混沌", "趋势")
def ta50(x):
    C, H, L = x.S(x.C), x.S(x.H), x.S(x.L)
    upf = (H > H.shift(1)) & (H > H.shift(2)) & (H > H.shift(-1)) & (H > H.shift(-2))
    dnf = (L < L.shift(1)) & (L < L.shift(2)) & (L < L.shift(-1)) & (L < L.shift(-2))
    uph = H.where(upf).shift(2).ffill()   # 两根K后确认
    dnl = L.where(dnf).shift(2).ffill()
    med = (H + L) / 2
    jaw = med.rolling(13).mean().shift(8)
    teeth = med.rolling(8).mean().shift(5)
    lips = med.rolling(5).mean().shift(3)
    ao = med.rolling(5).mean() - med.rolling(34).mean()
    atr = x.atr(14)[x.stocks]
    openmouth = (lips > teeth) & (teeth > jaw)
    entry = (C > uph) & (C.shift(1) <= uph.shift(1)) & openmouth & (ao > 0) & ((uph - dnl) >= atr)
    ex = (~openmouth) | (C < dnl)
    return dict(entry=entry, score=x.S(x.A), exit=ex)


@reg("TA-51 量学量柱", "量价")
def ta51(x):
    C, O, H, L, V = x.S(x.C), x.S(x.O), x.S(x.H), x.S(x.L), x.S(x.V)
    dbl = (V >= 2 * V.shift(1)) & (C > O)
    top = np.maximum(O, C)
    bot = np.minimum(O, C)
    g = dbl.shift(3, fill_value=False)
    t3 = top.shift(3)
    v3 = V.shift(3)
    hold = (C >= t3) & (C.shift(1) >= t3) & (C.shift(2) >= t3)
    dec = (V.shift(2) < v3) & (V.shift(1) < V.shift(2)) & (V < V.shift(1))
    gold = g & hold & dec & ((t3 / bot.shift(3) - 1) >= 0.02)
    line = t3.where(gold).ffill(limit=20)        # 攻防线，黄金柱确认后 20 日内有效（档案未给窗口）
    gv = v3.where(gold).ffill(limit=20)
    hi120 = H.rolling(120).max(); lo120 = L.rolling(120).min()
    pos = (C - lo120) / (hi120 - lo120)
    highvol = V >= V.rolling(60).quantile(0.95)
    entry = line.notna() & ~gold & (L <= line) & (C >= line) & (V < 0.5 * gv) & ~((pos > 0.8) & highvol)
    return dict(entry=entry, score=x.S(x.A), level=line, lvl2=gv, exit_rule="ta51")


@reg("TA-55 Renko", "趋势")
def ta55(x):
    C = x.S(x.C)
    atr = x.atr(14)[x.stocks]
    Cv, Av = C.values, atr.values
    n, m = Cv.shape
    E = np.zeros((n, m), bool)
    X = np.zeros((n, m), bool)
    for j in range(m):
        bricks = []  # (dir, lo, hi)
        last = np.nan
        for i in range(n):
            p, a = Cv[i, j], Av[i, j]
            if not (np.isfinite(p) and np.isfinite(a)):
                continue
            if not np.isfinite(last):
                last = p; continue
            bh = max(a, 0.005 * p)
            new = 0
            while p >= last + bh:
                bricks.append((1, last, last + bh)); last += bh; new += 1
            while p <= last - bh:
                bricks.append((-1, last - bh, last)); last -= bh; new -= 1
            if new != 0 and len(bricks) >= 13:
                b = bricks
                if new > 0 and all(z[0] == 1 for z in b[-3:]) and b[-1][2] > max(z[2] for z in b[-13:-3]) \
                        and bh <= 0.03 * p and new < 2:
                    E[i, j] = True
                if new < 0 and (b[-1][0] == -1 and b[-2][0] == -1):
                    X[i, j] = True
                if p < min(z[1] for z in b[-4:-1]):
                    X[i, j] = True
    return dict(entry=pd.DataFrame(E, index=C.index, columns=C.columns), score=x.S(x.A),
                exit=pd.DataFrame(X, index=C.index, columns=C.columns))


ALL = [ta01, ta05, ta06, ta07, ta10, ta17, ta20, ta32, ta33, ta35, ta37, ta38, ta39, ta40, ta46, ta50, ta51, ta55,
       bl1, bl2, bl3, bl4, bl5, bm01]
