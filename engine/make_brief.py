#!/usr/bin/env python3
"""把 check_chapter.sh 的体检输出压成一段 revise --brief 修改指令（中文，≤1800字）。"""
import re, sys
out = open(sys.argv[1], encoding='utf-8').read()
lines = out.splitlines()
items = []
# 7Gate blocking：取规则 + 原句
for i, l in enumerate(lines):
    m = re.match(r'\s*第(\d+)行 \[blocking\] \[([^\]]+)\] (.*)', l)
    if m:
        src = lines[i + 1].strip() if i + 1 < len(lines) else ''
        items.append(f'- {m.group(2)}「{m.group(3)[:30]}」原句：{src[:70]}')
for l in lines:
    m = re.search(r'\[review_required\] ([\w-]+): ([^（(]*)[（(]([^)）]*)', l)
    if m:
        items.append(f'- {m.group(1)}：{m.group(3)[:30]}')
for l in lines:
    if l.startswith('[FAIL]') or l.startswith('[WARN]'):
        items.append('- ' + l[6:].strip())
idx = re.search(r'index=(\d+)', out)
dedup = list(dict.fromkeys(items))
head = ['按下面体检结果做反AI味修改，剧情、人物、伏笔、字数（3000–3500字）都不变，只改句子：']
head += dedup[:25]
if idx and int(idx.group(1)) < 90:
    head.append(f'- 去味指数{idx.group(1)}，要≥90：删掉修饰虚词（一丝、几分、隐隐、莫名、缓缓、微微、轻轻、渐渐等），句子长短拉开差距，口语化。')
head.append('- 否定排比一律改成直接写现场实际有什么；逗号长串断成短句，句号密度每百字5–8个。')
print('\n'.join(head)[:1800])
