#!/usr/bin/env bash
# my_compiler/scripts/build-bundle.sh
#
# يبني الحزمة المضمَّنة للمجمّع لمنصة التشغيل الحالية: مجلد قائم بذاته فيه مفسّر بايثون و llvmlite (ومعها
# LLVM) وملفات المجمّع والمكتبة القياسية. لا يحتاج عند المستخدم بايثون ولا llvmlite ولا clang.
#
#   scripts/build-bundle.sh [مجلد_الخرج]         (الافتراضي: dist/)
#
# الناتج:
#   <الخرج>/meem-<نظام>-<معمارية>/meem              المنفِّذ (على ويندوز meem.exe)
#   <الخرج>/meem-<نظام>-<معمارية>/_internal/        المفسّر والمكتبات وملفات المجمّع و stdlib
#   <الخرج>/meem-<نظام>-<معمارية>/NOTICE و licenses/
#   <الخرج>/meem-<نظام>-<معمارية>/bundle-info.json  ونسخة منه بجوار المجلد: meem-<نظام>-<معمارية>.json
#
# يلزم للبناء: بايثون 3.10+ مع venv، واتصال بالشبكة أول مرة (pyinstaller و llvmlite من PyPI).
# متغيرات: PYTHON (المفسّر الذي يُبنى به ويُضمَّن)، LLVMLITE_VERSION و PYINSTALLER_VERSION لتثبيت إصدار بعينه،
# BUNDLE_WORK و TOOLCHAIN_DEST مجلدا العمل (البناء داخل حاوية يستعمل مجلدين غير مجلدَي الجهاز)،
# STRIP=0 لترك مكتبة LLVM بلا تجريد، TOOLCHAIN=0 لحزمة بلا سلسلة الربط (meem build يحتاج عندها مجمّع C للنظام).
# حزمة سابقة بالاسم نفسه في مجلد الخرج تُستبدل.
# مُختبَر على لينكس x86-64 وحده. خطوات ويندوز وماك في docs/bundle.md، غير مُختبَرة.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(dirname "$HERE")"                      # مجلد الحزمة my_compiler (جذر المستودع)
OUT="${1:-$REPO/dist}"
PYTHON="${PYTHON:-python3}"
LLVMLITE_VERSION="${LLVMLITE_VERSION:-0.49.0}"
PYINSTALLER_VERSION="${PYINSTALLER_VERSION:-6.22.3}"
PATCHELF_VERSION="${PATCHELF_VERSION:-0.19.1.0}"
WORK="${BUNDLE_WORK:-$REPO/build/bundle}"
VENV="$WORK/venv"

case "$(uname -s)" in
    Linux*) OS=linux ;;
    Darwin*) OS=macos ;;
    MINGW*|MSYS*|CYGWIN*) OS=windows ;;
    *) OS="$(uname -s | tr '[:upper:]' '[:lower:]')" ;;
esac
ARCH="$(uname -m)"
[ "$ARCH" = "amd64" ] && ARCH=x86_64
NAME="meem-$OS-$ARCH"
BIN_DIR=bin; [ "$OS" = windows ] && BIN_DIR=Scripts
DATA_SEP=":"; [ "$OS" = windows ] && DATA_SEP=";"

mkdir -p "$WORK" "$OUT"
OUT="$(cd "$OUT" && pwd)"
if [ ! -x "$VENV/$BIN_DIR/python" ] && [ ! -x "$VENV/$BIN_DIR/python.exe" ]; then
    "$PYTHON" -m venv "$VENV"
fi
VPY="$VENV/$BIN_DIR/python"
"$VPY" -m pip install --quiet --disable-pip-version-check \
    "pyinstaller==$PYINSTALLER_VERSION" "llvmlite==$LLVMLITE_VERSION"

# اسم الحزمة في الاستيراد my_compiler، ومجلدها هو جذر المستودع: يُضاف مجلده الأب إلى مسار البحث.
# ما لا يحتاجه المجمّع من مكتبة بايثون يُستبعد (حجم أصغر ورخص أقل): الشبكة والتشفير والواجهات.
EXCLUDES=(ssl _ssl _hashlib tkinter _tkinter unittest pydoc pydoc_data doctest test
          sqlite3 _sqlite3 asyncio multiprocessing concurrent email http xml xmlrpc html
          curses _curses readline lzma _lzma bz2 _bz2 decimal _decimal _pydecimal
          pdb bdb cProfile profile csv _csv logging uuid _uuid pyexpat plistlib ftplib smtplib imaplib poplib
          distutils setuptools pkg_resources pip numpy)
EXCLUDE_ARGS=()
for module in "${EXCLUDES[@]}"; do EXCLUDE_ARGS+=(--exclude-module "$module"); done

# مجلد عمل جديد لكل بناء (لا يُعاد استعمال ناتج قديم)
STAGE="$(mktemp -d "$WORK/pyi-XXXXXX")"

