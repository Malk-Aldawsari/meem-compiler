#!/usr/bin/env bash
# my_compiler/scripts/container-limits.sh — يطبع أعلام حدود الموارد لـ podman/docker وفق سياسة CLAUDE.md
#
#   LIMITS=($(scripts/container-limits.sh))   ثم   podman run "${LIMITS[@]}" ...
#
# السقف العادي: الأصغر من (75% من الذاكرة الكلية) و(المتاح − 1 غ.ب). وقرب الامتلاء (المتاح < 1.5 غ.ب):
# الأصغر من 1.5 غ.ب و(المتاح − 400 م.ب). والمعالجات floor(0.75 × nproc). تُجاوز بـ MEEM_CPUS وMEEM_MEM_MB.
set -uo pipefail

total=$(awk '/^MemTotal:/  {printf "%d", $2/1024}' /proc/meminfo)
avail=$(awk '/^MemAvailable:/ {printf "%d", $2/1024}' /proc/meminfo)

if [ "$avail" -lt 1536 ]; then
    cap=$(( avail - 400 ))
    [ "$cap" -gt 1536 ] && cap=1536
else
    cap=$(( (total * 3) / 4 ))
    headroom=$(( avail - 1024 ))
    [ "$cap" -gt "$headroom" ] && cap="$headroom"
fi
[ "$cap" -lt 512 ] && cap=512          # أقل من هذا لا يبني ولا يشغّل شيئاً: الأفضل الفشل بوضوح

cpus=$(( ($(nproc) * 3) / 4 ))
[ "$cpus" -lt 1 ] && cpus=1

cap="${MEEM_MEM_MB:-$cap}"
cpus="${MEEM_CPUS:-$cpus}"
echo "--cpus=$cpus --memory=${cap}m --memory-swap=${cap}m"
