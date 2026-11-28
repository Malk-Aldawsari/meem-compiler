# my_compiler/bench/compare.py
"""
مقارنة إصدارين على برامج bench/ نفسها: لكلٍّ مبني (meem build) ومباشر، الزمن (وسيط الحائط) وأقصى ذاكرة؛ والمخرجات
يجب أن تتطابق. الإصدار الأول حزمة (أمر meem جاهز)، والثاني مجمّع هذه الشجرة.

    python bench/compare.py --old /مسار/meem-0.7.0/meem [--new /مسار/meem] [--old-src مجلد]
                            [--new-src مجلد] [--rounds 3] [--only 1,2] [--json ملف]
--new: أمر المجمّع «الجديد»؛ بلا هذا الخيار هو مجمّع هذه الشجرة. بحزمتين يُقارن إصدارٌ بإصدار
    (0.15 بـ0.16 مثلاً) بلا أن تدخل الشجرة في القياس.
--old-src: مصادر bench/ للإصدار القديم حين تغيّرت اللغة بينهما (0.12.0: عدد ← عدد64)، مثل ما يخرجه
    git archive v0.11.0 bench | tar -x -C مجلد --strip-components=1
"""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run as bench          # noqa: E402

PY = sys.executable


def resolve(folder, source):
    """
    مسار البرنامج في مجلد مصادر. بالاسم نفسه إن وُجد، وإلا بالرقم الذي يبدأ به الاسم: أسماء
    bench تغيّرت مع اللغة (0.18.1: «1_حلقة.م» ← «1_loop.me»)، والرقم هو ما يثبت. حين يبدأ
    بالرقم أكثر من ملف (3_اجسام.م و3_اجسام_سي.م) يُختار أقلّها مقاطع: الأصل لا المتغيّر.
    """
    path = os.path.join(folder, source)
    if os.path.exists(path):
        return path
    prefix = source.split("_", 1)[0] + "_"
    found = sorted((len(name.split("_")), name) for name in os.listdir(folder)
                   if name.startswith(prefix) and os.path.splitext(name)[1] in (".م", ".meem", ".me"))
    return os.path.join(folder, found[0][1]) if found else path


def main():
    args = sys.argv[1:]
    old = args[args.index("--old") + 1]
    new = args[args.index("--new") + 1] if "--new" in args else None
    rounds = int(args[args.index("--rounds") + 1]) if "--rounds" in args else 3
    only = args[args.index("--only") + 1].split(",") if "--only" in args else None
    old_src = os.path.abspath(args[args.index("--old-src") + 1]) if "--old-src" in args else bench.HERE
    new_src = os.path.abspath(args[args.index("--new-src") + 1]) if "--new-src" in args else bench.HERE
    os.makedirs(bench.WORK, exist_ok=True)
    compilers = {"old": [old], "new": [new] if new else [PY, "-m", "my_compiler.main"]}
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
            path = resolve(old_src if name == "old" else new_src, source)
            proc = subprocess.run(command + ["build", path, "-o", exe], capture_output=True,
                                  cwd=bench.ROOT, env=bench.meem_env())
            if proc.returncode != 0:
                row[name] = {"error": proc.stderr.decode("utf-8", "replace")[-300:]}
                print(f"  {name}: تعذّر البناء: {row[name]['error'][-160:]}")
                continue
            built = bench.measure([exe], rounds)
            direct = bench.measure(command + [path], rounds, env=bench.meem_env())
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
