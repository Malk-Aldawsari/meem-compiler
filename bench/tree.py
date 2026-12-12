# my_compiler/bench/tree.py — قياس الملفات المبنية بشجرة المجمّع (0.13.0، docs/performance.md): لكل برنامج في bench/ يُبنى بـ meem build ثم يُشغَّل جولات؛ الوسيط والانحراف وذروة
# الذاكرة وتجزئة المخرجات، والحمل قبل كل برنامج.   .env/bin/python my_compiler/bench/tree.py الوسم الجولات ملف.json [خيارات البناء...]
import os, sys, json, time, hashlib, statistics, subprocess
# جذر الشجرة من موضع هذا الملف (<الجذر>/my_compiler/bench/tree.py)، أو MEEM_LANG_ROOT
LANG = os.environ.get("MEEM_LANG_ROOT") or os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))
PY = os.environ.get("MEEM_PYTHON") or LANG + "/.env/bin/python"; BENCH = LANG + "/my_compiler/bench"
sys.path.insert(0, BENCH)
import run as bench                      # noqa: E402  (قائمة البرامج)
tag, rounds, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
extra = sys.argv[4:]
work = os.path.join(os.path.dirname(os.path.abspath(out)), "bt_" + tag)
os.makedirs(work, exist_ok=True)
rows = {}
for key, title, source, c_style, _native in bench.BENCHMARKS:
    for variant, src in (("", source), ("_سي", c_style)):
        if src is None:
            continue
        exe = os.path.join(work, f"b{key}{variant}")
        p = subprocess.run([PY, "-m", "my_compiler", "build", os.path.join(BENCH, src), "-o", exe] + extra,
                           cwd=LANG, capture_output=True)
        if p.returncode:
            rows[key + variant] = {"error": p.stderr.decode()[-300:]}
            continue
        load = os.getloadavg()[0]
        walls, rss, digest = [], [], set()
        for _ in range(rounds):
            t = time.perf_counter()
            r, w = os.pipe()
            pid = os.fork()
            if pid == 0:
                os.dup2(w, 1); os.close(r)
                fd = os.open(os.devnull, os.O_WRONLY); os.dup2(fd, 2)
                os.execv(exe, [exe])
            os.close(w)
            data = b""
            while True:
                chunk = os.read(r, 65536)
                if not chunk:
                    break
                data += chunk
            _, st, ru = os.wait4(pid, 0)
            walls.append(time.perf_counter() - t); rss.append(ru.ru_maxrss / 1024)
            digest.add(hashlib.sha256(data).hexdigest()[:12])
        rows[key + variant] = {"title": title + (" (بأسلوب C)" if variant else ""), "median": statistics.median(walls),
                               "stdev": statistics.stdev(walls), "peak_mb": max(rss), "out": sorted(digest),
                               "load": round(load, 2), "size": os.path.getsize(exe)}
        print(f"{key+variant:5} {rows[key+variant]['median']:7.3f} ±{rows[key+variant]['stdev']:.3f}  ذروة {max(rss):6.1f}  حمل {load:.2f}  {title}", flush=True)
json.dump({"tag": tag, "rounds": rounds, "extra": extra, "rows": rows}, open(out, "w"), ensure_ascii=False, indent=1)
