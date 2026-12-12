# جرد الحجز الضمني: لكل بنية برنامج يكررها 1000 مرة في سطر واحد، ويُقرأ تقرير --debug-mem
import subprocess, re, os, sys, json
HERE = os.path.dirname(os.path.abspath(__file__))
LANG = os.environ.get("MEEM_LANG_ROOT") or os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
SETUP = '''import path
import os
import math
base = "ا" + str(1)
q0 = [1, 2, 3]
d0 = {"ا": 1}
words0 = split("ا ب ج", " ")
struct point:
    x i64
    name str
'''
# (الاسم، السطر الذي يتكرر، ما بعده لتحريره أو None)
CASES = [
 ("+ نصان", 'r = base + "ب"', "free(r)"),
 ("+ thlatha (monotonic arg)", 'r = base + "ب" + base', "free(r)"),
 ("+= إلحاق", 'r = base\n    r += "ب"', "free(r)"),
 ("str(count)", "r = str(z)", "free(r)"),
 ("str(float)", "r = str(2.5)", "free(r)"),
 ("str(str)", "r = str(base)", None),
 ("حرفي", 'r = "ثابت"', None),
 ("sub", "r = sub(base, 0, 1)", None),
 ("substr", "r = substr(base, 0, 1)", "free(r)"),
 ("trim", 'r = trim(" ا ")', None),
 ("upper", 'r = upper("abc")', "free(r)"),
 ("replace", 'r = replace(base, "ا", "ب")', "free(r)"),
 ("split", 'r = split("ا ب ج", " ")', "free(r)"),
 ("join", 'r = join(words0, "-")', "free(r)"),
 ("concat", 'r = concat("ا", z, "ب")', "free(r)"),
 ("message in print", 'print("ع=" + str(z))', None),
 ("list literal", "r = [1, 2, 3]", "free(r)"),
 ("list empty", "r list[i64] = []", "free(r)"),
 ("list lists", "r = [[1], [2]]", "free(r)"),
 ("map hrfy", 'r = {"ا": 1}', "free(r)"),
 ("map key mbny", 'r = {"ا" + str(z): 1}', "free(r)"),
 ("copy list", "r = copy(q0)", "free(r)"),
 ("keys", "r = keys(d0)", "free(r)"),
 ("append lqayma tnmw", "append(q0, z)", None),
 ("assign map key new", 'd0[str(z)] = z', None),
 ("struct bns mbny", 'r = point(z, "ن" + str(z))', "free(r.name)"),
 ("struct bhrfy", 'r = point(z, "ن")', None),
 ("new", "r = new(z)", "free(r)"),
 ("alloc", "r = alloc(i64, 4)", "free(r)"),
 ("مقارنة نصوص", 'r = base == "ا1"', None),
 ("contains", 'r = contains(base, "ا")', None),
 ("find", 'r = find(base, "1")', None),
 ("parse", 'r, err = parse("12", i64)\nif err != nil:\n    r = 0', None),
 ("for by str", 'for hh in base:\n        r = hh', None),
 ("indexing str", "r = base[0]", None),
 ("path.join", 'r = path.join("ا", "ب")', "free(r)"),
 ("path.extension", 'r = path.extension("a.me")\nif r == nil:\n    r = ""', None),
 ("math.format_float", "r = math.format_float(2.5, 2)", "free(r)"),
 ("os.env", 'r = os.env("HOME")\nif r == nil:\n    r = ""', None),
 ("os.args", "r = os.args()", None),
 ("read_line at end", 'r = read_line()\nif r == nil:\n    r = ""', None),
 ("استدعاء دالة ترجع نصاً", "r = greeting(z)", "free(r)"),
 ("نتيجة غير مستعملة", 'اساس + "ب"', None),
]
PRE_FN = 'func greeting(n i64) str:\n    return "اهلا " + str(n)\n'

def report(text):
    blocks = {}
    for m in re.finditer(r"سطر (\d+): (?:(\d+) كتل[ةا]?|كتلة واحدة|كتلتان)[^،]*، (\d+) بايت", text):
        line = int(m.group(1)); full = m.group(0)
        n = int(m.group(2)) if m.group(2) else (1 if "واحدة" in full else 2)
        blocks[line] = (n, int(m.group(3)))
    return blocks

def run(case):
    name, stmt, free = case
    body = SETUP + PRE_FN + 'for z in range(1000):\n    ' + stmt + "\n"
    line_no = body.count("\n", 0, body.index("for z in range(1000):")) + 2
    last_line = line_no + stmt.count("\n")
    out = {}
    for label, extra in (("بلا", ""), ("بحرر", ("    " + free + "\n") if free else None)):
        if extra is None:
            continue
        src = body + extra
        path = os.path.join(HERE, "inv.me")
        open(path, "w", encoding="utf-8").write(src)
        p = subprocess.run([LANG + "/.env/bin/python", "-m", "my_compiler", path, "--debug-mem"], cwd=LANG,
                           capture_output=True, input=b"", timeout=120)
        err = p.stderr.decode()
        if p.returncode != 0:
            out[label] = "error: " + err.strip().splitlines()[0][:100] if err.strip() else f"char {p.returncode}"
            continue
        r = report(err)
        hits = [(l, v) for l, v in r.items() if line_no <= l <= last_line]
        n = sum(v[0] for _, v in hits); by = sum(v[1] for _, v in hits)
        out[label] = (n / 1000, by / 1000)
    return out

rows = []
for c in CASES:
    res = run(c)
    rows.append((c[0], c[1], res))
    print(c[0], "|", res, flush=True)
json.dump(rows, open(os.path.join(HERE, "inventory.json"), "w"), ensure_ascii=False, indent=1)
