# my_compiler/bench/compare.py
"""
مقارنة إصدارين على برامج bench/ نفسها: لكلٍّ مبني (meem build) ومباشر، الزمن (وسيط الحائط) وأقصى ذاكرة؛ والمخرجات
يجب أن تتطابق. الإصدار الأول حزمة (أمر meem جاهز)، والثاني مجمّع هذه الشجرة.

    python bench/compare.py --old /مسار/meem-0.7.0/meem [--rounds 3] [--only 1,2] [--json ملف]
"""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run as bench          # noqa: E402

PY = sys.executable


def main():
    args = sys.argv[1:]
    old = args[args.index("--old") + 1]
    rounds = int(args[args.index("--rounds") + 1]) if "--rounds" in args else 3
    only = args[args.index("--only") + 1].split(",") if "--only" in args else None
    os.makedirs(bench.WORK, exist_ok=True)
    compilers = {"old": [old], "new": [PY, "-m", "my_compiler.main"]}
    version = {k: subprocess.run(c + ["--version"], capture_output=True, cwd=bench.ROOT, env=bench.meem_env())
               .stdout.decode().strip() for k, c in compilers.items()}
    print(f"القديم: {version['old']}   الجديد: {version['new']}")
    results = {"versions": version, "rows": {}}
    for key, title, source, _c_style, _native in bench.BENCHMARKS:
        if only and key not in only:
            continue
        row = results["rows"][key] = {"title": title}
        print(f"\n== {key}. {title}   (حمل الجهاز {os.getloadavg()[0]:.2f})", flush=True)
        outputs = []
        for name, command in compilers.items():
            exe = os.path.join(bench.WORK, f"c{key}_{name}")
            proc = subprocess.run(command + ["build", os.path.join(bench.HERE, source), "-o", exe], capture_output=True,
                                  cwd=bench.ROOT, env=bench.meem_env())
            if proc.returncode != 0:
                row[name] = {"error": proc.stderr.decode("utf-8", "replace")[-300:]}
                print(f"  {name}: تعذّر البناء: {row[name]['error'][-160:]}")
                continue
            built = bench.measure([exe], rounds)
            direct = bench.measure(command + [os.path.join(bench.HERE, source)], rounds, env=bench.meem_env())
            outputs += [built.pop("out"), direct.pop("out")]
            row[name] = {"مبني": built, "مباشر": direct}
            print(f"  {name:<4} مبني {built['wall']:7.3f} ث ±{built['stdev']:.3f} ذاكرة {built['peak_mb']} م.ب   "
                  f"مباشر {direct['wall']:7.3f} ث ذاكرة {direct['peak_mb']} م.ب", flush=True)
        row["outputs_match"] = len(set(outputs)) <= 1
        print(f"  المخرجات متطابقة: {row['outputs_match']}")
    if "--json" in args:
        with open(args[args.index("--json") + 1], "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
