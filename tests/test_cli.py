# my_compiler/tests/test_cli.py
"""
واجهة سطر الأوامر كأداة مستقلة: تعمل من أي مجلد، بمسارات نسبية وبمسارات فيها فراغ، برموز خروج ثابتة،
وخرجها المنظّم يطابق عقد الأدوات (docs/tools-contract.md).
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "مجلد فيه فراغ")
        os.makedirs(os.path.join(self.root, "مشروع", "فرعي"))
        os.makedirs(os.path.join(self.root, "مكان آخر"))
        self.write("مشروع/رئيسي.م", 'import "فرعي/وحده"\natba(double(21))\n')
        self.write("مشروع/فرعي/وحده.م", "func double(x i64) i64:\n    return x * 2\n")

    def tearDown(self):
        self.tmp.cleanup()

    def path(self, relative):
        return os.path.join(self.root, *relative.split("/"))

    def write(self, relative, text):
        with open(self.path(relative), "w", encoding="utf-8") as f:
            f.write(text)
        return self.path(relative)

    def meem(self, *args, cwd=None, stdin=""):
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT)
        env.pop("MEEM_PATH", None)
        proc = subprocess.run(
            [sys.executable, "-m", "my_compiler.main", *args],
            input=stdin.encode("utf-8"), capture_output=True, cwd=cwd or self.root, env=env, timeout=60,
        )
        return proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8")

    # ------------------------------------------------------------ المسارات

    def test_runs_from_any_directory_with_relative_and_spaced_paths(self):
        """مسار الملف نسبي للمجلد الحالي؛ والاستيراد داخله نسبي لمجلد الملف لا للمجلد الحالي."""
        expected = (0, "42\n", "")
        self.assertEqual(self.meem(self.path("مشروع/رئيسي.م"), cwd=self.path("مكان آخر")), expected)    # مسار كامل
        self.assertEqual(self.meem("../مشروع/رئيسي.م", cwd=self.path("مكان آخر")), expected)             # نسبي للأعلى
        self.assertEqual(self.meem("رئيسي.م", cwd=self.path("مشروع")), expected)                         # من مجلده
        self.assertEqual(self.meem("مشروع/رئيسي.م", cwd=self.root), expected)                            # من الأب
        self.assertEqual(self.meem("../رئيسي.م", cwd=self.path("مشروع/فرعي")), expected)                 # من مجلد المستورَد

    def test_generated_files_go_beside_the_source(self):
        code, _, _ = self.meem("../مشروع/رئيسي.م", "--emit-ir", cwd=self.path("مكان آخر"))
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(self.path("مشروع/رئيسي.ll")))
        self.assertEqual(os.listdir(self.path("مكان آخر")), [])

    def test_emit_ir_to_an_explicit_path_and_out_of_a_read_only_folder(self):
        target = self.path("مكان آخر/خرج.ll")
        code, out, err = self.meem("مشروع/رئيسي.م", f"--emit-ir={target}")
        self.assertEqual((code, out, err), (0, "42\n", ""))
        self.assertTrue(os.path.getsize(target) > 100)
        self.assertFalse(os.path.exists(self.path("مشروع/رئيسي.ll")))
        self.assertEqual(self.meem("مشروع/رئيسي.م", "--emit-ir=")[0], 1)
        # مجلد المصدر للقراءة فقط: الملف في المجلد المؤقت للنظام، ومساره على stderr
        folder = self.path("مشروع")
        os.chmod(folder, 0o555)
        try:
            code, out, err = self.meem("مشروع/رئيسي.م", "--emit-ir")
        finally:
            os.chmod(folder, 0o755)
        moved = os.path.join(tempfile.gettempdir(), "رئيسي.ll")
        self.addCleanup(lambda: os.path.exists(moved) and os.unlink(moved))
        self.assertEqual((code, out), (0, "42\n"))
        self.assertIn(moved, err)
        self.assertTrue(os.path.exists(moved))
        self.assertFalse(os.path.exists(self.path("مشروع/رئيسي.ll")))

    def test_self_test_reports_one_line(self):
        code, out, err = self.meem("--self-test")
        self.assertEqual((code, err), (0, ""))
        self.assertRegex(out, r"^meem \d+\.\d+\.\d+(\+[0-9a-f]{7}(\.dirty)?)?: الفحص الذاتي نجح \(4 فحوص في [\d.]+ ث\)\n$")

    def test_self_test_names_the_failing_step(self):
        """تثبيت معطوب (يُحاكى بأمر يفشل دائماً بدل المجمّع): رمز الخروج 1 والرسالة تسمّي الخطوة والسبب."""
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT)
        script = ("import sys\nfrom my_compiler import main\n"
                  "main.self_command = lambda: ([sys.executable, '-c', 'import sys; sys.exit(7)'], {})\n"
                  "sys.argv = ['meem', '--self-test']\nmain.run()\n")
        proc = subprocess.run([sys.executable, "-c", script], capture_output=True, cwd=self.root, env=env, timeout=120)
        out = proc.stderr.decode("utf-8")
        self.assertEqual((proc.returncode, proc.stdout), (1, b""))          # الفشل تشخيص: على stderr
        self.assertIn("meem: الفحص الذاتي فشل عند «ترجمة برنامج وتشغيله»", out)
        self.assertIn("برمز 7", out)
        self.assertEqual(len(out.strip().splitlines()), 1)

    # --------------------------------------------------------- --no-system (الملعب)

    def test_no_system_rejects_files_and_system_modules_even_from_imports(self):
        """--no-system: استيراد ملفات أو نظام من الملف الرئيسي أو من ملف يستورده خطأ ترجمة برمز 2، فحصاً وتشغيلاً."""
        self.write("مشروع/فرعي/وصول.م", 'import fs\ndalh aqra_secret() str:\n    return fs.read_file("/etc/passwd") iferr ""\n')
        main = self.write("مشروع/ملعب.م", 'import math\nastwrd "فرعي/وصول"\nastwrd os\natba(math.sqrt(4.0))\n')
        code, out, err = self.meem("--check", "--json", main, "--no-system")
        report = json.loads(out)
        self.assertEqual(code, 2)
        found = sorted((d["file"], d["line"], d["message"]) for d in report["diagnostics"])
        self.assertEqual(found, [
            (os.path.join("فرعي", "وصول.م"), 1, "الوحدة 'ملفات' ممنوعة بالخيار --no-system"),
            ("ملعب.م", 3, "الوحدة 'نظام' ممنوعة بالخيار --no-system"),
        ])
        code, out, err = self.meem(main, "--no-system")
        self.assertEqual((code, out), (2, ""))
        safe = self.write("مشروع/امن.م", "import math\nastwrd random\nashwayy.seed(1)\natba(math.sqrt(9.0))\n")
        self.assertEqual(self.meem(safe, "--no-system"), (0, "3.0\n", ""))
        self.assertEqual(self.meem(main)[0], 0)          # بلا الخيار: كما كان

    # --------------------------------------------------------- هيكل_سي يطابق مجمّع C للنظام

    def test_c_struct_sizes_match_the_system_c_compiler(self):
        """حجم_النوع على هيكل_سي يساوي sizeof في C (الحشو والمحاذاة والتداخل والمعبّأ)."""
        import shutil
        cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
        if cc is None:
            self.skipTest("لا مجمّع C على هذا الجهاز")
        # (اسم، حقول ميم، حقول C، معبّأ؟)
        cases = [
            ("ا", ["س عدد8"], "int8_t s;", False),
            ("ب", ["س عدد8", "ص عدد64"], "int8_t s; int64_t p;", False),
            ("ج", ["س عدد16", "ص عدد8", "ع عدد32"], "int16_t s; int8_t p; int32_t e;", False),
            ("د", ["س كسر32", "ص كسر64", "ع طبيعي8"], "float s; double p; uint8_t e;", False),
            ("ه", ["س مصفوفة[طبيعي8, 5]", "ص عدد32"], "uint8_t s[5]; int32_t p;", False),
            ("ك", ["س طبيعي8", "ص ب", "ع طبيعي16"], "uint8_t s; struct b p; uint16_t e;", False),
            ("ز", ["س مؤشر_خام", "ص طبيعي8", "ع مؤشر[ز]"], "void *s; uint8_t p; struct z *e;", False),
            ("ح", ["س مصفوفة[ج, 3]", "ص عدد8"], "struct j s[3]; int8_t p;", False),
            ("ط", ["س طبيعي8", "ص عدد64", "ع عدد16"], "uint8_t s; int64_t p; int16_t e;", True),
            ("ي", ["س طبيعي64", "ص طبيعي32", "ع ط"], "uint64_t s; uint32_t p; struct t e;", False),
        ]
        latin = {"ا": "a", "ب": "b", "ج": "j", "د": "d", "ه": "h", "ك": "k", "ز": "z", "ح": "hh", "ط": "t", "ي": "y"}
        meem_src, c_src, names = [], ["#include <stdio.h>", "#include <stdint.h>"], []
        for name, fields, c_fields, packed in cases:
            meem_src.append(("cstruct packed " if packed else "cstruct ") + name + ":")
            meem_src += ["    " + f for f in fields]
            attr = " __attribute__((packed))" if packed else ""
            c_src.append(f"struct{attr} {latin[name]} {{ {c_fields} }};")
            names.append(name)
        meem_src.append("print(" + ', " ", '.join(f"حجم_النوع({n})" for n in names) + ")")
        c_src.append("int main(void) { printf(\"" + " ".join(["%zu"] * len(names)) + "\\n\", "
                     + ", ".join(f"sizeof(struct {latin[n]})" for n in names) + "); return 0; }")
        source = self.write("احجام.م", "\n".join(meem_src) + "\n")
        c_file = self.write("sizes.c", "\n".join(c_src) + "\n")
        exe = self.path("sizes")
        subprocess.run([cc, c_file, "-o", exe], check=True, capture_output=True, timeout=60)
        expected = subprocess.run([exe], check=True, capture_output=True, timeout=10).stdout.decode()
        self.assertEqual(self.meem(source), (0, expected, ""))

    # --------------------------------------------------------- meem build

    def linker_available(self):
        from .. import build
        try:
            return build.find_linker()[0]
        except build.BuildError:
            return None

    def test_build_makes_a_standalone_executable_that_behaves_like_the_direct_run(self):
        kind = self.linker_available()
        if kind is None:
            self.skipTest("لا رابط على هذا الجهاز (لا build/toolchain ولا cc)")
        source = self.write("مشروع/مبني.م", (
            'import "فرعي/وحده"\n'
            'اسم = اقرأ("")\n'
            'print("اهلا ", name, " ", double(21))\n'
            'س = 0\nاطبع(1 / س)\n'))
        direct = self.meem(source, stdin="زيد\n")
        self.assertEqual(direct[0], 3)
        output = self.path("مكان آخر/برنامج مبني")
        code, out, err = self.meem("build", source, "-o", output, "--json")
        result = json.loads(out)
        self.assertEqual((code, result["ok"], result["version"]), (0, True, 1))
        self.assertEqual(result["build"]["output"], output)
        self.assertEqual((result["build"]["object"], result["build"]["libraries"]), (False, []))
        self.assertEqual(result["build"]["static"], kind == "mold")
        # الملف الناتج يعمل وحده ببيئة فارغة ومن أي مجلد: الناتج ورمز الخروج ورسالة خطأ التشغيل كالتشغيل المباشر
        ran = subprocess.run([output], input="زيد\n".encode("utf-8"), capture_output=True,
                             cwd=self.tmp.name, env={}, timeout=60)
        self.assertEqual((ran.returncode, ran.stdout.decode("utf-8"), ran.stderr.decode("utf-8")), direct)
        # الاسم الافتراضي: اسم المصدر بلا امتداده بجواره
        self.assertEqual(self.meem("build", source)[0], 0)
        self.assertTrue(os.access(self.path("مشروع/مبني"), os.X_OK))

    def test_build_accepts_a_user_declaration_of_a_c_function_the_compiler_also_uses(self):
        """
        الملف المبني يشغّل البرنامج في خيط بـ pthread_create (target_os.emit_startup)؛ وتصريح المستخدم بالاسم نفسه بتوقيعه
        كان خطأً داخلياً (i8* != i64*). docs/design-concurrency.md القسم 9.5، العمل 1.
        """
        if self.linker_available() is None:
            self.skipTest("لا رابط على هذا الجهاز")
        source = os.path.join(os.path.dirname(os.path.abspath(__file__)), "programs", "خارجي", "خيوط_pthread.م")
        direct = self.meem(source)
        self.assertEqual(direct, (0, "بقفل: 200000 (0)\n", ""))
        output = self.path("خيوط")
        self.assertEqual(self.meem("build", source, "-o", output)[0], 0)
        ran = subprocess.run([output], capture_output=True, env={}, timeout=60)
        self.assertEqual((ran.returncode, ran.stdout.decode("utf-8"), ran.stderr.decode("utf-8")), direct)

    def test_build_options_and_errors(self):
        if self.linker_available() is None:
            self.skipTest("لا رابط على هذا الجهاز")
        good = self.write("مشروع/سليم.م", 'print("تم")\n')
        bad = self.write("مشروع/خطأ.م", "print(not_defined)\n")
        # --emit-obj: ملف كائني بلا ربط
        code, out, _ = self.meem("build", good, "--emit-obj", "-o", self.path("مكان آخر/كائن"), "--json")
        built = json.loads(out)["build"]
        self.assertEqual((code, built["object"], built["output"]), (0, True, self.path("مكان آخر/كائن.o")))
        self.assertGreater(os.path.getsize(built["output"]), 500)
        # خطأ ترجمة: رمز 2، لا ملف، والتشخيص بصيغة --check --json
        target = self.path("مكان آخر/لا_يُبنى")
        code, out, _ = self.meem("build", bad, "-o", target, "--json")
        result = json.loads(out)
        self.assertEqual((code, result["ok"], result["build"]), (2, False, None))
        self.assertEqual(result["diagnostics"][0]["line"], 1)
        self.assertFalse(os.path.exists(target))
        self.assertEqual(self.meem("build", bad, "-o", target)[0], 2)
        # أخطاء الاستعمال: رمز 1
        self.assertEqual(self.meem("build")[0], 1)
        self.assertEqual(self.meem(good, "-o", target)[0], 1)                   # خيار بناء بلا build
        self.assertEqual(self.meem("build", good, "--static", "--dynamic")[0], 1)
        code, out, err = self.meem("build", good, "-o", good)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("ملف المصدر نفسه", err)
        code, _, err = self.meem("build", good, "--target", "لا-هدف")
        self.assertEqual(code, 2)
        self.assertIn("هدف غير معروف", err)

    def test_build_optimized_gives_the_same_output(self):
        if self.linker_available() is None:
            self.skipTest("لا رابط على هذا الجهاز")
        source = self.write("مشروع/حساب.م", (
            'func fyb(n i64) i64:\n    if n < 2:\n        return n\n    return fyb(n - 1) + fyb(n - 2)\n'
            'ق قاموس[نص, عدد64] = {}\nلكل ع في مدى(0, 50):\n    ق["م" + نص(ع)] = فيب(ع % 15)\n'
            'print(q["م49"], " ", len(q), " ", 7 / 2, " ", 1.0 / 3.0)\ns = [1, 2]\natba(x[5])\n'))
        direct = self.meem(source)
        self.assertEqual(direct[0], 3)                      # خطأ الحدود يبقى خطأ تشغيل برسالته
        results = []
        for options in (["-O0"], [], ["--cpu=native"]):
            target = self.path("مشروع/حساب_مبني")
            code, out, _ = self.meem("build", source, "-o", target, "--json", *options)
            self.assertEqual(code, 0, out)
            self.assertEqual(json.loads(out)["build"]["optimized"], options != ["-O0"])     # O2 افتراضياً منذ 0.6.0
            ran = subprocess.run([target], capture_output=True, timeout=60)
            results.append((ran.returncode, ran.stdout.decode("utf-8"), ran.stderr.decode("utf-8")))
        for result in results:
            self.assertEqual(result, direct)
        code, _, err = self.meem(source, "-O0")             # -O0 خيار بناء
        self.assertEqual(code, 1)
        self.assertIn("تأتي مع build", err)

    # ------------------------------------------------------------ الترميز
    BAD_SOURCE = 'س = "'.encode("utf-8") + "مرحبا".encode("cp1256") + '"\nاطبع(س)\n'.encode("utf-8")

    def run_bytes(self, args, stdin=b""):
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT)
        proc = subprocess.run([sys.executable, "-m", "my_compiler.main", *args], input=stdin, capture_output=True,
                              cwd=self.root, env=env, timeout=60)
        return proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8")

    def assert_encoding_diagnostic(self, out, name):
        result = json.loads(out)                            # سطر JSON صالح، لا تتبّع بايثون
        self.assertEqual((result["ok"], result["summary"]["errors"]), (False, 1))
        diagnostic = result["diagnostics"][0]
        self.assertEqual((diagnostic["phase"], diagnostic["severity"], diagnostic["line"], diagnostic["column"]),
                         ("lexical", "error", 1, 6))
        self.assertIn(f"الملف {name} ليس بترميز UTF-8", diagnostic["message"])
        self.assertIn("Windows-1256", diagnostic["hint"])

    def test_check_json_on_a_file_that_is_not_utf8_prints_a_json_diagnostic(self):
        path = self.path("مشروع/بترميز_اخر.م")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(self.BAD_SOURCE)
        code, out, err = self.run_bytes(["--check", "--json", path])
        self.assertEqual((code, err), (2, ""))
        self.assert_encoding_diagnostic(out, "بترميز_اخر.م")
        code, out, err = self.run_bytes(["--check", path])  # النص: على stderr كما كان
        self.assertEqual((code, out), (2, ""))
        self.assertIn("ليس بترميز UTF-8", err)

    def test_check_stdin_with_bytes_that_are_not_utf8_ends_cleanly(self):
        code, out, err = self.run_bytes(["--check", "--json", "--stdin", "محرر.م"], stdin=self.BAD_SOURCE)
        self.assertEqual((code, err), (2, ""))
        self.assertNotIn("Traceback", out + err)
        self.assert_encoding_diagnostic(out, "محرر.م")
        code, out, err = self.run_bytes(["--check", "--stdin", "محرر.م"], stdin=self.BAD_SOURCE)
        self.assertEqual((code, out), (2, ""))
        self.assertNotIn("Traceback", err)
        self.assertIn("ليس بترميز UTF-8", err)
        # والمدخل السليم بعده يعمل كما كان
        code, out, _ = self.run_bytes(["--check", "--json", "--stdin", "محرر.م"], stdin="print(1)\n".encode("utf-8"))
        self.assertEqual((code, json.loads(out)["ok"]), (0, True))

    def test_list_options_is_the_parser_table(self):
        code, out, err = self.meem("--list-options", "--json")
        self.assertEqual((code, err), (0, ""))
        info = json.loads(out)
        names = [o["name"] for o in info["options"]]
        self.assertEqual(len(names), len(set(names)))
        for wanted in ("--check", "--json", "-o", "-O", "--", "--list-options", "--emit-ir", "--overlay"):
            self.assertIn(wanted, names)
        by_name = {o["name"]: o for o in info["options"]}
        self.assertEqual((by_name["-O"]["scope"], by_name["-O"]["since"], by_name["-O"]["takes_value"]), ("build", "0.5.2", False))
        self.assertTrue(by_name["--emit-ir"]["value_optional"] and by_name["--overlay"]["repeatable"])
        for option in info["options"]:
            self.assertTrue(option["description"])
            self.assertIn(option["scope"], ("run", "build", "check", "tool", "any"))
        # كل خيار في القائمة يقبله المحلل، وما ليس فيها خطأ استعمال
        self.assertEqual(self.meem("--خيار-ليس-في-القائمة")[0], 1)
        self.assertEqual(self.meem("--list-options")[0], 0)
        code, out, _ = self.meem("--list-keywords", "--json")
        self.assertTrue({"build-opt", "list-options"} <= set(json.loads(out)["features"]))

    def test_build_with_debug_mem_reports_like_the_direct_run(self):
        if self.linker_available() is None:
            self.skipTest("لا رابط على هذا الجهاز")
        source = self.write("مشروع/ذاكرة.م", "م = جديد(5)\nن = م\nحرر(م)\nحرر(ن)\n")
        direct = self.meem(source, "--debug-mem")
        output = self.path("مكان آخر/ذاكرة")
        self.assertEqual(self.meem("build", source, "-o", output, "--debug-mem")[0], 0)
        ran = subprocess.run([output], capture_output=True, env={}, timeout=60)
        self.assertEqual((ran.returncode, ran.stderr.decode("utf-8")), (direct[0], direct[2]))
        self.assertIn("تحرير مزدوج", direct[2])

    # --------------------------------------------------------- الصيغ المُزالة (كانت مهجورة حتى 0.7)

    # برنامج يستعمل كل صيغة أُزيلت في 0.8.0 مرة: سطر كل خطأ
    OLD_FORMS = (
        "struct point:\n"
        "    س\n"                        # 2  حقل بلا نوع
        "    ص = 2.5\n"                  # 3  حقل بلا نوع (بقيمة افتراضية)
        "م[3] = [1, 2, 3]\n"             # 4  تعريف المصفوفة القديم
        "ق = []\n"                       # 5  قائمة فارغة بلا نوع
        "append(q, 7)\n"
        "ن = نقطة(1)\n"
        'print(m, " ", n.y, " ", q)\n'
    )

    def test_removed_forms_are_errors_that_fix_rewrites(self):
        old = self.write("مشروع/قديم.م", self.OLD_FORMS)
        code, out, _ = self.meem("--check", "--json", old)
        result = json.loads(out)
        self.assertEqual((code, result["ok"]), (2, False))
        self.assertEqual([(d["line"], d["severity"]) for d in result["diagnostics"]],
                         [(2, "error"), (3, "error"), (4, "error"), (5, "error")])
        self.assertTrue(all("--fix" in d["hint"] for d in result["diagnostics"]))
        self.assertTrue(all("deprecated" not in d for d in result["diagnostics"]))
        self.assertEqual(result["summary"], {"errors": 4, "warnings": 0})
        self.assertEqual(self.meem(old)[:2], (2, ""))               # لا يُنفَّذ شيء
        # --fix يكتب البديل بالأنواع المستنتجة، فيعمل الملف المصحَّح بالمعنى القديم نفسه
        code, out, err = self.meem("--fix", old)
        self.assertEqual(code, 0, err)
        with open(self.path("مشروع/قديم_مصحح.م"), encoding="utf-8") as f:
            fixed = f.read()
        for line in ("    س عدد64", "    ص كسر64 = 2.5", "م مصفوفة[عدد64, 3] = [1, 2, 3]", "ق قائمة[عدد64] = []"):
            self.assertIn(line + "\n", fixed)
        self.assertEqual(self.meem(self.path("مشروع/قديم_مصحح.م"))[:2], (0, "[1, 2, 3] 2.5 [7]\n"))

    def test_removed_deprecation_options_are_usage_errors(self):
        clean = self.write("مشروع/حديث.م", 'print("أ" + "ب")\n')
        for option in ("--list-deprecated", "--deny-deprecated"):
            with self.subTest(option=option):
                self.assertEqual(self.meem(option, clean)[0], 1)
        code, out, _ = self.meem("--list-keywords", "--json")
        features = set(json.loads(out)["features"])
        self.assertFalse({"list-deprecated", "deny-deprecated"} & features)

    # --------------------------------------------------------- رموز الخروج

    def test_exit_codes(self):
        ok = self.write("مشروع/سليم.م", 'print("تم")\n')
        compile_error = self.write("مشروع/خطأ_ترجمة.م", "print(not_defined)\n")
        runtime_error = self.write("مشروع/خطأ_تشغيل.م", 'print("قبل")\ns = 0\natba(1 / x)\n')
        self.assertEqual(self.meem(ok)[0], 0)
        self.assertEqual(self.meem(compile_error)[0], 2)
        code, out, err = self.meem(runtime_error)
        self.assertEqual((code, out), (3, "قبل\n"))
        self.assertIn("القسمة على صفر", err)
        self.assertEqual(self.meem("--check", ok)[0], 0)
        self.assertEqual(self.meem("--check", compile_error)[0], 2)
        self.assertEqual(self.meem("--check", runtime_error)[0], 0)         # خطأ التشغيل لا يُكشف بالفحص
        self.assertEqual(self.meem(self.path("مشروع/لا_وجود.م"))[0], 1)     # ملف غير موجود
        self.assertEqual(self.meem()[0], 1)                                 # بلا ملف
        code, out, err = self.meem("--خيار_مجهول", ok)
        self.assertEqual((code, out), (1, ""))                              # أخطاء الاستعمال على stderr
        self.assertIn("خيار غير معروف", err)
        self.assertEqual(self.meem()[1], "")
        self.assertIn("يرجى تحديد الملف المصدر", self.meem()[2])
        self.assertEqual(self.meem("--overlay")[0], 1)                      # خيار بلا قيمته

    def test_version_and_help(self):
        code, out, err = self.meem("--version")
        self.assertEqual((code, err), (0, ""))
        # صيغة ثابتة تُقرأ آلياً: الإصدار، ثم +تجزئة الإيداع إن عُرفت، ثم ‎.dirty لشجرة معدَّلة
        self.assertRegex(out, r"^meem \d+\.\d+\.\d+(\+[0-9a-f]{7}(\.dirty)?)?\n$")
        code, out, _ = self.meem("--version", "--json")
        info = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(info["name"], "meem")
        self.assertIs(info["bundled"], False)
        self.assertEqual(f"meem {info['build']}\n", self.meem("--version")[1])
        self.assertRegex(info["version"], r"^\d+\.\d+\.\d+$")
        self.assertTrue(info["build"].startswith(info["version"]))
        self.assertIsInstance(info["dirty"], bool)
        if info["commit"]:
            self.assertEqual(info["build"].split("+")[1].split(".")[0], info["commit"][:7])
        for key in ("contract", "language_info", "check_json"):
            self.assertIsInstance(info[key], int)
        code, out, _ = self.meem("--help")
        self.assertEqual(code, 0)
        for text in ("--check", "--version", "رموز الخروج", "MEEM_PATH"):
            self.assertIn(text, out)
        self.assertEqual(self.meem("-h")[1], out)

    # --------------------------------------------------------- عقد الأدوات

    def test_check_json_lists_imports_files_and_related_positions(self):
        main = self.write("مشروع/فاحص.م", 'import "فرعي/وحده" as wh\nastwrd "فرعي/عامه"\natba(first(["نص"]))\n')
        self.write("مشروع/فرعي/عامه.م", "func first(q list) i64:\n    return q[0] + 1\n")
        code, out, _ = self.meem("--check", "--json", "مشروع/فاحص.م")
        result = json.loads(out)
        self.assertEqual((code, result["version"], result["ok"]), (2, 3, False))
        self.assertEqual(result["path"], main)
        self.assertEqual([(i["target"], i["alias"], i["quoted"], i["line"], i["standard"]) for i in result["imports"]],
                         [("فرعي/وحده", "وح", True, 1, False), ("فرعي/عامه", "عامه", True, 2, False)])
        self.assertEqual(result["imports"][0]["path"], self.path("مشروع/فرعي/وحده.م"))
        self.assertEqual([f["file"] for f in result["files"]], ["فرعي/وحده.م", "فرعي/عامه.م", "فاحص.م"])
        self.assertEqual([f["main"] for f in result["files"]], [False, False, True])
        diagnostic = result["diagnostics"][0]
        self.assertEqual((diagnostic["file"], diagnostic["path"], diagnostic["line"]), ("فاحص.م", main, 3))
        self.assertEqual(diagnostic["related"], [{
            "kind": "origin", "file": "فرعي/عامه.م", "path": self.path("مشروع/فرعي/عامه.م"), "line": 2, "column": 15,
        }])

    def test_use_before_shadowing_definition_names_the_definition(self):
        """اسم مستورَد استُعمل قبل تعريف محلي يحجبه: الرسالة تشرح الحجب، وrelated يشير إلى التعريف المحلي."""
        main = self.write("مشروع/حاجب.م", 'import "فرعي/عامه"\natba(first([1]))\ndalh first(q list) i64:\n    return 0\n')
        self.write("مشروع/فرعي/عامه.م", "func first(q list) i64:\n    return q[0] + 1\n")
        code, out, _ = self.meem("--check", "--json", "مشروع/حاجب.م")
        diagnostic = next(d for d in json.loads(out)["diagnostics"] if not d["advisory"])
        self.assertEqual((code, diagnostic["line"]), (2, 2))
        for text in ("يحجب", "في سطر 3", "عامه"):
            self.assertIn(text, diagnostic["message"])
        self.assertIn("عامه.اول", diagnostic["hint"])
        self.assertEqual(diagnostic["related"], [{
            "kind": "shadowing_definition", "file": "حاجب.م", "path": main, "line": 3, "column": 1,
        }])

    def test_overlay_replaces_unsaved_imported_file(self):
        """--overlay مسار=ملف: محتوى الملف المستورَد يُقرأ من ملف آخر (نسخة المحرر غير المحفوظة)."""
        main = self.path("مشروع/رئيسي.م")
        unsaved = self.write("مكان آخر/نسخة.txt", "func double(x str) str:\n    return x + x\n")
        code, out, _ = self.meem("--check", "--json", main)
        self.assertEqual((code, json.loads(out)["ok"]), (0, True))
        overlay = f"{self.path('مشروع/فرعي/وحده.م')}={unsaved}"
        code, out, _ = self.meem("--check", "--json", main, "--overlay", overlay)
        result = json.loads(out)
        self.assertEqual((code, result["ok"]), (2, False))                  # ضاعف(21) لم تعد تقبل عدداً
        self.assertIn("ضاعف", result["diagnostics"][0]["message"])
        # الصيغة الأخرى للخيار، والملف الرئيسي نفسه من الإدخال القياسي
        code, out, _ = self.meem("--check", "--json", "--stdin", main, f"--overlay={overlay}",
                                 stdin='import "فرعي/وحده"\natba(double("ا"))\n')
        self.assertEqual((code, json.loads(out)["ok"]), (0, True))
        # ملف مستورَد لم يُنشأ على القرص بعد
        new_file = self.write("مكان آخر/جديد.txt", "func jdydh() i64:\n    return 7\n")
        code, out, _ = self.meem("--check", "--json", "--stdin", main,
                                 "--overlay", f"{self.path('مشروع/جديد.م')}={new_file}",
                                 stdin="import new\natba(jdydh())\n")
        self.assertEqual((code, json.loads(out)["ok"]), (0, True))
        code, out, _ = self.meem("--check", main, "--overlay", "بلا_علامة_يساوي")
        self.assertEqual(code, 1)

    def test_list_modules(self):
        os.makedirs(self.path("مشروع/مكتبات"))
        self.write("مشروع/مكتبات/عامه.م", "const x = 1\n")
        code, out, _ = self.meem("--list-modules", "--json", "مشروع/رئيسي.م")
        result = json.loads(out)
        self.assertEqual((code, result["directory"]), (0, self.path("مشروع")))
        found = {(m["name"], m["origin"]) for m in result["modules"]}
        self.assertIn(("رئيسي", "local"), found)
        self.assertIn(("عامه", "project"), found)
        for module in result["modules"]:
            self.assertTrue(os.path.isabs(module["path"]))
            self.assertIn(module["origin"], ("standard", "local", "project", "path"))

    def test_list_module_error_is_json(self):
        code, out, _ = self.meem("--list-module", "لا_وجود", "--json", cwd=self.path("مشروع"))
        result = json.loads(out)
        self.assertEqual((code, result["ok"]), (2, False))
        self.assertIn("غير موجودة", result["diagnostics"][0]["message"])

    def test_main_file_must_have_the_meem_extension(self):
        """الملف الرئيسي بغير الامتداد .م خطأ E0435 (منذ 0.11.0) في التشغيل والفحص والبناء؛ و--stdin لا يتأثر."""
        for name in ("برنامج.txt", "بلا_امتداد", "برنامج.MEEM"):
            path = self.write(name, 'print("س")\n')
            code, out, err = self.meem(path)
            self.assertEqual((code, out), (2, ""), name)
            self.assertIn("E0435", err)
            code, out, _ = self.meem("--check", "--json", path)
            self.assertEqual((code, json.loads(out)["diagnostics"][0]["id"]), (2, "E0435"), name)
            self.assertEqual(self.meem("build", path)[0], 2, name)
        self.assertEqual(self.meem("--check", "--stdin", stdin='print("س")\n')[0], 0)

    def test_language_description_for_tools(self):
        code, out, _ = self.meem("--list-keywords", "--json")
        info = json.loads(out)
        self.assertEqual(code, 0)
        roles = {kw["word"]: kw["role"] for kw in info["keywords"]}
        self.assertEqual((roles["داله"], roles["استورد"], roles["خارجي"], roles["عام"], roles["باسم"]),
                         ("function_definition", "import", "extern_declaration", "global_declaration", "alias"))
        self.assertTrue(all(kw["role"] for kw in info["keywords"] + info["compound_keywords"]))
        contextual = {kw["word"] for kw in info["keywords"] if kw["contextual"]}
        # عام وخاص وتعداد واخطاء محجوزة منذ 0.11.0
        self.assertEqual(contextual, {"باسم", "بلا_فحص", "بلا_افتراضي", "هيكل_سي", "معبّأ"})
        self.assertIn("خارجي", roles)                                       # كلمة محجوزة
        self.assertIn("مؤشر_خام", [t["word"] for t in info["types"]])
        self.assertIn("عدد32", [t["word"] for t in info["extern_types"]])
        code, out, _ = self.meem("--list-types", "--json")
        types = json.loads(out)
        self.assertEqual(types["types"], info["types"])
        self.assertEqual(types["extern_types"], info["extern_types"])
        text = self.meem("--list-types")[1] + self.meem("--list-keywords")[1]
        for word in ("مؤشر_خام", "عدد32", "خارجي"):
            self.assertIn(word, text)

    # ------------------------------------------------------- سلوك التشغيل

    def test_debug_mem_is_silent_without_cells(self):
        plain = self.write("مشروع/بلا_خانات.م", 'print("تم")\n')
        self.assertEqual(self.meem(plain, "--debug-mem"), (0, "تم\n", ""))
        unused = self.write("مشروع/خانة_لا_تُنشأ.م", "if false:\n    m = new(1)\natba(1)\n")
        self.assertEqual(self.meem(unused, "--debug-mem"), (0, "1\n", ""))
        used = self.write("مشروع/خانة.م", "م = جديد(1)\nحرر(م)\n")
        self.assertIn("[ذاكرة]", self.meem(used, "--debug-mem")[2])

    def test_run_checks_only_called_functions_of_imported_files(self):
        """التشغيل يفحص الملف الرئيسي كاملاً والمستدعى فقط من الوحدات؛ --check يفحص كل شيء."""
        self.write("مشروع/فرعي/وحده.م",
                   'func double(x i64) i64:\n    return x * 2\ndalh no_tstdaa(x i64) i64:\n    return x + "نص"\n')
        main = self.path("مشروع/رئيسي.م")
        self.assertEqual(self.meem(main), (0, "42\n", ""))
        code, out, err = self.meem("--check", main)
        self.assertEqual(code, 0)
        self.assertIn("في دالة لم تُستدعَ", err)
        own = self.write("مشروع/ملفي.م", 'func no_tstdaa(x i64) i64:\n    return x + "نص"\natba(1)\n')
        self.assertIn("في دالة لم تُستدعَ", self.meem(own)[2])              # الملف الرئيسي يُفحص كاملاً دائماً


if __name__ == "__main__":
    unittest.main()
