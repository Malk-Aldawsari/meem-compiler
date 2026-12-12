#!/usr/bin/env python3
# my_compiler/scripts/test-bundle.py
"""
اختبار قبول الحزمة المضمَّنة: يثبت أنها قائمة بذاتها وتطابق مجمّع هذه الشجرة.

    python scripts/test-bundle.py <مجلد الحزمة> [--readonly] [--no-sandbox] [--no-timing] [--image=صورة ...]

ما يفعله، وكله ببيئة فارغة (لا PATH نافع، لا PYTHONPATH، لا HOME) ومن مجلد عمل محايد:
  1. الفحص الذاتي (meem --self-test).
  2. كل البرامج المرجعية (tests/programs، ومنها ملفات القبول في متعدد/) تُشغَّل بالحزمة ويُقارن ناتجها ورمز
     خروجها بالنواتج المرجعية، وهي ناتج مجمّع هذه الشجرة.
  3. البرامج نفسها مرة ثانية داخل حاوية (bwrap) ليس فيها من النظام إلا مكتبة C (وبيانات لغتها C.UTF-8): لا بايثون ولا llvmlite
     ولا أي ملف آخر. هذا اختبار الاستقلال الحقيقي. (يُتجاوز بـ --no-sandbox أو إن لم يوجد bwrap.)
  4. ما لا تغطيه البرامج المرجعية: المكدس الكبير، --emit-ir بصوره، --overlay، --debug-mem، متغيرات البيئة
     MEEM_PATH و MEEM_STDLIB، وتقرير --debug-mem، وأوامر الأدوات.
  5. meem build: ملف ساكن مستقل يطابق التشغيل المباشر؛ كل البرامج المرجعية مبنيةً؛ والبناء داخل حاوية بلا gcc
     والتشغيل في حاوية فارغة تماماً. (يُتجاوز بـ --no-build.)
  5ب. الرخص: لكل مكتبة مضمَّنة فعلاً سطر في NOTICE يشير إلى ملف رخصة، وكل ملف يشير إليه NOTICE موجود وغير
     فارغ، ورخص بايثون و llvmlite و LLVM و PyInstaller حاضرة؛ ورخصة ميم Apache-2.0 (LICENSE وLICENSE.en) مع TRADEMARKS.md وTHIRD_PARTY.md في جذر الحزمة
     مطابقة لما في جذر المستودع، وNOTICE يشير إليها.
  5ج. أدنى إصدار glibc تطلبه ملفات الحزمة يطابق المعلَن في bundle-info.json.
  5د. لكل --image=صورة (مثل docker.io/library/debian:12-slim): الفحص الذاتي وكل البرامج المرجعية، تشغيلاً وبناءً،
     داخل حاوية تلك التوزيعة (podman أو docker). هذا إثبات أن الحزمة تعمل على توزيعة بعينها.
  6. لم يُكتب شيء داخل مجلد الحزمة: قائمة ملفاتها (الحجم وزمن التعديل) قبل وبعد متطابقة.
  7. الأزمنة: بدء «مرحبا» و --check لملف متوسط ولملف يستورد وحدة، للحزمة ولمجمّع هذه الشجرة.

--readonly: يجعل مجلد الحزمة للقراءة فقط (chmod -R a-w) قبل كل ما سبق، ويعيد صلاحية الكتابة للمالك في النهاية.
يلزم لتشغيل هذا السكربت نفسه بايثون (هو السائق)، لا للحزمة. رمز الخروج 0 إن نجح كل شيء.
"""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
PROJECT_ROOT = os.path.dirname(REPO)
PROGRAMS = os.path.join(REPO, "tests", "programs")
CLEAN_ENV = {"PATH": "/meem-test-no-such-directory"}
# ما تحتاجه الحزمة من النظام: مكتبة C وحدها (والمحمِّل الحركي)
SYSTEM_LIBRARIES = ["libc.so.6", "libm.so.6", "libdl.so.2", "libpthread.so.0", "librt.so.1"]
LOADER = "/lib64/ld-linux-x86-64.so.2"
LIB_DIR = "/lib/x86_64-linux-gnu"
# بيانات اللغة C.UTF-8 من مكتبة C نفسها: بدونها تصنّف iswalpha وأخواتها الحروف غير اللاتينية «ليست حروفاً»
# (في أي تثبيت للمجمّع، لا في الحزمة وحدها)
C_LOCALE = "/usr/lib/locale/C.utf8"

