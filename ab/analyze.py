#!/usr/bin/env python3
"""对四组稿跑现有体检 + 段落统计 + Groq 评委（低/高两稿正反序各一次）。
用法：python3 ab/analyze.py check   → ab/reports/metrics.tsv、metrics_summary.md
      python3 ab/analyze.py judge   → ab/reports/judge.json（需 GROQ_API_KEY）"""
import re, sys, json, time, subprocess, pathlib, statistics as st
ROOT = pathlib.Path("."); REP = ROOT / "ab/reports"; REP.mkdir(parents=True, exist_ok=True)
SETS = {
    "旧稿main": [ROOT / f"ab/baseline/main/第{n:03d}章.md" for n in range(1, 6)],
    "engine-trial第5章": [ROOT / "novel/engine-trial/第005章.md"],
    "Hydrogen-low": [ROOT / f"novel/hydrogen-ab/low/第{n:03d}章.md" for n in range(1, 6)],
    "Hydrogen-high": [ROOT / f"novel/hydrogen-ab/high/第{n:03d}章.md" for n in range(1, 6)],
}

def stats(text):
    lines = [l.strip() for l in text.splitlines() if l.strip() and not l.strip().startswith("#")]
    han = lambda s: len(re.findall(r"[一-龥]", s))
    plen = [len(re.sub(r"\s", "", l)) for l in lines]
    body = "".join(lines)
    sents = [s for s in re.split(r"[。！？!?…]+[”」]?", body) if han(s) > 0]
    dia_chars = sum(len(x) for x in re.findall(r"“[^”]*”", body))
    return {"汉字": han(body), "段数": len(lines), "段长均值": round(st.mean(plen), 1) if plen else 0,
            "段长中位": st.median(plen) if plen else 0, "最长段": max(plen) if plen else 0,
            "短段比例(≤20字)": round(sum(p <= 20 for p in plen) / max(1, len(plen)), 3),
            "对话段比例": round(sum("“" in l for l in lines) / max(1, len(lines)), 3),
            "对白字数比例": round(dia_chars / max(1, len(body)), 3),
            "句长均值": round(st.mean([len(s) for s in sents]), 1) if sents else 0}

def check(f):
    out = subprocess.run(["bash", "work/check_chapter.sh", str(f)], capture_output=True, text=True, timeout=600).stdout
    m = re.search(r"汇总: patterns=(\S+) degeneration=(\S+) gate=(\S+) index=(\S*) custom=(\S+) sloptrim=(\S+)", out)
    d = dict(zip(["patterns", "degeneration", "gate", "去味指数", "custom", "sloptrim"], m.groups())) if m else {}
    d["总判定"] = "通过" if "总判定：通过" in out else "未通过"
    rr = re.search(r"review_required[^0-9]{0,5}(\d+)", out); d["review_required"] = rr.group(1) if rr else ""
    d["custom_FAIL"] = out.count("[FAIL]"); d["WARN"] = out.count("[WARN]")
    return d, out

def do_check():
    rows, logs = [], REP / "checks"; logs.mkdir(exist_ok=True)
    for name, files in SETS.items():
        for f in files:
            if not f.exists(): continue
            t = f.read_text(encoding="utf-8"); d, out = check(f)
            (logs / f"{name}_{f.stem}.txt").write_text(out, encoding="utf-8")
            rows.append({"组": name, "章": f.stem, **d, **stats(t)})
            print(name, f.stem, d.get("去味指数"), d.get("sloptrim"), d["总判定"])
    keys = list(rows[0].keys())
    (REP / "metrics.tsv").write_text("\t".join(keys) + "\n" + "\n".join("\t".join(str(r.get(k, "")) for k in keys) for r in rows) + "\n", encoding="utf-8")
    num = ["去味指数", "sloptrim", "custom_FAIL", "WARN", "汉字", "段长均值", "最长段", "短段比例(≤20字)", "对话段比例", "对白字数比例", "句长均值"]
    md = ["| 组 | 章数 | 通过 | " + " | ".join(num) + " |", "|" + "---|" * (len(num) + 3)]
    for name in SETS:
        rs = [r for r in rows if r["组"] == name]
        if not rs: continue
        def mean(k):
            v = [float(r[k]) for r in rs if str(r.get(k, "")).replace(".", "", 1).lstrip("-").isdigit()]
            return round(st.mean(v), 3) if v else "-"
        md.append(f"| {name} | {len(rs)} | {sum(r['总判定']=='通过' for r in rs)} | " + " | ".join(str(mean(k)) for k in num) + " |")
    (REP / "metrics_summary.md").write_text("\n".join(md) + "\n", encoding="utf-8"); print("\n".join(md))

JUDGE = """你是番茄小说的资深编辑，代表三类读者（老书虫、路人、挑刺党）比较同一章的两个版本（只给开头和结尾片段）。
看四个维度：悬疑保持、爽感、劝退风险（越低越好）、情感共鸣；再看“人味”（像不像真人作者写的，有没有套话、总结句、说教、脑内大段算账）。
不要因为辞藻华丽或篇幅长就加分。只输出一行 JSON：{{"winner":"A"或"B"或"平","人味更好":"A"或"B"或"平","理由":"不超过60字"}}

【版本A】
{a}

【版本B】
{b}
"""
def excerpt(f):
    t = re.sub(r"\n\s*\n", "\n", f.read_text(encoding="utf-8")); return t[:1200] + "\n……（中略）……\n" + t[-500:]

def do_judge():
    sys.path.insert(0, "ab"); from hydro_ab import groq
    res = []
    for n in range(1, 6):
        lo, hi = SETS["Hydrogen-low"][n - 1], SETS["Hydrogen-high"][n - 1]
        if not (lo.exists() and hi.exists()): continue
        one = {"章": n}
        for order, (a, b) in {"low在前": (lo, hi), "high在前": (hi, lo)}.items():
            try:
                raw = groq(JUDGE.format(a=excerpt(a), b=excerpt(b)), 900, tag=f"judge-{n}-{order}")
            except SystemExit:
                (REP / "judge.json").write_text(json.dumps({"skipped": "Groq 403"}, ensure_ascii=False)); return
            m = re.search(r"\{.*\}", raw, re.S)
            try: j = json.loads(m.group(0))
            except Exception: j = {"raw": raw[:200]}
            mp = {"A": "low" if order == "low在前" else "high", "B": "high" if order == "low在前" else "low"}
            one[order] = {"winner": mp.get(j.get("winner"), "平"), "人味更好": mp.get(j.get("人味更好"), "平"), "理由": j.get("理由", j.get("raw", ""))}
            time.sleep(65)  # Groq 免费档 8K TPM
        w = [one[o]["winner"] for o in ("low在前", "high在前") if o in one]
        one["判定"] = w[0] if len(w) == 2 and w[0] == w[1] else "平（正反不一致）"
        h = [one[o]["人味更好"] for o in ("low在前", "high在前") if o in one]
        one["人味判定"] = h[0] if len(h) == 2 and h[0] == h[1] else "平（正反不一致）"
        res.append(one); print(json.dumps(one, ensure_ascii=False))
    (REP / "judge.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")

if __name__ == "__main__":
    {"check": do_check, "judge": do_judge}[sys.argv[1]]()
