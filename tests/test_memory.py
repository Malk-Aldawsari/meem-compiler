# my_compiler/tests/test_memory.py
"""
إدارة الذاكرة للقيم المُدارة (نص، قائمة، قاموس) — المرحلة 4، docs/refcount.md.

  * الملكية (4ج): جدول تصنيف عقد التعابير كامل، وبرامج tests/programs/ذاكرة تنتهي بلا قيمة مُدارة حية
    («صفر باقٍ») وبلا خطأ داخلي من حارس العدّادات في وضع الكشف.
  * جرد مصادر النصوص: كل قيمة نص تمرّ بدالة الإنشاء الواحدة (رأس فيه العدّاد والطول). في --debug-mem
    يُفحص رأس كل نص يحسبه تعبير؛ اختبار «الخطأ المزروع» يثبت أن الفحص يلتقط مصدراً يتجاوز الدالة.
"""

import os
import re
import subprocess
import sys
import tempfile
import unittest

from .. import ast_nodes, builtin_funcs, codegen
from . import test_golden

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
INTERNAL = "خطأ داخلي في إدارة الذاكرة"
REPORT_ENV = "MEEM_RC_REPORT"      # مع --debug-mem: يطبع سطر «حُرّرت كلها» أيضاً، لا الباقي وحده

