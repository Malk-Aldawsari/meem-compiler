#!/usr/bin/env python3
# my_compiler/bench/run.py
"""
قياس الأداء (docs/performance.md): يبني كل برنامج معياري بميم وبنظيرَيه بـ C و Rust، ويشغّل كلاً منها جولات،
ويطبع الوسيط والانحراف المعياري لزمن الحائط وزمن المعالج، ويتحقق أن المخرجات متطابقة.

    python bench/run.py [--rounds 3] [--only 3] [--quick] [--json ملف]

الأعمدة:
  مبني          meem build (ساكن، musl)؛ و«-O» بالخيار -O
  حركي          meem build --dynamic (glibc النظام)
  مباشر         meem برنامج.م (فيه زمن الترجمة)
  بأسلوب C      نسخة البرنامج بمصفوفات ثابتة، مبنيةً (حيث وُجدت)
  C / Rust      gcc -O2  و  rustc -O
والتجارب (bench/meem_variant.py، للقياس فقط): o2ir، o2ir+native، بلا فحوص، بلا عدّ.
يلزم: gcc و rustc (ما غاب منهما يُكتب «غير متوفر»). مجلد العمل bench/build/ (يُنشأ ويُترك).
"""
import json
import os
import shutil
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
ROOT = os.path.dirname(REPO)
WORK = os.path.join(HERE, "build")
PY = sys.executable

BENCHMARKS = [
    ("1", "حلقة عددية (300 مليون دورة)", "1_حلقة.م", None, "1_loop"),
    ("2", "فيبوناتشي العودية (ن=40)", "2_فيبوناتشي.م", None, "2_fib"),
    ("3", "n-body (5 أجسام، مليونا خطوة)", "3_اجسام.م", "3_اجسام_سي.م", "3_nbody"),
    ("4", "غربال حتى 20 مليوناً", "4_غربال.م", None, "4_sieve"),
    ("5", "بناء نص والبحث فيه", "5_نصوص.م", None, "5_strings"),
    ("6", "قاموس: مليون مفتاح", "6_قاموس.م", None, "6_dict"),
    ("7", "قيم مُدارة كثيرة الحركة", "7_مدار.م", None, None),
]
VARIANTS = [("بلا فحوص", "nobounds", ["--wrap-overflow"]), ("بلا فحوص -O", "nobounds", ["--wrap-overflow", "-O"]),
            ("بلا عدّ", "norc", [])]


def meem_env(variant=None):
    env = dict(os.environ, PYTHONPATH=ROOT, PYTHONIOENCODING="utf-8")
    if variant:
        env["MEEM_VARIANT"] = variant
    return env


def build_meem(source, output, options=(), variant=None):
    command = [PY, os.path.join(HERE, "meem_variant.py")] if variant else [PY, "-m", "my_compiler.main"]
    started = time.perf_counter()
    proc = subprocess.run(command + ["build", os.path.join(HERE, source), "-o", output, *options],
                          capture_output=True, env=meem_env(variant), cwd=ROOT)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace")[-400:])
    return time.perf_counter() - started


LOADS = []


