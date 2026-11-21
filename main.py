# my_compiler/main.py

import json
import os
import sys
import traceback
from .modules import load_program, describe_module, list_modules
from .semantic_analyzer import SemanticAnalyzer
from .codegen import CodeGenerator
from .diagnostics import (
    CompilerError, CompilationFailed, format_warnings, dedupe_diagnostics, PHASE_INTERNAL, PHASE_LEXICAL,
    SEVERITY_ERROR, diagnostic_order,
)
from .language import (
    describe_language, format_language_text, describe_types, format_types_text,
)

# رموز الخروج (يعتمد عليها المحرر للتمييز بين الحالات دون تحليل النص)
EXIT_OK = 0
EXIT_INTERNAL_ERROR = 1     # خطأ داخلي في المجمّع
EXIT_USAGE = 1              # استخدام خاطئ لسطر الأوامر (خيار غير معروف، ملف غير موجود)
EXIT_COMPILE_ERROR = 2      # أخطاء لفظية/نحوية/دلالية: لم يُنفَّذ شيء من البرنامج
EXIT_RUNTIME_ERROR = 3      # خطأ تشغيل من الكود المولَّد (يخرج به البرنامج نفسه)

RECURSION_LIMIT = 40000


def use_utf8_streams():
    """المخرجات UTF-8 دائماً، لا بحسب إعدادات النظام (مهم على ويندوز وعند التوجيه إلى أنبوب)."""
    for stream in (sys.stdout, sys.stderr, sys.stdin):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def use_utf8_ctype():
    """
    تصنيف الحروف في مكتبة C (iswalpha وأخواتها عبر «خارجي») يتبع LC_CTYPE. بيئة بلا لغة (C/POSIX) تجعل
    كل حرف غير لاتيني «ليس حرفاً»؛ فتُستبدل بـ C.UTF-8 كما يفعل مفسّر بايثون العادي عند بدئه. المفسّر
    المضمَّن في الحزمة لا يفعلها بنفسه، فبدونها يختلف ناتج البرنامج نفسه بين التثبيتين.
    """
    import locale
    try:
        current = locale.setlocale(locale.LC_CTYPE, "")
    except locale.Error:
        current = "C"
    if current in ("C", "POSIX"):
        for name in ("C.UTF-8", "C.utf8", "UTF-8"):
            try:
                locale.setlocale(locale.LC_CTYPE, name)
                return
            except locale.Error:
                continue


PROGRAM = "meem"

HELP = """meem — the Meem language compiler

Usage:
  meem file.meem [options]            compile the file and run it
  meem file.meem [options] -- args    what follows "--" are the program's own arguments (os.args)
  meem --check file.meem [options]    check the file without running it
  meem build file.meem [-o out]       build a standalone executable that runs without Meem or Python
  meem --fix file.meem                write a copy in the new forms (file_fixed.meem) beside the original
  meem --version [--json]             the version number
  meem --self-test                    a quick self-check of the installation: one line on success,
                                      or exit code 1 with a message naming the cause
  meem --help                         this help

Run options:
  --strict          every warning is an error that stops the run (except advisory warnings)
  --debug-mem       the tracker (on by default in a direct run) and a report at the end of what was
                    never freed, slots and blocks
  --release         no memory tracker: faster and lighter (the default with build); use after free is
                    undefined behaviour
  --fast            a fast build: no tracker, overflow wraps, and no index bounds checks (indexing
                    outside them is undefined behaviour)
  --no-ffi          reject any "extern" declaration (a C library function) outside the standard library
  --no-system       reject importing the fs and os modules in a user program (for the playground)
  --no-unsafe       reject "danger" blocks and functions
  --no-default-allocator   every allocation must name its allocator
  --warn-unproven   show what the compiler cannot prove (no evidence of a free, may be used before
                    assignment, how many generic instances): outside the default mode
  --strict-memory   memory level two: every allocation needs a proven free in the same unit
  --emit-ir[=file]  save the LLVM IR in the named file, or beside the source with a .ll extension
  --version         the version number

Build options (with build; the run options also apply, except --emit-ir with no path):
  -o out            the output file name (the default: the source's name without its extension, beside it)
  -O0               build with no O2 optimization (a build is optimized by default): faster to build, slower to run
  --cpu=native      this machine's processor instructions: faster, and the file may not run on an older one
  --static          static linking: one file with no dependency (the default with the bundled linker
                    when no external C library is used)
  --dynamic         dynamic linking against the system C library (needed by a program that uses
                    another C library through "extern")
  --emit-obj        stop at the object file (out.o) without linking
  --target target   build for another target (x86_64-linux-musl, x86_64-linux-gnu)
  --link-arg arg    an extra argument for the linker; repeatable
  --json            the build's result and diagnostics as JSON

Check options (with --check):
  --json            structured JSON output
  --stdin           read the code from standard input; the named file only sets the name and the
                    import directory
  --overlay path=file  read the imported file "path" from "file" (for content not yet saved); repeatable

For tools (all of them accept --json):
  meem --list-keywords           the language's keywords, types, constants, builtins and operators
  meem --list-types              the types, their forms, and the types allowed in extern signatures
  meem --list-options            every command-line option: what it takes and when it was added
  meem --list-modules [file.meem]  the modules "import" can find from the file's directory (or the
                                 current one)
  meem --list-module name|path   a module's public functions, structs and constants with their
                                 signatures and doc comments

Exit codes:
  0  success                       2  compile errors (lexical, syntax, semantic, link): nothing ran
  1  a command-line error or an internal error   3  a runtime error from the program itself

Paths: the file's path is relative to the current directory, as with any command. An import inside a
file is resolved relative to that file's directory, not the current one. Modules are looked for in:
the standard library, the file's directory, libraries/ beside the main file, then the directories in the
MEEM_PATH environment variable. The details are in docs/cli.md, and the tools' output contract in
docs/tools-contract.md."""

