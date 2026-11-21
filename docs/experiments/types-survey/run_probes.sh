#!/bin/bash
# يشغّل كل مجسّ في probes/ بمجمّع الشجرة (تشغيل مباشر، بلا بناء)، بسقف ذاكرة 2.5 غ.ب ومهلة 60 ث،
# ويكتب الناتج (stdout ثم stderr، أول 14 سطراً) ورمز الخروج في results.txt.
#   docs/experiments/types-survey/run_probes.sh
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
LANG_ROOT=$(cd "$HERE/../../../.." && pwd)        # ~/Desktop/lang (أب الحزمة)
PY=$LANG_ROOT/.env/bin/python
OUT=$HERE/results.txt
ulimit -S -v 2500000
cd "$LANG_ROOT"
{
  echo "# $(cd my_compiler && git rev-parse --short HEAD)  $($PY -m my_compiler.main --version)"
  for f in "$HERE"/probes/*.meem; do
    echo "=== $(basename "$f" .meem)"
    out=$(timeout 60 $PY -m my_compiler.main "$f" 2>&1); rc=$?
    printf '%s\n' "$out" | sed "s#$HERE/probes/##g" | grep -v '^\s*$' | head -14
    echo "--- exit: $rc"
  done
} > "$OUT"
echo "كُتب $OUT"
