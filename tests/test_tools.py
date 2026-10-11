# my_compiler/tests/test_tools.py
"""اختبارات خياري سطر الأوامر --strict و --fix (على نسخ في مجلد مؤقت)."""

import os
import subprocess
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

OLD_STYLE = '''م[3] = [1, 2, 3]    # مصفوفة قديمة
م[3] = [4, 5, 6]
ق = []
اسماء قائمة = []
ثابت د = {}
اضف(ق, 1)
اطبع(م, ق, اسماء, د)
هيكل لاعب:
    اسم
    صحه = 100   # نقاط
    اغراض = []
    موقع = [0.5, 1.5]
ل = لاعب("علي")
اطبع(ل)
'''

NEW_STYLE = '''م مصفوفة[عدد, 3] = [1, 2, 3]    # مصفوفة قديمة
م = [4, 5, 6]
ق قائمة[عدد] = []
اسماء قائمة[عدد] = []
ثابت د قاموس[نص, عدد] = {}
اضف(ق, 1)
اطبع(م, ق, اسماء, د)
هيكل لاعب:
    اسم نص
    صحه عدد = 100   # نقاط
    اغراض قائمة[عدد] = []
    موقع قائمة[كسر] = [0.5, 1.5]
ل = لاعب("علي")
اطبع(ل)
'''


