import re, sys, glob, os, collections
S = os.path.dirname(os.path.abspath(__file__))
progs = ["ذاكرة_نصوص","ذاكرة_حاويات","ميزات_نصوص","ميزات_نسخ_عميق","ميزات_قاموس_تجزئة","ميزات_ارجاع_حاويات","انواع_هياكل_داخل_دوال","مؤشرات_شجرة_ابناء","ميزات_جمع_نصوص","امان_ترتيب_التقييم"]
for p in progs:
    layers = collections.defaultdict(set)
    for l in open(f"{S}/proto_{p}.txt", encoding="utf-8"):
        parts = l.split()
        if len(parts) > 1 and parts[0].isdigit():
            layers[int(parts[0])].add(parts[1].rstrip("*").replace("ب0","ب"))
    dm = open(f"{S}/dm_{p}.txt", encoding="utf-8").read()
    total = re.search(r"الافتراضي: (\d+)", dm); total = int(total.group(1)) if total else 0
    acc = collections.Counter()
    for m in re.finditer(r"سطر (\d+): (?:(\d+) كتل[ةا]?|(كتلة واحدة)|(كتلتان))", dm):
        n = int(m.group(2)) if m.group(2) else (1 if m.group(3) else 2)
        ls = layers.get(int(m.group(1)), set())
        acc["/".join(sorted(ls)) or "داخل دالة/غير مرئي"] += n
    other = re.search(r"ومواضع أخرى: (\d+)", dm)
    if other: acc["خارج أعلى عشرة"] += int(other.group(1))
    print(f"{p:26} المجموع {total:7} ", dict(acc))
