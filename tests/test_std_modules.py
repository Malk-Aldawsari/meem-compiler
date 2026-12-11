# my_compiler/tests/test_std_modules.py
"""
الوحدات القياسية «نظام» و«ملفات» و«عشوائي»، و«رياضيات.نسق»، والمدمجة انتهى_الدخل (docs/stdlib.md):
  * كل برنامج يُشغَّل مباشرةً ثم مبنياً (meem build) ويجب أن يتطابق الناتجان: stdout و stderr ورمز الخروج.
  * مولّد «عشوائي» يُقارن بتنفيذ مرجعي مستقل لـ xoshiro256** و splitmix64 مكتوب هنا ببايثون.
  * «نسق» يُقارن بتنسيق بايثون ‎"%.*f"‎ (تقريب القيمة الثنائية إلى الأقرب، والتساوي إلى الزوجي).
  * تبقى مسموحة مع --no-ffi، ودوالها الداخلية لا تُرى من برنامج المستخدم.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

from .. import build
from .test_memory import without_default_info

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MASK = (1 << 64) - 1
# MEEM_COMMAND: قائمة JSON بأمر مجمّع خارجي (الحزمة المضمَّنة) يُشغَّل به كل شيء بدل مجمّع هذه الشجرة.
# MEEM_RUN_PREFIX: قائمة JSON بأمر يُشغَّل داخله المجمّع والملف المبني (حاوية توزيعة: [podman, exec, -i, اسم]).
#   داخل الحاوية يُضبط مجلد العمل ومتغير البيئة بـ ‎/usr/bin/env -C‎، فيلزم أن يُرى المجلد المؤقت فيها بمساره.
EXTERNAL_COMMAND = json.loads(os.environ["MEEM_COMMAND"]) if os.environ.get("MEEM_COMMAND") else None
RUN_PREFIX = json.loads(os.environ["MEEM_RUN_PREFIX"]) if os.environ.get("MEEM_RUN_PREFIX") else []


def can_build():
    if EXTERNAL_COMMAND:
        return True                 # الحزمة فيها سلسلة الربط
    try:
        build.find_linker()
        return True
    except build.BuildError:
        return False


def signed(x):
    return x - (1 << 64) if x >> 63 else x


class Xoshiro:
    """المرجع: xoshiro256** ببذرة تُمدَّد بـ splitmix64 (من وصف مؤلفَيها، لا من كود المجمّع)."""

    def __init__(self, seed):
        x = seed & MASK
        self.s = []
        for _ in range(4):
            x = (x + 0x9E3779B97F4A7C15) & MASK
            z = x
            z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK
            z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK
            self.s.append(z ^ (z >> 31))

    @staticmethod
    def rotl(x, k):
        return ((x << k) | (x >> (64 - k))) & MASK

    def next(self):
        s = self.s
        result = (self.rotl((s[1] * 5) & MASK, 7) * 9) & MASK
        t = (s[1] << 17) & MASK
        s[2] ^= s[0]
        s[3] ^= s[1]
        s[1] ^= s[2]
        s[0] ^= s[3]
        s[2] ^= t
        s[3] = self.rotl(s[3], 45)
        return result

    def between(self, low, high):
        span = (high - low + 1) & MASK
        if span == 0:
            return signed(self.next())
        threshold = ((1 << 64) - span) % span
        while True:
            drawn = self.next()
            if drawn >= threshold:
                return signed((low + drawn % span) & MASK)

    def fraction(self):
        return (self.next() >> 11) / 9007199254740992.0


class StdModuleTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT)
        for name in ("MEEM_STDLIB", "MEEM_PATH"):
            self.env.pop(name, None)

    def write(self, source, name="program.me"):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(source)
        return path

    def launch(self, command, stdin, variables):
        """يشغّل أمراً في المجلد المؤقت ببيئته: على الجهاز مباشرة، أو داخل حاوية (RUN_PREFIX)."""
        if RUN_PREFIX:
            inside = ["/usr/bin/env", "-C", self.tmp.name] + [f"{k}={v}" for k, v in variables.items()]
            command, env = RUN_PREFIX + inside + command, None
        else:
            env = dict(self.env, **variables) if command[0] == sys.executable else \
                dict({"PATH": "/meem-test-no-such-directory"}, **variables)
        proc = subprocess.run(command, input=stdin, capture_output=True, cwd=self.tmp.name, env=env, timeout=120)
        return proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8")

    def compiler(self):
        return EXTERNAL_COMMAND or [sys.executable, "-m", "my_compiler.main"]

    def variables(self):
        extra = {"MEEM_VARIABLE": self.env["MEEM_VARIABLE"]} if "MEEM_VARIABLE" in self.env else {}
        if self.env.get("MEEM_RC_REPORT"):
            extra["MEEM_RC_REPORT"] = self.env["MEEM_RC_REPORT"]
        if self.env.get("TZ"):
            extra["TZ"] = self.env["TZ"]
        return extra

    def direct(self, source, *options, args=(), stdin=b""):
        path = self.write(source)
        command = self.compiler() + [path, "--strict", *options]
        if args:
            command += ["--", *args]
        return self.launch(command, stdin, self.variables())

    def built(self, source, *options, args=(), stdin=b""):
        path = self.write(source)
        exe = os.path.join(self.tmp.name, "مبني")
        code, out, err = self.launch(self.compiler() + ["build", path, "-o", exe, "--strict", *options], b"", {})
        self.assertEqual(code, 0, err)
        return self.launch([exe, *args], stdin, {"MEEM_VARIABLE": "value"})

    def both(self, source, *options, args=(), stdin=b""):
        """يشغّل مباشرةً ومبنياً، يتحقق أن الناتجين واحد، ويرجعه."""
        self.env["MEEM_VARIABLE"] = "value"
        result = self.direct(source, *options, args=args, stdin=stdin)
        if can_build():
            self.assertEqual(self.built(source, *options, args=args, stdin=stdin), result, "الملف المبني يخالف التشغيل المباشر")
        return result

    # ------------------------------------------------------------ نظام
    def test_arguments_environment_and_exit_code(self):
        program = ('import os\n'
                   'ws = os.args()\n'
                   'print(len(ws), " ", ws)\n'
                   'print(os.env("MEEM_VARIABLE"), " ", os.env("NO_SUCH_VARIABLE_AT_ALL") == nil)\n'
                   'print("before exiting")\n'
                   'os.exit(len(ws))\n'
                   'print("not printed")\n')
        self.assertEqual(self.both(program), (0, "0 []\nvalue true\nbefore exiting\n", ""))
        self.assertEqual(self.both(program, args=["first", "second with space", "--option", ""]),
                         (4, "4 [first, second with space, --option, ]\nvalue true\nbefore exiting\n", ""))

    def test_exit_code_out_of_range_is_a_runtime_error(self):
        code, out, err = self.both('import os\nos.exit(256)\n')
        self.assertEqual((code, out), (3, ""))
        self.assertIn("os.exit: the exit code must be between 0 and 255", err)

    def test_clocks(self):
        program = ('import os\n'
                   'start = os.monotonic()\n'
                   'mj = 0\n'
                   'for z in range(0, 3000000):\n    mj += z % 7\n'
                   'mda = os.monotonic() - start\n'
                   'print(mda > 0.0, " ", mda < 60.0, " ", mj)\n'
                   'print(os.time())\n')
        for run in (self.direct, self.built) if can_build() else (self.direct,):
            before = time.time()
            code, out, err = run(program)
            after = time.time()
            self.assertEqual((code, err), (0, ""))
            first, second = out.splitlines()
            self.assertEqual(first, "true true 8999994")
            self.assertTrue(before - 1 <= float(second) <= after + 1, second)       # ثوانٍ منذ 1970، بكسورها

    # ------------------------------------------------------------ الإدخال
    def test_input_ended_tells_an_empty_line_from_the_end(self):
        program = ('count_lines = 0\n'
                   'while !eof():\n'
                   '    line = read_line()\n'
                   '    count_lines += 1\n'
                   '    print("[", line, "]")\n'
                   'print(count_lines, " ", eof(), " [", read_line(), "]")\n')
        # اقرأ بعد نهاية الدخل: لاشيء (نص؟ منذ 0.11.0)، والسطر الفارغ نص فارغ
        self.assertEqual(self.both(program, stdin="a\n\nb".encode()), (0, "[a]\n[]\n[b]\n3 true [nil]\n", ""))
        self.assertEqual(self.both(program, stdin=b""), (0, '0 true [nil]\n', ""))
        self.assertEqual(self.both(program, stdin=b"\n"), (0, '[]\n1 true [nil]\n', ""))

    # ------------------------------------------------------------ ملفات
    def test_files_round_trip(self):
        program = ('import fs\n'
                   'print(fs.file_exists("new.txt"))\n'
                   'err = fs.write_file("new.txt", "a first line\\n")\n'
                   'if err != nil:\n'
                   '    return err\n'
                   'err = fs.append_file("new.txt", "a second line")\n'
                   'if err != nil:\n'
                   '    return err\n'
                   'err = fs.append_file("appended.txt", "")\n'
                   'if err != nil:\n'
                   '    return err\n'
                   'n, err = fs.read_file("new.txt")\n'
                   'if err != nil:\n'
                   '    return err\n'
                   'value, err = fs.read_file("appended.txt")\n'
                   'if err != nil:\n'
                   '    panic("unhandled error: " + error_name(err))\n'
                   'print(len(n), " ", fs.file_exists("new.txt"), " ", fs.file_exists("."), " ", len(value))\n'
                   'print(n)\n'
                   'err = fs.write_file("new.txt", "fallback")\n'
                   'if err != nil:\n'
                   '    return err\n'
                   'value2, err = fs.read_file("new.txt")\n'
                   'if err != nil:\n'
                   '    panic("unhandled error: " + error_name(err))\n'
                   'print(value2)\n')

        def clean():
            for name in ("new.txt", "appended.txt"):
                if os.path.exists(os.path.join(self.tmp.name, name)):
                    os.remove(os.path.join(self.tmp.name, name))

        expected = (0, "false\n26 true false 0\na first line\na second line\nfallback\n", "")
        code, out, err = self.direct(program, "--debug-mem")
        # النصوص التي قرأتها الوحدة من الافتراضي ولم تُحرَّر: معلومة، لا خانة ولا قيمة مُدارة باقية (0.7.0)
        self.assertEqual((code, out, without_default_info(err)), expected)
        with open(os.path.join(self.tmp.name, "new.txt"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "fallback")
        clean()
        if can_build():
            self.assertEqual(self.built(program), expected)

    def test_file_failures_are_errors_the_program_handles(self):
        """فشل القراءة والكتابة قيمة خطأ (docs/errors-design.md): تُعالَج بـ والا ويتابع البرنامج؛ وبـ جرّب في المستوى الأعلى
        «خطأ لم يُعالَج» برمز 3."""
        # (النداء، اسم الخطأ، هل يرجع قيمة مع الخطأ؟)
        cases = (
            ('fs.read_file("no_such.txt")', "NotFound", True),
            ('fs.read_file(".")', "NotAFile", True),
            ('fs.write_file("no_such_dir/x.txt", "a")', "NotFound", False),
            ('fs.append_file("no_such_dir/x.txt", "a")', "NotFound", False),
            ('fs.write_file(".", "a")', "NotAFile", False),
        )
        for call, error, gives_value in cases:
            names = "_, e" if gives_value else "e"
            with self.subTest(call=call):
                code, out, err = self.both(f'import fs\nprint("before")\n{names} = {call}\nif e != nil:\n'
                                           f'    print("error ", error_name(e))\nprint("after")\n')
                self.assertEqual((code, out, err), (0, f"before\nerror {error}\nafter\n", ""))
                # بـ --release: الملف المبني بلا كاشف، ومسار الخطأ («ثم») في وضع التطوير وحده (0.11.0)
                code, out, err = self.both(f'import fs\nprint("before")\n{names} = {call}\nif e != nil:\n'
                                           f'    return e\nprint("after")\n', "--release")
                self.assertEqual((code, out), (3, "before\n"))
                self.assertIn(f"unhandled error: {error}", err)

    def test_reading_rejects_bytes_that_are_not_text(self):
        """بايتات ليست UTF-8 أو بايت صفري: خطأ.ليس_نصا، لا نص مقطوع ولا معطوب. والصالح يُقرأ كاملاً."""
        cases = {
            "صالح.txt": ("عربي ✓ 😀 a\n".encode("utf-8"), None),
            "empty.txt": (b"", None),
            "صفري.bin": ("قبل".encode("utf-8") + b"\x00" + "بعد".encode("utf-8"), "a zero byte in the file"),
            "لاتيني.txt": ("مرحبا".encode("cp1256"), "the file is not UTF-8"),
            "تتمة_ناقصة.txt": (b"ab\xd8", "the file is not UTF-8"),
            "تتمة_بلا_بداية.txt": (b"a\x80b", "the file is not UTF-8"),
            "اطول_من_اللازم.txt": (b"\xc0\xaf", "the file is not UTF-8"),
            "اطول3.txt": (b"\xe0\x80\xaf", "the file is not UTF-8"),
            "بديل.txt": (b"\xed\xa0\x80", "the file is not UTF-8"),
            "فوق_المدى.txt": (b"\xf4\x90\x80\x80", "the file is not UTF-8"),
            "بايت_ff.txt": (b"ok\xff", "the file is not UTF-8"),
        }
        for name, (content, message) in cases.items():
            with self.subTest(file=name):
                with open(os.path.join(self.tmp.name, name), "wb") as f:
                    f.write(content)
                code, out, err = self.both(f'import fs\nn, e = fs.read_file("{name}")\nif e != nil:\n'
                                           f'    print("error ", error_name(e))\n    n = ""\nprint(len(n))\n')
                if message is None:
                    self.assertEqual((code, out, err), (0, f"{len(content.decode('utf-8'))}\n", ""))
                else:
                    # بايتات ليست UTF-8 أو بايت صفري: خطأ.ليس_نصا (كان خطأ تشغيل برسالة تميّز الحالتين)
                    self.assertEqual((code, out, err), (0, 'error NotText\n0\n', ""))

    # ------------------------------------------------------------ عشوائي
    def test_random_is_xoshiro256_star_star_seeded_by_splitmix64(self):
        for seed in (0, 42, -1, 9223372036854775807):
            with self.subTest(seed=seed):
                program = (f'import random\nrandom.seed({seed})\n'
                           'for z in range(0, 200):\n'
                           '    print(random.randint(1, 6), " ", random.randint(-1000000, 1000000), " ", random.float())\n'
                           'print(random.randint(-9223372036854775807 - 1, 9223372036854775807))\n'
                           'print(random.randint(0, 9223372036854775807), " ", random.randint(7, 7))\n')
                reference = Xoshiro(seed)
                lines = []
                for _ in range(200):
                    lines.append(f"{reference.between(1, 6)} {reference.between(-1000000, 1000000)} {reference.fraction()!r}")
                lines.append(str(reference.between(-(1 << 63), (1 << 63) - 1)))
                lines.append(f"{reference.between(0, (1 << 63) - 1)} {reference.between(7, 7)}")
                self.assertEqual(self.both(program), (0, "\n".join(lines) + "\n", ""))

    def test_random_without_a_seed_differs_between_runs_and_stays_in_range(self):
        program = ('import random\n'
                   'for z in range(0, 2000):\n'
                   '    y = random.randint(3, 9)\n    k = random.float()\n'
                   '    if y < 3 or y > 9 or k < 0.0 or k >= 1.0:\n        print("out of range")\n'
                   'print(random.randint(0, 1000000000000))\n')
        runs = {self.direct(program) for _ in range(3)}
        self.assertTrue(all(code == 0 and err == "" and "out of range" not in out for code, out, err in runs), runs)
        self.assertGreater(len(runs), 1, "ثلاثة تشغيلات بلا بذرة أعطت التسلسل نفسه")
        if can_build():
            self.assertNotIn("out of range", self.built(program)[1])

    def test_random_bounds_in_the_wrong_order_are_a_runtime_error(self):
        code, out, err = self.both('import random\nprint(random.randint(6, 1))\n')
        self.assertEqual((code, out), (3, ""))
        self.assertIn("random.randint: the lower bound is greater than the upper bound", err)

    # ------------------------------------------------------------ رياضيات.نسق
    def test_format_matches_exact_decimal_rounding(self):
        values = ["0.0", "0.5", "1.5", "2.5", "0.125", "0.375", "2.675", "1.005", "-0.0004", "-1234.5678", "1000000000000000000000.0",
                  "123456789.987654321", "0.1", "9.9999", "0.000001234", "-2.5", "1.0 / 3.0", "2.0 / 3.0"]
        places = [0, 1, 2, 3, 6, 10, 20]
        lines = ["import math"]
        expected = []
        for text in values:
            value = eval(text)
            for count in places:
                lines.append(f"print(math.format_float({text}, {count}))")
                expected.append("%.*f" % (count, value))
        self.assertEqual(self.both("\n".join(lines) + "\n"), (0, "\n".join(expected) + "\n", ""))

    def test_format_places_out_of_range_are_a_runtime_error(self):
        for count in (-1, 101):
            code, _, err = self.both(f'import math\nprint(math.format_float(1.5, {count}))\n')
            self.assertEqual(code, 3)
            self.assertIn("math.format_float: the number of places must be between 0 and 100", err)

    # ------------------------------------------------------------ الحدود
    def test_read_lines_drops_the_windows_carriage_return(self):
        """اقرأ_سطور تزيل \\r من آخر السطر (\\r\\n) وتبقيه داخله؛ بالمخصص الافتراضي وبساحة (منذ 0.8.0)."""
        with open(os.path.join(self.tmp.name, "windows.txt"), "wb") as f:
            f.write("bread\r\nmilk\r\n\r\ndates\roil\r\nlast".encode("utf-8"))
        program = ('import fs\n'
                   'value, err = fs.read_lines("windows.txt")\n'
                   'if err != nil:\n'
                   '    panic("unhandled error: " + error_name(err))\n'
                   'for line in value:\n'
                   '    print(len(line), " ", contains(line, "\\r"))\n'
                   'x = arena(system)\n'
                   'q, err = fs.read_lines("windows.txt", x)\n'
                   'if err != nil:\n'
                   '    return err\n'
                   'print(q[0], " ", len(q))\n'
                   'reset(x)\n')
        code, out, err = self.both(program)
        self.assertEqual((code, out), (0, '5 false\n4 false\n0 false\n9 true\n4 false\nbread 5\n'), err)

    def test_lines_directories_and_deleting_files(self):
        """اقرأ_سطور، سرد_مجلد (مرتّباً بلا . و..)، انشئ_مجلد، احذف_ملف (بعد 0.7.0)."""
        program = ('import fs\n'
                   'err = fs.write_file("x.txt", "first\\nsecond\\n\\nlast")\n'
                   'if err != nil:\n'
                   '    return err\n'
                   'err = fs.write_file("empty.txt", "")\n'
                   'if err != nil:\n'
                   '    return err\n'
                   'value, err = fs.read_lines("empty.txt")\n'
                   'if err != nil:\n'
                   '    panic("unhandled error: " + error_name(err))\n'
                   'value2, err = fs.read_lines("x.txt")\n'
                   'if err != nil:\n'
                   '    panic("unhandled error: " + error_name(err))\n'
                   'print(value2, " ", value)\n'
                   'err = fs.create_dir("d")\n'
                   'if err != nil:\n'
                   '    return err\n'
                   'err = fs.write_file("d/b.txt", "b")\n'
                   'if err != nil:\n'
                   '    return err\n'
                   'err = fs.write_file("d/a.txt", "a")\n'
                   'if err != nil:\n'
                   '    return err\n'
                   'err = fs.create_dir("d/c")\n'
                   'if err != nil:\n'
                   '    return err\n'
                   'value3, err = fs.list_dir("d")\n'
                   'if err != nil:\n'
                   '    panic("unhandled error: " + error_name(err))\n'
                   'print(value3)\n'
                   'err = fs.remove_file("d/b.txt")\n'
                   'if err != nil:\n'
                   '    return err\n'
                   'value4, err = fs.list_dir("d")\n'
                   'if err != nil:\n'
                   '    panic("unhandled error: " + error_name(err))\n'
                   'print(value4, " ", fs.file_exists("d/b.txt"))\n')
        expected = (0, "[first, second, , last] []\n[a.txt, b.txt, c]\n[a.txt, c] false\n", "")

        def clean():
            import shutil
            for name in ("x.txt", "empty.txt", "d"):
                path = os.path.join(self.tmp.name, name)
                if os.path.isdir(path):
                    shutil.rmtree(path)
                elif os.path.exists(path):
                    os.remove(path)

        code, out, err = self.direct(program, "--debug-mem")
        self.assertEqual((code, out, without_default_info(err)), expected)
        self.assertEqual(sorted(os.listdir(os.path.join(self.tmp.name, "d"))), ["a.txt", "c"])
        clean()
        if can_build():
            self.assertEqual(self.built(program), expected)

    def test_directory_and_delete_failures_are_errors(self):
        cases = (
            ('fs.list_dir("no_such")', "NotFound", True),
            ('fs.create_dir("no_such/sub")', "NotFound", False),
            ('fs.create_dir(".")', "AlreadyExists", False),
            ('fs.remove_file("no_such.txt")', "NotFound", False),
            ('fs.remove_file(".")', "NotAFile", False),
            ('fs.read_lines("no_such.txt")', "NotFound", True),
        )
        for call, error, gives_value in cases:
            names = "_, e" if gives_value else "e"
            with self.subTest(call=call):
                code, out, err = self.both(f'import fs\nprint("before")\n{names} = {call}\nif e != nil:\n'
                                           f'    print("error ", error_name(e))\nprint("after")\n')
                self.assertEqual((code, out, err), (0, f"before\nerror {error}\nafter\n", ""))

    def test_date_is_the_local_calendar_time(self):
        """التاريخ() بتوقيت TZ: يطابق ما يحسبه بايثون للحظة نفسها (بفرق ثانية على الأكثر)."""
        import datetime
        program = ('import os\n'
                   'tt = os.now()\n'
                   'print(tt.year, " ", tt.month, " ", tt.day, " ", tt.hour, " ", tt.minute, " ", tt.second)\n')
        for zone, offset in (("UTC", 0), ("UTC-3", 3)):
            with self.subTest(zone=zone):
                self.env["TZ"] = zone
                before = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=offset)
                code, out, err = self.direct(program)
                after = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=offset)
                self.assertEqual((code, err), (0, ""))
                got = datetime.datetime(*map(int, out.split()), tzinfo=datetime.timezone.utc)
                self.assertTrue(before.replace(microsecond=0) <= got <= after, (before, got, after))

    def test_modules_work_without_ffi_and_leave_nothing_alive(self):
        program = ('import os\nimport fs\nimport random\nimport math\n'
                   'random.seed(1)\n'
                   'err = fs.write_file("x.txt", math.format_float(random.float(), 3) + str(len(os.args())))\n'
                   'if err != nil:\n'
                   '    return err\n'
                   'value, err = fs.read_file("x.txt")\n'
                   'if err != nil:\n'
                   '    panic("unhandled error: " + error_name(err))\n'
                   'print(len(value), " ", os.env("MEEM_VARIABLE"))\n')
        self.env["MEEM_RC_REPORT"] = "1"
        self.env["MEEM_VARIABLE"] = "value"
        code, out, err = self.direct(program, "--no-ffi", "--debug-mem")
        self.assertEqual((code, out), (0, "6 value\n"))
        self.assertEqual(without_default_info(err), "")   # لا خانة ولا إنذار؛ ما بقي من الافتراضي معلومة

    def test_internal_intrinsics_are_not_visible_to_user_programs(self):
        for call in ("_os_args()", "_random_between(1, 2)", '_str_format(1.5, 2)', "_os_clock(true)"):
            with self.subTest(call=call):
                code, out, err = self.direct(f"x = {call}\n")
                self.assertEqual((code, out), (2, ""))
                self.assertIn("is not defined", err)

    # ------------------------------------------------------------ منذ 0.8.0: نسق_عدد، نص_التاريخ، نم، مسارات
    def test_integer_format_pads_with_spaces_or_zeros_after_the_sign(self):
        program = ('import math\n'
                   'for z in [42, -7, 0, 123456, -9223372036854775807 - 1]:\n'
                   '    print("[", math.format_int(z, 5, false), "] [", math.format_int(z, 5, true), "]")\n'
                   'x = arena(system)\n'
                   'print(math.format_int(3, 3, true, x))\n'
                   'reset(x)\n')
        expected = ("[   42] [00042]\n[   -7] [-0007]\n[    0] [00000]\n[123456] [123456]\n"
                    "[-9223372036854775808] [-9223372036854775808]\n003\n")
        self.assertEqual(self.both(program)[:2], (0, expected))
        code, out, err = self.direct('import math\nprint(math.format_int(1, 101, true))\n')
        self.assertEqual((code, out), (3, ""))
        self.assertIn("math.format_int: the width must be between 0 and 100", err)

    def test_iso_date_text_and_sleep(self):
        program = ('import os\n'
                   'print(os.format_date(os.DateTime(2026, 3, 7, 9, 5, 0)))\n'
                   'n = os.format_date(os.now())\n'
                   'print(len(n), " ", sub(n, 10, 11))\n'
                   'start = os.monotonic()\n'
                   'os.sleep(150)\n'
                   'os.sleep(0)\n'
                   'mda = os.monotonic() - start\n'
                   'print(mda >= 0.15, " ", mda < 2.0)\n')
        self.assertEqual(self.both(program)[:2], (0, "2026-03-07T09:05:00\n19 T\ntrue true\n"))
        code, out, err = self.direct('import os\nos.sleep(-1)\n')
        self.assertEqual(code, 3)
        self.assertIn("os.sleep: the duration in milliseconds cannot be negative", err)

    def test_paths_join_and_split_without_touching_the_disk(self):
        program = ('import path\n'
                   'print(path.join("data", "log.txt"), " ", path.join("data/", "a"), " ", path.join("", "a"),'
                   ' " ", path.join("b", "/tmp"))\n'
                   'for m in ["data/2026/log.txt", "log", "b/", "/x.tar.gz", ".bashrc", "a.b/c"]:\n'
                   '    print("[", path.dir_name(m), "] [", path.file_name(m), "] [", path.extension(m), "]")\n')
        # الغياب لاشيء منذ 0.12.0 (كان نصاً فارغاً)
        expected = ("data/log.txt data/a a /tmp\n[data/2026] [log.txt] [.txt]\n[nil] [log] [nil]\n"
                    "[b] [nil] [nil]\n[/] [x.tar.gz] [.gz]\n[nil] [.bashrc] [nil]\n[a.b] [c] [nil]\n")
        self.assertEqual(self.both(program)[:2], (0, expected))
        # نصوص فقط: مسموحة مع --no-system (للملعب)
        self.assertEqual(self.direct('import path\nname = path.file_name("a/b")\nif name == nil:\n'
                                     '    name = ""\nprint(name)\n', "--no-system")[:2], (0, "b\n"))

    # ------------------------------------------------------------ بلا_افتراضي
    VALUES = {"i64": "1", "f64": "1.5", "u64": "1", "i32": "1", "str": '"a"', "bool": "true", "char": "'a'", "allocator": "system",
              "DateTime": "os.DateTime(2026, 1, 1, 0, 0, 0)",
              # القارئ والكاتب (0.14.0): مقابض الدخل والخرج القياسيين، والشريحة من احجز
              "Reader": "fs.stdin()", "Writer": "fs.stdout()", "slice[byte]": "alloc(byte, 4)"}

    def test_every_module_is_no_default_and_each_function_passes_the_check(self):
        """كل وحدة قياسية بترويسة بلا_افتراضي، وكل دالة علنية تُستدعى بقيم من أنواع معاملاتها فتمرّ --check."""
        modules = ("math", "os", "fs", "random", "path")
        lines, calls = [f"import {m}" for m in modules], 0
        for module in modules:
            with open(os.path.join(PROJECT_ROOT, "my_compiler", "stdlib", module + ".me"), encoding="utf-8") as f:
                code = [l for l in f.read().splitlines() if l.strip() and not l.startswith("//")]
            self.assertEqual(code[0], "no_default", module)
            code, out, err = self.launch(self.compiler() + ["--list-module", module, "--json"], b"", {})
            self.assertEqual(code, 0, err)
            for fn in json.loads(out)["functions"]:
                args = []
                for param in fn["params"]:
                    t = param["type"]
                    args.append(self.VALUES.get(t) or (f"[{self.VALUES[t[6:-1]]}]" if t.startswith("list[") else None))
                    self.assertIsNotNone(args[-1], f"{module}.{fn['name']}: a type with no value in the test: {t}")
                call = f"{module}.{fn['name']}({', '.join(args)})"
                fails = fn["returns"].startswith("(") and fn["returns"].endswith("error?)") \
                    or fn["returns"] == "error?"
                void = fn["returns"] in ("void", "error?")
                if fails:
                    names = "_" if void else f"q{calls}, _"
                    lines.append(f"{names} = {call}")
                else:
                    lines.append(call if void else f"q{calls} = {call}")
                calls += 1
        self.assertGreater(calls, 40)
        path = self.write("\n".join(lines) + "\n")
        code, out, err = self.launch(self.compiler() + ["--check", path], b"", {})
        self.assertEqual(code, 0, out + err)


if __name__ == "__main__":
    unittest.main()
