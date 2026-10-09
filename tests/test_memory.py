# my_compiler/tests/test_memory.py
"""
إدارة الذاكرة للقيم المُدارة (نص، قائمة، قاموس) — المرحلة 4، docs/refcount.md.

  * الملكية (4ج): جدول تصنيف عقد التعابير كامل، وبرامج tests/programs/ذاكرة تنتهي بلا قيمة مُدارة حية
    («صفر باقٍ») وبلا خطأ داخلي من حارس العدّادات في وضع الكشف.
  * جرد مصادر النصوص: كل قيمة نص تمرّ بدالة الإنشاء الواحدة (رأس فيه العدّاد والطول). في --debug-mem
    يُفحص رأس كل نص يحسبه تعبير؛ اختبار «الخطأ المزروع» يثبت أن الفحص يلتقط مصدراً يتجاوز الدالة.
"""

import os
import subprocess
import sys
import tempfile
import unittest

from .. import ast_nodes, builtin_funcs, codegen

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
INTERNAL = "خطأ داخلي في إدارة الذاكرة"
REPORT_ENV = "MEEM_RC_REPORT"      # يفعّل تقرير القيم المُدارة الباقية (يصير جزءاً من --debug-mem في 4د)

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


def run_source(source, *options, stdin=b"", mutate=None, report=False):
    """
    يشغّل برنامجاً؛ mutate: سطور بايثون تُنفَّذ قبل المجمّع (لزرع خطأ في المجمّع نفسه)؛
    report: تقرير القيم المُدارة الباقية مع --debug-mem.
    """
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "برنامج.م")
        with open(path, "w", encoding="utf-8") as f:
            f.write(source)
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT)
        env.pop(REPORT_ENV, None)
        if report:
            env[REPORT_ENV] = "1"
            options = (*options, "--debug-mem")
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


class ManagedValueDetectorTests(unittest.TestCase):
    """الكاشف: يعدّ كل قيمة مُدارة أُنشئت، ويذكر ما بقي حياً عند النهاية بموضع إنشائه."""

    PROGRAM = (
        'ق = [1, 2]\n'
        'د = {1: 2}\n'
        'لكل ع في مدى(0, 3):\n'
        '    اضف(ق, ع)\n'
        'اطبع(طول(ق), طول(د))\n'
    )

    def test_report_counts_live_values_by_kind_and_site(self):
        code, out, err, _ = run_source(self.PROGRAM, report=True)
        self.assertEqual((code, out), (0, "51\n"))
        self.assertEqual(err, (
            "[ذاكرة] قيم مُدارة لم تُحرَّر: 2 من 2 (نصوص 0، قوائم 1، قواميس 1)\n"
            "  سطر 2: قاموس × 1\n"
            "  سطر 1: قائمة × 1\n"
        ))

    def test_report_is_off_unless_requested(self):
        self.assertEqual(run_source(self.PROGRAM, "--debug-mem")[1:3], ("51\n", ""))
        self.assertEqual(run_source(self.PROGRAM)[1:3], ("51\n", ""))

    def test_program_without_managed_values_reports_nothing(self):
        self.assertEqual(run_source("س = 5\nاطبع(س * 2)\n", report=True)[1:3], ("10\n", ""))


class OwnershipTableTests(unittest.TestCase):
    """صفة الملكية تُحسب في المولّد من جدول واحد: نوع عقدة أو مدمجة بلا تصنيف يُفشل الاختبار."""

    def test_every_node_type_is_classified(self):
        nodes = {cls for cls in vars(ast_nodes).values()
                 if isinstance(cls, type) and issubclass(cls, ast_nodes.ASTNode) and cls is not ast_nodes.ASTNode}
        classified = set(codegen.OWNERSHIP) | set(codegen.STATEMENT_NODES)
        self.assertEqual(nodes - classified, set(), "أنواع عقد بلا تصنيف ملكية في codegen.OWNERSHIP")
        self.assertEqual(set(codegen.OWNERSHIP) & set(codegen.STATEMENT_NODES), set())
        kinds = {"value", "static", "place", "fresh", "view", "box", "call"}
        self.assertEqual(set(codegen.OWNERSHIP.values()) - kinds, set())

    def test_every_builtin_declares_the_ownership_of_its_result(self):
        for name, builtin in builtin_funcs.BUILTINS.items():
            self.assertIn(builtin.fresh, (True, False), f"المدمجة '{name}' لم تصرّح بـ fresh")

    def test_unclassified_node_type_is_an_internal_error(self):
        code, out, err, _ = run_source('اطبع("ا" .. "ب")\n', mutate="del codegen.OWNERSHIP[codegen.ConcatNode]")
        self.assertEqual(code, 1)
        self.assertIn("بلا تصنيف ملكية", out + err)


