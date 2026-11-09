#!/usr/bin/env bash
# my_compiler/scripts/build-bundle-container.sh
#
# يبني حزمة لينكس داخل حاوية توزيعة قديمة (الافتراضي أوبونتو 22.04، glibc 2.35)، كي تعمل على كل توزيعة بمكتبة C
# من إصدارها أو أحدث (ومنها دبيان 12). صورة دبيان أو أوبونتو أخرى: IMAGE=docker.io/library/debian:12-slim. الحزمة المبنية على جهاز المطوّر مباشرة (build-bundle.sh) تطلب مكتبة C لذلك الجهاز. هذه طريقة بناء الإصدارات.
#
#   scripts/build-bundle-container.sh [مجلد_الخرج]         (الافتراضي: dist/)
#
# يلزم: podman أو docker، وشبكة (صورة التوزيعة، حزمها، PyPI، وسلسلة الربط).
# متغيرات: IMAGE (صورة البناء)، ENGINE (podman أو docker)، وما يقبله build-bundle.sh (LLVMLITE_VERSION ...).
# المستودع يُركَّب في الحاوية بمساره نفسه؛ مجلد العمل build/bundle-container/<الصورة> (غير مجلد البناء المباشر).
# الإيداع وحالة الشجرة يُقرآن على الجهاز لا داخل الحاوية.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(dirname "$HERE")"
OUT="${1:-$REPO/dist}"
IMAGE="${IMAGE:-docker.io/library/ubuntu:22.04}"
ENGINE="${ENGINE:-$(command -v podman || command -v docker || true)}"
if [ -z "$ENGINE" ]; then
    echo "لا podman ولا docker على هذا الجهاز" >&2
    exit 1
fi
# مجلد عمل لكل صورة: بيئة بايثون المبنية بصورة لا تصلح لأخرى
WORK="$REPO/build/bundle-container/$(printf %s "$IMAGE" | tr -c "A-Za-z0-9._-" "_")"
mkdir -p "$OUT" "$WORK"
OUT="$(cd "$OUT" && pwd)"

# أرشيفات الإصدارات الموسومة لا يُكتب فوقها ولا في مجلدها: الحزمة المبنية تُنشأ في مجلد خاص بها،
# وأرشيف الوسم يُصنع بـ scripts/package-release.sh وحده (قرار المالك 2026-11-09)
if compgen -G "$OUT/meem-*-linux-x86_64.tar.xz" > /dev/null; then
    echo "رفض: '$OUT' فيه أرشيف إصدار موسوم. ابنِ في مجلد آخر (مثل build/gate)." >&2
    exit 1
fi

# حدود الموارد وفق سياسة CLAUDE.md
read -r -a LIMITS <<< "$("$HERE/container-limits.sh")"
echo "حدود الحاوية: ${LIMITS[*]}"

"$ENGINE" run --rm "${LIMITS[@]}" -v "$REPO:$REPO" -v "$OUT:$OUT" -w "$REPO" \
    -e BUNDLE_WORK="$WORK" -e TOOLCHAIN_DEST="$WORK/toolchain" \
    -e LLVMLITE_VERSION -e PYINSTALLER_VERSION -e PATCHELF_VERSION -e STRIP -e TOOLCHAIN \
    -e MEEM_COMMIT -e MEEM_DIRTY \
    -e DEBIAN_FRONTEND=noninteractive -e LANG=C.UTF-8 \
    "$IMAGE" bash -euo pipefail -c '
        apt-get update -qq
        apt-get install -y -qq --no-install-recommends \
            python3 python3-venv git curl ca-certificates binutils libatomic1 >/dev/null
        # PyInstaller يضمّن مكتبة بايثون المشتركة، وهي في حزمة مستقلة
        apt-get install -y -qq --no-install-recommends \
            "libpython$(python3 -c "import sys; print(\"%d.%d\" % sys.version_info[:2])")" >/dev/null
        git config --global --add safe.directory "$1"
        "$1/scripts/build-bundle.sh" "$2"
    ' build "$REPO" "$OUT"