USAGE = "error: please name the source file. For example:  meem main.meem\nFor help:  meem --help"

# ===================================================================
#  خيارات سطر الأوامر: مصدرها الواحد. المحلل (parse_args) يقرؤها، و meem --list-options [--json] يعرضها للأدوات.
#    name      الخيار كما يُكتب
#    value     ما يأخذه: None (علَم بلا قيمة)، أو وصف القيمة. optional: القيمة اختيارية (بصيغة خيار=قيمة)
#    scope     أين يعمل: "run" (التشغيل)، "build"، "check"، "tool" (أمر مستقل)، "any"
#    since     الإصدار الذي أُضيف فيه؛ None لما سبق سجل التغييرات (0.4.0 أو قبله)
#    repeat    يتكرر في السطر الواحد
# ===================================================================
OPTION_LIST_VERSION = 1
OPTIONS = (
    {"name": "--check", "value": None, "scope": "tool", "since": None, "description": "check the file without running it"},
    {"name": "--fix", "value": None, "scope": "tool", "since": None,
     "description": "write a copy in the new forms (file_fixed.meem) beside the original"},
    {"name": "--json", "value": None, "scope": "any", "since": None, "description": "structured JSON output for the command it accompanies"},
    {"name": "--stdin", "value": None, "scope": "check", "since": None,
     "description": "read the code from standard input; the named file only sets the name and the import directory"},
    {"name": "--overlay", "value": "path=file", "scope": "check", "since": None, "repeat": True,
     "description": "the imported file 'path' is read from 'file' (a copy not yet saved)"},
    {"name": "--strict", "value": None, "scope": "run", "since": None,
     "description": "every warning is an error that stops the run (except advisory warnings)"},
    {"name": "--warn-unproven", "value": None, "scope": "run", "since": "0.17.0",
     "description": "show what the compiler cannot prove (no evidence of a free, may be used before "
                    "assignment, how many generic instances): outside the default mode "
                    "(my_compiler/warning_policy.py)"},
    {"name": "--strict-memory", "value": None, "scope": "run", "since": "0.17.0",
     "description": "memory level two: every allocation needs a proven free in the same unit. The "
                    "default for the standard library only, and optional for a user program"},
    {"name": "--debug-mem", "value": "fail", "optional": True, "scope": "run", "since": None,
     "description": "the tracker and a report of what was never freed at the end (the tracker alone is "
                    "the default in a direct run since 0.10.0); and --debug-mem=fail (since 0.13.0): "
                    "whatever is left at exit fails the run with code 4"},
    {"name": "--release", "value": None, "scope": "run", "since": "0.10.0",
     "description": "no memory tracker: faster and lighter, and use after free is undefined behaviour (the default with build)"},
    {"name": "--fast", "value": None, "scope": "run", "since": "0.12.0",
     "description": "a fast build: no tracker, overflow wraps (defined), and no bounds checks when "
                    "indexing lists and arrays (indexing outside them is undefined behaviour)"},
    {"name": "--check-overflow", "value": None, "scope": "run", "since": None,
     "description": "accepted for compatibility and does nothing (overflow checking is on by default)"},
    {"name": "--no-ffi", "value": None, "scope": "run", "since": None,
     "description": "reject any 'extern' declaration outside the standard library"},
    {"name": "--no-default-allocator", "value": None, "scope": "run", "since": "0.7.0",
     "description": "no_default mode for the whole program except the standard library: every allocation names its allocator"},
    {"name": "--no-system", "value": None, "scope": "run", "since": "0.7.0",
     "description": "reject importing the fs and os modules in a user program (no files, no environment, no arguments), for the playground"},
    {"name": "--no-unsafe", "value": None, "scope": "run", "since": "0.7.0",
     "description": "reject the 'danger' region (the low-level layer) outside the standard library, for the playground"},
    {"name": "--emit-ir", "value": "file", "optional": True, "scope": "run", "since": None,
     "description": "save the LLVM IR in the named file, or beside the source with a .ll extension"},
    {"name": "--full-buffered", "value": None, "scope": "run", "since": None,
     "description": "do not flush the output on every line when it goes to a file or a pipe"},
    {"name": "--debug", "value": None, "scope": "run", "since": None,
     "description": "debugging: the memory tracker (since 0.10.0, which is what build needs), and full details on an internal compiler error"},
    {"name": "--", "value": "args...", "scope": "run", "since": "0.5.1",
     "description": "what follows are the program's own arguments (os.args), not compiler options"},
    {"name": "-o", "value": "out", "scope": "build", "since": "0.5.0", "description": "the output file's name"},
    {"name": "-O", "value": None, "scope": "build", "since": "0.5.2",
     "description": "accepted for compatibility and does nothing: a build is optimized (O2) by default since 0.6.0"},
    {"name": "-O0", "value": None, "scope": "build", "since": "0.6.0",
     "description": "build with no O2 optimization: faster to build and slower to run (the same light optimization as a direct run)"},
    {"name": "--cpu=native", "value": None, "scope": "build", "since": "0.6.0",
     "description": "this machine's processor instructions: faster, and the file may not run on an older processor (for a local build)"},
    {"name": "--static", "value": None, "scope": "build", "since": "0.5.0", "description": "static linking: a file with no dependency"},
    {"name": "--dynamic", "value": None, "scope": "build", "since": "0.5.0",
     "description": "dynamic linking against the system C library"},
    {"name": "--emit-obj", "value": None, "scope": "build", "since": "0.5.0",
     "description": "stop at the object file without linking"},
    {"name": "--target", "value": "target", "scope": "build", "since": "0.5.0",
     "description": "build for another target (x86_64-linux-musl, x86_64-linux-gnu)"},
    {"name": "--link-arg", "value": "arg", "scope": "build", "since": "0.5.0", "repeat": True,
     "description": "an extra argument for the linker"},
    {"name": "--version", "value": None, "scope": "tool", "since": None, "description": "the version number"},
    {"name": "--help", "value": None, "scope": "tool", "since": None, "description": "the help"},
    {"name": "--self-test", "value": None, "scope": "tool", "since": "0.4.0", "description": "a quick self-check of the installation"},
    {"name": "--list-keywords", "value": None, "scope": "tool", "since": None,
     "description": "the language's keywords, types, constants, builtins and operators"},
    {"name": "--list-types", "value": None, "scope": "tool", "since": None,
     "description": "the types, their forms, and the types allowed in extern signatures"},
    {"name": "--list-modules", "value": None, "scope": "tool", "since": None,
     "description": "the modules 'import' can find from the file's directory or the current one"},
    {"name": "--list-module", "value": None, "scope": "tool", "since": None,
     "description": "a module's interface: its functions, structs and constants with their signatures and doc comments (the name or the path is a positional argument)"},
    {"name": "--list-options", "value": None, "scope": "tool", "since": "0.5.2",
     "description": "these command-line options, with what each takes and when it was added"},
)
PROGRAM_ARGS = "--"         # مفتاح وسائط البرنامج في قيم الخيارات
FLAGS = {o["name"] for o in OPTIONS if o["value"] is None or o.get("optional")}
VALUE_OPTIONS = {o["name"] for o in OPTIONS if o["value"] is not None and not o.get("optional")} - {PROGRAM_ARGS}
OPTIONAL_VALUE_FLAGS = {o["name"] for o in OPTIONS if o.get("optional")}       # خيار يُكتب وحده أو بصيغة خيار=قيمة