def measure(command, rounds, env=None):
    """يشغّل الأمر rounds مرة: (وسيط الحائط، انحرافه، وسيط المعالج، المخرج، أقصى ذاكرة م.ب)."""
    walls, cpus, output, peak = [], [], None, 0
    for _ in range(rounds):
        LOADS.append(os.getloadavg()[0])            # حمل الجهاز قبل كل جولة
        started = time.perf_counter()
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                                env=env, cwd=ROOT)
        out, err = proc.stdout.read(), proc.stderr.read()
        _pid, status, usage = os.wait4(proc.pid, 0)              # استهلاك هذه العملية وحدها
        proc.returncode = os.waitstatus_to_exitcode(status)
        walls.append(time.perf_counter() - started)
        cpus.append(usage.ru_utime + usage.ru_stime)
        peak = max(peak, usage.ru_maxrss // 1024)
        if proc.returncode != 0:
            raise RuntimeError(f"{command}: رمز {proc.returncode}: {err.decode('utf-8', 'replace')[-300:]}")
        output = out.decode("utf-8")
    spread = statistics.pstdev(walls) if len(walls) > 1 else 0.0
    return {"wall": statistics.median(walls), "stdev": spread, "cpu": statistics.median(cpus), "out": output,
            "peak_mb": peak, "size": os.path.getsize(command[0]) if os.path.isfile(command[0]) else None}


def main():
    args = sys.argv[1:]
    rounds = int(args[args.index("--rounds") + 1]) if "--rounds" in args else 3
    only = args[args.index("--only") + 1].split(",") if "--only" in args else None
    quick = "--quick" in args
    os.makedirs(WORK, exist_ok=True)
    gcc, rustc = shutil.which("gcc"), shutil.which("rustc")
    results = {}
    for key, title, source, c_style, native in BENCHMARKS:
        if only and key not in only:
            continue
        row = results[key] = {"title": title, "runs": {}}
        runs = row["runs"]
        exe = lambda name: os.path.join(WORK, f"b{key}_{name}")
        print(f"\n== {key}. {title}   (حمل الجهاز الآن {os.getloadavg()[0]:.2f})", flush=True)
        LOADS.clear()

        row["build_seconds"] = build_meem(source, exe("meem"))
        runs["مبني"] = measure([exe("meem")], rounds)
        build_meem(source, exe("dyn"), ["--dynamic"])
        runs["حركي"] = measure([exe("dyn")], rounds)
        runs["مباشر"] = measure([PY, "-m", "my_compiler.main", os.path.join(HERE, source)], rounds, env=meem_env())
        build_meem(source, exe("opt"), ["-O"])
        runs["مبني -O"] = measure([exe("opt")], rounds)
        build_meem(source, exe("optdyn"), ["-O", "--dynamic"])
        runs["حركي -O"] = measure([exe("optdyn")], rounds)
        if c_style:
            build_meem(c_style, exe("cstyle"))
            runs["بأسلوب C"] = measure([exe("cstyle")], rounds)
            build_meem(c_style, exe("cstyleopt"), ["-O"])
            runs["بأسلوب C -O"] = measure([exe("cstyleopt")], rounds)
        if native and gcc:
            subprocess.run([gcc, "-O2", os.path.join(HERE, native + ".c"), "-o", exe("c"), "-lm"], check=True)
            runs["C"] = measure([exe("c")], rounds)
        if native and rustc:
            subprocess.run([rustc, "-O", os.path.join(HERE, native + ".rs"), "-o", exe("rust")], check=True,
                           capture_output=True)
            runs["Rust"] = measure([exe("rust")], rounds)
        if not quick:
            for name, variant, options in VARIANTS:
                try:
                    build_meem(source, exe("v"), options, variant)
                    runs[name] = measure([exe("v")], rounds)
                except RuntimeError as e:
                    runs[name] = {"error": str(e)[-200:]}
            try:
                build_meem(source, exe("count"), [], "countrc")
                proc = subprocess.run([exe("count")], capture_output=True, cwd=ROOT)
                row["rc_ops"] = proc.stderr.decode("utf-8").strip().splitlines()[-1]
            except (RuntimeError, IndexError) as e:
                row["rc_ops"] = f"تعذّر: {e}"

        reference = runs["مبني"]["out"]
        row["outputs_match"] = all(r.get("out", reference) == reference for r in runs.values())
        base = runs.get("C", runs["مبني"])["wall"]
        for name, r in runs.items():
            if "error" in r:
                print(f"  {name:<18} تعذّر: {r['error'][:80]}")
                continue
            print(f"  {name:<18} {r['wall']:7.3f} ث  ±{r['stdev']:.3f}  معالج {r['cpu']:7.3f}  ×{r['wall'] / base:5.2f}"
                  f"  ذاكرة {r['peak_mb']} م.ب", flush=True)
        print(f"  المخرجات متطابقة: {row['outputs_match']}" + (f"   {row.get('rc_ops', '')}"))
        row["load"] = [min(LOADS), max(LOADS)] if LOADS else None
        print(f"  حمل الجهاز قبل الجولات: من {min(LOADS):.2f} إلى {max(LOADS):.2f}")
    if "--json" in args:
        for row in results.values():
            for r in row["runs"].values():
                r.pop("out", None)
        with open(args[args.index("--json") + 1], "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
