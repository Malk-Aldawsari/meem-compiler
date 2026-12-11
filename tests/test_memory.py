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

from .. import codegen
from . import test_golden

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
INTERNAL = "[internal memory-management error]"
REPORT_ENV = "MEEM_RC_REPORT"      # مع --debug-mem: يطبع سطر «حُرّرت كلها» أيضاً، لا الباقي وحده

# برنامج يمرّ بكل مصدر لقيمة نص: حرفيّ، دمج، تحويل، قص، تقسيم، دمج قائمة، استبدال، إدخال، قاموس، FFI، نسخ
ALL_STRING_SOURCES = 'extern func env(name str) str? as "getenv"\nextern func copy_of_c(n str) owned_str as "strdup"\nstruct record:\n    name str\n    tags list[str] = []\na = "literal"\nb = a + " and " + str(12) + str(1.5) + str(true) + str(\'ح\')\nc = substr(b, 1, 4)\najzaa = split("a,b,c", ",")\nd = join(ajzaa, "-")\nh = upper(lower(replace(d, "-", "+")))\nline = read_line()\nif line == nil:\n    line = ""\nq = {"key": a}\nq[c] = h\nx = record(line, ajzaa)\nn = copy(x)\nprint(a, "|", b, "|", c, "|", d, "|", h, "|", line, "|", q["key"], "|", q[c], "|", n.name, "|", n.tags[2])\nprint(env("NO_SUCH_VARIABLE"), "|", copy_of_c("from C"), "|", len(b))\nfor sub in ajzaa:\n    print(sub + "!")\n'


def run_source(source, *options, stdin=b"", mutate=None, report=False):
    """
    يشغّل برنامجاً؛ mutate: سطور بايثون تُنفَّذ قبل المجمّع (لزرع خطأ في المجمّع نفسه)؛
    report: تقرير القيم المُدارة الباقية مع --debug-mem.
    """
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "program.me")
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
        ir_path = os.path.join(tmp, "program.ll")
        ir_text = None
        if os.path.exists(ir_path):
            with open(ir_path, encoding="utf-8") as f:
                ir_text = f.read()
    return proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8"), ir_text


DEFAULT_INFO = re.compile(r"\[memory\] note: blocks not freed from default: (\d+) \((\d+) bytes\)[^\n]*\n(  [^\n]*\n)*")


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
        plain = run_source(ALL_STRING_SOURCES, stdin="input line\n".encode("utf-8"))
        checked = run_source(ALL_STRING_SOURCES, "--debug-mem", stdin="input line\n".encode("utf-8"))
        self.assertEqual((plain[0], plain[2]), (0, ""))
        self.assertNotIn(INTERNAL, checked[2])
        self.assertEqual(checked[:2], plain[:2])
        self.assertIn("literal|literal and 121.5trueح|ite|a-b-c|A+B+C|input line|literal|A+B+C|input line|c", plain[1])
        # ما لم يُحرَّر من النصوص معلومة وحدها: لا خانة ولا قيمة مُدارة باقية
        self.assertEqual(without_default_info(checked[2]), "")
        self.assertGreater(default_blocks(checked[2]), 0)

    def test_generated_code_never_calls_strdup_itself(self):
        source = ALL_STRING_SOURCES.replace('extern func copy_of_c(n str) owned_str as "strdup"\n', "").replace(
            'copy_of_c("from C")', '"-"')
        code, _, err, ir_text = run_source(source, "--emit-ir", stdin=b"x\n")
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("strdup", ir_text)
        # الحرفيّ بايتات ثابتة في الصورة، لا نسخة على الكومة ولا رأس
        self.assertIn('@"str_lit_0" = internal constant [', ir_text)

    def test_freeing_a_string_returns_its_buffer(self):
        loop = 'mj = 0\nfor z in range(0, 1000):\n    n = str(z) + "-"\n    mj += len(n)\n{free}print(mj)\n'
        kept = run_source(loop.format(free=""), "--debug-mem")
        freed = run_source(loop.format(free='    free(n)\n'), "--debug-mem")
        self.assertEqual((kept[:2], freed[:2]), ((0, "3890\n"), (0, "3890\n")))
        self.assertEqual(default_blocks(kept[2]), 1000)          # مخزن واحد لكل دمج (نص(ع) يُكتب فيه مباشرة)
        self.assertEqual(default_blocks(freed[2]), 0)
        self.assertEqual(run_source(loop.format(free='    free(n)\n'))[1:3], ("3890\n", ""))

    def test_freeing_a_string_without_its_own_buffer_is_a_runtime_error(self):
        for program, message in (
                ('x = "literal"\nfree(x)\n', "freeing a str that owns no buffer"),
                ('x = "a" + str(1)\nfree(x)\nfree(x)\n', "freeing a str that owns no buffer"),     # صار لاشيء بعد الأول
                ('x = "a" + str(1)\nb = x\nfree(x)\nfree(b)\n', "a double free")):
            with self.subTest(program=program):
                options = ("--debug-mem",) if message == "a double free" else ()
                code, _, err, _ = run_source(program, *options)
                self.assertEqual(code, 3, err)
                self.assertIn(message, err)


