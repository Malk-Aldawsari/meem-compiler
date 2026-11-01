# my_compiler/lang_types.py
"""
أنواع اللغة: أسماؤها العربية، تمثيلها الداخلي، وقواعد التوافق بينها.

التمثيل الداخلي:
  * الأنواع المفردة نصوص: "int" (عدد)، "float" (كسر)، "str" (نص)، "char" (رمز)،
    "bool" (منطقي)، "void" (فراغ)، "none" (لاشيء).
  * الأنواع المركّبة صفوف (tuple) أولها اسم الصنف:
    ("array", نوع_العنصر, الحجم)، ("list", نوع_العنصر)،
    ("dict", نوع_المفتاح, نوع_القيمة)، ("struct", الاسم)، ("ptr", نوع_ما_يشير_إليه).
  * ("kind", صنف[, اسم_الهيكل]) مواصفة نوع معلن بلا تفاصيل (مثل: ق قائمة = ...).
  * الطبقة المنخفضة: ("slice", نوع_العنصر) شريحة (مؤشر وطول، بالقيمة، لا تملك)، و ("sized", الاسم) نوع عنصر
    بحجم ثابت (عدد32، بايت...) لا يظهر إلا داخل ("ptr", ...) و ("slice", ...).

يستورد منه المحلل الدلالي ومولّد الكود معاً كي لا تتكرر الجداول بينهما.
"""

ARABIC_TYPES = {
    "نص": "str",
    "رمز": "char",
    "عدد": "int",
    "كسر": "float",
    "منطقي": "bool",
    "فراغ": "void",
    "لاشيء": "none",
    "قاموس": "dict",
    "قائمة": "list",
    "مصفوفة": "array",
    "مؤشر": "ptr",
    "مؤشر_خام": "rawptr",
    "مخصص": "allocator",        # 0.7.0: مقبض مخصص (allocators.py)
    "شريحة": "slice",
    "خطأ": "error",             # بعد 0.7.0: قيمة خطأ (docs/errors-design.md)
}

# أنواع عناصر بحجم ثابت (الطبقة المنخفضة، docs/low-level.md): تُكتب نوعَ عنصر في مؤشر[...] و شريحة[...] فقط.
# القيمة في اللغة «عدد» أو «كسر»: القراءة تمدّد إليه، والكتابة تفحص المدى. الاسم -> (نوع القيمة، البتات، بإشارة؟)
SIZED_TYPES = {
    "عدد8": ("int", 8, True), "عدد16": ("int", 16, True), "عدد32": ("int", 32, True),
    "طبيعي8": ("int", 8, False), "طبيعي16": ("int", 16, False), "طبيعي32": ("int", 32, False),
    # طبيعي64 (القرار 12): قراءة قيمة فوق 2^63-1 خطأ تشغيل (لا تتسع في عدد) إلا في بلا_فحص، والكتابة تفحص أنها غير سالبة
    "طبيعي64": ("int", 64, False),
    "كسر32": ("float", 32, True),
}
SIZED_ALIASES = {"بايت": "طبيعي8"}

# نص_سي: اسم آخر لـ مؤشر[طبيعي8] (char * في C): بايتات منتهية بصفر بلا طول. يُبنى بـ نص_سي(ن[, م]) ويُقرأ بـ من_نص_سي
C_STRING = ("ptr", ("sized", "طبيعي8"))


def is_sized(t):
    return isinstance(t, tuple) and bool(t) and t[0] == "sized"


def value_type(t):
    """نوع القيمة كما تراها اللغة لعنصر مخزَّن بالنوع t (عنصر بحجم ثابت قيمته عدد أو كسر)."""
    return SIZED_TYPES[t[1]][0] if is_sized(t) else t


def is_slice(t):
    return isinstance(t, tuple) and bool(t) and t[0] == "slice"