failures = []


def report(ok, title, detail=""):
    print(("  نجح  " if ok else "  فشل  ") + title + (f": {detail}" if detail else ""), flush=True)
    if not ok:
        failures.append(title)


def run(command, stdin=b"", env=None, cwd=None, timeout=300):
    proc = subprocess.run(command, input=stdin, capture_output=True, env=CLEAN_ENV if env is None else env,
                          cwd=cwd or tempfile.gettempdir(), timeout=timeout)
    return proc.returncode, proc.stdout.decode("utf-8", "replace"), proc.stderr.decode("utf-8", "replace")


def listing(folder):
    found = {}
    for root, dirs, files in os.walk(folder):
        for name in dirs + files:
            path = os.path.join(root, name)
            info = os.lstat(path)
            found[os.path.relpath(path, folder)] = (info.st_size if stat.S_ISREG(info.st_mode) else 0, info.st_mtime_ns)
    return found


def golden_suite(command, build=False, run_prefix=None, tmpdir=None):
    """
    يشغّل اختبارات النواتج المرجعية بأمر مجمّع خارجي؛ يرجع (نجح؟، سطر الخلاصة، الفاشلة).
    build: كل برنامج يُبنى ملفاً تنفيذياً بـ meem build ثم يُشغَّل الملف (بالأمر run_prefix إن ذُكر).
    """
    env = dict(os.environ, MEEM_COMMAND=json.dumps(command), PYTHONPATH=PROJECT_ROOT, PYTHONDONTWRITEBYTECODE="1")
    if build:
        env["MEEM_BUILD"] = "1"
    if run_prefix:
        env["MEEM_RUN_PREFIX"] = json.dumps(run_prefix)
    if tmpdir:
        env["TMPDIR"] = tmpdir
    proc = subprocess.run([sys.executable, "-m", "unittest", "my_compiler.tests.test_golden"],
                          capture_output=True, env=env, cwd=PROJECT_ROOT, timeout=3600)
    text = proc.stderr.decode("utf-8", "replace")
    ran = re.search(r"Ran (\d+) tests", text)
    failed = re.findall(r"^(?:FAIL|ERROR): (\S+)", text, re.M)
    return proc.returncode == 0, f"{ran.group(1) if ran else '?'} برنامجاً", failed


def module_suite(command, run_prefix=None, tmpdir=None):
    """اختبارات الوحدات القياسية (tests/test_std_modules) بالحزمة نفسها: مباشرةً ومبنيةً؛ يرجع (نجح؟، الخلاصة، الفاشلة)."""
    env = dict(os.environ, MEEM_COMMAND=json.dumps(command), PYTHONPATH=PROJECT_ROOT, PYTHONDONTWRITEBYTECODE="1")
    for name in ("MEEM_STDLIB", "MEEM_PATH", "MEEM_BUILD"):
        env.pop(name, None)
    if run_prefix:
        env["MEEM_RUN_PREFIX"] = json.dumps(run_prefix)
    if tmpdir:
        env["TMPDIR"] = tmpdir
    proc = subprocess.run([sys.executable, "-m", "unittest", "my_compiler.tests.test_std_modules"],
                          capture_output=True, env=env, cwd=PROJECT_ROOT, timeout=3600)
    text = proc.stderr.decode("utf-8", "replace")
    ran = re.search(r"Ran (\d+) tests", text)
    failed = re.findall(r"^(?:FAIL|ERROR): (\S+)", text, re.M)
    return proc.returncode == 0, f"{ran.group(1) if ran else '?'} اختباراً", failed


def empty_sandbox(shared):
    """
    حاوية ليس فيها من النظام **شيء**: لا مكتبة C، لا صدفة، لا بايثون، لا رابط؛ فقط مجلد العمل shared.
    الملف التنفيذي الساكن يجب أن يعمل فيها.
    """
    bwrap = shutil.which("bwrap")
    if not bwrap:
        return None
    return [bwrap, "--unshare-all", "--die-with-parent", "--clearenv", "--setenv", "PATH", CLEAN_ENV["PATH"],
            "--bind", shared, shared, "--proc", "/proc", "--dev", "/dev"]


