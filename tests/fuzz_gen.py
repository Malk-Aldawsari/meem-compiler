# my_compiler/tests/fuzz_gen.py
"""
مولّد برامج عشوائية صغيرة للاختبار التفاضلي: لكل بذرة يُخرج برنامجاً بلغتنا وبرنامجاً مرجعياً
ببايثون له الدلالة نفسها، سطراً بسطر. test_differential.py يشغّل الاثنين ويقارن الناتج.

يغطي: الحساب الصحيح والكسري، المنطق، النصوص (دمج، قص، استبدال، تقسيم/دمج، حروف، فهرسة)،
القوائم والقواميس (مع المشاركة المرجعية و نسخ)، أنواع الحاويات المصرّح بها (قائمة[عدد64]،
قائمة[كسر64]، قاموس[عدد64, عدد64]، مصفوفة[عدد64, ن]) مع [] و {} من السياق، الهياكل (إنشاء، حقول، نسخ بالقيمة)،
الدوال، المتغيرات العامة داخل الدوال (قراءة، وتعديل عبر 'عام')، الشروط والحلقات و'حالات'.

الدلالة المرجعية: تجاوز الأعداد حدود i64 خطأ تشغيل (أو التفاف في وضع --wrap-overflow)، القسمة تقتطع
نحو الصفر، الباقي بإشارة المقسوم، الكسور تُطبع كما يطبعها repr في بايثون، القوائم والقواميس مرجعية
والهياكل بالقيمة، وتحويل كسر64 خارج المدى إلى عدد64 خطأ تشغيل. خطأ التشغيل رمز خروجه 3.

لعرض برنامج بذرة معينة:   python -m my_compiler.tests.fuzz_gen 17
"""
import random

PRELUDE = r'''
M = 1 << 64
_out = []
class RuntimeErrorExit(Exception):
    """خطأ تشغيل متوقَّع (رمز 3). kind صنفه، ويطابقه test_differential بمعرّف رسالة المجمّع (منذ 0.8.0)."""
    def __init__(self, kind="?"):
        super().__init__(kind)
        self.kind = kind
WRAP = False        # True يقابل تشغيل المجمّع مع --fast (التجاوز يلتف؛ كان --wrap-overflow)
def w(x):
    if -(1 << 63) <= x < (1 << 63): return x
    if not WRAP: raise RuntimeErrorExit("تجاوز")       # تجاوز 64 بت: خطأ تشغيل
    x &= M - 1
    return x - M if x >= 1 << 63 else x
def add(a, b): return w(a + b) if isinstance(a, int) and isinstance(b, int) else float(a) + float(b)
def sub(a, b): return w(a - b) if isinstance(a, int) and isinstance(b, int) else float(a) - float(b)
def mul(a, b):
    if isinstance(a, int) and isinstance(b, int): return w(a * b)
    try: return float(a) * float(b)
    except OverflowError: return float("inf")
def div(a, b):
    if isinstance(a, int) and isinstance(b, int):
        q = abs(a) // abs(b)
        return w(q if (a < 0) == (b < 0) else -q)
    return float(a) / float(b)
def mod(a, b):
    if b == 0: raise RuntimeErrorExit("باقي_صفر")         # باقي القسمة على صفر (فهرسة قائمة فارغة مثلاً)
    r = abs(a) % abs(b)
    return r if a >= 0 else -r
def neg(a): return w(-a) if isinstance(a, int) else -a
def toint(x):
    if isinstance(x, bool): return 1 if x else 0
    if isinstance(x, float) and not (-9223372036854775808.0 <= x < 9223372036854775808.0):
        raise RuntimeErrorExit("كسر_الى_عدد")        # يشمل inf و nan (المقارنة معهما خاطئة)
    return int(x)
def ffmt(x):
    if x != x: return "nan"
    if x in (float("inf"), float("-inf")): return "inf" if x > 0 else "-inf"
    return repr(x)
class St:
    def __init__(self, name, **fields):
        self.__dict__["_name"] = name
        self.__dict__["_f"] = dict(fields)
    def __getattr__(self, k): return self.__dict__["_f"][k]
    def __setattr__(self, k, v): self.__dict__["_f"][k] = v
    def copy(self): return St(self._name, **self._f)
def deep(x):
    # نسخ() في لغتنا: نسخة عميقة للقوائم والقواميس والهياكل، وكل مرجع يُنسخ مستقلاً
    # (قائمة واحدة مذكورة مرتين تصير قائمتين في النسخة؛ deepcopy في بايثون يبقيها واحدة)
    if isinstance(x, list): return [deep(v) for v in x]
    if isinstance(x, dict): return {k: deep(v) for k, v in x.items()}
    if isinstance(x, St): return St(x._name, **{k: deep(v) for k, v in x._f.items()})
    return x
class Cell:
    # خانة أنشأتها جديد(). المؤشر في النموذج مرجع إلى الخانة أو None (لاشيء)، و == بين مؤشرين هي is
    def __init__(self, v):
        self.v = v; self.dead = False; _cells.append(self)
_cells = []
def new(v): return Cell(v.copy() if isinstance(v, St) else v)      # الهيكل يُنسخ بالقيمة إلى الخانة
MEM_BUG = None      # في برامج --debug-mem ذات الخطأ المزروع: فك أو تحرير خانة محرَّرة خطأ تشغيل متوقَّع
_mem_error = []     # صنف خطأ الذاكرة الذي أنهى المرجع ("استعمال" أو "مزدوج")
def cell(p):
    # فك المؤشر: الفارغ خطأ تشغيل. خانة محرَّرة خلل في المولّد نفسه، إلا في البرامج ذات الخطأ المزروع
    if p is None: raise RuntimeErrorExit("فك_لاشيء")
    if p.dead:
        if not MEM_BUG: raise AssertionError("المرجع فكّ خانة محرَّرة")
        _mem_error.append("استعمال"); raise RuntimeErrorExit("استعمال")
    return p
def free(p):
    if p is None: raise RuntimeErrorExit("حرر_لاشيء")
    if p.dead:
        if not MEM_BUG: raise AssertionError("المرجع حرّر خانة مرتين")
        _mem_error.append("مزدوج"); raise RuntimeErrorExit("مزدوج")
    p.dead = True
def fmt(x):
    if x is None: return "لاشيء"
    if isinstance(x, MeemErr): return x.text()
    if isinstance(x, Cell): return "<مؤشر>"
    if isinstance(x, bool): return "صواب" if x else "خطاء"
    if isinstance(x, float): return ffmt(x)
    if isinstance(x, St): return x._name + " { " + ", ".join(k + ": " + fmt(v) for k, v in x._f.items()) + " }"
    if isinstance(x, list): return "[" + ", ".join(fmt(e) for e in x) + "]"
    if isinstance(x, dict): return "{" + ", ".join(fmt(k) + ": " + fmt(v) for k, v in x.items()) + "}"
    return str(x)
def out(*a): _out.append("".join(fmt(x) for x in a) + "\n")
class MeemErr(Exception):
    # الخطأ بسياقه (0.11.0): الاسم، والرسالة بعد «مع»، والسبب بعد «بسبب»؛ واطبع(خ) تطبعه كله
    def __init__(self, name, msg="", cause=None): self.name, self.msg, self.cause = name, msg, cause
    def text(self):
        return self.name + (": " + self.msg if self.msg else "") + (" ← " + self.cause.text() if self.cause else "")
def orelse(f, default):
    try:
        return f()
    except MeemErr:
        return default
def cat(*a): return "".join(fmt(x) for x in a)
def cut(s, a, b=None):
    a = max(0, a)
    if b is None: return s[a:]
    b = max(0, b)
    return s[a:b] if b >= a else ""
def up(s): return "".join(c.upper() if "a" <= c <= "z" else c for c in s)
def low(s): return "".join(c.lower() if "A" <= c <= "Z" else c for c in s)
def rng(a, b, c=1): return range(a, b, c)
'''

WORDS = ["ا", "بت", "abc", "Xy", "س ص", "م", "", "ab,cd", "لام", "Zz9"]
SEPS = [",", " ", "ا", "b", "ab"]


