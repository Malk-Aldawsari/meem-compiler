# my_compiler/tests/test_differential.py
"""
اختبار تفاضلي: برامج عشوائية (ببذور ثابتة، فالنتيجة تتكرر) تُشغَّل على المجمّع وعلى مرجع بايثون
مكافئ (fuzz_gen.py) ويُقارن الناتج ورمز الخروج.

البذور الافتراضية اختيرت لسرعتها فقط (مرجعها ينتهي فوراً وناتجه صغير)، لا لأنها تنجح.
لتجربة مدى أوسع:   FUZZ_SEEDS=0-500 python -m unittest my_compiler.tests.test_differential
عند الفشل يُحفظ البرنامجان في مجلد مؤقت يُذكر في الرسالة.
"""

import json
import os
import re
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


def run_reference_limited(reference, full=False):
    """ينفّذ المرجع بمهلة زمنية حيث يتوفر ذلك (غير ويندوز). full: مع معلومات الذاكرة (للوضع --debug-mem)."""
    run = fuzz_gen.run_reference_full if full else fuzz_gen.run_reference
    if not hasattr(signal, "setitimer"):
        return run(reference)

    def too_slow(*_):
        raise ReferenceTooSlow()

    previous = signal.signal(signal.SIGALRM, too_slow)
    signal.setitimer(signal.ITIMER_REAL, REFERENCE_TIME_LIMIT)
    try:
        result = run(reference)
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


BUILD_MODE = bool(os.environ.get("MEEM_BUILD"))
# MEEM_COMMAND: قائمة JSON بأمر مجمّع خارجي تُشغَّل به البذور (مثل ["/مسار/الحزمة/meem"])
EXTERNAL_COMMAND = json.loads(os.environ["MEEM_COMMAND"]) if os.environ.get("MEEM_COMMAND") else None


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
        # تقرير القيم المُدارة الباقية (مع --debug-mem): شرط «صفر باقٍ» يُفحص على كل بذرة
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT, MEEM_RC_REPORT="1")
        if EXTERNAL_COMMAND:
            # MEEM_COMMAND: البذور بمجمّع خارجي (الحزمة المضمَّنة ببايثونها)، ببيئة فارغة وبلا وضع ظل
            clean = {"PATH": "/meem-test-no-such-directory", "MEEM_RC_REPORT": "1"}
            proc = subprocess.run(EXTERNAL_COMMAND + [path, *options], stdin=subprocess.DEVNULL, capture_output=True,
                                  cwd=tmp, env=clean, timeout=60)
            return proc.stdout.decode("utf-8", "replace"), proc.returncode, proc.stderr.decode("utf-8", "replace"), []
        with shadow.report_file() as report:
            env[shadow.ENV] = report.path
            if BUILD_MODE:
                # MEEM_BUILD=1: البذرة تُبنى ملفاً تنفيذياً مستقلاً ثم يُشغَّل الملف (ببيئة فارغة)
                exe = os.path.join(tmp, "برنامج")
                proc = subprocess.run(
                    [sys.executable, "-m", "my_compiler.main", "build", path, "-o", exe, *options],
                    stdin=subprocess.DEVNULL, capture_output=True, cwd=PROJECT_ROOT, env=env, timeout=120,
                )
                if proc.returncode == 0:
                    proc = subprocess.run([exe], stdin=subprocess.DEVNULL, capture_output=True, cwd=tmp,
                                          env={"PATH": "/meem-test-no-such-directory"}, timeout=60)
            else:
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

MEM_REPORT = re.compile(r"\[ذاكرة\] (?:خانات لم تُحرَّر: (\d+) من (\d+)|كل الخانات حُرّرت \(عددها (\d+)\)|(لم تُنشأ أي خانة))")
RC_LEAK = re.compile(r"\[ذاكرة\] قيم مُدارة لم تُحرَّر: (\d+) من (\d+) \(([^)]*)\)")
RC_INTERNAL = "خطأ داخلي في إدارة الذاكرة"
MEM_ERRORS = {"استعمال": "استعمال مؤشر بعد تحريره", "مزدوج": "تحرير مزدوج"}