def describe_options():
    from .language import TOOLS_CONTRACT_VERSION
    return {
        "version": OPTION_LIST_VERSION, "contract": TOOLS_CONTRACT_VERSION,
        "options": [{"name": o["name"], "takes_value": o["value"] is not None, "value": o["value"],
                     "value_optional": bool(o.get("optional")), "repeatable": bool(o.get("repeat")),
                     "scope": o["scope"], "since": o["since"], "description": o["description"]} for o in OPTIONS],
    }


def format_options_text(info):
    lines = []
    for o in info["options"]:
        name = o["name"] + (f"[={o['value']}]" if o["value_optional"] else f" {o['value']}" if o["takes_value"] else "")
        lines.append(f"  {name:<22} {o['description']}" + (f"  (since {o['since']})" if o["since"] else ""))
    return "\n".join(lines)


# خيارات أُزيلت: رسالة تقول ما يحل محلها (لا تُقبل ولا تُذكر في --list-options)
REMOVED_OPTIONS = {
    "--wrap-overflow": "wrapping is explicit where it happens: wrapping_add(a, b), wrapping_sub and wrapping_mul, or --fast for the whole program",
}


class UsageError(Exception):
    pass


def parse_args(argv):
    """يرجع (مجموعة الخيارات، {خيار: [قيمه]}، الوسائط الموضعية). خيار غير معروف خطأ استعمال."""
    flags, values, positional = set(), {}, []
    index = 0
    while index < len(argv):
        arg = argv[index]
        index += 1
        if arg == "--":
            # ما بعد «--» وسائط للبرنامج نفسه (نظام.وسائط)، لا خيارات للمجمّع
            values[PROGRAM_ARGS] = list(argv[index:])
            break
        if arg in ("-h", "-?"):
            arg = "--help"
        if arg.startswith("-o") and len(arg) > 2 and not arg.startswith("--"):
            arg, argv = "-o", argv[:index] + [arg[2:].lstrip("=")] + argv[index:]      # -oناتج و -o=ناتج
        name, has_value, value = arg.partition("=") if arg.startswith("--") else (arg, "", "")
        if name in VALUE_OPTIONS:
            if not has_value:
                if index >= len(argv):
                    raise UsageError(f"the option {name} needs a value")
                value = argv[index]
                index += 1
            values.setdefault(name, []).append(value)
        elif name in OPTIONAL_VALUE_FLAGS and has_value:
            if not value:
                raise UsageError(f"the option {name}= needs a value")
            flags.add(name)
            values[name] = [value]
        elif arg in FLAGS:
            flags.add(arg)
        elif arg in REMOVED_OPTIONS:
            raise UsageError(f"the option {arg} was removed in 0.12.0: {REMOVED_OPTIONS[arg]}")
        elif arg.startswith("--"):
            raise UsageError(f"an unknown option: {arg}")
        else:
            positional.append(arg)
    return flags, values, positional


def read_overlays(specs):
    """--overlay مسار=ملف: محتوى ملف مستورَد يُقرأ من ملف آخر (نسخة المحرر غير المحفوظة)."""
    overlays = {}
    for spec in specs:
        path, sep, content_file = spec.partition("=")
        if not sep or not path or not content_file:
            raise UsageError(f"the form of --overlay is path=file, not '{spec}'")
        try:
            with open(content_file, "rb") as f:
                overlays[path] = f.read().decode("utf-8")
        except (OSError, UnicodeDecodeError) as e:
            raise UsageError(f"the overlay file could not be read '{content_file}': {e}")
    return overlays


BUILD_INFO_FILE = "build_info.json"


