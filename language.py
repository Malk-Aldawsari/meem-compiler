# my_compiler/language.py
"""
وصف اللغة كبيانات: الكلمات المفتاحية والأنواع والقيم الثابتة والدوال المدمجة والمعاملات.

يطبعه الخيار --list-keywords (نصاً أو JSON) ليبني المحرر منه التلوين والإكمال والتلميحات
دون قوائم مكتوبة يدوياً عنده. مصادره:
  * الأنواع        ← lang_types.ARABIC_TYPES
  * الدوال المدمجة ← builtin_funcs.BUILTINS (الصيغة والوصف وعدد الوسائط)
  * المعاملات والرموز وأحرف نهاية الاسم ← جداول lexer نفسها التي يعمل بها المحلل اللفظي
  * الكلمات المفتاحية والقيم الثابتة ← الجدولان KEYWORDS و CONSTANTS هنا؛ والاختبار
    tests/test_language.py يفحص مطابقتهما لكل كلمة يتعرف عليها parser.py و lexer.py،
    فيفشل إن أضيفت كلمة إلى المحلل ولم تُضف هنا (أو العكس).
"""

from .builtin_funcs import BUILTINS
from . import lowlevel             # noqa: F401  (يسجّل مدمجات الطبقة المنخفضة؛ قبل ما يليه كالمحلل والمولّد)
from . import std_intrinsics       # noqa: F401  (يسجّل انتهى_الدخل والدوال الداخلية)
from . import allocators           # noqa: F401  (يسجّل ساحة وكاشف واعد)
from . import collection_builtins  # noqa: F401  (يسجّل بحث ويحوي ورتب ومفاتيح... ويوسّع احذف للقوائم)
from .lang_types import ARABIC_TYPES, EXTERN_TYPES, EXTERN_C_NAMES, type_to_arabic
from . import lexer

LANGUAGE_INFO_VERSION = 2      # 2: الوحدات (استورد، باسم، خاص) والميزتان modules و list-module

# ما يدعمه سطر الأوامر مما يعتمد عليه المحرر (يتحقق منه قبل استعمال الخيار)
FEATURES = ("check", "json", "stdin", "list-keywords", "strict", "fix", "debug-mem", "modules", "list-module",
            "ffi", "no-ffi", "version", "list-modules", "list-types", "overlay",
            # 0.5.0: الصيغ المهجورة، البناء، الفحص الذاتي، حفظ IR، وأخطاء الترجمة النصية على stderr
            "deny-deprecated", "list-deprecated", "build", "self-test", "emit-ir", "errors-on-stderr",
            # 0.5.1: وسائط البرنامج بعد «--»، وأخطاء الاستعمال على stderr
            "program-args", "usage-on-stderr",
            # 0.5.2: meem build -O، وقائمة الخيارات
            "build-opt", "list-options",
            # 0.6.0: البناء محسَّن افتراضياً (-O0 يوقفه)، و --cpu=native، وحارس المكدس بدل عدّاد العودية
            "build-o0", "cpu-native", "stack-guard",
            # 0.7.0 (المرحلة 1): خاتمه
            "defer", "allocators",
            # 0.7.0 (المرحلة 2): الطبقة المنخفضة
            "unsafe", "no-unsafe", "low-level", "bit-operators", "no-default-allocator",
            # 0.7.0 (المرحلة الأخيرة): طبقة C (القرار 5)
            "c-struct", "c-string", "function-pointer",
            # 0.7.0 (المرحلة الأخيرة): معالجة الأخطاء (docs/errors-design.md)
            "error-handling", "enums", "no-system",
            # 0.7.1: استدعاء تعبير من نوع داله(...)، والتعداد في لكل وفي مفاتيح القاموس وفي الوحدات
            "call-expression", "enum-iteration")


# عقد الأدوات (docs/tools-contract.md): رقم يزيد عند أي تغيير كاسر في خرج --json أو في معاني حقوله أو في
# رموز الخروج. إضافة حقل جديد ليست كسراً.
TOOLS_CONTRACT_VERSION = 1