class ManagedValueDetectorTests(unittest.TestCase):
    """تقرير --debug-mem: الخانات بمواضعها، وما لم يُحرَّر من الافتراضي (نصوص وحاويات) معلومة بمواضعها."""

    # خانة لم تُحرَّر، وقائمة وقاموس فيها، وقائمة مؤقتة
    PROGRAM = (
        'struct box:\n'
        '    q list[i64]\n'
        '    d map[i64, i64]\n'
        'e = new(box([1, 2], {1: 2}))\n'
        'mwqth = [7]\n'
        'print(len(e.q), len(e.d), len(mwqth))\n'
    )

    def test_report_counts_live_values_by_kind_and_site(self):
        code, out, err, _ = run_source(self.PROGRAM, report=True)
        self.assertEqual((code, out), (0, "211\n"))
        self.assertTrue(err.startswith("[memory] slots not freed: 1 of 1 (16 bytes)\n"
                                       "  line 4: pointer[struct box] × 1\n"), err)
        # القائمتان والقاموس: رأس وبيانات لكل قائمة، ورأس ومفاتيح وقيم للقاموس، بسطر إنشائها
        self.assertEqual(default_blocks(err), 7, err)
        self.assertIn("  line 5: ", err)
        self.assertIn("  line 4: ", err)

    def test_debug_mem_reports_leaks_and_is_silent_when_all_is_freed(self):
        self.assertEqual(run_source(self.PROGRAM, "--debug-mem")[2], run_source(self.PROGRAM, report=True)[2])
        self.assertEqual(run_source(self.PROGRAM)[1:3], ("211\n", ""))
        clean = 'q = [1, 2]\nn = "a" + str(len(q))\nprint(n)\nfree(n)\nfree(q)\n'
        self.assertEqual(run_source(clean, "--debug-mem")[1:3], ("a2\n", ""))

    def test_program_without_managed_values_reports_nothing(self):
        self.assertEqual(run_source('x = 5\nprint(x * 2)\n', report=True)[1:3], ("10\n", ""))

    def test_all_freed_reports_nothing(self):
        code, out, err, _ = run_source('q = [1, 2]\nn = "a" + str(len(q))\nprint(n)\nfree(n)\nfree(q)\n', report=True)
        self.assertEqual((code, out, err), (0, "a2\n", ""))


class NoReferenceCountingTests(unittest.TestCase):
    """
    الإثبات الآلي قبل حذف آلية العدّ وبعده (docs/migration-log.md): مع MEEM_FORBID_RC=1 طلب أي دالة من دوال العدّ
    خطأ داخلي. المجموعة كلها تُشغَّل به؛ وهذا الاختبار يثبت أن الحارس يلتقط اعتماداً مزروعاً.
    """

    def test_guard_catches_a_planted_dependency(self):
        program = 'q = [1, 2]\nb = q\nprint(b)\n'
        saved = os.environ.get("MEEM_FORBID_RC")
        os.environ["MEEM_FORBID_RC"] = "1"
        try:
            self.assertEqual(run_source(program)[:3], (0, "[1, 2]\n", ""))
            # اعتماد مزروع: المولّد يطلب دالة من دوال العدّ (حُذفت الآلية؛ الحارس يلتقط الطلب قبل البحث عنها)
            plant = ("old = codegen.CodeGenerator.generate\n"
                     "def generate(self, nodes):\n"
                     "    self.runtime('str_retain')\n"
                     "    return old(self, nodes)\n"
                     "codegen.CodeGenerator.generate = generate")
            code, out, err, _ = run_source(program, mutate=plant)
        finally:
            os.environ.pop("MEEM_FORBID_RC") if saved is None else os.environ.__setitem__("MEEM_FORBID_RC", saved)
        self.assertEqual(code, 1, err)
        self.assertIn("the reference-counting machinery was used", out + err)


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
        options = [o for o in options if o != "--release"] + ["--debug-mem"]
    if not debug:
        # بلا كاشف: الكاشف افتراضي في التشغيل المباشر منذ 0.10.0
        options = [o for o in options if o not in ("--debug-mem", "--debug")] + ["--release"]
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


