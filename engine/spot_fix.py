#!/usr/bin/env python3
"""定点去味：只把体检不通过的段落发给模型改写，其余原文一字不动。一轮只发 1 次请求。
用法：python3 engine/spot_fix.py <章节文件> <体检输出> [模型组，默认 novel-writer]
改写后段落长度须在原段 60%–125% 之间（shuorenhua/sloptrim 的 1.25 倍上限），否则保留原段。"""
import json, re, subprocess, sys, urllib.request, pathlib
chap, chk = pathlib.Path(sys.argv[1]), open(sys.argv[2], encoding='utf-8').read()
group = sys.argv[3] if len(sys.argv) > 3 else 'novel-writer'
ROOT = pathlib.Path(__file__).resolve().parent.parent
lines = chap.read_text(encoding='utf-8').split('\n')
issues = {}  # 行号(0基) -> [问题]
def add(i, msg):
    if 0 <= i < len(lines) and lines[i].strip() and not lines[i].startswith('#'):
        issues.setdefault(i, [])
        if msg not in issues[i]: issues[i].append(msg)
# 1) 7Gate blocking：「第N行」是文件行号（1基）
for m in re.finditer(r'第(\d+)行 \[blocking\] \[([^\]]+)\] ([^\n]*)', chk):
    add(int(m.group(1)) - 1, f'{m.group(2)}：{m.group(3)[:40]}')
# 2) oh-story review_required：path:line:col
for m in re.finditer(r':(\d+):\d+: \[review_required\] ([\w-]+): [^\n]*?[（(]([^)）\n]*)[)）]', chk):
    add(int(m.group(1)) - 1, f'{m.group(2)}：{m.group(3)[:30]}')
# 3) 自制扫描 FAIL：禁用词 / 破折号 / 心理总结 / 不是A而是B —— 在段落里定位
banned = re.findall(r'禁用词「([^」]+)」', chk)
for i, l in enumerate(lines):
    narr = re.sub(r'“[^”]*”', '', l)
    for w in banned:
        if w in l: add(i, f'删掉禁用词「{w}」')
    if '旁白破折号' in chk and '——' in narr: add(i, '旁白里的破折号改成逗号或句号')
    if '心理总结句' in chk and re.search(r'(他|她|程蛋)(知道|意识到|看出|明白了)[^，。]*(是|不是|在)', narr): add(i, '删心理总结句，改成动作或对白')
# 3b) sloptrim-zh detect_zh.py：命中样例定位到段落（跳过“仅提示”类）
for pid, v in re.findall(r'^SLOPTRIM\t(\S+)\t(.*)$', chk, re.M):
    try: info = json.loads(v)
    except Exception: continue
    if '仅提示' in info.get('label', ''): continue
    for smp in info.get('samples', []):
        key = smp.strip('…. ')[:10]
        for i, l in enumerate(lines):
            if key and key in l: add(i, f"sloptrim {pid}「{info.get('label','')}」：{smp[:24]}")
# 4) 去味指数 <90：humanizer 命中的片段 + 修饰虚词
idx = re.search(r'index=(\d+)', chk)
if idx and int(idx.group(1)) < 90:
    try:
        hj = json.loads(subprocess.run(['node', str(ROOT/'refs/humanizer-novel/engine/cli.js'), str(chap), '--model', 'claude'], capture_output=True, text=True).stdout)
        for b in hj.get('breakdown', []):
            for i, l in enumerate(lines):
                if b['snippet'] and b['snippet'] in l: add(i, f'AI味片段「{b["snippet"]}」改写')
        mods = hj.get('modifier_words', [])
        for i, l in enumerate(lines):
            hit = [w for w in mods if w in re.sub(r'“[^”]*”', '', l)]
            if hit: add(i, '删修饰虚词：' + '、'.join(hit[:4]))
    except Exception as e:
        print('humanizer 读取失败', e)
# 5) 句号密度偏低：挑逗号最多、句号最少的长叙述段，最多 6 段
m = re.search(r'句号密度每百字 ([\d.]+)', chk)
if m and float(m.group(1)) < 5:
    cand = []
    for i, l in enumerate(lines):
        narr = re.sub(r'“[^”]*”', '', l)
        if len(narr) >= 60: cand.append((narr.count('，') - 2 * narr.count('。'), i))
    for _, i in sorted(cand, reverse=True)[:8]: add(i, '逗号长串断成短句，多用句号（目标每百字5–8个句号）')
if not issues:
    print('没有可定位的问题段落'); sys.exit(2)
sev = lambda i: 0 if any(k in ''.join(issues[i]) for k in ('毒句式','禁用词','negation','not-is','破折号','心理总结','AI味','sloptrim')) else 1
sel = sorted(issues, key=lambda i: (sev(i), i))[:30]
payload = {str(i): {'原文': lines[i], '问题': issues[i]} for i in sel}
prompt = (ROOT / 'engine/prompts/spot_fix.md').read_text(encoding='utf-8').split('-->', 1)[1].strip() + '\n\n' + json.dumps(payload, ensure_ascii=False, indent=1)
import os
if os.getenv('DRY'): print(json.dumps(payload, ensure_ascii=False)[:2500]); print(len(sel)); sys.exit(0)
body = json.dumps({'model': group, 'temperature': 0.7, 'messages': [{'role': 'user', 'content': prompt}],
                   'response_format': {'type': 'json_object'}}).encode()
req = urllib.request.Request('http://127.0.0.1:4000/v1/chat/completions', data=body,
                             headers={'Content-Type': 'application/json', 'Authorization': 'Bearer sk-local-only'})
txt = json.load(urllib.request.urlopen(req, timeout=900))['choices'][0]['message']['content']
txt = re.sub(r'^```(?:json)?\s*|\s*```$', '', txt.strip())
out = json.loads(txt[txt.find('{'): txt.rfind('}') + 1])
changed = 0
for k, v in out.items():
    if not k.isdigit() or int(k) not in issues or not isinstance(v, str): continue
    i, v = int(k), v.strip()
    if 0.6 * len(lines[i]) <= len(v) <= 1.25 * len(lines[i]) + 10 and '\n' not in v:
        lines[i] = v; changed += 1
chap.write_text('\n'.join(lines), encoding='utf-8')
print(f'定点修改：{len(sel)} 段送改，{changed} 段替换')