# دور كل كلمة مفتاحية، بأسماء ثابتة لا تُترجم
KEYWORD_ROLES = {
    "اذا": "if", "حالات": "switch", "حاله": "case", "_": "default_case",
    "طالما": "while", "لكل": "for", "في": "for_in",
    "خطر": "unsafe", "بلا_فحص": "unchecked", "بلا_افتراضي": "no_default",
    "توقف": "break", "تجاوز": "continue", "ارجع": "return", "خاتمه": "defer",
    "داله": "function_definition", "هيكل": "struct_definition", "هيكل_سي": "c_struct_definition", "معبّأ": "packed_modifier", "ثابت": "constant_declaration",
    "عام": "global_declaration", "استورد": "import", "باسم": "alias", "خاص": "private_modifier",
    "خارجي": "extern_declaration", "و": "and", "او": "or",
    "جرّب": "try", "والا": "catch", "خاتمه_عند_خطأ": "errdefer", "خطأ": "error_value", "اخطاء": "error_set",
    "تعداد": "enum_definition",
}
COMPOUND_ROLES = {"غير ذلك": "else", "غير ذلك اذا": "else_if"}


class Keyword:
    def __init__(self, word, kind, description, aliases=(), opens_block=False, contextual=False):
        self.role = KEYWORD_ROLES[word]   # دور الكلمة في اللغة، ثابت للأدوات (لا يُقرأ من نص الوصف)
        self.word = word
        self.kind = kind                  # control | loop | definition | declaration | jump | logic
        self.description = description
        self.aliases = tuple(aliases)     # صيغ إملائية يقبلها المحلل اللفظي
        self.opens_block = opens_block    # سطرها ينتهي بـ ':' ويتبعه جسم بمسافة بادئة
        self.contextual = contextual      # تبقى اسماً عادياً خارج صيغتها (مثل: عام = 2024)


KEYWORDS = [
    Keyword("اذا", "control", "شرط:  اذا الشرط:", aliases=("إذا",), opens_block=True),
    Keyword("حالات", "control", "مطابقة قيمة:  حالات التعبير:", opens_block=True),
    Keyword("حاله", "control", "فرع داخل حالات:  حاله قيمة:   أو   حاله قيمة او قيمة:   أو   حاله _:", opens_block=True),
    Keyword("_", "control", "الفرع الافتراضي في حالات:  حاله _:"),
    Keyword("طالما", "loop", "حلقة شرطية:  طالما الشرط:", opens_block=True),
    Keyword("لكل", "loop", "حلقة على عناصر:  لكل عنصر في المجموعة:", opens_block=True),
    Keyword("في", "loop", "تفصل متغير الحلقة عن المجموعة:  لكل عنصر في المجموعة:"),
    Keyword("توقف", "jump", "الخروج من الحلقة الحالية"),
    Keyword("تجاوز", "jump", "الانتقال إلى الدورة التالية من الحلقة"),
    Keyword("ارجع", "jump", "إرجاع قيمة من الدالة:  ارجع القيمة"),
    Keyword("خاتمه", "jump",
            "تأجيل استدعاء أو إسناد إلى الخروج من الكتلة (نهايتها أو ارجع أو توقف أو تجاوز):  خاتمه حرر(م)"),
    Keyword("جرّب", "jump", "يمرّر خطأ تعبير !ن إلى مستدعي الدالة، وإلا ناتجه الناجح:  س = جرّب ف(...)",
            aliases=("جرب",)),
    Keyword("والا", "control",
            "يعالج خطأ تعبير !ن:  ف(...) والا قيمة_بديلة   أو   ف(...) والا خ:  ثم كتلة فيها الخطأ «خ»"),
    Keyword("خاتمه_عند_خطأ", "jump",
            "مثل خاتمه، ولا تُنفَّذ إلا إن خرجت الدالة بخطأ:  خاتمه_عند_خطأ حرر(م)"),
    Keyword("خطأ", "declaration", "قيمة خطأ:  خطأ.غير_موجود   (ونوع المتغير الذي يحمل خطأً)"),
    Keyword("تعداد", "definition", "تعريف تعداد:  تعداد لون:  ثم عضو في كل سطر؛ والقيمة لون.احمر", opens_block=True,
            contextual=True),
    Keyword("اخطاء", "declaration", "تعريف أخطاء البرنامج:  اخطاء:  ثم اسم خطأ في كل سطر", opens_block=True,
            contextual=True),
    Keyword("بلا_فحص", "control", "داخل خطر: فهرسة بلا فحص حدود، وكتابة تُقطع بلا فحص مدى:  بلا_فحص ك[ف] = قيمة",
            contextual=True),
    Keyword("بلا_افتراضي", "declaration",
            "ترويسة في أول الوحدة: كل حجز فيها يذكر مخصصه (لا الافتراضي، ولا وسيط مخصص متروك، ولا + على نصين متغيرين، "
            "ولا [...] و{} إلا داخل قائمة_من ونسخ بمخصص)", contextual=True),
    Keyword("خطر", "definition", "منطقة الطبقة المنخفضة:  خطر:  ثم كتلة، أو  خطر داله الاسم(...) النوع:", opens_block=True),
    Keyword("داله", "definition", "تعريف دالة:  داله الاسم(المعامل النوع, ...) نوع_الإرجاع:", opens_block=True),
    Keyword("هيكل", "definition", "تعريف هيكل:  هيكل الاسم:  ثم حقل في كل سطر:  اسم_الحقل النوع [= قيمة افتراضية]", opens_block=True),
    Keyword("هيكل_سي", "definition",
            "هيكل بتخطيط C (ترتيب الحقول ومحاذاة المنصة) حقوله أنواع C، يُمرَّر مؤشره إلى خارجي:  هيكل_سي الاسم:   "
            "وللهيكل بلا حشو:  هيكل_سي معبّأ الاسم:", opens_block=True, contextual=True),
    Keyword("معبّأ", "declaration", "بعد هيكل_سي: هيكل بلا حشو بين الحقول:  هيكل_سي معبّأ الاسم:", contextual=True),
    Keyword("ثابت", "declaration", "تعريف ثابت لا يتغير:  ثابت الاسم = القيمة"),
    Keyword("عام", "declaration", "داخل دالة: الإسناد إلى الاسم يعدّل المتغير العام:  عام الاسم, الاسم",
            contextual=True),
    Keyword("استورد", "declaration",
            "استيراد وحدة أو ملف:  استورد رياضيات   أو   استورد \"ادوات/نصوص\"   (في أول الملف)"),
    Keyword("باسم", "declaration",
            "اسم مؤهَّل للوحدة المستوردة:  استورد مكتبه باسم م   ثم   م.دالة(...)؛ واسم الدالة في C بعد تصريح خارجي",
            contextual=True),
    Keyword("خارجي", "definition",
            "تصريح دالة من مكتبة C:  خارجي \"m\" داله جذر(س كسر) كسر باسم \"sqrt\"   (بلا جسم)"),
    Keyword("خاص", "declaration", "قبل تعريف دالة أو هيكل أو ثابت: لا يراه من يستورد الملف:  خاص داله مساعدة(...)",
            contextual=True),
    Keyword("و", "logic", "صواب إن تحقق الطرفان (لا يُقيَّم الأيمن إن كان الأيسر خاطئاً)"),
    Keyword("او", "logic", "صواب إن تحقق أحد الطرفين (لا يُقيَّم الأيمن إن كان الأيسر صواباً)"),
]

