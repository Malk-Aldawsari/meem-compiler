#!/usr/bin/env bash
# my_compiler/scripts/gate.sh — بوابة الدمج: المجموعة الكاملة، والاختبارات الثقيلة، وحزمة على glibc 2.35، وValgrind،
# وفحص القبول، والبذور 500×4 بالحزمة على الجهاز وداخل حاويتي Debian 12 وUbuntu 22.04.
# كل خطوة في سجلّها، والخلاصة في GATE.txt.
#
#   scripts/gate.sh مجلد_السجلات [مجلد_الحزمة]
#
# بلا مجلد حزمة تُبنى في build/gate بـ build-bundle-container.sh (يحتاج تنزيل حزم أوبونتو داخل الحاوية). الشجرة نظيفة
# شرطاً: الحزمة تحمل هوية الإيداع. لا تُمس dist/.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
LANG_ROOT="$(cd "$REPO/.." && pwd)"
PY="$LANG_ROOT/.env/bin/python"
LOGS="$(mkdir -p "$1" && cd "$1" && pwd)"
SEEDS="${FUZZ_SEEDS:-0-499}"
ENGINE="${ENGINE:-podman}"
SUMMARY="$LOGS/GATE.txt"
: > "$SUMMARY"
note() { echo "$*" | tee -a "$SUMMARY"; }

[ -z "$(git -C "$REPO" status --porcelain)" ] || { note "الشجرة غير نظيفة"; exit 1; }
note "الإيداع: $(git -C "$REPO" rev-parse --short HEAD)  البداية: $(date -Is)  الحمل: $(cut -d' ' -f1-3 /proc/loadavg)"

note "== المجموعة الكاملة"
(cd "$LANG_ROOT" && "$PY" -m my_compiler.tests > "$LOGS/suite.log" 2>&1); note "  $(grep -E '^Ran|^OK|^FAILED' "$LOGS/suite.log" | tr '\n' ' ')"

note "== الاختبارات الثقيلة"
(cd "$LANG_ROOT" && "$PY" -m unittest my_compiler.tests.test_stress > "$LOGS/stress.log" 2>&1)
note "  $(grep -E '^Ran|^OK|^FAILED' "$LOGS/stress.log" | tr '\n' ' ')"

