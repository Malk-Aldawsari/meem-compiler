# my_compiler/tests/test_golden.py
"""
اختبارات golden: كل برنامج «اسم.م» داخل programs/ يُشغَّل عبر المجمّع وتُقارن
مخرجاته (stdout و stderr ورمز الخروج) بالملف المجاور «اسم.out».

التشغيل (من المجلد الأب لـ my_compiler):
    python -m my_compiler.tests

تحديث الملفات المتوقعة بعد تغيير مقصود في السلوك (راجع الفرق قبل اعتماده):
    UPDATE_GOLDEN=1 python -m my_compiler.tests

كل تشغيل يجري أيضاً في «وضع الظل» (انظر tests/shadow.py): أي اختلاف بين نوع استنتجه مولّد الكود
ونوع علّقه المحلل الدلالي على التعبير نفسه يُفشل الاختبار.

برامج الميزات تُشغَّل مع --strict كي تبقى بلا تحذيرات (صيغ قديمة مثلاً)؛ يُستثنى من ذلك ما يختبر
الأخطاء والتحذيرات نفسها: مجلدات WARNINGS_EXPECTED_DIRS، والبرامج في WARNINGS_EXPECTED، وكل برنامج
له ملف خيارات «اسم.args».

إن وُجد ملف «اسم.in» بجانب البرنامج فمحتواه يُمرَّر كمدخل (stdin).
وإن وُجد ملف «اسم.args» فكل سطر فيه خيار إضافي لسطر الأوامر (مثل --check و --json).
"""

import json
import tempfile
import os
import re
import subprocess
import sys
import unittest

from . import shadow

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROGRAMS_DIR = os.path.join(TESTS_DIR, "programs")
PROJECT_ROOT = os.path.dirname(os.path.dirname(TESTS_DIR))
UPDATE = os.environ.get("UPDATE_GOLDEN") == "1"
TIMEOUT_SECONDS = 60

# مجلدات برامجها تختبر رسائل الأخطاء والتحذيرات، فلا تُشغَّل مع --strict
WARNINGS_EXPECTED_DIRS = ("اخطاء", "امان", "دقة", "فحص", "متعدد", "خارجي")
# برامج ميزات تحذيراتها مقصودة (المسار نسبةً إلى programs/ بلا امتداد)
WARNINGS_EXPECTED = {
    "انواع/هياكل_صيغة_قديمة",
    "مكتبة/رياضيات_حجب",
    "مؤشرات/جديد_مهملة",
    "مؤشرات/حجب_المدمجات",
    "انواع/هياكل_قديمة_في_تصريح",
    "ميزات/مدمجة_متنوعة",       # دالة مستخدم تحجب دالة مدمجة
    "انواع/غموض_الفهرس",         # الصيغة القديمة لتعريف المصفوفة ما زالت تعمل
}


# MEEM_COMMAND: قائمة JSON بأمر مجمّع خارجي تُشغَّل به البرامج المرجعية بدل مجمّع هذه الشجرة، مثل
# ["/مسار/meem"] للحزمة المضمَّنة، أو أمر حاوية يشغّلها (انظر scripts/test-bundle.py)
EXTERNAL_COMMAND = json.loads(os.environ["MEEM_COMMAND"]) if os.environ.get("MEEM_COMMAND") else None
# البرامج تقرأ PATH عبر FFI (getenv): موجود وقيمته لا تدل على شيء
EXTERNAL_ENV = {"PATH": "/meem-test-no-such-directory"}
# MEEM_RUN_PREFIX: قائمة JSON بأمر يُشغَّل به الملف المبني (حاوية ليس فيها مجمّع ولا رابط)
RUN_PREFIX = json.loads(os.environ["MEEM_RUN_PREFIX"]) if os.environ.get("MEEM_RUN_PREFIX") else []


# MEEM_BUILD=1: كل برنامج يُبنى ملفاً تنفيذياً مستقلاً (meem build) ثم يُشغَّل الملف، ويُقارن بالناتج المرجعي
# نفسه: stdout ورمز الخروج و stderr (تحذيرات البناء ثم ما يكتبه الملف). البرامج التي خياراتها ليست تشغيلاً
# (--check، --fix، --list-*) لا تُبنى.
BUILD_MODE = bool(os.environ.get("MEEM_BUILD"))
NOT_A_RUN = ("--check", "--fix", "--list-keywords", "--list-types", "--list-modules", "--list-module",
             "--emit-ir", "--version", "--help")


class BuiltProcess:
    def __init__(self, returncode, stdout, stderr):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


def build_and_run(path, extra_args, stdin_data):
    """يبني البرنامج ثم يشغّل الملف الناتج؛ يرجع ما يكافئ نتيجة التشغيل المباشر."""
    compiler = EXTERNAL_COMMAND or [sys.executable, "-m", "my_compiler.main"]
    env = EXTERNAL_ENV if EXTERNAL_COMMAND else dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT)
    cwd = tempfile.gettempdir() if EXTERNAL_COMMAND else PROJECT_ROOT
    with tempfile.TemporaryDirectory(prefix="meem-built-") as work:
        exe = os.path.join(work, "برنامج")
        built = subprocess.run(compiler + ["build", path, "-o", exe] + extra_args, capture_output=True,
                               cwd=cwd, env=env, timeout=TIMEOUT_SECONDS)
        if built.returncode != 0:
            return BuiltProcess(built.returncode, built.stdout, built.stderr)
        ran = subprocess.run(RUN_PREFIX + [exe], input=stdin_data, capture_output=True, cwd=work,
                             env=EXTERNAL_ENV, timeout=TIMEOUT_SECONDS)
        return BuiltProcess(ran.returncode, built.stdout + ran.stdout, built.stderr + ran.stderr)