def sandbox_command(bundle, shared=None):
    """
    أمر يشغّل الحزمة داخل حاوية لا ترى من النظام إلا مكتبة C والبرامج المرجعية (للقراءة فقط).
    shared: مجلد عمل يُرى داخلها بمساره نفسه (للكتابة)، لتخرج منه الملفات المبنية.
    """
    bwrap = shutil.which("bwrap")
    if not bwrap:
        return None
    command = [bwrap, "--unshare-all", "--die-with-parent", "--clearenv",
               "--setenv", "PATH", CLEAN_ENV["PATH"],
               "--ro-bind", bundle, "/opt/meem", "--ro-bind", PROGRAMS, PROGRAMS,
               "--ro-bind", os.path.realpath(LOADER), LOADER,
               "--tmpfs", "/tmp", "--proc", "/proc", "--dev", "/dev", "--chdir", "/tmp"]
    if shared:
        command += ["--bind", shared, shared, "--setenv", "TMPDIR", shared]
    for name in SYSTEM_LIBRARIES:
        command += ["--ro-bind", os.path.realpath(os.path.join(LIB_DIR, name)), os.path.join(LIB_DIR, name)]
    if os.path.isdir(C_LOCALE):
        command += ["--ro-bind", C_LOCALE, C_LOCALE]
    return command + ["/opt/meem/meem"]


def feature_checks(exe, bundle, work):
    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    # المكدس الكبير: عودية بعمق 90 ألف لا تتسع في مكدس الخيط العادي
    deep = write("deep.me", 'func down(n i64) i64:\n    if n == 0:\n        return 0\n    return 1 + down(n - 1)\nprint(down(90000))\n')
    code, out, err = run([exe, deep])
    report((code, out) == (0, "90000\n"), "تشغيل بمكدس كبير (عودية بعمق 90000)", err.strip()[-200:])

    hello = write("hello.me", 'print("مرحبا")\n')
    # --emit-ir: بجوار المصدر، بمسار صريح، ومن مجلد مصدر للقراءة فقط
    code, out, _ = run([exe, hello, "--emit-ir"])
    report(code == 0 and os.path.getsize(os.path.join(work, "hello.ll")) > 100, "--emit-ir بجوار المصدر")
    explicit = os.path.join(work, "خرج", "صريح.ll")
    os.makedirs(os.path.dirname(explicit))
    code, out, _ = run([exe, hello, f"--emit-ir={explicit}"])
    report(code == 0 and os.path.getsize(explicit) > 100, "--emit-ir=مسار صريح")
    locked = os.path.join(work, "locked")
    locked_source = write("locked/program.me", 'print("من مجلد مقفل")\n')
    os.chmod(locked, 0o555)
    try:
        code, out, err = run([exe, locked_source, "--emit-ir"])
        moved = os.path.join(tempfile.gettempdir(), "program.ll")
        ok = code == 0 and out == "من مجلد مقفل\n" and moved in err and os.path.exists(moved)
        report(ok and not os.path.exists(os.path.join(locked, "program.ll")),
               "--emit-ir ومجلد المصدر للقراءة فقط: الملف في المجلد المؤقت", err.strip()[-200:])
        if os.path.exists(moved):
            os.unlink(moved)
    finally:
        os.chmod(locked, 0o755)

    # --debug-mem: تحرير مزدوج يُكشف
    double = write("double.me", 'm = new(5)\nn = m\nfree(m)\nfree(n)\n')
    code, out, err = run([exe, double, "--debug-mem"])
    report(code == 3 and "a double free" in err, "--debug-mem يكشف التحرير المزدوج", err.strip()[-200:])

    # --overlay: محتوى الملف المستورَد من ملف آخر
    main = write("project/main.me", 'import "unit"\nprint(double(21))\n')
    unit = write("project/unit.me", 'func double(x i64) i64:\n    return x * 2\n')
    unsaved = write("not_saved.txt", 'func double(x str) str:\n    return x .. x\n')
    code, out, _ = run([exe, "--check", "--json", main])
    plain_ok = code == 0 and json.loads(out)["ok"]
    code, out, _ = run([exe, "--check", "--json", main, "--overlay", f"{unit}={unsaved}"])
    report(plain_ok and code == 2 and not json.loads(out)["ok"], "--overlay يستبدل محتوى ملف مستورَد")

    # متغيرات البيئة
    library = write("outside_libs/far_tools.me", 'func three() i64:\n    return 3\n')
    user = write("imports.me", 'import far_tools\nprint(three())\n')
    code, out, err = run([exe, user], env=dict(CLEAN_ENV, MEEM_PATH=os.path.dirname(library)))
    report((code, out) == (0, "3\n"), "MEEM_PATH", err.strip()[-200:])
    write("stdlike/math.me", 'func sqrt(x f64) f64:\n    return 99.0\n')
    math_user = write("computes.me", 'import math\nprint(sqrt(16.0))\n')
    code, out, _ = run([exe, math_user])
    bundled = (code, out) == (0, "4.0\n")
    code, out, err = run([exe, math_user], env=dict(CLEAN_ENV, MEEM_STDLIB=os.path.join(work, "stdlike")))
    report(bundled and (code, out) == (0, "99.0\n"), "MEEM_STDLIB (والمكتبة المرفقة بدونه)", err.strip()[-200:])
    # تقرير الكاشف (0.7.0): ما لم يُحرَّر من الافتراضي معلومة، ولا شيء حين يُحرَّر كل ما حُجز
    leak = write("report.me", 'q = [1, 2]\nprint(len(q))\n')
    code, out, err = run([exe, leak, "--debug-mem"])
    freed = write("freed.me", 'q = [1, 2]\nprint(len(q))\nfree(q)\n')
    silent = run([exe, freed, "--debug-mem"])[2]
    report(code == 0 and "[memory] note" in err and silent == "", "تقرير --debug-mem: معلومة لما بقي، وصمت لما حُرّر",
           err.strip()[-200:])

    # أوامر الأدوات
    code, out, _ = run([exe, "--version", "--json"])
    info = json.loads(out)
    report(code == 0 and info["bundled"] is True, "--version --json", out.strip())
    code, out, _ = run([exe, "--list-modules", "--json"], cwd=work)
    standard = [m for m in json.loads(out)["modules"] if m["origin"] == "standard"]
    inside = bool(standard) and all(os.path.realpath(m["path"]).startswith(os.path.realpath(bundle)) for m in standard)
    report(code == 0 and inside, "--list-modules: المكتبة القياسية من داخل الحزمة",
           ", ".join(m["name"] for m in standard))
    code, out, _ = run([exe, "--list-module", "math", "--json"])
    report(code == 0 and json.loads(out)["functions"], "--list-module math")
    for option in ("--help", "--list-keywords", "--list-types"):
        code, out, _ = run([exe, option])
        report(code == 0 and len(out) > 200, option)
    code, out, _ = run([exe, "--no-such-option"])
    report(code == 1, "خيار غير معروف: رمز الخروج 1")


