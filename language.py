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
    "if": "if", "match": "switch", "case": "case", "_": "default_case",
    "while": "while", "for": "for", "في": "for_in",
    "danger": "unsafe", "unchecked": "unchecked", "no_default": "no_default",
    "stop": "break", "skip": "continue", "return": "return", "closure": "defer",
    "func": "function_definition", "struct": "struct_definition", "cstruct": "c_struct_definition", "packed": "packed_modifier", "const": "constant_declaration",
    "global": "global_declaration", "import": "import", "as": "alias", "private": "private_modifier",
    "extern": "extern_declaration", "و": "and", "or": "or",
    "try": "try", "iferr": "catch", "err_closure": "errdefer", "خطأ": "error_value", "errors": "error_set",
    "enum": "enum_definition",
    "from": "error_cause", "مع": "error_message",
    "trait": "trait_definition", "impl": "implements",
}
COMPOUND_ROLES = {"غير ذلك": "else", "غير ذلك if": "else_if"}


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
    Keyword("if", "control", "شرط:  if الشرط:", aliases=("إذا",), opens_block=True),
    Keyword("match", "control", "مطابقة قيمة:  match التعبير:", opens_block=True),
    Keyword("case", "control", "فرع داخل match:  case قيمة:   أو   case قيمة or قيمة:   أو   case _:", opens_block=True),
    Keyword("_", "control", "الفرع default في match:  case _:"),
    Keyword("while", "loop", "حلقة شرطية:  while الشرط:", opens_block=True),
    Keyword("for", "loop", "حلقة على عناصر:  for عنصر في المجموعة:", opens_block=True),
    Keyword("في", "loop", "تفصل متغير الحلقة عن المجموعة:  for عنصر في المجموعة:"),
    Keyword("stop", "jump", "الخروج من الحلقة الحالية"),
    Keyword("skip", "jump", "الانتقال إلى الدورة التالية من الحلقة"),
    Keyword("return", "jump", "إرجاع قيمة من الدالة:  return القيمة"),
    Keyword("closure", "jump",
            "تأجيل استدعاء أو إسناد إلى الخروج من الكتلة (نهايتها أو return أو stop أو skip):  closure free(م)"),
    Keyword("try", "jump", "يمرّر خطأ تعبير !ن إلى مستدعي الدالة، وإلا ناتجه الناجح:  س = try ف(...)",
            aliases=("جرب",)),
    Keyword("iferr", "control",
            "يعالج خطأ تعبير !ن:  ف(...) iferr قيمة_بديلة   أو   ف(...) iferr خ:  ثم كتلة فيها stderr «خ»"),
    Keyword("err_closure", "jump",
            "مثل closure، ولا تُنفَّذ إلا إن خرجت الدالة بخطأ:  err_closure free(م)"),
    Keyword("خطأ", "declaration", "قيمة خطأ:  خطأ.NotFound   (ونوع المتغير الذي يحمل خطأً)"),
    Keyword("from", "control", "cause stderr (منذ 0.11.0):  return خطأ.اسم from خ   (stderr السابق يُحفظ ويُطبع بعده)"),
    Keyword("مع", "control", "message stderr (منذ 0.11.0):  return خطأ.اسم مع \"تفصيل\", قيمة   (القيم كوسائط print)"),
    Keyword("enum", "definition", "تعريف enum:  enum لون:  ثم عضو في كل سطر؛ والقيمة لون.احمر", opens_block=True),
    Keyword("trait", "definition",
            "تعريف trait (قدرة بدوال بلا جسم):  trait Comparable[ن]:  ثم  func <(ا ن, ب ن) bool", opens_block=True),
    Keyword("impl", "definition",
            "إعلان تحقيق trait:  struct نقطة impl Comparable:   أو قيد معامل نوع:  func max[ن impl Comparable](...)"),
    Keyword("errors", "declaration", "تعريف أخطاء البرنامج:  errors:  ثم اسم خطأ في كل سطر", opens_block=True),
    Keyword("unchecked", "control", "داخل danger: فهرسة بلا فحص حدود، وتحويل Numeric يقطع بلا فحص range:  unchecked ك[ف]، unchecked u8(س)",
            contextual=True),
    Keyword("no_default", "declaration",
            "ترويسة في أول الوحدة: كل حجز فيها يذكر مخصصه (لا default، ولا وسيط allocator متروك، ولا + على نصين متغيرين، "
            "ولا [...] و{} إلا داخل list_of ونسخ بمخصص)", contextual=True),
    Keyword("danger", "definition", "منطقة الطبقة المنخفضة:  danger:  ثم كتلة، أو  danger func الاسم(...) النوع:", opens_block=True),
    Keyword("func", "definition", "تعريف دالة:  func الاسم(المعامل النوع, ...) نوع_الإرجاع:", opens_block=True),
    Keyword("struct", "definition", "تعريف struct:  struct الاسم:  ثم حقل في كل سطر:  اسم_الحقل النوع [= قيمة افتراضية]", opens_block=True),
    Keyword("cstruct", "definition",
            "struct بتخطيط C (ترتيب الحقول ومحاذاة المنصة) حقوله أنواع C، يُمرَّر مؤشره إلى extern:  cstruct الاسم:   "
            "وللهيكل بلا حشو:  cstruct packed الاسم:", opens_block=True, contextual=True),
    Keyword("packed", "declaration", "بعد cstruct: struct بلا حشو بين الحقول:  cstruct packed الاسم:", contextual=True),
    Keyword("const", "declaration", "تعريف const لا يتغير:  const الاسم = القيمة"),
    Keyword("global", "declaration", "داخل دالة: الإسناد إلى الاسم يعدّل المتغير العام:  global الاسم, الاسم"),
    Keyword("import", "declaration",
            "استيراد وحدة أو ملف:  import math   أو   import \"ادوات/نصوص\"   (في أول الملف)"),
    Keyword("as", "declaration",
            "اسم مؤهَّل للوحدة المستوردة:  import مكتبه as م   ثم   م.دالة(...)؛ واسم الدالة في C بعد تصريح extern",
            contextual=True),
    Keyword("extern", "definition",
            "تصريح دالة من مكتبة C:  extern \"m\" func sqrt(س f64) f64 as \"sqrt\"   (بلا جسم)"),
    Keyword("private", "declaration", "قبل تعريف دالة أو struct أو const: لا يراه من يستورد الملف:  private func مساعدة(...)"),
    Keyword("و", "logic", "true إن تحقق الطرفان (لا يُقيَّم الأيمن إن كان الأيسر خاطئاً)"),
    Keyword("or", "logic", "true إن تحقق أحد الطرفين (لا يُقيَّم الأيمن إن كان الأيسر صواباً)"),
]