def build_identity():
    """
    (تجزئة الإيداع الذي بُني منه هذا المجمّع، هل كانت شجرته معدَّلة)، أو (None, False) إن لم يُعرف.
    الحزمة المضمَّنة تحمل ملفاً كتبه سكربت البناء؛ وشجرة المصدر تسأل git إن كانت مستودعاً.
    """
    from .modules import resource_dir
    folder = resource_dir()
    try:
        with open(os.path.join(folder, BUILD_INFO_FILE), encoding="utf-8") as f:
            info = json.load(f)
        return info.get("commit") or None, bool(info.get("dirty"))
    except (OSError, ValueError):
        pass
    if getattr(sys, "frozen", False) or not os.path.exists(os.path.join(folder, ".git")):
        return None, False
    import subprocess
    try:
        def git(*args):
            out = subprocess.run(["git", "-C", folder, *args], capture_output=True, timeout=5)
            return out.stdout.decode("utf-8", "replace").strip() if out.returncode == 0 else None
        commit = git("rev-parse", "HEAD")
        status = git("status", "--porcelain")
    except (OSError, subprocess.TimeoutExpired):
        return None, False
    return commit or None, bool(commit and status)


def build_version():
    """the version number مع ما يميّز هذا البناء: 0.5.0+35c346d، ومع شجرة معدَّلة 0.5.0+35c346d.dirty"""
    from . import __version__
    commit, dirty = build_identity()
    if not commit:
        return __version__
    return f"{__version__}+{commit[:7]}" + (".dirty" if dirty else "")


def version_info():
    import llvmlite
    from . import __version__
    from .language import LANGUAGE_INFO_VERSION, TOOLS_CONTRACT_VERSION
    commit, dirty = build_identity()
    return {
        "name": PROGRAM, "version": __version__, "build": build_version(), "commit": commit, "dirty": dirty,
        "contract": TOOLS_CONTRACT_VERSION,
        "language_info": LANGUAGE_INFO_VERSION, "check_json": CHECK_JSON_VERSION,
        "python": sys.version.split()[0], "llvmlite": llvmlite.__version__,
        "bundled": bool(getattr(sys, "frozen", False)),      # حزمة قائمة بذاتها (مفسّرها و LLVM داخلها)
    }


def ir_output_path(source_file, requested):
    """
    أين يُكتب ملف --emit-ir: المسار الصريح إن ذُكر؛ وإلا بجوار المصدر. إن كان مجلد المصدر لا يُكتب فيه
    (مجلد للقراءة فقط) فالمجلد المؤقت للنظام، ويُذكر المسار على stderr.
    """
    if requested:
        return requested, False
    beside = os.path.splitext(source_file)[0] + ".ll"
    folder = os.path.dirname(os.path.abspath(beside))
    if os.access(folder, os.W_OK) and (not os.path.exists(beside) or os.access(beside, os.W_OK)):
        return beside, False
    import tempfile
    return os.path.join(tempfile.gettempdir(), os.path.basename(beside)), True


def self_command():
    """الأمر الذي يشغّل هذا المجمّع نفسه (المنفِّذ في الحزمة المضمَّنة، أو المفسّر مع الحزمة)."""
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        return [sys.executable], env
    package_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [package_parent, env.get("PYTHONPATH")]))
    return [sys.executable, "-m", "my_compiler.main"], env


def self_test():
    """
    --self-test: فحص سريع أن هذا التثبيت يعمل كله: ترجمة وتشغيل، استيراد وحدة قياسية، نداء دالة C،
    والفحص بخرج JSON. كل فحص يشغّل المجمّع نفسه في عملية مستقلة على ملفات في المجلد المؤقت للنظام.
    يطبع سطراً واحداً ويرجع 0، أو يطبع السبب ويرجع 1.
    """
    import subprocess
    import tempfile
    import time

    command, env = self_command()
    # الفحص يخص المجمّع ومكتبته المرفقة، لا ما تشير إليه بيئة من يستدعيه
    for name in ("MEEM_STDLIB", "MEEM_PATH", "MEEM_RC_REPORT", "MY_COMPILER_SHADOW"):
        env.pop(name, None)

    def check_json(proc):
        result = json.loads(proc.stdout.decode("utf-8"))
        found = (proc.returncode, result.get("version"), result.get("ok"),
                 [d.get("line") for d in result.get("diagnostics", [])])
        wanted = (EXIT_COMPILE_ERROR, CHECK_JSON_VERSION, False, [2])
        return None if found == wanted else f"expected {wanted} and got {found}"

    def prints(expected):
        def check(proc):
            out = proc.stdout.decode("utf-8", errors="replace")
            if (proc.returncode, out) == (EXIT_OK, expected):
                return None
            err = proc.stderr.decode("utf-8", errors="replace").strip().splitlines()
            return (f"expected {expected!r} with code 0, and got {out!r} with code {proc.returncode}"
                    + (f" ({err[-1]})" if err else ""))
        return check

    steps = [
        ("compiling a program and running it", 'print("meem " + str(6 * 7))\n', [], prints("meem 42\n")),
        ("importing the math module", 'import math\nprint(math.max(2.0, 5.0))\n', [], prints("5.0\n")),
        ("calling a C function from libm", 'extern "m" func cos_(x f64) f64 as "cos"\nprint(cos_(0.0))\n', [], prints("1.0\n")),
        ("the check with JSON output", 'x = 1\nprint(undefined_name)\n', ["--check", "--json"], check_json),
    ]
    started = time.perf_counter()
    try:
        with tempfile.TemporaryDirectory(prefix="meem-self-test-") as folder:
            for index, (title, source, options, verify) in enumerate(steps):
                path = os.path.join(folder, f"check{index + 1}.meem")
                with open(path, "w", encoding="utf-8") as f:
                    f.write(source)
                try:
                    proc = subprocess.run(command + options + [path], stdin=subprocess.DEVNULL,
                                          capture_output=True, env=env, cwd=folder, timeout=120)
                    problem = verify(proc)
                except subprocess.TimeoutExpired:
                    problem = "it did not finish in 120 seconds"
                except (OSError, ValueError) as e:
                    problem = f"{type(e).__name__}: {e}"
                if problem:
                    print(f"{PROGRAM}: the self-check failed at '{title}': {problem}", file=sys.stderr)
                    return EXIT_INTERNAL_ERROR
    except OSError as e:
        print(f"{PROGRAM}: the self-check failed: the temporary directory could not be used ({e})", file=sys.stderr)
        return EXIT_INTERNAL_ERROR
    elapsed = time.perf_counter() - started
    print(f"{PROGRAM} {build_version()}: the self-check passed ({len(steps)} checks in {elapsed:.2f} s)")
    return EXIT_OK