# كلمات مركبة يعاملها المحلل اللفظي كرمز واحد أو كتتابع ثابت
COMPOUND_KEYWORDS = [
    {"words": "غير ذلك", "kind": "control", "opens_block": True, "dedent": True,
     "description": "فرع الشرط إن لم يتحقق:  غير ذلك:"},
    {"words": "غير ذلك اذا", "kind": "control", "opens_block": True, "dedent": True,
     "description": "شرط بديل:  غير ذلك اذا الشرط:"},
]

CONSTANTS = [
    {"word": "صواب", "type": "منطقي", "description": "القيمة المنطقية الصحيحة"},
    {"word": "خطاء", "type": "منطقي", "description": "القيمة المنطقية الخاطئة"},
    {"word": "لاشيء", "type": "لاشيء", "description": "غياب القيمة"},
]
ALLOCATOR_CONSTANT_INFO = [
    {"word": "النظام", "type": "مخصص", "description": "مخصص النظام (malloc/free) — منذ 0.7.0"},
    {"word": "الافتراضي", "type": "مخصص",
     "description": "المخصص الافتراضي للبرنامج: النظام، وكاشف حوله مع --debug-mem — منذ 0.7.0"},
]

TYPE_DESCRIPTIONS = {
    "مؤشر_خام": "مؤشر من مكتبة C (void *): يُخزَّن ويُمرَّر ويُقارن بـ لاشيء، ولا يُفك ولا يُحرَّر بـ حرر",
    "نص": "نص بين علامتي تنصيص مزدوجتين",
    "رمز": "حرف واحد بين علامتي تنصيص مفردتين",
    "عدد": "عدد صحيح (64 بت)",
    "كسر": "عدد كسري",
    "منطقي": "صواب أو خطاء",
    "فراغ": "نوع إرجاع الدالة التي لا تُرجع قيمة",
    "لاشيء": "نوع القيمة لاشيء",
    "قاموس": "قاموس {مفتاح: قيمة}",
    "قائمة": "قائمة [عناصر] قابلة للزيادة",
    "مصفوفة": "مصفوفة ثابتة الحجم، تُنسخ عند الإسناد:  الاسم مصفوفة[نوع_العناصر, الحجم] = [عناصر]",
    "مؤشر": "مؤشر إلى خانة على الكومة تُنشأ بـ جديد(قيمة) وتُحرَّر بـ حرر(م) يدوياً؛ يُقرأ ما فيها بـ محتوى(م)، "
            "وقيمته لاشيء حين لا يشير إلى شيء:  الاسم مؤشر[نوع_ما_يشير_إليه] = جديد(قيمة)",
    "مخصص": "مخصص ذاكرة يُمرَّر صراحة لما يحجز (منذ 0.7.0): النظام، الافتراضي، ساحة(الاصل)، كاشف(الاصل)؛ "
            "معامل مخصص آخرَ المعاملات يجوز تركه فيُمرَّر الافتراضي",
}

