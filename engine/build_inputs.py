#!/usr/bin/env python3
"""把现有设定/大纲拼成 InkOS 的创作简报，把第N章细纲抽成写作指导。"""
import re, sys, pathlib
N = int(sys.argv[1]) if len(sys.argv) > 1 else 5
nv = pathlib.Path("novel"); out = pathlib.Path("engine/inputs"); out.mkdir(parents=True, exist_ok=True)
parts = ["00-定位.md", "01-设定集.md", "02-总纲.md", "04-伏笔与时间线.md", "05-反AI味手册.md", "03-细纲.md"]
brief = ["# 创作简报（作者已定稿，请严格沿用，不要另起设定）\n",
         "- 书名《全民空岛：打赏越多，死得越快》，番茄小说，男频科幻末世·全民求生，无系统面板。",
         "- 第一部约150章、每章3000–3500字；第1–4章已写完将导入，从第5章续写。\n"]
for p in parts:
    brief.append(f"\n\n<!-- {p} -->\n" + (nv / p).read_text(encoding="utf-8"))
(out / "brief.md").write_text("\n".join(brief), encoding="utf-8")
xg = (nv / "03-细纲.md").read_text(encoding="utf-8")
for extra in sorted((nv / "engine-trial").glob("细纲-*.md")):  # 生成的后续细纲（engine-trial 试用）
    xg += "\n" + extra.read_text(encoding="utf-8")
m = re.search(rf"### 第 {N} 章.*?(?=\n### 第 |\Z)", xg, re.S)
guide = (m.group(0) if m else f"按总纲推进第{N}章")
anti = (nv / "05-反AI味手册.md").read_text(encoding="utf-8")
(out / f"context-{N:03d}.md").write_text(
    f"本章严格按作者细纲写，字数3000–3500字，沿用前4章的口吻（程蛋视角、婚庆/主播职业病、口癖、长短句错落、生活细节）。\n\n{guide}\n\n## 去AI味要求（摘自作者手册）\n{anti[:4000]}\n",
    encoding="utf-8")
print("ok", N, len(guide))
