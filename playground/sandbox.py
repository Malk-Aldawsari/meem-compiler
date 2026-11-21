# my_compiler/playground/sandbox.py
"""
مشغّل الملعب (docs/playground.md، الخيار 1): يشغّل برنامج زائر بالمجمّع الحقيقي داخل حاوية جديدة مؤقتة تُحذف بعده.
تستعمله الخدمة (server.py) واختبار التباين (divergence.py). لا يفتح منفذاً ولا يتصل بالشبكة.

الصورة (playground/image/build-image.sh): FROM scratch، فيها حزمة المجمّع ومكتبات C التي تحتاجها وحدها، بلا قشرة ولا
أدوات. والحدود كلها من خيارات الحاوية (لا شيء يُنفَّذ داخلها غير المجمّع):

  * لا شبكة إطلاقاً (--network=none)، ونظام ملفات للقراءة فقط، و/tmp وحده tmpfs صغير بلا تنفيذ.
  * مستخدم nobody، وإسقاط كل القدرات، وno-new-privileges، وseccomp بقائمة سماح (image/seccomp.json: الافتراضي بلا شبكة
    ولا ptrace ولا فضاءات أسماء ولا bpf)، وipc=none.
  * ذاكرة 512 م.ب بلا swap (أكبر من مكدس البرنامج 256 م.ب، وإلا قتلت الحدود العودية قبل حارس المكدس)، ومعالج واحد،
    و64 عملية، وulimit: زمن المعالج والملفات المفتوحة وحجم الملف ولا ملف core.
  * مهلة حائط من الخارج تقتل الحاوية كلها (شجرة عملياتها في cgroup واحد)، وحد خرج 64 ك.ب يُقتل البرنامج عنده.
  * المجمّع: --no-unsafe --no-ffi --no-system --debug-mem، بلا وسائط ولا مدخل (stdin مغلق) ولا بيئة غير اللغة.

الضبط بمتغيرات البيئة (بلا تغيير الشيفرة):
  MEEM_PG_ENGINE    podman (الافتراضي) أو docker
  MEEM_PG_RUNTIME   مشغّل OCI يُمرَّر بـ --runtime (مثل runsc لـ gVisor)؛ فارغ: مشغّل المحرك الافتراضي
  MEEM_PG_IMAGE     صورة الملعب (الافتراضي localhost/meem-playground:latest)
  MEEM_PG_WORKDIR   مجلد الملفات المؤقتة لكل تشغيل على المضيف (الافتراضي مجلد النظام المؤقت)

الاستعمال اليدوي:  python3 -m my_compiler.playground.sandbox program.meem
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
SECCOMP = os.path.join(HERE, "image", "seccomp.json")

LIMITS = {
    "cpu_seconds": 5,           # زمن المعالج للمجمّع والبرنامج (ulimit)
    "wall_seconds": 8,          # من بدء الحاوية حتى قتلها: 5 ثوانٍ للبرنامج وهامش لبدء الحاوية والترجمة
    "output_bytes": 64 * 1024,  # لكلٍّ من stdout و stderr
    "memory": "512m",
    "pids": 64,
    "tmpfs": "16m",
    "open_files": 64,
    "file_bytes": 16 * 1024 * 1024,
    "source_bytes": 64 * 1024,
}
FLAGS = ("--no-unsafe", "--no-ffi", "--no-system", "--debug-mem")


def config():
    return {
        "engine": os.environ.get("MEEM_PG_ENGINE", "podman"),
        "runtime": os.environ.get("MEEM_PG_RUNTIME", ""),
        "image": os.environ.get("MEEM_PG_IMAGE", "localhost/meem-playground:latest"),
        "workdir": os.environ.get("MEEM_PG_WORKDIR") or None,
    }


class Result:
    def __init__(self, status, exit_code=None, stdout="", stderr="", truncated=False, reason=None, duration_ms=0):
        self.status = status            # ran | rejected | timeout | output_limit | error
        self.exit_code = exit_code
        self.stdout = stdout
        self.stderr = stderr
        self.truncated = truncated
        self.reason = reason
        self.duration_ms = duration_ms

    def as_dict(self):
        """الرد كما في عقد الواجهة (docs/playground-api.md في مستودع الموقع)."""
        out = {"stdout": self.stdout, "stderr": self.stderr, "exit_code": self.exit_code,
               "duration_ms": self.duration_ms, "truncated": self.truncated, "status": self.status}
        if self.reason:
            out["reason"] = self.reason
        return out


def container_argv(cfg, source_dir, name, image=None, command=None):
    """خيارات الصندوق كلها. image وcommand لاختبار الحدود نفسها بصورة فيها قشرة (playground/test_abuse.py) وحده."""
    argv = [cfg["engine"], "run", "--rm", f"--name={name}"]
    if cfg["runtime"]:
        argv.append(f"--runtime={cfg['runtime']}")
    argv += [
        "--network=none", "--read-only", "--read-only-tmpfs=false",
        "--tmpfs", f"/tmp:rw,size={LIMITS['tmpfs']},mode=1777,nosuid,nodev,noexec",
        f"--memory={LIMITS['memory']}", f"--memory-swap={LIMITS['memory']}", f"--pids-limit={LIMITS['pids']}",
        "--cpus=1", "--cap-drop=ALL", "--security-opt=no-new-privileges", f"--security-opt=seccomp={SECCOMP}",
        "--ipc=none", "--user=65534:65534", "--log-driver=none",
        "--ulimit", f"cpu={LIMITS['cpu_seconds']}:{LIMITS['cpu_seconds']}",
        "--ulimit", f"nofile={LIMITS['open_files']}:{LIMITS['open_files']}",
        "--ulimit", f"fsize={LIMITS['file_bytes']}:{LIMITS['file_bytes']}",
        "--ulimit", "core=0:0",
        "-v", f"{source_dir}:/src:ro",
        image or cfg["image"], *(command or ["/src/program.meem", *FLAGS]),
    ]
    return argv


def _kill(cfg, name):
    subprocess.run([cfg["engine"], "rm", "-f", "-t", "0", name], capture_output=True)


def _run_limited(cfg, argv, name):
    """يشغّل الحاوية ويقرأ خرجها بحد: (الرمز، stdout، stderr، تجاوز الخرج؟، تجاوز المهلة؟)."""
    proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            start_new_session=True)
    limit = LIMITS["output_bytes"]
    chunks = {"out": bytearray(), "err": bytearray()}
    over = threading.Event()

    def pump(stream, key):
        while True:
            data = stream.read(8192)
            if not data:
                return
            if len(chunks[key]) <= limit:
                chunks[key] += data
            elif not over.is_set():
                # فوق الحد: تُقتل الحاوية، ويستمر التفريغ كي لا يعلق عميل الحاوية على أنبوب ممتلئ
                over.set()
                _kill(cfg, name)

    threads = [threading.Thread(target=pump, args=(proc.stdout, "out"), daemon=True),
               threading.Thread(target=pump, args=(proc.stderr, "err"), daemon=True)]
    for t in threads:
        t.start()
    timed_out = False
    try:
        proc.wait(timeout=LIMITS["wall_seconds"])
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill(cfg, name)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    for t in threads:
        t.join(timeout=10)
    proc.stdout.close()
    proc.stderr.close()
    if len(chunks["out"]) > limit or len(chunks["err"]) > limit:
        over.set()
    # القطع عند الحد قد يقع داخل حرف: البايتات الناقصة في آخره تُسقط
    out = bytes(chunks["out"][:limit]).decode("utf-8", "ignore")
    err = bytes(chunks["err"][:limit]).decode("utf-8", "ignore")
    return proc.returncode, out, err, over.is_set(), timed_out


def run(source, stdin=""):
    """يشغّل مصدراً في صندوق: Result. stdin مقبول للتوافق مع النموذج القديم ولا يُمرَّر (الملعب بلا مدخل)."""
    cfg = config()
    start = time.monotonic()
    if not isinstance(source, str):
        return Result("rejected", reason="الشيفرة نص")
    source_bytes = source.encode("utf-8")
    if len(source_bytes) > LIMITS["source_bytes"]:
        return Result("rejected", reason="البرنامج أكبر من 64 ك.ب")
    with tempfile.TemporaryDirectory(prefix="meem-pg-", dir=cfg["workdir"]) as tmp:
        os.chmod(tmp, 0o755)
        path = os.path.join(tmp, "program.meem")
        with open(path, "wb") as f:
            f.write(source_bytes)
        os.chmod(path, 0o644)
        name = f"meem-pg-{uuid.uuid4().hex[:16]}"
        code, out, err, over, timed_out = _run_limited(cfg, container_argv(cfg, tmp, name), name)
    ms = int((time.monotonic() - start) * 1000)
    if over:
        return Result("output_limit", stdout=out, stderr=err, truncated=True, duration_ms=ms,
                      reason="تجاوز الخرج 64 ك.ب فأُوقف البرنامج")
    # 137: SIGKILL (المهلة أو حد الذاكرة)، 152: SIGXCPU (زمن المعالج)
    if timed_out or code in (137, 152, -9):
        return Result("timeout", stdout=out, stderr=err, truncated=False, duration_ms=ms,
                      reason=f"تجاوز البرنامج {LIMITS['cpu_seconds']} ثوانٍ أو حد الذاكرة {LIMITS['memory']} فأُوقف")
    if code not in (0, 1, 2, 3):
        # 125–127: المحرك نفسه لم يشغّل الحاوية (صورة غائبة، خيار مرفوض): خطأ في الخدمة لا في البرنامج
        return Result("error", stdout="", stderr="", duration_ms=ms, reason="تعذّر تشغيل الصندوق")
    return Result("ran", exit_code=code, stdout=out, stderr=err, duration_ms=ms)


def main(argv):
    with open(argv[1], encoding="utf-8") as f:
        source = f.read()
    print(json.dumps(run(source).as_dict(), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv)
