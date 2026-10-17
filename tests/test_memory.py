# my_compiler/tests/test_memory.py
"""
إدارة الذاكرة — النموذج الانتقالي في 0.7.0 (docs/manual-memory.md، docs/migration-log.md):

  * النص شريحة لا تملك (الخطوة 3): لا عدّ له. مخزنه من المخصص الافتراضي، ويعود بـ حرر(نص) أو عند الخروج؛
    ومع --debug-mem ما لم يُحرَّر منه سطر «معلومة» (القرار 5). الإلحاق في المكان آمن بلا عدّ، ونص مُرِّر لـ C
    لا يُلحق به في مكانه.
  * القائمة والقاموس بلا عدّ (الخطوة 4): يعرفان مخصصهما ويُعادان بـ حرر أو عند الخروج. كل برنامج مرجعي يعطي
    الناتج نفسه ورمز الخروج نفسه مع --debug-mem وبدونه، بلا خطأ داخلي. وأخطاء مزروعة في إعادة الحاويات يكشفها
    وضع الكشف. (جدول تصنيف الملكية باقٍ حتى حذف آلية العدّ.)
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


DEFAULT_INFO = re.compile(r"\[ذاكرة\] معلومة: كتل لم تُحرَّر من الافتراضي: (\d+) \((\d+) بايت\)[^\n]*\n(  [^\n]*\n)*")


def default_blocks(err):
    """عدد ما لم يُحرَّر من الافتراضي في تقرير --debug-mem (سطر «معلومة»)، أو صفر."""
    found = DEFAULT_INFO.search(err)
    return int(found.group(1)) if found else 0


def without_default_info(err):
    """التقرير بلا سطر «معلومة» الافتراضي وما تحته (ما يبقى: الخانات والقيم المُدارة والإنذارات)."""
    return DEFAULT_INFO.sub("", err)


class StringValueTests(unittest.TestCase):
    """النص شريحة لا تملك (0.7.0): كل مصدر للنصوص يعمل كما كان، ووضع الكشف لا يغيّر الناتج."""

    def test_every_string_source_works_the_same_with_and_without_debug_mem(self):
        plain = run_source(ALL_STRING_SOURCES, stdin="سطر مُدخل\n".encode("utf-8"))
        checked = run_source(ALL_STRING_SOURCES, "--debug-mem", stdin="سطر مُدخل\n".encode("utf-8"))
        self.assertEqual((plain[0], plain[2]), (0, ""))
        self.assertNotIn(INTERNAL, checked[2])
        self.assertEqual(checked[:2], plain[:2])
        self.assertIn("حرفيّ|حرفيّ و121.5صوابح|رفي|ا-ب-ج|ا+ب+ج|سطر مُدخل|حرفيّ|ا+ب+ج|سطر مُدخل|ج", plain[1])
        # ما لم يُحرَّر من النصوص معلومة وحدها: لا خانة ولا قيمة مُدارة باقية
        self.assertEqual(without_default_info(checked[2]), "")
        self.assertGreater(default_blocks(checked[2]), 0)

    def test_generated_code_never_calls_strdup_itself(self):
        source = ALL_STRING_SOURCES.replace('خارجي داله انسخ_سي(ن نص) نص_مملوك باسم "strdup"\n', "").replace(
            'انسخ_سي("من سي")', '"-"')
        code, _, err, ir_text = run_source(source, "--emit-ir", stdin=b"x\n")
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("strdup", ir_text)
        # الحرفيّ بايتات ثابتة في الصورة، لا نسخة على الكومة ولا رأس
        self.assertIn('@"str_lit_0" = internal constant [', ir_text)

    def test_freeing_a_string_returns_its_buffer(self):
        loop = 'مج = 0\nلكل ع في مدى(0, 1000):\n    ن = نص(ع) + "-"\n    مج += طول(ن)\n{free}اطبع(مج)\n'
        kept = run_source(loop.format(free=""), "--debug-mem")
        freed = run_source(loop.format(free="    حرر(ن)\n"), "--debug-mem")
        self.assertEqual((kept[:2], freed[:2]), ((0, "3890\n"), (0, "3890\n")))
        self.assertEqual(default_blocks(kept[2]), 1000)          # مخزن واحد لكل دمج (نص(ع) يُكتب فيه مباشرة)
        self.assertEqual(default_blocks(freed[2]), 0)
        self.assertEqual(run_source(loop.format(free="    حرر(ن)\n"))[1:3], ("3890\n", ""))

    def test_freeing_a_string_without_its_own_buffer_is_a_runtime_error(self):
        for program, message in (
                ('س = "حرفيّ"\nحرر(س)\n', "تحرير نص لا يملك مخزناً"),
                ('س = "ا" + نص(1)\nحرر(س)\nحرر(س)\n', "تحرير نص لا يملك مخزناً"),     # صار لاشيء بعد الأول
                ('س = "ا" + نص(1)\nب = س\nحرر(س)\nحرر(ب)\n', "تحرير مزدوج")):
            with self.subTest(program=program):
                options = ("--debug-mem",) if message == "تحرير مزدوج" else ()
                code, _, err, _ = run_source(program, *options)
                self.assertEqual(code, 3, err)
                self.assertIn(message, err)


class ManagedValueDetectorTests(unittest.TestCase):
    """تقرير --debug-mem: الخانات بمواضعها، وما لم يُحرَّر من الافتراضي (نصوص وحاويات) معلومة بمواضعها."""

    # خانة لم تُحرَّر، وقائمة وقاموس فيها، وقائمة مؤقتة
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
        self.assertTrue(err.startswith("[ذاكرة] خانات لم تُحرَّر: 1 من 1 (16 بايت)\n"
                                       "  سطر 4: مؤشر[هيكل علبة] × 1\n"), err)
        # القائمتان والقاموس: رأس وبيانات لكل قائمة، ورأس ومفاتيح وقيم للقاموس، بسطر إنشائها
        self.assertEqual(default_blocks(err), 7, err)
        self.assertIn("  سطر 5: ", err)
        self.assertIn("  سطر 4: ", err)

    def test_debug_mem_reports_leaks_and_is_silent_when_all_is_freed(self):
        self.assertEqual(run_source(self.PROGRAM, "--debug-mem")[2], run_source(self.PROGRAM, report=True)[2])
        self.assertEqual(run_source(self.PROGRAM)[1:3], ("211\n", ""))
        clean = 'ق = [1, 2]\nن = "ا" + نص(طول(ق))\nاطبع(ن)\nحرر(ن)\nحرر(ق)\n'
        self.assertEqual(run_source(clean, "--debug-mem")[1:3], ("ا2\n", ""))

    def test_program_without_managed_values_reports_nothing(self):
        self.assertEqual(run_source("س = 5\nاطبع(س * 2)\n", report=True)[1:3], ("10\n", ""))

    def test_all_freed_reports_nothing(self):
        code, out, err, _ = run_source('ق = [1, 2]\nن = "ا" + نص(طول(ق))\nاطبع(ن)\nحرر(ن)\nحرر(ق)\n', report=True)
        self.assertEqual((code, out, err), (0, "ا2\n", ""))


class NoReferenceCountingTests(unittest.TestCase):
    """
    الإثبات الآلي قبل حذف آلية العدّ (docs/migration-log.md): مع MEEM_FORBID_RC=1 كل مدخل إليها خطأ داخلي. المجموعة
    كلها تُشغَّل به (python -m my_compiler.tests مع المتغير)؛ وهذا الاختبار يثبت أن الحارس يلتقط اعتماداً مزروعاً.
    """

    def test_guard_catches_a_planted_dependency(self):
        program = 'ق = [1, 2]\nب = ق\nاطبع(ب)\n'
        saved = os.environ.get("MEEM_FORBID_RC")
        os.environ["MEEM_FORBID_RC"] = "1"
        try:
            self.assertEqual(run_source(program)[:3], (0, "[1, 2]\n", ""))
            code, out, err, _ = run_source(program, mutate='codegen.MANAGED_KINDS = ("list",)')
        finally:
            os.environ.pop("MEEM_FORBID_RC") if saved is None else os.environ.__setitem__("MEEM_FORBID_RC", saved)
        self.assertEqual(code, 1, err)
        self.assertIn("آلية العدّ المرجعي استُعملت", out + err)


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


EXIT_LINE = re.compile(r"--- exit: (-?\d+) ---")


def run_program(path, debug):
    """برنامج مرجعي بخياراته وإدخاله، مع --debug-mem أو بدونه: (رمز الخروج، stdout، stderr)."""
    base = os.path.splitext(path)[0]
    stdin_data = b""
    if os.path.exists(base + ".in"):
        with open(base + ".in", "rb") as f:
            stdin_data = f.read()
    options = test_golden.default_options(path)
    if os.path.exists(base + ".args"):
        with open(base + ".args", encoding="utf-8") as f:
            options = [line.strip() for line in f if line.strip()]
    if debug and "--debug-mem" not in options:
        options = options + ["--debug-mem"]
    if not debug:
        options = [o for o in options if o != "--debug-mem"]
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT)
    env.pop(REPORT_ENV, None)
    proc = subprocess.run([sys.executable, "-m", "my_compiler.main", path] + options, input=stdin_data,
                          capture_output=True, cwd=PROJECT_ROOT, env=env, timeout=300)
    return proc.returncode, proc.stdout.decode("utf-8", errors="replace"), proc.stderr.decode("utf-8", errors="replace")


class DebugModeAgreesTests(unittest.TestCase):
    """
    بديل «صفر باقٍ» (حين كان العدّ): كل برنامج مرجعي يعطي مع --debug-mem الناتج نفسه ورمز الخروج نفسه، بلا خطأ داخلي
    من الكاشف. وضع الكشف لا يغيّر ما يفعله البرنامج؛ يضيف التقرير على stderr وحده. (برنامج يقف بخطأ يكشفه وضع
    الكشف وحده، كالاستعمال بعد التحرير، رمزه في وضع الكشف هو المسجَّل في ملفه.)
    """


def _make_agree_test(path):
    def test(self):
        with open(os.path.splitext(path)[0] + ".out", encoding="utf-8") as f:
            golden_exit = int(EXIT_LINE.search(f.read()).group(1))
        code, out, err = run_program(path, debug=True)
        self.assertNotIn(INTERNAL, err)
        self.assertEqual(code, golden_exit, err)
        if code != 0:
            return          # خطأ ترجمة أو تشغيل: الناتج حتى موضع الخطأ
        plain_code, plain_out, _ = run_program(path, debug=False)
        self.assertEqual((plain_code, plain_out), (code, out))
    return test


for _path in test_golden.discover_programs():
    _rel = os.path.splitext(os.path.relpath(_path, test_golden.PROGRAMS_DIR))[0]
    setattr(DebugModeAgreesTests, "test_" + _rel.replace(os.sep, "__"), _make_agree_test(_path))


class ReferenceCountingTests(unittest.TestCase):
    """(الاسم باقٍ للتاريخ) الذاكرة بلا عدّ: الحاويات والنصوص، والإلحاق، والقاموس، وأخطاء مزروعة يكشفها وضع الكشف."""

    def test_a_cycle_through_lists_is_harmless(self):
        # بلا عدّ لا تسرّب الدورة شيئاً لا يتسرّبه غيرها: ما لم يُحرَّر يعود عند الخروج، والتقرير يذكره معلومة
        program = ('هيكل عقدة:\n    اسم نص\n    ابناء قائمة[عقدة] = []\n'
                   'ن = عقدة("ا" + نص(1))\nاضف(ن.ابناء, ن)\nاطبع(طول(ن.ابناء))\n')
        code, out, err, _ = run_source(program, report=True)
        self.assertEqual((code, out), (0, "1\n"))
        self.assertEqual(without_default_info(err), "")
        self.assertGreater(default_blocks(err), 0)

    def test_freeing_an_outer_list_does_not_follow_into_inner_lists(self):
        # حرر لا يتبع: القوائم الداخلية تبقى صالحة بعد تحرير الخارجية
        program = ('داخلية = [1, 2]\nخارجية = [داخلية, [3]]\nحرر(خارجية)\nاضف(داخلية, 9)\nاطبع(داخلية)\n'
                   'حرر(داخلية)\n')
        code, out, err, _ = run_source(program, "--debug-mem")
        self.assertEqual((code, out), (0, "[1, 2, 9]\n"), err)
        self.assertEqual(default_blocks(err), 2)                # [3] وحدها: رأسها وبياناتها

    def test_freed_container_memory_goes_back(self):
        loop = 'مج = 0\nلكل ع في مدى(0, 1000):\n    ق = [ع, ع]\n    مج += ق[1]\n{free}اطبع(مج)\n'
        kept = run_source(loop.format(free=""), "--debug-mem")
        freed = run_source(loop.format(free="    حرر(ق)\n"), "--debug-mem")
        self.assertEqual((kept[:2], freed[:2]), ((0, "499500\n"), (0, "499500\n")))
        self.assertEqual((default_blocks(kept[2]), default_blocks(freed[2])), (2000, 0))

    def test_double_free_of_a_container_is_a_runtime_error(self):
        program = 'ق = [1]\nب = ق\nحرر(ق)\nحرر(ب)\n'
        code, _, err, _ = run_source(program, "--debug-mem")
        self.assertEqual(code, 3, err)
        self.assertIn("تحرير مزدوج: الحاوية حُرّرت من قبل", err)
        code, _, err, _ = run_source('ق = [1]\nحرر(ق)\nحرر(ق)\n')
        self.assertEqual(code, 3)
        self.assertIn("تحرير حاوية قيمتها لاشيء", err)

    # ------------------------------------------------------------ الإلحاق في المكان (بلا عدّ، 0.7.0)

    def buffers(self, program):
        """(عدد مخازن النصوص التي بقيت من الافتراضي، الناتج) مع --debug-mem: كل مخزن أُنشئ يبقى ما لم يُحرَّر."""
        code, out, err, _ = run_source(program, "--debug-mem")
        self.assertEqual(code, 0, err)
        self.assertNotIn(INTERNAL, err)
        return default_blocks(err), out

    def test_append_reuses_the_string_when_nothing_else_holds_it(self):
        loop = 'ن = "" + نص(0)\nلكل ع في مدى(0, 500):\n    ن = ن + "ا"\nاطبع(طول(ن))\n'
        count, out = self.buffers(loop)
        self.assertEqual(out, "501\n")
        self.assertLess(count, 12)                  # المخزن يتضاعف عند الامتلاء: مخازن قليلة، لا خمسمئة نسخة

    def test_append_copies_when_the_string_has_another_holder(self):
        # الإلحاق في المكان لا يمسّ ما يراه نص آخر في المخزن نفسه؛ ونص لا ينتهي حيث ينتهي المخزن ينسخ
        shared = 'ن = "ا" + نص(1)\nب = ن\nن = ن + "ج"\nب = ب + "د"\nاطبع(ب, " ", ن)\n'
        count, out = self.buffers(shared)
        self.assertEqual(out, "ا1د ا1ج\n")
        self.assertEqual(count, 3)                  # «ا1» (نص(1) يُكتب فيه مباشرة)، المخزن الأكبر لـ ن، ثم نسخة لـ ب

    def test_append_never_touches_a_string_that_was_passed_to_c(self):
        """
        نص مُرِّر لدالة C قد تحتفظ بعنوان بايتاته: لا يُلحق به في مكانه بعدها (لا يُكتب فوق صفره المنهي): الإلحاق
        ينشئ مخزناً جديداً كما لو كان للنص حامل آخر.
        """
        plain = 'س = "ا" + نص(1)\nس = س + "ب"\nس = س + "ج"\nاطبع(س)\n'
        passed = ('خارجي داله طول_سي(ن نص) حجم باسم "strlen"\n'
                  'س = "ا" + نص(1)\nس = س + "ب"\nاطبع(طول_سي(س))\nس = س + "ج"\nاطبع(س)\n')
        plain_count, plain_out = self.buffers(plain)
        passed_count, passed_out = self.buffers(passed)
        self.assertEqual((plain_out, passed_out), ("ا1بج\n", "5\nا1بج\n"))
        self.assertEqual(passed_count, plain_count + 1)

    PUTENV = (
        'خارجي داله ضع_في_البيئة(ن نص) عدد32 باسم "putenv"\n'
        'خارجي داله بيئة(اسم نص) نص باسم "getenv"\n'
        'س = "MEEM_INTERIOR_TEST=" + "قيمة" + نص(1)\n'
        'س = س + "!"\n'                       # مخزن بسعة فائضة: الإلحاق التالي يصلح في مكانه لولا التجميد
        'ضع_في_البيئة(س)\n'               # putenv تحتفظ بالمؤشر نفسه: البيئة تشير إلى بايتات س
        'س = س + "+ملحق"\n'
        'اطبع(بيئة("MEEM_INTERIOR_TEST"), " | ", س)\n'
    )

    def test_c_keeps_seeing_the_bytes_it_was_given(self):
        for options in ((), ("--debug-mem",)):
            with self.subTest(options=options):
                code, out, err, _ = run_source(self.PUTENV, *options)
                self.assertEqual((code, out), (0, "قيمة1! | MEEM_INTERIOR_TEST=قيمة1!+ملحق\n"), err)

    def test_without_the_mark_c_would_see_the_appended_bytes(self):
        # الخطأ المزروع: التجميد معطَّل، فيُلحق في المكان وتتغير البايتات التي تحتفظ بها C
        unmarked = ("def no_mark(cg):\n"
                    "    f = runtime_lib.FnBuilder(cg, '_str_foreign', runtime_lib.VOID, [runtime_lib.STR_TYPE])\n"
                    "    f.b.ret_void()\n"
                    "    return f.fn\n"
                    "runtime_lib.RUNTIME_BUILDERS['str_foreign'] = no_mark")
        code, out, _, _ = run_source(self.PUTENV, mutate=unmarked)
        self.assertEqual(code, 0)
        self.assertNotEqual(out, "قيمة1! | MEEM_INTERIOR_TEST=قيمة1!+ملحق\n")

    def test_append_reads_the_variable_before_a_call_that_reassigns_it(self):
        program = ('ن = "اصل" + نص(1)\n'
                   'داله يغيّر() نص:\n    عام ن\n    ن = "تغيّر"\n    ارجع "+ذيل"\n'
                   'ن = ن + يغيّر()\nاطبع(ن)\n'
                   'م = "م" + نص(2)\nم = م + م + "!"\nاطبع(م)\n')
        _count, out = self.buffers(program)
        self.assertEqual(out, "اصل1+ذيل\nم2م2!\n")

    def test_compound_append_is_the_in_place_append(self):
        """س += ذيل اختصار لـ س = س + ذيل بالمسار نفسه: خمسمئة إلحاق في مخازن قليلة."""
        loop = 'ن = "" + نص(0)\nلكل ع في مدى(0, 500):\n    ن += "ا"\nاطبع(طول(ن))\n'
        long_form = loop.replace('ن += "ا"', 'ن = ن + "ا"')
        self.assertEqual(self.buffers(loop), self.buffers(long_form))
        self.assertEqual(self.buffers(loop)[1], "501\n")

    def test_compound_append_everywhere_is_correct(self):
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
        code, out, err, _ = run_source(program, report=True)
        self.assertEqual((code, out), (0, "ا1 ا1با1ب ع0+ذيل [x11, y] {م: قيمة2!} اسم3-x11 خانة4+ ا1!ا1!\n"), err)
        self.assertEqual(without_default_info(err), "[ذاكرة] كل الخانات حُرّرت (عددها 1).\n")

    def test_container_buffer_freed_twice_is_caught_in_debug_mode(self):
        # خطأ مزروع: إعادة الحاوية تعيد بياناتها مرتين
        broken = ("old = runtime_lib.mem_free\n"
                  "def twice(cg, b, allocator, p):\n"
                  "    old(cg, b, allocator, p)\n"
                  "    old(cg, b, allocator, p)\n"
                  "runtime_lib.mem_free = twice")
        program = 'ق = [1, 2]\nاطبع(ق)\nحرر(ق)\n'
        self.assertEqual(run_source(program, "--debug-mem")[:3], (0, "[1, 2]\n", ""))
        code, _, err, _ = run_source(program, "--debug-mem", mutate=broken)
        self.assertEqual(code, 1)
        self.assertIn(INTERNAL, err)

    def test_missing_free_is_reported(self):
        # خطأ مزروع: إعادة الحاوية تنسى بياناتها، فيبقى مخزن واحد بعد حرر
        broken = ("old = runtime_lib.mem_free\n"
                  "calls = []\n"
                  "def forgetful(cg, b, allocator, p):\n"
                  "    calls.append(1)\n"
                  "    if len(calls) > 1:\n"
                  "        old(cg, b, allocator, p)\n"
                  "runtime_lib.mem_free = forgetful")
        program = 'ق = [1, 2]\nاطبع(ق)\nحرر(ق)\n'
        code, out, err, _ = run_source(program, "--debug-mem", mutate=broken)
        self.assertEqual((code, out), (0, "[1, 2]\n"))
        self.assertEqual(default_blocks(err), 1)

    # ------------------------------------------------------------ القاموس: الشواهد ونسخ المفاتيح

    DICT_CHURN = (
        'ق قاموس[نص, قائمة[نص]] = {}\n'
        'لكل ع في مدى(0, 40):\n    مفتاح = "م" + نص(ع)\n    ق[مفتاح] = ["ق" + نص(ع)]\n    حرر(مفتاح)\n'
        'لكل ع في مدى(0, 40, 2):\n    مفتاح = "م" + نص(ع)\n    احذف(ق, مفتاح)\n    حرر(مفتاح)\n'
        'لكل ع في مدى(40, 60):\n    مفتاح = "م" + نص(ع)\n    ق[مفتاح] = ["ج"]\n    حرر(مفتاح)\n'
        'اطبع(طول(ق), " ", ق["م1"], " ", ق["م59"])\n'
        'حرر(ق)\n'
    )

    def run_modes(self, program, mutate=None):
        results = []
        for mode in ({}, {"MEEM_DICT_SMALL": "0"}, {"MEEM_DICT_SMALL": "1000000000"}):
            with self.subTest(mode=mode):
                saved = {name: os.environ.get(name) for name in mode}
                os.environ.update(mode)
                try:
                    results.append(run_source(program, "--debug-mem", mutate=mutate))
                finally:
                    for name, value in saved.items():
                        os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value)
        return results

    def test_deleted_dict_entries_give_back_their_key_copies_exactly_once(self):
        """
        المحذوف تُعاد نسخة مفتاحه عند حذفه، لا مرة ثانية عند الرصّ ولا عند إعادة القاموس؛ في كل أوضاع القاموس.
        الباقي من الافتراضي: القوائم داخل القاموس ونصوصها (حرر لا يتبع)، والعدد واحد في الأوضاع كلها.
        """
        counts = set()
        for code, out, err, _ in self.run_modes(self.DICT_CHURN):
            self.assertEqual((code, out), (0, "40 [ق1] [ج]\n"), err)
            self.assertNotIn(INTERNAL, err)
            self.assertEqual(without_default_info(err), "")
            counts.add(default_blocks(err))
        self.assertEqual(len(counts), 1, "عدد ما يبقى يختلف بين أوضاع القاموس")

    def test_dict_delete_that_forgets_its_key_copy_is_reported(self):
        broken = "from my_compiler import dict_impl\ndict_impl.PLANTED_FAULT = 'leak'"
        (clean,) = self.run_modes(self.DICT_CHURN)[:1]
        code, out, err, _ = run_source(self.DICT_CHURN, "--debug-mem", mutate=broken)
        self.assertEqual((code, out), (0, "40 [ق1] [ج]\n"))
        # عشرون مفتاحاً محذوفاً: لكلٍّ نسخة لم تُعد
        self.assertEqual(default_blocks(err), default_blocks(clean[2]) + 20)

    def test_dict_free_that_frees_deleted_entries_again_is_caught(self):
        broken = "from my_compiler import dict_impl\ndict_impl.PLANTED_FAULT = 'double'"
        # اثنا عشر مفتاحاً: فوق عتبة القاموس الصغير، فالحذف يترك شاهداً
        program = ('ق قاموس[نص, عدد] = {}\nلكل ع في مدى(0, 12):\n    ق["ا" + نص(ع)] = ع\n'
                   'احذف(ق, "ا1")\nاطبع(طول(ق))\nحرر(ق)\n')
        clean = run_source(program, "--debug-mem")
        self.assertEqual((clean[:2], without_default_info(clean[2])), ((0, "11\n"), ""))
        # إعادة القاموس تعيد نسخة مفتاح المحذوف مرة ثانية فيكشفها وضع الكشف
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
                self.assertNotIn(INTERNAL, err)
                self.assertEqual(without_default_info(err), "")


if __name__ == "__main__":
    unittest.main()