class Gen:
    def __init__(self, seed):
        self.r = random.Random(seed)
        # الحجز من الساحة العامة (0.7.0): قرار من مولّد مستقل، فبقية البرنامج لكل بذرة كما كان
        self.ar = random.Random(seed * 7919 + 1)
        self.seed = seed
        # معالجة الأخطاء والتعداد والمخصصات (0.8.0): مولّد مستقل أيضاً، فبرامج البذور القديمة كما هي إلى ما قبل هذا القسم
        self.er = random.Random(seed * 104729 + 3)
        # النوع الاختياري وسياق الخطأ ومجموعاته (0.11.0): مولّد مستقل كذلك، بعد الأقسام القديمة كلها
        self.qr = random.Random(seed * 15485863 + 5)
        # الاتحاد الموسوم (0.15.0) والمعمَّم (0.16.0): مولّد مستقل، فبرامج البذور كما كانت إلى ما قبل هذا القسم
        self.tr = random.Random(seed * 32452843 + 7)
        # السمات (0.17.0): مولّد مستقل كذلك، فبرامج البذور كما كانت إلى ما قبل هذا القسم
        self.sr = random.Random(seed * 49979687 + 11)
        self.mem_bug = None         # "مزدوج" / "قراءة" / "كتابة" / "قائمة" / "قاموس" / "نص": خطأ ذاكرة مزروع
        self.vars = {"int": [], "float": [], "bool": [], "str": [], "list": [], "dict": [], "sdict": [],
                     "struct": [], "flist": [], "array": []}
        self.array_size = {}
        self.list_funcs = []       # دوال تأخذ قائمة[عدد64] وترجع قائمة[عدد64]
        self.globals = []          # أعداد عامة تقرؤها الدوال وتعدّلها عبر 'عام'
        self.counters = set()      # عدّادات «طالما» الجارية: تُقرأ في جسمها ولا يُكتب فيها (انظر int_target)
        self.funcs = []
        self.n = 0
        self.lang, self.py = [], []

    def name(self, prefix):
        self.n += 1
        return f"{prefix}{self.n}"

    # -------- التعابير: ترجع (نص لغتنا، نص بايثون)
    def lit_int(self):
        # القيم الكبيرة قليلة: تجاوز 64 بت خطأ تشغيل ينهي البرنامج، فنبقيه حالة نادرة
        pool = [0, 1, 2, 3, 5, 7, 10, 13, 100, -1, -4, -17]
        if self.r.random() < 0.04:
            pool = [3000000019, -4000000007, 9223372036854775807]
        v = self.r.choice(pool)
        return (f"({v})" if v < 0 else str(v)), f"({v})"

    def int_e(self, d=3):
        r = self.r
        c = r.random()
        if d <= 0 or c < 0.22:
            if self.vars["int"] and r.random() < 0.6:
                v = r.choice(self.vars["int"])
                return v, v
            return self.lit_int()
        if c < 0.62:
            a, pa = self.int_e(d - 1)
            b, pb = self.int_e(d - 1)
            op, f = r.choice([("+", "add"), ("-", "sub"), ("*", "mul")])
            return f"({a} {op} {b})", f"{f}({pa}, {pb})"
        if c < 0.74:
            a, pa = self.int_e(d - 1)
            k = r.choice([2, 3, 7, 10, -2, -3, -9])
            op, f = r.choice([("/", "div"), ("%", "mod")])
            ks = f"({k})" if k < 0 else str(k)
            return f"({a} {op} {ks})", f"{f}({pa}, {k})"
        if c < 0.79:
            a, pa = self.int_e(d - 1)
            return f"(-{a})", f"neg({pa})"
        if c < 0.86:
            kind = r.choice(["str", "list", "dict", "sdict"])
            if self.vars[kind]:
                v = r.choice(self.vars[kind])
                return f"len({v})", f"len({v})"
            a, pa = self.str_e(d - 1)
            return f"len({a})", f"len({pa})"
        if c < 0.91:
            a, pa = self.bool_e(d - 1)
            return f"i64({a})", f"toint({pa})"
        if c < 0.93 and self.vars["struct"]:
            v = r.choice(self.vars["struct"])
            return f"{v}.عدده", f"{v}.عدده"
        if c < 0.95 and self.funcs:
            fname, argc = r.choice(self.funcs)
            args = [self.int_e(d - 1) for _ in range(argc)]
            return f"{fname}({', '.join(a for a, _ in args)})", f"{fname}({', '.join(p for _, p in args)})"
        a, pa = self.float_e(1)
        return f"رياضيات.بتر({a} / 1000000000.0)", f"toint(div({pa}, 1000000000.0))"

    def float_e(self, d=2):
        r = self.r
        c = r.random()
        if d <= 0 or c < 0.3:
            if self.vars["float"] and r.random() < 0.6:
                v = r.choice(self.vars["float"])
                return v, v
            v = r.choice(["0.5", "1.25", "3.0", "100.125", "0.001", "2.5", "1234567.5"])
            return v, v
        a, pa = self.float_e(d - 1)
        if c < 0.75:
            b, pb = (self.float_e(d - 1) if r.random() < 0.7 else self.int_small())
            op, f = r.choice([("+", "add"), ("-", "sub"), ("*", "mul")])
            return f"({a} {op} {b})", f"{f}({pa}, {pb})"
        k = r.choice(["2.0", "0.25", "3.0"])
        return f"({a} / {k})", f"div({pa}, {k})"

    def int_small(self):
        v = self.r.choice([0, 1, 2, 3, 10])
        return str(v), str(v)

    def bool_e(self, d=2):
        r = self.r
        c = r.random()
        if d <= 0 or c < 0.15:
            if self.vars["bool"] and r.random() < 0.6:
                v = r.choice(self.vars["bool"])
                return v, v
            return r.choice([("true", "True"), ("false", "False")])
        if c < 0.5:
            a, pa = self.int_e(d - 1)
            b, pb = self.int_e(d - 1)
            op = r.choice(["<", ">", "<=", ">=", "==", "!="])
            return f"({a} {op} {b})", f"({pa} {op} {pb})"
        if c < 0.6:
            a, pa = self.str_e(d - 1)
            b, pb = self.str_e(d - 1)
            op = r.choice(["==", "!="])
            return f"({a} {op} {b})", f"({pa} {op} {pb})"
        if c < 0.7:
            a, pa = self.bool_e(d - 1)
            return f"(!{a})", f"(not {pa})"
        if c < 0.78 and self.vars["dict"]:
            v = r.choice(self.vars["dict"])
            k, pk = self.int_e(1)
            return f"يوجد({v}, {k})", f"({pk} in {v})"
        if c < 0.84:
            a, pa = self.float_e(1)
            b, pb = self.float_e(1)
            op = r.choice(["<", ">", "<=", ">="])
            return f"({a} {op} {b})", f"({pa} {op} {pb})"
        a, pa = self.bool_e(d - 1)
        b, pb = self.bool_e(d - 1)
        op, pop = r.choice([("و", "and"), ("او", "or")])
        return f"({a} {op} {b})", f"({pa} {pop} {pb})"

    ARENA = "ساحه_عامه"

    def arena(self, chance=0.25):
        """«, ساحه_عامه» أحياناً: القيمة الجديدة تُحجز من الساحة العامة (تعيش حتى الخروج) بدل الافتراضي."""
        return f", {self.ARENA}" if self.ar.random() < chance else ""

    def join_text(self, parts):
        """دمج أجزاء في نص: parts أزواج (تعبير ميم، هل هو نص). '+' على نصوص، وغير النص محوَّل صراحةً بـ نص(...)."""
        return "(" + " + ".join(text if is_str else f"str({text})" for text, is_str in parts) + ")"

    def lit_str(self):
        v = self.r.choice(WORDS)
        return f'"{v}"', repr(v)

    def str_e(self, d=2):
        r = self.r
        c = r.random()
        if d <= 0 or c < 0.25:
            if self.vars["struct"] and r.random() < 0.2:
                v = r.choice(self.vars["struct"])
                return f"{v}.اسمه", f"{v}.اسمه"
            if self.vars["str"] and r.random() < 0.6:
                v = r.choice(self.vars["str"])
                return v, v
            return self.lit_str()
        if c < 0.5:
            makers = [r.choice([self.str_e, self.str_e, self.int_e, self.bool_e, self.float_e]) for _ in range(r.randint(2, 3))]
            parts = [make(d - 1) for make in makers]
            texts = [(a, make == self.str_e) for (a, _), make in zip(parts, makers)]
            in_arena = self.arena()
            if in_arena:
                return ("دمج_نصوص(" + ", ".join(a for a, _ in texts) + in_arena + ")",
                        "cat(" + ", ".join(p for _, p in parts) + ")")
            return self.join_text(texts), "cat(" + ", ".join(p for _, p in parts) + ")"
        if c < 0.58:
            a, pa = self.int_e(d - 1)
            return f"str({a}{self.arena()})", f"fmt({pa})"
        if c < 0.72:
            s, ps = self.str_e(d - 1)
            a, pa = self.int_e(1)
            if r.random() < 0.5:
                return f"قص({s}, {a}{self.arena()})", f"cut({ps}, {pa})"
            b, pb = self.int_e(1)
            return f"قص({s}, {a}, {b}{self.arena()})", f"cut({ps}, {pa}, {pb})"
        if c < 0.82:
            s, ps = self.str_e(d - 1)
            old = r.choice([w for w in WORDS + SEPS if w])
            new = r.choice(WORDS)
            return f'استبدال({s}, "{old}", "{new}"{self.arena()})', f"{ps}.replace({old!r}, {new!r})"
        if c < 0.9:
            s, ps = self.str_e(d - 1)
            f, pf = r.choice([("حروف_كبيرة", "up"), ("حروف_صغيرة", "low")])
            return f"{f}({s}{self.arena()})", f"{pf}({ps})"
        s, ps = self.str_e(d - 1)
        sep = r.choice(SEPS)
        joiner = r.choice(SEPS + ["-", ""])
        return (f'دمج(تقسيم({s}, "{sep}"{self.arena()}), "{joiner}"{self.arena()})',
                f"{joiner!r}.join({ps}.split({sep!r}))")

    def expr(self, kind, d=2):
        return {"int": self.int_e, "float": self.float_e, "bool": self.bool_e, "str": self.str_e}[kind](d)

    def safe_index(self, container, e, pe):
        n, pn = f"len({container})", f"len({container})"
        return f"((({e}) % {n}) + {n}) % {n}", f"mod(add(mod({pe}, {pn}), {pn}), {pn})"

    # -------- الجمل
    def emit(self, ind, lang, py):
        self.lang.append("    " * ind + lang)
        self.py.append("    " * ind + py)

    def print_stmt(self, ind):
        kinds = [k for k in ("int", "float", "bool", "str") for _ in range(2)]
        args = []
        for _ in range(self.r.randint(1, 3)):
            if self.r.random() < 0.25:
                pool = [v for k in ("list", "dict", "sdict", "struct", "flist", "array") for v in self.vars[k]]
                if pool:
                    v = self.r.choice(pool)
                    args.append((v, v))
                    continue
            args.append(self.expr(self.r.choice(kinds)))
        self.emit(ind, "print(" + ', " ", '.join(a for a, _ in args) + ")", "out(" + ', " ", '.join(p for _, p in args) + ")")

    def new_var(self, ind):
        kind = self.r.choice(["int", "int", "float", "bool", "str", "str", "list", "list", "dict", "sdict",
                              "struct", "flist", "array"])
        if kind == "flist":
            # قائمة[كسر64]: الأعداد الصحيحة في القيمة الحرفية تصير كسوراً
            v = self.name("ر")
            items = [self.r.choice([self.int_small, lambda: self.float_e(0)])() for _ in range(self.r.randint(0, 3))]
            self.emit(ind, f"{v} قائمة[كسر64] = [{', '.join(a for a, _ in items)}]",
                      f"{v} = [float(x) for x in [{', '.join(p for _, p in items)}]]")
            self.vars["flist"].append(v)
            return
        if kind == "array":
            v = self.name("ص")
            n = self.r.randint(1, 4)
            items = [self.int_e(1) for _ in range(n)]
            self.emit(ind, f"{v} مصفوفة[عدد64, {n}] = [{', '.join(a for a, _ in items)}]",
                      f"{v} = [{', '.join(p for _, p in items)}]")
            self.vars["array"].append(v)
            self.array_size[v] = n
            return
        if kind == "struct":
            v = self.name("ه")
            if self.vars["struct"] and self.r.random() < 0.4:
                src = self.r.choice(self.vars["struct"])
                self.emit(ind, f"{v} = {src}", f"{v} = {src}.copy()")      # الهيكل يُنسخ بالقيمة
            else:
                a, pa = self.int_e(1)
                s, ps = self.str_e(1)
                form = self.r.random()
                if form < 0.3:
                    self.emit(ind, f"{v} = سجل()", f'{v} = St("سجل", عدده=0, اسمه="بلا")')
                elif form < 0.6:
                    self.emit(ind, f"{v} = سجل({a})", f'{v} = St("سجل", عدده={pa}, اسمه="بلا")')
                else:
                    self.emit(ind, f"{v} = سجل({a}, {s})", f'{v} = St("سجل", عدده={pa}, اسمه={ps})')
            self.vars["struct"].append(v)
            return
        if kind in ("int", "float", "bool", "str"):
            v = self.name({"int": "ع", "float": "ك", "bool": "م", "str": "ن"}[kind])
            e, pe = self.expr(kind)
            self.emit(ind, f"{v} = {e}", f"{v} = {pe}")
        elif kind == "list":
            v = self.name("ق")
            if self.list_funcs and self.r.random() < 0.25:
                fname = self.r.choice(self.list_funcs)
                arg, parg = (self.r.choice(self.vars["list"]),) * 2 if self.vars["list"] and self.r.random() < 0.7 else ("[]", "[]")
                e, pe = self.int_e(1)
                self.emit(ind, f"{v} = {fname}({arg}, {e})", f"{v} = {fname}({parg}, {pe})")
            elif self.r.random() < 0.3:
                # نوع مصرّح به، والقائمة الفارغة تأخذ نوعها منه
                items = [self.int_e(1) for _ in range(self.r.randint(0, 2))]
                self.emit(ind, f"{v} قائمة[عدد64] = [{', '.join(a for a, _ in items)}]", f"{v} = [{', '.join(p for _, p in items)}]")
            elif self.vars["list"] and self.r.random() < 0.3:
                src = self.r.choice(self.vars["list"])
                if self.r.random() < 0.5:
                    self.emit(ind, f"{v} = {src}", f"{v} = {src}")
                else:
                    self.emit(ind, f"{v} = نسخ({src}{self.arena()})", f"{v} = deep({src})")
            else:
                items = [self.int_e(1) for _ in range(self.r.randint(1, 4))]
                literal = f"[{', '.join(a for a, _ in items)}]"
                if self.arena(0.3):
                    literal = f"قائمة_من({literal}, {self.ARENA})"      # تكبر من الساحة
                self.emit(ind, f"{v} = {literal}", f"{v} = [{', '.join(p for _, p in items)}]")
        elif kind == "dict":
            v = self.name("د")
            if self.r.random() < 0.3:
                self.emit(ind, f"{v} قاموس[عدد64, عدد64] = {{}}", f"{v} = {{}}")
                self.vars[kind].append(v)
                return
            items = self.distinct_keys([(self.int_e(1), self.int_e(1))
                                        for _ in range(self.r.randint(1, 3))])
            literal = f"{{{', '.join(f'{k}: {x}' for (k, _), (x, _) in items)}}}"
            if self.arena(0.3):
                literal = f"نسخ({literal}, {self.ARENA})"        # قاموس يكبر من الساحة
            self.emit(ind, f"{v} = {literal}",
                      f"{v} = {{{', '.join(f'{pk}: {px}' for (_, pk), (_, px) in items)}}}")
        else:
            v = self.name("ذ")
            items = self.distinct_keys([(self.lit_str(), self.int_e(1))
                                        for _ in range(self.r.randint(1, 3))])
            self.emit(ind, f"{v} = {{{', '.join(f'{k}: {x}' for (k, _), (x, _) in items)}}}",
                      f"{v} = {{{', '.join(f'{pk}: {px}' for (_, pk), (_, px) in items)}}}")
        self.vars[kind].append(v)

    @staticmethod
    def distinct_keys(items):
        """
        حرفية قاموس بمفاتيح متمايزة: المفتاح المكرر خطأ ترجمة منذ 0.17.0 (E0269 في warning_policy)،
        والمرجع بايثون يحفظ الأخير وحده فيختلف الناتج أصلاً. المقارنة بنص المفتاح كما يُكتب.
        """
        seen, out = set(), []
        for key, value in items:
            if key[0] in seen:
                continue
            seen.add(key[0])
            out.append((key, value))
        return out

    def mutate(self, ind, in_loop_over=None):
        r = self.r
        choices = []
        for kind in ("int", "float", "bool", "str"):
            if self.vars[kind]:
                choices.append(("assign", kind))
        if self.vars["int"]:
            choices += [("aug", "int")] * 2
        if self.vars["float"]:
            choices.append(("aug", "float"))
        for kind in ("list", "dict", "sdict"):
            if self.vars[kind]:
                choices += [("container", kind)] * 2
        if self.vars["str"]:
            choices.append(("strindex", "str"))
        if self.vars["struct"]:
            choices += [("field", "struct")] * 2
        if self.vars["flist"] and not in_loop_over:
            choices.append(("fappend", "flist"))
        if self.vars["array"]:
            choices += [("array", "array")] * 2
        if not choices:
            return self.print_stmt(ind)
        what, kind = r.choice(choices)
        if what == "fappend":
            v = r.choice(self.vars["flist"])
            e, pe = r.choice([self.int_small, lambda: self.float_e(1)])()
            self.emit(ind, f"append({v}, {e})", f"{v}.append(float({pe}))")
        elif what == "array":
            v = r.choice(self.vars["array"])
            n = self.array_size[v]
            if r.random() < 0.3:
                items = [self.int_e(1) for _ in range(n)]       # إسناد المصفوفة كاملة من قائمة حرفية
                self.emit(ind, f"{v} = [{', '.join(a for a, _ in items)}]", f"{v}[:] = [{', '.join(p for _, p in items)}]")
            else:
                x, px = self.int_e(1)
                i, pi = f"((({x}) % {n}) + {n}) % {n}", f"mod(add(mod({px}, {n}), {n}), {n})"
                e, pe = self.int_e(2)
                self.emit(ind, f"{v}[{i}] = {e}", f"{v}[{pi}] = {pe}")
        elif what == "field":
            v = r.choice(self.vars["struct"])
            c = r.random()
            if c < 0.4:
                e, pe = self.int_e(2)
                self.emit(ind, f"{v}.عدده = {e}", f"{v}.عدده = {pe}")
            elif c < 0.7:
                op, f = r.choice([("+=", "add"), ("-=", "sub"), ("*=", "mul")])
                e, pe = self.int_e(1)
                self.emit(ind, f"{v}.عدده {op} {e}", f"{v}.عدده = {f}({v}.عدده, {pe})")
            else:
                e, pe = self.str_e(1)
                self.emit(ind, f"{v}.اسمه = {e}", f"{v}.اسمه = {pe}")
        elif what == "assign":
            v = r.choice(self.vars[kind])
            e, pe = self.expr(kind)
            if kind == "int":
                v = self.int_target(ind, v)
            self.emit(ind, f"{v} = {e}", f"{v} = {pe}")
        elif what == "aug" and kind == "int":
            v = self.int_target(ind, r.choice(self.vars["int"]))
            if r.random() < 0.7:
                op, f = r.choice([("+=", "add"), ("-=", "sub"), ("*=", "mul")])
                e, pe = self.int_e(2)
                self.emit(ind, f"{v} {op} {e}", f"{v} = {f}({v}, {pe})")
            else:
                op, f = r.choice([("/=", "div"), ("%=", "mod")])
                k = r.choice([2, 3, 7])
                self.emit(ind, f"{v} {op} {k}", f"{v} = {f}({v}, {k})")
        elif what == "aug":
            v = r.choice(self.vars["float"])
            op, f = r.choice([("+=", "add"), ("-=", "sub"), ("*=", "mul")])
            e, pe = self.float_e(1)
            self.emit(ind, f"{v} {op} {e}", f"{v} = {f}({v}, {pe})")
        elif what == "strindex":
            v = r.choice(self.vars["str"])
            e, pe = self.int_e(1)
            i, pi = self.safe_index(v, e, pe)
            self.emit(ind, f"if len({v}) > 0:", f"if len({v}) > 0:")
            self.emit(ind + 1, f"print({v}[{i}])", f"out({v}[{pi}])")
        elif kind == "list":
            v = r.choice(self.vars["list"])
            e, pe = self.int_e(2)
            if r.random() < 0.5 and v != in_loop_over and not in_loop_over:
                self.emit(ind, f"append({v}, {e})", f"{v}.append({pe})")
            else:
                x, px = self.int_e(1)
                i, pi = self.safe_index(v, x, px)
                op = r.choice(["=", "+=", "-="])
                if op == "=":
                    self.emit(ind, f"{v}[{i}] = {e}", f"{v}[{pi}] = {pe}")
                else:
                    f = "add" if op == "+=" else "sub"
                    self.emit(ind, f"{v}[{i}] {op} {e}", f"_i = {pi}; {v}[_i] = {f}({v}[_i], {pe})")
        else:
            v = r.choice(self.vars[kind])
            k, pk = self.int_e(1) if kind == "dict" else self.lit_str()
            c = r.random()
            if in_loop_over:
                c = 0.9
            if c < 0.5:
                e, pe = self.int_e(2)
                self.emit(ind, f"{v}[{k}] = {e}", f"{v}[{pk}] = {pe}")
            elif c < 0.75:
                self.emit(ind, f"if has({v}, {k}):", f"if {pk} in {v}:")
                self.emit(ind + 1, f"احذف({v}, {k})", f"del {v}[{pk}]")
            else:
                self.emit(ind, f"if has({v}, {k}):", f"if {pk} in {v}:")
                self.emit(ind + 1, f"print({v}[{k}])", f"out({v}[{pk}])")

    def block(self, ind, depth, in_loop=False):
        for _ in range(self.r.randint(1, 3)):
            self.stmt(ind, depth, in_loop)

    def stmt(self, ind, depth, in_loop=False):
        r = self.r
        c = r.random()
        if ind == 0 and c < 0.3:
            return self.new_var(ind)
        if c < 0.55 or depth <= 0:
            return self.mutate(ind, in_loop) if r.random() < 0.65 else self.print_stmt(ind)
        if c < 0.75:
            e, pe = self.bool_e()
            self.emit(ind, f"if {e}:", f"if {pe}:")
            self.block(ind + 1, depth - 1, in_loop)
            if r.random() < 0.4:
                e, pe = self.bool_e()
                self.emit(ind, f"غير ذلك اذا {e}:", f"elif {pe}:")
                self.block(ind + 1, depth - 1, in_loop)
            if r.random() < 0.6:
                self.emit(ind, "غير ذلك:", "else:")
                self.block(ind + 1, depth - 1, in_loop)
        elif c < 0.87:
            v = self.name("ل")
            a, b = r.randint(-3, 3), r.randint(-2, 6)
            form = r.random()
            if form < 0.4:
                self.emit(ind, f"for {v} في مدى({max(b, 0)}):", f"for {v} in rng(0, {max(b, 0)}):")
            elif form < 0.7:
                self.emit(ind, f"for {v} في مدى(({a}), ({b})):", f"for {v} in rng({a}, {b}):")
            else:
                s = r.choice([1, 2, 3, -1, -2])
                self.emit(ind, f"for {v} في مدى(({a}), ({b}), ({s})):", f"for {v} in rng({a}, {b}, {s}):")
            self.vars["int"].append(v)
            self.block(ind + 1, depth - 1, True)
            if r.random() < 0.3:
                self.emit(ind + 1, f"if {v} == 1:", f"if {v} == 1:")
                self.emit(ind + 2, *r.choice([("stop", "break"), ("skip", "continue")]))
            self.vars["int"].remove(v)
        elif c < 0.91:
            self.switch(ind, depth, in_loop)
        elif c < 0.96 and (self.vars["list"] or self.vars["dict"]):
            kind = r.choice([k for k in ("list", "dict") if self.vars[k]])
            src = r.choice(self.vars[kind])
            v = self.name("ج")
            self.emit(ind, f"for {v} في {src}:", f"for {v} in {src}:" if kind == "list" else f"for {v} in list({src}.keys()):")
            self.vars["int"].append(v)
            self.block(ind + 1, depth - 1, True)
            self.vars["int"].remove(v)
        else:
            v = self.name("ط")
            n = r.randint(1, 5)
            self.emit(ind, f"{v} = 0", f"{v} = 0")
            self.emit(ind, f"while {v} < {n}:", f"while {v} < {n}:")
            self.emit(ind + 1, f"{v} += 1", f"{v} += 1")
            self.vars["int"].append(v)
            self.counters.add(v)
            self.block(ind + 1, depth - 1, True)
            self.counters.discard(v)
            self.vars["int"].remove(v)

    def int_target(self, ind, v):
        """
        موضع كتابة عدد64: v نفسه، إلا عدّاد «طالما» جارٍ فتُكتب القيمة في «ظل» (يُهيَّأ قبلها). كان المولّد يعدّل العدّاد في
        جسم حلقته (ط -= ...) فلا تنتهي، فتُتخطّى البذرة لبطء مرجعها (32 بذرة حتى 0.8.0). لا سحب من المولّد العشوائي:
        البذور التي لم تكتب في عدّادها برامجها كما هي.
        """
        if v not in self.counters:
            return v
        self.emit(ind, "ظل = 0", "ظل = 0")
        return "ظل"

    def switch(self, ind, depth, in_loop):
        """حالات على عدد صغير أو على نص، بفروع متعددة القيم وفرع افتراضي اختياري."""
        r = self.r
        self.emit(ind, "", "")       # سطر فارغ في الجانبين يبقي الترقيم متطابقاً
        if r.random() < 0.7:
            e, pe = self.int_e(2)
            subject, psubject = f"({e} % 4)", f"mod({pe}, 4)"
            values = [(str(v) if v >= 0 else f"({v})", str(v)) for v in r.sample([-3, -2, -1, 0, 1, 2, 3], r.randint(1, 4))]
        else:
            subject, psubject = self.str_e(1)
            values = [(f'"{w}"', repr(w)) for w in r.sample(WORDS, r.randint(1, 3))]
        # في بايثون: كتلة 'if True' تقابل سطر 'حالات'، وداخلها سلسلة if/elif/else تقابل الفروع
        self.emit(ind, f"match {subject}:", "if True:")
        first = True
        while values:
            group = [values.pop() for _ in range(min(len(values), r.randint(1, 2)))]
            test = f"_s in ({', '.join(p for _, p in group)},)"
            head = f"if (_s := {psubject}) is not None and {test}:" if first else f"elif {test}:"
            self.emit(ind + 1, "case " + " او ".join(a for a, _ in group) + ":", head)
            self.block(ind + 2, depth - 1, in_loop)
            first = False
        if r.random() < 0.6:
            self.emit(ind + 1, "case _:", "else:")
            self.block(ind + 2, depth - 1, in_loop)

    def list_func(self):
        """دالة بأنواع حاويات مصرّح بها: تأخذ قائمة[عدد64] وترجع قائمة[عدد64] جديدة."""
        fname = self.name("ت")
        op, f = self.r.choice([("+", "add"), ("-", "sub"), ("*", "mul")])
        for lang, py in (
            (f"func {fname}(ق قائمة[عدد64], ز عدد64) قائمة[عدد64]:", f"def {fname}(ق, ز):"),
            ("    نتيجة قائمة[عدد64] = []", "    نتيجة = []"),
            ("    for z in q:", "    for ع in ق:"),
            (f"        append(result, (z {op} ز))", f"        نتيجة.append({f}(ع, ز))"),
            ("    return result", "    return نتيجة"),
        ):
            self.lang.append(lang)
            self.py.append(py)
        self.list_funcs.append(fname)

    def func(self):
        fname = self.name("ف")
        argc = self.r.randint(1, 2)
        params = [self.name("و") for _ in range(argc)]
        saved = {k: list(v) for k, v in self.vars.items()}
        self.vars = {k: [] for k in self.vars}
        # الدالة تقرأ الأعداد العامة مباشرة، وتعدّل واحداً منها بعد التصريح بـ 'عام'
        self.vars["int"] = list(params) + list(self.globals)
        self.emit(0, f"func {fname}({', '.join(p + ' i64' for p in params)}) عدد64:", f"def {fname}({', '.join(params)}):")
        if self.globals and self.r.random() < 0.6:
            g = self.r.choice(self.globals)
            e, pe = self.int_e(2)
            op, f = self.r.choice([("+", "add"), ("-", "sub"), ("*", "mul")])
            self.emit(1, f"global {g}", f"global {g}")
            self.emit(1, f"{g} = ({g} {op} {e})", f"{g} = {f}({g}, {pe})")
        if self.r.random() < 0.6:
            e, pe = self.bool_e(2)
            a, pa = self.int_e(2)
            self.emit(1, f"if {e}:", f"if {pe}:")
            self.emit(2, f"return {a}", f"return {pa}")
        a, pa = self.int_e(3)
        self.emit(1, f"return {a}", f"return {pa}")
        self.vars = saved
        self.funcs.append((fname, argc))

    def aug_targets(self):
        """
        إسناد مركّب إلى عنصر قائمة أو قيمة قاموس أو حقل هيكل، وطرفه الأيمن دالة تعدّل الهدف نفسه
        (وقد تكبّر الحاوية أو تحذف المفتاح): العنصر يُقرأ قبل الاستدعاء والنتيجة تُكتب بعده.
        القسم يُلحق بآخر البرنامج وله مولّد عشوائي خاص، فلا يغيّر ما تولّده البذور قبله.
        """
        main_r, self.r = self.r, random.Random(self.seed * 7919 + 17)
        r = self.r
        try:
            lst, dct, rec, fname, p = (self.name(x) for x in ("عق", "عد", "عه", "عف", "و"))
            keys = ['"ا"', '"ب"']
            items = [self.lit_int() for _ in range(3)]
            self.emit(0, f"{lst} قائمة[عدد64] = [{', '.join(a for a, _ in items)}]", f"{lst} = [{', '.join(b for _, b in items)}]")
            vals = [self.lit_int() for _ in keys]
            self.emit(0, f"{dct} قاموس[نص, عدد64] = {{{', '.join(k + ': ' + a for k, (a, _) in zip(keys, vals))}}}",
                      f"{dct} = {{{', '.join(k + ': ' + b for k, (_, b) in zip(keys, vals))}}}")
            a, pa = self.lit_int()
            self.emit(0, f'{rec} = سجل({a}, "س")', f'{rec} = St("سجل", عدده={pa}, اسمه="س")')

            saved = {k: list(v) for k, v in self.vars.items()}
            self.vars = {k: [] for k in self.vars}
            self.vars["int"] = [p] + list(self.globals)
            self.emit(0, f"func {fname}({p} عدد64) عدد64:", f"def {fname}({p}):")
            self.emit(1, f"global {lst}, {dct}, {rec}", f"global {lst}, {dct}, {rec}")
            for _ in range(r.randint(1, 4)):
                c = r.random()
                e, pe = self.int_e(1)
                if c < 0.3:
                    i = r.randrange(3)
                    self.emit(1, f"{lst}[{i}] = {e}", f"{lst}[{i}] = {pe}")
                elif c < 0.5:
                    n = r.choice([1, 5, 40, 300])       # يكفي لتحريك مخزن القائمة
                    self.emit(1, f"for z in range({n}):", f"for ع in rng(0, {n}):")
                    self.emit(2, f"append({lst}, {e})", f"{lst}.append({pe})")
                elif c < 0.65:
                    k = r.choice(keys)
                    self.emit(1, f"{dct}[{k}] = {e}", f"{dct}[{k}] = {pe}")
                elif c < 0.75:
                    k = r.choice(keys)
                    self.emit(1, f"if has({dct}, {k}):", f"if {k} in {dct}:")
                    self.emit(2, f"احذف({dct}, {k})", f"del {dct}[{k}]")
                elif c < 0.85:
                    n = r.choice([3, 30])               # مفاتيح جديدة تكبّر مخزن القاموس
                    self.emit(1, f"for z in range({n}):", f"for ع in rng(0, {n}):")
                    key = self.join_text([('"م"', True), ("ع", False)])
                    self.emit(2, f'{dct}[{key}] = {e}', f'{dct}[cat("م", ع)] = {pe}')
                else:
                    self.emit(1, f"{rec}.عدده = {e}", f"{rec}.عدده = {pe}")
            e, pe = self.int_e(2)
            self.emit(1, f"return {e}", f"return {pe}")
            self.vars = saved

            for _ in range(r.randint(2, 5)):
                arg, parg = self.int_e(1)
                call, pcall = f"{fname}({arg})", f"{fname}({parg})"
                if r.random() < 0.25:
                    k = r.choice([2, 3, 7])
                    op, f = r.choice([("/=", "div"), ("%=", "mod")])
                    rhs, prhs = f"({call} * 0 + {k})", f"add(mul({pcall}, 0), {k})"
                else:
                    op, f = r.choice([("+=", "add"), ("-=", "sub"), ("*=", "mul")])
                    rhs, prhs = call, pcall
                c = r.random()
                if c < 0.4:
                    i = r.randrange(3)
                    self.emit(0, f"{lst}[{i}] {op} {rhs}", f"{lst}[{i}] = {f}({lst}[{i}], {prhs})")
                elif c < 0.7:
                    k = r.choice(keys)
                    x, px = self.lit_int()
                    self.emit(0, f"{dct}[{k}] = {x}", f"{dct}[{k}] = {px}")
                    self.emit(0, f"{dct}[{k}] {op} {rhs}", f"{dct}[{k}] = {f}({dct}[{k}], {prhs})")
                else:
                    self.emit(0, f"{rec}.عدده {op} {rhs}", f"{rec}.عدده = {f}({rec}.عدده, {prhs})")
            for v in (lst, dct):
                self.emit(0, f"print({v})", f"out({v})")
            self.emit(0, f"print({rec}.عدده)", f"out({rec}.عدده)")
        finally:
            self.r = main_r

    def text_features(self):
        """
        ترتيب النصوص (بنقاط الترميز، وهو ترتيب بايثون نفسه)، لكل على حروف نص، والأرقام الهندية في عدد() و كسر().
        القسم يُلحق بآخر البرنامج وله مولّد عشوائي خاص، فلا يغيّر ما تولّده البذور قبله.
        """
        main_r, self.r = self.r, random.Random(self.seed * 15485863 + 5)
        r = self.r
        try:
            hindi = "٠١٢٣٤٥٦٧٨٩"
            for _ in range(r.randint(2, 5)):
                c = r.random()
                if c < 0.35:
                    a, pa = self.str_e(1)
                    b, pb = self.str_e(1)
                    op = r.choice(["<", ">", "<=", ">="])
                    self.emit(0, f'print({a} {op} {b}, " ", {b} {op} {a})', f'out({pa} {op} {pb}, " ", {pb} {op} {pa})')
                elif c < 0.7:
                    text, ptext = self.str_e(1)
                    count, built, letter = self.name("عد"), self.name("مبني"), self.name("حر")
                    target = r.choice(list("ابتمXyabc ,9"))
                    self.emit(0, f"{count} = 0", f"{count} = 0")
                    self.emit(0, f'{built} = ""', f'{built} = ""')
                    self.emit(0, f"for {letter} في {text}:", f"for {letter} in {ptext}:")
                    self.emit(1, f"if {letter} == '{target}':", f"if {letter} == '{target}':")
                    self.emit(2, f"{count} += 1", f"{count} += 1")
                    if r.random() < 0.3:
                        self.emit(2, "skip", "continue")
                    joined = self.join_text([('""', True), (letter, False), (built, True)])
                    self.emit(1, f'{built} = {joined}', f"{built} = cat({letter}, {built})")
                    self.emit(0, f'print({count}, " ", {built})', f'out({count}, " ", {built})')
                else:
                    value = r.choice([0, 7, 45, 1203, 99999])
                    digits = "".join(hindi[int(d)] if r.random() < 0.8 else d for d in str(value))
                    e, pe = self.int_e(1)
                    if r.random() < 0.6:
                        sign = r.choice(["", "-"])
                        # النص رقم صحيح دائماً: والا لا تُستعمل، والبذرة تفحص المسار الناجح لـ !عدد
                        self.emit(0, f'print((parse("{sign}{digits}", عدد64) والا 0) + {e})', f'out(add(int("{sign}{digits}"), {pe}))')
                    else:
                        frac = hindi[r.randrange(10)] + hindi[5]
                        self.emit(0, f'print(parse("{digits}.{frac}", كسر64) والا 0.0)', f'out(float("{digits}.{frac}"))')
        finally:
            self.r = main_r

    def dict_features(self):
        """
        قاموس عبر عتباته: إدراج يتجاوز القاموس الصغير والتوسعات، حذف يترك شواهد، إعادة إدراج (تذهب إلى الآخر)،
        جولات إدراج وحذف تستدعي الرصّ، ثم مرور وطباعة ونسخ. المرجع قاموس بايثون: ترتيبه ترتيب الإدراج بالقواعد
        نفسها. القسم يُلحق بآخر البرنامج وله مولّد عشوائي خاص، فلا يغيّر ما تولّده البذور قبله.
        """
        main_r, self.r = self.r, random.Random(self.seed * 32452843 + 7)
        r = self.r
        try:
            for _ in range(r.randint(1, 2)):
                text_keys = r.random() < 0.5
                d, i, k = self.name("قج"), self.name("عج"), self.name("مج")
                step = r.choice([1, 1, 3, 16, 64, 1024])        # مضاعفات قوة اثنين: مفاتيح تتصادم خاناتها بلا مازج

                def key(var):
                    if text_keys:
                        return self.join_text([('"م"', True), (var, False)]), f'cat("م", {var})'
                    return f"{var} * {step}", f"{var} * {step}"

                self.emit(0, f"{d} قاموس[{'نص' if text_keys else 'i64'}, عدد64] = {{}}", f"{d} = {{}}")
                for turn in range(r.randint(2, 5)):
                    c = 0.0 if turn == 0 else r.random()        # الجولة الأولى إدراج: الحذف بعده يجد ما يحذفه
                    low = r.randint(0, 20)
                    high = low + r.choice([1, 3, 7, 8, 9, 15, 16, 17, 33, 70])
                    lang_key, py_key = key(i)
                    if c < 0.45:
                        self.emit(0, f"for {i} في مدى({low}, {high}):", f"for {i} in rng({low}, {high}):")
                        add = r.randint(0, 9)
                        self.emit(1, f"{d}[{lang_key}] = {i} + {add}", f"{d}[{py_key}] = {i} + {add}")
                    elif c < 0.85:
                        every = r.choice([1, 2, 3])
                        self.emit(0, f"for {i} في مدى({low}, {high}):", f"for {i} in rng({low}, {high}):")
                        self.emit(1, f"if {i} % {every} == 0 و يوجد({d}, {lang_key}):",
                                  f"if {i} % {every} == 0 and {py_key} in {d}:")
                        self.emit(2, f"احذف({d}, {lang_key})", f"del {d}[{py_key}]")
                    else:
                        copy = self.name("نج")
                        self.emit(0, f"{copy} = نسخ({d})", f"{copy} = deep({d})")
                        self.emit(0, f"print({copy})", f"out({copy})")
                    self.emit(0, f"print(len({d}))", f"out(len({d}))")
                self.emit(0, f"for {k} في {d}:", f"for {k} in list({d}):")
                self.emit(1, f'print({k}, "=", {d}[{k}])', f'out({k}, "=", {d}[{k}])')
                self.emit(0, f"print({d})", f"out({d})")
        finally:
            self.r = main_r

    def pointers(self):
        """
        قسم المؤشرات: خانات أعداد بأسماء متعددة، قائمة مرتبطة، مؤشرات في قائمة، مؤشر إلى قائمة، دوال
        تأخذ مؤشراً وترجعه، نسخ() عند المؤشر، و حرر. المولّد يتتبع حالة كل اسم (حي، فارغ، معلّق بعد تحرير
        خانته باسم آخر) فلا يفك ولا يحرر اسماً معلّقاً: البرنامج معرَّف السلوك في الوضع العادي. وفي بعض
        البذور خطأ واحد معرَّف في آخر القسم (فك فارغ، حرر فارغ، استعمال الاسم بعد تحريره).
        القسم يُلحق بآخر البرنامج وله مولّد عشوائي خاص، فلا يغيّر ما تولّده البذور قبله.
        """
        main_r, self.r = self.r, random.Random(self.seed * 104729 + 71)
        r = self.r
        try:
            node, inc, box = (self.name(x) for x in ("عقده", "زد", "صندوق"))
            for line in (f"struct {node}:", "    قيمه عدد64", f"    التالي مؤشر[{node}] = لاشيء", "    وسوم قائمة[عدد64] = []"):
                self.lang.append(line)
                self.py.append("")
            self.emit(0, f"func {inc}(م مؤشر[عدد64], ك عدد64) عدد64:", f"def {inc}(م, ك):")
            self.emit(1, "deref(m) = deref(m) + k", "cell(م).v = add(cell(م).v, ك)")
            self.emit(1, "return deref(m)", "return cell(م).v")
            self.emit(0, f"func {box}(ق عدد64) مؤشر[عدد64]:", f"def {box}(ق):")
            self.emit(1, "return new(q * 2)", "return new(mul(ق, 2))")

            state = {}              # اسم مؤشر العدد -> ("حي", رقم الخانة) | ("فارغ",) | ("معلّق", رقم الخانة)
            cells = [0]

            def alive(v): return state[v][0] == "حي"
            def names(pred): return [v for v in state if pred(v)]

            def fresh(value_lang, value_py, typed):
                v = self.name("مؤ")
                decl = f"{v} مؤشر[عدد64]" if typed else v
                self.emit(0, f"{decl} = {value_lang}", f"{v} = {value_py}")
                return v

            def new_cell():
                e, pe = self.int_e(1)
                if r.random() < 0.3:
                    v = fresh(f"{box}({e})", f"{box}({pe})", r.random() < 0.5)
                else:
                    v = fresh(f"new({e})", f"new({pe})", r.random() < 0.5)
                cells[0] += 1
                state[v] = ("حي", cells[0])
                return v

            head, cur, old, total = (self.name(x) for x in ("راس", "حالي", "قديم", "مجموع"))
            self.emit(0, f"{head} مؤشر[{node}] = لاشيء", f"{head} = None")
            self.emit(0, f"{old} مؤشر[{node}] = لاشيء", f"{old} = None")
            length = 0
            plist = self.name("قم")
            self.emit(0, f"{plist} قائمة[مؤشر[عدد64]] = []", f"{plist} = []")
            in_list = []            # أرقام خانات عناصر القائمة (None للفارغ)
            lcell = self.name("مق")
            items = [self.lit_int() for _ in range(2)]
            self.emit(0, f"{lcell} مؤشر[قائمة[عدد64]] = جديد([{', '.join(a for a, _ in items)}])",
                      f"{lcell} = new([{', '.join(b for _, b in items)}])")
            new_cell()

            for _ in range(r.randint(10, 22)):
                c = r.random()
                live = names(alive)
                if c < 0.10 or not live:
                    new_cell()
                elif c < 0.18:                                  # اسم آخر للخانة نفسها (أو نسخ اسم معلّق/فارغ)
                    src = r.choice(list(state))
                    v = fresh(src, src, state[src][0] == "فارغ" or r.random() < 0.3)
                    state[v] = state[src]
                elif c < 0.34:                                  # كتابة عبر محتوى
                    v = r.choice(live)
                    e, pe = self.int_e(1)
                    if r.random() < 0.5:
                        self.emit(0, f"deref({v}) = {e}", f"cell({v}).v = {pe}")
                    else:
                        op, f = r.choice([("+=", "add"), ("-=", "sub"), ("*=", "mul")])
                        self.emit(0, f"deref({v}) {op} {e}", f"cell({v}).v = {f}(cell({v}).v, {pe})")
                elif c < 0.44:                                  # قراءة ومقارنة بالهوية وطباعة المؤشر نفسه
                    # المقارنة مع اسم غير معلّق فقط: عنوان خانة محرَّرة قد يُعاد لخانة جديدة، فمقارنته بلا معنى
                    v, other = r.choice(live), r.choice(names(lambda x: state[x][0] != "معلّق"))
                    self.emit(0, f'print(deref({v}), " ", {v} == {other}, " ", {other} != لاشيء, " ", {other})',
                              f'out(cell({v}).v, " ", {v} is {other}, " ", {other} is not None, " ", {other})')
                elif c < 0.50:                                  # دالة تعدّل الخانة
                    v = r.choice(live)
                    e, pe = self.int_e(1)
                    self.emit(0, f"print({inc}({v}, {e}))", f"out({inc}({v}, {pe}))")
                elif c < 0.56:                                  # فحص الفراغ قبل الفك (اسم حي أو فارغ)
                    v = r.choice(names(lambda x: state[x][0] != "معلّق"))
                    self.emit(0, f"if {v} != لاشيء:", f"if {v} is not None:")
                    self.emit(1, f"print(deref({v}))", f"out(cell({v}).v)")
                elif c < 0.62:                                  # حرر: الاسم يصير فارغاً، وبقية أسماء الخانة معلّقة
                    v = r.choice(live)
                    cid = state[v][1]
                    self.emit(0, f"free({v})", f"free({v}); {v} = None")
                    for other in state:
                        if state[other] == ("حي", cid):
                            state[other] = ("معلّق", cid)
                    state[v] = ("فارغ",)
                elif c < 0.66:
                    v = r.choice(list(state))
                    self.emit(0, f"{v} = لاشيء", f"{v} = None")
                    state[v] = ("فارغ",)
                elif c < 0.74:                                  # مؤشرات في قائمة
                    v = r.choice(list(state))
                    self.emit(0, f"append({plist}, {v})", f"{plist}.append({v})")
                    in_list.append(state[v])
                elif c < 0.80:
                    if in_list and all(st[0] != "معلّق" and (st[0] == "فارغ" or ("حي", st[1]) in state.values())
                                       for st in in_list):
                        self.emit(0, f"for z in {plist}:", f"for ع in {plist}:")
                        self.emit(1, "if z != nil:", "if ع is not None:")
                        self.emit(2, "deref(z) += 1", "cell(ع).v = add(cell(ع).v, 1)")
                    self.emit(0, f"print({plist}, طول({plist}))", f"out({plist}, len({plist}))")
                elif c < 0.88:                                  # القائمة المرتبطة: إضافة في الرأس
                    e, pe = self.int_e(1)
                    self.emit(0, f"{head} = جديد({node}({e}, {head}))",
                              f'{head} = new(St("{node}", قيمه={pe}, التالي={head}, وسوم=[]))')
                    length += 1
                elif c < 0.94:                                  # مرور: جمع، تعديل عبر الفك التلقائي، قائمة داخل العقدة
                    k = r.choice([1, 2, 5])
                    self.emit(0, f"{cur} = {head}", f"{cur} = {head}")
                    self.emit(0, f"{total} = 0", f"{total} = 0")
                    self.emit(0, f"while {cur} != لاشيء:", f"while {cur} is not None:")
                    self.emit(1, f"{total} += {cur}.قيمه", f"{total} = add({total}, cell({cur}).v.قيمه)")
                    self.emit(1, f"{cur}.قيمه -= {k}", f"cell({cur}).v.قيمه = sub(cell({cur}).v.قيمه, {k})")
                    self.emit(1, f"append({cur}.وسوم, {k})", f"cell({cur}).v.وسوم.append({k})")
                    self.emit(1, f"{cur} = {cur}.التالي", f"{cur} = cell({cur}).v.التالي")
                    self.emit(0, f'print({total}, " ", {head} == لاشيء)', f'out({total}, " ", {head} is None)')
                else:                                           # حذف الرأس وتحريره، ثم نسخ الرأس الجديد
                    self.emit(0, f"if {head} != لاشيء:", f"if {head} is not None:")
                    self.emit(1, f"{old} = {head}", f"{old} = {head}")
                    self.emit(1, f"{head} = {head}.التالي", f"{head} = cell({head}).v.التالي")
                    self.emit(1, f"free({old})", f"free({old}); {old} = None")
                    self.emit(0, f"if {head} != لاشيء:", f"if {head} is not None:")
                    copy_v, deep_v = self.name("نس"), self.name("نع")
                    self.emit(1, f"{copy_v} = محتوى({head})", f"{copy_v} = cell({head}).v.copy()")
                    self.emit(1, f"{deep_v} = نسخ({copy_v})", f"{deep_v} = deep({copy_v})")
                    self.emit(1, f"append({deep_v}.وسوم, 9)", f"{deep_v}.وسوم.append(9)")
                    self.emit(1, f"append({copy_v}.وسوم, 8)", f"{copy_v}.وسوم.append(8)")
                    self.emit(1, f"{copy_v}.قيمه = 0", f"{copy_v}.قيمه = 0")
                    self.emit(1, f'print(deref({head}), " ", {copy_v}, " ", {deep_v}, " ", {deep_v}.التالي == {head}.التالي)',
                              f'out(cell({head}).v, " ", {copy_v}, " ", {deep_v}, " ", {deep_v}.التالي is cell({head}).v.التالي)')
                    length = max(0, length - 1)
                if r.random() < 0.2:                            # مؤشر إلى قائمة: الخانة تحمل مرجع القائمة
                    e, pe = self.int_e(1)
                    if r.random() < 0.6:
                        self.emit(0, f"append(deref({lcell}), {e})", f"cell({lcell}).v.append({pe})")
                    else:
                        self.emit(0, f"deref({lcell}) = [{e}]", f"cell({lcell}).v = [{pe}]")
                    self.emit(0, f"print(deref({lcell}))", f"out(cell({lcell}).v)")

            for v in state:
                self.emit(0, f"print({v})", f"out({v})")
            self.emit(0, f"print({plist}, {head})", f"out({plist}, {head})")
            if self.mem_bug in ("قائمة", "قاموس", "نص"):
                # استعمال قائمة أو قاموس أو نص بعد تحريره عبر اسم آخر (0.10.0): غير معرَّف بلا كاشف، ويكشفه الكاشف
                a, b2 = self.name("خا"), self.name("خب")
                e, pe = self.int_e(1)
                if self.mem_bug == "قائمة":
                    self.emit(0, f"{a} = [{e}, 2]", f"{a} = [{pe}, 2]")
                    use, kind = f"print({b2}[0])", "استعمال_حاوية"
                elif self.mem_bug == "قاموس":
                    self.emit(0, f'{a} قاموس[نص, عدد64] = {{"ك": {e}}}', f'{a} = {{"ك": {pe}}}')
                    use, kind = f"print(len({b2}))", "استعمال_حاوية"
                else:
                    self.emit(0, f'{a} = دمج_نصوص("س", {e})', f'{a} = cat("س", {pe})')
                    use, kind = f'print({b2}, "!")', "استعمال_نص"
                self.emit(0, f"{b2} = {a}", f"{b2} = {a}")
                self.emit(0, f"print({b2})", f"out({b2})")
                self.emit(0, f"free({a})", f"{a} = None")
                self.emit(0, 'print("قبل خطأ الذاكرة")', 'out("قبل خطأ الذاكرة")')
                self.emit(0, use, f'_mem_error.append("{kind}"); raise RuntimeErrorExit("{kind}")')
                self.emit(0, 'print("لا يُطبع")', 'out("لا يُطبع")')
            elif self.mem_bug:
                # خطأ ذاكرة عبر اسم آخر: غير معرَّف في الوضع العادي، ويكشفه --debug-mem دائماً
                a, b2 = self.name("خا"), self.name("خب")
                e, pe = self.int_e(1)
                self.emit(0, f"{a} = جديد({e})", f"{a} = new({pe})")
                self.emit(0, f"{b2} = {a}", f"{b2} = {a}")
                self.emit(0, f"print(deref({b2}))", f"out(cell({b2}).v)")
                self.emit(0, f"free({a})", f"free({a}); {a} = None")
                self.emit(0, 'print("قبل خطأ الذاكرة")', 'out("قبل خطأ الذاكرة")')
                if self.mem_bug == "مزدوج":
                    self.emit(0, f"free({b2})", f"free({b2})")
                elif self.mem_bug == "قراءة":
                    self.emit(0, f"print(deref({b2}))", f"out(cell({b2}).v)")
                else:
                    self.emit(0, f"deref({b2}) += 1", f"cell({b2}).v = add(cell({b2}).v, 1)")
                self.emit(0, 'print("لا يُطبع")', 'out("لا يُطبع")')
            # خطأ واحد معرَّف السلوك في الوضع العادي (رمز 3): يُقارن ما طُبع قبله ورمز الخروج
            elif r.random() < 0.15:
                empty = names(lambda x: state[x][0] == "فارغ")
                live = names(alive)
                kind = r.choice(["فك", "حرر", "بعد_حرر"])
                if kind == "بعد_حرر" and live:
                    v = live[0]
                    self.emit(0, f"free({v})", f"free({v}); {v} = None")
                    self.emit(0, f"print(deref({v}))", f"out(cell({v}).v)")
                elif kind == "حرر" and empty:
                    self.emit(0, f"free({empty[0]})", f"free({empty[0]})")
                elif empty:
                    self.emit(0, f"deref({empty[0]}) += 1", f"cell({empty[0]}).v = add(cell({empty[0]}).v, 1)")
        finally:
            self.r = main_r

    def errors_enums_allocators(self):
        """
        (0.8.0) قسم معالجة الأخطاء والتعداد والمخصصات: دالة !عدد64 تفشل بخطأين معرَّفين، والا بقيمة وبكتلة تطبع الخطأ،
        وجرّب يمرّر الخطأ ومعه خاتمه_عند_خطأ؛ وتعداد في لون(ن) والا، ولكل عليه، ومفتاح قاموس منه، وحالات مكتملة؛ وساحة
        لمرحلة تُعاد بخاتمه، ونص يُحرَّر بخاتمه حرر. المرجع: MeemErr وorelse في المقدمة، والتعداد أسماء أعضائه.
        """
        r = self.er
        lang, py = [], []
        limit = r.randint(20, 80)
        check, combo, label = self.name("فحص"), self.name("مركب"), self.name("وسم")
        low, high = "قيمة_سالبة", "قيمة_كبيرة"
        self.check_name = check
        lang += ["اخطاء:", f"    {low}", f"    {high}",
                 f"func {check}(س عدد64) !عدد64:", "    if x < 0:", f"        return error.{low}",
                 f"    if x > {limit}:", f"        return error.{high}", "    return x * 2"]
        py += [f"def {check}(س):", "    if س < 0:", f"        raise MeemErr({low!r})", f"    if س > {limit}:",
               f"        raise MeemErr({high!r})", "    return mul(س, 2)"]
        step = r.randint(1, 9)
        lang += [f"func {combo}(س عدد64) !عدد64:", '    خاتمه_عند_خطأ اطبع("تراجع ", س)', f"    ا = جرّب {check}(س)",
                 f"    ب = جرّب {check}(س - {step})", "    return a + b"]
        py += [f"def {combo}(س):", "    try:", f"        ا = {check}(س)", f"        ب = {check}(sub(س, {step}))",
               "        return add(ا, ب)", "    except MeemErr:", '        out("تراجع ", س)', "        raise"]
        for _ in range(r.randint(2, 4)):
            arg = r.randint(-5, limit + 10)
            v = self.name("ن")
            kind = r.random()
            if kind < 0.4:
                d = r.randint(-9, 9)
                lang.append(f"{v} = {check}({arg}) والا {d}")
                py.append(f"{v} = orelse(lambda: {check}({arg}), {d})")
            elif kind < 0.7:
                lang += [f"{v} = {check}({arg}) والا خ:", '    print("خطأ: ", e)', "    0"]
                py += ["try:", f"    {v} = {check}({arg})", "except MeemErr as e_:", '    out("خطأ: ", e_.name)',
                       f"    {v} = 0"]
            else:
                lang.append(f"{v} = {combo}({arg}) والا -1")
                py.append(f"{v} = orelse(lambda: {combo}({arg}), -1)")
            lang.append(f"print({v})")
            py.append(f"out({v})")

        # التعداد
        enum, pick, table = self.name("جهة"), self.name("ل"), self.name("عد")
        members = r.sample(["شمال", "جنوب", "شرق", "غرب", "وسط"], r.randint(2, 5))
        lang += [f"enum {enum}:"] + [f"    {m}" for m in members]
        lang += [f"func {label}(ل {enum}) نص:", "    match l:", f"        case {enum}.{members[0]}:",
                 '            return "اول"', "        case " + " او ".join(f"{enum}.{m}" for m in members[1:]) + ":",
                 '            return "غيره"']
        py += [f"def {label}(ل):", f"    return 'اول' if ل == {members[0]!r} else 'غيره'"]
        index, fallback, factor = r.randint(-2, len(members) + 1), r.choice(members), r.randint(2, 9)
        lang.append(f"{pick} = {enum}({index}) والا {enum}.{fallback}")
        py.append(f"{pick} = {members!r}[{index}] if 0 <= {index} < {len(members)} else {fallback!r}")
        lang.append(f'print({pick}, " ", {label}({pick}), " ", عدد64({pick}))')
        py.append(f'out({pick}, " ", {label}({pick}), " ", {members!r}.index({pick}))')
        each = self.name("ي")
        lang += [f"{table} قاموس[{enum}, عدد64] = {{}}", f"for {each} في {enum}:", f"    {table}[{each}] = عدد64({each}) * {factor}",
                 f'print({table}, " ", {table}[{pick}])']
        py += [f"{table} = {{}}", f"for {each} in {members!r}:", f"    {table}[{each}] = {members!r}.index({each}) * {factor}",
               f'out({table}, " ", {table}[{pick}])']

        # المخصصات وحرر
        stage, piece = self.name("مرحلة"), self.name("ت")
        size, count = r.randint(0, 12), r.randint(1, 4)
        lang += [f"func {stage}(ن عدد64) عدد64:", "    س = ساحة(النظام)", "    closure reset(x)", "    ق = قائمة_من([1, 2, 3], س)",
                 "    for i in range(0, n):", "        append(q, i * 2)", "    مجموع = 0", "    for z in q:",
                 "        مجموع += ع", "    return total", f"print({stage}({size}))"]
        py += [f"def {stage}(ن):", "    return 6 + sum(mul(ي, 2) for ي in rng(0, ن))", f"out({stage}({size}))"]
        turn = self.name("ي")
        lang += [f"for {turn} في مدى(0, {count}):", f'    {piece} = "قطعة " + نص({turn})', f"    closure free({piece})",
                 f'    print({piece}, " ", طول({piece}))']
        py += [f"for {turn} in rng(0, {count}):", f'    {piece} = cat("قطعة ", {turn})', f'    out({piece}, " ", len({piece}))']
        # صيغ النصوص (0.8.0): \r و\xHH و\uHHHH، وبايثون يقرؤها بالمعنى نفسه
        text = self.name("صيغ")
        pieces = [r.choice(["\\r", "\\x41", "\\x7a", "\\u0628", "\\u00e9", "\\u0645", "س", "\\n", "\\t"])
                  for _ in range(r.randint(2, 5))]
        literal = '"' + "".join(pieces) + '"'
        lang += [f"{text} = {literal}", f'print(len({text}), " ", {text} == {literal}, " ", يحوي({text}, "\\r"), " ", {text})']
        py += [f"{text} = {literal}", f'out(len({text}), " ", {text} == {literal}, " ", "\\r" in {text}, " ", {text})']
        self.lang += lang
        self.py += py

    def optional_and_error_context(self):
        """
        (0.11.0) النوع الاختياري: دالة ترجع عدد64؟ (أول عنصر فوق حدّ، أو لاشيء)، والطباعة، والتضييق بـ اذا، والا بديل،
        ونص؟ يبدأ لاشيء. وسياق الخطأ: غلاف يحوّل الخطأ بـ «بسبب ... مع»، واطبع(خ) الكاملة، وحالات بلا حاله _ على مجموعة
        معروفة. المرجع: None، وMeemErr(الاسم، الرسالة، السبب).
        """
        r = self.qr
        lang, py = [], []
        find = self.name("اول_فوق")
        lang += [f"func {find}(ق قائمة[عدد64], ح عدد64) عدد64؟:", "    for z in q:", "        if z > hh:", "            return z",
                 "    return nil"]
        py += [f"def {find}(ق, ح):", "    return next((ع for ع in ق if ع > ح), None)"]
        for _ in range(r.randint(2, 4)):
            items = [r.randint(-20, 20) for _ in range(r.randint(0, 5))]
            limit = r.randint(-25, 25)
            v = self.name("ك")
            lang.append(f"{v} = {find}({items}, {limit})")
            py.append(f"{v} = {find}({items}, {limit})")
            form = r.random()
            if form < 0.35:
                lang += [f"if {v} != لاشيء:", f"    print({v} * 3, \" \", {v} == لاشيء)", "غير ذلك:", f"    print(\"no thing\", {v})"]
                py += [f"if {v} is not None:", f"    out(mul({v}, 3), \" \", {v} is None)", "else:", f"    out(\"لا شيء\", {v})"]
            elif form < 0.7:
                d = r.randint(-9, 9)
                lang.append(f"print({v} iferr {d}, \" \", {v})")
                py.append(f"out({d} if {v} is None else {v}, \" \", {v})")
            else:
                lang += [f"if {v} == لاشيء:", f"    {v} = {limit}", f"print({v} + 1)"]
                py += [f"if {v} is None:", f"    {v} = {limit}", f"out(add({v}, 1))"]
        text = self.name("نص_او")
        word = r.choice(WORDS)
        lang += [f"{text} نص؟ = لاشيء", f"print({text}, \" \", طول({text} iferr \"\"))"]
        py += [f"{text} = None", f"out({text}, \" \", len({text} if {text} is not None else \"\"))"]
        if r.random() < 0.5:
            lang += [f"{text} = \"{word}\"", f"if {text} != لاشيء:", f"    print(len({text}), \" \", {text})"]
            py += [f"{text} = \"{word}\"", f"if {text} is not None:", f"    out(len({text}), \" \", {text})"]

        # سياق الخطأ ومجموعاته: الغلاف يحوّل كل خطأ إلى قيمة_كبيرة سببها الأصل
        check = self.check_name
        wrap = self.name("غلاف")
        lang += [f"func {wrap}(س عدد64) !عدد64:", f"    return {check}(س) والا خ:",
                 "        return error.value_big from e with \"and \", x"]
        py += [f"def {wrap}(س):", "    try:", f"        return {check}(س)", "    except MeemErr as e_:",
               "        raise MeemErr(\"قيمة_كبيرة\", cat(\"عند \", س), e_)"]
        for _ in range(r.randint(1, 3)):
            arg = r.randint(-6, 90)
            v = self.name("خن")
            if r.random() < 0.5:
                lang += [f"{v} = {wrap}({arg}) والا خ:", '    print("سياق: ", e, " | ", error_name(e))', "    0"]
                py += ["try:", f"    {v} = {wrap}({arg})", "except MeemErr as e_:",
                       '    out("سياق: ", e_, " | ", e_.name)', f"    {v} = 0"]
            else:
                lang += [f"{v} = {check}({arg}) والا خ:", "    match e:", "        case error.value_salba:", "            -1",
                         "        case error.value_big:", "            -2"]
                py += ["try:", f"    {v} = {check}({arg})", "except MeemErr as e_:",
                       f"    {v} = -1 if e_.name == \"قيمة_سالبة\" else -2"]
            lang.append(f"print({v})")
            py.append(f"out({v})")
        self.lang += lang
        self.py += py

    def unions_and_generics(self):
        """
        (0.15.0 و0.16.0) الاتحاد الموسوم والمعمَّم: تعداد بحمولة يُبنى ويُفكّ بـ'حالات' بالربط؛ وهيكل معمَّم
        يُبنى بالاستنتاج وبمعاملات صريحة بأكثر من نوع؛ وتعداد معمَّم بنسختين. المرجع يحاكي الحمولة بصف
        (اسم العضو، حقوله) و'حالات' بالربط على عناصره، والهيكل بالصنف St.
        """
        r = self.tr
        lang, py = [], []

        # الاتحاد الموسوم: عضوان بحمولة وعضو بلا حمولة
        shape, area = self.name("شكل"), self.name("قياس")
        side, w, h = r.randint(1, 9), r.randint(1, 9), r.randint(1, 9)
        lang += [f"enum {shape}:", "    مربع(ضلع عدد64)", "    مستطيل(عرض عدد64, طول عدد64)", "    نقطة",
                 f"func {area}(ش {shape}) عدد64:", "    match sh:", "        case " + shape + ".مربع(ض):",
                 "            return w * w", "        case " + shape + ".مستطيل(ع, ط):", "            return z * t",
                 "        case " + shape + ".نقطة:", "            return 0"]
        py += [f"def {area}(ش):", "    if ش[0] == 'مربع':", "        return mul(ش[1], ش[1])",
               "    if ش[0] == 'مستطيل':", "        return mul(ش[1], ش[2])", "    return 0"]
        for lit, pylit in ((f"{shape}.مربع({side})", f"('مربع', {side})"),
                           (f"{shape}.مستطيل({w}, {h})", f"('مستطيل', {w}, {h})"),
                           (f"{shape}.نقطة", "('نقطة',)")):
            v = self.name("ش")
            lang += [f"{v} = {lit}", f'print({area}({v}))']
            py += [f"{v} = {pylit}", f'out({area}({v}))']

        # هيكل معمَّم: الاستنتاج من قيم البناء، ثم معاملان صريحان
        pair = self.name("زوج")
        n1, s1 = r.randint(-50, 50), r.choice(["ألف", "باء", "جيم", "دال"])
        f1 = round(r.uniform(-5, 5), 2)
        lang += [f"struct {pair}[ا, ب]:", "    اول ا", "    ثان ب"]
        a = self.name("ز")
        lang += [f'{a} = {pair}({n1}, "{s1}")', f'print({a}.اول, " ", {a}.ثان)']
        py += [f"{a} = St({pair!r}, اول={n1}, ثان={s1!r})", f'out({a}.اول, " ", {a}.ثان)']
        b = self.name("ز")
        lang += [f"{b} = {pair}[كسر64, منطقي]({f1!r}, صواب)", f'print({b}.اول, " ", {b}.ثان)']
        py += [f"{b} = St({pair!r}, اول={f1!r}, ثان=True)", f'out({b}.اول, " ", {b}.ثان)']
        # الاستنتاج مع حاوية، والقيم المسمّاة
        c = self.name("ز")
        items = [r.randint(0, 9) for _ in range(r.randint(1, 3))]
        lang += [f"{c} = {pair}(اول = {items!r}, ثان = {len(items)})".replace("'", ""),
                 f'print(len({c}.اول), " ", {c}.ثان, " ", {c}.اول[0])']
        py += [f"{c} = St({pair!r}, اول={items!r}, ثان={len(items)})",
               f'out(len({c}.اول), " ", {c}.ثان, " ", {c}.اول[0])']
        # دالة تأخذ نسخة بعينها
        taker = self.name("خذ")
        lang += [f"func {taker}(ض {pair}[عدد64, نص]) نص:", "    return w.second", f"print({taker}({a}))"]
        py += [f"def {taker}(ض):", "    return ض.ثان", f"out({taker}({a}))"]

        # تعداد معمَّم بنسختين
        res, show = self.name("نتيجة"), self.name("اظهر")
        ok_i, bad_i = r.randint(0, 99), r.randint(1, 40)
        ok_s = r.choice(["نعم", "تم", "جاهز"])
        lang += [f"enum {res}[ن]:", "    تم(قيمة ن)", "    فشل(سطر عدد64)",
                 f"func {show}(ر {res}[عدد64]) عدد64:", "    match r:", f"        case {res}.تم(ق):",
                 "            return q", f"        case {res}.فشل(س):", "            return -x"]
        py += [f"def {show}(ر):", "    if ر[0] == 'تم':", "        return ر[1]", "    return neg(ر[1])"]
        v1, v2, v3 = self.name("ر"), self.name("ر"), self.name("ر")
        lang += [f"{v1} = {res}[عدد64].تم({ok_i})", f"{v2} = {res}[عدد64].فشل({bad_i})",
                 f'print({show}({v1}), " ", {show}({v2}))']
        py += [f"{v1} = ('تم', {ok_i})", f"{v2} = ('فشل', {bad_i})",
               f'out({show}({v1}), " ", {show}({v2}))']
        # نسخة النص: الاستنتاج من الحمولة
        lang += [f'{v3} = {res}.تم("{ok_s}")', "match " + v3 + ":", f"    case {res}.تم(ق):",
                 '        print("نص: ", q)', f"    case {res}.فشل(س):", '        print("رقم: ", x)']
        py += [f"{v3} = ('تم', {ok_s!r})", f"if {v3}[0] == 'تم':", f'    out("نص: ", {v3}[1])',
               "else:", f'    out("رقم: ", {v3}[1])']
        self.lang += lang
        self.py += py

    def traits_section(self):
        """
        (0.17.0) السمات: سمة بتواقيعها، وهيكل يعلن تحقيقها فتُكتب '<' وتُشتق '==' و'تجزئة'، وقيد على
        معامل نوع، ومفتاح قاموس من نوع المبرمج. المرجع يحاكي الهيكل بالصنف St ويقارن حقوله صراحةً.
        """
        r = self.sr
        lang, py = [], []
        trait, grade, pick = self.name("قابل_للوصف"), self.name("درجة"), self.name("اصغر")
        a, b = r.randint(-40, 40), r.randint(-40, 40)
        tag = r.choice(["ألف", "باء", "جيم"])
        describe = f"وصف_{grade}"
        lang += [f"trait {trait}[ن]:", f"    func {describe}(س ن) نص",
                 f"struct {grade} impl Comparable and Hashable and {trait}:",
                 "    قيمة عدد64", "    وسم نص",
                 f"func <(a {grade}, ب {grade}) منطقي:", "    return a.value < b.value",
                 f"func {describe}(س {grade}) نص:", '    return x.tag + ":" + str(x.value)',
                 f"func {pick}[ن يحقق قابل_للمقارنة](ا ن, ب ن) ن:", "    if a < b:",
                 "        return a", "    return b"]
        # المرجع: الدالة المكتوبة '<' على الحقل قيمة، و'==' المشتقة على الحقلين
        py += [f"def {describe}(س):", '    return cat(س.وسم, ":", س.قيمة)',
               f"def {pick}_s(ا, ب):", "    return ا if ا.قيمة < ب.قيمة else ب"]
        x, y = self.name("د"), self.name("د")
        lang += [f'{x} = {grade}({a}, "{tag}")', f'{y} = {grade}({b}, "{tag}")',
                 f'print({describe}({pick}({x}, {y})))',
                 f'print({x} == {y}, " ", {x} == {grade}({a}, "{tag}"), " ", {pick}({a}, {b}))']
        py += [f"{x} = St({grade!r}, قيمة={a}, وسم={tag!r})",
               f"{y} = St({grade!r}, قيمة={b}, وسم={tag!r})",
               f"out({describe}({pick}_s({x}, {y})))",
               f'out({a == b}, " ", True, " ", {min(a, b)})']
        # مفتاح قاموس من نوع المبرمج: التجزئة والمساواة مشتقتان حقلاً حقلاً
        table = self.name("جد")
        lang += [f"{table} قاموس[{grade}, عدد64] = {{}}", f"{table}[{x}] = {a}", f"{table}[{y}] = {b}",
                 f'print(len({table}), " ", {table}[{x}])']
        # مفتاحان متساويان (a == b) يندمجان، فالقيمة الأخيرة هي b
        py += [f'out({1 if a == b else 2}, " ", {b if a == b else a})']
        self.lang += lang
        self.py += py

    def program(self):
        # الساحة العامة (0.7.0): تُعاد عند نهاية البرنامج، فما يُحجز منها يعيش حتى الخروج
        for line in (f"{self.ARENA} = ساحة(النظام)", f"closure reset({self.ARENA})"):
            self.lang.append(line)
            self.py.append("")
        # الهيكل يُعرَّف في لغتنا فقط؛ المرجع يستعمل الصنف St من المقدمة
        for line in ("struct record:", "    عدده عدد64 = 0", '    اسمه نص = "بلا"'):
            self.lang.append(line)
            self.py.append("")
        for _ in range(self.r.randint(1, 2)):
            g = self.name("غ")
            a, pa = self.lit_int()
            self.emit(0, f"{g} = {a}", f"{g} = {pa}")
            self.globals.append(g)
            self.vars["int"].append(g)
        for _ in range(self.r.randint(0, 2)):
            self.func()
        if self.r.random() < 0.6:
            self.list_func()
        for _ in range(4):
            self.new_var(0)
        for _ in range(self.r.randint(8, 16)):
            self.stmt(0, 2)
        self.aug_targets()
        self.pointers()
        self.text_features()
        self.dict_features()
        self.errors_enums_allocators()
        self.optional_and_error_context()
        self.unions_and_generics()
        self.traits_section()
        for kind in self.vars:
            for v in self.vars[kind]:
                self.emit(0, f"print({v})", f"out({v})")
        if self.er.random() < 0.25:
            # خطأ لم يُعالَج في المستوى الأعلى (0.8.0): آخر جملة، فالبرنامج ينتهي برمز 3 و«خطأ لم يُعالَج: قيمة_سالبة»
            self.emit(0, f"اخير = جرّب {self.check_name}(-1)", "try:")
            self.py += [f"    {self.check_name}(-1)", "except MeemErr:", '    raise RuntimeErrorExit("لم_يعالج")']
        # رياضيات.بتر (الكسر إلى صحيح منذ 0.12.0): الاستيراد أول البرنامج
        return "import math\n" + "\n".join(self.lang) + "\n", PRELUDE + "\n".join(self.py) + "\n"


