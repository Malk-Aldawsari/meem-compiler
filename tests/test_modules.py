# my_compiler/tests/test_modules.py
"""
اختبارات الوحدات التي تحتاج بيئة (مجلدات مؤقتة ومتغيرات بيئة): مستويات البحث الأربعة عن الاسم غير
المقتبس، خطأ الاسم القياسي المكرَّر، --list-module، و --check --json (النسخة 2) لبرنامج متعدد الملفات.
بقية قواعد الوحدات في البرامج المرجعية tests/programs/متعدد/.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class ModuleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.project = self.path("project")
        self.standard = self.path("stdlike")
        self.shared = self.path("shared")
        for folder in (self.project, self.standard, self.shared):
            os.makedirs(folder)

    def tearDown(self):
        self.tmp.cleanup()

    def path(self, *parts):
        return os.path.join(self.root, *parts)

    def write(self, relative, text):
        target = self.path(*relative.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as f:
            f.write(text)
        return target

    def run_compiler(self, *args, stdin=None, cwd=None, meem_path=None):
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT, MEEM_STDLIB=self.standard)
        env.pop("MEEM_PATH", None)
        if meem_path:
            env["MEEM_PATH"] = meem_path
        proc = subprocess.run(
            [sys.executable, "-m", "my_compiler.main", *args],
            input=(stdin or "").encode("utf-8"), capture_output=True, cwd=cwd or PROJECT_ROOT, env=env, timeout=60,
        )
        return proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8")

    @staticmethod
    def source(place):
        return f'func from_ayn() str:\n    return "{place}"\n'

    def test_unquoted_name_search_order(self):
        """stdlike أولاً، ثم مجلد الملف، ثم libraries/ في جذر المشروع، ثم MEEM_PATH."""
        main = self.write("project/main.meem", 'import unit\nprint(from_ayn())\n')
        self.write("shared/unit.meem", self.source("MEEM_PATH"))

        code, _, err = self.run_compiler(main)
        self.assertEqual(code, 2)                           # لا شيء في المستويات الثلاثة الأولى ولا MEEM_PATH
        self.assertIn("the module 'unit' does not exist", err)
        self.assertIn("libraries/unit.meem", err)

        code, out, _ = self.run_compiler(main, meem_path=self.shared)
        self.assertEqual((code, out), (0, "MEEM_PATH\n"))

        self.write("project/libraries/unit.meem", self.source("libraries"))
        code, out, _ = self.run_compiler(main, meem_path=self.shared)
        self.assertEqual((code, out), (0, "libraries\n"))

        self.write("project/unit.meem", self.source("مجلد الملف"))
        code, out, _ = self.run_compiler(main, meem_path=self.shared)
        self.assertEqual((code, out), (0, "مجلد الملف\n"))

    def test_standard_library_wins_and_warns_about_local_file(self):
        main = self.write("project/main.meem", 'import unit\nprint(from_ayn())\n')
        self.write("stdlike/unit.meem", self.source("stdlike"))
        self.write("project/unit.meem", self.source("مجلد الملف"))
        code, out, err = self.run_compiler(main)
        self.assertEqual((code, out), (0, "stdlike\n"))
        self.assertIn("is a standard module's name", err)
        self.assertIn('import "unit"', err)                 # التحذير يقترح الاستيراد المقتبس

        # المقتبس يصل إلى ملف المستخدم
        quoted = self.write("project/quoted.meem", 'import "unit"\nprint(from_ayn())\n')
        code, out, err = self.run_compiler(quoted)
        self.assertEqual((code, out, err), (0, "مجلد الملف\n", ""))

    def test_standard_name_duplicated_in_project_or_path_is_an_error(self):
        main = self.write("project/main.meem", 'import unit\nprint(from_ayn())\n')
        self.write("stdlike/unit.meem", self.source("stdlike"))
        self.write("shared/unit.meem", self.source("MEEM_PATH"))
        code, _, err = self.run_compiler(main, meem_path=self.shared)
        self.assertEqual(code, 2)
        self.assertIn("is a standard module's name, and the project has a file with the same name", err)

        os.remove(self.path("shared", "unit.meem"))
        self.write("project/libraries/unit.meem", self.source("libraries"))
        code, _, err = self.run_compiler(main)
        self.assertEqual(code, 2)
        self.assertIn("libraries/unit.meem", err)

    def test_library_search_is_relative_to_each_file(self):
        """ملف في مجلد sub يستورد جاره باسمه، ومكتبات/ تُحسب من جذر المشروع لا من مجلده."""
        main = self.write("project/main.meem", 'import "sub/middle"\nprint(describe())\n')
        self.write("project/sub/middle.meem",
                   'import neighbor\nimport shared_unit\nfunc describe() str:\n    return from_neighbor() + "+" + from_shared_unit()\n')
        self.write("project/sub/neighbor.meem", 'func from_neighbor() str:\n    return "neighbor"\n')
        self.write("project/libraries/shared_unit.meem", 'func from_shared_unit() str:\n    return "shared_unit"\n')
        code, out, _ = self.run_compiler(main)
        self.assertEqual((code, out), (0, "neighbor+shared_unit\n"))

    def test_check_json_names_the_file_of_each_diagnostic(self):
        main = self.write("project/main.meem", 'import unit\nprint(double(not_defined))\n')
        self.write("project/unit.meem", 'func double(x i64) i64:\n    return x * 2\nodd = [1, 2\n')
        code, out, _ = self.run_compiler(main, "--check", "--json")
        result = json.loads(out)
        self.assertEqual((code, result["version"], result["file"], result["ok"]), (2, 3, "main.meem", False))
        self.assertEqual([d["file"] for d in result["diagnostics"]], ["unit.meem"])    # الخطأ النحوي في المستورَد

        self.write("project/unit.meem", 'func double(x i64) i64:\n    return x * 2\n')
        code, out, _ = self.run_compiler(main, "--check", "--json")
        result = json.loads(out)
        self.assertEqual([(d["file"], d["line"]) for d in result["diagnostics"]], [("main.meem", 2)])

        # الفحص من الإدخال القياسي: الاستيراد يُحل نسبةً إلى مسار الاسم الممرَّر
        code, out, _ = self.run_compiler("--check", "--json", "--stdin", main,
                                         stdin='import unit\nprint(double(4))\n')
        result = json.loads(out)
        self.assertEqual((code, result["ok"], result["diagnostics"]), (0, True, []))

    def test_single_file_messages_keep_their_format(self):
        main = self.write("project/only.meem", 'print(not_defined)\n')
        code, out, err = self.run_compiler(main)
        self.assertEqual((code, out), (2, ""))              # خطأ الترجمة على stderr، ولا شيء على stdout
        self.assertRegex(err, r"\[semantic error E\d{4}\] line 1:7 - ")
        self.assertNotIn("whyd.m:", err)

    def test_list_module_describes_public_definitions(self):
        self.write("stdlike/geometry.meem", (
            "## نسبة محيط الدائرة إلى قطرها.\n"
            'const pi = 3.14159\n'
            'private const sry = 1\n'
            "## a point on the plane.\n"
            'struct point:\n    x f64\n    y f64 = 0\n'
            "## مساحة الدائرة.\n## مثال: area(1.0)  ←  3.14159\n"
            'func area(half_qtr f64) f64:\n    return pi * half_qtr * half_qtr\n'
            'private func msaadh() i64:\n    return sry\n'
        ))
        code, out, _ = self.run_compiler("--list-module", "geometry", "--json", cwd=self.project)
        self.assertEqual(code, 0, out)
        info = json.loads(out)
        self.assertEqual((info["module"], info["standard"]), ("geometry", True))
        self.assertEqual([f["name"] for f in info["functions"]], ["area"])
        function = info["functions"][0]
        self.assertEqual(function["usage"], "area(half_qtr f64)")
        self.assertEqual((function["returns"], function["summary"]), ("f64", "مساحة الدائرة."))
        self.assertEqual(function["doc"][1], "مثال: area(1.0)  ←  3.14159")
        self.assertEqual([(c["name"], c["type"]) for c in info["constants"]], [("pi", "f64")])
        self.assertEqual(info["structs"][0]["fields"], [
            {"name": "x", "type": "f64", "has_default": False},
            {"name": "y", "type": "f64", "has_default": True},
        ])

        code, out, _ = self.run_compiler("--list-module", "no_such", "--json", cwd=self.project)
        self.assertEqual(code, 2)
        self.assertIn("does not exist", out)

    def test_emit_ir_and_debug_mem_with_several_files(self):
        main = self.write("project/main.meem", 'import unit\nm = slot(4)\nprint(deref(m) + double(1))\n')
        self.write("project/unit.meem",
                   'func double(x i64) i64:\n    return x * 2\nfunc slot(x i64) pointer[i64]:\n    return new(x)\n')
        code, out, _ = self.run_compiler(main, "--emit-ir")
        self.assertEqual((code, out), (0, "6\n"))
        with open(self.path("project", "main.ll"), encoding="utf-8") as f:
            ir_text = f.read()
        self.assertIn("double", ir_text)                      # دالة الوحدة المستوردة في وحدة LLVM نفسها
        self.assertFalse(os.path.exists(self.path("project", "unit.ll")))

        code, out, err = self.run_compiler(main, "--debug-mem")
        self.assertEqual((code, out), (0, "6\n"))
        self.assertIn("[memory] slots not freed: 1 of 1", err)
        self.assertIn("unit.meem, line 4: pointer[i64] × 1", err)    # موضع الإنشاء بملفه

    def test_backslash_in_quoted_path(self):
        main = self.write("project/main.meem", 'import "sub\\\\unit"\nprint(from_ayn())\n')
        self.write("project/sub/unit.meem", self.source("a sub folder"))
        code, out, _ = self.run_compiler(main)
        self.assertEqual((code, out), (0, "a sub folder\n"))

    def test_fix_rewrites_only_the_main_file(self):
        main = self.write("project/main.meem", 'import unit\nq = []\nappend(q, value())\nprint(q)\n')
        library = self.write("project/unit.meem", 'buffer = []\nfunc value() i64:\n    return 7\n')
        code, out, _ = self.run_compiler(main, "--fix")
        self.assertEqual(code, 0, out)
        with open(self.path("project", "main_fixed.meem"), encoding="utf-8") as f:
            self.assertEqual(f.read(), 'import unit\nq list[i64] = []\nappend(q, value())\nprint(q)\n')
        with open(library, encoding="utf-8") as f:
            self.assertIn("buffer = []", f.read())            # الملف المستورد لم يُمسّ


if __name__ == "__main__":
    unittest.main()
