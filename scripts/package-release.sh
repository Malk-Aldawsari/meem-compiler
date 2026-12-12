#!/usr/bin/env bash
# my_compiler/scripts/package-release.sh — أرشيف إصدار ثابت من وسم، في شجرة عمل مؤقتة
#
#   scripts/package-release.sh v0.16.0 [مجلد_الخرج]        (الافتراضي: build/release)
#
# يبني الحزمة من الإيداع الموسوم وحده (لا من شجرة العمل الحالية، فلا تمسّها)، في حاوية أوبونتو 22.04
# بـ build-bundle-container.sh، ثم يحزمها أرشيفاً ثابت البايتات (نفس التجزئة لكل إعادة بناء من الوسم
# نفسه): ترتيب الأسماء، وزمن واحد هو زمن إيداع الوسم، ومالك 0، وبلا ترويسات pax متغيّرة.
#
# الأرشيف يحمل في جذره ملفي الرخصة (Apache-2.0 منذ 2026-12-12: LICENSE وLICENSE.en) وTRADEMARKS.md
# وTHIRD_PARTY.md (منذ 0.19.2) وNOTICE ومجلد
# licenses/، يكتبها build-bundle.sh عبر write_notice.py من المستودع نفسه، ويفحصها test-bundle.py (5ب).
#
# **لا يُكتب فوق أرشيف موجود أبداً** (أرشيف الإصدار الموسوم ثابت): يفشل ويذكر الأرشيف.
# ويتحقق أن الحزمة المبنية تحمل هوية الإيداع الموسوم قبل التحزيم.
#
# يلزم: podman أو docker، وشبكة، وxz. والشجرة لا يلزم أن تكون نظيفة (البناء من الوسم).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(dirname "$HERE")"
TAG="${1:?الصيغة: scripts/package-release.sh الوسم [مجلد_الخرج]}"
OUT="${2:-$REPO/build/release}"

git -C "$REPO" rev-parse -q --verify "refs/tags/$TAG" > /dev/null \
    || { echo "لا وسم بالاسم '$TAG'" >&2; exit 1; }
COMMIT="$(git -C "$REPO" rev-parse "refs/tags/$TAG^{commit}")"
SHORT="$(git -C "$REPO" rev-parse --short "$COMMIT")"
# زمن الأرشيف: زمن إيداع الوسم بالتوقيت العالمي، فالأرشيف ثابت لا يتبع ساعة البناء
MTIME="$(TZ=UTC git -C "$REPO" show -s --format=%cd --date=format-local:'%Y-%m-%d %H:%M:%S' "$COMMIT")Z"
VERSION="$(git -C "$REPO" show "$COMMIT:__init__.py" | sed -n 's/^__version__ = "\(.*\)"$/\1/p')"
[ -n "$VERSION" ] || { echo "تعذّر قراءة __version__ من $TAG" >&2; exit 1; }
[ "v$VERSION" = "$TAG" ] || echo "تنبيه: الوسم '$TAG' ورقم الإصدار فيه '$VERSION'" >&2

mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
NAME="meem-$VERSION-linux-x86_64"
ARCHIVE="$OUT/$NAME.tar.xz"
if [ -e "$ARCHIVE" ]; then
    echo "رفض: الأرشيف موجود ولا يُكتب فوقه: $ARCHIVE" >&2
    echo "      أرشيف الإصدار الموسوم ثابت؛ احذفه بأمر المالك إن أردت إعادة بنائه." >&2
    exit 1
fi

TMP="$(mktemp -d -t "meem-pkg-$VERSION-XXXXXX")"
SRC="$TMP/my_compiler"
STAGE="$TMP/stage"
cleanup() { rm -rf "$TMP"; }
trap cleanup EXIT

# نسخة مستقلة على الوسم: لا تمسّ شجرة العمل الحالية، وفيها ‎.git حقيقي فتعمل أدوات بناء الوسم نفسه
# كما هي داخل الحاوية (شجرة git worktree لا يصلها git هناك: ملف ‎.git يشير إلى المستودع الأصلي)
echo "== نسخة مستقلة على $TAG ($SHORT)"
git clone -q --shared --no-checkout "$REPO" "$SRC"
git -C "$SRC" checkout -q --detach "$COMMIT"
[ -z "$(git -C "$SRC" status --porcelain)" ] || { echo "النسخة غير نظيفة" >&2; exit 1; }

# خزينة التنزيلات تُنسخ من المستودع: سلسلة الأدوات تُحمَّل مرة ويتحقق السكربت من تجزئتها، وبعض
# المصادر الخارجية تزول من الشبكة (حزمة musl في ألباين تُستبدل بإصدار أحدث فيصير الرابط 404)
if [ -d "$REPO/build/downloads" ]; then
    mkdir -p "$SRC/build/downloads"
    cp -a "$REPO/build/downloads/." "$SRC/build/downloads/"
    echo "   خزينة التنزيلات: $(ls "$SRC/build/downloads" | wc -l) ملفاً"
fi

echo "== بناء الحزمة في حاوية (من الوسم، لا من شجرتك)"
mkdir -p "$STAGE"
MEEM_COMMIT="$COMMIT" MEEM_DIRTY=false \
    "$SRC/scripts/build-bundle-container.sh" "$STAGE/bundle" > "$STAGE/build.log" 2>&1 \
    || { echo "فشل البناء؛ آخر السجل:" >&2; tail -20 "$STAGE/build.log" >&2; exit 1; }

BUILT="$STAGE/bundle/meem-linux-x86_64"
[ -x "$BUILT/meem" ] || { echo "لا حزمة في $BUILT" >&2; exit 1; }
REPORTED="$("$BUILT/meem" --version)"
echo "   الحزمة تقول: $REPORTED"
case "$REPORTED" in
    *"$VERSION+$SHORT"*) ;;
    *) echo "رفض: الحزمة '$REPORTED' لا تطابق $VERSION+$SHORT" >&2; exit 1 ;;
esac

echo "== تحزيم ثابت (mtime=$MTIME)"
mkdir -p "$STAGE/pack"
cp -a "$BUILT" "$STAGE/pack/$NAME"
tar -C "$STAGE/pack" --sort=name --mtime="$MTIME" --owner=0 --group=0 --numeric-owner \
    --pax-option=exthdr.name=%d/PaxHeaders/%f,delete=atime,delete=ctime \
    -cf - "$NAME" | xz -6 -T1 > "$ARCHIVE.tmp"
mv "$ARCHIVE.tmp" "$ARCHIVE"

SUM="$(cd "$OUT" && sha256sum "$NAME.tar.xz")"
echo "$SUM"
# SHA256SUMS: سطر لكل أرشيف، مرتَّب بالإصدار، بلا تكرار
SUMS="$OUT/SHA256SUMS"
touch "$SUMS"
grep -v "  $NAME.tar.xz\$" "$SUMS" > "$SUMS.tmp" || true
echo "$SUM" >> "$SUMS.tmp"
sort -t- -k2 -V "$SUMS.tmp" -o "$SUMS"
rm -f "$SUMS.tmp"
echo "== تم: $ARCHIVE"
