# my_compiler/tests/test_stdlib.py
"""
المكتبة القياسية (my_compiler/stdlib/):
  * كل تعريف علني له تعليق توثيق (##) وفيه مثال واحد على الأقل بالصيغة  «مثال: تعبير  ←  الناتج»،
    والأمثلة تُشغَّل ويُقارن ناتجها بالمكتوب، فلا يتقادم التوثيق. ما لا يُطبع ناتجه يحمل سطر «استعمال:».
  * دوال «رياضيات» تُقارن ببايثون (math) على جدول قيم: الناتج نفسه رقماً برقم.
اختبارات الحدود والأخطاء في البرامج المرجعية tests/programs/مكتبة/.
"""

import json
import math
import os
import subprocess
import sys
import tempfile
import unittest

from .. import modules

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EXAMPLE = "example:"
USAGE = "usage:"
ARROW = "←"


def run_source(source):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "برنامج.م")
        with open(path, "w", encoding="utf-8") as f:
            f.write(source)
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT)
        env.pop("MEEM_STDLIB", None)
        proc = subprocess.run(
            [sys.executable, "-m", "my_compiler.main", path, "--strict"],
            stdin=subprocess.DEVNULL, capture_output=True, cwd=tmp, env=env, timeout=120,
        )
    return proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8")


def describe(name):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT)
    env.pop("MEEM_STDLIB", None)
    proc = subprocess.run(
        [sys.executable, "-m", "my_compiler.main", "--list-module", name, "--json"],
        capture_output=True, cwd=tempfile.gettempdir(), env=env, timeout=120,
    )
    return json.loads(proc.stdout.decode("utf-8"))


def ffmt(x):
    """نص الكسر كما يطبعه المجمّع (أقصر تمثيل يعود للقيمة نفسها)."""
    if x != x:
        return "nan"
    if x in (float("inf"), float("-inf")):
        return "inf" if x > 0 else "-inf"
    return repr(float(x))


