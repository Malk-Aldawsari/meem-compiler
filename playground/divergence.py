# my_compiler/playground/divergence.py
"""
اختبار التباين للملعب **عبر الخدمة نفسها** (docs/playground.md): كل برنامج مرجعي آمن للملعب (ملف واحد، بلا وسائط ولا
مدخل) يُرسَل إلى POST /run كما ترسله الصفحة، ويُقارن (رمز الخروج، stdout، stderr) بتشغيله على المضيف بالحزمة نفسها التي
في الصورة وبخيارات الملعب نفسها. ومعه أثر الخيارات: التشغيل على المضيف بلا خيارات.

    MEEM_PG_HOST_MEEM=build/playground/rootfs/meem/meem python3 -m my_compiler.playground.divergence [تقرير.json]
"""

import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading

from . import sandbox, server

PACKAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROGRAMS = os.path.join(PACKAGE, "tests", "programs")
MEEM = os.environ.get("MEEM_PG_HOST_MEEM") or os.path.join(PACKAGE, "build", "playground", "rootfs", "meem", "meem")
MULTI_FILE_DIRS = ("متعدد", "وحدات")


def candidates():
    for root, dirs, files in os.walk(PROGRAMS):
        dirs.sort()
        if os.path.relpath(root, PROGRAMS).split(os.sep)[0] in MULTI_FILE_DIRS:
            continue
        for name in sorted(files):
            if name.endswith(".meem"):
                yield os.path.join(root, name)


def host(source, flags):
    with tempfile.TemporaryDirectory(prefix="meem-pg-host-") as tmp:
        path = os.path.join(tmp, "program.meem")
        with open(path, "w", encoding="utf-8") as f:
            f.write(source)
        proc = subprocess.run([MEEM, path, *flags], stdin=subprocess.DEVNULL, capture_output=True, cwd=tmp,
                              env={"LC_ALL": "C.UTF-8", "HOME": tmp, "PATH": "/usr/bin:/bin"}, timeout=60)
        fix = lambda b: b.decode("utf-8", "replace").replace(path, "/src/program.meem")
        return proc.returncode, fix(proc.stdout), fix(proc.stderr)


def post(port, code):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    conn.request("POST", "/run", json.dumps({"code": code}),
                 {"Content-Type": "application/json", "Origin": "https://meemlang.org"})
    resp = conn.getresponse()
    body = json.loads(resp.read())
    conn.close()
    return resp.status, body


def main(argv):
    settings = server.Settings()
    settings.port, settings.burst, settings.per_minute, settings.concurrency = 0, 1e9, 1e9, 1
    log = open(os.devnull, "w")
    srv = server.make_server(settings, log)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    report = {"compared": [], "excluded": [], "mismatch": [], "limited": [], "flags_effect": []}
    try:
        for path in candidates():
            rel = os.path.relpath(path, PROGRAMS)
            stem = path[:-2]
            if os.path.exists(stem + ".args"):
                report["excluded"].append({"program": rel, "reason": "يأخذ وسائط والملعب بلا وسائط"})
                continue
            if os.path.exists(stem + ".in"):
                report["excluded"].append({"program": rel, "reason": "يقرأ مدخلاً والملعب بلا مدخل"})
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    source = f.read()
            except UnicodeDecodeError:
                report["excluded"].append({"program": rel, "reason": "مصدر ليس UTF-8"})
                continue
            status, body = post(port, source)
            flagged = host(source, sandbox.FLAGS)
            plain = host(source, ())
            entry = {"program": rel, "http": status, "status": body.get("status"),
                     "service": [body.get("exit_code"), body.get("stdout"), body.get("stderr")],
                     "host_flags": list(flagged), "host_plain": [plain[0], plain[1]]}
            report["compared"].append(rel)
            if status != 200 or body.get("status") != "ran":
                report["limited"].append(entry)
            elif entry["service"] != list(flagged):
                report["mismatch"].append(entry)
            if list(flagged[:2]) != [plain[0], plain[1]]:
                report["flags_effect"].append(rel)
            print(f"{rel}: {status} {body.get('status')} {body.get('exit_code')}", flush=True)
    finally:
        srv.shutdown()
        srv.server_close()
        log.close()
    n = len(report["compared"])
    limited = {e["program"] for e in report["limited"]}
    report["summary"] = {"compared": n, "excluded": len(report["excluded"]),
                         "match": n - len(report["mismatch"]) - len(report["limited"]),
                         "mismatch": len(report["mismatch"]), "limited": len(report["limited"]),
                         "flags_effect": len(report["flags_effect"]),
                         "executed": sum(1 for p in report["compared"] if p not in limited)}
    print(json.dumps(report["summary"], ensure_ascii=False))
    if len(argv) > 1:
        with open(argv[1], "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(sys.argv)
