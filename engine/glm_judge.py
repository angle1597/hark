#!/usr/bin/env python3
"""GLM-4.7-Flash（Z.ai 免费，ZAI_API_KEY）单章读者评审：三类读者×四维 + 人味 + 黄金三章检查。串行，关思考。
用法：python3 engine/glm_judge.py <起始章> <结束章> → engine/reports/judge_glm.json"""
import os, re, sys, json, time, pathlib, urllib.request, urllib.error
A, B = int(sys.argv[1]), int(sys.argv[2]); Z = os.getenv("ZAI_API_KEY")
D = pathlib.Path("novel/rules-horror/chapters"); P = pathlib.Path("engine/reports/judge_glm.json")
res = json.loads(P.read_text()) if P.exists() else {}
PROMPT = """你是番茄小说规则怪谈频道的资深编辑，代表三类读者（老书虫、路人、挑刺党）读下面这一章。
按 1–10 分打：悬疑保持、爽感、劝退风险（越高越容易劝退）、情感共鸣、人味（像真人作者，没有套话/总结句/说教/比喻堆砌/脑内大段算账）。
另外检查：前300字是否出事（是/否）；有台词的人物数量；本章是否有靠对白一来一回推进的强冲突场面（是/否）；章尾是否停在事件进行中或台词上（是/否）；规则真假是否靠线索推理而不是旁白宣布（是/否）。
不要因为辞藻华丽或篇幅长加分。只输出一个 JSON：
{{"悬疑":0,"爽感":0,"劝退风险":0,"共鸣":0,"人味":0,"前300字出事":"是","台词人物数":0,"对白冲突场面":"是","章尾停在事件中":"是","规则靠推理":"是","最该改的三处":["…","…","…"],"想不想点下一章":"想/一般/不想"}}

【第{n}章】
{text}
"""
for n in range(A, B + 1):
    f = D / f"第{n:03d}章.md"
    if not f.exists(): continue
    body = {"model": "glm-4.7-flash", "messages": [{"role": "user", "content": PROMPT.format(n=n, text=f.read_text(encoding="utf-8"))}],
            "max_tokens": 800, "temperature": 0.3, "thinking": {"type": "disabled"}}
    for a in range(2):
        req = urllib.request.Request("https://api.z.ai/api/paas/v4/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {Z}", "User-Agent": "hark-judge/1.0"})
        t0 = time.time()
        try:
            d = json.loads(urllib.request.urlopen(req, timeout=300).read().decode())
            raw = d["choices"][0]["message"].get("content") or ""
            m = re.search(r"\{.*\}", raw, re.S)
            try: j = json.loads(m.group(0))
            except Exception: j = {"raw": raw[:400]}
            j["_secs"] = round(time.time() - t0); j["_usage"] = d.get("usage"); res[str(n)] = j; break
        except urllib.error.HTTPError as e:
            res[str(n)] = {"error": e.code, "body": e.read().decode()[:300]}
            if e.code in (401, 403): break
            time.sleep(30)
    print(n, json.dumps(res[str(n)], ensure_ascii=False)[:300]); time.sleep(3)
P.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