MEMORY_PROGRAMS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "programs", "ذاكرة")
ALL_FREED = "[ذاكرة] كل القيم المُدارة حُرّرت"
# برامج فيها قوائم أو قواميس: حاوياتها (وما فيها) لا تُحرَّر قبل 4د، فلا يُفحص فيها «صفر باقٍ» بعد
CONTAINERS = "حاويات"


class ReferenceCountingTests(unittest.TestCase):
    def run_reported(self, name):
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT, **{REPORT_ENV: "1"})
        proc = subprocess.run(
            [sys.executable, "-m", "my_compiler.main", os.path.join(MEMORY_PROGRAMS, name), "--debug-mem"],
            stdin=subprocess.DEVNULL, capture_output=True, cwd=PROJECT_ROOT, env=env, timeout=120)
        return proc.returncode, proc.stderr.decode("utf-8")

    def test_memory_programs_end_with_nothing_alive(self):
        names = sorted(n for n in os.listdir(MEMORY_PROGRAMS) if n.endswith(".م"))
        self.assertTrue(names)
        for name in names:
            with self.subTest(program=name):
                code, err = self.run_reported(name)
                self.assertEqual(code, 0, err)
                self.assertNotIn(INTERNAL, err)
                if CONTAINERS not in name:
                    self.assertIn(ALL_FREED, err)

    def test_released_string_is_really_freed(self):
        # مئة ألف نص مؤقت: الحيّ عند النهاية صفر، وما أُنشئ مئات الآلاف
        program = 'مج = 0\nلكل ع في مدى(0, 100000):\n    ن = نص(ع) .. "-"\n    مج += طول(ن)\nاطبع(مج)\n'
        code, out, err, _ = run_source(program, report=True)
        self.assertEqual((code, out), (0, "588890\n"))
        self.assertRegex(err, r"كل القيم المُدارة حُرّرت \(عددها 200000\)")

    def test_over_release_is_caught_in_debug_mode(self):
        # خطأ مزروع: الإسناد لا يأخذ مرجعاً لما يخزّنه، فيُتخلى عن النص مرتين
        broken = (
            "def assign(self, val, vtype, ptr):\n"
            "    old = self.builder.load(ptr)\n"
            "    self.store_typed(val, vtype, ptr)\n"
            "    self.builder.call(self.runtime('str_release'), [old])\n"
            "codegen.CodeGenerator.assign = assign")
        program = 'س = "ا" .. نص(1)\nص = س\nس = "ب" .. نص(2)\nاطبع(ص)\n'
        self.assertEqual(run_source(program, "--debug-mem")[:2], (0, "ا1\n"))
        code, _, err, _ = run_source(program, "--debug-mem", mutate=broken)
        self.assertEqual(code, 1)
        self.assertIn(INTERNAL, err)

    def test_missing_release_is_reported_as_a_leak(self):
        broken = "codegen.CodeGenerator.flush_temps = lambda self, temps, clear=True: temps.clear() if clear else None"
        code, _, err, _ = run_source('اطبع(طول("ا" .. نص(1)))\n', report=True, mutate=broken)
        self.assertEqual(code, 0)
        self.assertIn("قيم مُدارة لم تُحرَّر: 2 من 2 (نصوص 2", err)


if __name__ == "__main__":
    unittest.main()
