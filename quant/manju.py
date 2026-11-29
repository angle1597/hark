"""AI漫剧/短剧股票异动检查（独立模块，任何异常由 run_daily 隔离，只写 manju_alerts.error）。
数据：腾讯日线（不复权，用于涨跌停判断）；板块：东方财富『短剧互动游戏』概念（akshare），失败则只用观察名单并标注。"""
import datetime as dt
import time

import pandas as pd

import qdata as Q

BOARD = "短剧互动游戏"
# 观察名单（沪深主板）。代码仅内部使用，展示用中文名。
WATCH = {
    "掌阅科技": "603533", "三维通信": "002115", "德才股份": "605287", "中广天择": "603721",
    "博纳影业": "001330", "华数传媒": "000156", "浙文影业": "601599", "上海电影": "601595",
    "引力传媒": "603598", "慈文传媒": "002343", "文投控股": "600715", "南威软件": "603636",
    "欢瑞世纪": "000892",
}
TH = {"pct": 5.0, "vol_ratio": 2.0, "amt_ratio": 2.0, "turn": 10.0, "cum3": 15.0}


def _board(asof):
    """返回 (成份主板 {名称: 代码}, 板块信息 dict, 备注列表)。"""
    import akshare as ak
    notes, members, info = [], {}, {"name": BOARD, "pct": None, "rank": None, "total": None, "source": None}
    try:
        df = Q.retry(lambda: ak.stock_board_concept_cons_em(symbol=BOARD), tries=2, wait=3, label="短剧概念成份")
        for r in df.itertuples():
            c, n = str(getattr(r, "代码")), str(getattr(r, "名称"))
            if Q.is_main_board(c) and "ST" not in n and "退" not in n:
                members[n] = c
        info["members_main"] = len(members)
    except Exception as e:  # noqa
        notes.append(f"东方财富『{BOARD}』成份获取失败({type(e).__name__})，只检查观察名单")
    try:
        df = Q.retry(lambda: ak.stock_board_concept_name_em(), tries=2, wait=3, label="概念板块涨跌")
        df = df.copy()
        df["涨跌幅"] = pd.to_numeric(df["涨跌幅"], errors="coerce")
        key = "板块代码" if "板块代码" in df.columns else "板块名称"
        df = df.dropna(subset=["涨跌幅"]).drop_duplicates(key)
        hit = df[df["板块名称"] == BOARD]
        if len(hit):
            p = float(hit["涨跌幅"].iloc[0])
            info.update(pct=round(p, 2), rank=int((df["涨跌幅"] > p).sum()) + 1,
                        total=len(df), source="东方财富概念板块(运行时快照)",
                        top3=[f"{r['板块名称']} {r['涨跌幅']:+.2f}%" for _, r in df.nlargest(3, "涨跌幅").iterrows()])
    except Exception as e:  # noqa
        pass
    if info["pct"] is None:
        try:
            df = Q.retry(lambda: ak.stock_fund_flow_concept_ths(symbol="即时"), tries=2, wait=3, label="同花顺概念")
            col = "行业-涨跌幅"
            df[col] = df[col].astype(str).str.rstrip("%").astype(float)
            df = df.sort_values(col, ascending=False).reset_index(drop=True)
            hit = df[df["行业"].astype(str).str.contains("短剧")]
            if len(hit):
                info.update(name=str(hit["行业"].iloc[0]), pct=round(float(hit[col].iloc[0]), 2),
                            rank=int(hit.index[0]) + 1, total=len(df), source="同花顺概念(运行时快照，口径不同)")
        except Exception:  # noqa
            pass
    if info["pct"] is None:
        notes.append("板块当日涨跌幅/排名获取失败")
    return members, info, notes


def run(asof, spot=None, now=None):
    t0 = time.time()
    members, board, notes = _board(asof)
    names = dict(WATCH)
    # 用快照校正名单（改名/代码）
    if spot is not None:
        by_name = {str(r.name): r.code6 for r in spot.itertuples()}
        for n in list(names):
            if n in by_name:
                names[n] = by_name[n]
    src = {n: "观察名单" for n in names}
    for n, c in members.items():
        if c not in names.values():
            names[n] = c
            src[n] = f"{BOARD}成份"
    start = asof - dt.timedelta(days=40)
    alerts, checked, missing = [], [], []
    for n, c in names.items():
        try:
            df = Q.kline_tx(c, start, asof, adjust="")
            df = df[df["date"] <= asof].reset_index(drop=True)
        except Exception:
            df = None
        if df is None or len(df) < 7 or df["date"].iloc[-1] != asof:
            missing.append(n)
            continue
        checked.append(n)
        cl, d = df["close"].tolist(), str(asof)
        prev = cl[-2]
        pct = (cl[-1] / prev - 1) * 100
        st = "ST" in n
        lim = 0.05 if st else 0.10
        up, dn = round(prev * (1 + lim) + 1e-9, 2), round(prev * (1 - lim) + 1e-9, 2)
        base = {"name": n, "code": c, "date": d, "source": src[n]}

        def add(typ, val):
            alerts.append({**base, "type": typ, "value": val})

        if cl[-1] >= up - 1e-6:
            add("涨停", f"{pct:+.2f}%")
        elif cl[-1] <= dn + 1e-6:
            add("跌停", f"{pct:+.2f}%")
        if abs(pct) >= TH["pct"]:
            add("涨跌幅≥5%", f"{pct:+.2f}%")
        v5 = df["vol"].iloc[-6:-1].mean()
        if v5 and df["vol"].iloc[-1] / v5 >= TH["vol_ratio"]:
            add("量比≥2", f"{df['vol'].iloc[-1] / v5:.2f}")
        a5 = df["amount"].iloc[-6:-1].mean()
        if a5 and df["amount"].iloc[-1] / a5 >= TH["amt_ratio"]:
            add("成交额≥5日均值2倍", f"{df['amount'].iloc[-1] / 1e8:.2f}亿(为5日均值{df['amount'].iloc[-1] / a5:.1f}倍)")
        tv = df["turn"].iloc[-1]
        if tv == tv and tv is not None and tv * 100 >= TH["turn"]:
            add("换手率≥10%", f"{tv * 100:.2f}%")
        cum3 = (cl[-1] / cl[-4] - 1) * 100
        if abs(cum3) >= TH["cum3"]:
            add("近3日累计≥15%", f"{cum3:+.2f}%")
    summary = {}
    for a in alerts:
        summary.setdefault(a["name"], []).append(f"{a['type']} {a['value']}")
    return {
        "date": str(asof),
        "board": board,
        "alerts": alerts,
        "summary": [{"name": k, "reasons": v} for k, v in summary.items()],
        "checked": len(checked), "missing": missing,
        "universe_note": "观察名单+短剧概念主板成份" if members else "仅观察名单（概念成份未取到）",
        "notes": notes,
        "rules": "当日收盘(不复权)：|涨跌幅|≥5%、涨停/跌停、量比(当日量/前5日均量)≥2或成交额≥前5日均值2倍、换手率≥10%、近3日累计|涨跌幅|≥15%",
        "runtime_seconds": round(time.time() - t0),
    }
