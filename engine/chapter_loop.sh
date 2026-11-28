#!/usr/bin/env bash
# 逐章：(写) → repair-state(仅 state-degraded 时) → 体检 → 不过就 revise --mode anti-detect --brief <体检要点> → 再体检，最多3轮。
# 仍不过写入 novel/engine-trial/待精修.md 继续下一章。revise 连续两次“保留原稿”就不再空转。
# 用法（在仓库根）：bash engine/chapter_loop.sh <起始章> <结束章>
set -u
FROM=$1; TO=$2
ROOT=$(pwd); PJ=engine/inkos-project; REP=engine/reports; OUT=novel/engine-trial
mkdir -p $OUT $REP
SUM=$REP/loop-summary.tsv
[ -f $SUM ] || echo -e "章\t字数\t去味指数\t体检\t修改轮数\t耗时秒\t请求数\t备注" > $SUM
BOOK=$(ls $PJ/books | head -1)
req() { grep -c 'POST /v1/chat/completions' /tmp/litellm.log 2>/dev/null || echo 0; }
chfile() { ls $PJ/books/$BOOK/chapters/$(printf %04d $1)_*.md 2>/dev/null | head -1; }
status_of() { jq -r ".[] | select(.number==$1) | .status" $PJ/books/$BOOK/chapters/index.json; }
check() { # $1 章号 → 复制到 OUT 并体检，输出文件 $REP/check_NNN_rK.txt
  local n=$(printf %03d $1); cp "$(chfile $1)" $OUT/第${n}章.md
  bash work/check_chapter.sh $OUT/第${n}章.md > $REP/check_${n}_r$2.txt 2>&1
  grep -q "总判定：通过" $REP/check_${n}_r$2.txt
}
for N in $(seq $FROM $TO); do
  n=$(printf %03d $N); T0=$(date +%s); R0=$(req); note=""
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
  rounds=0; kept=0
  until check $N $rounds; do
    [ $rounds -ge 3 ] && break
    [ $kept -ge 2 ] && { note="${note}revise连续两次保留原稿;"; break; }
    rounds=$((rounds+1))
    BRIEF=$(python3 engine/make_brief.py $REP/check_${n}_r$((rounds-1)).txt)
    (cd $PJ && timeout 30m inkos revise "$BOOK" $N --mode anti-detect --brief "$BRIEF") > $REP/revise_${n}_r$rounds.log 2>&1
    if grep -q "kept original" $REP/revise_${n}_r$rounds.log; then kept=$((kept+1)); else kept=0; fi
    if [ "$(status_of $N)" = "state-degraded" ]; then
      (cd $PJ && timeout 30m inkos write repair-state "$BOOK" $N) >> $REP/repair_$n.log 2>&1 || true
    fi
  done
  last=$REP/check_${n}_r$rounds.txt
  idx=$(grep -o 'index=[0-9]*' $last | head -1 | cut -d= -f2)
  han=$(grep -o '汉字 [0-9]*' $last | head -1 | cut -d' ' -f2)
  if grep -q "总判定：通过" $last; then ok=通过; else ok=未通过
    { echo "## 第${N}章（$(date -u +%F)）"; grep -E "\[FAIL\]|\[WARN\]|blocking\]|review_required|index=|汇总" $last | head -20; echo; } >> $OUT/待精修.md
  fi
  echo -e "$N\t$han\t$idx\t$ok\t$rounds\t$(( $(date +%s)-T0 ))\t$(( $(req)-R0 ))\t$note$(status_of $N)" >> $SUM
  tail -1 $SUM
  git add -A engine novel/engine-trial; git commit -qm "engine-trial: 第${N}章 $ok（${rounds}轮）" || true
  git pull -q --rebase origin engine-trial || true; git push -q origin HEAD:engine-trial || true
  sleep 30
done