def memory_mismatch(seed, mem_bug=None):
    """
    يشغّل البذرة بـ --debug-mem ويقارنها بالنموذج المرجعي: الناتج ورمز الخروج، ثم عدد الخانات المنشأة وغير
    المحرَّرة في تقرير الذاكرة (برنامج انتهى طبيعياً) أو صنف رسالة خطأ الذاكرة (خطأ مزروع).
    يرجع وصف الاختلاف، أو None إن طابق، أو "skip" إن كان المرجع بطيئاً.
    """
    source, reference = fuzz_gen.generate(seed, mem_bug=mem_bug)
    try:
        expected_out, expected_code, memory = run_reference_limited(reference, full=True)
    except ReferenceTooSlow:
        return "skip"
    out, code, err, findings = run_compiler(source, "--debug-mem")
    if findings:
        return "اختلاف أنواع بين المحلل والمولّد (وضع الظل)"
    if RC_INTERNAL in err:
        return "خطأ في عدّ المراجع: " + next(line for line in err.splitlines() if RC_INTERNAL in line)
    if (out, code) != (expected_out, expected_code):
        return f"الناتج أو رمز الخروج يخالف المرجع ({code} والمتوقع {expected_code})"
    if code == 0:
        # «صفر باقٍ»: برنامج حرّر كل خاناته لا يبقى فيه نص ولا قائمة ولا قاموس (المولّد لا يبني دورات).
        # خانة تركها البرنامج تُبقي ما فيها حياً، فلا يُفحص الشرط معها.
        leak = RC_LEAK.search(err)
        if leak and memory["live"] == 0:
            return f"قيم مُدارة لم تُحرَّر: {leak.group(1)} من {leak.group(2)} ({leak.group(3)})"
        m = MEM_REPORT.search(err)
        if m is None:
            live, total = 0, 0          # برنامج لم يحجز أي خانة: لا تقرير
        elif m.group(4):
            live, total = 0, 0
        elif m.group(3):
            live, total = 0, int(m.group(3))
        else:
            live, total = int(m.group(1)), int(m.group(2))
        if (live, total) != (memory["live"], memory["total"]):
            return (f"تقرير الذاكرة: {live} غير محرَّرة من {total}، "
                    f"والنموذج: {memory['live']} من {memory['total']}")
    elif memory["error"] and MEM_ERRORS[memory["error"]] not in err:
        return f"المتوقع خطأ «{MEM_ERRORS[memory['error']]}» ولم يظهر"
    elif not memory["error"] and any(text in err for text in MEM_ERRORS.values()):
        return "خطأ ذاكرة لم يتوقعه النموذج"
    return None


class DifferentialTests(unittest.TestCase):
    def test_random_programs_match_python_reference(self):
        self.compare(selected_seeds(), wrap=False)

    def test_wrapping_overflow_matches_reference(self):
        self.compare(WRAP_SEEDS, wrap=True)

    def test_debug_mem_matches_reference(self):
        """--debug-mem لا يغيّر ناتج البرامج السليمة، وتقريره يطابق عدد خانات النموذج."""
        for seed in selected_seeds():
            with self.subTest(seed=seed):
                problem = memory_mismatch(seed)
                if problem == "skip":
                    self.skipTest("المرجع بطيء لهذه البذرة")
                self.assertIsNone(problem, f"البذرة {seed} مع --debug-mem: {problem}")

    def test_debug_mem_catches_planted_bugs(self):
        """خطأ ذاكرة مزروع عبر اسم آخر (تحرير مزدوج، قراءة أو كتابة بعد التحرير) يُكشف دائماً."""
        for seed in selected_seeds():
            mem_bug = ("مزدوج", "قراءة", "كتابة")[seed % 3]
            with self.subTest(seed=seed, mem_bug=mem_bug):
                problem = memory_mismatch(seed, mem_bug)
                if problem == "skip":
                    self.skipTest("المرجع بطيء لهذه البذرة")
                self.assertIsNone(problem, f"البذرة {seed} بخطأ مزروع «{mem_bug}»: {problem}")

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