# سلسلة أدوات الربط لـ meem build (لينكس x86-64): تُجلب بإصداراتها المثبَّتة وتُضمَّن كما هي
TOOLCHAIN_ARGS=()
if [ "$OS-$ARCH" = "linux-x86_64" ] && [ "${TOOLCHAIN:-1}" = 1 ]; then
    TOOLCHAIN_DEST="${TOOLCHAIN_DEST:-$REPO/build/toolchain}"
    TOOLCHAIN_DEST="$TOOLCHAIN_DEST" "$HERE/fetch-toolchain.sh"
    TOOLCHAIN_ARGS=(--add-data "$TOOLCHAIN_DEST${DATA_SEP}my_compiler/toolchain")
fi

# هوية البناء تُضمَّن في الحزمة: meem --version يحملها (0.4.0+35c346d، ومع شجرة معدَّلة ‎.dirty)
# MEEM_COMMIT وMEEM_DIRTY يُجاوزان قراءة git: يلزمان حين يُبنى من شجرة عمل (git worktree) لا يصلها
# git داخل الحاوية، فيحسبهما المنادي على الجهاز (scripts/package-release.sh)
COMMIT="${MEEM_COMMIT:-$(git -C "$REPO" rev-parse HEAD 2>/dev/null || echo "")}"
DIRTY="${MEEM_DIRTY:-false}"
if [ -z "${MEEM_DIRTY:-}" ] && [ -n "$(git -C "$REPO" status --porcelain 2>/dev/null)" ]; then
    DIRTY=true
fi
printf '{"commit": "%s", "dirty": %s}\n' "$COMMIT" "$DIRTY" > "$STAGE/build_info.json"
"$VPY" -m PyInstaller --noconfirm --onedir --console --name meem \
    --distpath "$STAGE/dist" --workpath "$STAGE/work" --specpath "$STAGE" \
    --paths "$(dirname "$REPO")" \
    --add-data "$REPO/stdlib${DATA_SEP}my_compiler/stdlib" \
    --add-data "$STAGE/build_info.json${DATA_SEP}my_compiler" \
    "${TOOLCHAIN_ARGS[@]}" \
    --collect-binaries llvmlite \
    "${EXCLUDE_ARGS[@]}" \
    "$HERE/bundle_entry.py"

if [ "$OS" = linux ]; then
    # المنفِّذ نفسه يحتاج libz قبل أن يحمّل شيئاً: يجدها في الحزمة لا في النظام، فلا يبقى من النظام إلا مكتبة C
    "$VPY" -m pip install --quiet --disable-pip-version-check "patchelf==$PATCHELF_VERSION"
    "$VENV/$BIN_DIR/patchelf" --set-rpath '$ORIGIN/_internal' "$STAGE/dist/meem/meem"
    # مكتبة LLVM أكبر ما في الحزمة: تُجرَّد من الرموز غير اللازمة للتحميل (نحو 19 م.ب)
    if [ "${STRIP:-1}" = 1 ] && command -v strip >/dev/null 2>&1; then
        strip --strip-unneeded "$STAGE/dist/meem/_internal/llvmlite/binding/libllvmlite.so"
    fi
fi

# الرخص: نصوصها من المصادر المثبَّتة نفسها، و NOTICE يسمّي كل مكوّن مضمَّن
"$VPY" "$HERE/write_notice.py" "$STAGE/dist/meem" "$REPO"

# ملف المعلومات: يُسأل عنه المنفِّذ المبني نفسه (الإصدار، البناء، الإيداع، العقد)، فهو أول تشغيل له
EXE_NAME=meem; [ "$OS" = windows ] && EXE_NAME=meem.exe
"$STAGE/dist/meem/$EXE_NAME" --version --json | "$VPY" -c '
import json, sys
info = json.load(sys.stdin)
info.update(platform=sys.argv[1], pyinstaller=sys.argv[2], built=sys.argv[3])
if sys.argv[4]:
    info["glibc"] = sys.argv[4]
if sys.argv[5]:
    info["built_on"] = sys.argv[5]
print(json.dumps(info, ensure_ascii=False, indent=2))
' "$OS-$ARCH" "$PYINSTALLER_VERSION" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    "$([ "$OS" = linux ] && "$VPY" "$HERE/glibc_floor.py" "$STAGE/dist/meem" || true)" \
    "$( . /etc/os-release 2>/dev/null && echo "${PRETTY_NAME:-}" || true)" \
    > "$STAGE/dist/meem/bundle-info.json"

# الحزمة السابقة بالاسم نفسه تُستبدل
if [ -e "${OUT:?}/${NAME:?}" ]; then
    chmod -R u+w "${OUT:?}/${NAME:?}"
    rm -rf "${OUT:?}/${NAME:?}"
fi
mv "$STAGE/dist/meem" "$OUT/$NAME"
cp "$OUT/$NAME/bundle-info.json" "$OUT/$NAME.json"

"$OUT/$NAME/$EXE_NAME" --self-test
echo "الحزمة: $OUT/$NAME"
