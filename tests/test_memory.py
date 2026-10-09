# my_compiler/tests/test_memory.py
"""
إدارة الذاكرة للقيم المُدارة (نص، قائمة، قاموس) — المرحلة 4، docs/refcount.md.

  * جرد مصادر النصوص: كل قيمة نص تمرّ بدالة الإنشاء الواحدة (رأس فيه العدّاد والطول). في --debug-mem
    يُفحص رأس كل نص يحسبه تعبير؛ اختبار «الخطأ المزروع» يثبت أن الفحص يلتقط مصدراً يتجاوز الدالة.
"""

import os
import subprocess
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
INTERNAL = "خطأ داخلي في إدارة الذاكرة"

# برنامج يمرّ بكل مصدر لقيمة نص: حرفيّ، دمج، تحويل، قص، تقسيم، دمج قائمة، استبدال، إدخال، قاموس، FFI، نسخ
ALL_STRING_SOURCES = '''\
خارجي داله بيئة(اسم نص) نص باسم "getenv"
خارجي داله انسخ_سي(ن نص) نص_مملوك باسم "strdup"
هيكل سجل:
    اسم نص
    وسوم قائمة[نص] = []
ا = "حرفيّ"
ب = ا .. " و" .. نص(12) .. نص(1.5) .. نص(صواب) .. نص('ح')
ج = قص(ب, 1, 4)
اجزاء = تقسيم("ا،ب،ج", "،")
د = دمج(اجزاء, "-")
ه = حروف_كبيرة(حروف_صغيرة(استبدال(د, "-", "+")))
سطر = اقرأ()
ق = {"مفتاح": ا}
ق[ج] = ه
س = سجل(سطر, اجزاء)
ن = نسخ(س)
اطبع(ا, "|", ب, "|", ج, "|", د, "|", ه, "|", سطر, "|", ق["مفتاح"], "|", ق[ج], "|", ن.اسم, "|", ن.وسوم[2])
اطبع(بيئة("لا_وجود_لهذا_المتغير"), "|", انسخ_سي("من سي"), "|", طول(ب))
لكل جزء في اجزاء:
    اطبع(جزء .. "!")
'''


def run_source(source, *options, stdin=b"", mutate=None):
    """يشغّل برنامجاً؛ mutate: سطور بايثون تُنفَّذ قبل المجمّع (لزرع خطأ في المجمّع نفسه)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "برنامج.م")
        with open(path, "w", encoding="utf-8") as f:
            f.write(source)
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT)
        command = [sys.executable, "-m", "my_compiler.main", path, *options]
        if mutate:
            script = ("import sys\nfrom my_compiler import codegen, runtime_lib, main\n" + mutate
                      + "\nsys.argv = ['meem'] + sys.argv[1:]\nmain.run()\n")
            command = [sys.executable, "-c", script, path, *options]
        proc = subprocess.run(command, input=stdin, capture_output=True, cwd=tmp, env=env, timeout=120)
        ir_path = os.path.join(tmp, "برنامج.ll")
        ir_text = None
        if os.path.exists(ir_path):
            with open(ir_path, encoding="utf-8") as f:
                ir_text = f.read()
    return proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8"), ir_text


class StringSourceInventoryTests(unittest.TestCase):
    def test_every_string_source_carries_a_header(self):
        plain = run_source(ALL_STRING_SOURCES, stdin="سطر مُدخل\n".encode("utf-8"))
        checked = run_source(ALL_STRING_SOURCES, "--debug-mem", stdin="سطر مُدخل\n".encode("utf-8"))
        self.assertEqual((plain[0], plain[2]), (0, ""))
        self.assertNotIn(INTERNAL, checked[2])
        self.assertEqual(checked[:2], plain[:2])
        self.assertIn("حرفيّ|حرفيّ و121.5صوابح|رفي|ا-ب-ج|ا+ب+ج|سطر مُدخل|حرفيّ|ا+ب+ج|سطر مُدخل|ج", plain[1])

    def test_generated_code_never_calls_strdup_itself(self):
        source = ALL_STRING_SOURCES.replace('خارجي داله انسخ_سي(ن نص) نص_مملوك باسم "strdup"\n', "").replace(
            'انسخ_سي("من سي")', '"-"')
        code, _, err, ir_text = run_source(source, "--emit-ir", stdin=b"x\n")
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("strdup", ir_text)
        # الحرفيّ ثابت برأس خالد، لا نسخة على الكومة
        self.assertIn("@\"str_lit_0\" = internal constant {i64, i64, [", ir_text)

    def test_debug_check_catches_a_source_that_skips_the_creation_function(self):
        program = 'س = "مرحبا بالعالم"\nاطبع(قص(س, 0, 3))\n'
        self.assertEqual(run_source(program, "--debug-mem")[:2], (0, "مرح\n"))
        literal_from_pool = ("codegen.CodeGenerator.str_literal = "
                             "lambda self, text: self.string_pool.get_global_string_ptr(self.builder, text)")
        code, _, err, _ = run_source(program, "--debug-mem", mutate=literal_from_pool)
        self.assertEqual(code, 1)
        self.assertIn(INTERNAL + "] سطر 1: نص بلا رأس", err)
        raw_slice = (
            "def raw(cg, b, src, n):\n"
            "    buf = b.call(cg.malloc_fn, [b.add(n, runtime_lib.I64(1))])\n"
            "    b.call(runtime_lib._c(cg, 'memcpy'), [buf, src, n])\n"
            "    b.store(runtime_lib.I8(0), b.gep(buf, [n]))\n"
            "    return buf\n"
            "runtime_lib._copy_bytes = raw")
        code, _, err, _ = run_source(program, "--debug-mem", mutate=raw_slice)
        self.assertEqual(code, 1)
        self.assertIn(INTERNAL + "] سطر 2: نص بلا رأس", err)

    def test_stored_length_is_checked_against_content(self):
        wrong_length = (
            "def copy(cg, b, src, n):\n"
            "    buf = b.call(cg.runtime('str_alloc'), [b.add(n, runtime_lib.I64(2))])\n"
            "    b.call(runtime_lib._c(cg, 'memcpy'), [buf, src, n])\n"
            "    b.store(runtime_lib.I8(0), b.gep(buf, [n]))\n"
            "    return buf\n"
            "runtime_lib._copy_bytes = copy")
        code, _, err, _ = run_source('اطبع(قص("مرحبا", 0, 2))\n', "--debug-mem", mutate=wrong_length)
        self.assertEqual(code, 1)
        self.assertIn("طول النص المخزَّن لا يطابق محتواه", err)


if __name__ == "__main__":
    unittest.main()
