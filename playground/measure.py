# my_compiler/playground/measure.py
"""
قياس الملعب على الجهاز الذي يُشغَّل عليه (docs/playground-deploy.md، القسم «القياس»):

  * زمن الاستجابة (p50 وp95) عبر الخدمة لبرنامج صغير ولبرنامج ثقيل، تشغيلاً بعد تشغيل؛
  * الإنتاجية (طلبات في الثانية) بالتزامن المضبوط، وعملاء أكثر منه؛
  * ذروة الذاكرة لمجمّع ميم وهو يشغّل البرنامجين (RSS الأقصى لعملية الحزمة نفسها على المضيف)؛
  * زمن البدء البارد (أول تشغيل بعد مسح ذاكرة الصفحات غير متاح بلا جذر: يُقاس أول تشغيل بعد بدء الخدمة).

    python3 -m my_compiler.playground.measure [تقرير.json]
"""

import http.client
import json
import os
import resource
import statistics
import subprocess
import sys
import tempfile
import threading
import time

from . import sandbox, server

SMALL = 'print("مرحبا بالعالم", " ", 6 * 7)\n'
# عدّ الأعداد الأولية بالقسمة حتى مليون: نحو ثانيتين من المعالج، تحت حد الخمس
HEAVY = ('ad = 0\nfor n in range(2, 1000000):\n    awly = true\n    q = 2\n    while q * q <= n:\n'
         '        if n % q == 0:\n            awly = false\n            stop\n        q += 1\n    if awly:\n'
         '        ad += 1\nprint(ad)\n')


def percentile(values, p):
    values = sorted(values)
    k = (len(values) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def post(port, code):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    start = time.monotonic()
    conn.request("POST", "/run", json.dumps({"code": code}), {"Content-Type": "application/json"})
    resp = conn.getresponse()
    body = json.loads(resp.read())
    conn.close()
    return resp.status, body, (time.monotonic() - start) * 1000


def latency(port, code, n):
    times = []
    for _ in range(n):
        status, body, ms = post(port, code)
        assert status == 200 and body["status"] == "ran", body
        times.append(ms)
    return {"n": n, "p50_ms": round(percentile(times, 50)), "p95_ms": round(percentile(times, 95)),
            "min_ms": round(min(times)), "max_ms": round(max(times))}


def throughput(port, code, clients, total):
    done, lock, codes = [], threading.Lock(), {}
    start = time.monotonic()

    def worker():
        while True:
            with lock:
                if len(done) >= total:
                    return
                done.append(1)
            status, body, _ = post(port, code)
            with lock:
                codes[status] = codes.get(status, 0) + 1

    threads = [threading.Thread(target=worker) for _ in range(clients)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    seconds = time.monotonic() - start
    return {"clients": clients, "requests": total, "seconds": round(seconds, 1),
            "per_second": round(codes.get(200, 0) / seconds, 2), "status_counts": codes}


def peak_rss_mb(code, meem):
    """ذروة RSS لعملية المجمّع (الحزمة نفسها التي في الصورة) وهي تشغّل البرنامج، بالميغابايت."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "program.meem")
        with open(path, "w", encoding="utf-8") as f:
            f.write(code)
        before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        subprocess.run([meem, path, *sandbox.FLAGS], capture_output=True, timeout=60)
        after = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return round(max(before, after) / 1024, 1)


def main(argv):
    concurrency = int(os.environ.get("MEEM_PG_CONCURRENCY", "2"))
    settings = server.Settings()
    settings.port, settings.burst, settings.per_minute = 0, 1e9, 1e9
    settings.concurrency, settings.queue = concurrency, 64
    log = open(os.devnull, "w")
    srv = server.make_server(settings, log)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    report = {"cpus": os.cpu_count(), "concurrency": concurrency,
              "load_before": os.getloadavg()[0]}
    try:
        _, body, cold = post(port, SMALL)
        report["first_run_ms"] = round(cold)
        report["small"] = latency(port, SMALL, 30)
        report["heavy"] = latency(port, HEAVY, 10)
        report["throughput_small"] = throughput(port, SMALL, concurrency * 2, 40)
        meem = os.environ.get("MEEM_PG_HOST_MEEM")
        if meem:
            report["peak_rss_mb"] = {"small": peak_rss_mb(SMALL, meem), "heavy": peak_rss_mb(HEAVY, meem)}
        image = sandbox.config()["image"]
        size = subprocess.run([sandbox.config()["engine"], "image", "inspect", image, "--format", "{{.Size}}"],
                              capture_output=True, text=True).stdout.strip()
        report["image_mb"] = round(int(size) / 1048576, 1) if size.isdigit() else None
    finally:
        srv.shutdown()
        srv.server_close()
        log.close()
    report["load_after"] = os.getloadavg()[0]
    print(json.dumps(report, ensure_ascii=False, indent=1))
    if len(argv) > 1:
        with open(argv[1], "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(sys.argv)
