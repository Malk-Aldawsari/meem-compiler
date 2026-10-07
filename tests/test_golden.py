# my_compiler/tests/test_golden.py
"""
اختبارات golden: كل برنامج «اسم.م» داخل programs/ يُشغَّل عبر المجمّع وتُقارن
مخرجاته (stdout و stderr ورمز الخروج) بالملف المجاور «اسم.out».

التشغيل (من المجلد الأب لـ my_compiler):
    python -m my_compiler.tests

تحديث الملفات المتوقعة بعد تغيير مقصود في السلوك (راجع الفرق قبل اعتماده):
    UPDATE_GOLDEN=1 python -m my_compiler.tests

إن وُجد ملف «اسم.in» بجانب البرنامج فمحتواه يُمرَّر كمدخل (stdin).
وإن وُجد ملف «اسم.args» فكل سطر فيه خيار إضافي لسطر الأوامر (مثل --check و --json).
"""

import os
import subprocess
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROGRAMS_DIR = os.path.join(TESTS_DIR, "programs")
PROJECT_ROOT = os.path.dirname(os.path.dirname(TESTS_DIR))
UPDATE = os.environ.get("UPDATE_GOLDEN") == "1"
TIMEOUT_SECONDS = 60


def run_program(path):
    """يشغّل برنامجاً ويرجع لقطة نصية واحدة لكل ما صدر عنه."""
    stdin_path = os.path.splitext(path)[0] + ".in"
    stdin_data = b""
    if os.path.exists(stdin_path):
        with open(stdin_path, "rb") as f:
            stdin_data = f.read()

    extra_args = []
    args_path = os.path.splitext(path)[0] + ".args"
    if os.path.exists(args_path):
        with open(args_path, "r", encoding="utf-8") as f:
            extra_args = [line.strip() for line in f if line.strip()]

    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT)
    proc = subprocess.run(
        [sys.executable, "-m", "my_compiler.main", path] + extra_args,
        input=stdin_data, capture_output=True, cwd=PROJECT_ROOT, env=env,
        timeout=TIMEOUT_SECONDS,
    )
    out = proc.stdout.decode("utf-8", errors="replace")
    err = proc.stderr.decode("utf-8", errors="replace")
    snapshot = out
    if err:
        snapshot += "--- stderr ---\n" + err
    if snapshot and not snapshot.endswith("\n"):
        snapshot += "\n"
    return snapshot + f"--- exit: {proc.returncode} ---\n"


def discover_programs():
    found = []
    for root, _dirs, files in os.walk(PROGRAMS_DIR):
        for name in files:
            if name.endswith(".م"):
                found.append(os.path.join(root, name))
    return sorted(found)


class GoldenTests(unittest.TestCase):
    maxDiff = None


def _make_test(path):
    def test(self):
        expected_path = os.path.splitext(path)[0] + ".out"
        actual = run_program(path)
        if UPDATE:
            with open(expected_path, "w", encoding="utf-8") as f:
                f.write(actual)
            return
        if not os.path.exists(expected_path):
            self.fail(f"لا يوجد ملف متوقع: {expected_path} (شغّل مع UPDATE_GOLDEN=1 لإنشائه)")
        with open(expected_path, "r", encoding="utf-8") as f:
            expected = f.read()
        self.assertEqual(expected, actual)
    return test


for _path in discover_programs():
    _rel = os.path.splitext(os.path.relpath(_path, PROGRAMS_DIR))[0]
    setattr(GoldenTests, "test_" + _rel.replace(os.sep, "__"), _make_test(_path))


if __name__ == "__main__":
    unittest.main()
