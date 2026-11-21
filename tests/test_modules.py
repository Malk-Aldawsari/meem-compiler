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
        self.project = self.path("مشروع")
        self.standard = self.path("قياسية")
        self.shared = self.path("مشتركة")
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
        return f'func mn_ayn() str:\n    return "{place}"\n'

    def test_unquoted_name_search_order(self):
        """القياسية أولاً، ثم مجلد الملف، ثم مكتبات/ في جذر المشروع، ثم MEEM_PATH."""
        main = self.write("مشروع/رئيسي.م", "import whdh\natba(mn_ayn())\n")
        self.write("مشتركة/وحده.م", self.source("MEEM_PATH"))

        code, _, err = self.run_compiler(main)
        self.assertEqual(code, 2)                           # لا شيء في المستويات الثلاثة الأولى ولا MEEM_PATH
        self.assertIn("الوحدة 'وحده' غير موجودة", err)
        self.assertIn("مكتبات/وحده.م", err)

        code, out, _ = self.run_compiler(main, meem_path=self.shared)
        self.assertEqual((code, out), (0, "MEEM_PATH\n"))

        self.write("مشروع/مكتبات/وحده.م", self.source("مكتبات"))
        code, out, _ = self.run_compiler(main, meem_path=self.shared)
        self.assertEqual((code, out), (0, "مكتبات\n"))

        self.write("مشروع/وحده.م", self.source("مجلد الملف"))
        code, out, _ = self.run_compiler(main, meem_path=self.shared)
        self.assertEqual((code, out), (0, "مجلد الملف\n"))

    def test_standard_library_wins_and_warns_about_local_file(self):
        main = self.write("مشروع/رئيسي.م", "import whdh\natba(mn_ayn())\n")
        self.write("قياسية/وحده.م", self.source("القياسية"))
        self.write("مشروع/وحده.م", self.source("مجلد الملف"))
        code, out, err = self.run_compiler(main)
        self.assertEqual((code, out), (0, "القياسية\n"))
        self.assertIn("اسم وحدة قياسية", err)
        self.assertIn('import "وحده"', err)                 # التحذير يقترح الاستيراد المقتبس

        # المقتبس يصل إلى ملف المستخدم
        quoted = self.write("مشروع/مقتبس.م", 'import "وحده"\natba(mn_ayn())\n')
        code, out, err = self.run_compiler(quoted)
        self.assertEqual((code, out, err), (0, "مجلد الملف\n", ""))

    def test_standard_name_duplicated_in_project_or_path_is_an_error(self):
        main = self.write("مشروع/رئيسي.م", "import whdh\natba(mn_ayn())\n")
        self.write("قياسية/وحده.م", self.source("القياسية"))
        self.write("مشتركة/وحده.م", self.source("MEEM_PATH"))
        code, _, err = self.run_compiler(main, meem_path=self.shared)
        self.assertEqual(code, 2)
        self.assertIn("اسم وحدة قياسية، وفي المشروع ملف بالاسم نفسه", err)

        os.remove(self.path("مشتركة", "وحده.م"))
        self.write("مشروع/مكتبات/وحده.م", self.source("مكتبات"))
        code, _, err = self.run_compiler(main)
        self.assertEqual(code, 2)
        self.assertIn("مكتبات/وحده.م", err)

    def test_library_search_is_relative_to_each_file(self):
        """ملف في مجلد فرعي يستورد جاره باسمه، ومكتبات/ تُحسب من جذر المشروع لا من مجلده."""
        main = self.write("مشروع/رئيسي.م", 'import "فرعي/وسيط"\natba(describe())\n')
        self.write("مشروع/فرعي/وسيط.م",
                   'import jar\nastwrd aamh\ndalh describe() str:\n    return mn_aljar() + "+" + mn_alaamh()\n')
        self.write("مشروع/فرعي/جار.م", 'func mn_aljar() str:\n    return "جار"\n')
        self.write("مشروع/مكتبات/عامه.م", 'func mn_alaamh() str:\n    return "عامه"\n')
        code, out, _ = self.run_compiler(main)
        self.assertEqual((code, out), (0, "جار+عامه\n"))

    def test_check_json_names_the_file_of_each_diagnostic(self):
        main = self.write("مشروع/رئيسي.م", "import whdh\natba(double(not_defined))\n")
        self.write("مشروع/وحده.م", "func double(x i64) i64:\n    return x * 2\nghryb = [1, 2\n")
        code, out, _ = self.run_compiler(main, "--check", "--json")
        result = json.loads(out)
        self.assertEqual((code, result["version"], result["file"], result["ok"]), (2, 3, "رئيسي.م", False))
        self.assertEqual([d["file"] for d in result["diagnostics"]], ["وحده.م"])    # الخطأ النحوي في المستورَد

        self.write("مشروع/وحده.م", "func double(x i64) i64:\n    return x * 2\n")
        code, out, _ = self.run_compiler(main, "--check", "--json")
        result = json.loads(out)
        self.assertEqual([(d["file"], d["line"]) for d in result["diagnostics"]], [("رئيسي.م", 2)])

        # الفحص من الإدخال القياسي: الاستيراد يُحل نسبةً إلى مسار الاسم الممرَّر
        code, out, _ = self.run_compiler("--check", "--json", "--stdin", main,
                                         stdin="import whdh\natba(double(4))\n")
        result = json.loads(out)
        self.assertEqual((code, result["ok"], result["diagnostics"]), (0, True, []))

    def test_single_file_messages_keep_their_format(self):
        main = self.write("مشروع/وحيد.م", "print(not_defined)\n")
        code, out, err = self.run_compiler(main)
        self.assertEqual((code, out), (2, ""))              # خطأ الترجمة على stderr، ولا شيء على stdout
        self.assertRegex(err, r"\[خطأ دلالي E\d{4}\] سطر 1:6 - ")
        self.assertNotIn("وحيد.م:", err)

    def test_list_module_describes_public_definitions(self):
        self.write("قياسية/هندسه.م", (
            "## نسبة محيط الدائرة إلى قطرها.\n"
            "const pi = 3.14159\n"
            "خاص ثابت سري = 1\n"
            "## نقطة في المستوي.\n"
            "struct point:\n    x f64\n    y f64 = 0\n"
            "## مساحة الدائرة.\n## مثال: مساحه(1.0)  ←  3.14159\n"
            "func msahh(half_qtr f64) f64:\n    return pi * half_qtr * half_qtr\n"
            "خاص داله مساعده() عدد64:\n    ارجع سري\n"
        ))
        code, out, _ = self.run_compiler("--list-module", "هندسه", "--json", cwd=self.project)
        self.assertEqual(code, 0, out)
        info = json.loads(out)
        self.assertEqual((info["module"], info["standard"]), ("هندسه", True))
        self.assertEqual([f["name"] for f in info["functions"]], ["مساحه"])
        function = info["functions"][0]
        self.assertEqual(function["usage"], "مساحه(نصف_قطر كسر64)")
        self.assertEqual((function["returns"], function["summary"]), ("f64", "مساحة الدائرة."))
        self.assertEqual(function["doc"][1], "مثال: مساحه(1.0)  ←  3.14159")
        self.assertEqual([(c["name"], c["type"]) for c in info["constants"]], [("باي", "f64")])
        self.assertEqual(info["structs"][0]["fields"], [
            {"name": "س", "type": "f64", "has_default": False},
            {"name": "ص", "type": "f64", "has_default": True},
        ])

        code, out, _ = self.run_compiler("--list-module", "لا_وجود", "--json", cwd=self.project)
        self.assertEqual(code, 2)
        self.assertIn("غير موجودة", out)

    def test_emit_ir_and_debug_mem_with_several_files(self):
        main = self.write("مشروع/رئيسي.م", "import whdh\nm = slot(4)\natba(deref(m) + double(1))\n")
        self.write("مشروع/وحده.م",
                   "func double(x i64) i64:\n    return x * 2\ndalh slot(x i64) pointer[i64]:\n    return new(x)\n")
        code, out, _ = self.run_compiler(main, "--emit-ir")
        self.assertEqual((code, out), (0, "6\n"))
        with open(self.path("مشروع", "رئيسي.ll"), encoding="utf-8") as f:
            ir_text = f.read()
        self.assertIn("ضاعف", ir_text)                      # دالة الوحدة المستوردة في وحدة LLVM نفسها
        self.assertFalse(os.path.exists(self.path("مشروع", "وحده.ll")))

        code, out, err = self.run_compiler(main, "--debug-mem")
        self.assertEqual((code, out), (0, "6\n"))
        self.assertIn("[ذاكرة] خانات لم تُحرَّر: 1 من 1", err)
        self.assertIn("وحده.م، سطر 4: مؤشر[عدد64] × 1", err)    # موضع الإنشاء بملفه

    def test_backslash_in_quoted_path(self):
        main = self.write("مشروع/رئيسي.م", 'import "فرعي\\\\وحده"\natba(mn_ayn())\n')
        self.write("مشروع/فرعي/وحده.م", self.source("مجلد فرعي"))
        code, out, _ = self.run_compiler(main)
        self.assertEqual((code, out), (0, "مجلد فرعي\n"))

    def test_fix_rewrites_only_the_main_file(self):
        main = self.write("مشروع/رئيسي.م", "import whdh\nq = []\nadf(q, value())\natba(q)\n")
        library = self.write("مشروع/وحده.م", "مخزن = []\nداله قيمه() عدد64:\n    ارجع 7\n")
        code, out, _ = self.run_compiler(main, "--fix")
        self.assertEqual(code, 0, out)
        with open(self.path("مشروع", "رئيسي_مصحح.م"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "import whdh\nq list[i64] = []\nadf(q, value())\natba(q)\n")
        with open(library, encoding="utf-8") as f:
            self.assertIn("مخزن = []", f.read())            # الملف المستورد لم يُمسّ


if __name__ == "__main__":
    unittest.main()