class StandardLibraryTests(unittest.TestCase):
    def test_every_public_definition_is_documented_and_its_examples_run(self):
        names = modules.stdlib_names()
        self.assertIn("رياضيات", names)
        for name in names:
            info = describe(name)
            self.assertTrue(info.get("standard"), info)
            lines, expected, labels = [f"استورد {name}"], [], []
            for item in info["functions"] + info["constants"] + info["structs"]:
                self.assertTrue(item["doc"], f"{name}.{item['name']} بلا تعليق توثيق")
                examples = [d for d in item["doc"] if d.startswith(EXAMPLE)]
                if item in info["structs"]:
                    continue
                # دالة لا يُطبع ناتجها (بلا قيمة، أو تحتاج ملفاً، أو تنهي البرنامج) توثَّق بسطر «استعمال:»،
                # ومثالها المجرَّب في docs/stdlib.md واختباراتها في test_std_modules
                usage = [d for d in item["doc"] if d.startswith(USAGE)]
                self.assertTrue(examples or usage, f"{name}.{item['name']} بلا مثال ولا استعمال في توثيقه")
                for example in examples:
                    expression, arrow, result = example[len(EXAMPLE):].partition(ARROW)
                    self.assertTrue(arrow, f"{name}.{item['name']}: مثال بلا «{ARROW}»: {example}")
                    lines.append(f"اطبع({expression.strip()})")
                    expected.append(result.strip())
                    labels.append(f"{name}.{item['name']}: {expression.strip()}")
            code, out, err = run_source("\n".join(lines) + "\n")
            self.assertEqual((code, err), (0, ""), out)
            actual = out.splitlines()
            self.assertEqual(len(actual), len(expected))
            for label, got, want in zip(labels, actual, expected):
                self.assertEqual(got, want, f"مثال التوثيق {label}")

    def test_math_matches_python(self):
        """كل دالة على جدول قيم، مقابل math في بايثون: النص المطبوع نفسه."""
        values = [0.0, 1.0, 2.0, 0.5, 10.0, 100.0, 0.1, 1e-3, 3.7, 12345.678, 2.5, 7.25]
        signed = values + [-v for v in values if v]
        unary = {
            "جذر": (math.sqrt, values), "جيب": (math.sin, signed), "جيب_تمام": (math.cos, signed),
            "ظل": (math.tan, signed), "ظل_عكسي": (math.atan, signed), "اسي": (math.exp, signed),
            "لوغاريتم": (math.log, [v for v in values if v > 0]),
            "لوغاريتم10": (math.log10, [v for v in values if v > 0]),
            "لوغاريتم2": (math.log2, [v for v in values if v > 0]),
            "مطلق": (abs, signed),
            "جيب_عكسي": (math.asin, [-1.0, -0.5, 0.0, 0.1, 0.5, 1.0]),
            "جيب_تمام_عكسي": (math.acos, [-1.0, -0.5, 0.0, 0.1, 0.5, 1.0]),
            "الى_راديان": (lambda x: x * math.pi / 180, signed), "الى_درجات": (lambda x: x * 180 / math.pi, signed),
        }
        to_int = {
            "ارضيه": math.floor, "سقف": math.ceil,
            "قرب": lambda x: int(math.copysign(math.floor(abs(x) + 0.5), x)),     # النصف يبتعد عن الصفر
        }
        lines, expected = ["استورد رياضيات"], []

        def lit(x):
            return f"({x!r})" if x < 0 else repr(x)

        for name, (reference, inputs) in unary.items():
            for x in inputs:
                lines.append(f"اطبع({name}({lit(x)}))")
                try:
                    value = reference(x)
                except OverflowError:       # بايثون يرفع استثناء حيث ترجع مكتبة C لا نهاية
                    value = float("inf")
                expected.append((f"{name}({x})", ffmt(value)))
        for name, reference in to_int.items():
            for x in signed + [2.5, -2.5, 0.49999, 1e15 + 0.5]:
                lines.append(f"اطبع({name}({lit(x)}))")
                expected.append((f"{name}({x})", str(reference(x))))
        for base, power in [(2.0, 10.0), (2.0, 0.5), (10.0, -3.0), (1.5, 2.5), (0.0, 0.0), (7.0, 1.0)]:
            lines.append(f"اطبع(اس({lit(base)}, {lit(power)}))")
            expected.append((f"اس({base}, {power})", ffmt(math.pow(base, power))))
        for y, x in [(1.0, 1.0), (-1.0, 1.0), (1.0, -1.0), (0.0, -1.0), (2.5, 0.0)]:
            lines.append(f"اطبع(ظل_عكسي2({lit(y)}, {lit(x)}))")
            expected.append((f"ظل_عكسي2({y}, {x})", ffmt(math.atan2(y, x))))
        for a, b in [(12, 18), (-12, 18), (0, 5), (5, 0), (0, 0), (17, 13), (1000000007, 998244353), (-4, -6)]:
            lines.append(f"اطبع(قاسم_مشترك({lit(a)}, {lit(b)}), \" \", مضاعف_مشترك({lit(a)}, {lit(b)}))")
            expected.append((f"قاسم/مضاعف({a}, {b})", f"{math.gcd(a, b)} {math.lcm(a, b)}"))
        for a, b in [(2.5, 1.5), (-1.0, 1.0), (3.0, 3.0)]:
            lines.append(f"اطبع(اصغر({lit(a)}, {lit(b)}), \" \", اكبر({lit(a)}, {lit(b)}))")
            expected.append((f"اصغر/اكبر({a}, {b})", f"{ffmt(min(a, b))} {ffmt(max(a, b))}"))
        for x, places in [(3.14159, 2), (2.5, 0), (-2.675, 2), (1234.5678, 1), (0.000123456, 6)]:
            factor = math.pow(10, places)
            reference = math.copysign(math.floor(abs(x * factor) + 0.5), x) / factor
            lines.append(f"اطبع(قرب_الى({lit(x)}, {places}))")
            expected.append((f"قرب_الى({x}, {places})", ffmt(reference)))

        code, out, err = run_source("\n".join(lines) + "\n")
        self.assertEqual((code, err), (0, ""), out[-400:])
        actual = out.splitlines()
        self.assertEqual(len(actual), len(expected))
        different = [(label, got, want) for (label, want), got in zip(expected, actual) if got != want]
        self.assertEqual(different, [])


if __name__ == "__main__":
    unittest.main()
