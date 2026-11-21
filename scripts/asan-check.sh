#!/usr/bin/env bash
# my_compiler/scripts/asan-check.sh — دوال وقت التشغيل تحت AddressSanitizer (docs/v1-readiness.md، القسم 4)
#
#   scripts/asan-check.sh مجلد_العمل
#
# 1) على الجهاز: لكل برنامج مرجعي من ملف واحد بلا وسائط ولا مدخل، IR البرنامج كله (--emit-ir: البرنامج ودوال وقت
#    التشغيل المولَّدة) وناتجه المرجعي (.out).
# 2) في حاوية ubuntu:22.04 فيها clang-14 (يقبل المؤشرات المنوَّعة i8* كما يطبعها llvmlite): يُضاف sanitize_address
#    لكل دالة معرَّفة (clang لا يضيفه إلا لشيفرة C)، ويُترجم الـ IR بـ -fsanitize=address، ويُشغَّل، ويُقارن stdout ورمز
#    الخروج بالمرجع، ويُجمع كل تقرير «ERROR: AddressSanitizer».
# UBSan لا يُطبَّق: فحوصه يضيفها مترجم C عند ترجمة C، لا مرحلة على IR جاهز.
# يلزم: podman وشبكة (الصورة وحزمة clang-14). الخلاصة في مجلد_العمل/ASAN.txt.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
LANG_ROOT="$(cd "$REPO/.." && pwd)"
PY="${PY:-$LANG_ROOT/.env/bin/python}"
WORK="$(mkdir -p "$1" && cd "$1" && pwd)"
ENGINE="${ENGINE:-podman}"
# خيارات التشغيل (0.10.0: الكاشف افتراضي في التشغيل المباشر، وما يُفحص هنا دوال وقت التشغيل كما في الملف المبني بلا
# كاشف؛ MEEM_FLAGS= فارغاً لفحص شيفرة الكاشف نفسها)
MEEM_FLAGS="${MEEM_FLAGS---release}"
mkdir -p "$WORK/ir"

count=0
while IFS= read -r -d '' src; do
    rel="${src#$REPO/tests/programs/}"
    case "$rel" in multi/*|modules/*|stdlib/*) continue;; esac
    stem="${src%.meem}"
    { [ -e "$stem.args" ] || [ -e "$stem.in" ] || [ ! -e "$stem.out" ]; } && continue
    name="$(printf '%s' "$rel" | tr '/' '_')"
    name="${name%.meem}"
    (cd "$LANG_ROOT" && PYTHONDONTWRITEBYTECODE=1 "$PY" -m my_compiler "$src" $MEEM_FLAGS --emit-ir="$WORK/ir/$name.ll" \
        < /dev/null > "$WORK/ir/$name.expected" 2> "$WORK/ir/$name.expected_err")
    echo $? > "$WORK/ir/$name.code"
    [ -s "$WORK/ir/$name.ll" ] || { rm -f "$WORK/ir/$name".*; continue; }
    count=$((count + 1))
done < <(find "$REPO/tests/programs" -name '*.meem' -print0 | sort -z)
echo "IR: $count برنامجاً" | tee "$WORK/ASAN.txt"

# حدود الموارد وفق سياسة CLAUDE.md
read -r -a LIMITS <<< "$("$HERE/container-limits.sh")"
echo "حدود الحاوية: ${LIMITS[*]}"

"$ENGINE" run --rm "${LIMITS[@]}" -v "$WORK:$WORK" -w "$WORK/ir" -e DEBIAN_FRONTEND=noninteractive \
    docker.io/library/ubuntu:22.04 bash -uo pipefail -c '
        apt-get update -qq && apt-get install -y -qq --no-install-recommends clang-14 libc6-dev >/dev/null || exit 9
        ok=0; diff=0; asan=0; fail=0
        for ll in *.ll; do
            n="${ll%.ll}"
            sed "/^define /s/\$/ sanitize_address/" "$ll" > "$n.asan.ll"
            if ! clang-14 -O1 -fsanitize=address -fno-omit-frame-pointer -w "$n.asan.ll" -o "$n.bin" -lm 2> "$n.clang"; then
                fail=$((fail + 1)); echo "ترجمة: $n $(head -1 "$n.clang")"; continue
            fi
            ASAN_OPTIONS=detect_leaks=0:handle_segv=0:detect_stack_use_after_return=0 timeout 60 "./$n.bin" \
                < /dev/null > "$n.got" 2> "$n.got_err"
            code=$?
            if grep -q "ERROR: AddressSanitizer" "$n.got_err"; then
                asan=$((asan + 1)); echo "ASAN: $n"; grep -m3 "ERROR: AddressSanitizer\|#[0-9] " "$n.got_err"
            elif [ "$code" != "$(cat "$n.code")" ] || ! cmp -s "$n.got" "$n.expected"; then
                diff=$((diff + 1)); echo "اختلاف: $n (رمز $code والمرجع $(cat "$n.code"))"
            else
                ok=$((ok + 1))
            fi
        done
        echo "مطابق: $ok  اختلاف: $diff  تقارير ASan: $asan  تعذّرت ترجمته: $fail"
    ' 2>&1 | tee -a "$WORK/ASAN.txt"
