# my_compiler/tests/test_examples.py
"""
أمثلة examples/ (مادة دروس الموقع): كل برنامج «اسم.meem» يُشغَّل بـ --debug-mem مع تقرير القيم المُدارة، ويُقارن ما
صدر عنه (stdout، ثم stderr وفيه تقرير الكاشف، ثم رمز الخروج) بالملف المجاور «اسم.out».

تحديث الملفات بعد تغيير مقصود:  UPDATE_GOLDEN=1 python -m unittest my_compiler.tests.test_examples
"""

import os
import subprocess
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(TESTS_DIR))
EXAMPLES_DIR = os.path.join(os.path.dirname(TESTS_DIR), "examples")
UPDATE = os.environ.get("UPDATE_GOLDEN") == "1"
MAX_LINES = {"memory": 20}          # حدّ طول أمثلة الدرس


def run_example(path):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT, MEEM_RC_REPORT="1")
    proc = subprocess.run([sys.executable, "-m", "my_compiler.main", path, "--debug-mem", "--strict"],
                          stdin=subprocess.DEVNULL, capture_output=True, cwd=os.path.dirname(path), env=env, timeout=120)
    text = proc.stdout.decode("utf-8")
    err = proc.stderr.decode("utf-8")
    if err:
        text += "--- stderr ---\n" + err
    return text + f"--- exit: {proc.returncode} ---\n"


class ExampleTests(unittest.TestCase):
    maxDiff = None


def _make_test(path, folder):
    def test(self):
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
        limit = MAX_LINES.get(folder)
        if limit:
            self.assertLessEqual(len(lines), limit, "المثال أطول من حدّ الدرس")
        actual = run_example(path)
        expected_path = os.path.splitext(path)[0] + ".out"
        if UPDATE:
            with open(expected_path, "w", encoding="utf-8") as f:
                f.write(actual)
            return
        with open(expected_path, encoding="utf-8") as f:
            self.assertEqual(f.read(), actual)
    return test


for _root, _dirs, _files in os.walk(EXAMPLES_DIR):
    for _name in sorted(_files):
        if _name.endswith(".meem"):
            _folder = os.path.relpath(_root, EXAMPLES_DIR).split(os.sep)[0]
            setattr(ExampleTests, f"test_{_folder}__{os.path.splitext(_name)[0]}",
                    _make_test(os.path.join(_root, _name), _folder))