def license_checks(bundle):
    """NOTICE والرخص: لا مكتبة مضمَّنة بلا نص رخصة، ولا إشارة في NOTICE إلى ملف غائب."""
    notice_path = os.path.join(bundle, "NOTICE")
    if not os.path.isfile(notice_path):
        report(False, "ملف NOTICE موجود")
        return
    with open(notice_path, encoding="utf-8") as f:
        notice = f.read()
    referenced = sorted(set(re.findall(r"licenses/([^\s،؛]+)", notice)))
    absent = [name for name in referenced
              if not os.path.isfile(os.path.join(bundle, "licenses", name))
              or os.path.getsize(os.path.join(bundle, "licenses", name)) == 0]
    report(bool(referenced) and not absent, f"كل ملف رخصة يشير إليه NOTICE موجود ({len(referenced)} ملفاً)",
           "، ".join(absent))

    # المكتبات المضمَّنة فعلاً: كل مكتبة مشتركة في _internal عدا مكتبة بايثون نفسها (رخصتها رخصة بايثون)
    internal = os.path.join(bundle, "_internal")
    bundled = sorted(name for name in os.listdir(internal)
                     if re.search(r"\.(so(\.[\d.]+)?|dylib|dll)$", name) and not name.startswith(("libpython", "python3")))
    unlicensed = []
    for name in bundled:
        line = next((l for l in notice.splitlines() if l.strip().startswith(f"- {name}:")), None)
        match = re.search(r"licenses/([^\s،؛]+)", line or "")
        if match is None or match.group(1) in absent:
            unlicensed.append(name)
    report(not unlicensed, f"لكل مكتبة مضمَّنة سطر في NOTICE برخصتها ({len(bundled)} مكتبة)", "، ".join(unlicensed))

    toolchain = os.path.join(bundle, "_internal", "my_compiler", "toolchain")
    if os.path.isdir(toolchain):
        parts = {"mold": "mold/mold", "musl": "musl/libc.a", "libatomic": "mold/lib/libatomic.so.1"}
        unlicensed_tools = [name for name, marker in parts.items()
                            if os.path.exists(os.path.join(toolchain, marker))
                            and not re.search(rf"- {name}.*\n\s+الرخصة: [^\n]*النص: licenses/\S+", notice)]
        report(not unlicensed_tools, "لكل أداة ربط مضمَّنة (mold، musl، libatomic) رخصتها في NOTICE",
               "، ".join(unlicensed_tools))

    components = {"Python": r"1\. Python.*?النص: licenses/\S+", "llvmlite": r"2\. llvmlite.*?النص: licenses/\S+",
                  "LLVM": r"3\. LLVM.*?النص: licenses/\S+", "PyInstaller": r"4\. PyInstaller.*?النص: licenses/\S+"}
    lacking = [title for title, pattern in components.items() if not re.search(pattern, notice, re.S)]
    report(not lacking, "رخص بايثون و llvmlite و LLVM و PyInstaller حاضرة", "، ".join(lacking))
    report("لم يُنسخ آلياً" not in notice and "لم يُعثر" not in notice, "لا مكوّن في NOTICE بلا نص رخصة")

    listed = set(referenced)
    extra = sorted(set(os.listdir(os.path.join(bundle, "licenses"))) - listed)
    report(not extra, "لا ملف في licenses/ لا يشير إليه NOTICE", "، ".join(extra))

    # رخصة ميم نفسها (Apache-2.0): في جذر الحزمة، بالبايتات نفسها التي في جذر المستودع
    differing = []
    for name in ("LICENSE", "LICENSE.en", "TRADEMARKS.md", "THIRD_PARTY.md"):
        path = os.path.join(bundle, name)
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            differing.append(f"{name} غائب")
            continue
        source = os.path.join(REPO, name)
        if os.path.isfile(source):
            with open(path, "rb") as a, open(source, "rb") as b:
                if a.read() != b.read():
                    differing.append(f"{name} يخالف المستودع")
    report(not differing, "رخصة ميم Apache-2.0 وTRADEMARKS وTHIRD_PARTY في جذر الحزمة مطابقة للمستودع", "، ".join(differing))
    report("LICENSE" in notice and "Apache" in notice, "NOTICE يشير إلى رخصة Apache-2.0")


