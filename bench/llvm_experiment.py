#!/usr/bin/env python3
# my_compiler/bench/llvm_experiment.py
"""
تجربة (docs/performance.md، القسم 10): الـ IR نفسه الذي يولّده المجمّع لبرامج الجدول، محسَّناً بطريقين:
  * ما يتيحه llvmlite داخل المجمّع: مسارات O1 و O2 و O3 (PassBuilder.getModulePassManager)، ومعالج الجهاز.
  * opt و llc الأصليان (الإصدار المثبَّت على الجهاز، يُطبع) على ملف IR الذي يكتبه --emit-ir.
لكل طريق: زمن الترجمة، زمن التشغيل (وسيط ثلاث جولات)، حجم الملف المبني، وعدّ التعليمات المنفَّذة (callgrind،
مع --count). لا يغيّر شيئاً في المجمّع.

    python bench/llvm_experiment.py [--only 2,3] [--count] [--json ملف]
"""
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
ROOT = os.path.dirname(REPO)
WORK = os.path.join(HERE, "build", "llvm")
PY = sys.executable
TOOLCHAIN = os.environ.get("MEEM_TOOLCHAIN") or os.path.join(REPO, "build", "toolchain")
PROGRAMS = [("1", "حلقة", "1_حلقة.م"), ("2", "فيبوناتشي", "2_فيبوناتشي.م"), ("3", "n-body", "3_اجسام.م"),
            ("4", "غربال", "4_غربال.م"), ("5", "نصوص", "5_نصوص.م"), ("6", "قاموس", "6_قاموس.م")]
LLVMLITE = [("اليوم (SROA)", "", []), ("llvmlite O1", "o1ir", []), ("llvmlite O2", "o2ir", []),
            ("llvmlite O3", "o3ir", []), ("llvmlite O2 + معالج الجهاز", "o2ir,native", [])]
NATIVE = [("opt/llc O1", "-O1", []), ("opt/llc O2", "-O2", []), ("opt/llc O3", "-O3", []),
          ("opt/llc O2 + معالج الجهاز", "-O2", ["-mcpu=native"])]


def tool(name):
    for candidate in (name, name + "-19", name + "-18"):
        if shutil.which(candidate):
            return shutil.which(candidate)
    return None


def env(variant=""):
    out = dict(os.environ, PYTHONPATH=ROOT, PYTHONIOENCODING="utf-8")
    if variant:
        out["MEEM_VARIANT"] = variant
    return out


def run_time(exe, rounds=3):
    walls = []
    for _ in range(rounds):
        started = time.perf_counter()
        proc = subprocess.run([exe], capture_output=True, stdin=subprocess.DEVNULL)
        walls.append(time.perf_counter() - started)
    return statistics.median(walls), proc.stdout.decode("utf-8")


def instructions(exe):
    out = os.path.join(WORK, "callgrind.out")
    proc = subprocess.run(["valgrind", "--tool=callgrind", f"--callgrind-out-file={out}", exe],
                          capture_output=True, stdin=subprocess.DEVNULL)
    found = re.search(r"Collected : (\d+)", proc.stderr.decode("utf-8", "replace"))
    return int(found.group(1)) if found else None


def link(obj, exe):
    mold = os.path.join(TOOLCHAIN, "mold", "mold")
    musl = os.path.join(TOOLCHAIN, "musl")
    subprocess.run([mold, "-static", "--gc-sections", "-s", "-o", exe, os.path.join(musl, "crt1.o"),
                    os.path.join(musl, "crti.o"), obj, os.path.join(musl, "libc.a"), os.path.join(musl, "crtn.o")],
                   check=True, env=dict(os.environ, LD_LIBRARY_PATH=os.path.join(TOOLCHAIN, "mold", "lib")))


def main():
    args = sys.argv[1:]
    only = args[args.index("--only") + 1].split(",") if "--only" in args else None
    count = "--count" in args
    os.makedirs(WORK, exist_ok=True)
    opt, llc = tool("opt"), tool("llc")
    version = subprocess.run([opt, "--version"], capture_output=True).stdout.decode() if opt else ""
    native_version = (re.search(r"LLVM version (\S+)", version) or [None, "غير متوفر"])[1]
    import llvmlite
    import llvmlite.binding as binding
    print(f"llvmlite {llvmlite.__version__} (LLVM {'.'.join(map(str, binding.llvm_version_info))})؛ "
          f"opt/llc الأصليان: LLVM {native_version}؛ معالج الجهاز: {binding.get_host_cpu_name()}؛ "
          f"حمل الجهاز {os.getloadavg()[0]:.2f}")
    results = {}
    for key, title, source in PROGRAMS:
        if only and key not in only:
            continue
        path = os.path.join(HERE, source)
        rows = results[title] = {}
        print(f"\n== {key}. {title}   (حمل الجهاز {os.getloadavg()[0]:.2f})", flush=True)
        reference = None
        for name, variant, options in LLVMLITE:
            exe = os.path.join(WORK, f"l{key}")
            started = time.perf_counter()
            subprocess.run([PY, os.path.join(HERE, "meem_variant.py"), "build", path, "-o", exe, *options],
                           check=True, env=env(variant), cwd=ROOT, capture_output=True)
            compile_seconds = time.perf_counter() - started
            wall, out = run_time(exe)
            reference = reference or out
            rows[name] = {"compile": compile_seconds, "run": wall, "size": os.path.getsize(exe),
                          "instructions": instructions(exe) if count else None, "same": out == reference}
        if opt and llc:
            ir_path = os.path.join(WORK, f"p{key}.ll")
            subprocess.run([PY, "-m", "my_compiler.main", "build", path, "-o", os.path.join(WORK, "unused"),
                            f"--emit-ir={ir_path}"], check=True, env=env(), cwd=ROOT, capture_output=True)
            for name, level, cpu in NATIVE:
                bc, obj, exe = (os.path.join(WORK, f"n{key}.{ext}") for ext in ("bc", "o", "exe"))
                started = time.perf_counter()
                subprocess.run([opt, level, *cpu, ir_path, "-o", bc], check=True, capture_output=True)
                subprocess.run([llc, "-O2", *cpu, "-relocation-model=pic", "-filetype=obj", bc, "-o", obj], check=True,
                               capture_output=True)
                compile_seconds = time.perf_counter() - started
                link(obj, exe)
                wall, out = run_time(exe)
                rows[name] = {"compile": compile_seconds, "run": wall, "size": os.path.getsize(exe),
                              "instructions": instructions(exe) if count else None, "same": out == reference}
        for name, r in rows.items():
            counted = f"  تعليمات {r['instructions'] / 1e9:6.2f} مليار" if r["instructions"] else ""
            print(f"  {name:<28} تشغيل {r['run']:6.3f} ث  ترجمة {r['compile']:5.2f} ث  حجم {r['size'] // 1024:4d} ك.ب"
                  f"{counted}{'' if r['same'] else '  المخرج يختلف!'}", flush=True)
    if "--json" in args:
        with open(args[args.index("--json") + 1], "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