def run(*args, cwd=PROJECT_ROOT, stdin=None):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT)
    proc = subprocess.run(
        [sys.executable, "-m", "my_compiler.main", *args],
        stdin=subprocess.DEVNULL if stdin is None else None, input=None if stdin is None else stdin.encode("utf-8"),
        capture_output=True, cwd=cwd, env=env, timeout=60,
    )
    return proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8")


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "قديم.م")
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(OLD_STYLE)

    def tearDown(self):
        self.tmp.cleanup()

    def test_strict_turns_warnings_into_errors(self):
        code, out, err = run(self.path)
        self.assertEqual(code, 0)
        self.assertIn("[تحذير دلالي]", err)
        self.assertIn("[4, 5, 6][1][]{}", out)

        code, out, err = run(self.path, "--strict")
        self.assertEqual(code, 2)                       # لم يُنفَّذ شيء
        self.assertEqual(out, "")                       # ناتج البرنامج نفسه لا يظهر، والخطأ على stderr
        self.assertIn("[خطأ دلالي]", err)
        self.assertIn("--strict", err)
        self.assertNotIn("[تحذير", err)

        code, out, _ = run(self.path, "--check", "--json", "--strict")
        self.assertEqual(code, 2)
        self.assertIn('"warnings": 0', out)

    def test_fix_writes_new_syntax_beside_the_original(self):
        code, out, _ = run(self.path, "--fix")
        self.assertEqual(code, 0)
        fixed_path = os.path.join(self.tmp.name, "قديم_مصحح.م")
        with open(fixed_path, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), NEW_STYLE)
        with open(self.path, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), OLD_STYLE)       # الأصل لم يُمسّ
        self.assertIn("بلا تحذيرات", out)

        # الملف المصحَّح يعمل مع --strict ويعطي ناتج الأصل نفسه
        code_fixed, out_fixed, _ = run(fixed_path, "--strict")
        _, out_original, _ = run(self.path)
        self.assertEqual((code_fixed, out_fixed), (0, out_original))

        # لا شيء يُصلح فيه بعدها، ولا يُكتب ملف جديد
        code, out, _ = run(fixed_path, "--fix")
        self.assertEqual(code, 0)
        self.assertIn("لا حاجة لإصلاح", out)
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "قديم_مصحح_مصحح.م")))

    def test_debug_mem_does_not_change_sound_programs(self):
        """برامج المؤشرات المرجعية تعطي الناتج ورمز الخروج نفسيهما مع --debug-mem (والتقرير على stderr)."""
        folder = os.path.join(PROJECT_ROOT, "my_compiler", "tests", "programs", "مؤشرات")
        checked = 0
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".م") or os.path.exists(os.path.join(folder, name[:-2] + ".args")):
                continue
            path = os.path.join(folder, name)
            plain_code, plain_out, _ = run(path)
            code, out, err = run(path, "--debug-mem")
            self.assertEqual((code, out), (plain_code, plain_out), name)
            if code == 0:
                self.assertIn("[ذاكرة]", err, name)
            else:
                self.assertNotIn("[ذاكرة]", err, name)      # لا تقرير عند خطأ تشغيل
            checked += 1
        self.assertGreaterEqual(checked, 10)

    def test_fix_refuses_programs_with_errors(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("م[2] = [1, 2]\nاطبع(غير_معرف)\n")
        code, out, err = run(self.path, "--fix")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("لم يُكتب شيء", err)
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "قديم_مصحح.م")))


    # ------------------------------------------------------------ --fix للعامل المهجور '..'

    CONCAT = (
        'ع = 5\n'
        'اسم = "زيد"\n'
        'اطبع("مج: " .. 1 + 2)\n'                              # وسيط مباشر لـ اطبع: فاصلة، بلا نص(...)
        'س = "مج: " .. 1 + 2\n'                                # '+' أقوى ربطاً: الطرف كله يُغلَّف
        'ص = "ا" + "ب" .. 3\n'
        'اطبع("ا" .. "ب" == "اب", " ", "ا" .. ع .. 1.5 .. صواب .. \'ح\' .. لاشيء)\n'      # مع مقارنة، وسلسلة طويلة
        'ط = ("ا" .. ع) .. ("ب" .. ع * 2 - 1) .. -ع\n'         # أقواس وأولوية مختلطة
        'اطبع(("ا" .. ع) .. "ب", طول("س" .. ع), ("ق" .. ع))\n'   # تداخل: مباشر، داخل دالة، داخل أقواس
        'ق = ["ا" .. 1, اسم .. "!"]\n'
        'داله ف(ا نص, ب عدد) نص:\n'
        '    ارجع ا .. ب .. ا     # تعليق فيه .. نقطتان\n'
        'داله لم_تستدع(ا نص, ب قائمة[عدد]) نص:\n'
        '    ارجع ا .. طول(ب)\n'
        'اطبع(ف("x" .. 1, 2) .. ف("y", 3), " ..ليست عاملاً.. ", س, ص, ط, ق)\n'
        'ج = اقرأ("ادخل " .. ع .. ": ")\n'
        'اطبع(ج .. "|")\n'
    )
    CONCAT_FIXED = (
        'ع = 5\n'
        'اسم = "زيد"\n'
        'اطبع("مج: ", 1 + 2)\n'
        'س = "مج: " + نص(1 + 2)\n'
        'ص = "ا" + "ب" + نص(3)\n'
        'اطبع("ا" + "ب" == "اب", " ", "ا", ع, 1.5, صواب, \'ح\', لاشيء)\n'
        'ط = ("ا" + نص(ع)) + ("ب" + نص(ع * 2 - 1)) + نص(-ع)\n'
        'اطبع(("ا" + نص(ع)), "ب", طول("س" + نص(ع)), ("ق" + نص(ع)))\n'
        'ق = ["ا" + نص(1), اسم + "!"]\n'
        'داله ف(ا نص, ب عدد) نص:\n'
        '    ارجع ا + نص(ب) + ا     # تعليق فيه .. نقطتان\n'
        'داله لم_تستدع(ا نص, ب قائمة[عدد]) نص:\n'
        '    ارجع ا .. طول(ب)\n'
        'اطبع(ف("x" + نص(1), 2), ف("y", 3), " ..ليست عاملاً.. ", س, ص, ط, ق)\n'
        'ج = اقرأ("ادخل ", ع, ": ")\n'
        'اطبع(ج, "|")\n'
    )

    def test_fix_rewrites_the_deprecated_concat_operator_without_changing_meaning(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = os.path.join(tmp, "دمج.م")
            with open(source, "w", encoding="utf-8") as f:
                f.write(self.CONCAT)
            before = run(source, stdin="مدخل\n")
            self.assertEqual(before[0], 0)
            code, out, _ = run(source, "--fix")
            self.assertEqual(code, 0, out)
            with open(os.path.join(tmp, "دمج_مصحح.م"), encoding="utf-8") as f:
                self.assertEqual(f.read(), self.CONCAT_FIXED)
            # ما لا تُعرف أنواع أطرافه يُترك ويُذكر، ولا يُخمَّن
            self.assertIn("تُرك   سطر 13: '..' في دالة لم تُستدعَ فلم تُحلَّل أنواعها", out)
            # المعنى محفوظ: الناتج نفسه بايتاً ببايت، ولم يبقَ من المهجور إلا ما تُرك
            after = run(os.path.join(tmp, "دمج_مصحح.م"), stdin="مدخل\n")
            self.assertEqual((after[0], after[1]), (before[0], before[1]))
            self.assertEqual(after[2].count("concat-dots"), 1)
            self.assertEqual(before[2].count("concat-dots"), 20)        # تحذير لكل تعبير دمج

    def test_fix_leaves_a_concat_whose_operand_types_differ_between_calls(self):
        program = ('داله وصف(ق قائمة) نص:\n    ارجع "اول: " .. ق[0]\n'
                   'اطبع(وصف([1, 2]), " ", وصف(["ا"]))\n')
        with tempfile.TemporaryDirectory() as tmp:
            source = os.path.join(tmp, "عام.م")
            with open(source, "w", encoding="utf-8") as f:
                f.write(program)
            code, out, _ = run(source, "--fix")
            self.assertEqual(code, 0, out)
            self.assertIn("تُرك   سطر 2: '..' هنا تختلف أنواع أطرافها باختلاف استدعاءات الدالة", out)
            self.assertFalse(os.path.exists(os.path.join(tmp, "عام_مصحح.م")))


if __name__ == "__main__":
    unittest.main()