# أنواع تُكتب في تواقيع الدوال الخارجية (خارجي) فقط: حجم القيمة في C. القيمة في اللغة «عدد» أو «كسر» أو «نص»،
# وتُفحص وتُحوَّل عند الاستدعاء. الاسم -> (نوع اللغة، وصف نوع C)
EXTERN_TYPES = {
    "عدد": ("int", {"c": "int", "bits": 64, "signed": True}),
    "عدد32": ("int", {"c": "int", "bits": 32, "signed": True}),
    "عدد16": ("int", {"c": "int", "bits": 16, "signed": True}),
    "عدد8": ("int", {"c": "int", "bits": 8, "signed": True}),
    "طبيعي32": ("int", {"c": "int", "bits": 32, "signed": False}),
    "طبيعي16": ("int", {"c": "int", "bits": 16, "signed": False}),
    "طبيعي8": ("int", {"c": "int", "bits": 8, "signed": False}),
    "حجم": ("int", {"c": "int", "bits": 64, "signed": False}),
    "كسر": ("float", {"c": "double"}),
    "كسر32": ("float", {"c": "float"}),
    "منطقي": ("bool", {"c": "bool"}),
    "رمز": ("char", {"c": "char32"}),
    "نص": ("str", {"c": "str"}),
    "نص؟": (("opt", "str"), {"c": "str", "nullable": True}),     # منذ 0.11.0 (كان نص_او_لاشيء للمعاملات وحدها)
    "نص_مملوك": ("str", {"c": "str", "owned": True}),
    "مؤشر_خام": ("rawptr", {"c": "rawptr"}),
    "نص_سي": (C_STRING, {"c": "ptr", "type": C_STRING}),
    "فراغ": ("void", {"c": "void"}),
}
EXTERN_C_NAMES = {
    "عدد": "int64_t", "عدد32": "int32_t", "عدد16": "int16_t", "عدد8": "int8_t",
    "طبيعي32": "uint32_t", "طبيعي16": "uint16_t", "طبيعي8": "uint8_t", "حجم": "size_t",
    "كسر": "double", "كسر32": "float", "منطقي": "bool", "رمز": "uint32_t (نقطة ترميز)",
    "نص": "const char * (UTF-8، يُنسخ عند الإرجاع؛ لا يكون NULL)", "نص؟": "const char * يقبل NULL (لاشيء)",
    "نص_مملوك": "char * يُنسخ ثم يُحرَّر بـ free (إرجاع)", "مؤشر_خام": "void *", "نص_سي": "char * منتهٍ بصفر، يمرّ كما هو (لا نسخ)", "فراغ": "void (إرجاع)",
}

INTERNAL_TO_ARABIC = {v: k for k, v in ARABIC_TYPES.items()}

# مجموعة الأخطاء القياسية (docs/errors-design.md، القسم 3): رقم الخطأ موضعه فيها + 1 (0 النجاح). أخطاء البرنامج
# (اخطاء:) تُرقَّم بعدها؛ يملأ ERROR_NAMES المحلل الدلالي لكل ترجمة، ويقرؤه المولّد لطباعة الاسم.
STANDARD_ERRORS = ("غير_موجود", "ممنوع", "موجود", "ليس_ملفا", "ليس_مجلدا", "ليس_نصا", "كبير_جدا", "صيغة_خاطئة",
                   "خارج_المدى", "لا_ذاكرة", "فشل_النظام")
ERROR_NAMES = list(STANDARD_ERRORS)


# التعدادات: اسم التعداد -> أسماء أعضائه بترتيبها؛ يملؤه المحلل الدلالي لكل ترجمة ويقرؤه المولّد (الطباعة)
ENUMS = {}


def is_enum(t):
    return isinstance(t, tuple) and bool(t) and t[0] == "enum"


def error_code(name):
    return ERROR_NAMES.index(name) + 1


def is_fallible(t):
    """!ن: ("fallible", ن)."""
    return isinstance(t, tuple) and bool(t) and t[0] == "fallible"

# نوع خاص يُعطى للتعابير التي فشل فحصها؛ يمنع تكرار الأخطاء المتسلسلة
UNKNOWN = "<unknown>"

PRIMITIVE_TYPES = ("int", "float", "str", "char", "bool")
DICT_KEY_TYPES = ("str", "int", "char", "bool")


def is_dict_key(t):
    """أنواع مفاتيح القاموس: نص، عدد، رمز، منطقي، وعضو تعداد."""
    return t in DICT_KEY_TYPES or (isinstance(t, tuple) and t[0] == "enum")
CONTAINER_KINDS = ("array", "list", "dict")

# أسماء أنواع شائعة قد يكتبها المستخدم بدل أسماء اللغة
TYPE_SYNONYMS = {
    "رقم": "عدد", "صحيح": "عدد", "int": "عدد", "integer": "عدد",
    "عشري": "كسر", "float": "كسر", "double": "كسر",
    "نصي": "نص", "سلسلة": "نص", "string": "نص", "str": "نص",
    "حرف": "رمز", "char": "رمز",
    "bool": "منطقي", "boolean": "منطقي", "بولي": "منطقي",
    "list": "قائمة", "قائمه": "قائمة", "dict": "قاموس", "void": "فراغ",
}

# الأنواع التي يفرضها مولّد الكود عند ذكرها صراحةً (المركّبة تأخذ نوع القيمة الفعلي)
SCALAR_ARABIC_TYPES = {k: v for k, v in ARABIC_TYPES.items() if v not in CONTAINER_KINDS + ("ptr",)}


