# --strict-memory تقريبياً على مخرج proto.py: ما لا يُثبَت تحريره يُرفض (القواعد في الوثيقة، القسم 9)
import os, re, collections
S = os.path.dirname(os.path.abspath(__file__))
progs = ["ذاكرة_نصوص","ذاكرة_حاويات","ميزات_نصوص","ميزات_نسخ_عميق","ميزات_قاموس_تجزئة","ميزات_ارجاع_حاويات","انواع_هياكل_داخل_دوال","مؤشرات_شجرة_ابناء","ميزات_جمع_نصوص","امان_ترتيب_التقييم"]
OK_WHY = ("يهرب إلى المستدعي", "يُرجَع", "يحرره المبرمج")
total_rej = 0
for p in progs:
    rej = collections.Counter(); lines = collections.defaultdict(list)
    for l in open(f"{S}/proto_{p}.txt", encoding="utf-8"):
        if not l.strip(): continue
        line = int(l.split()[0]); layer = l.split()[1]
        top = "المستوى" in l; loop = "حلقة" in l; why = re.split(r"\s{2,}", l.strip())[-1]
        if layer in ("ب", "ب0"):
            continue                                   # يحرره المجمّع (ب)
        if any(w in why for w in OK_WHY):
            continue
        if top and not loop and layer in ("ج", "د") and "global trah fn" not in why and "اسم آخر" not in why:
            continue                                   # يبقى مرئياً حتى الخروج: ليس تسريباً بالتعريف
        if top and loop and layer == "د" and ("يُخزَّن" in why or "ListNode" in why or "عنصر" in why or "append" in why):
            continue                                   # يُخزَّن في حاوية عامة تبقى حتى الخروج
        if top and "global trah fn" in why and not loop:
            continue
        kind = ("محلي دالة لا يُحرَّر" if layer == "ج" and not top else
                "إلحاق ينمو (+=)" if layer == "ج*" else
                "variable yaad isnadh in loop" if layer == "ج" else
                "يُمرَّر إلى دالة مجهولة الأثر" if "دالة" in why or "يُمرَّر" in why else
                "ykhzn in box/struct" if any(w in why for w in ("ListNode","DictNode","ArrayNode","SetField","عنصر","يُخزَّن","append")) else
                "افتراضي حقل يُحجز مع كل إنشاء" if "إنشاء" in why else
                "اسم آخر" if "اسم آخر" in why else "aakhr: " + why)
        rej[kind] += 1; lines[kind].append(line)
    n = sum(rej.values()); total_rej += (n > 0)
    print(f"{p:26} {'مرفوض' if n else 'مقبول'} ({n} موضعاً)", {k: (v, lines[k][:6]) for k, v in rej.items()})
print("mrfwd:", total_rej, "من", len(progs))
