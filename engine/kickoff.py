#!/usr/bin/env python3
"""新书开书：用最强可用的免费 Gemini（默认 3.8 Flash，思考 high）两次请求产出
  ① novel/rules-horror/00-开书.md：书名/简介/主角与金手指/世界观/规则体系/人物/五卷结构/第一卷10个副本梗概
  ② novel/rules-horror/03-细纲-001-030.md：第1–30章细纲
已存在且合格就跳过（不重复花额度）。不打印密钥。模型顺序可用 KICKOFF_MODELS 覆盖。"""
import os, re, sys, json, time, pathlib, urllib.request, urllib.error
G = os.getenv("GEMINI_API_KEY")
OUT = pathlib.Path("novel/rules-horror"); OUT.mkdir(parents=True, exist_ok=True)
REP = pathlib.Path("engine/reports"); REP.mkdir(parents=True, exist_ok=True)
MODELS = os.getenv("KICKOFF_MODELS", "gemini-3.8-flash,gemini-3.6-flash,gemini-3.5-flash,gemma-4-31b-it").split(",")
LOG = REP / "kickoff_calls.jsonl"

def gem(prompt):
    for m in MODELS:
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": ({"maxOutputTokens": 32000} if "gemma" in m else {"thinkingConfig": {"thinkingLevel": "high"}, "maxOutputTokens": 60000})}
        req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                                     data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "x-goog-api-key": G})
        t0 = time.time()
        try:
            d = json.loads(urllib.request.urlopen(req, timeout=1200).read().decode())
            txt = "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"] if not p.get("thought"))
            rec = {"model": m, "status": 200, "secs": round(time.time() - t0), "usage": d.get("usageMetadata"), "finish": d["candidates"][0].get("finishReason")}
            open(LOG, "a").write(json.dumps(rec, ensure_ascii=False) + "\n"); print(rec)
            return txt.strip(), m
        except urllib.error.HTTPError as e:
            err = e.read().decode()[:600]
            open(LOG, "a").write(json.dumps({"model": m, "status": e.code, "secs": round(time.time() - t0), "error": err}, ensure_ascii=False) + "\n")
            print("失败", m, e.code, err[:200])  # 不重试同一模型（503 也计入日额度），直接换下一个
    raise SystemExit("开书：所有候选模型都失败")

def strip(t): return re.sub(r"^```(?:markdown|md)?\s*|\s*```$", "", t.strip())

BIBLE = OUT / "00-开书.md"
BIBLE_PROMPT = """你是番茄小说男频主编，手里有多本规则怪谈完本签约书。请为一本新书开书。
题材：纯规则怪谈·副本流（不是全民求生、不是系统流升级文）。男频，番茄免费，目标完本约50万字、约150章、每章3000–3800汉字；要兼顾短剧改编：每章至少一个靠对白推进的强冲突场面。
硬要求：
- 书名：一句话讲清核心规则卖点，读者看书名就知道“这本的规则怪在哪、爽在哪”。给出最终书名，再给2个备选。
- 规则必须真假混杂：每个副本的规则表里有真规则、假规则（陷阱）、缺页/被涂改的规则；违规代价具体到身体、物件、时间（不写“会死”这种空话，写怎么死、死前有什么征兆）。分辨真假要靠线索和推理，不能靠金手指直接告诉答案。
- 主角与金手指：克制，有明确代价，每次使用都要付出看得见的东西，并有使用次数或冷却；金手指不能直接判定规则真假。
- 主角有职业或经历带来的独特观察方式，口语鲜明；不要“冷静到极致的天才”人设。
- 怪谈要具体、日常、可拍：熟悉的中国日常场所（小区、夜班公交、医院、学校、超市、殡仪馆等），不要西幻。
- 第一卷10个副本，难度递进，各副本破局方式不同（推理、交易、利用规则互相矛盾、借刀、牺牲物件、骗过怪物等），每个副本写清：名称、场景、规则表（标注真/假/残缺，真规则不在正文直接揭示）、违规代价、破局关键、一场可拍的对白冲突戏、预计章数。
- 全书五卷结构，每卷一句话写主线推进；主线谜底（谁在制造副本、为什么）在第一卷只埋线索。
- 主要人物不超过8个，每人一句外貌辨识点、一句口头禅或说话方式、一个自己的目的。

按以下标题输出 markdown，不要前言：
# 书名
# 一句话卖点
# 简介（200–300字，番茄书页可直接用）
# 主角与金手指
# 副本世界观
# 规则体系（规则怎么出现、真假怎么区分、违规代价规则、副本结算与奖励）
# 主要人物
# 全书五卷结构
# 第一卷：10个副本梗概
# 写作守则（本书专用，10条以内，只写要做到什么）
"""
OUTLINE = OUT / "03-细纲-001-030.md"
def outline_ok(t):
    nums = [int(x) for x in re.findall(r"^### 第 (\d+) 章", t, re.M)]
    blocks = re.split(r"^### 第 \d+ 章", t, flags=re.M)[1:]
    return nums == list(range(1, 31)) and all(all(k in b for k in ("入局", "冲突场面", "爽点", "章尾")) for b in blocks)
