#!/usr/bin/env bash
# my_compiler/playground/image/build-image.sh
#
# يبني صورة الملعب: FROM scratch، فيها حزمة المجمّع في /meem ومكتبات C التي تحتاجها وحدها (منسوخة من الجهاز الذي
# بُنيت عليه الحزمة)، بلا قشرة ولا أدوات ولا مدير حزم. لا شبكة: لا صورة أساس تُنزَّل ولا حزم.
#
#   playground/image/build-image.sh [مجلد_الحزمة]
#
# بلا وسيط تُبنى الحزمة من الشجرة الحالية (scripts/build-bundle.sh) في build/playground/bundle. والوسم:
# localhost/meem-playground:<هوية الحزمة> و :latest. المتغير ENGINE (podman الافتراضي، أو docker).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
ENGINE="${ENGINE:-podman}"
WORK="$REPO/build/playground"
mkdir -p "$WORK"

if [ $# -ge 1 ]; then
    BUNDLE="$(cd "$1" && pwd)"
else
    "$REPO/scripts/build-bundle.sh" "$WORK/bundle" >"$WORK/bundle.log" 2>&1 || { tail -20 "$WORK/bundle.log"; exit 1; }
    BUNDLE="$WORK/bundle/meem-linux-x86_64"
fi
VERSION="$("$BUNDLE/meem" --version | awk '{print $2}')"
TAG="$(printf %s "$VERSION" | tr '+' '-')"        # وسم الصورة لا يقبل '+'


ROOTFS="$WORK/rootfs"
rm -rf "$ROOTFS"
mkdir -p "$ROOTFS/meem" "$ROOTFS/tmp" "$ROOTFS/src" "$ROOTFS/lib64"
cp -a "$BUNDLE/." "$ROOTFS/meem/"

# مكتبات النظام التي تطلبها ملفات ELF في الحزمة (ما ليس فيها هي نفسها)، بمساراتها على الجهاز
find "$ROOTFS/meem" -type f \( -name "*.so*" -o -name meem \) -print0 |
    xargs -0 -n1 ldd 2>/dev/null | awk '/=> \//{print $3} /^\t\/lib64/{print $1}' | sort -u |
    while read -r lib; do
        case "$lib" in "$ROOTFS"*) continue ;; esac
        mkdir -p "$ROOTFS$(dirname "$lib")"
        cp -L "$lib" "$ROOTFS$lib"
    done
cp -L /lib64/ld-linux-x86-64.so.2 "$ROOTFS/lib64/"

cat > "$WORK/Containerfile" <<CF
FROM scratch
COPY rootfs/ /
ENV LC_ALL=C.UTF-8 HOME=/tmp
USER 65534:65534
WORKDIR /tmp
LABEL org.meemlang.playground.bundle="$VERSION"
ENTRYPOINT ["/meem/meem"]
CF
"$ENGINE" build -q -t "localhost/meem-playground:$TAG" -t localhost/meem-playground:latest -f "$WORK/Containerfile" "$WORK" >/dev/null
echo "localhost/meem-playground:$TAG"
"$ENGINE" image inspect localhost/meem-playground:latest --format '{{.Size}}' | awk '{printf "الحجم: %.1f م.ب\n", $1/1048576}'