def generate(seed, wrap=False, mem_bug=None):
    """
    يرجع (برنامج لغتنا، البرنامج المرجعي ببايثون) للبذرة. wrap: المرجع يلتف عند تجاوز الأعداد.
    mem_bug ("مزدوج" / "قراءة" / "كتابة" على خانة؛ "قائمة" / "قاموس" / "نص" منذ 0.10.0): يزرع في آخر البرنامج خطأ ذاكرة
    عبر اسم آخر، للتشغيل بالكاشف فقط.
    """
    gen = Gen(seed)
    gen.mem_bug = mem_bug
    source, reference = gen.program()
    if wrap:
        reference = reference.replace("WRAP = False", "WRAP = True", 1)
    if mem_bug:
        reference = reference.replace("MEM_BUG = None", "MEM_BUG = True", 1)
    return source, reference


def run_reference_full(py_source):
    """ينفّذ البرنامج المرجعي ويرجع (الناتج، رمز الخروج المتوقع، معلومات الذاكرة)."""
    env = {}
    code = 0
    kind = None
    try:
        exec(compile(py_source, "<reference>", "exec"), env)
    except Exception as e:
        if type(e).__name__ != "RuntimeErrorExit":
            raise
        code, kind = 3, e.kind
    cells = env.get("_cells", [])
    memory = {
        "total": len(cells), "live": sum(not c.dead for c in cells),
        "error": (env.get("_mem_error") or [None])[0],
        "runtime": kind,                # صنف خطأ التشغيل الذي أنهى المرجع (رمز 3)، أو None
    }
    return "".join(env["_out"]), code, memory


def run_reference(py_source):
    """ينفّذ البرنامج المرجعي ويرجع (الناتج، رمز الخروج المتوقع من مجمّعنا)."""
    return run_reference_full(py_source)[:2]


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    print(generate(int(sys.argv[1]))[0], end="")
