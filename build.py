# my_compiler/build.py
"""
meem build: ربط الملف الكائني الذي يولّده المجمّع في ملف تنفيذي مستقل (انظر docs/build.md).

الملف الكائني فيه البرنامج كله ونقطة بدئه (CodeGenerator.emit_startup)؛ لا مكتبة تشغيل للغة. الرابط يضيف مكتبة C
وحدها. سلسلة الربط، بالترتيب:
  1. ما يحدده متغير البيئة MEEM_CC: مسار مجمّع C يُستعمل رابطاً (cc، clang، أو zig).
  2. سلسلة الأدوات المضمَّنة (مجلد toolchain بجوار ملفات المجمّع، أو ما يشير إليه MEEM_TOOLCHAIN): الرابط mold
     ومكتبة musl الساكنة. لا تحتاج شيئاً مثبَّتاً على الجهاز.
  3. مجمّع C للنظام (cc ثم gcc ثم clang).

الربط الساكن (الافتراضي مع السلسلة المضمَّنة حين لا يطلب البرنامج مكتبة C غير libc و libm): ملف واحد بلا أي اعتماد،
بمكتبة musl، لا يعتمد على مكتبة C للنظام. الربط الحركي (--dynamic، وهو ما يلزم لبرنامج يستعمل عبر «خارجي» مكتبة C
أخرى): الملف يعتمد عند التشغيل على مكتبة C للنظام (glibc) وعلى تلك المكتبة. السلسلة المضمَّنة تربطه بمكتبات
النظام المشتركة مباشرة (libc.so.6 ...) ونقطة بدء يولّدها المجمّع، فلا تلزم ملفات تطوير (libc6-dev) ولا gcc.
"""

import os
import shutil
import subprocess
import sys

from .diagnostics import CompilerError, PHASE_CODEGEN
from .modules import resource_dir

CC_ENV = "MEEM_CC"
TOOLCHAIN_ENV = "MEEM_TOOLCHAIN"
DYNAMIC_LOADER = "/lib64/ld-linux-x86-64.so.2"
SYSTEM_LIBRARY_DIRS = ("/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu", "/lib64", "/usr/lib64", "/usr/lib", "/lib",
                       "/usr/local/lib")
# مكتبتان هما من مكتبة C نفسها: لا تفرضان الربط الحركي
C_RUNTIME_LIBRARIES = ("c", "m")
STATIC_TARGET = "x86_64-linux-musl"
DYNAMIC_TARGET = "x86_64-linux-gnu"
# الأهداف المقبولة لـ --target وثلاثية LLVM لكل منها (None: هذا الجهاز)
TARGETS = {
    "x86_64-linux-musl": "x86_64-unknown-linux-musl",
    "x86_64-linux-gnu": "x86_64-unknown-linux-gnu",
}


class BuildError(CompilerError):
    """فشل في الربط أو في إيجاد الرابط: خطأ ترجمة (رمز الخروج 2) بلا موضع في المصدر."""

    def __init__(self, message, hint=None):
        super().__init__(message, kind=PHASE_CODEGEN, hint=hint)


def bundled_toolchain():
    """مجلد سلسلة الأدوات المضمَّنة (فيه mold/mold و musl/libc.a)، أو None."""
    candidates = [os.environ.get(TOOLCHAIN_ENV), os.path.join(resource_dir(), "toolchain"),
                  os.path.join(resource_dir(), "build", "toolchain")]
    for folder in candidates:
        if folder and os.path.isfile(os.path.join(folder, "mold", "mold")) \
                and os.path.isfile(os.path.join(folder, "musl", "libc.a")):
            return folder
    return None


def find_linker():
    """(النوع، المسار): النوع "mold" (السلسلة المضمَّنة؛ المسار مجلدها) أو "zig" أو "cc". يرفع BuildError إن لم يوجد."""
    explicit = os.environ.get(CC_ENV)
    if explicit:
        path = shutil.which(explicit) or (explicit if os.path.isfile(explicit) else None)
        if path is None:
            raise BuildError(f"the variable {CC_ENV} points at '{explicit}' and it does not exist")
        return ("zig" if os.path.basename(path).startswith("zig") else "cc"), path
    toolchain = bundled_toolchain()
    if toolchain:
        return "mold", toolchain
    for name in ("cc", "gcc", "clang"):
        path = shutil.which(name)
        if path:
            return "cc", path
    raise BuildError(
        "no linker to build the executable: no bundled toolchain, and no C compiler (cc) on this machine",
        hint=f"use the full Meem bundle (it has the linker), or install a C compiler, or name one with the variable {CC_ENV}.",
    )


def needs_dynamic(libraries):
    """هل يطلب البرنامج مكتبة C خارج libc و libm (فيلزم الربط الحركي بالنظام)؟"""
    return any(library not in C_RUNTIME_LIBRARIES for library in libraries)


def plan(libraries, static=None, target=None):
    """
    قرار الربط قبل توليد الملف الكائني: {"kind", "linker", "static", "own_start", "target"}.
    own_start: الملف الكائني يحمل نقطة البدء _start نفسها (ربط حركي بالسلسلة المضمَّنة: لا ملفات بدء من النظام).
    """
    kind, linker = find_linker()
    dynamic_needed = needs_dynamic(libraries)
    if static is None:
        static = kind in ("mold", "zig") and not dynamic_needed
    if static and dynamic_needed:
        outside = ", ".join(name for name in libraries if name not in C_RUNTIME_LIBRARIES)
        raise BuildError(
            f"the program uses a C library outside the standard C library ({outside}), so it is not linked statically",
            hint="drop --static: the file links dynamically against the system's libraries and needs them at run time.",
        )
    if target and kind == "cc":
        raise BuildError(f"--target needs the bundled toolchain; the linker available here is the system's C compiler ({linker})")
    if target == "x86_64-linux-musl" and not static:
        raise BuildError("the target x86_64-linux-musl links statically only", hint="drop --dynamic, or pick x86_64-linux-gnu.")
    if target == "x86_64-linux-gnu" and static and kind == "mold":
        raise BuildError("the target x86_64-linux-gnu links dynamically with the bundled toolchain (a static link uses musl)",
                         hint="for a static file drop --target, or write --target x86_64-linux-musl.")
    return {"kind": kind, "linker": linker, "static": bool(static), "own_start": kind == "mold" and not static,
            "target": target or (STATIC_TARGET if static and kind != "cc" else (DYNAMIC_TARGET if kind != "cc" else None))}