# اسم الهيكل كما يظهر للمستخدم، للهياكل المعرَّفة في وحدات مستوردة (اسمها الداخلي مؤهَّل: وحدة.اسم).
# يملؤه محمِّل الوحدات: الاسم وحده، ومع الوحدة إن عُرّف الاسم نفسه في أكثر من ملف.
STRUCT_DISPLAY = {}


def struct_display(name):
    return STRUCT_DISPLAY.get(name, name)


def type_to_arabic(t):
    if t == UNKNOWN:
        return "غير معروف"
    if isinstance(t, str):
        return INTERNAL_TO_ARABIC.get(t, t)
    if isinstance(t, tuple):
        if t[0] == "struct":
            return f"هيكل {struct_display(t[1])}"
        if t[0] == "array":
            return f"مصفوفة[{type_to_arabic(t[1])}، الحجم {t[2]}]"
        if t[0] == "list":
            return f"قائمة[{type_to_arabic(t[1])}]"
        if t[0] == "dict":
            return f"قاموس[{type_to_arabic(t[1])}, {type_to_arabic(t[2])}]"
        if t[0] == "ptr":
            return f"مؤشر[{type_to_arabic(t[1])}]"
        if t[0] == "slice":
            return f"شريحة[{type_to_arabic(t[1])}]"
        if t[0] == "sized":
            return t[1]
        if t[0] == "func":
            return f"داله({', '.join(type_to_arabic(p) for p in t[1])}) {type_to_arabic(t[2])}"
        if t[0] == "fallible":
            return f"!{type_to_arabic(t[1])}"
        if t[0] == "opt":
            inner = type_to_arabic(t[1])
            return f"({inner})؟" if " " in inner else f"{inner}؟"
        if t[0] == "enum":
            return t[1]
        if t[0] == "kind":
            if t[1] == "struct":
                return f"هيكل {struct_display(t[2])}"
            return INTERNAL_TO_ARABIC.get(t[1], t[1])
    return str(t)


def is_numeric(t):
    return t in ("int", "float")


def is_aggregate_like(t):
    """قوائم/مصفوفات/قواميس/هياكل (أي أي نوع مركّب)."""
    return isinstance(t, tuple) and t[0] in ("array", "list", "dict", "struct", "slice")


def is_optional(t):
    """ن؟ (منذ 0.11.0): ("opt", ن). docs/design-0.11.md، القسم 14."""
    return isinstance(t, tuple) and bool(t) and t[0] == "opt"


def optional(t):
    return t if is_optional(t) or t == UNKNOWN else ("opt", t)


def strip_optional(t):
    return t[1] if is_optional(t) else t


# أنواع تمثيلها مؤشر: ن؟ منها بالتمثيل نفسه، ولاشيء المؤشر الفارغ (القسم 14.2). وغيرها {موجود i1، القيمة}
POINTER_LIKE_KINDS = ("list", "dict", "ptr", "func")


def is_pointer_like(t):
    if t in ("str", "rawptr"):
        return True
    return isinstance(t, tuple) and bool(t) and t[0] in POINTER_LIKE_KINDS


def nullable_pointer(t):
    """مؤشرات C تقبل لاشيء بلا ؟ (القسم 14.4): مؤشر[ن]، مؤشر_خام، نص_سي (مؤشر[طبيعي8])."""
    return t == "rawptr" or is_pointer(t)


def is_assignable(target, value):
    """هل يمكن تخزين قيمة من النوع value في موضع من النوع target؟"""
    if target == UNKNOWN or value == UNKNOWN:
        return True
    if target == value:
        return True
    if target == "float" and value == "int":
        return True            # توسيع تلقائي
    if is_optional(target):
        # لاشيء، أو قيمة من النوع الداخلي (تُلفّ)، أو اختيارية يقبلها الداخلي
        if value == "none":
            return True
        return is_assignable(target[1], strip_optional(value)) and (
            not is_optional(value) or is_assignable(target[1], value[1]))
    if is_pointer(target) and value == "none":
        return True            # لاشيء هو المؤشر الفارغ لأي مؤشر[ن]
    if target == "rawptr" and value == "none":
        return True            # ومؤشر C الخام الفارغ
    if (isinstance(target, tuple) and isinstance(value, tuple) and target[0] == value[0] == "array"
            and is_sized(target[1]) and target[2] == value[2] and is_assignable(value_type(target[1]), value[1])):
        return True            # مصفوفة[طبيعي8, 3] من [4, 5, 6]: كل عنصر يُفحص مداه عند الكتابة
    return False


