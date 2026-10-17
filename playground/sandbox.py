# my_compiler/playground/sandbox.py
"""
نموذج أولي لمشغّل الملعب (docs/playground.md، الخيار 1): يشغّل برنامج زائر بالمجمّع الحقيقي (الحزمة المبنية) داخل حاوية
مؤقتة بلا شبكة. نموذج للتجربة على جهاز المطوّر وحده: لا خادم، ولا منفذ يُفتح، ولا نشر.

الحدود (القيم في LIMITS):
  * المجمّع: --no-unsafe --no-ffi --debug-mem، وبرنامج من ملف واحد لا يستورد إلا رياضيات وعشوائي (لا ملفات ولا نظام:
    لا ملفات ولا بيئة ولا وسائط). الفحص بـ meem --check --json داخل الحاوية نفسها قبل التشغيل.
  * الحاوية: بلا شبكة، ونظام ملفات للقراءة فقط إلا /tmp صغيراً، وبلا صلاحيات (cap-drop=ALL، no-new-privileges)، ومستخدم
    nobody، وذاكرة ومعالج وعدد عمليات محدودة، وبيئة فارغة إلا اللغة.
  * الزمن: ulimit -t (زمن المعالج) و timeout داخلها، ومهلة من الخارج تقتل الحاوية.
  * الخرج: يُقرأ 64 ك.ب على الأكثر ثم تُقتل الحاوية.
  * المدخل: نص المربع وحده على stdin.

الاستعمال:  python3 -m my_compiler.playground.sandbox برنامج.م [ملف_المدخل]
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLE = os.path.join(os.path.dirname(HERE), "dist", "meem-linux-x86_64")
IMAGE = "docker.io/library/debian:12-slim"
ENGINE = os.environ.get("MEEM_PLAYGROUND_ENGINE", "podman")

LIMITS = {
    "seconds": 5,               # زمن المعالج وزمن الحائط داخل الحاوية
    "wall_seconds": 15,         # مهلة الخارج: بدء الحاوية والترجمة والتشغيل
    "output_bytes": 64 * 1024,
    # أكبر من مكدس البرنامج (target_os.PROGRAM_STACK_BYTES = 256 م.ب): بحدٍّ مساوٍ له تقتل cgroups العودية بلا قاع
    # قبل أن يحوّلها حارس المكدس خطأ تشغيل (اختبار التباين)
    "memory": "512m",
    "pids": 64,
    "source_bytes": 64 * 1024,
    "stdin_bytes": 64 * 1024,
}
FLAGS = ("--no-unsafe", "--no-ffi", "--debug-mem")
ALLOWED_MODULES = {"رياضيات", "عشوائي"}


class Result:
    def __init__(self, status, exit_code=None, stdout="", stderr="", truncated=False, reason=None):
        self.status = status            # ran | rejected | timeout | output_limit | error
        self.exit_code = exit_code
        self.stdout = stdout
        self.stderr = stderr
        self.truncated = truncated
        self.reason = reason

    def as_dict(self):
        return dict(vars(self))


def _container(source_dir, command, name):
    s = LIMITS["seconds"]
    shell = f"ulimit -t {s}; exec timeout -s KILL {s} " + " ".join(command)
    return [ENGINE, "run", "--rm", "-i", f"--name={name}", "--network=none", "--read-only",
            "--tmpfs", "/tmp:rw,size=16m,mode=1777", f"--memory={LIMITS['memory']}",
            f"--memory-swap={LIMITS['memory']}", f"--pids-limit={LIMITS['pids']}", "--cpus=1",
            "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=65534:65534",
            "--env=LC_ALL=C.UTF-8", "--env=HOME=/tmp", "-v", f"{BUNDLE}:/meem:ro", "-v", f"{source_dir}:/src:ro",
            "-w", "/tmp", IMAGE, "sh", "-c", shell]


def _run_limited(argv, stdin_bytes, name):
    """يشغّل الحاوية ويقرأ خرجها بحد: (الرمز، stdout، stderr، تجاوز الخرج؟، تجاوز المهلة؟)."""
    proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    limit = LIMITS["output_bytes"]
    chunks = {"out": b"", "err": b""}
    over = threading.Event()

    def pump(stream, key):
        while True:
            data = stream.read(4096)
            if not data:
                return
            if len(chunks[key]) <= limit:
                chunks[key] += data
            elif not over.is_set():
                # فوق الحد: تُقتل الحاوية، ويستمر التفريغ كي لا يعلق عميل الحاوية على أنبوب ممتلئ
                over.set()
                subprocess.run([ENGINE, "kill", name], capture_output=True)

    threads = [threading.Thread(target=pump, args=(proc.stdout, "out")),
               threading.Thread(target=pump, args=(proc.stderr, "err"))]
    for t in threads:
        t.start()
    try:
        proc.stdin.write(stdin_bytes)
        proc.stdin.close()
    except BrokenPipeError:
        pass
    timed_out = False
    try:
        proc.wait(timeout=LIMITS["wall_seconds"])
    except subprocess.TimeoutExpired:
        timed_out = True
        subprocess.run([ENGINE, "kill", name], capture_output=True)
        proc.kill()
        proc.wait()
    for t in threads:
        t.join()
    if len(chunks["out"]) > limit or len(chunks["err"]) > limit:
        over.set()
    # القطع عند الحد قد يقع داخل حرف: البايتات الناقصة في آخره تُسقط
    out = chunks["out"][:limit].decode("utf-8", "ignore")
    err = chunks["err"][:limit].decode("utf-8", "ignore")
    return proc.returncode, out, err, over.is_set(), timed_out


def check_policy(check_json):
    """سبب الرفض من ناتج --check --json، أو None. الوحدات المسموحة وحدها، ولا ملفات للمستخدم غير البرنامج."""
    for item in check_json.get("imports", []):
        if not item.get("standard"):
            return f"الاستيراد من ملف ('{item.get('target')}') غير متاح في الملعب: البرنامج ملف واحد"
        if item.get("module") not in ALLOWED_MODULES:
            return f"الوحدة '{item.get('module')}' غير متاحة في الملعب (المتاح: {'، '.join(sorted(ALLOWED_MODULES))})"
    return None


def run(source, stdin=""):
    source_bytes = source.encode("utf-8")
    stdin_bytes = stdin.encode("utf-8")
    if len(source_bytes) > LIMITS["source_bytes"] or len(stdin_bytes) > LIMITS["stdin_bytes"]:
        return Result("rejected", reason="البرنامج أو المدخل أكبر من 64 ك.ب")
    with tempfile.TemporaryDirectory(prefix="meem-playground-") as tmp:
        os.chmod(tmp, 0o755)
        path = os.path.join(tmp, "برنامج.م")
        with open(path, "wb") as f:
            f.write(source_bytes)
        os.chmod(path, 0o644)
        name = f"meem-pg-{uuid.uuid4().hex[:12]}"
        code, out, err, over, timed_out = _run_limited(
            _container(tmp, ["/meem/meem", "--check", "--json", "/src/برنامج.م", *FLAGS], name), b"", name)
        if timed_out or over:
            return Result("timeout" if timed_out else "output_limit", reason="تعذّر فحص البرنامج في الحد")
        try:
            report = json.loads(out)
        except ValueError:
            return Result("error", exit_code=code, stderr=err, reason="فحص البرنامج لم يرجع JSON")
        reason = check_policy(report)
        if reason:
            return Result("rejected", reason=reason)
        name = f"meem-pg-{uuid.uuid4().hex[:12]}"
        code, out, err, over, timed_out = _run_limited(
            _container(tmp, ["/meem/meem", "/src/برنامج.م", *FLAGS], name), stdin_bytes, name)
    if over:
        return Result("output_limit", exit_code=code, stdout=out, stderr=err, truncated=True,
                      reason="تجاوز الخرج 64 ك.ب")
    if timed_out or code == 137 or code == -9:
        return Result("timeout", exit_code=code, stdout=out, stderr=err, truncated=True,
                      reason=f"تجاوز البرنامج {LIMITS['seconds']} ثوانٍ (أو حد الذاكرة)")
    return Result("ran", exit_code=code, stdout=out, stderr=err)


def main(argv):
    with open(argv[1], encoding="utf-8") as f:
        source = f.read()
    stdin = ""
    if len(argv) > 2:
        with open(argv[2], encoding="utf-8") as f:
            stdin = f.read()
    print(json.dumps(run(source, stdin).as_dict(), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv)