OPERATOR_INFO = {
    "+": ("arithmetic", "جمع عددين، أو دمج نصين في نص جديد (لا يجمع نوعين مختلفين)"), "-": ("arithmetic", "طرح أو سالب"), "*": ("arithmetic", "ضرب"),
    "/": ("arithmetic", "قسمة"), "%": ("arithmetic", "باقي القسمة"),
    "==": ("comparison", "يساوي"), "!=": ("comparison", "لا يساوي"), "<": ("comparison", "أصغر من"),
    ">": ("comparison", "أكبر من"), "<=": ("comparison", "أصغر من أو يساوي"),
    ">=": ("comparison", "أكبر من أو يساوي"),
    "!": ("logical", "نفي"),
    "=": ("assignment", "إسناد"), "+=": ("assignment", "زيادة عدد، أو إلحاق نص بنص"), "-=": ("assignment", "إنقاص"),
    "*=": ("assignment", "ضرب وإسناد"), "/=": ("assignment", "قسمة وإسناد"),
    "%=": ("assignment", "باقٍ وإسناد"),
    # عمليات البتات (0.7.0): على عدد بالمتمم الثنائي، تلتف دائماً؛ أسبقيتها فوق المقارنة وتحت الجمع
    "&": ("bitwise", "«و» على البتات"), "|": ("bitwise", "«أو» على البتات"), "^": ("bitwise", "«أو» الحصرية على البتات"),
    "~": ("bitwise", "نفي البتات"), "<<": ("bitwise", "إزاحة يساراً (مقدارها من 0 إلى 63، وما خرج يسقط)"),
    ">>": ("bitwise", "إزاحة يميناً حسابية تحفظ الإشارة (مقدارها من 0 إلى 63)"),
}


def _operators():
    symbols = list(lexer.ASSIGN_OPERATORS) + list(lexer.COMPARE_OPERATORS) + \
              [s for s in lexer.SINGLE_OPERATORS if s not in ("(", ")")] + ["="] + \
              list(lexer.BIT_OPERATORS) + list(lexer.SHIFT_OPERATORS)
    out = []
    for symbol in symbols:
        kind, description = OPERATOR_INFO.get(symbol, ("other", ""))
        out.append({"symbol": symbol, "kind": kind, "description": description})
    for kw in KEYWORDS:
        if kw.kind == "logic":
            out.append({"symbol": kw.word, "kind": "logical", "description": kw.description})
    return out


def _builtins():
    out = []
    seen = set()
    for builtin in BUILTINS.values():
        if id(builtin) in seen or builtin.internal:
            continue
        seen.add(id(builtin))
        returns = builtin.returns
        out.append({
            "name": builtin.name,
            "aliases": list(builtin.names[1:]),
            "usage": builtin.usage,
            "summary": builtin.summary,
            "min_args": builtin.min_args,
            "max_args": builtin.max_args,            # None = بلا حد أعلى
            "returns": None if returns == "void" else builtin.returns_label or type_to_arabic(returns),
            "reserved": builtin.keyword,              # اسم محجوز لا يصلح اسماً لمتغير
            "loop_only": builtin.loop_only,
        })
    return out