CHECK_JSON_VERSION = 3


def split_strict(warnings):
    """
    --strict: كل تحذير يصير خطأً يمنع التنفيذ، إلا التحذيرات الاستشارية (مثل متغير محلي يحجب عاماً)
    فتبقى تحذيرات. يرجع (الأخطاء، التحذيرات الباقية).
    """
    return as_errors([w for w in warnings if not w.advisory]), [w for w in warnings if w.advisory]


def promote_warnings(errors, warnings, strict):
    """يطبّق --strict: يرجع (الأخطاء بعد إضافة ما رُقّي، التحذيرات الباقية)."""
    if strict:
        promoted, warnings = split_strict(warnings)
        errors = errors + promoted
    return errors, warnings


def as_errors(warnings, option="--strict"):
    """كل تحذير يصير خطأً (بالرسالة والموضع نفسيهما)."""
    promoted = []
    for w in warnings:
        error = CompilerError(
            w.message, w.line, w.column, w.source_code, kind=w.kind, hint=w.hint, length=w.length,
            severity=SEVERITY_ERROR, notes=list(w.notes) + [f"a warning treated as an error because of the option {option}"],
            file=w.file, path=w.path, related=w.related,
        )
        promoted.append(error)
    return promoted


def fix_file(source_file, code_text):
    """--fix: يكتب نسخة بالصيغ الجديدة في ملف مجاور (اسم_fixed.meem) ولا يمسّ الأصل."""
    from .fixer import fix_source, remaining_warnings
    try:
        fixed, applied, skipped = fix_source(code_text, source_file)
    except CompilationFailed as e:
        print(e, file=sys.stderr)
        print("\nnothing was written: --fix works on a program whose only errors are the removed forms; fix the others above first.", file=sys.stderr)
        return EXIT_COMPILE_ERROR
    except CompilerError as e:
        print(e.attach_source(code_text), file=sys.stderr)
        print("\nnothing was written: --fix works on a program whose only errors are the removed forms; fix the error above first.", file=sys.stderr)
        return EXIT_COMPILE_ERROR

    name = os.path.basename(source_file)
    if not applied and not skipped:
        print(f"{name}: no old forms in it, nothing to fix.")
        return EXIT_OK
    for item in applied:
        print(f"  fixed    {item}")
    for item in skipped:
        print(f"  left      {item}")
    if not applied:
        print(f"{name}: no file was written (no automatic fix is possible).")
        return EXIT_OK

    stem, ext = os.path.splitext(source_file)
    target = f"{stem}_fixed{ext}"
    with open(target, "w", encoding="utf-8") as f:
        f.write(fixed)
    left = remaining_warnings(fixed, source_file)
    status = "the written file could not be checked" if left is None else (
        "no warnings" if not left else f"it still holds {len(left)} warning(s)")
    print(f"{name}: {len(applied)} fix(es) written in {os.path.basename(target)} ({status}). The original was not touched.")
    return EXIT_OK


def too_deep_error(code_text):
    """شبكة أمان: برنامج تجاوز عمق ما تتحمله مراحل المجمّع العودية دون أن يلتقطه حدّ المحلل النحوي."""
    return CompilerError(
        "the program is deeper than the compiler supports (very deep nesting in the expressions or the blocks)",
        source_code=code_text, kind="syntax",
        hint="split the long expressions across several statements, and move the nested blocks into functions.",
    )


ENCODING_HINT = ("save the file as UTF-8 from your editor (a file saved in the Windows Arabic "
                 "encoding, Windows-1256, needs converting).")


def decode_source(raw, name, as_json=False):
    """
    نص المصدر من بايتاته. ليس UTF-8: رسالة عربية واضحة لا تتبّع بايثون، ورمز الخروج 2. مع --json: سطر JSON صالح
    فيه التشخيص (phase: lexical، بسطر البايت وعموده) بصيغة --check --json نفسها.
    """
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as e:
        line = raw.count(b"\n", 0, e.start) + 1
        line_start = raw.rfind(b"\n", 0, e.start) + 1
        column = len(raw[line_start:e.start].decode("utf-8", "replace")) + 1
        shown = os.path.basename(name) if name else "<stdin>"
        message = f"the file {shown} is not UTF-8 (an invalid byte 0x{raw[e.start]:02x} at position {e.start})"
        error = CompilerError(message, line, column, raw.decode("utf-8", "replace"), kind=PHASE_LEXICAL,
                              hint=ENCODING_HINT)
        if as_json:
            print(json.dumps(diagnostics_json(name, [error], []), ensure_ascii=False))
        else:
            ident = f" {error.id}" if error.id else ""
            print(f"\n[error in the file{ident}] line {line} - {message}", file=sys.stderr)
            print(f"  hint: {ENCODING_HINT}", file=sys.stderr)
        sys.exit(EXIT_COMPILE_ERROR)


def read_source(source_file, as_json=False):
    """يقرأ الملف المصدر (انظر decode_source)."""
    with open(source_file, "rb") as f:
        return decode_source(f.read(), source_file, as_json)


