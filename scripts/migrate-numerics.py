#!/usr/bin/env python3
# my_compiler/scripts/migrate-numerics.py
"""
ترحيل 0.12.0 الداخلي (docs/design-numerics.md القسم 10.7؛ لا --fix للمستخدم بقرار المالك): يكتب في ملفات ميم ما يقوله
المجمّع نفسه. يشغّل  meem --check --json  مع MEEM_MIGRATION_FIXES=1 ويطبّق «تعديلات الترحيل» المرفقة بالتشخيصات
(E0456 اسم النوع المزال، E0470 عدد(...)/كسر(...))، ويعيد حتى لا يبقى تعديل؛ ثم يستبدل استدعاءات معروفة الاسم
(عشوائي.كسر ← عشوائي.نسبة). وما لا تعديل له يُترك ويُسرد للمراجعة اليدوية.

    python scripts/migrate-numerics.py ملف.م [ملف.م ...]      يعدّل الملفات في مكانها
    python scripts/migrate-numerics.py --md ملف.md ...         كتل ```ميم في صفحات الكتاب (كل كتلة برنامجاً)

لا يمسّ المحرر ولا الموقع (قرار المالك، س13).
"""
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
ROOT = os.path.dirname(REPO)
RENAMES = [(re.compile(r"(?<![\w])عشوائي\.كسر\("), "عشوائي.نسبة(")]


def check(path):
    env = dict(os.environ, MEEM_MIGRATION_FIXES="1", PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.run([sys.executable, "-m", "my_compiler", "--check", path, "--json"], capture_output=True,
                          cwd=ROOT, env=env, timeout=300)
    try:
        return json.loads(proc.stdout).get("diagnostics", [])
    except ValueError:
        return []


def close_paren(line, start):
    """موضع القوس المغلق للاستدعاء الذي يبدأ اسمه عند start (فهرس في السطر)."""
    i = line.index("(", start)
    depth, quote = 0, None
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return None


def apply(text, diagnostics, path):
    """يطبّق تعديلات التشخيصات التي تخص هذا الملف، من آخر السطر إلى أوله كي لا تنزاح المواضع."""
    lines = text.split("\n")
    edits, needs_math = [], False
    for d in diagnostics:
        if d.get("path") not in (None, path) and os.path.abspath(d.get("path") or "") != os.path.abspath(path):
            continue
        for fix in d.get("migration_fixes", []):
            edits.append(fix)
    if not edits:
        return text, 0
    seen, done = set(), 0
    for fix in sorted(edits, key=lambda f: (f["line"], f["column"]), reverse=True):
        key = (fix["line"], fix["column"], fix["kind"], fix["text"])
        if key in seen:
            continue
        seen.add(key)
        row, col = fix["line"] - 1, fix["column"] - 1
        if not 0 <= row < len(lines):
            continue
        line = lines[row]
        if fix["kind"] == "close":
            end = close_paren(line, col)
            if end is None:
                continue
            line = line[:end] + fix["text"] + line[end:]
        else:
            line = line[:col] + fix["text"] + line[col + fix["length"]:]
            if fix["kind"] == "import":
                needs_math = True
        lines[row] = line
        done += 1
    text = "\n".join(lines)
    if needs_math and not re.search(r"^استورد رياضيات\b", text, re.M):
        if os.path.basename(path) == "رياضيات.م":
            text = text.replace("رياضيات.بتر(", "بتر(")
        else:
            text = "استورد رياضيات\n" + text
    return text, done


def migrate_file(path):
    try:
        with open(path, encoding="utf-8") as f:
            original = f.read()
    except UnicodeDecodeError:
        return False, [{"line": 0, "message": "ليس UTF-8 (برنامج اختبار للترميز؟): لم يُمسّ"}]
    text = original
    for pattern, replacement in RENAMES:
        text = pattern.sub(replacement, text)
    for _round in range(8):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        text, done = apply(text, check(path), path)
        if not done:
            break
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    left = [d for d in check(path) if d.get("severity") == "error" and d.get("id") in ("E0456", "E0470")
            and os.path.abspath(d.get("path") or path) == os.path.abspath(path)]
    return text != original, left


BLOCK = re.compile(r"(```ميم\n)(.*?)(```)", re.S)


def migrate_markdown(path):
    with open(path, encoding="utf-8") as f:
        page = f.read()
    changed, left = False, []

    def one(match):
        nonlocal changed
        with tempfile.TemporaryDirectory() as tmp:
            program = os.path.join(tmp, "مثال.م")
            with open(program, "w", encoding="utf-8") as f:
                f.write(match.group(2))
            did, rest = migrate_file(program)
            with open(program, encoding="utf-8") as f:
                body = f.read()
        changed = changed or did
        left.extend(rest)
        return match.group(1) + body + match.group(3)

    page = BLOCK.sub(one, page)
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    return changed, left


def main(argv):
    markdown = "--md" in argv
    paths = [a for a in argv if a != "--md"]
    total, manual = 0, []
    for path in paths:
        did, left = (migrate_markdown if markdown else migrate_file)(path)
        total += did
        manual.extend((path, d["line"], d["message"]) for d in left)
    print(f"رُحّل {total} من {len(paths)} ملفاً")
    for path, line, message in manual:
        print(f"  يدوياً: {path}:{line}: {message}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
