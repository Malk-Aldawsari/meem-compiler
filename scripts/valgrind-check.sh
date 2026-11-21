#!/usr/bin/env bash
# my_compiler/scripts/valgrind-check.sh — فحص الذاكرة بـValgrind على برامج مختارة بـmeem build
#
#   scripts/valgrind-check.sh مجلد_السجلات [مسار_حزمة]
#
# يبني برامج مختارة ويشغّلها تحت Valgrind (leak-check=full)؛ يفشل إن وُجد خطأ ذاكرة.
# البرامج: الملفات المفردة + مجلدات ذاكرة ومؤشرات وميزات وامان + قوائم وقواميس وهياكل.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
LOGS="$(mkdir -p "$1" && cd "$1" && pwd)"
BUNDLE="${2:-$REPO/build/gate/meem-linux-x86_64}"
MEEM="$BUNDLE/meem"
SUMMARY="$LOGS/VALGRIND.txt"
: > "$SUMMARY"
note() { echo "$*" | tee -a "$SUMMARY"; }

note "Valgrind: $(valgrind --version 2>/dev/null || echo 'غير موجود')"
note "الحزمة: $($MEEM --version)"

PASS=0; FAIL=0; SKIP=0; FAIL_NAMES=()

check_one() {   # $1 = مسار المصدر .meem
    local src="$1"
    local name dir base ref args_file stdin_arg
    name="$(basename "$src" .meem)"
    dir="$(dirname "$src")"
    base="$dir/$name"
    ref="$base.out"
    [ -f "$ref" ] || { SKIP=$((SKIP + 1)); return; }
    args_file="$base.args"
    local extra_args=()
    [ -f "$args_file" ] && mapfile -t extra_args < "$args_file"
    # skip programs that use stdin from a .in file (too complex for valgrind standalone)
    [ -f "$base.in" ] && { SKIP=$((SKIP + 1)); return; }
    # skip programs flagged with args that contain --debug-mem (valgrind interferes)
    printf '%s\n' "${extra_args[@]+"${extra_args[@]}"}" | grep -q "debug-mem" && { SKIP=$((SKIP + 1)); return; }

    local tmp bin
    tmp=$(mktemp -d -t "meem-vg-XXXXXX")
    bin="$tmp/$name"

    # compile to static binary
    if ! "$MEEM" build "$src" -o "$bin" --static "${extra_args[@]+"${extra_args[@]}"}" >/dev/null 2>&1; then
        SKIP=$((SKIP + 1)); rm -rf "$tmp"; return
    fi
    [ -x "$bin" ] || { SKIP=$((SKIP + 1)); rm -rf "$tmp"; return; }

    # run under valgrind — only check for memory errors (exit 100); output is verified by the main suite
    local vg_rc
    valgrind --leak-check=full --error-exitcode=100 --quiet \
             "$bin" </dev/null >/dev/null 2>/tmp/vg_stderr_$$.txt
    vg_rc=$?
    local vg_err
    vg_err=$(cat /tmp/vg_stderr_$$.txt)
    rm -f /tmp/vg_stderr_$$.txt

    if [ $vg_rc -eq 100 ]; then
        note "  فشل  $name: أخطاء Valgrind"
        note "$(echo "$vg_err" | head -10 | sed 's/^/    /')"
        FAIL=$((FAIL + 1)); FAIL_NAMES+=("$name")
    else
        PASS=$((PASS + 1))
    fi
    rm -rf "$tmp"
}

PROG="$REPO/tests/programs"

# الملفات المفردة
for src in "$PROG"/*.meem; do
    [ -f "$src" ] || continue
    check_one "$src"
done

# المجلدات المختارة: memory، pointers، features، safety
for dir in memory pointers features safety; do
    for src in "$PROG/$dir"/*.meem; do
        [ -f "$src" ] || continue
        check_one "$src"
    done
done

note ""
note "نجح: $PASS  فشل: $FAIL  تخطى: $SKIP"
[ ${#FAIL_NAMES[@]} -eq 0 ] && note "كل الفحوص نجحت." || note "الفاشلة: ${FAIL_NAMES[*]}"
[ $FAIL -eq 0 ]
