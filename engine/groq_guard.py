#!/usr/bin/env python3
"""Groq 免费档每模型每天 1000 次 / 20 万 token，按八成用（800 次 / 16 万 token）。
两个 Groq 审稿模型都到线时，把 InkOS 审稿（auditor）切回 Gemini Flash-Lite（novel 组）；否则保持 novel-review。"""
import json, datetime, pathlib
R = pathlib.Path(__file__).resolve().parent
CAP_REQ, CAP_TOK = 800, 160000
MODELS = ["openai/gpt-oss-120b", "qwen/qwen3.8-27b"]
def exhausted():
    try: d = json.load(open(R / "reports/groq-ledger.json")).get(datetime.datetime.utcnow().strftime("%Y-%m-%d"), {})
    except Exception: d = {}
    return [m for m in MODELS if d.get(m, {}).get("requests", 0) >= CAP_REQ or d.get(m, {}).get("tokens", 0) >= CAP_TOK], d
if __name__ == "__main__":
    ex, d = exhausted()
    cfg_p = R / "inkos-project/inkos.json"; cfg = json.load(open(cfg_p))
    probe = json.load(open(R / "reports/probe.json")) if (R / "reports/probe.json").exists() else {}
    has_review = probe.get("review_group") == "novel-review"
    want = "novel-review" if has_review and len(ex) < len(MODELS) else "novel"
    if cfg.setdefault("modelOverrides", {}).get("auditor") != want:
        cfg["modelOverrides"]["auditor"] = want
        json.dump(cfg, open(cfg_p, "w"), ensure_ascii=False, indent=2)
    print("groq 今日用量", json.dumps(d, ensure_ascii=False), "审稿模型组 →", want)