def build_checks(exe, bundle, work, sandbox_wanted):
    """meem build من الحزمة: الملف الناتج مستقل، يطابق التشغيل المباشر، ويُبنى ويعمل بلا أي أداة من النظام."""
    def write(name, text):
        path = os.path.join(work, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    toolchain = os.path.join(bundle, "_internal", "my_compiler", "toolchain")
    report(os.path.isfile(os.path.join(toolchain, "mold", "mold")) and os.path.isfile(os.path.join(toolchain, "musl", "libc.a")),
           "سلسلة الربط مضمَّنة في الحزمة (mold و musl)")

    hello = write("build_hello.me", 'print("مرحبا من ملف مستقل")\n')
    out = os.path.join(work, "مرحبا_مبني")
    started = time.perf_counter()
    code, text, err = run([exe, "build", hello, "-o", out, "--json"])
    elapsed = time.perf_counter() - started
    info = json.loads(text)["build"] if code == 0 else None
    report(code == 0 and info["static"] is True and bundle in info["linker"],
           "meem build ببيئة فارغة: ربط ساكن بالرابط المضمَّن", (text + err).strip()[-200:])
    if code == 0:
        size = os.path.getsize(out)
        ran = run([out])
        report(ran[:2] == (0, "مرحبا من ملف مستقل\n"), f"الملف الناتج يعمل ({size / 1024:.0f} ك.ب، البناء {elapsed:.2f} ث)")
        described = subprocess.run(["file", out], capture_output=True).stdout.decode("utf-8", "replace")
        report("statically linked" in described, "الملف ساكن: لا يعتمد على أي مكتبة", described.strip()[-120:])

    # رمز الخروج وخطأ التشغيل والإدخال والمكدس الكبير، كالتشغيل المباشر
    program = write("build_behaviour.me", (
        'func down(n i64) i64:\n    if n == 0:\n        return 0\n    return 1 + down(n - 1)\n'
        'name = read_line("")\nprint("اهلا ", name, " ", down(90000))\nx = 0\nprint(1 / x)\n'))
    direct = run([exe, program], stdin="زيد\n".encode("utf-8"))
    built_path = os.path.join(work, "سلوك_مبني")
    code, text, err = run([exe, "build", program, "-o", built_path])
    built = run([built_path], stdin="زيد\n".encode("utf-8")) if code == 0 else (code, text, err)
    report(code == 0 and built == direct and direct[0] == 3,
           "المخرجات و stdin ورمز الخروج 3 وخطأ التشغيل تطابق التشغيل المباشر", str(built)[:200])

    # ملف كائني فقط، وربط حركي بمكتبات النظام بلا ملفات تطوير
    code, text, err = run([exe, "build", hello, "--emit-obj", "-o", os.path.join(work, "كائن")])
    report(code == 0 and os.path.getsize(os.path.join(work, "كائن.o")) > 500, "--emit-obj", (text + err)[-200:])
    dynamic = os.path.join(work, "حركي")
    code, text, err = run([exe, "build", hello, "-o", dynamic, "--dynamic"])
    report(code == 0 and run([dynamic])[:2] == (0, "مرحبا من ملف مستقل\n"),
           "--dynamic: ربط حركي بمكتبة C للنظام بلا gcc ولا ملفات تطوير", (text + err)[-200:])

    # مكتبة C خارج libc: حركي تلقائياً، و--static معها خطأ واضح
    if any(os.path.exists(os.path.join(folder, "libz.so.1")) for folder in (LIB_DIR, "/usr/lib/x86_64-linux-gnu")):
        zlib = write("build_inc.me", 'extern "z" func copy_inc() str? as "zlibVersion"\nprint(copy_inc() != nil)\n')
        zout = os.path.join(work, "زد_مبني")
        code, text, err = run([exe, "build", zlib, "-o", zout, "--json"], env=dict(CLEAN_ENV, PATH="/sbin:/usr/sbin"))
        info = json.loads(text)["build"] if code == 0 else None
        report(code == 0 and info["static"] is False and run([zout])[:2] == (0, 'true\n'),
               "مكتبة C خارج libc (zlib): تُربط حركياً بالنظام", (text + err)[-200:])
        code, text, err = run([exe, "build", zlib, "-o", zout, "--static"], env=dict(CLEAN_ENV, PATH="/sbin:/usr/sbin"))
        report(code == 2 and "it is not linked statically" in err, "--static مع مكتبة خارجية: خطأ ترجمة يشرح")

    # كل البرامج المرجعية: تُبنى ثم يُشغَّل الملف
    ok, summary, failed = golden_suite([exe], build=True)
    report(ok, f"كل البرامج المرجعية مبنيةً تطابق المرجع ({summary})", "، ".join(failed[:6]))

    # الاستقلال: البناء داخل حاوية ليس فيها إلا الحزمة ومكتبة C، والتشغيل في حاوية ليس فيها شيء
    shared = os.path.join(work, "مشترك")
    os.makedirs(shared)
    inside = sandbox_command(bundle, shared) if sandbox_wanted else None
    empty = empty_sandbox(shared) if sandbox_wanted else None
    if inside is None or empty is None:
        print("  تُجووز البناء داخل الحاوية (لا bwrap، أو طُلب تجاوزه)")
        return
    code, text, err = run(empty + ["/bin/sh", "-c", "true"])
    report(code != 0, "حاوية التشغيل فارغة (لا صدفة ولا مكتبة C)")
    ok, summary, failed = golden_suite(inside, build=True, run_prefix=empty, tmpdir=shared)
    report(ok, f"بناء داخل الحاوية (بلا gcc) وتشغيل في حاوية فارغة: يطابق المرجع ({summary})", "، ".join(failed[:6]))


def best_time(command, env, cwd, reps=9):
    best = 9e9
    for _ in range(reps):
        started = time.perf_counter()
        subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL, env=env, cwd=cwd)
        best = min(best, time.perf_counter() - started)
    return best