if [ $# -ge 2 ]; then
    BUNDLE="$(cd "$2" && pwd)"
else
    note "== بناء الحزمة"
    # مجلد لكل إيداع: بناء البوابة لا يُزيل حزمة إيداع آخر (كان يُكتب فوق build/gate فتُفقد حزمة
    # الإصدار السابق التي تلزم مقارنة الأداء — قرار المالك 2026-11-09)
    GATE_OUT="$REPO/build/gate/$(git -C "$REPO" rev-parse --short HEAD)"
    "$REPO/scripts/build-bundle-container.sh" "$GATE_OUT" > "$LOGS/bundle.log" 2>&1
    note "  خروج البناء: $?"
    BUNDLE="$GATE_OUT/meem-linux-x86_64"
fi
note "  الحزمة: $("$BUNDLE/meem" --version)"

note "== Valgrind"
"$REPO/scripts/valgrind-check.sh" "$LOGS/valgrind" "$BUNDLE" > "$LOGS/valgrind.log" 2>&1
note "  $(grep -E '^نجح:|^كل الفحوص|^الفاشلة' "$LOGS/valgrind/VALGRIND.txt" 2>/dev/null | tr '\n' ' ')"

note "== فحص القبول"
"$PY" "$REPO/scripts/test-bundle.py" "$BUNDLE" --readonly > "$LOGS/accept.log" 2>&1
note "  خروج: $?  $(grep -E 'نجح: ' "$LOGS/accept.log" | tail -1)"

# مقارنة الأداء بالإصدار السابق (قرار المالك 2026-11-14): أرشيف أحدث وسم قبل هذا يُفكّ وتُقارن
# حزمته بهذه الحزمة على برامج bench نفسها. بلا أرشيف سابق تُتخطّى الخطوة ولا تُفشل البوابة.
note "== مقارنة الأداء بالإصدار السابق"
PREV_TAG="$(git -C "$REPO" tag --sort=-v:refname --merged HEAD | grep -v "^$(git -C "$REPO" describe --tags --exact-match HEAD 2>/dev/null)$" | head -1)"
PREV_ARCHIVE=""
if [ -n "$PREV_TAG" ]; then
    PREV_ARCHIVE="$REPO/build/release/meem-${PREV_TAG#v}-linux-x86_64.tar.xz"
fi
if [ -n "$PREV_TAG" ] && [ -f "$PREV_ARCHIVE" ]; then
    PREV_DIR="$LOGS/prev"
    mkdir -p "$PREV_DIR"
    tar -xf "$PREV_ARCHIVE" -C "$PREV_DIR"
    PREV_MEEM="$PREV_DIR/meem-${PREV_TAG#v}-linux-x86_64/meem"
    note "  السابق: $PREV_TAG ($("$PREV_MEEM" --version))"
    # برامج bench للوسم السابق: المجمّع القديم يقيس شيفرته هو، فالمقارنة على العمل نفسه لا على
    # الصيغة نفسها (لزمت في 0.18.0 حين صارت اللغة إنجليزية، وتصحّ في كل إصدار)
    PREV_BENCH="$LOGS/prev-bench"
    mkdir -p "$PREV_BENCH"
    git -C "$REPO" archive "$PREV_TAG" bench | tar -x -C "$PREV_BENCH" --strip-components=1
    (cd "$LANG_ROOT" && "$PY" "$REPO/bench/compare.py" --old "$PREV_MEEM" --new "$BUNDLE/meem" \
        --old-src "$PREV_BENCH" --rounds "${BENCH_ROUNDS:-3}" \
        --json "$LOGS/bench-compare.json" > "$LOGS/bench-compare.log" 2>&1)
    note "  $("$PY" "$REPO/scripts/bench-verdict.py" "$LOGS/bench-compare.json" 2>&1 | tail -1)"
else
    note "  تُخطَّت: لا أرشيف للإصدار السابق (${PREV_TAG:-بلا وسم سابق})"
fi

seeds() {   # $1 اسم السجلّ، والباقي أمر المجمّع (JSON)
    local log="$LOGS/$1.log"; shift
    (cd "$LANG_ROOT" && FUZZ_SEEDS="$SEEDS" MEEM_COMMAND="$1" "$PY" -m unittest my_compiler.tests.test_differential \
        > "$log" 2>&1)
    note "  $(grep -E '^Ran|^OK|^FAILED' "$log" | tr '\n' ' ')  الحمل: $(cut -d' ' -f1 /proc/loadavg)"
}

note "== البذور $SEEDS×4 بالحزمة على الجهاز"
seeds seeds-host "[\"$BUNDLE/meem\"]"

for IMAGE in docker.io/library/debian:12-slim docker.io/library/ubuntu:22.04; do
    NAME="meem-gate-$(printf %s "$IMAGE" | tr -c 'A-Za-z0-9' '-')"
    note "== البذور $SEEDS×4 في $IMAGE"
    "$ENGINE" rm -f -t 0 "$NAME" >/dev/null 2>&1
    # حدود الموارد وفق سياسة CLAUDE.md (حاوية واحدة في كل وقت: الحلقة متسلسلة)
    read -r -a LIMITS <<< "$("$REPO/scripts/container-limits.sh")"
    note "  الحدود: ${LIMITS[*]}"
    "$ENGINE" run -d --name "$NAME" --network=none "${LIMITS[@]}" \
        -v /tmp:/tmp -v "$BUNDLE:$BUNDLE:ro" "$IMAGE" sleep infinity >/dev/null
    note "  $("$ENGINE" exec "$NAME" ldd --version | head -1)"
    seeds "seeds-$(printf %s "$IMAGE" | tr -c 'A-Za-z0-9' '_')" "[\"$(command -v "$ENGINE")\", \"exec\", \"-i\", \"$NAME\", \"$BUNDLE/meem\"]"
    "$ENGINE" rm -f -t 0 "$NAME" >/dev/null 2>&1
done
note "انتهى: $(date -Is)"
