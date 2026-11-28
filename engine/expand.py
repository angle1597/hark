#!/usr/bin/env python3
"""汉字不足 3000 时的补写：把整章 + 本章细纲发给写手组，按细纲里写薄/漏掉的场景补事件和对白，输出整章。1 次请求。
不注水：禁止加心理独白、环境描写段、重复对白。补写后汉字须 ≥ 原稿且 ≤ 4200，否则保留原稿。用法：python3 engine/expand.py <章节文件> <章号>"""
import json, re, sys, pathlib, urllib.request
f, n = pathlib.Path(sys.argv[1]), int(sys.argv[2])
han = lambda s: len(re.findall(r"[一-龥]", s))
txt = f.read_text(encoding="utf-8")
ctx = pathlib.Path(f"engine/inputs/context-{n:03d}.md").read_text(encoding="utf-8")
prompt = f"""下面是一章网文正文和它的细纲。正文只有 {han(txt)} 汉字，要求 3000–3800 汉字。
请对照细纲，找出写薄或漏掉的场景/事件/对白回合，把它们补写进正文对应位置，输出完整的整章（含原标题行）。
- 只补事件、动作、对白交锋；不加心理独白段、不加大段环境描写、不重复已有对白、不在章末加感想。
- 原文其余句子尽量不动；章尾保持停在原来的台词或事件进行中。
- 只输出正文。

【细纲与要求】
{ctx}

【正文】
{txt}
"""
body = json.dumps({"model": "novel-writer", "temperature": 0.8, "max_tokens": 16000, "messages": [{"role": "user", "content": prompt}]}).encode()
req = urllib.request.Request("http://127.0.0.1:4000/v1/chat/completions", data=body, headers={"Content-Type": "application/json", "Authorization": "Bearer sk-local-only"})
r = json.load(urllib.request.urlopen(req, timeout=1200))
new = re.sub(r"^```(?:markdown|md)?\s*|\s*```$", "", r["choices"][0]["message"]["content"].strip())
new = re.sub(r"^<think>.*?</think>\s*", "", new, flags=re.S)
if han(txt) <= han(new) <= 4200:
    f.write_text(new + "\n", encoding="utf-8"); print("补写完成", han(txt), "→", han(new), r.get("model"))
else:
    print("补写结果不合格，保留原稿", han(txt), "→", han(new)); sys.exit(1)
