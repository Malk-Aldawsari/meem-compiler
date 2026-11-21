#!/bin/bash
# docs/experiments/windows/run.sh — يعيد تجارب design-windows.md القسم 2 (بلا Wine، بلا جهاز ويندوز).
# السياسة: CLAUDE.md (السقف من nproc وfree). الحاوية: debian:12-slim + gcc-mingw-w64-x86-64-posix وmingw-w64-x86-64-dev وlld.
#   docs/experiments/windows/run.sh <مجلد عمل>
set -eu
HERE=$(cd "$(dirname "$0")" && pwd); LANG_ROOT=$(cd "$HERE/../../../.." && pwd); W=${1:?مجلد عمل}
mkdir -p "$W"; cp "$HERE"/programs/*.meem "$HERE"/shim.c "$HERE"/layouts.c "$W"/
PY=$LANG_ROOT/.env/bin/python
cd "$LANG_ROOT"
# (أ) IR ميم بدالة البدء، ثم ملف كائني لكل هدف
for p in مرحبا ارقام خطأ_تشغيل عودية ملف; do
  $PY -m my_compiler.main build "$W/$p.meem" --emit-obj --emit-ir="$W/$p.ll" -o "$W/$p-linux.o"
  $PY "$HERE/emit_pe.py" "$W/$p.ll" "$W"
done
# الصورة (مرة واحدة): podman run --name meem-win-link debian:12-slim apt-get install gcc-mingw-w64-x86-64-posix mingw-w64-x86-64-dev lld file
# (ب) الربط: كما هو (الرموز الناقصة)، ثم مع shim.c بـ ld وبـ ld.lld بنمط mingw، ثم كائن msvc بـ lld-link
podman run --rm --cpus=2 --memory=500m -v "$W":/w:Z -w /w localhost/meem-win-link:1 bash -c '
  CC=x86_64-w64-mingw32-gcc-posix
  for p in مرحبا ارقام ملف; do $CC $p-x86_64-pc-windows-gnu.o -o $p-raw.exe -pthread || true; done
  for p in مرحبا ارقام خطأ_تشغيل عودية ملف; do $CC -O2 $p-x86_64-pc-windows-gnu.o shim.c -o $p.exe -pthread -s; $CC -O2 $p-x86_64-pc-windows-gnu.o shim.c -o $p-static.exe -pthread -static -s; done
  $CC -O2 -S layouts.c -o -
  lld-link /nologo /subsystem:console /out:m-msvc.exe مرحبا-x86_64-pc-windows-msvc.o /libpath:/usr/x86_64-w64-mingw32/lib libucrt.a libkernel32.a libpthread.a || true'