def distro_checks(bundle, image):
    """
    الحزمة داخل حاوية توزيعة بعينها (podman أو docker): الفحص الذاتي، كل البرامج المرجعية، ثم كلها مبنيةً بـ
    meem build داخلها ومشغَّلةً فيها. الحاوية صورة التوزيعة كما هي: لا بايثون فيها ولا مجمّع C.
    """
    engine = shutil.which("podman") or shutil.which("docker")
    if not engine:
        print("  تُجووز (لا podman ولا docker)")
        return
    name = f"meem-bundle-test-{os.getpid()}"
    with tempfile.TemporaryDirectory(prefix="meem-distro-") as shared:
        os.chmod(shared, 0o777)
        started = subprocess.run(
            [engine, "run", "-d", "--rm", "--name", name, "-v", f"{bundle}:/opt/meem:ro", "-v", f"{PROGRAMS}:{PROGRAMS}:ro",
             "-v", f"{shared}:{shared}", image, "sleep", "86400"], capture_output=True)
        if started.returncode != 0:
            report(False, f"تشغيل حاوية {image}", started.stderr.decode("utf-8", "replace").strip()[-200:])
            return
        inside = [engine, "exec", "-i", "-w", shared, "-e", f"PATH={CLEAN_ENV['PATH']}", "-e", f"TMPDIR={shared}", name]
        try:
            env = dict(os.environ)
            code, out, err = run([engine, "exec", name, "sh", "-c", "ldd --version | head -n 1; "
                                  "command -v python3 gcc cc ld >/dev/null && echo أدوات"], env=env)
            libc = out.strip().splitlines()[0] if out.strip() else "?"
            report("أدوات" not in out, f"الصورة {image}: {libc}؛ لا بايثون ولا مجمّع C ولا رابط فيها")
            code, out, err = run(inside + ["/opt/meem/meem", "--self-test"], env=env)
            report(code == 0, "meem --self-test", (out + err).strip()[-200:])
            ok, summary, failed = golden_suite(inside + ["/opt/meem/meem"], tmpdir=shared)
            report(ok, f"الناتج ورمز الخروج يطابقان المرجع ({summary})", "، ".join(failed))
            ok, summary, failed = golden_suite(inside + ["/opt/meem/meem"], build=True, run_prefix=inside, tmpdir=shared)
            report(ok, f"كل البرامج المرجعية مبنيةً ومشغَّلةً داخلها تطابق المرجع ({summary})", "، ".join(failed))
            plain = [engine, "exec", "-i", name]
            ok, summary, failed = module_suite(["/opt/meem/meem"], run_prefix=plain, tmpdir=shared)
            report(ok, f"اختبارات الوحدات القياسية داخلها، مباشرةً ومبنيةً ({summary})", "، ".join(failed))
        finally:
            subprocess.run([engine, "rm", "-f", name], capture_output=True)