def default_options(path):
    rel = os.path.splitext(os.path.relpath(path, PROGRAMS_DIR))[0].replace(os.sep, "/")
    if rel.split("/")[0] in WARNINGS_EXPECTED_DIRS or rel in WARNINGS_EXPECTED:
        return []
    return ["--strict"]


def run_program(path):
    """يشغّل برنامجاً ويرجع لقطة نصية واحدة لكل ما صدر عنه."""
    stdin_path = os.path.splitext(path)[0] + ".in"
    stdin_data = b""
    if os.path.exists(stdin_path):
        with open(stdin_path, "rb") as f:
            stdin_data = f.read()

    extra_args = default_options(path)
    args_path = os.path.splitext(path)[0] + ".args"
    if os.path.exists(args_path):
        with open(args_path, "r", encoding="utf-8") as f:
            extra_args = [line.strip() for line in f if line.strip()]

    if BUILD_MODE:
        return snapshot_of(build_and_run(path, extra_args, stdin_data))

    if EXTERNAL_COMMAND:
        # مجمّع خارجي (الحزمة المضمَّنة): بيئة فارغة ومجلد عمل محايد، ولا وضع ظل (ليس من واجهة الأمر)
        proc = subprocess.run(
            EXTERNAL_COMMAND + [path] + extra_args, input=stdin_data, capture_output=True,
            cwd=tempfile.gettempdir(), env=EXTERNAL_ENV, timeout=TIMEOUT_SECONDS,
        )
        return snapshot_of(proc)

    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT)
    with shadow.report_file() as report:
        env[shadow.ENV] = report.path
        proc = subprocess.run(
            [sys.executable, "-m", "my_compiler.main", path] + extra_args,
            input=stdin_data, capture_output=True, cwd=PROJECT_ROOT, env=env,
            timeout=TIMEOUT_SECONDS,
        )
        findings = report.findings()
    if findings:
        raise AssertionError(shadow.describe(findings))
    return snapshot_of(proc)


DEV_TRACE_LINE = re.compile(r"  (ثم:|و \d+ غيرها$)")


def built_with_detector(path):
    args_path = os.path.splitext(path)[0] + ".args"
    if not os.path.exists(args_path):
        return False
    with open(args_path, encoding="utf-8") as f:
        return any(line.strip() in ("--debug", "--debug-mem") for line in f)


def without_dev_trace(snapshot):
    """
    الملف المبني بلا كاشف: «خطأ لم يُعالَج» فيه سطر «نشأ في» وحده، وأسطر «ثم» (كل جرّب مرّ به الخطأ) في وضع التطوير
    وحده (docs/design-0.11.md القسم 2.3)، ومعها «و ن غيرها» لما زاد على 16، فتُحذف من الناتج المرجعي قبل المقارنة.
    """
    return "".join(line for line in snapshot.splitlines(True) if not DEV_TRACE_LINE.match(line))


def snapshot_of(proc):
    out = proc.stdout.decode("utf-8", errors="replace")
    err = proc.stderr.decode("utf-8", errors="replace")
    # المسارات الكاملة (حقل path في خرج --json) تتبع مكان المستودع على الجهاز: تُستبدل بعلامة ثابتة
    out = out.replace(PROGRAMS_DIR, "<programs>")
    err = err.replace(PROGRAMS_DIR, "<programs>")
    snapshot = out
    if err:
        snapshot += "--- stderr ---\n" + err
    if snapshot and not snapshot.endswith("\n"):
        snapshot += "\n"
    return snapshot + f"--- exit: {proc.returncode} ---\n"


# مجلدات ملفاتها وحدات تُستورد ولا تُشغَّل منفردة
LIBRARY_DIRS = ("وحدات", "مكتبات", "ادوات")
# مجلد البرامج متعددة الملفات: يُشغَّل منه ما يبدأ اسمه برقم، والباقي وحدات يستوردها
MULTI_FILE_DIR = "متعدد"


def is_program(path):
    parts = os.path.relpath(path, PROGRAMS_DIR).split(os.sep)
    if BUILD_MODE:
        args_path = os.path.splitext(path)[0] + ".args"
        if os.path.exists(args_path):
            with open(args_path, encoding="utf-8") as f:
                if any(line.strip().split("=")[0] in NOT_A_RUN for line in f):
                    return False
    if any(part in LIBRARY_DIRS for part in parts[:-1]):
        return False
    if parts[0] == MULTI_FILE_DIR:
        return parts[-1][:1].isascii() and parts[-1][:1].isdigit()
    return True


def discover_programs():
    found = []
    for root, _dirs, files in os.walk(PROGRAMS_DIR):
        for name in files:
            if name.endswith(".م") and is_program(os.path.join(root, name)):
                found.append(os.path.join(root, name))
    return sorted(found)


class GoldenTests(unittest.TestCase):
    maxDiff = None


def _make_test(path):
    def test(self):
        expected_path = os.path.splitext(path)[0] + ".out"
        actual = run_program(path)
        if UPDATE:
            with open(expected_path, "w", encoding="utf-8") as f:
                f.write(actual)
            return
        if not os.path.exists(expected_path):
            self.fail(f"لا يوجد ملف متوقع: {expected_path} (شغّل مع UPDATE_GOLDEN=1 لإنشائه)")
        with open(expected_path, "r", encoding="utf-8") as f:
            expected = f.read()
        if BUILD_MODE and not built_with_detector(path):
            expected = without_dev_trace(expected)
        self.assertEqual(expected, actual)
    return test


for _path in discover_programs():
    _rel = os.path.splitext(os.path.relpath(_path, PROGRAMS_DIR))[0]
    setattr(GoldenTests, "test_" + _rel.replace(os.sep, "__"), _make_test(_path))


if __name__ == "__main__":
    unittest.main()
