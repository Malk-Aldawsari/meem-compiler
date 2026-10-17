# my_compiler/playground/divergence.py
"""
اختبار التباين للملعب (docs/playground.md): كل برنامج مرجعي يدخل في مجموعة الملعب (ملف واحد، بلا وسائط، لا يستورد إلا
الوحدات المسموحة) يُشغَّل ثلاث مرات بالحزمة نفسها:
  أ. في صندوق الملعب (sandbox.run)،
  ب. على الجهاز مباشرة بخيارات الملعب نفسها (--no-unsafe --no-ffi --debug-mem)،
  ج. على الجهاز مباشرة بلا خيارات (المجمّع كما يشغّله المستخدم).
ويقارن (رمز الخروج، stdout، stderr) بين أ وب (أثر العزل والحدود وحده)، و(رمز الخروج، stdout) بين ب وج (أثر الخيارات).

الاستعمال:  python3 -m my_compiler.playground.divergence [ملف_تقرير.json]
"""

import json
import os
import subprocess
import sys
import tempfile

from . import sandbox

PROGRAMS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "programs")
MEEM = os.path.join(sandbox.BUNDLE, "meem")
MULTI_FILE_DIRS = ("متعدد", "وحدات")


def candidates():
    for root, dirs, files in os.walk(PROGRAMS):
        dirs.sort()
        rel = os.path.relpath(root, PROGRAMS)
        if rel.split(os.sep)[0] in MULTI_FILE_DIRS:
            continue
        for name in sorted(files):
            if not name.endswith(".م"):
                continue
            path = os.path.join(root, name)
            stem = path[:-2]
            if os.path.exists(stem + ".args"):
                continue
            yield path, (stem + ".in") if os.path.exists(stem + ".in") else None


def host(source, stdin, flags):
    with tempfile.TemporaryDirectory(prefix="meem-pg-host-") as tmp:
        path = os.path.join(tmp, "برنامج.م")
        with open(path, "w", encoding="utf-8") as f:
            f.write(source)
        env = {"LC_ALL": "C.UTF-8", "HOME": tmp, "PATH": "/usr/bin:/bin"}
        proc = subprocess.run([MEEM, path, *flags], input=stdin.encode("utf-8"), capture_output=True, cwd=tmp,
                              env=env, timeout=60)
        fix = lambda b: b.decode("utf-8", "replace").replace(path, "/src/برنامج.م")
        return proc.returncode, fix(proc.stdout), fix(proc.stderr)


def policy_reason(source):
    with tempfile.TemporaryDirectory(prefix="meem-pg-check-") as tmp:
        path = os.path.join(tmp, "برنامج.م")
        with open(path, "w", encoding="utf-8") as f:
            f.write(source)
        proc = subprocess.run([MEEM, "--check", "--json", path, *sandbox.FLAGS], capture_output=True, timeout=60)
        return sandbox.check_policy(json.loads(proc.stdout.decode("utf-8")))


def main(argv):
    report = {"compared": [], "excluded": [], "isolation_mismatch": [], "flags_mismatch": [], "limited": []}
    for path, stdin_path in candidates():
        rel = os.path.relpath(path, PROGRAMS)
        try:
            with open(path, encoding="utf-8") as f:
                source = f.read()
        except UnicodeDecodeError:
            report["excluded"].append({"program": rel, "reason": "مصدر ليس UTF-8 (الملعب يأخذ نصاً من مربع)"})
            continue
        stdin = ""
        if stdin_path:
            try:
                with open(stdin_path, encoding="utf-8") as f:
                    stdin = f.read()
            except UnicodeDecodeError:
                report["excluded"].append({"program": rel, "reason": "مدخل ليس UTF-8 (الملعب يأخذ نصاً من مربع)"})
                continue
        reason = policy_reason(source)
        if reason:
            report["excluded"].append({"program": rel, "reason": reason})
            continue
        boxed = sandbox.run(source, stdin)
        flagged = host(source, stdin, sandbox.FLAGS)
        plain = host(source, stdin, ())
        entry = {"program": rel, "status": boxed.status, "box": [boxed.exit_code, boxed.stdout, boxed.stderr],
                 "host_flags": list(flagged), "host_plain": [plain[0], plain[1]]}
        report["compared"].append(rel)
        if boxed.status != "ran":
            report["limited"].append(entry)
        elif [boxed.exit_code, boxed.stdout, boxed.stderr] != list(flagged):
            report["isolation_mismatch"].append(entry)
        if list(flagged[:2]) != [plain[0], plain[1]]:
            report["flags_mismatch"].append(entry)
        print(f"{rel}: {boxed.status} {boxed.exit_code}", flush=True)
    n = len(report["compared"])
    same = n - len(report["isolation_mismatch"]) - len(report["limited"])
    report["summary"] = {
        "compared": n, "excluded": len(report["excluded"]),
        "isolation_match": same, "isolation_mismatch": len(report["isolation_mismatch"]),
        "limited": len(report["limited"]), "flags_mismatch": len(report["flags_mismatch"]),
        "isolation_match_ratio": round(same / n, 4) if n else None,
    }
    print(json.dumps(report["summary"], ensure_ascii=False))
    if len(argv) > 1:
        with open(argv[1], "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(sys.argv)
