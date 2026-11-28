#!/usr/bin/env python3
"""Gemini 4 Hydrogen A/B：探测 → 场景卡（Groq gpt-oss-120b，两档共用）→ 低/高思考档各写第1–5章原稿（不定点修改）。
不打印任何密钥。输出：ab/reports/probe.json、ab/scenecards/、novel/hydrogen-ab/{low,high}/、ab/reports/write_stats.tsv
用法：python3 ab/hydro_ab.py probe|cards|write"""
import os, re, sys, json, time, pathlib, urllib.request, urllib.error
G, Q = os.getenv("GEMINI_API_KEY"), os.getenv("GROQ_API_KEY")
ROOT = pathlib.Path(".")
REP = ROOT / "ab/reports"; REP.mkdir(parents=True, exist_ok=True)
CARD = ROOT / "ab/scenecards"; CARD.mkdir(parents=True, exist_ok=True)
NV = ROOT / "novel"
MODEL = os.getenv("HYDRO_MODEL", "gemini-4-hydrogen")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) hark-ab/1.0"}
LOG = REP / "calls.jsonl"

def http(url, body, headers, timeout=900):
    h = {**UA, "Content-Type": "application/json", **headers}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=h)
    t0 = time.time()
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
        return r.status, dict(r.headers), r.read().decode(), time.time() - t0
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode()[:3000], time.time() - t0
    except Exception as e:
        return 0, {}, str(e)[:300], time.time() - t0

def safe_headers(h):
    drop = ("set-cookie", "authorization", "x-goog-api-key")
    return {k: v for k, v in h.items() if k.lower() not in drop}

def gem(contents, gen=None, system=None, tag="", retries=3, model=None):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model or MODEL}:generateContent"
    if system and "gemma" in (model or MODEL):  # Gemma 不保证支持 systemInstruction，并入用户消息
        contents, system = system + "\n\n" + contents, None
    body = {"contents": [{"role": "user", "parts": [{"text": contents}]}]}
    if system: body["systemInstruction"] = {"parts": [{"text": system}]}
    if gen: body["generationConfig"] = gen
    for a in range(retries + 1):
        s, h, b, dt = http(url, body, {"x-goog-api-key": G})
        rec = {"tag": tag, "attempt": a, "status": s, "secs": round(dt, 1), "gen": gen}
        if s == 200:
            d = json.loads(b); u = d.get("usageMetadata", {})
            cand = (d.get("candidates") or [{}])[0]
            txt = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []) if not p.get("thought"))
            rec.update(usage=u, finish=cand.get("finishReason"), model_version=d.get("modelVersion"))
            with open(LOG, "a") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            return {"ok": True, "text": txt, "usage": u, "headers": safe_headers(h), "secs": dt, "finish": cand.get("finishReason"), "attempts": a + 1}
        rec["error"] = b[:1500]; rec["headers"] = safe_headers(h)
        with open(LOG, "a") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if s == 429:
            if "PerDay" in b or "per_day" in b.lower():
                return {"ok": False, "status": s, "error": b, "daily": True, "headers": safe_headers(h)}
            m = re.search(r'"retryDelay":\s*"(\d+)', b)
            time.sleep(min(int(m.group(1)) + 5 if m else 60, 300)); continue
        if s in (500, 502, 503, 504, 0):
            if 'hydrogen' in (model or MODEL) and a >= 1: break  # 实测 503 也计入每日 20 次额度，最多重试 1 次
            time.sleep(60 if 'hydrogen' in (model or MODEL) else 30); continue
        return {"ok": False, "status": s, "error": b, "headers": safe_headers(h)}
    return {"ok": False, "status": s, "error": b, "headers": safe_headers(h)}

