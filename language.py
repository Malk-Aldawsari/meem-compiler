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
from . import error_context        # noqa: F401  (يسجّل رسالة وسبب ورقم_النظام واسم_الخطأ)
from . import collection_builtins  # noqa: F401  (يسجّل بحث ويحوي ورتب ومفاتيح... ويوسّع احذف للقوائم)
from .lang_types import ARABIC_TYPES, EXTERN_TYPES, EXTERN_C_NAMES, type_to_arabic
from . import lexer

LANGUAGE_INFO_VERSION = 2      # 2: الوحدات (استورد، باسم، خاص) والميزتان modules و list-module

# ما يدعمه سطر الأوامر مما يعتمد عليه المحرر (يتحقق منه قبل استعمال الخيار)
FEATURES = ("check", "json", "stdin", "list-keywords", "strict", "fix", "debug-mem", "modules", "list-module",
            "ffi", "no-ffi", "version", "list-modules", "list-types", "overlay",
            # 0.5.0: البناء، الفحص الذاتي، حفظ IR، وأخطاء الترجمة النصية على stderr (deny-deprecated وlist-deprecated أُزيلا في 0.8.0)
            "build", "self-test", "emit-ir", "errors-on-stderr",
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
            # 0.8.0: استدعاء تعبير من نوع داله(...)، والتعداد في لكل وفي مفاتيح القاموس وفي الوحدات
            "call-expression", "enum-iteration",
            # 0.8.0: معرّفات الرسائل الثابتة (id)، وصيغ \r و\xHH و\uHHHH
            "message-ids", "numeric-escapes",
            # 0.14.0: الحرفيات السداسية والثنائية (0xFF، 0b1010)، وقيم أعضاء التعداد وعرضه، والهيكل المبهم (هيكل_سي بلا جسم)
            "number-bases", "enum-values", "opaque-c-struct",
            # 0.14.0: الصفوف بأسماء النتائج والتفكيك (في الإسناد وفي لكل)، والهيكل والصف الاختياريان
            "tuples", "optional-struct",
            # 0.14.0: القارئ والكاتب والملفات الثنائية (ملفات)، والنص بالبايت، وجسر errno، ومؤشرات الدوال التي ترجع !ن
            "file-reader-writer", "binary-files", "text-bytes", "system-error", "fallible-function-pointers",
            # 0.15.0: الاتحاد الموسوم (تعداد بحمولة)، والدوال المعمَّمة
            "tagged-union", "generic-functions",
            # 0.16.0: الهياكل والتعدادات المعمَّمة، ومعاملات النوع الصريحة عند البناء
            "generic-types", "explicit-type-arguments",
            # 0.17.0: السمات والقيود والاشتقاق، ومكتبة المجموعات بميم، وخيارا التحذيرات والذاكرة
            "traits", "collections-library", "warn-unproven", "strict-memory",
            # 0.17.1: الأُسّ في الحرفيات العشرية (1e9 و1.5e-3، منذ 0.12.0 ولم تكن معلَنة)
            "number-exponent")


