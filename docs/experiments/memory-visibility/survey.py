import subprocess, re, os, glob, json
LANG=os.environ.get("MEEM_LANG_ROOT") or os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))
P=LANG+"/my_compiler/tests/programs"
rows=[]
for src in sorted(glob.glob(P+"/**/*.me", recursive=True)):
    rel=os.path.relpath(src,P); st=src[:-2]
    if rel.split("/")[0] in ("متعدد","وحدات","مكتبة","errors") or os.path.exists(st+".args") or os.path.exists(st+".in"): continue
    try:
        p=subprocess.run([LANG+"/.env/bin/python","-m","my_compiler",src,"--debug-mem"],cwd=LANG,capture_output=True,input=b"",timeout=60)
    except subprocess.TimeoutExpired: continue
    if p.returncode!=0: continue
    e=p.stderr.decode()
    m=re.search(r"كتل لم تُحرَّر من الافتراضي: (\d+) \((\d+) بايت\)",e)
    sites=len(re.findall('^  line \\d+:',e,re.M))
    lines=sum(1 for l in open(src,encoding="utf-8") if l.strip() and not l.strip().startswith("#"))
    frees=open(src,encoding="utf-8").read().count("free(")+open(src,encoding="utf-8").read().count("reset(")
    rows.append((rel, lines, int(m.group(1)) if m else 0, int(m.group(2)) if m else 0, sites, frees))
json.dump(rows,open(os.path.dirname(__file__)+"/survey.json","w"),ensure_ascii=False)
for r in sorted(rows,key=lambda r:-r[2])[:60]: print(*r, sep=" | ")
print(len(rows))