def glibc_check(bundle):
    sys.path.insert(0, HERE)
    from glibc_floor import bundle_floor
    top, by_version = bundle_floor(bundle)
    found = f"{top[0]}.{top[1]}" if top else None
    try:
        with open(os.path.join(bundle, "bundle-info.json"), encoding="utf-8") as f:
            declared = json.load(f).get("glibc")
    except (OSError, ValueError):
        declared = None
    report(found is not None and declared == found, f"أدنى glibc تطلبه ملفات الحزمة: {found} (المعلَن في bundle-info.json: {declared})",
           by_version.get(top, "") if top else "")


def timings(exe, work):
    hello = os.path.join(work, "hello.me")
    medium = os.path.join(PROGRAMS, "all_language.me")
    importer = os.path.join(work, "computes.me")
    current = [sys.executable, "-m", "my_compiler.main"]
    current_env = dict(os.environ, PYTHONPATH=PROJECT_ROOT)
    rows = [("تشغيل «مرحبا»", [hello]), ("--version", ["--version"]),
            (f"--check ملف متوسط ({sum(1 for _ in open(medium, encoding='utf-8'))} سطراً)", ["--check", "--json", medium]),
            ("--check ملف يستورد رياضيات", ["--check", "--json", importer])]
    print("\nالأزمنة (أفضل 9، بالثواني):          الحزمة   هذه الشجرة")
    slow = []
    for title, args in rows:
        bundle_time = best_time([exe] + args, CLEAN_ENV, tempfile.gettempdir())
        tree_time = best_time(current + args, current_env, PROJECT_ROOT)
        print(f"  {title:<40} {bundle_time:6.3f}   {tree_time:6.3f}")
        if "--check" in args and bundle_time > 0.5:
            slow.append(title)
    if slow:
        print("  تنبيه: --check تجاوز 0.5 ث في: " + "، ".join(slow))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    images = [a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--image=")]
    options = {a for a in sys.argv[1:] if a.startswith("--") and not a.startswith("--image=")}
    if len(args) != 1:
        sys.exit(__doc__)
    bundle = os.path.abspath(args[0])
    exe = os.path.join(bundle, "meem.exe" if os.name == "nt" else "meem")
    readonly = "--readonly" in options

    size = sum(os.lstat(os.path.join(root, name)).st_size for root, _d, files in os.walk(bundle) for name in files)
    print(f"الحزمة: {bundle}\nالحجم: {size / 1e6:.1f} م.ب في {sum(len(f) for _r, _d, f in os.walk(bundle))} ملفاً")
    if readonly:
        subprocess.run(["chmod", "-R", "a-w", bundle], check=True)
        print("dir_name llqraaa fqt (chmod -R a-w)")
    before = listing(bundle)
    try:
        with tempfile.TemporaryDirectory(prefix="meem-bundle-test-") as work:
            print("\n1) الفحص الذاتي")
            code, out, err = run([exe, "--self-test"])
            report(code == 0, "meem --self-test", (out + err).strip())

            print("\n2) كل البرامج المرجعية بالحزمة، ببيئة فارغة")
            ok, summary, failed = golden_suite([exe])
            report(ok, f"الناتج ورمز الخروج يطابقان المرجع ({summary})", "، ".join(failed))

            print("\n3) كل البرامج المرجعية داخل حاوية ليس فيها إلا مكتبة C")
            sandbox = None if "--no-sandbox" in options else sandbox_command(bundle)
            if sandbox is None:
                print("  تُجووز (لا bwrap، أو طُلب تجاوزه)")
            else:
                code, out, err = run(sandbox + ["--self-test"])
                report(code == 0, "meem --self-test داخل الحاوية", (out + err).strip())
                code, out, err = run(sandbox[:-1] + ["/bin/sh", "-c", "true"])
                report(code != 0, "الحاوية لا صدفة فيها ولا بايثون (/bin/sh غير موجود)")
                ok, summary, failed = golden_suite(sandbox)
                report(ok, f"الناتج ورمز الخروج يطابقان المرجع ({summary})", "، ".join(failed))

            print("\n4) ما لا تغطيه البرامج المرجعية")
            feature_checks(exe, bundle, work)

            print("\n5) الملف التنفيذي المستقل: meem build")
            if "--no-build" in options:
                print("  تُجووز (طُلب)")
            else:
                build_checks(exe, bundle, work, "--no-sandbox" not in options)

            print("\n5أ) الوحدات القياسية بالحزمة")
            ok, summary, failed = module_suite([exe])
            report(ok, f"اختبارات الوحدات القياسية، مباشرةً ومبنيةً ({summary})", "، ".join(failed))

            print("\n5ب) الرخص")
            license_checks(bundle)

            print("\n5ج) أدنى إصدار لمكتبة C")
            glibc_check(bundle)
            for image in images:
                print(f"\n5د) داخل حاوية التوزيعة {image}")
                distro_checks(bundle, image)

            print("\n6) لا كتابة داخل مجلد الحزمة")
            after = listing(bundle)
            changed = sorted(set(before) ^ set(after)) + sorted(k for k in before if k in after and before[k] != after[k])
            report(not changed, "قائمة الملفات (الحجم وزمن التعديل) لم تتغير", "، ".join(changed[:5]))

            if "--no-timing" not in options:
                timings(exe, work)
    finally:
        if readonly:
            subprocess.run(["chmod", "-R", "u+w", bundle], check=True)

    print("\n" + ("كل الفحوص نجحت." if not failures else f"فشل {len(failures)}: " + "؛ ".join(failures)))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