# كلمات مركبة يعاملها المحلل اللفظي كرمز واحد أو كتتابع ثابت
COMPOUND_KEYWORDS = [
    {"words": "غير ذلك", "kind": "control", "opens_block": True, "dedent": True,
     "description": "فرع الشرط إن لم يتحقق:  غير ذلك:"},
    {"words": "غير ذلك if", "kind": "control", "opens_block": True, "dedent": True,
     "description": "شرط بديل:  غير ذلك if الشرط:"},
]

CONSTANTS = [
    {"word": "true", "type": "bool", "description": "القيمة المنطقية الصحيحة"},
    {"word": "false", "type": "bool", "description": "القيمة المنطقية الخاطئة"},
    {"word": "nil", "type": "nil", "description": "غياب القيمة"},
]
ALLOCATOR_CONSTANT_INFO = [
    {"word": "system", "type": "allocator", "description": "allocator system (malloc/free) — منذ 0.7.0"},
    {"word": "default", "type": "allocator",
     "description": "المخصص default للبرنامج: system، وكاشف حوله في التشغيل المباشر (منذ 0.10.0) ومع --debug — منذ 0.7.0"},
]

TYPE_DESCRIPTIONS = {
    "raw_pointer": "pointer من مكتبة C (void *): يُخزَّن ويُمرَّر ويُقارن بـ nil، ولا يُفك ولا يُحرَّر بـ free",
    "slice": "pointer وطول على كتلة لا يملكها (من alloc أو chunk أو raw_slice): فهرستها بفحص حدود، وطول(ش) عدد عناصرها:  ش = alloc(byte, 16)",
    "خطأ": "قيمة خطأ باسمها (خطأ.NotFound، أو اسم من errors:): تُقارن بـ == وتُطبع اسمها؛ وهي «خ» في  ف() iferr خ:",
    "str": "str بين علامتي تنصيص مزدوجتين",
    "char": "حرف واحد بين علامتي تنصيص مفردتين",
    "i64": "عدد randint 64 بتاً بإشارة (نوع العدد الصحيح الحرفي، والأطوال والفهارس)",
    "i8": "عدد randint 8 بتات بإشارة (من -128 إلى 127)", "i16": "عدد randint 16 بتاً بإشارة",
    "i32": "عدد randint 32 بتاً بإشارة (int في C)",
    "u8": "عدد طبيعي 8 بتات بلا إشارة (من 0 إلى 255)، واسمه الآخر byte", "u16": "عدد طبيعي 16 بتاً",
    "u32": "عدد طبيعي 32 بتاً", "u64": "عدد طبيعي 64 بتاً (size_t في C)",
    "f64": "عدد كسري 64 بتاً (double؛ نوع الكسر الحرفي)", "f32": "عدد كسري 32 بتاً (float)",
    "bool": "true أو false",
    "void": "نوع إرجاع الدالة التي لا تُرجع قيمة",
    "nil": "نوع القيمة nil",
    "map": "map {مفتاح: قيمة}",
    "list": "list [عناصر] قابلة للزيادة",
    "array": "array ثابتة الحجم، تُنسخ عند الإسناد:  الاسم array[نوع_العناصر, الحجم] = [عناصر]",
    "pointer": "pointer إلى خانة على الكومة تُنشأ بـ new(قيمة) وتُحرَّر بـ free(م) يدوياً؛ يُقرأ ما فيها بـ deref(م)، "
            "وقيمته nil حين لا يشير إلى شيء:  الاسم pointer[نوع_ما_يشير_إليه] = new(قيمة)",
    "allocator": "allocator ذاكرة يُمرَّر صراحة لما يحجز (منذ 0.7.0): system، default، arena(الاصل)، tracker(الاصل)؛ "
            "معامل allocator آخرَ المعاملات يجوز تركه فيُمرَّر default",
}

