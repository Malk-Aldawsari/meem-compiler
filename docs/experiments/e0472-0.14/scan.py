# docs/experiments/e0472-0.14/scan.py
"""
المرحلة ب من 0.14.0 (قرار المالك 4 في design-memory-visibility): كم مرة يظهر E0472 (التسريب المؤكد) في كل البرامج
المرجعية (tests/programs) وبرامج examples/، وأين، قبل أن يصير خطأ ترجمة. لكل ملف `meem --check --json` ويُجمع كل
تشخيص معرّفه E0472 بموضعه ونصه. وأمثلة الكتاب من بيان الكتاب (stderr كل مثال كما شغّله test_docs).

    .env/bin/python my_compiler/docs/experiments/e0472-0.14/scan.py > نتيجة.json
"""
import glob
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
LANG = os.path.dirname(ROOT)
PY = sys.executable

files = sorted(glob.glob(os.path.join(ROOT, "tests", "programs", "**", "*.meem"), recursive=True))
files += sorted(glob.glob(os.path.join(ROOT, "examples", "**", "*.meem"), recursive=True))
found, checked, failed = [], 0, []
for path in files:
    proc = subprocess.run([PY, "-m", "my_compiler.main", path, "--check", "--json"], capture_output=True, cwd=LANG,
                          timeout=120)
    checked += 1
    try:
        result = json.loads(proc.stdout.decode("utf-8"))
    except ValueError:
        failed.append(os.path.relpath(path, ROOT))
        continue
    for d in result.get("diagnostics", []):
        if d.get("id") == "E0472":
            found.append({"file": os.path.relpath(path, ROOT), "line": d.get("line"), "message": d.get("message")})
manifest = json.load(open(os.path.join(ROOT, "docs", "handbook", "examples", "manifest.json"), encoding="utf-8"))
book = [e["path"] for e in manifest["examples"] if "E0472" in (e.get("stderr") or "")]
json.dump({"checked_files": checked, "unparsable": failed, "e0472": found,
           "book_examples": len(manifest["examples"]), "book_e0472": book}, sys.stdout, ensure_ascii=False, indent=1)