def describe_language():
    """وصف اللغة كاملاً كقاموس جاهز للتحويل إلى JSON."""
    return {
        "version": LANGUAGE_INFO_VERSION,
        "contract": TOOLS_CONTRACT_VERSION,
        "features": list(FEATURES),
        "file_extension": ".م",
        "comment": "#",
        "indent": {"unit": 4, "tab_width": lexer.TAB_WIDTH},
        "string": {"quote": '"', "char_quote": "'", "escapes": sorted(lexer._ESCAPES)},
        # الاسم يمتد حتى فراغ أو أحد هذه الأحرف
        "identifier_stop_chars": "".join(sorted(set(lexer.IDENT_STOP))),
        "keywords": [
            {"word": kw.word, "aliases": list(kw.aliases), "kind": kw.kind, "role": kw.role,
             "description": kw.description, "opens_block": kw.opens_block, "contextual": kw.contextual}
            for kw in KEYWORDS
        ],
        "compound_keywords": [dict(item, role=COMPOUND_ROLES[item["words"]]) for item in COMPOUND_KEYWORDS],
        "types": [
            {"word": word, "description": TYPE_DESCRIPTIONS.get(word, "")} for word in ARABIC_TYPES
        ],
        # أنواع الحاويات تُكتب مع أنواع عناصرها؛ والاسم وحده (قائمة) يعني «أي قائمة»
        "type_forms": [
            {"form": "قائمة[نوع_العناصر]", "example": "اسماء قائمة[نص] = []"},
            {"form": "قاموس[نوع_المفتاح, نوع_القيمة]", "example": "اعمار قاموس[نص, عدد] = {}"},
            {"form": "مصفوفة[نوع_العناصر, الحجم]", "example": "جدول مصفوفة[عدد, 3] = [1, 2, 3]"},
            {"form": "مؤشر[نوع_ما_يشير_إليه]", "example": "م مؤشر[عدد] = جديد(42)"},
            {"form": "داله(أنواع_المعاملات) نوع_الإرجاع", "example": "ف داله(عدد) عدد = ضاعف"},
        ],
        # أنواع تواقيع الدوال الخارجية (خارجي) وما يقابلها في C
        "extern_types": [{"word": word, "c_type": EXTERN_C_NAMES[word]} for word in EXTERN_TYPES],
        # والمخصصان المدمجان (يحلّهما المحلل الدلالي اسمين، لا المحلل اللفظي: اسم يعرّفه البرنامج يحجبهما)
        "constants": [dict(item) for item in CONSTANTS + ALLOCATOR_CONSTANT_INFO],
        "builtins": _builtins(),
        "operators": _operators(),
        "punctuation": [s for s in lexer.PUNCTUATION if s != "="] + ["(", ")"],
    }


def describe_types():
    """أنواع اللغة وحدها (--list-types): الأنواع، صيغ الأنواع المركّبة، وأنواع تواقيع الدوال الخارجية."""
    info = describe_language()
    return {
        "version": info["version"], "contract": info["contract"],
        "types": info["types"], "type_forms": info["type_forms"], "extern_types": info["extern_types"],
    }


def format_types_text(info):
    lines = ["== الأنواع =="]
    for t in info["types"]:
        lines.append(f"  {t['word']:<12} {t['description']}")
    lines.append("\n== صيغ الأنواع المركّبة ==")
    for form in info["type_forms"]:
        lines.append(f"  {form['form']:<32} مثال: {form['example']}")
    lines.append("\n== أنواع تواقيع الدوال الخارجية (خارجي) ==")
    for t in info["extern_types"]:
        lines.append(f"  {t['word']:<14} {t['c_type']}")
    return "\n".join(lines)