OUTLINE_PROMPT = """下面是新书的开书设定。请一次写出第1–30章细纲（覆盖第一卷前若干个副本，按设定里的副本顺序和预计章数排），接得上、不改设定。
每章篇幅 3000–3800 汉字，请按这个篇幅设计场景量：每章 3–4 个场景、至少 1 个靠对白一来一回推进的强冲突场面，事件要够用，不靠心理描写和环境描写注水。
黄金三章（第1–3章）：第1章前300字内必须出事（主角已经在副本里或正被拉入，规则已经出现）；第1–3章每章出场有台词的人物不超过3个；第3章结尾给出短期目标和代价。
每章一个块，块与块之间空一行。标题行必须是 “### 第 N 章：章名”（N 为阿拉伯数字，前后各一个空格）。块内逐行写：
- 副本：属于哪个副本、第几天/第几轮
- 入局：本章开场主角处在什么处境（第一句画面）
- 场景：3–4 个场景，按顺序，每个一句话
- 冲突场面：谁和谁当面对上，靠哪几句对白一来一回推进，谁赢
- 规则推进：本章验证/推翻/新出现了哪条规则（真/假），用了什么线索
- 爽点：具体爽在哪；打断：爽点如何被延迟或付出代价
- 金手指：本章是否使用、付出了什么（不用就写“不用”）
- 出场人物：列名字（第1–3章不超过3人）
- 章尾：停在事件进行中的那一刻或一句台词（写出那个画面/台词）
- 字数目标：3000–3800汉字
只输出这30个章块，不要前言和总结。

【开书设定】
{bible}
"""

if __name__ == "__main__":
    if not (BIBLE.exists() and "# 第一卷" in BIBLE.read_text(encoding="utf-8")):
        t, m = gem(BIBLE_PROMPT)
        BIBLE.write_text(f"<!-- 生成模型：{m}，{time.strftime('%Y-%m-%d')}；作者确认前为草案 -->\n" + strip(t) + "\n", encoding="utf-8")
    else:
        print("开书设定已存在，跳过")
    bible = BIBLE.read_text(encoding="utf-8")
    if not (OUTLINE.exists() and outline_ok(OUTLINE.read_text(encoding="utf-8"))):
        t, m = gem(OUTLINE_PROMPT.format(bible=bible))
        t = strip(t); t = t[t.find("### 第"):] if "### 第" in t else t
        ok = outline_ok(t)
        OUTLINE.write_text(f"# 第1–30章细纲（{m} 生成；格式检查{'通过' if ok else '未通过'}）\n\n" + t + "\n", encoding="utf-8")
        if not ok: print("细纲格式检查未通过（章号或必需字段缺失），已保存原文"); sys.exit(1)
    else:
        print("细纲已存在且合格，跳过")
    print("开书完成")
