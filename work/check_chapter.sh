#!/usr/bin/env bash
# 用法: bash work/check_chapter.sh <章节文件>
F="$(realpath "$1")"; R="$(dirname "$(realpath "$0")")/../refs"; W="$(dirname "$(realpath "$0")")"
echo "===== 1. oh-story 句式扫描"; node "$R/oh-story-claudecode/skills/story-deslop/scripts/check-ai-patterns.js" --check --mode=long "$F"; A=$?
echo "===== 2. oh-story 退化扫描"; node "$R/oh-story-claudecode/skills/story-deslop/scripts/check-degeneration.js" --check --fail-on=blocking "$F"; B=$?
echo "===== 3. general-novel 7Gate 闸口"; python3 "$R/general-novel-skill/scripts/check_text.py" "$F" --min-chars 3000 --max-chars 4200 | tail -25; C=${PIPESTATUS[0]}
echo "===== 4. humanizer 去味指数（≥90 过）"; IDX=$(node "$R/humanizer-novel/engine/cli.js" "$F" --model claude | python3 -c "import sys,json;print(json.load(sys.stdin)['index'])"); echo "index=$IDX"
echo "===== 5. 自制扫描"; python3 "$W/custom_scan.py" "$F"; E=$?
echo "===== 汇总: patterns=$A degeneration=$B gate=$C index=$IDX custom=$E"
[ $B -eq 0 ] && [ $C -eq 0 ] && [ $E -eq 0 ] && [ "${IDX:-0}" -ge 90 ] && echo "总判定：通过" || echo "总判定：未通过"