def check_source(code_text, file_name, as_json, strict=False, allow_ffi=True, overlays=None,
                 allow_unsafe=True, no_default=False, allow_system=True, from_stdin=False,
                 warn_unproven=False, strict_memory=False):
    """--check: يحلل الكود دون توليد كود أو تنفيذ، ويرجع رمز الخروج."""
    errors, warnings = [], []
    imports, files = [], []
    try:
        program = load_program(file_name, code_text, overlays, check_extension=not from_stdin)
        imports, files = program.describe_imports()
        analyzer = SemanticAnalyzer(code_text)
        analyzer.allow_ffi = allow_ffi
        analyzer.allow_unsafe = allow_unsafe
        analyzer.no_default_flag = no_default
        analyzer.allow_system = allow_system
        analyzer.warn_unproven = warn_unproven
        analyzer.strict_memory = strict_memory
        errors, warnings = analyzer.analyze_program(program)
    except CompilationFailed as e:
        errors, warnings = e.errors, e.warnings
    except CompilerError as e:
        errors = [e.attach_source(code_text)]
    except RecursionError:
        errors = [too_deep_error(code_text)]
    except Exception as e:          # خطأ داخلي في المجمّع نفسه: يُبلَّغ كتشخيص لا كانهيار
        errors = [CompilerError(
            f"an internal compiler error during the check ({type(e).__name__}): {e}",
            source_code=code_text, kind=PHASE_INTERNAL,
        )]
    errors = dedupe_diagnostics(errors)
    warnings = dedupe_diagnostics(warnings)
    errors, warnings = promote_warnings(errors, warnings, strict)
    errors = dedupe_diagnostics(errors)

    if as_json:
        print(json.dumps(diagnostics_json(file_name, errors, warnings, imports, files), ensure_ascii=False))
    elif errors:
        print(CompilationFailed(errors, warnings), file=sys.stderr)
    else:
        if warnings:
            print(format_warnings(warnings), file=sys.stderr)
        print(f"no errors in {os.path.basename(file_name)}.")
    return EXIT_COMPILE_ERROR if errors else EXIT_OK


def diagnostics_json(file_name, errors, warnings, imports=(), files=()):
    """الخرج المنظّم للتشخيصات (--check --json، وأخطاء --list-module --json). انظر docs/tools-contract.md."""
    main_name = os.path.basename(file_name)
    main_path = os.path.abspath(file_name) if file_name and not file_name.startswith("<") else None
    diagnostics = []
    for d in sorted(errors + warnings, key=diagnostic_order):
        item = d.to_dict()
        if item["file"] is None:        # تشخيص في الملف الرئيسي
            item["file"], item["path"] = main_name, item["path"] or main_path
        item["advisory"] = bool(getattr(d, "advisory", False))
        diagnostics.append(item)
    return {
        "version": CHECK_JSON_VERSION,
        "ok": not errors,
        "file": main_name,
        "path": main_path,
        "summary": {"errors": len(errors), "warnings": len(warnings)},
        "diagnostics": diagnostics,
        "imports": list(imports),
        "files": list(files),
    }


BUILD_JSON_VERSION = 1


def build_program(program, code_text, source_file, values, args, check_overflow, debug_mem, line_buffered,
                  mem_report=False, mem_fail=False):
    """
    meem build: ملف كائني ثم ربط. يرجع وصف النتيجة (للخرج النصي و JSON). الأخطاء CompilerError كغيرها.
    """
    import tempfile
    from . import build

    output = (values.get("-o") or [None])[-1] or os.path.splitext(source_file)[0]
    if os.name == "nt" and not output.lower().endswith(".exe") and "--emit-obj" not in args:
        output += ".exe"
    if os.path.abspath(output) == os.path.abspath(source_file):
        raise build.BuildError("the output file is the source file itself", hint="give another name with -o")
    if "--static" in args and "--dynamic" in args:
        raise UsageError("--static and --dynamic do not go together")
    static = True if "--static" in args else (False if "--dynamic" in args else None)
    target = (values.get("--target") or [None])[-1]
    triple = build.llvm_triple(target)
    emit_obj = "--emit-obj" in args
    ir_path = (values.get("--emit-ir") or [None])[0]

    codegen = CodeGenerator(code_text, check_overflow=check_overflow, debug_mem=debug_mem, mem_report=mem_report,
                            mem_fail=mem_fail,
                            entry_name="meem_program")

    def decide(libraries):
        if emit_obj:
            return {"triple": triple, "static": None, "linker": None, "kind": None, "target": target}
        chosen = build.plan(libraries, static=static, target=target)
        chosen["triple"] = build.llvm_triple(chosen["target"]) if target else None
        chosen["module_asm"] = build.OWN_START_ASM if chosen["own_start"] else None
        return chosen

    with tempfile.TemporaryDirectory(prefix="meem-build-") as work:
        object_path = (output if output.endswith((".o", ".obj")) else output + ".o") if emit_obj \
            else os.path.join(work, "program.o")
        optimized = "-O0" not in args
        libraries, chosen = codegen.build_object(program, object_path, decide, emit_ir_path=ir_path,
                                                 line_buffered=line_buffered, optimize=2 if optimized else 0,
                                                 native_cpu="--cpu=native" in args)
        if emit_obj:
            return {"output": os.path.abspath(object_path), "object": True, "static": None, "linker": None,
                    "target": target, "libraries": libraries, "optimized": optimized}
        build.link(chosen, object_path, output, libraries, link_args=values.get("--link-arg", []))
    linker = os.path.join(chosen["linker"], "mold", "mold") if chosen["kind"] == "mold" else chosen["linker"]
    return {"output": os.path.abspath(output), "object": False, "static": chosen["static"],
            "linker": linker, "target": chosen["target"], "libraries": libraries, "optimized": optimized}