def _fast_mode(path):
    """برنامج بـ --fast (0.12.0): لا كاشف معه ولا يجتمعان، ودلالته (التجاوز يلتف) غير دلالة الوضع الآمن."""
    args = os.path.splitext(path)[0] + ".args"
    return os.path.exists(args) and "--fast" in open(args, encoding="utf-8").read().split()


for _path in test_golden.discover_programs():
    if _fast_mode(_path):
        continue
    _rel = os.path.splitext(os.path.relpath(_path, test_golden.PROGRAMS_DIR))[0]
    setattr(DebugModeAgreesTests, "test_" + _rel.replace(os.sep, "__"), _make_agree_test(_path))


class ReferenceCountingTests(unittest.TestCase):
    """(الاسم باقٍ للتاريخ) الذاكرة بلا عدّ: الحاويات والنصوص، والإلحاق، والقاموس، وأخطاء مزروعة يكشفها وضع الكشف."""

    def test_a_cycle_through_lists_is_harmless(self):
        # بلا عدّ لا تسرّب الدورة شيئاً لا يتسرّبه غيرها: ما لم يُحرَّر يعود عند الخروج، والتقرير يذكره معلومة
        program = ('struct node:\n    name str\n    children list[node] = []\n'
                   'n = node("a" + str(1))\nappend(n.children, n)\nprint(len(n.children))\n')
        code, out, err, _ = run_source(program, report=True)
        self.assertEqual((code, out), (0, "1\n"))
        self.assertEqual(without_default_info(err), "")
        self.assertGreater(default_blocks(err), 0)

    def test_freeing_an_outer_list_does_not_follow_into_inner_lists(self):
        # حرر لا يتبع: القوائم الداخلية تبقى صالحة بعد تحرير الخارجية
        program = ('inner = [1, 2]\nkharjya = [inner, [3]]\nfree(kharjya)\nappend(inner, 9)\nprint(inner)\n'
                   'free(inner)\n')
        code, out, err, _ = run_source(program, "--debug-mem")
        self.assertEqual((code, out), (0, "[1, 2, 9]\n"), err)
        self.assertEqual(default_blocks(err), 2)                # [3] وحدها: رأسها وبياناتها

    def test_freed_container_memory_goes_back(self):
        loop = 'mj = 0\nfor z in range(0, 1000):\n    q = [z, z]\n    mj += q[1]\n{free}print(mj)\n'
        kept = run_source(loop.format(free=""), "--debug-mem")
        freed = run_source(loop.format(free='    free(q)\n'), "--debug-mem")
        self.assertEqual((kept[:2], freed[:2]), ((0, "499500\n"), (0, "499500\n")))
        self.assertEqual((default_blocks(kept[2]), default_blocks(freed[2])), (2000, 0))

    def test_double_free_of_a_container_is_a_runtime_error(self):
        program = 'q = [1]\nb = q\nfree(q)\nfree(b)\n'
        code, _, err, _ = run_source(program, "--debug-mem")
        self.assertEqual(code, 3, err)
        self.assertIn("a double free: the container was already freed", err)
        code, _, err, _ = run_source('q = [1]\nfree(q)\nfree(q)\n')
        self.assertEqual(code, 3)
        self.assertIn("freeing a container whose value is nil", err)

    # ------------------------------------------------------------ الإلحاق في المكان (بلا عدّ، 0.7.0)

    def buffers(self, program):
        """(عدد64 مخازن النصوص التي بقيت من الافتراضي، الناتج) مع --debug-mem: كل مخزن أُنشئ يبقى ما لم يُحرَّر."""
        code, out, err, _ = run_source(program, "--debug-mem")
        self.assertEqual(code, 0, err)
        self.assertNotIn(INTERNAL, err)
        return default_blocks(err), out

    def test_append_reuses_the_string_when_nothing_else_holds_it(self):
        loop = 'n = "" + str(0)\nfor z in range(0, 500):\n    n = n + "a"\nprint(len(n))\n'
        count, out = self.buffers(loop)
        self.assertEqual(out, "501\n")
        self.assertLess(count, 12)                  # المخزن يتضاعف عند الامتلاء: مخازن قليلة، لا خمسمئة نسخة

    def test_append_copies_when_the_string_has_another_holder(self):
        # الإلحاق في المكان لا يمسّ ما يراه نص آخر في المخزن نفسه؛ ونص لا ينتهي حيث ينتهي المخزن ينسخ
        shared = 'n = "a" + str(1)\nb = n\nn = n + "c"\nb = b + "d"\nprint(b, " ", n)\n'
        count, out = self.buffers(shared)
        self.assertEqual(out, "a1d a1c\n")
        self.assertEqual(count, 3)                  # «ا1» (نص(1) يُكتب فيه مباشرة)، المخزن الأكبر لـ ن، ثم نسخة لـ ب

    def test_append_never_touches_a_string_that_was_passed_to_c(self):
        """
        نص مُرِّر لدالة C قد تحتفظ بعنوان بايتاته: لا يُلحق به في مكانه بعدها (لا يُكتب فوق صفره المنهي): الإلحاق
        ينشئ مخزناً جديداً كما لو كان للنص حامل آخر.
        """
        plain = 'x = "a" + str(1)\nx = x + "b"\nx = x + "c"\nprint(x)\n'
        passed = ('extern func length_c(n str) u64 as "strlen"\n'
                  'x = "a" + str(1)\nx = x + "b"\nprint(length_c(x))\nx = x + "c"\nprint(x)\n')
        plain_count, plain_out = self.buffers(plain)
        passed_count, passed_out = self.buffers(passed)
        self.assertEqual((plain_out, passed_out), ("a1bc\n", "3\na1bc\n"))
        self.assertEqual(passed_count, plain_count + 1)

    PUTENV = (
        'extern func da_fy_albyya(n str) i32 as "putenv"\n'
        'extern func env(name str) str? as "getenv"\n'
        'x = "MEEM_INTERIOR_TEST=" + "value" + str(1)\n'
        'x = x + "!"\n'                       # مخزن بسعة فائضة: الإلحاق التالي يصلح في مكانه لولا التجميد
        'da_fy_albyya(x)\n'               # putenv تحتفظ بالمؤشر نفسه: البيئة تشير إلى بايتات س
        'x = x + "+suffix"\n'
        'print(env("MEEM_INTERIOR_TEST"), " | ", x)\n'
    )

    def test_c_keeps_seeing_the_bytes_it_was_given(self):
        for options in ((), ("--debug-mem",)):
            with self.subTest(options=options):
                code, out, err, _ = run_source(self.PUTENV, *options)
                self.assertEqual((code, out), (0, "value1! | MEEM_INTERIOR_TEST=value1!+suffix\n"), err)

    def test_without_the_mark_c_would_see_the_appended_bytes(self):
        # الخطأ المزروع: التجميد معطَّل، فيُلحق في المكان وتتغير البايتات التي تحتفظ بها C
        unmarked = ("def no_mark(cg):\n"
                    "    f = runtime_lib.FnBuilder(cg, '_str_foreign', runtime_lib.VOID, [runtime_lib.STR_TYPE])\n"
                    "    f.b.ret_void()\n"
                    "    return f.fn\n"
                    "runtime_lib.RUNTIME_BUILDERS['str_foreign'] = no_mark")
        code, out, _, _ = run_source(self.PUTENV, mutate=unmarked)
        self.assertEqual(code, 0)
        self.assertNotEqual(out, "value1! | MEEM_INTERIOR_TEST=value1!+suffix\n")

    def test_append_reads_the_variable_before_a_call_that_reassigns_it(self):
        program = ('n = "original" + str(1)\n'
                   'func yghyr() str:\n    global n\n    n = "changed"\n    return "+tail"\n'
                   'n = n + yghyr()\nprint(n)\n'
                   'm = "m" + str(2)\nm = m + m + "!"\nprint(m)\n')
        _count, out = self.buffers(program)
        self.assertEqual(out, "original1+tail\nm2m2!\n")

    def test_compound_append_is_the_in_place_append(self):
        """س += ذيل اختصار لـ س = س + ذيل بالمسار نفسه: خمسمئة إلحاق في مخازن قليلة."""
        loop = 'n = "" + str(0)\nfor z in range(0, 500):\n    n += "a"\nprint(len(n))\n'
        long_form = loop.replace('n += "a"', 'n = n + "a"')
        self.assertEqual(self.buffers(loop), self.buffers(long_form))
        self.assertEqual(self.buffers(loop)[1], "501\n")

    def test_compound_append_everywhere_is_correct(self):
        program = (
            'struct card:\n    name str\n'
            'shared_name_n = "e" + str(0)\n'
            'func yghyr() str:\n    global shared_name_n\n    shared_name_n = "changed"\n    return "+tail"\n'
            'func local(x str) str:\n    x += "!"\n    n = x\n    n += n\n    return n\n'
            'n = "a" + str(1)\nb = n\nn += "b"\nn += n\n'                # حامل آخر، ثم المتغير في ذيله
            'shared_name_n += yghyr()\n'                                 # الذيل يسند إلى المتغير نفسه
            'q = ["x" + str(1), "y"]\nq[0] += "1"\n'
            'd = {"m": "value" + str(2)}\nd["m"] += "!"\n'
            'bt = card("name" + str(3))\nbt.name += "-" + q[0]\n'
            'e = new("slot" + str(4))\nderef(e) += "+"\n'
            'print(b, " ", n, " ", shared_name_n, " ", q, " ", d, " ", bt.name, " ", deref(e), " ", local(b))\n'
            'free(e)\n'
        )
        code, out, err, _ = run_source(program, report=True)
        self.assertEqual((code, out), (0, "a1 a1ba1b e0+tail [x11, y] {m: value2!} name3-x11 slot4+ a1!a1!\n"), err)
        self.assertEqual(without_default_info(err), "[memory] every slot was freed (1 of them).\n")

    def test_container_buffer_freed_twice_is_caught_in_debug_mode(self):
        # خطأ مزروع: إعادة الحاوية تعيد بياناتها مرتين
        broken = ("old = runtime_lib.mem_free\n"
                  "def twice(cg, b, allocator, p):\n"
                  "    old(cg, b, allocator, p)\n"
                  "    old(cg, b, allocator, p)\n"
                  "runtime_lib.mem_free = twice")
        program = 'q = [1, 2]\nprint(q)\nfree(q)\n'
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
        program = 'q = [1, 2]\nprint(q)\nfree(q)\n'
        code, out, err, _ = run_source(program, "--debug-mem", mutate=broken)
        self.assertEqual((code, out), (0, "[1, 2]\n"))
        self.assertEqual(default_blocks(err), 1)

    # ------------------------------------------------------------ القاموس: الشواهد ونسخ المفاتيح

    DICT_CHURN = (
        'q map[str, list[str]] = {}\n'
        'for z in range(0, 40):\n    key = "m" + str(z)\n    q[key] = ["q" + str(z)]\n    free(key)\n'
        'for z in range(0, 40, 2):\n    key = "m" + str(z)\n    remove(q, key)\n    free(key)\n'
        'for z in range(40, 60):\n    key = "m" + str(z)\n    q[key] = ["c"]\n    free(key)\n'
        'print(len(q), " ", q["m1"], " ", q["m59"])\n'
        'free(q)\n'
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
            self.assertEqual((code, out), (0, "40 [q1] [c]\n"), err)
            self.assertNotIn(INTERNAL, err)
            self.assertEqual(without_default_info(err), "")
            counts.add(default_blocks(err))
        self.assertEqual(len(counts), 1, "عدد ما يبقى يختلف بين أوضاع القاموس")

    def test_dict_delete_that_forgets_its_key_copy_is_reported(self):
        broken = "from my_compiler import dict_impl\ndict_impl.PLANTED_FAULT = 'leak'"
        (clean,) = self.run_modes(self.DICT_CHURN)[:1]
        code, out, err, _ = run_source(self.DICT_CHURN, "--debug-mem", mutate=broken)
        self.assertEqual((code, out), (0, "40 [q1] [c]\n"))
        # عشرون مفتاحاً محذوفاً: لكلٍّ نسخة لم تُعد
        self.assertEqual(default_blocks(err), default_blocks(clean[2]) + 20)

    def test_dict_free_that_frees_deleted_entries_again_is_caught(self):
        broken = "from my_compiler import dict_impl\ndict_impl.PLANTED_FAULT = 'double'"
        # اثنا عشر مفتاحاً: فوق عتبة القاموس الصغير، فالحذف يترك شاهداً
        program = ('q map[str, i64] = {}\nfor z in range(0, 12):\n    q["a" + str(z)] = z\n'
                   'remove(q, "a1")\nprint(len(q))\nfree(q)\n')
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
            'struct row:\n    slots array[i64, 3]\n'
            'table map[i64, row] = {}\n'
            'for z in range(0, 40):\n    table[z] = row([z, z + 1, z + 2])\n'
            'func yrs() i64:\n    global table\n'
            '    for z in range(0, 30):\n        if has(table, z):\n            remove(table, z)\n'
            '    for z in range(100, 130):\n        table[z] = row([0, 0, 0])\n'
            '    for z in range(100, 130):\n        remove(table, z)\n'
            '    return 1\n'
            'x = table[35].slots[yrs()]\n'                # قراءة: المصفوفة تُنسخ قبل تقييم الفهرس، فالمقروء محدد
            'print(len(table), " ", table[35].slots[1], " ", x)\n'
            'table[36].slots[yrs()] = 7\n'                # كتابة: الموضع قد يكون لمدخل آخر
            'print(len(table))\n'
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
