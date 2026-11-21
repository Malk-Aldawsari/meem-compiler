# my_compiler/tests/test_stress.py
"""
اختبارات التحمل (منذ 0.8.0): عودية عميقة بلا حالة توقف وبحالة توقف بعيدة، وقوائم ونصوص وقواميس بملايين العناصر،
ومصدر ضخم (عشرات آلاف الأسطر، ودالة طويلة جداً، وتعبير طويل). المطلوب: الناتج الصحيح، أو خطأ تشغيل منظّم (رمز 3)
حيث يُنتظر، أو خطأ ترجمة منظّم؛ ولا انهيار ولا «خطأ داخلي» ولا تجاوز للمهلة.

    MEEM_STRESS_SCALE=4 python -m unittest my_compiler.tests.test_stress     (أحجام أكبر)
"""

import os
import subprocess
import sys
import tempfile
import time
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCALE = int(os.environ.get("MEEM_STRESS_SCALE", "1"))


class StressTests(unittest.TestCase):
    maxDiff = None

    def run_source(self, source, *options, timeout=240, memory_cap=None):
        with tempfile.TemporaryDirectory(prefix="meem-stress-") as tmp:
            path = os.path.join(tmp, "program.meem")
            with open(path, "w", encoding="utf-8") as f:
                f.write(source)
            start = time.monotonic()
            def cap():
                import resource
                soft, hard = resource.getrlimit(resource.RLIMIT_AS)
                limit = memory_cap if hard == resource.RLIM_INFINITY else min(memory_cap, hard)
                resource.setrlimit(resource.RLIMIT_AS, (limit, hard))
            proc = subprocess.run([sys.executable, "-m", "my_compiler.main", path, *options],
                                  stdin=subprocess.DEVNULL, capture_output=True, cwd=PROJECT_ROOT, timeout=timeout,
                                  env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT),
                                  preexec_fn=cap if memory_cap else None)
            seconds = time.monotonic() - start
        out, err = proc.stdout.decode("utf-8", "replace"), proc.stderr.decode("utf-8", "replace")
        self.assertNotIn("error inner", err)
        self.assertNotIn("Traceback", err)
        return proc.returncode, out, err, seconds

    # ------------------------------------------------------------ العودية
    def test_unbounded_recursion_is_a_clean_runtime_error(self):
        code, out, err, _ = self.run_source('func no_end(n i64) i64:\n    return no_end(n + 1) + 1\n'
                                            'print(no_end(0))\n')
        self.assertEqual((code, out), (3, ""))
        self.assertIn("the recursion depth was exceeded", err)

    def test_deep_but_finite_recursion_completes(self):
        depth = 100000 * SCALE
        code, out, err, _ = self.run_source(f"func depth(n i64) i64:\n    if n == 0:\n        return 0\n"
                                            f"    return depth(n - 1) + 1\nprint(depth({depth}))\n")
        self.assertEqual((code, out), (0, f"{depth}\n"), err)

    # ------------------------------------------------------------ ملايين العناصر
    def test_millions_of_list_elements(self):
        n = 3000000 * SCALE
        code, out, err, _ = self.run_source(
            f"q list[i64] = []\nfor z in range(0, {n}):\n    append(q, z % 1000)\n"
            'total = 0\nfor z in q:\n    total += z\nsort(q)\n'
            f"print(len(q), \" \", total, \" \", q[0], \" \", q[{n} - 1])\n")
        self.assertEqual((code, out), (0, f"{n} {(n // 1000) * 499500} 0 999\n"), err)

    def test_a_text_of_millions_of_characters_built_by_appending(self):
        n = 2000000 * SCALE
        code, out, err, seconds = self.run_source(
            f'n = ""\nfor z in range(0, {n}):\n    n = n + "ب"\nprint(len(n), " ", ends_with(n, "بب"))\n')
        self.assertEqual((code, out), (0, f"{n} true\n"), err)
        self.assertLess(seconds, 60 * SCALE, "الإلحاق في المكان خطّي لا تربيعي")

    def test_a_dictionary_of_a_million_keys(self):
        n = 1000000 * SCALE
        code, out, err, _ = self.run_source(
            f"q map[i64, i64] = {{}}\nfor z in range(0, {n}):\n    q[z] = z * 2\n"
            f"print(len(q), \" \", q[{n} - 1], \" \", has(q, {n}))\n")
        self.assertEqual((code, out), (0, f"{n} {(n - 1) * 2} false\n"), err)

    # ------------------------------------------------------------ مصدر ضخم
    def test_a_source_of_tens_of_thousands_of_lines(self):
        lines = 40000 * SCALE
        body = "".join(f"x{i} = {i}\n" for i in range(lines)) + f"print(x0 + x{lines - 1})\n"
        code, out, err, _ = self.run_source(body)
        self.assertEqual((code, out), (0, f"{lines - 1}\n"), err)

    def test_a_very_long_function_and_a_long_expression(self):
        statements = 20000 * SCALE
        body = 'func long_one() i64:\n    total = 0\n' + "".join(f"    total += {i % 7}\n" for i in range(statements))
        # تعبير طويل تحت حد 500 عملية متتالية؛ وما فوقه خطأ ترجمة منظّم (الحد مقصود، المحلل النحوي)
        body += '    return total\n' + "j = " + " + ".join(str(i % 10) for i in range(450)) + "\n"
        body += 'print(long_one(), " ", j)\n'
        expected = sum(i % 7 for i in range(statements)), sum(i % 10 for i in range(450))
        code, out, err, _ = self.run_source(body)
        self.assertEqual((code, out), (0, f"{expected[0]} {expected[1]}\n"), err)
        code, out, err, _ = self.run_source("j = " + " + ".join("1" for _ in range(5000)) + '\nprint(j)\n')
        self.assertEqual((code, out), (2, ""))
        self.assertIn("the expression is deeper than the compiler supports", err)

    def test_running_out_of_memory_for_text_is_a_clean_runtime_error(self):
        """كشفه فحص البذور المتخطاة (0.8.0): نص لا يتسع له الحد كان يُسقط البرنامج (SIGSEGV)؛ الحاوية كانت تُبلغ."""
        cap = 1200 * 1024 * 1024
        for name, body in (("join", '    n = n + n\n'), ("concat", '    n = concat(n, n)\n'),
                           ("replace", '    n = replace(n, "ا", "اا")\n')):
            for options in ((), ("--debug-mem",)):
                with self.subTest(how=name, options=options):
                    code, out, err, _ = self.run_source(f'n = "ابجد"\nfor z in range(0, 40):\n{body}print(len(n))\n',
                                                        *options, memory_cap=cap)
                    self.assertEqual((code, out), (3, ""), err)
                    self.assertIn("out of memory: could not allocate a str's memory", err)
        code, _, err, _ = self.run_source('q list[i64] = []\nfor z in range(0, 1000000000):\n    append(q, z)\n', memory_cap=cap)
        self.assertEqual(code, 3, err)
        self.assertIn("out of memory", err)

    @staticmethod
    def many_functions(n, chain):
        """n دالة بجسم من تسعة أسطر (والقائمة تُحرَّر: التسريب المؤكد E0472 خطأ منذ 0.14.0)؛ chain: كل دالة تستدعي التي قبلها (سلسلة نسخ بعمق n في المحلل الدلالي)."""
        lines = []
        for i in range(n):
            prev = f"d{i-1}(x - 1) + " if chain and i else ""
            lines += [f"func d{i}(x i64) i64:", f"    n = x * {i % 7 + 1}", "    if n > 1000000:", "        n = n % 1000",
                      f"    q list[i64] = [n, x, {i}]", "    closure free(q)", "    for z in q:", "        n += z % 3", f"    return {prev}n % 97", ""]
        lines.append("total = 0")
        lines += [f"total += d{n-1}(3)"] if chain else [f"total += d{i}({i})" for i in range(n)]
        return "\n".join(lines + ["print(total)"]) + "\n"

    def test_thousands_of_functions_check_under_a_memory_cap(self):
        """خمسة آلاف دالة مستقلة (50 ألف سطر): --check نظيف تحت 2.5 غ.ب (منذ 0.9)."""
        code, out, err, seconds = self.run_source(self.many_functions(5000, False), "--check",
                                                  memory_cap=2500 * 1024 * 1024, timeout=600)
        self.assertEqual(code, 0, err)

    def test_a_call_chain_deeper_than_the_analyzer_is_a_compile_error(self):
        """كشفه ملف المصدر الكبير (0.9): سلسلة نسخ أعمق مما يتسع له المحلل كانت «خطأ داخلي» (IndexError يخفي
        RecursionError)، وصارت خطأ ترجمة منظّماً. والسلسلة بألفي دالة تُفحص بلا خطأ."""
        code, out, err, _ = self.run_source(self.many_functions(2000, True), "--check", memory_cap=2500 * 1024 * 1024)
        self.assertEqual(code, 0, err)
        code, out, err, _ = self.run_source(self.many_functions(4000, True), "--check", memory_cap=2500 * 1024 * 1024)
        self.assertEqual(code, 2, err)
        self.assertIn("the program is deeper than the compiler supports", out + err)

    def test_nesting_deeper_than_supported_is_a_compile_error(self):
        code, out, err, _ = self.run_source("print(" + "(" * 5000 + "1" + ")" * 5000 + ")\n")
        self.assertEqual((code, out), (2, ""))


if __name__ == "__main__":
    unittest.main()
