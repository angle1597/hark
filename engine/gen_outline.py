#!/usr/bin/env python3
"""用最强的免费 Flash（LiteLLM 组 novel-outline）按总纲一次生成第 A–B 章细纲，每章写明爽点和章尾钩子。
输出 novel/engine-trial/细纲-0AA-0BB.md，并追加进 InkOS 的 story/outline/volume_map.md（InkOS 规划器读它）。
已存在且合格就跳过（不重复花额度）。用法：python3 engine/gen_outline.py 11 40"""
import json, re, sys, pathlib, urllib.request
A, B = int(sys.argv[1]), int(sys.argv[2])
nv = pathlib.Path("novel"); out = nv / "engine-trial" / f"细纲-{A:03d}-{B:03d}.md"
def ok(t):
    heads = re.findall(r"^### 第 (\d+) 章", t, re.M)
    nums = [int(h) for h in heads]
    blocks = re.split(r"^### 第 \d+ 章", t, flags=re.M)[1:]
    return nums == list(range(A, B + 1)) and all("爽点" in b and "章尾钩子" in b for b in blocks)
if out.exists() and ok(out.read_text(encoding="utf-8")):
    print("细纲已存在且合格，跳过"); sys.exit(0)
rd = lambda p: (nv / p).read_text(encoding="utf-8")
xg = rd("03-细纲.md")
sample = re.search(r"### 第 6 章.*?(?=\n### 第 7 章)", xg, re.S).group(0)
prompt = f"""你是番茄小说男频长篇的主编。下面是《全民空岛：打赏越多，死得越快》的定位、设定集、总纲、伏笔与时间线，以及已定稿的第1–10章细纲。
请严格按总纲，一次写出第{A}–{B}章的细纲，接住第10章结尾，不改已有设定、人物、规则和伏笔，不引入系统面板或数值。

格式要求（每章一个块，块与块之间空一行）：
- 标题行必须是 “### 第 N 章：章名”（N 用阿拉伯数字，“第”与数字之间、数字与“章”之间各有一个空格）。
- 块内逐行写：核心事件 / 字数目标（3300–3500 字）/ 属于哪段剧情 / 目标情绪 / 主角目标与关键选择 / 章首钩子 / 爽点（写明具体爽在哪，并写“打断：……”）/ 发展 / 转折 / 高潮 / 结尾 / 怪异预算 / 配角自主议题 / 反直觉选择 / 章尾钩子（强、中或弱，写明钩子内容）。
- 每章必须有“爽点：”和“章尾钩子”两行，内容具体到人、物、动作，不写空话。
- 每 3–5 章安排一次明显的情绪释放或爽点爆发；每章换一种“演”法或失败方式，不重复。
- 只输出这 {B-A+1} 个章块，不要前言和总结。

参考格式（第6章原样）：
{sample}

<!-- 00-定位 -->
{rd("00-定位.md")}
<!-- 01-设定集 -->
{rd("01-设定集.md")}
<!-- 02-总纲 -->
{rd("02-总纲.md")}
<!-- 04-伏笔与时间线 -->
{rd("04-伏笔与时间线.md")}
<!-- 03-细纲（第1–10章） -->
{xg}
"""
body = json.dumps({"model": "novel-outline", "temperature": 0.8, "max_tokens": 60000,
                   "messages": [{"role": "user", "content": prompt}]}).encode()
req = urllib.request.Request("http://127.0.0.1:4000/v1/chat/completions", data=body,
                             headers={"Content-Type": "application/json", "Authorization": "Bearer sk-local-only"})
resp = json.load(urllib.request.urlopen(req, timeout=1200))
txt = resp["choices"][0]["message"]["content"].strip()
txt = re.sub(r"^```(?:markdown|md)?\s*|\s*```$", "", txt)
txt = txt[txt.find("### 第"):] if "### 第" in txt else txt
out.parent.mkdir(parents=True, exist_ok=True)
good = ok(txt)
out.write_text(f"# 细纲 第{A}–{B}章（{resp.get('model','')} 生成，engine-trial 试用；{'格式检查通过' if good else '格式检查未通过，未写入 InkOS'}）\n\n" + txt + "\n", encoding="utf-8")
if not good:
    print("格式检查未通过（章号不连续或缺爽点/章尾钩子），已保存原文但不写入 InkOS"); sys.exit(1)
vm = next(pathlib.Path("engine/inkos-project/books").glob("*/story/outline/volume_map.md"))
s = vm.read_text(encoding="utf-8")
mark = f"### 详细细纲（第{A}–{B}章）"
if mark not in s:
    vm.write_text(s.rstrip() + f"\n\n{mark}\n（作者确认前为试用稿；写作时以本节为本章执行细纲）\n\n" + txt + "\n", encoding="utf-8")
print("细纲生成完成：", out, "模型", resp.get("model"), "用量", resp.get("usage"))