def groq(prompt, max_tokens=2500, tag="", effort="low"):
    body = {"model": "openai/gpt-oss-120b", "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens, "temperature": 0.6, "reasoning_effort": effort}
    for a in range(4):
        s, h, b, dt = http("https://api.groq.com/openai/v1/chat/completions", body, {"Authorization": f"Bearer {Q}"}, 300)
        hh = {k.lower(): v for k, v in h.items()}
        rec = {"tag": tag, "groq": True, "status": s, "secs": round(dt, 1), "rl": {k: v for k, v in hh.items() if k.startswith("x-ratelimit")}}
        if s == 200:
            d = json.loads(b); rec["usage"] = d.get("usage")
            with open(LOG, "a") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            return d["choices"][0]["message"]["content"] or ""
        rec["error"] = b[:400]
        with open(LOG, "a") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if s == 403: raise SystemExit("GROQ_403")
        ra = hh.get("retry-after"); time.sleep(min(float(ra) + 2 if ra else 30, 120))
    raise RuntimeError(f"groq failed {s}: {b[:200]}")

def zai(prompt, max_tokens=1200, tag=""):
    Z = os.getenv("ZAI_API_KEY")
    body = {"model": "glm-4.7-flash", "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens,
            "temperature": 0.3, "thinking": {"type": "disabled"}}
    for a in range(3):
        s, h, b, dt = http("https://api.z.ai/api/paas/v4/chat/completions", body, {"Authorization": f"Bearer {Z}"}, 300)
        rec = {"tag": tag, "zai": True, "status": s, "secs": round(dt, 1), "rl": {k: v for k, v in h.items() if "ratelimit" in k.lower() or k.lower() == "retry-after"}}
        if s == 200:
            d = json.loads(b); rec["usage"] = d.get("usage")
            with open(LOG, "a") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            return d["choices"][0]["message"].get("content") or ""
        rec["error"] = b[:400]
        with open(LOG, "a") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if s in (401, 403): raise SystemExit("ZAI_" + str(s))
        time.sleep(20 * (a + 1))
    raise RuntimeError(f"zai failed {s}: {b[:200]}")

# ---------------- 1. 探测 ----------------
def probe():
    rep = {"model": MODEL}
    # 1a 模型是否在列表
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}", headers={**UA, "x-goog-api-key": G})
    try:
        r = urllib.request.urlopen(req, timeout=60); m = json.loads(r.read().decode())
        rep["model_info"] = {k: m.get(k) for k in ["name", "displayName", "version", "inputTokenLimit", "outputTokenLimit", "supportedGenerationMethods", "thinking", "temperature", "maxTemperature", "topP", "description"]}
    except urllib.error.HTTPError as e:
        rep["model_info_error"] = [e.code, e.read().decode()[:500]]
    q = "一个笼子里有鸡和兔共35只，脚共94只。鸡兔各几只？只回答两个数字。"
    rep["thinking"] = {}
    for lv in ["low", "high", "medium", "minimal"]:
        r = gem(q, {"thinkingConfig": {"thinkingLevel": lv}, "maxOutputTokens": 8000}, tag=f"probe-think-{lv}")
        rep["thinking"][lv] = {"ok": r["ok"], "thoughts": r.get("usage", {}).get("thoughtsTokenCount"), "out": r.get("usage", {}).get("candidatesTokenCount"),
                               "secs": round(r.get("secs", 0), 1), "answer": (r.get("text") or "")[:60], "error": (r.get("error") or "")[:400]}
        if lv == "low": rep["first_response_headers"] = r.get("headers")
        if not r["ok"] and r.get("status") in (404, 403):
            rep["available"] = False; break
        if r.get("daily"): rep["daily_quota_hit"] = r["error"][:1500]; break
        time.sleep(8)
    if rep.get("available") is False or "daily_quota_hit" in rep:
        json.dump(rep, open(REP / "probe.json", "w"), ensure_ascii=False, indent=1); print(json.dumps(rep, ensure_ascii=False)[:3000]); sys.exit(2)
    # 温度：同一开放题，t=0 两次、t=2 两次，看是否确定性/发散
    tq = "给一家小县城的婚庆公司起一个名字。只输出名字本身。"
    rep["temperature"] = {}
    for t in [0.0, 0.0, 2.0, 2.0]:
        r = gem(tq, {"temperature": t, "thinkingConfig": {"thinkingLevel": "low"}, "maxOutputTokens": 2000}, tag=f"probe-temp-{t}")
        rep["temperature"].setdefault(str(t), []).append((r.get("text") or r.get("error", ""))[:80].strip())
        time.sleep(8)
    r = gem(tq, {"temperature": 5.0, "maxOutputTokens": 500}, tag="probe-temp-invalid")
    rep["temperature"]["5.0(越界)"] = {"ok": r["ok"], "status": r.get("status", 200), "error": (r.get("error") or "")[:300]}
    rep["available"] = rep["thinking"].get("low", {}).get("ok", False)
    json.dump(rep, open(REP / "probe.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(rep, ensure_ascii=False, indent=1)[:4000])
    sys.exit(0 if rep["available"] else 2)

# ---------------- 2. 场景卡 + 读懂校验 ----------------
XG = (NV / "03-细纲.md").read_text(encoding="utf-8")
def outline(n):
    m = re.search(rf"### 第 {n} 章.*?(?=\n### 第 |\n---|\Z)", XG, re.S); return m.group(0) if m else ""
HEAD = XG.split("### 第 1 章")[0]
SETTING = re.sub(r"## 二、真相.*?(?=\n## 三)", "", (NV / "01-设定集.md").read_text(encoding="utf-8"), flags=re.S)  # 场景卡不给真相，防提前泄底
NAMES = ["程蛋", "周桂芬", "周姐", "小谢", "光膀子", "橙马甲", "睡衣男"]
OFFSTAGE = ["陆嘉明", "马国栋", "阿依", "韩德旺", "白先生", "司仪", "造景人", "贵宾"]

CARD_PROMPT = """你是网文编辑，为下面这一章做“场景卡”（开源写作流程 Lite v0.2 的第一步，不写正文）。严格沿用设定和细纲，不新增设定。
按以下标题输出 markdown，每项简短：
## 出场人物（逐个：本场知道什么 / 想要什么；不能让人物知道他不该知道的）
## 必须发生的事件（3–5 条，按顺序）
## 结束时的状态变化（至少两项：物资/关系/认知/位置）
## 本章打赏/规则反噬节点（落到具体物件和动作）
## 本章可拍的一场戏（短剧用：谁对谁、一来一回、输赢）
## 对白-动作编排要点（情绪不连续三句同向；标出 2–3 处要放慢写的地方）
## 禁写项（本章不能出现的人物、信息、写法；例如真相不得提前、不出场的人物）
## 开场画面 / 收尾画面（各一句）
## 读懂校验（约200字，用自己的话复述本章：谁、在哪、发生了什么、怎么结束）

【设定集】
{setting}

【本批排纲笔记】
{head}

【上一章细纲】
{prev}

【本章细纲】
{cur}
"""

def card_check(card, cur):
    rec = card.split("读懂校验")[-1] if "读懂校验" in card else ""
    miss = [n for n in NAMES if n in cur and n not in rec and not (n == "周桂芬" and "周姐" in rec) and not (n == "周姐" and "周桂芬" in rec)]
    bad = [n for n in OFFSTAGE if n in rec and n not in cur]
    probs = []
    if len(rec) < 100: probs.append("读懂校验缺失或过短")
    if miss: probs.append("复述漏了细纲人物:" + ",".join(miss))
    if bad: probs.append("复述出现本章不该出现的人物/真相:" + ",".join(bad))
    for key in ["必须发生的事件", "禁写项", "开场画面"]:
        if key not in card: probs.append("缺栏目:" + key)
    return probs

def cards():
    for n in range(1, 6):
        f = CARD / f"card_{n:03d}.md"
        if f.exists(): continue
        cur = outline(n); prev = outline(n - 1) if n > 1 else "（无，本章为开篇）"
        log = []
        for a in range(2):
            c = groq(CARD_PROMPT.format(setting=SETTING, head=HEAD, prev=prev, cur=cur), 2200, tag=f"card-{n}")
            probs = card_check(c, cur); log.append(probs)
            if not probs: break
            time.sleep(40)
        f.write_text(c + f"\n\n<!-- 读懂校验机检: {json.dumps(log, ensure_ascii=False)} -->\n", encoding="utf-8")
        print("card", n, log); time.sleep(40)

# ---------------- 3. 写作 ----------------
SYS = ("你是番茄小说男频作者，正在写《全民空岛：打赏越多，死得越快》。只输出本章正文，第一行是“# 第N章 标题”，"
       "不写任何章节外的说明、提纲或总结。")
REQ = """## 写作要求
- 本章严格按作者细纲和场景卡写，字数3000–3500字，第三人称、紧贴程蛋的视角（称“程蛋/他”，不用“我”叙述）的口吻（婚庆/主播职业病、口癖、长短句错落、生活细节）。
- 章尾停在一句台词上，或停在事件正在进行的那一刻。
- 本章至少一次“打赏带来具体代价或收益”，落到具体物件和动作上。
- 每章至少一个可以直接拍成短剧的强冲突场面：人和人当面对上，靠对白一来一回往前推，有动作、有输赢。
- 情绪靠动作、物件和对白带出来；句子有长有短；多用短段落，对白单独成段。
"""
TIERS = {"low": ("gemini-4-hydrogen", {"thinkingConfig": {"thinkingLevel": "low"}}),
         "high": ("gemini-4-hydrogen", {"thinkingConfig": {"thinkingLevel": "high"}}),
         "gemma": ("gemma-4-31b-it", {})}
def write():
    """环境变量 TIERS=low,high,gemma  CHAPTERS=1,5  PREV=own|main（前文用本组已写章，或 main 旧稿第1..N-1章，便于只写第5章时各组前文一致）"""
    stats = REP / "write_stats.tsv"
    if not stats.exists(): stats.write_text("档位\t章\t字数\t耗时秒\t请求数\t输入token\t思考token\t输出token\t结束原因\n", encoding="utf-8")
    ctx_fixed = "\n\n".join((NV / p).read_text(encoding="utf-8") for p in ["00-定位.md", "01-设定集.md", "02-总纲.md", "04-伏笔与时间线.md"])
    chs = [int(x) for x in os.getenv("CHAPTERS", "1,2,3,4,5").split(",")]
    prevmode = os.getenv("PREV", "own"); rc = 0
    for tier in os.getenv("TIERS", "low,high").split(","):
        model, gen = TIERS[tier]
        out = NV / "hydrogen-ab" / tier; out.mkdir(parents=True, exist_ok=True)
        for n in chs:
            f = out / f"第{n:03d}章.md"
            if f.exists(): continue
            src = out if prevmode == "own" else ROOT / "ab/baseline/main"
            prevs = "\n\n".join((src / f"第{k:03d}章.md").read_text(encoding="utf-8") for k in range(1, n) if (src / f"第{k:03d}章.md").exists())
            card = (CARD / f"card_{n:03d}.md").read_text(encoding="utf-8")
            user = (f"【作者设定与总纲（已定稿，严格沿用，不另起设定）】\n{ctx_fixed}\n\n【本批排纲笔记】\n{HEAD}\n\n"
                    f"【前文（本书已写章节全文）】\n{prevs or '（无，本章为开篇）'}\n\n【本章细纲】\n{outline(n)}\n\n【本章场景卡】\n{card}\n\n{REQ}\n"
                    f"现在写第{n}章正文。")
            r = gem(user, {**gen, "maxOutputTokens": 32000}, system=SYS, tag=f"write-{tier}-{n}", model=model,
                    retries=1 if "hydrogen" in model else 3)
            if not r["ok"]:
                (REP / f"write_error_{tier}.txt").write_text(json.dumps({k: v for k, v in r.items() if k != "headers"}, ensure_ascii=False)[:3000], encoding="utf-8")
                print("写作失败", tier, n, r.get("status"), (r.get("error") or "")[:300]); rc = 3
                if r.get("daily") or r.get("status") == 429: break  # 日额度用完：本档停，不重试
                continue
            txt = re.sub(r"^<think>.*?</think>", "", r["text"].strip(), flags=re.S).strip()
            f.write_text(txt + "\n", encoding="utf-8")
            u = r["usage"]
            with open(stats, "a", encoding="utf-8") as s:
                s.write(f"{tier}\t{n}\t{len(re.findall(r'[一-龥]', txt))}\t{r['secs']:.0f}\t{r['attempts']}\t{u.get('promptTokenCount')}\t{u.get('thoughtsTokenCount')}\t{u.get('candidatesTokenCount')}\t{r['finish']}\n")
            print(tier, n, "ok", round(r["secs"]), "s"); time.sleep(15)
    sys.exit(rc)

if __name__ == "__main__":
    {"probe": probe, "cards": cards, "write": write}[sys.argv[1]]()
