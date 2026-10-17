# my_compiler/tests/test_docs.py
"""
أمثلة docs/ تُشغَّل: كل كتلة ```ميم تتبعها كتلة ```الناتج تُترجم وتُنفَّذ (بلا أي صيغة مهجورة: --deny-deprecated)
ويُقارن ما تطبعه على stdout بالمكتوب. الموقع ينقل هذه الصفحات حرفياً، فمثال لا يعمل يُفشل الاختبار.
"""

import os
import re
import subprocess
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
PAIR = re.compile(r"```ميم\n(.*?)```\s*\n\s*```الناتج\n(.*?)```", re.S)
# صفحات يقرؤها الموقع حرفياً: يجب أن يكون فيها أمثلة مجرَّبة
EXAMPLE_PAGES = ("strings-and-print.md", "semantics.md", "stdlib.md", "allocators.md", "memory.md")


class DocumentationExampleTests(unittest.TestCase):
    def test_every_example_runs_and_prints_what_the_page_says(self):
        for name in sorted(os.listdir(DOCS)):
            if not name.endswith(".md"):
                continue
            with open(os.path.join(DOCS, name), encoding="utf-8") as f:
                pairs = PAIR.findall(f.read())
            if name in EXAMPLE_PAGES:
                self.assertTrue(pairs, f"{name}: لا أمثلة مجرَّبة فيها")
            for index, (source, expected) in enumerate(pairs, 1):
                with self.subTest(page=name, example=index):
                    with tempfile.TemporaryDirectory() as tmp:
                        path = os.path.join(tmp, "مثال.م")
                        with open(path, "w", encoding="utf-8") as f:
                            f.write(source)
                        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT)
                        proc = subprocess.run(
                            [sys.executable, "-m", "my_compiler.main", path, "--deny-deprecated"],
                            stdin=subprocess.DEVNULL, capture_output=True, cwd=tmp, env=env, timeout=60)
                    self.assertEqual((proc.returncode, proc.stdout.decode("utf-8")), (0, expected),
                                     proc.stderr.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
