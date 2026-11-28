#!/usr/bin/env python3
"""新书《规则怪谈·副本流》（novel/rules-horror）：把开书设定+细纲拼成 InkOS 创作简报，把第N章细纲抽成本章写作指导。"""
import re, sys, pathlib
N = int(sys.argv[1]) if len(sys.argv) > 1 else 1
nv = pathlib.Path("novel/rules-horror"); out = pathlib.Path("engine/inputs"); out.mkdir(parents=True, exist_ok=True)
bible = (nv / "00-开书.md").read_text(encoding="utf-8")
xg = "\n".join(p.read_text(encoding="utf-8") for p in sorted(nv.glob("03-细纲-*.md")))
(out / "brief.md").write_text("# 创作简报（作者已定稿，请严格沿用，不要另起设定）\n\n- 番茄小说男频，纯规则怪谈·副本流，约150章、每章3000–3800汉字，从第1章开始写。\n\n"
                              + bible + "\n\n" + xg, encoding="utf-8")
m = re.search(rf"### 第 {N} 章.*?(?=\n### 第 |\Z)", xg, re.S)
guide = m.group(0) if m else f"按设定推进第{N}章"
golden = ("\n- 黄金三章：前300字内必须出事（主角已在副本中或正被拉入，规则已出现）；本章有台词的人物不超过3个。" if N <= 3 else "")
(out / f"context-{N:03d}.md").write_text(
    f"本章严格按作者细纲写，正文不少于3000汉字（3000–3800），按细纲的3–4个场景写足，每个场景都要有事件推进；不靠心理描写、环境描写或重复对白凑字。\n\n{guide}\n\n## 写作要求\n"
    "- 章尾停在一句台词上，或停在事件正在进行的那一刻。\n"
    "- 至少一个可以直接拍成短剧的强冲突场面：人和人（或人和怪）当面对上，靠对白一来一回往前推，有动作、有输赢。\n"
    "- 规则要写成角色看得见的实物（纸条、广播、告示、手写便签），规则原文用引号或单独成段；真假靠线索推，不由旁白宣布答案。\n"
    "- 违规代价写具体：身体、物件、时间上发生了什么。\n"
    "- 情绪靠动作、物件和对白带出来；句子有长有短；对白单独成段。" + golden + "\n", encoding="utf-8")
print("ok", N, len(guide))