# عقد الأدوات (docs/tools-contract.md): رقم يزيد عند أي تغيير كاسر في خرج --json أو في معاني حقوله أو في
# رموز الخروج. إضافة حقل جديد ليست كسراً.
TOOLS_CONTRACT_VERSION = 2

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
    "بسبب": "error_cause", "مع": "error_message",
    "سمة": "trait_definition", "يحقق": "implements",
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
    Keyword("بسبب", "control", "سبب الخطأ (منذ 0.11.0):  ارجع خطأ.اسم بسبب خ   (الخطأ السابق يُحفظ ويُطبع بعده)"),
    Keyword("مع", "control", "رسالة الخطأ (منذ 0.11.0):  ارجع خطأ.اسم مع \"تفصيل\", قيمة   (القيم كوسائط اطبع)"),
    Keyword("تعداد", "definition", "تعريف تعداد:  تعداد لون:  ثم عضو في كل سطر؛ والقيمة لون.احمر", opens_block=True),
    Keyword("سمة", "definition",
            "تعريف سمة (قدرة بدوال بلا جسم):  سمة قابل_للمقارنة[ن]:  ثم  داله <(ا ن, ب ن) منطقي", opens_block=True),
    Keyword("يحقق", "definition",
            "إعلان تحقيق سمة:  هيكل نقطة يحقق قابل_للمقارنة:   أو قيد معامل نوع:  داله اكبر[ن يحقق قابل_للمقارنة](...)"),
    Keyword("اخطاء", "declaration", "تعريف أخطاء البرنامج:  اخطاء:  ثم اسم خطأ في كل سطر", opens_block=True),
    Keyword("بلا_فحص", "control", "داخل خطر: فهرسة بلا فحص حدود، وتحويل عددي يقطع بلا فحص مدى:  بلا_فحص ك[ف]، بلا_فحص طبيعي8(س)",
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
    Keyword("عام", "declaration", "داخل دالة: الإسناد إلى الاسم يعدّل المتغير العام:  عام الاسم, الاسم"),
    Keyword("استورد", "declaration",
            "استيراد وحدة أو ملف:  استورد رياضيات   أو   استورد \"ادوات/نصوص\"   (في أول الملف)"),
    Keyword("باسم", "declaration",
            "اسم مؤهَّل للوحدة المستوردة:  استورد مكتبه باسم م   ثم   م.دالة(...)؛ واسم الدالة في C بعد تصريح خارجي",
            contextual=True),
    Keyword("خارجي", "definition",
            "تصريح دالة من مكتبة C:  خارجي \"m\" داله جذر(س كسر64) كسر64 باسم \"sqrt\"   (بلا جسم)"),
    Keyword("خاص", "declaration", "قبل تعريف دالة أو هيكل أو ثابت: لا يراه من يستورد الملف:  خاص داله مساعدة(...)"),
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
     "description": "المخصص الافتراضي للبرنامج: النظام، وكاشف حوله في التشغيل المباشر (منذ 0.10.0) ومع --debug — منذ 0.7.0"},
]

TYPE_DESCRIPTIONS = {
    "مؤشر_خام": "مؤشر من مكتبة C (void *): يُخزَّن ويُمرَّر ويُقارن بـ لاشيء، ولا يُفك ولا يُحرَّر بـ حرر",
    "شريحة": "مؤشر وطول على كتلة لا يملكها (من احجز أو قطعة أو شريحة_خام): فهرستها بفحص حدود، وطول(ش) عدد عناصرها:  ش = احجز(بايت, 16)",
    "خطأ": "قيمة خطأ باسمها (خطأ.غير_موجود، أو اسم من اخطاء:): تُقارن بـ == وتُطبع اسمها؛ وهي «خ» في  ف() والا خ:",
    "نص": "نص بين علامتي تنصيص مزدوجتين",
    "رمز": "حرف واحد بين علامتي تنصيص مفردتين",
    "عدد64": "عدد صحيح 64 بتاً بإشارة (نوع العدد الصحيح الحرفي، والأطوال والفهارس)",
    "عدد8": "عدد صحيح 8 بتات بإشارة (من -128 إلى 127)", "عدد16": "عدد صحيح 16 بتاً بإشارة",
    "عدد32": "عدد صحيح 32 بتاً بإشارة (int في C)",
    "طبيعي8": "عدد طبيعي 8 بتات بلا إشارة (من 0 إلى 255)، واسمه الآخر بايت", "طبيعي16": "عدد طبيعي 16 بتاً",
    "طبيعي32": "عدد طبيعي 32 بتاً", "طبيعي64": "عدد طبيعي 64 بتاً (size_t في C)",
    "كسر64": "عدد كسري 64 بتاً (double؛ نوع الكسر الحرفي)", "كسر32": "عدد كسري 32 بتاً (float)",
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
            # مواضع الوسائط التي تُكتب أنواعاً لا قيماً (احجز(عدد64, 10)، حجم_النوع(نقطة)): من 0،
            # يقرؤها المحرر فلا يعرض أسماء المتغيرات في موضع نوع (0.17.1، طلب وكيل المحرر)
            "type_args": list(builtin.type_args),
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
        "string": {"quote": '"', "char_quote": "'", "escapes": sorted(lexer._ESCAPES),
                   "numeric_escapes": dict(lexer.NUMERIC_ESCAPES)},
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
            {"form": "قاموس[نوع_المفتاح, نوع_القيمة]", "example": "اعمار قاموس[نص, عدد64] = {}"},
            {"form": "مصفوفة[نوع_العناصر, الحجم]", "example": "جدول مصفوفة[عدد64, 3] = [1, 2, 3]"},
            {"form": "مؤشر[نوع_ما_يشير_إليه]", "example": "م مؤشر[عدد64] = جديد(42)"},
            {"form": "داله(أنواع_المعاملات) نوع_الإرجاع", "example": "ف داله(عدد64) عدد64 = ضاعف"},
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