def run():
    use_utf8_streams()
    use_utf8_ctype()
    # مراحل المجمّع عودية؛ الحد الافتراضي (1000) يضيق عن تعابير وكتل مقبولة ضمن حدود المحلل النحوي
    sys.setrecursionlimit(RECURSION_LIMIT)
    try:
        args, values, positional = parse_args(sys.argv[1:])
        overlays = read_overlays(values.get("--overlay", []))
        building = bool(positional) and positional[0] == "build"
        if building:
            positional = positional[1:]
            if not positional:
                raise UsageError("build needs the source file. For example: meem build myprogram.meem -o myprogram")
        elif any(option in values for option in ("-o", "--target", "--link-arg")) or \
                args & {"--static", "--dynamic", "--emit-obj", "-O", "-O0", "--cpu=native"}:
            raise UsageError("the build options (-o, -O0, --cpu=native, --static, --dynamic, --emit-obj, --target, "
                             "--link-arg) come with build")
    except UsageError as e:
        print(f"error: {e}\nfor help:  {PROGRAM} --help", file=sys.stderr)
        sys.exit(EXIT_USAGE)
    debug = "--debug" in args
    emit_ir = "--emit-ir" in args
    line_buffered = "--full-buffered" not in args
    # الأوضاع الثلاثة (0.12.0، design-numerics القسم 6): التطوير (الكاشف، افتراضي في التشغيل المباشر)، والإصدار الآمن
    # (--release، افتراضي في build)، والإصدار السريع (--fast): التجاوز يلتف، وفحص حدود الفهرسة وحده يُحذف
    fast = "--fast" in args
    check_overflow = not fast
    # كاشف الذاكرة (0.10.0): افتراضي في التشغيل المباشر، ولا يكون في build إلا بـ --debug أو --debug-mem. والتقرير
    # عند النهاية (ما لم يُحرَّر) مع --debug-mem وحده
    for mode in ("--release", "--fast"):
        if mode in args and args & {"--debug", "--debug-mem"}:
            print(f"error: {mode} does not go with --debug or --debug-mem\nfor help:  {PROGRAM} --help", file=sys.stderr)
            sys.exit(EXIT_USAGE)
    mem_report = "--debug-mem" in args
    mem_value = (values.get("--debug-mem") or [None])[0]
    if mem_value not in (None, "fail"):
        print(f"error: --debug-mem takes nothing but fail (found '{mem_value}')\nfor help:  {PROGRAM} --help", file=sys.stderr)
        sys.exit(EXIT_USAGE)
    mem_fail = mem_value == "fail"
    debug_mem = mem_report or debug or (not building and "--release" not in args and not fast)
    allow_ffi = "--no-ffi" not in args
    allow_unsafe = "--no-unsafe" not in args
    allow_system = "--no-system" not in args
    no_default = "--no-default-allocator" in args
    as_json = "--json" in args
    strict = "--strict" in args
    warn_unproven = "--warn-unproven" in args
    strict_memory = "--strict-memory" in args

    if "--help" in args:
        print(HELP)
        sys.exit(EXIT_OK)

    if "--version" in args:
        info = version_info()
        # السطر النصي ثابت الصيغة: «meem س.ص.ع» ثم «+تجزئة» البناء إن عُرفت، و«.dirty» لشجرة معدَّلة
        print(json.dumps(info, ensure_ascii=False) if as_json else f"{info['name']} {info['build']}")
        sys.exit(EXIT_OK)

    if "--self-test" in args:
        sys.exit(self_test())

    if "--list-keywords" in args:
        info = describe_language()
        print(json.dumps(info, ensure_ascii=False, indent=2) if as_json else format_language_text(info))
        sys.exit(EXIT_OK)

    if "--list-types" in args:
        info = describe_types()
        print(json.dumps(info, ensure_ascii=False, indent=2) if as_json else format_types_text(info))
        sys.exit(EXIT_OK)

    if "--list-options" in args:
        info = describe_options()
        print(json.dumps(info, ensure_ascii=False, indent=2) if as_json else format_options_text(info))
        sys.exit(EXIT_OK)


    if "--list-modules" in args:
        # مجلد البحث: مجلد الملف المذكور (وهو الملف الرئيسي للمشروع)، أو المجلد الحالي
        base = os.path.dirname(os.path.abspath(positional[0])) if positional else os.getcwd()
        found = list_modules(base)
        if as_json:
            from .language import TOOLS_CONTRACT_VERSION
            print(json.dumps({"version": 1, "contract": TOOLS_CONTRACT_VERSION, "directory": base,
                              "modules": found}, ensure_ascii=False, indent=2))
        else:
            labels = {"standard": "standard", "local": "the file's directory", "project": "libraries/", "path": "MEEM_PATH"}
            for item in found:
                hidden = "  (shadowed by an earlier name)" if item["shadowed"] else ""
                print(f"  {item['name']:<16} {labels[item['origin']]:<12} {item['path']}{hidden}")
        sys.exit(EXIT_OK)

    if "--list-module" in args:
        if not positional:
            print("error: please name the module or the path to its file. For example: meem --list-module math --json", file=sys.stderr)
            sys.exit(EXIT_USAGE)
        try:
            info = describe_module(positional[0], os.getcwd())
        except CompilationFailed as e:
            if as_json:     # الخطأ بالصيغة المنظّمة نفسها، كي لا يحلل المحرر نصاً
                print(json.dumps(diagnostics_json(positional[0], e.errors, e.warnings), ensure_ascii=False))
            else:
                print(e, file=sys.stderr)
            sys.exit(EXIT_COMPILE_ERROR)
        if as_json:
            print(json.dumps(info, ensure_ascii=False, indent=2))
        else:
            print(f"module {info['module']} ({info['file']})")
            for c in info["constants"]:
                print(f"  const {c['name']} {c['type'] or ''}  {c['summary']}")
            for st in info["structs"]:
                print(f"  struct {st['name']}  {st['summary']}")
            for fn in info["functions"]:
                print(f"  func {fn['usage']} {fn['returns']}  {fn['summary']}")
        sys.exit(EXIT_OK)

    if "--check" in args and "--stdin" in args:
        name = positional[0] if positional else "<stdin>"
        # بايتات لا نص: مدخل ليس UTF-8 خطأ نظيف لا انهيار (decode_source)
        code_text = decode_source(sys.stdin.buffer.read(), name, as_json)
        sys.exit(check_source(code_text, name, as_json, strict, allow_ffi, overlays, allow_unsafe, no_default,
                                  allow_system, from_stdin=True, warn_unproven=warn_unproven,
                                  strict_memory=strict_memory))

    if not positional:
        print(USAGE, file=sys.stderr)
        sys.exit(EXIT_USAGE)

    source_file = positional[0]

    if not os.path.exists(source_file):
        print(f"error: the file {source_file} does not exist!", file=sys.stderr)
        sys.exit(EXIT_USAGE)

    code_text = read_source(source_file, as_json=as_json and ("--check" in args or building))

    if "--fix" in args:
        sys.exit(fix_file(source_file, code_text))

    if "--check" in args:
        sys.exit(check_source(code_text, source_file, as_json, strict, allow_ffi, overlays, allow_unsafe,
                                  no_default, allow_system, warn_unproven=warn_unproven,
                                  strict_memory=strict_memory))

    try:
        # 1 + 2. التحليل اللفظي والنحوي للملف وكل ما يستورده، وحلّ الأسماء بين الوحدات
        program = load_program(source_file, code_text, overlays, check_extension=True)

        # 3. التحليل الدلالي وفحص الأنواع (يجمع كل الأخطاء ثم يعرضها معاً)
        analyzer = SemanticAnalyzer(code_text)
        analyzer.allow_ffi = allow_ffi
        analyzer.allow_unsafe = allow_unsafe
        analyzer.no_default_flag = no_default
        analyzer.allow_system = allow_system
        analyzer.warn_unproven = warn_unproven
        analyzer.strict_memory = strict_memory
        # التشغيل يفحص الملف الرئيسي كاملاً والمستدعى فقط من الوحدات المستوردة؛ --check يفحص كل شيء
        analyzer.check_unused_in_imports = False
        errors, warnings = analyzer.analyze_program(program)
        warnings = dedupe_diagnostics(warnings)
        errors, warnings = promote_warnings(errors, warnings, strict)
        if errors:
            raise CompilationFailed(errors, warnings)
        if warnings and not (building and as_json):
            print(format_warnings(warnings), file=sys.stderr)
            sys.stderr.flush()

        if building:
            # 4 (بناء). ملف كائني ثم ربط في ملف تنفيذي مستقل
            built = build_program(program, code_text, source_file, values, args, check_overflow, debug_mem,
                                  line_buffered, mem_report, mem_fail)
            if as_json:
                imports, files = program.describe_imports()
                result = diagnostics_json(source_file, [], warnings, imports, files)
                result.update(version=BUILD_JSON_VERSION, build=built)
                print(json.dumps(result, ensure_ascii=False))
            sys.exit(EXIT_OK)

        # 4. توليد كود LLVM IR وتنفيذه
        codegen = CodeGenerator(code_text, check_overflow=check_overflow, debug_mem=debug_mem, mem_report=mem_report,
                                mem_fail=mem_fail)
        ir_path = None
        if emit_ir:
            ir_path, moved = ir_output_path(source_file, (values.get("--emit-ir") or [None])[0])
            if moved:
                print(f"note: the source directory is not written to; the IR file is in {ir_path}", file=sys.stderr)
        result_code = codegen.compile_and_run(program, emit_ir_path=ir_path, line_buffered=line_buffered,
                                              program_args=values.get(PROGRAM_ARGS, ()))
        sys.exit(result_code)

    except CompilationFailed as e:
        if building and as_json:
            result = diagnostics_json(source_file, e.errors, e.warnings)
            result.update(version=BUILD_JSON_VERSION, build=None)
            print(json.dumps(result, ensure_ascii=False))
            sys.exit(EXIT_COMPILE_ERROR)
        print(e, file=sys.stderr)
        sys.exit(EXIT_COMPILE_ERROR)
    except UsageError as e:
        print(f"error: {e}\nfor help:  {PROGRAM} --help", file=sys.stderr)
        sys.exit(EXIT_USAGE)
    except CompilerError as e:
        e.attach_source(code_text)
        if building and as_json and e.kind != PHASE_INTERNAL:
            result = diagnostics_json(source_file, [e], [])
            result.update(version=BUILD_JSON_VERSION, build=None)
            print(json.dumps(result, ensure_ascii=False))
            sys.exit(EXIT_COMPILE_ERROR)
        print(e, file=sys.stderr)
        if debug and e.__cause__ is not None:
            print("\n--- the original error in full ---", file=sys.stderr)
            traceback.print_exception(type(e.__cause__), e.__cause__, e.__cause__.__traceback__)
        sys.exit(EXIT_INTERNAL_ERROR if e.kind == PHASE_INTERNAL else EXIT_COMPILE_ERROR)
    except RecursionError:
        print(too_deep_error(code_text), file=sys.stderr)
        sys.exit(EXIT_COMPILE_ERROR)
    except SyntaxError as e:
        print(f"\n[format error] {e}", file=sys.stderr)
        if debug:
            traceback.print_exc()
        sys.exit(EXIT_COMPILE_ERROR)
    except Exception as e:
        print(f"\n[internal compiler error] {type(e).__name__}: {e}", file=sys.stderr)
        print("  hint: this is an unexpected error in the compiler itself; run the command with --debug to see the full details.", file=sys.stderr)
        if debug:
            traceback.print_exc()
        sys.exit(EXIT_INTERNAL_ERROR)

if __name__ == "__main__":
    run()