def format_language_text(info):
    """عرض نصي مقروء لوصف اللغة (الخيار --list-keywords بلا --json)."""
    lines = []

    def section(title):
        lines.append("")
        lines.append(f"== {title} ==")

    section("الكلمات المفتاحية")
    for kw in info["keywords"]:
        names = " / ".join([kw["word"]] + kw["aliases"])
        mark = "  [سياقية: تبقى اسماً عادياً في غير موضعها]" if kw["contextual"] else ""
        lines.append(f"  {names:<12} {kw['description']}{mark}")
    for kw in info["compound_keywords"]:
        lines.append(f"  {kw['words']:<12} {kw['description']}")
    section("الأنواع")
    for t in info["types"]:
        lines.append(f"  {t['word']:<12} {t['description']}")
    for form in info["type_forms"]:
        lines.append(f"  {form['form']:<32} مثال: {form['example']}")
    section("القيم الثابتة")
    for c in info["constants"]:
        lines.append(f"  {c['word']:<12} {c['description']}")
    section("الدوال المدمجة")
    for b in info["builtins"]:
        names = " / ".join([b["name"]] + b["aliases"])
        returns = f" ← {b['returns']}" if b["returns"] else ""
        lines.append(f"  {names:<14} {b['summary']}{returns}")
        lines.append(f"  {'':<14} الصيغة: {b['usage']}")
    section("المعاملات")
    for op in info["operators"]:
        lines.append(f"  {op['symbol']:<4} {op['description']}")
    section("أخرى")
    lines.append(f"  التعليق يبدأ بـ {info['comment']} إلى نهاية السطر")
    lines.append(f"  المسافة البادئة: {info['indent']['unit']} مسافات للمستوى")
    return "\n".join(lines).lstrip("\n")


# ===================================================================
#  الصيغ المهجورة: صيغ قديمة ما زال المجمّع يقبلها (بتحذير) وستصير أخطاء في إصدار لاحق.
#  هذا السجل هو مصدرها الواحد: المحلل الدلالي يذكر المعرّف عند كل تحذير (semantic_analyzer.warn)،
#  والأدوات تقرؤه بـ  meem --list-deprecated [--json]. إضافة صيغة مهجورة = سطر هنا + معرّفها عند التحذير.
#    id      معرّف ثابت تعتمد عليه الأدوات (حقل deprecated في --check --json)
#    fix     هل يعيد --fix كتابتها آلياً
# ===================================================================
DEPRECATED_FORMS = (
    {"id": "old-array-definition", "title": "تعريف مصفوفة بالحجم بين قوسين بعد الاسم",
     "old": "م[3] = [1, 2, 3]", "new": "م مصفوفة[عدد, 3] = [1, 2, 3]", "fix": True},
    {"id": "old-array-reassignment", "title": "إعادة إسناد مصفوفة بصيغة تعريفها القديمة",
     "old": "م[3] = [4, 5, 6]", "new": "م = [4, 5, 6]", "fix": True},
    {"id": "untyped-empty-container", "title": "قائمة أو قاموس فارغ بلا نوع عناصر",
     "old": "س = []      س قائمة = []      ق = {}", "new": "س قائمة[عدد] = []      ق قاموس[نص, عدد] = {}", "fix": True},
    {"id": "untyped-struct-field", "title": "حقل هيكل بلا نوع",
     "old": "س = 0      س", "new": "س عدد = 0      س عدد", "fix": True},
    {"id": "implicit-zero-field", "title": "حقل عددي بلا نوع ولا قيمة افتراضية لم تُمرَّر قيمته عند الإنشاء (يُملأ بالصفر)",
     "old": "هيكل نقطة:\n    س\n    ص\nن = نقطة(1)", "new": "هيكل نقطة:\n    س عدد\n    ص عدد = 0\nن = نقطة(1)", "fix": False},
)
DEPRECATED_IDS = frozenset(form["id"] for form in DEPRECATED_FORMS)
DEPRECATION_NOTE = "صيغة مهجورة ({id}): ما زالت مقبولة وستصير خطأ في إصدار لاحق"
DEPRECATED_LIST_VERSION = 1


def describe_deprecated():
    """خرج  meem --list-deprecated --json"""
    return {"version": DEPRECATED_LIST_VERSION, "contract": TOOLS_CONTRACT_VERSION,
            "deprecated": [dict(form) for form in DEPRECATED_FORMS]}


def format_deprecated_text(info):
    lines = ["الصيغ المهجورة (مقبولة اليوم بتحذير؛ meem --deny-deprecated يجعلها أخطاء):"]
    for form in info["deprecated"]:
        lines.append(f"\n  {form['id']}: {form['title']}" + ("   [يصلحها --fix]" if form["fix"] else ""))
        for label, text in (("القديمة", form["old"]), ("الجديدة", form["new"])):
            first, *rest = text.split("\n")
            lines.append(f"    {label}:  {first}")
            lines.extend(f"              {line}" for line in rest)
    return "\n".join(lines)