def is_pointer(t):
    return isinstance(t, tuple) and bool(t) and t[0] == "ptr"


def type_to_source(t):
    """النوع كما يُكتب في الكود (قائمة[عدد]، مصفوفة[كسر, 3]، اسم الهيكل)؛ None إن لم يكن له صيغة."""
    if isinstance(t, str):
        return INTERNAL_TO_ARABIC.get(t) if t != UNKNOWN else None
    if isinstance(t, tuple) and t:
        if t[0] == "struct":
            return struct_display(t[1])
        if t[0] == "kind":
            return struct_display(t[2]) if t[1] == "struct" else INTERNAL_TO_ARABIC.get(t[1])
        if t[0] == "enum":
            return t[1]
        if t[0] == "fallible":
            inner = type_to_source(t[1])
            return f"!{inner}" if inner else None
        if t[0] == "opt":
            inner = type_to_source(t[1])
            return f"{inner}؟" if inner else None
        if t[0] == "func":
            params = [type_to_source(p) for p in t[1]]
            ret = type_to_source(t[2])
            return f"داله({', '.join(params)}) {ret}" if all(params) and ret else None
        parts = [str(x) if isinstance(x, int) else type_to_source(x) for x in t[1:]]
        if t[0] == "sized":
            return t[1]
        if t[0] in ("list", "dict", "array", "ptr", "slice") and all(parts):
            return f"{INTERNAL_TO_ARABIC[t[0]]}[{', '.join(parts)}]"
    return None


def is_kind_spec(t):
    """مواصفة «أي حاوية من هذا الصنف» (قائمة بلا نوع عناصر، أو اسم هيكل)."""
    return isinstance(t, tuple) and bool(t) and t[0] == "kind"


def is_concrete(t):
    """نوع محدد بالكامل: لا مواصفة 'kind' بداخله ولا نوع مجهول."""
    if t == UNKNOWN or is_kind_spec(t):
        return False
    if isinstance(t, tuple) and t and t[0] in ("list", "dict", "array", "ptr", "slice"):
        return all(is_concrete(x) for x in t[1:] if not isinstance(x, int))
    if is_function_type(t):
        return all(is_concrete(p) for p in t[1]) and is_concrete(t[2])
    if is_fallible(t) or is_optional(t):
        return is_concrete(t[1])
    return True


def is_function_type(t):
    """مؤشر دالة: ("func", أنواع المعاملات، نوع الإرجاع)."""
    return isinstance(t, tuple) and bool(t) and t[0] == "func"


def spec_matches(spec, actual):
    """
    هل يطابق النوع الفعلي النوعَ المصرّح به؟ المواصفة قد تكون نوعاً كاملاً (قائمة[عدد]) أو
    جزئية (قائمة، قائمة[نقطة]). لا توسيع داخل الحاويات: قائمة[عدد] ليست قائمة[كسر].
    """
    if actual == UNKNOWN or spec == UNKNOWN:
        return True
    if is_kind_spec(spec):
        if not isinstance(actual, tuple):
            return False
        if spec[1] == "struct":
            return actual[0] == "struct" and actual[1] == spec[2]
        return actual[0] == spec[1]
    if is_pointer(spec) and actual == "none":
        return True                # لاشيء يطابق أي مؤشر
    if is_optional(spec):
        if actual == "none":
            return True
        return spec_matches(spec[1], strip_optional(actual))
    if isinstance(spec, tuple) and spec and spec[0] in ("list", "dict", "array", "ptr", "slice"):
        if not isinstance(actual, tuple) or actual[0] != spec[0] or len(actual) != len(spec):
            return False
        return all(
            (a == b) if isinstance(a, int) and not isinstance(a, bool) else spec_matches(a, b)
            for a, b in zip(spec[1:], actual[1:])
        )
    return spec == actual


def index_assign_is_array_form(existing_type):
    """
    الجملة  اسم[حجم] = [عناصر]  تحتمل معنيين. هي إسناد إلى عنصر إن كان الاسم قائمة أو قاموساً
    (أو مصفوفة عناصرها حاويات)؛ وإلا فهي الصيغة القديمة لتعريف مصفوفة (أو إعادة إسنادها كاملة).
    existing_type: نوع المتغير إن كان معرّفاً، وإلا None. يستخدمها المحلل الدلالي ومولّد الكود معاً.
    """
    if existing_type is None:
        return True
    if isinstance(existing_type, tuple) and existing_type:
        if existing_type[0] in ("list", "dict"):
            return False
        if existing_type[0] == "array":
            elem = existing_type[1]
            return not (isinstance(elem, tuple) and elem and elem[0] in ("list", "array", "dict"))
    return False
