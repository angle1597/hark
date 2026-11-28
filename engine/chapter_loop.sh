#!/usr/bin/env bash
# 逐章：(写) → repair-state(仅 state-degraded 时) → 体检 → 不过就 revise --mode anti-detect --brief <体检要点> → 再体检，最多3轮。
# 仍不过写入 novel/rules-horror/chapters/待精修.md 继续下一章。revise 连续两次“保留原稿”就不再空转。
# 2026-11-28 改：去味只定点改不通过段落（engine/spot_fix.py，一轮 1 次请求），最多 2 轮，不过就进待精修，不推倒重写。
# 用法（在仓库根）：bash engine/chapter_loop.sh <起始章> <结束章>
set -u
FROM=$1; TO=$2
ROOT=$(pwd); PJ=engine/inkos-project; REP=engine/reports; OUT=novel/rules-horror/chapters
mkdir -p $OUT $REP
SUM=$REP/loop-summary.tsv
[ -f $SUM ] || echo -e "章\t汉字\t去味指数\t体检\t修改轮数\t耗时秒\t请求数\t实际模型\t备注" > $SUM
BOOK=$(ls $PJ/books | head -1)
req() { local c; c=$(grep -c 'POST /v1/chat/completions' /tmp/litellm.log 2>/dev/null); echo ${c:-0}; }
chfile() { ls $PJ/books/$BOOK/chapters/$(printf %04d $1)_*.md 2>/dev/null | head -1; }
status_of() { jq -r ".[] | select(.number==$1) | .status" $PJ/books/$BOOK/chapters/index.json; }
check() { # $1 章号 → 复制到 OUT 并体检，输出文件 $REP/check_NNN_rK.txt
  local n=$(printf %03d $1); cp "$(chfile $1)" $OUT/第${n}章.md
  bash work/check_chapter.sh $OUT/第${n}章.md > $REP/check_${n}_r$2.txt 2>&1
  grep -q "总判定：通过" $REP/check_${n}_r$2.txt
}
for N in $(seq $FROM $TO); do
  n=$(printf %03d $N); T0=$(date +%s); R0=$(req); note=""; M0=$(wc -l < $REP/model_calls.jsonl 2>/dev/null || echo 0)
  python3 engine/build_inputs.py $N >/dev/null
  if [ -z "$(chfile $N)" ]; then
    LATEST=$(jq '[.[].number]|max' $PJ/books/$BOOK/chapters/index.json)
    if [ "$(status_of $LATEST)" = "state-degraded" ]; then echo "第${LATEST}章仍 state-degraded，停止连写"; exit 3; fi
    (cd $PJ && timeout 60m inkos write next "$BOOK" --count 1 --context-file ../inputs/context-$n.md) > $REP/write_$n.log 2>&1
    [ -z "$(chfile $N)" ] && { echo "第${N}章写作失败，见 $REP/write_$n.log"; tail -20 $REP/write_$n.log; exit 4; }
  fi
  if [ "$(status_of $N)" = "state-degraded" ]; then
    (cd $PJ && timeout 30m inkos write repair-state "$BOOK" $N) > $REP/repair_$n.log 2>&1 || note="repair-state失败;"
  fi
  rounds=0
  until check $N $rounds; do
    [ $rounds -ge 2 ] && break
    rounds=$((rounds+1))
    CK=$REP/check_${n}_r$((rounds-1)).txt
    if grep -q "汉字数不足" $CK; then  # 一轮内先补写，再按补写后的体检做定点修（最多 2 次请求）
      python3 engine/expand.py "$(chfile $N)" $N > $REP/expand_${n}_r$rounds.log 2>&1 || { note="${note}补写第${rounds}轮失败;"; tail -3 $REP/expand_${n}_r$rounds.log; }
      CK=$REP/check_${n}_r${rounds}a.txt; bash work/check_chapter.sh "$(chfile $N)" > $CK 2>&1
    fi
    python3 engine/spot_fix.py "$(chfile $N)" $CK > $REP/spotfix_${n}_r$rounds.log 2>&1 || { note="${note}定点修改第${rounds}轮未改;"; tail -3 $REP/spotfix_${n}_r$rounds.log; }
  done
  python3 engine/groq_guard.py || true
  last=$REP/check_${n}_r$rounds.txt
  idx=$(grep -o 'index=[0-9]*' $last | head -1 | cut -d= -f2)
  han=$(grep -o 'han=[0-9]*' $last | head -1 | cut -d= -f2)
  if grep -q "总判定：通过" $last; then ok=通过; else ok=未通过
    { echo "## 第${N}章（$(date -u +%F)）"; grep -E "\[FAIL\]|\[WARN\]|blocking\]|review_required|index=|汇总" $last | head -20; echo; } >> $OUT/待精修.md
  fi
  mods=$(tail -n +$((M0+1)) $REP/model_calls.jsonl 2>/dev/null | jq -r .model | sort | uniq -c | awk '{printf "%s×%s ",$2,$1}')
  echo -e "$N\t$han\t$idx\t$ok\t$rounds\t$(( $(date +%s)-T0 ))\t$(( $(req)-R0 ))\t$mods\t$note$(status_of $N)" >> $SUM
  tail -1 $SUM
  if [ $N -eq $FROM ] && ! echo "$mods" | grep -q gemma; then echo "第${N}章没有任何 Gemma 调用（写手回退），停止连写"; git add -A engine novel/rules-horror; git commit -qm "rules-horror: 写手未生效，停止" || true; git pull -q --rebase origin rules-horror || true; git push -q origin HEAD:rules-horror || true; exit 5; fi
  git add -A engine novel/rules-horror; git commit -qm "rules-horror: 第${N}章 $ok（${rounds}轮）" || true
  git pull -q --rebase origin rules-horror || true; git push -q origin HEAD:rules-horror || true
  sleep 30
done