def shared_library_name(name):
    """اسم ملف المكتبة المشتركة في النظام (libz.so.1) لاسم «خارجي» (z)، أو None."""
    if os.sep in name or ".so" in name:
        return name
    try:
        import ctypes.util
        return ctypes.util.find_library(name)
    except Exception:
        return None


def link_command(chosen, object_path, output, libraries, link_args):
    kind, linker, static = chosen["kind"], chosen["linker"], chosen["static"]
    outside = [name for name in libraries if name not in C_RUNTIME_LIBRARIES]
    if kind == "mold":
        mold = os.path.join(linker, "mold", "mold")
        if static:
            musl = os.path.join(linker, "musl")
            return [mold, "-static", "--gc-sections", "-s", "-o", output, os.path.join(musl, "crt1.o"),
                    os.path.join(musl, "crti.o"), object_path, os.path.join(musl, "libc.a"),
                    os.path.join(musl, "crtn.o")] + list(link_args)
        command = [mold, "-s", "-o", output, "--dynamic-linker", DYNAMIC_LOADER, object_path]
        command += [f"-L{folder}" for folder in SYSTEM_LIBRARY_DIRS if os.path.isdir(folder)]
        system = ["libc.so.6", "libm.so.6"]
        if any(os.path.exists(os.path.join(folder, "libpthread.so.0")) for folder in SYSTEM_LIBRARY_DIRS):
            system.append("libpthread.so.0")
        command += [f"-l:{name}" for name in system]
        for name in outside:
            found = shared_library_name(name)
            command.append(found if found and os.sep in found else (f"-l:{found}" if found else f"-l{name}"))
        return command + list(link_args)
    extra = [name if (os.sep in name or ".so" in name) else f"-l{name}" for name in outside]
    if kind == "zig":
        command = [linker, "cc", "-target", chosen["target"], object_path, "-o", output]
    else:
        command = [linker, object_path, "-o", output]
    if static:
        command.append("-static")
    return command + ["-lm", "-lpthread"] + extra + list(link_args)


def link(chosen, object_path, output, libraries, link_args=()):
    """يربط الملف الكائني بحسب القرار chosen (من plan). يرجع الأمر الذي نُفّذ."""
    command = link_command(chosen, object_path, output, libraries, link_args)
    env = dict(os.environ)
    if chosen["kind"] == "mold":
        # مكتبات يحتاجها الرابط نفسه (libatomic) بجواره
        own = os.path.join(chosen["linker"], "mold", "lib")
        env["LD_LIBRARY_PATH"] = os.pathsep.join(filter(None, [own, env.get("LD_LIBRARY_PATH")]))
    elif chosen["kind"] == "zig":
        cache = os.environ.get("MEEM_CACHE_DIR") or os.path.join(_cache_root(), "meem-zig-cache")
        env.setdefault("ZIG_GLOBAL_CACHE_DIR", cache)
        env.setdefault("ZIG_LOCAL_CACHE_DIR", cache)
    try:
        proc = subprocess.run(command, capture_output=True, env=env, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise BuildError(f"the linker could not be run '{command[0]}': {e}")
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).decode("utf-8", "replace").strip().splitlines()
        shown = " | ".join(line.strip() for line in detail[-6:] if line.strip())
        raise BuildError(
            f"linking failed ({os.path.basename(command[0])}): {shown}",
            hint="an undefined symbol: an \"extern\" function that is not in the C library being linked against (musl in a static link); try --dynamic. A missing library: install it on the system, or pass its directory with --link-arg -L<directory>.",
        )
    if os.name != "nt":
        os.chmod(output, os.stat(output).st_mode | 0o111)
    return command


# نقطة البدء للربط الحركي بلا ملفات بدء من النظام (x86-64، واجهة System V): ما يفعله crt1.o في glibc
OWN_START_ASM = """
.text
.globl _start
.type _start,@function
_start:
    xorl %ebp, %ebp
    movq %rdx, %r9
    popq %rsi
    movq %rsp, %rdx
    andq $-16, %rsp
    pushq %rax
    pushq %rsp
    xorl %r8d, %r8d
    xorl %ecx, %ecx
    leaq main(%rip), %rdi
    call *__libc_start_main@GOTPCREL(%rip)
    hlt
.size _start, .-_start
.section .note.GNU-stack,"",@progbits
"""


def _cache_root():
    base = os.environ.get("XDG_CACHE_HOME")
    if base and os.path.isdir(base):
        return base
    home = os.path.expanduser("~")
    if home and home != "~" and os.path.isdir(home) and os.access(home, os.W_OK):
        return os.path.join(home, ".cache")
    import tempfile
    return tempfile.gettempdir()


def llvm_triple(target):
    """ثلاثية LLVM لهدف --target، أو None لهذا الجهاز."""
    if target is None:
        return None
    if target not in TARGETS:
        raise BuildError(f"an unknown target for --target: {target}", hint="the targets: " + ", ".join(sorted(TARGETS)))
    return TARGETS[target]
