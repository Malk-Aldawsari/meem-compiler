# my_compiler/tests/test_differential.py
"""
اختبار تفاضلي: برامج عشوائية (ببذور ثابتة، فالنتيجة تتكرر) تُشغَّل على المجمّع وعلى مرجع بايثون
مكافئ (fuzz_gen.py) ويُقارن الناتج ورمز الخروج.

البذور الافتراضية اختيرت لسرعتها فقط (مرجعها ينتهي فوراً وناتجه صغير)، لا لأنها تنجح.
لتجربة مدى أوسع:   FUZZ_SEEDS=0-500 python -m unittest my_compiler.tests.test_differential
عند الفشل يُحفظ البرنامجان في مجلد مؤقت يُذكر في الرسالة.
"""

import os
import signal
import subprocess
import sys
import tempfile
import unittest

from . import fuzz_gen, shadow

# بعض البذور تولّد برامج يضخّم مرجعها النصوص فيطول؛ تُتخطّى (بحسب زمن المرجع وحده)
REFERENCE_TIME_LIMIT = 1.0
REFERENCE_OUTPUT_LIMIT = 30000


class ReferenceTooSlow(Exception):
    pass


def run_reference_limited(reference):
    """ينفّذ المرجع بمهلة زمنية حيث يتوفر ذلك (غير ويندوز)."""
    if not hasattr(signal, "setitimer"):
        return fuzz_gen.run_reference(reference)

    def too_slow(*_):
        raise ReferenceTooSlow()

    previous = signal.signal(signal.SIGALRM, too_slow)
    signal.setitimer(signal.ITIMER_REAL, REFERENCE_TIME_LIMIT)
    try:
        result = fuzz_gen.run_reference(reference)
    except MemoryError:
        raise ReferenceTooSlow()
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
    if len(result[0]) > REFERENCE_OUTPUT_LIMIT:
        raise ReferenceTooSlow()
    return result

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DEFAULT_SEEDS = (
    0, 1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 15, 16, 17, 19, 20, 21, 22,
    23, 24, 25, 26, 27, 28, 29, 30, 31, 32,
)


def selected_seeds():
    spec = os.environ.get("FUZZ_SEEDS")
    if not spec:
        return DEFAULT_SEEDS
    lo, _, hi = spec.partition("-")
    return tuple(range(int(lo), int(hi or lo) + 1))


def run_compiler(source, *options):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "برنامج.م")
        with open(path, "w", encoding="utf-8") as f:
            f.write(source)
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT)
        with shadow.report_file() as report:
            env[shadow.ENV] = report.path
            proc = subprocess.run(
                [sys.executable, "-m", "my_compiler.main", path, *options],
                stdin=subprocess.DEVNULL, capture_output=True, cwd=PROJECT_ROOT, env=env, timeout=60,
            )
            findings = report.findings()
    err = proc.stderr.decode("utf-8", "replace")
    if findings:
        err += "\n" + shadow.describe(findings)
    return proc.stdout.decode("utf-8", "replace"), proc.returncode, err, findings


# بذور فيها تجاوز لحدود 64 بت: تُشغَّل أيضاً بوضع الالتفاف (--wrap-overflow)
WRAP_SEEDS = (1, 15, 21, 35, 42, 49)


class DifferentialTests(unittest.TestCase):
    def test_random_programs_match_python_reference(self):
        self.compare(selected_seeds(), wrap=False)

    def test_wrapping_overflow_matches_reference(self):
        self.compare(WRAP_SEEDS, wrap=True)

    def compare(self, seeds, wrap):
        options = ("--wrap-overflow",) if wrap else ()
        for seed in seeds:
            with self.subTest(seed=seed, wrap=wrap):
                source, reference = fuzz_gen.generate(seed, wrap=wrap)
                try:
                    expected_out, expected_code = run_reference_limited(reference)
                except ReferenceTooSlow:
                    self.skipTest("المرجع بطيء لهذه البذرة")
                out, code, err, findings = run_compiler(source, *options)
                if (out, code) != (expected_out, expected_code) or findings:
                    keep = tempfile.mkdtemp(prefix=f"fuzz_seed{seed}_")
                    for name, text in (("برنامج.م", source), ("مرجع.py", reference),
                                       ("متوقع.txt", expected_out), ("فعلي.txt", out + "\n--- stderr ---\n" + err)):
                        with open(os.path.join(keep, name), "w", encoding="utf-8") as f:
                            f.write(text)
                    what = "اختلاف أنواع بين المحلل والمولّد (وضع الظل)" if findings else "الناتج يخالف المرجع"
                    self.fail(
                        f"البذرة {seed}: {what} (رمز الخروج {code}، المتوقع {expected_code}). "
                        f"الملفات في {keep}"
                    )


if __name__ == "__main__":
    unittest.main()
