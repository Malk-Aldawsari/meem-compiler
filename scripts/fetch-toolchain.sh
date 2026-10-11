#!/usr/bin/env bash
# my_compiler/scripts/fetch-toolchain.sh
#
# يجلب سلسلة أدوات الربط التي يضمّنها meem build (انظر docs/build.md) إلى build/toolchain/:
#   mold/mold            الرابط (MIT)، ومعه mold/lib/libatomic.so.1 الذي يحتاجه (من نظام البناء)
#   musl/{crt1,crti,crtn}.o و libc.a    مكتبة C الساكنة (MIT)، من حزمة musl-dev لتوزيعة ألباين
#   licenses/            نصوص رخصها
#
# الإصدارات والتجزئات مثبَّتة هنا: تنزيل يخالف تجزئته يُرفض. لينكس x86-64 وحده.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(dirname "$HERE")"
DEST="${TOOLCHAIN_DEST:-$REPO/build/toolchain}"
CACHE="$REPO/build/downloads"

MOLD_VERSION=2.34.1
MOLD_URL="https://github.com/rui314/mold/releases/download/v$MOLD_VERSION/mold-$MOLD_VERSION-x86_64-linux.tar.gz"
MOLD_SHA256=dafd02fe19c51818aa22c9d569393616b1a85a2220d6fb32ba3728d351074e59
MUSL_VERSION=1.2.5-r3
MUSL_URL="https://dl-cdn.alpinelinux.org/alpine/v3.20/main/x86_64/musl-dev-$MUSL_VERSION.apk"
MUSL_SHA256=36abcf8a199826080b9b2a45f86782afae4ae5c8b8331909e5113911e2bdcad1
MUSL_LICENSE_URL="https://git.musl-libc.org/cgit/musl/plain/COPYRIGHT?h=v1.2.5"

if [ "$(uname -s)-$(uname -m)" != "Linux-x86_64" ]; then
    echo "سلسلة الأدوات المضمَّنة للينكس x86-64 وحده" >&2
    exit 1
fi

fetch() {       # fetch <الرابط> <الملف> <التجزئة أو فراغ>
    if [ ! -f "$2" ]; then
        curl -fsSL --retry 3 -o "$2.part" "$1"
        mv "$2.part" "$2"
    fi
    if [ -n "${3:-}" ]; then
        echo "$3  $2" | sha256sum -c --quiet -
    fi
}

mkdir -p "$CACHE" "$DEST/mold/lib" "$DEST/musl" "$DEST/licenses"
fetch "$MOLD_URL" "$CACHE/mold-$MOLD_VERSION.tar.gz" "$MOLD_SHA256"
fetch "$MUSL_URL" "$CACHE/musl-dev-$MUSL_VERSION.apk" "$MUSL_SHA256"
fetch "$MUSL_LICENSE_URL" "$CACHE/musl-COPYRIGHT" ""

WORK="$(mktemp -d "$CACHE/toolchain-XXXXXX")"
tar -xzf "$CACHE/mold-$MOLD_VERSION.tar.gz" -C "$WORK"
mkdir "$WORK/musl"
tar -xzf "$CACHE/musl-dev-$MUSL_VERSION.apk" -C "$WORK/musl" 2>/dev/null

MOLD_DIR="$WORK/mold-$MOLD_VERSION-x86_64-linux"
cp "$MOLD_DIR/bin/mold" "$DEST/mold/mold"
chmod 755 "$DEST/mold/mold"
cp "$MOLD_DIR/share/doc/mold/LICENSE" "$DEST/licenses/mold-LICENSE"
cp "$MOLD_DIR/share/doc/mold/LICENSE.third-party" "$DEST/licenses/mold-LICENSE.third-party"
for name in crt1.o crti.o crtn.o libc.a; do
    cp "$WORK/musl/usr/lib/$name" "$DEST/musl/$name"
done
cp "$CACHE/musl-COPYRIGHT" "$DEST/licenses/musl-COPYRIGHT"

# mold يحتاج libatomic عند التشغيل، وهي ليست على كل نظام: تؤخذ من نظام البناء بجواره (مع رخصتها)
ATOMIC="$(ldconfig -p | awk '/libatomic\.so\.1 .*x86-64/ {print $NF; exit}')"
if [ -z "$ATOMIC" ]; then
    echo "libatomic.so.1 غير موجودة على نظام البناء (حزمة libatomic1)" >&2
    exit 1
fi
cp "$(readlink -f "$ATOMIC")" "$DEST/mold/lib/libatomic.so.1"
if [ -f /usr/share/doc/libatomic1/copyright ]; then
    cp /usr/share/doc/libatomic1/copyright "$DEST/licenses/libatomic1-copyright.txt"
fi

cat > "$DEST/VERSIONS" <<EOF
mold $MOLD_VERSION
musl $MUSL_VERSION (Alpine 3.20, musl-dev)
libatomic $(basename "$(readlink -f "$ATOMIC")")
EOF
rm -rf "${WORK:?}"
echo "سلسلة الأدوات: $DEST"
