import os, sys, time, subprocess, statistics, re
LANG = os.environ.get("MEEM_LANG_ROOT") or os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))
PY = os.environ.get("MEEM_PYTHON") or LANG + "/.env/bin/python"
def once(args):
    t = time.perf_counter()
    p = subprocess.Popen(args, cwd=LANG, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = p.communicate()
    _, status, ru = os.wait4(p.pid, 0) if False else (0, 0, None)
    return time.perf_counter() - t, out, err
def run(path, rounds, flags):
    walls, rss = [], []
    for _ in range(rounds):
        t = time.perf_counter()
        pid = os.fork()
        if pid == 0:
            fd = os.open(os.devnull, os.O_WRONLY); os.dup2(fd, 1); os.dup2(fd, 2)
            os.execv(PY, [PY, "-m", "my_compiler", path] + flags)
        _, st, ru = os.wait4(pid, 0)
        walls.append(time.perf_counter() - t); rss.append(ru.ru_maxrss / 1024)
    out = subprocess.run([PY, "-m", "my_compiler", path] + flags, cwd=LANG, capture_output=True).stdout.decode()
    dm = subprocess.run([PY, "-m", "my_compiler", path, "--debug-mem"], cwd=LANG, capture_output=True).stderr.decode()
    m = re.search('default: (\\d+) \\((\\d+) byte\\)', dm)
    return statistics.median(walls), statistics.stdev(walls) if len(walls) > 1 else 0, max(rss), out.strip().replace("\n", " "), (m.group(1), m.group(2)) if m else ("0", "0")
if __name__ == "__main__":
    rounds = int(sys.argv[1]); os.chdir(LANG)
    for path in sys.argv[2:]:
        w, sd, r, out, dm = run(path, rounds, ["--release"])
        print(f"{os.path.basename(path):12} زمن {w:6.3f} ±{sd:.3f} ث  ذروة {r:7.1f} م.ب  كتل باقية {dm[0]:>8} ({int(dm[1])/1e6:.1f} m.b)  result: {out}", flush=True)