OPERATOR_INFO = {
    "+": ("arithmetic", "جمع عددين، أو join نصين في str new (لا يجمع نوعين مختلفين)"), "-": ("arithmetic", "طرح أو سالب"), "*": ("arithmetic", "ضرب"),
    "/": ("arithmetic", "قسمة"), "%": ("arithmetic", "باقي القسمة"),
    "==": ("comparison", "يساوي"), "!=": ("comparison", "لا يساوي"), "<": ("comparison", "أصغر من"),
    ">": ("comparison", "أكبر من"), "<=": ("comparison", "أصغر من أو يساوي"),
    ">=": ("comparison", "أكبر من أو يساوي"),
    "!": ("logical", "نفي"),
    "=": ("assignment", "إسناد"), "+=": ("assignment", "زيادة عدد، أو إلحاق str بنص"), "-=": ("assignment", "إنقاص"),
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
            {"form": "list[نوع_العناصر]", "example": "اسماء list[str] = []"},
            {"form": "map[نوع_المفتاح, نوع_القيمة]", "example": "اعمار map[str, i64] = {}"},
            {"form": "array[نوع_العناصر, الحجم]", "example": "جدول array[i64, 3] = [1, 2, 3]"},
            {"form": "pointer[نوع_ما_يشير_إليه]", "example": "م pointer[i64] = new(42)"},
            {"form": "func(أنواع_المعاملات) نوع_الإرجاع", "example": "ف func(i64) i64 = ضاعف"},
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
    lines.append("\n== أنواع تواقيع الدوال الخارجية (extern) ==")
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