# برنامج يمرّ بكل مصدر لقيمة نص: حرفيّ، دمج، تحويل، قص، تقسيم، دمج قائمة، استبدال، إدخال، قاموس، FFI، نسخ
ALL_STRING_SOURCES = '''\
خارجي داله بيئة(اسم نص) نص باسم "getenv"
خارجي داله انسخ_سي(ن نص) نص_مملوك باسم "strdup"
هيكل سجل:
    اسم نص
    وسوم قائمة[نص] = []
ا = "حرفيّ"
ب = ا + " و" + نص(12) + نص(1.5) + نص(صواب) + نص('ح')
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
    اطبع(جزء + "!")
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
        self.assertIn("@\"str_lit_0\" = internal global {i64, i64, [", ir_text)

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

    # خانة لم تُحرَّر تُبقي القائمة والقاموس اللذين فيها حيّين
    PROGRAM = (
        'هيكل علبة:\n'
        '    ق قائمة[عدد]\n'
        '    د قاموس[عدد, عدد]\n'
        'خ = جديد(علبة([1, 2], {1: 2}))\n'
        'مؤقته = [7]\n'
        'اطبع(طول(خ.ق), طول(خ.د), طول(مؤقته))\n'
    )

    def test_report_counts_live_values_by_kind_and_site(self):
        code, out, err, _ = run_source(self.PROGRAM, report=True)
        self.assertEqual((code, out), (0, "211\n"))
        self.assertEqual(err, (
            "[ذاكرة] خانات لم تُحرَّر: 1 من 1 (16 بايت)\n"
            "  سطر 4: مؤشر[هيكل علبة] × 1\n"
            "[ذاكرة] قيم مُدارة لم تُحرَّر: 2 من 3 (نصوص 0، قوائم 1، قواميس 1)\n"
            "  سطر 4: قاموس × 1\n"
            "  سطر 4: قائمة × 1\n"
        ))

    def test_debug_mem_reports_leaks_and_is_silent_when_all_is_freed(self):
        # ما بقي حياً يُبلَّغ عنه مع --debug-mem دائماً؛ وسطر «حُرّرت كلها» مع MEEM_RC_REPORT وحده
        self.assertEqual(run_source(self.PROGRAM, "--debug-mem")[2], run_source(self.PROGRAM, report=True)[2])
        self.assertEqual(run_source(self.PROGRAM)[1:3], ("211\n", ""))
        clean = 'ق = [1, 2]\nن = "ا" + نص(طول(ق))\nاطبع(ن)\n'
        self.assertEqual(run_source(clean, "--debug-mem")[1:3], ("ا2\n", ""))

    def test_program_without_managed_values_reports_nothing(self):
        self.assertEqual(run_source("س = 5\nاطبع(س * 2)\n", report=True)[1:3], ("10\n", ""))

    def test_all_freed_is_one_line(self):
        code, out, err, _ = run_source('ق = [1, 2]\nن = "ا" + نص(طول(ق))\nاطبع(ن)\n', report=True)
        self.assertEqual((code, out, err), (0, "ا2\n", "[ذاكرة] كل القيم المُدارة حُرّرت (عددها 3).\n"))


class OwnershipTableTests(unittest.TestCase):
    """صفة الملكية تُحسب في المولّد من جدول واحد: نوع عقدة أو مدمجة بلا تصنيف يُفشل الاختبار."""

    def test_every_node_type_is_classified(self):
        nodes = {cls for cls in vars(ast_nodes).values()
                 if isinstance(cls, type) and issubclass(cls, ast_nodes.ASTNode) and cls is not ast_nodes.ASTNode}
        classified = set(codegen.OWNERSHIP) | set(codegen.STATEMENT_NODES)
        self.assertEqual(nodes - classified, set(), "أنواع عقد بلا تصنيف ملكية في codegen.OWNERSHIP")
        self.assertEqual(set(codegen.OWNERSHIP) & set(codegen.STATEMENT_NODES), set())
        kinds = {"value", "static", "place", "fresh", "view", "literal", "operator", "call"}
        self.assertEqual(set(codegen.OWNERSHIP.values()) - kinds, set())

    def test_every_builtin_declares_the_ownership_of_its_result(self):
        for name, builtin in builtin_funcs.BUILTINS.items():
            self.assertIn(builtin.fresh, (True, False), f"المدمجة '{name}' لم تصرّح بـ fresh")

    def test_unclassified_node_type_is_an_internal_error(self):
        code, out, err, _ = run_source('اطبع("ا" + "ب")\n', mutate="del codegen.OWNERSHIP[codegen.BinaryOpNode]")
        self.assertEqual(code, 1)
        self.assertIn("بلا تصنيف ملكية", out + err)


ALL_FREED = "[ذاكرة] كل القيم المُدارة حُرّرت"
LEAKED = re.compile(r"\[ذاكرة\] قيم مُدارة لم تُحرَّر: (\d+) من (\d+)")
EXIT_LINE = re.compile(r"--- exit: (-?\d+) ---")


def expected_leaks(path):
    """
    الباقي المتوقع من القيم المُدارة عند نهاية برنامج مرجعي: صفر، إلا برنامجاً يبني دورة عمداً أو يترك خانة
    بلا تحرير (فما فيها يبقى حياً)؛ عدده في ملف بجواره امتداده ‎.leaks
    """
    leaks_path = os.path.splitext(path)[0] + ".leaks"
    if not os.path.exists(leaks_path):
        return 0
    with open(leaks_path, encoding="utf-8") as f:
        return int(f.read().strip())


def run_reported(path):
    """برنامج مرجعي بخياراته وإدخاله، مع --debug-mem وتقرير القيم المُدارة: (رمز الخروج، stderr)."""
    base = os.path.splitext(path)[0]
    stdin_data = b""
    if os.path.exists(base + ".in"):
        with open(base + ".in", "rb") as f:
            stdin_data = f.read()
    options = test_golden.default_options(path)
    if os.path.exists(base + ".args"):
        with open(base + ".args", encoding="utf-8") as f:
            options = [line.strip() for line in f if line.strip()]
    if "--debug-mem" not in options:
        options = options + ["--debug-mem"]
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT, **{REPORT_ENV: "1"})
    proc = subprocess.run([sys.executable, "-m", "my_compiler.main", path] + options, input=stdin_data,
                          capture_output=True, cwd=PROJECT_ROOT, env=env, timeout=300)
    return proc.returncode, proc.stderr.decode("utf-8", errors="replace")


class NothingLeftAliveTests(unittest.TestCase):
    """
    شرط الإغلاق (docs/refcount.md، الباب 7): كل برنامج مرجعي ينتهي طبيعياً لا يبقى فيه نص ولا قائمة ولا
    قاموس حياً، إلا العدد المعلَّم في ملف ‎.leaks بجواره. وحارس العدّادات في وضع الكشف لا يشتكي في أي برنامج.
    """


def _make_leak_test(path):
    def test(self):
        with open(os.path.splitext(path)[0] + ".out", encoding="utf-8") as f:
            golden_exit = int(EXIT_LINE.search(f.read()).group(1))
        code, err = run_reported(path)
        self.assertNotIn(INTERNAL, err)
        self.assertEqual(code, golden_exit, err)
        if code != 0:
            return          # خطأ ترجمة أو تشغيل: لا تقرير (الخروج فوري بلا تحرير)
        leaked = LEAKED.search(err)
        self.assertEqual(int(leaked.group(1)) if leaked else 0, expected_leaks(path), err)
    return test


for _path in test_golden.discover_programs():
    _rel = os.path.splitext(os.path.relpath(_path, test_golden.PROGRAMS_DIR))[0]
    setattr(NothingLeftAliveTests, "test_" + _rel.replace(os.sep, "__"), _make_leak_test(_path))


class ReferenceCountingTests(unittest.TestCase):
    def test_every_leaks_file_belongs_to_a_program_that_really_leaks(self):
        marked = []
        for root, _dirs, files in os.walk(test_golden.PROGRAMS_DIR):
            marked += [os.path.join(root, name) for name in files if name.endswith(".leaks")]
        self.assertTrue(marked)
        for leaks_path in marked:
            program = os.path.splitext(leaks_path)[0] + ".م"
            self.assertTrue(os.path.exists(program), leaks_path)
            self.assertGreater(expected_leaks(program), 0, leaks_path)

    def test_a_cycle_through_lists_leaks_and_is_reported_with_its_site(self):
        program = ('هيكل عقدة:\n    اسم نص\n    ابناء قائمة[عقدة] = []\n'
                   'ن = عقدة("ا" + نص(1))\nاضف(ن.ابناء, ن)\nاطبع(طول(ن.ابناء))\n')
        code, out, err, _ = run_source(program, report=True)
        self.assertEqual((code, out), (0, "1\n"))
        self.assertIn("قيم مُدارة لم تُحرَّر: 2 من 3 (نصوص 1، قوائم 1، قواميس 0)", err)
        self.assertIn("سطر 4: قائمة × 1", err)

    def test_deeply_nested_containers_are_freed_without_recursion(self):
        # خمسة ملايين عقدة متداخلة: التخلي العودي يتجاوز أي مكدس؛ قائمة العمل لا تتأثر بالعمق
        program = ('هيكل حلقه:\n    رقم عدد\n    التالي قائمة[حلقه] = []\n'
                   'راس = حلقه(0)\nلكل ع في مدى(1, 5000000):\n    راس = حلقه(ع, [راس])\n'
                   'راس = حلقه(-1)\nاطبع("تم")\n')
        code, out, err, _ = run_source(program)
        self.assertEqual((code, out, err), (0, "تم\n", ""))

    # ------------------------------------------------------------ الإلحاق في المكان (4هـ)

    CREATED = re.compile(r"كل القيم المُدارة حُرّرت \(عددها (\d+)\)")

    def created(self, program):
        code, out, err, _ = run_source(program, report=True)
        self.assertEqual(code, 0, err)
        return int(self.CREATED.search(err).group(1)), out

    def test_append_reuses_the_string_when_nothing_else_holds_it(self):
        loop = 'ن = "" + نص(0)\nلكل ع في مدى(0, 500):\n    ن = ن + "ا"\nاطبع(طول(ن))\n'
        count, out = self.created(loop)
        self.assertEqual(out, "501\n")
        self.assertEqual(count, 2)                  # نص(0) ثم نص واحد كبر في مكانه، لا خمسمئة نسخة

    def test_append_copies_when_the_string_has_another_holder(self):
        shared = 'ن = "ا" + نص(1)\nب = ن\nن = ن + "ج"\nاطبع(ب, " ", ن)\n'
        count, out = self.created(shared)
        self.assertEqual(out, "ا1 ا1ج\n")           # الحامل الآخر لا يرى الإلحاق
        self.assertEqual(count, 3)                  # نص(1)، ثم «ا1»، ثم نسخة جديدة للإلحاق

    def test_append_never_touches_a_string_that_was_passed_to_c(self):
        """
        مؤشر داخلي عند C: نص مُرِّر لدالة C قد تحتفظ بعنوان بايتاته، فلا يُوسَّع في مكانه بعدها (لا تتغير
        بايتاته ولا تُنقل): الإلحاق ينشئ نصاً جديداً كما لو كان للنص حامل آخر.
        """
        plain = 'س = "ا" + نص(1)\nس = س + "ب"\nاطبع(س)\n'
        passed = ('خارجي داله طول_سي(ن نص) حجم باسم "strlen"\n'
                  'س = "ا" + نص(1)\nاطبع(طول_سي(س))\nس = س + "ب"\nاطبع(س)\n')
        plain_count, plain_out = self.created(plain)
        passed_count, passed_out = self.created(passed)
        self.assertEqual((plain_out, passed_out), ("ا1ب\n", "3\nا1ب\n"))
        self.assertEqual(passed_count, plain_count + 1)

    PUTENV = (
        'خارجي داله ضع_في_البيئة(ن نص) عدد32 باسم "putenv"\n'
        'خارجي داله بيئة(اسم نص) نص باسم "getenv"\n'
        'س = "MEEM_INTERIOR_TEST=" + "قيمة" + نص(1)\n'
        'ضع_في_البيئة(س)\n'               # putenv تحتفظ بالمؤشر نفسه: البيئة تشير إلى بايتات س
        'س = س + "+ملحق"\n'
        'اطبع(بيئة("MEEM_INTERIOR_TEST"), " | ", س)\n'
    )

    def test_c_keeps_seeing_the_bytes_it_was_given(self):
        # في وضع الكشف ذاكرة النص القديم محجورة لا تُعاد، فما تراه C محدَّد: القيمة كما أُعطيتها
        code, out, err, _ = run_source(self.PUTENV, "--debug-mem")
        self.assertEqual((code, out), (0, "قيمة1 | MEEM_INTERIOR_TEST=قيمة1+ملحق\n"), err)

    def test_without_the_mark_c_would_see_the_appended_bytes(self):
        # الخطأ المزروع: التعليم معطَّل، فيُلحق في المكان وتتغير البايتات التي تحتفظ بها C
        unmarked = ("def no_mark(cg):\n"
                    "    f = runtime_lib.FnBuilder(cg, '_str_foreign', runtime_lib.VOID, [runtime_lib.I8P])\n"
                    "    f.b.ret_void()\n"
                    "    return f.fn\n"
                    "runtime_lib.RUNTIME_BUILDERS['str_foreign'] = no_mark")
        code, out, _, _ = run_source(self.PUTENV, "--debug-mem", mutate=unmarked)
        self.assertEqual(code, 0)
        self.assertNotEqual(out, "قيمة1 | MEEM_INTERIOR_TEST=قيمة1+ملحق\n")

    def test_append_reads_the_variable_before_a_call_that_reassigns_it(self):
        program = ('ن = "اصل" + نص(1)\n'
                   'داله يغيّر() نص:\n    عام ن\n    ن = "تغيّر"\n    ارجع "+ذيل"\n'
                   'ن = ن + يغيّر()\nاطبع(ن)\n'
                   'م = "م" + نص(2)\nم = م + م + "!"\nاطبع(م)\n')
        count, out = self.created(program)
        self.assertEqual(out, "اصل1+ذيل\nم2م2!\n")

    def test_compound_append_is_the_in_place_append(self):
        """س += ذيل اختصار لـ س = س + ذيل بالمسار نفسه: خمسمئة إلحاق تكبّر نصاً واحداً، ولا يبقى شيء حياً."""
        loop = 'ن = "" + نص(0)\nلكل ع في مدى(0, 500):\n    ن += "ا"\nاطبع(طول(ن))\n'
        long_form = loop.replace('ن += "ا"', 'ن = ن + "ا"')
        self.assertEqual(self.created(loop), self.created(long_form))
        self.assertEqual(self.created(loop), (2, "501\n"))

    def test_compound_append_everywhere_leaves_nothing_alive(self):
        program = (
            'هيكل بطاقة:\n    اسم نص\n'
            'عام_ن = "ع" + نص(0)\n'
            'داله يغيّر() نص:\n    عام عام_ن\n    عام_ن = "تغيّر"\n    ارجع "+ذيل"\n'
            'داله محلي(س نص) نص:\n    س += "!"\n    ن = س\n    ن += ن\n    ارجع ن\n'
            'ن = "ا" + نص(1)\nب = ن\nن += "ب"\nن += ن\n'                # حامل آخر، ثم المتغير في ذيله
            'عام_ن += يغيّر()\n'                                         # الذيل يسند إلى المتغير نفسه
            'ق = ["x" + نص(1), "y"]\nق[0] += "1"\n'
            'د = {"م": "قيمة" + نص(2)}\nد["م"] += "!"\n'
            'بط = بطاقة("اسم" + نص(3))\nبط.اسم += "-" + ق[0]\n'
            'خ = جديد("خانة" + نص(4))\nمحتوى(خ) += "+"\n'
            'اطبع(ب, " ", ن, " ", عام_ن, " ", ق, " ", د, " ", بط.اسم, " ", محتوى(خ), " ", محلي(ب))\n'
            'حرر(خ)\n'
        )
        count, out = self.created(program)
        self.assertEqual(out, "ا1 ا1با1ب ع0+ذيل [x11, y] {م: قيمة2!} اسم3-x11 خانة4+ ا1!ا1!\n")

    def test_plus_appends_in_place_like_two_dots(self):
        loop = 'ن = "" + نص(0)\nلكل ع في مدى(0, 500):\n    ن = ن + "ا"\nاطبع(طول(ن))\n'
        count, out = self.created(loop)
        self.assertEqual((out, count), ("501\n", 2))

    def test_released_string_is_really_freed(self):
        # مئة ألف نص مؤقت: الحيّ عند النهاية صفر، وما أُنشئ مئات الآلاف
        program = 'مج = 0\nلكل ع في مدى(0, 100000):\n    ن = نص(ع) + "-"\n    مج += طول(ن)\nاطبع(مج)\n'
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
        program = 'س = "ا" + نص(1)\nص = س\nس = "ب" + نص(2)\nاطبع(ص)\n'
        self.assertEqual(run_source(program, "--debug-mem")[:2], (0, "ا1\n"))
        code, _, err, _ = run_source(program, "--debug-mem", mutate=broken)
        self.assertEqual(code, 1)
        self.assertIn(INTERNAL, err)

    def test_missing_release_is_reported_as_a_leak(self):
        broken = "codegen.CodeGenerator.flush_temps = lambda self, temps, clear=True: temps.clear() if clear else None"
        code, _, err, _ = run_source('اطبع(طول("ا" + نص(1)))\n', report=True, mutate=broken)
        self.assertEqual(code, 0)
        self.assertIn("قيم مُدارة لم تُحرَّر: 2 من 2 (نصوص 2", err)

    # ------------------------------------------------------------ القاموس: الشواهد وعدّ المراجع

    DICT_CHURN = (
        'ق قاموس[نص, قائمة[نص]] = {}\n'
        'لكل ع في مدى(0, 40):\n    ق["م" + نص(ع)] = ["ق" + نص(ع)]\n'
        'لكل ع في مدى(0, 40, 2):\n    احذف(ق, "م" + نص(ع))\n'
        'لكل ع في مدى(40, 60):\n    ق["م" + نص(ع)] = ["ج"]\n'       # الرصّ ينقل المدخلات الحية ولا يمسّ عدّاداتها
        'اطبع(طول(ق), " ", ق["م1"], " ", ق["م59"])\n'
    )

    def test_deleted_dict_entries_are_released_exactly_once(self):
        """المحذوف يُتخلى عنه عند حذفه، لا مرة ثانية عند الرصّ ولا عند إعادة القاموس؛ في كل أوضاع القاموس."""
        counts = set()
        for mode in ({}, {"MEEM_DICT_SMALL": "0"}, {"MEEM_DICT_SMALL": "1000000000"}):
            with self.subTest(mode=mode):
                saved = {name: os.environ.get(name) for name in mode}
                os.environ.update(mode)
                try:
                    code, out, err, _ = run_source(self.DICT_CHURN, report=True)
                finally:
                    for name, value in saved.items():
                        os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value)
                self.assertEqual((code, out), (0, "40 [ق1] [ج]\n"))
                self.assertRegex(err, r"^\[ذاكرة\] كل القيم المُدارة حُرّرت \(عددها \d+\)\.\n$")
                counts.add(err)
        self.assertEqual(len(counts), 1, "عدد القيم المُدارة المنشأة يختلف بين أوضاع القاموس")

    def test_dict_delete_that_forgets_to_release_is_reported_as_a_leak(self):
        broken = "from my_compiler import dict_impl\ndict_impl.PLANTED_FAULT = 'leak'"
        code, out, err, _ = run_source(self.DICT_CHURN, report=True, mutate=broken)
        self.assertEqual((code, out), (0, "40 [ق1] [ج]\n"))
        # عشرون مفتاحاً محذوفاً: لكلٍّ نص المفتاح وقائمته والنص الذي فيها
        self.assertIn("قيم مُدارة لم تُحرَّر: 60 من", err)

    def test_dict_free_that_releases_deleted_entries_again_is_caught(self):
        broken = "from my_compiler import dict_impl\ndict_impl.PLANTED_FAULT = 'double'"
        # اثنا عشر مفتاحاً: فوق عتبة القاموس الصغير، فالحذف يترك شاهداً
        program = ('ق قاموس[نص, عدد] = {}\nلكل ع في مدى(0, 12):\n    ق["ا" + نص(ع)] = ع\n'
                   'احذف(ق, "ا1")\nاطبع(طول(ق))\n')
        self.assertEqual(run_source(program, "--debug-mem")[:3], (0, "11\n", ""))
        code, _, err, _ = run_source(program, "--debug-mem", mutate=broken)
        self.assertEqual(code, 1)
        self.assertIn(INTERNAL, err)



    def test_array_inside_a_dict_value_survives_compaction_during_index_evaluation(self):
        """
        مصفوفة داخل قيمة قاموس، والفهرس استدعاء يحذف ويدرج حتى تُرصّ مدخلات القاموس. القراءة محددة: ما كان في
        المصفوفة قبل تقييم الفهرس. الكتابة حدّ معروف (docs/semantics.md): أي مدخل يُكتب فيه غير محدد، لكن
        الذاكرة سليمة: لا خطأ من الكاشف ولا تسريب، والبرنامج يكمل. يُفحص في مسارات القاموس.
        """
        program = (
            'هيكل صف:\n    خانات مصفوفة[عدد, 3]\n'
            'جدول قاموس[عدد, صف] = {}\n'
            'لكل ع في مدى(0, 40):\n    جدول[ع] = صف([ع, ع + 1, ع + 2])\n'
            'داله يرص() عدد:\n    عام جدول\n'
            '    لكل ع في مدى(0, 30):\n        اذا يوجد(جدول, ع):\n            احذف(جدول, ع)\n'
            '    لكل ع في مدى(100, 130):\n        جدول[ع] = صف([0, 0, 0])\n'
            '    لكل ع في مدى(100, 130):\n        احذف(جدول, ع)\n'
            '    ارجع 1\n'
            'س = جدول[35].خانات[يرص()]\n'                # قراءة: المصفوفة تُنسخ قبل تقييم الفهرس، فالمقروء محدد
            'اطبع(طول(جدول), " ", جدول[35].خانات[1], " ", س)\n'
            'جدول[36].خانات[يرص()] = 7\n'                # كتابة: الموضع قد يكون لمدخل آخر
            'اطبع(طول(جدول))\n'
        )
        for mode in ({}, {"MEEM_DICT_SMALL": "0"}, {"MEEM_DICT_SMALL": "1000000000"}):
            with self.subTest(mode=mode):
                saved = {name: os.environ.get(name) for name in mode}
                os.environ.update(mode)
                try:
                    code, out, err, _ = run_source(program, report=True)
                finally:
                    for name, value in saved.items():
                        os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value)
                self.assertEqual((code, out), (0, "10 36 36\n10\n"))
                self.assertRegex(err, r"^\[ذاكرة\] كل القيم المُدارة حُرّرت \(عددها \d+\)\.\n$")


if __name__ == "__main__":
    unittest.main()
