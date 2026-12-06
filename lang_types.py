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
    "str": "str",
    "char": "char",
    # الأعداد بأحجامها (0.12.0، docs/design-numerics.md القسم 2): «عدد64» و«كسر64» هما int و float الداخليان
    "i8": "i8", "i16": "i16", "i32": "i32", "i64": "int",
    "u8": "u8", "u16": "u16", "u32": "u32", "u64": "u64",
    "f32": "f32", "f64": "float",
    "bool": "bool",
    "void": "void",
    "nil": "none",
    "map": "dict",
    "list": "list",
    "array": "array",
    "pointer": "ptr",
    "raw_pointer": "rawptr",
    "allocator": "allocator",        # 0.7.0: مقبض مخصص (allocators.py)
    "slice": "slice",
    "error": "error",           # بعد 0.7.0: قيمة خطأ (docs/errors-design.md)
}

# الأنواع العددية العشرة، أنواع قيم كاملة (0.12.0): الاسم الداخلي -> (البتات، بإشارة؟، كسر؟). كانت «عدد32» وأخواتها
# أنواع عناصر لا تُكتب إلا في مؤشر[...] وشريحة[...] (("sized", الاسم)، أُزيل)، والقيمة عدد أو كسر
NUMERIC_INFO = {
    "i8": (8, True, False), "i16": (16, True, False), "i32": (32, True, False), "int": (64, True, False),
    "u8": (8, False, False), "u16": (16, False, False), "u32": (32, False, False), "u64": (64, False, False),
    "f32": (32, True, True), "float": (64, True, True),
}
INTEGER_TYPES = tuple(t for t, (_b, _s, is_float) in NUMERIC_INFO.items() if not is_float)
FLOAT_TYPES = ("f32", "float")
# «بايت» اسم آخر لـ «طبيعي8» تماماً (قرار المالك، design-numerics القسم 0ب، س3)
TYPE_ALIASES = {"byte": "u8"}
# الأسماء التي أُزيلت في 0.12.0 ← ما يُكتب بدلها (E0456)
REMOVED_TYPE_NAMES = {}   # 0.18.0: لا أسماء أنواع مُزالة في الصيغة الإنجليزية (كانت عدد/كسر/حجم العربية)

# نص_سي: اسم آخر لـ مؤشر[طبيعي8] (char * في C): بايتات منتهية بصفر بلا طول. يُبنى بـ نص_سي(ن[, م]) ويُقرأ بـ من_نص_سي
C_STRING = ("ptr", "u8")


# أسماء الأنواع العددية (اسم ← الداخلي): دوال التحويل باسم النوع (عدد32(س)...) وأسماؤها
NUMERIC_TYPE_NAMES = {}


def is_sized(t):
    """«النوع ثابت الحجم» (("sized", الاسم)) أُزيل في 0.12.0: الأعداد كلها أنواع قيم. يبقى للمواضع التي تفحصه."""
    return False


def value_type(t):
    return t


def is_integer(t):
    return t in INTEGER_TYPES


def is_float_type(t):
    return t in FLOAT_TYPES


def int_bounds(t):
    """(الأصغر، الأكبر) لنوع صحيح."""
    bits, signed, _ = NUMERIC_INFO[t]
    return (-(1 << (bits - 1)), (1 << (bits - 1)) - 1) if signed else (0, (1 << bits) - 1)


def widens(src, dst):
    """
    التوسيع الآمن الضمني (design-numerics القسم 4.1): كل قيمة من src قيمة من dst. الصحيح بإشارة إلى أعرض بإشارة،
    والطبيعي إلى أعرض طبيعي أو إلى أعرض بإشارة، وكسر32 إلى كسر64؛ ولا صحيح إلى كسر ضمناً.
    """
    if src == dst:
        return True
    if src not in NUMERIC_INFO or dst not in NUMERIC_INFO:
        return False
    sb, ss, sf = NUMERIC_INFO[src]
    db, ds, df = NUMERIC_INFO[dst]
    if sf or df:
        return sf and df and db > sb
    if ss:
        return ds and db > sb
    return db > sb


def peer_type(a, b):
    """النوع الذي يسع نوعي طرفي عملية بلا خسارة (القسم 4.2)، أو None: الخلط الممنوع (E0458)."""
    if widens(a, b):
        return b
    if widens(b, a):
        return a
    return None


def is_slice(t):
    return isinstance(t, tuple) and bool(t) and t[0] == "slice"

# أنواع تُكتب في تواقيع الدوال الخارجية (خارجي) غير الأعداد. الأعداد العشرة أنواع اللغة نفسها منذ 0.12.0
# (design-numerics القسم 3هـ): «عدد32» في التوقيع قيمة عدد32 بلا فحص عند النداء، و«حجم» أُزيل (طبيعي64).
# الاسم -> (نوع اللغة، وصف نوع C)
EXTERN_TYPES = {
    "bool": ("bool", {"c": "bool"}),
    "char": ("char", {"c": "char32"}),
    "str": ("str", {"c": "str"}),
    "str?": (("opt", "str"), {"c": "str", "nullable": True}),     # منذ 0.11.0 (كان نص_او_لاشيء للمعاملات وحدها)
    "owned_str": ("str", {"c": "str", "owned": True}),
    "raw_pointer": ("rawptr", {"c": "rawptr"}),
    "c_str": (C_STRING, {"c": "ptr", "type": C_STRING}),
    "void": ("void", {"c": "void"}),
}
C_NUMERIC_NAMES = {"i8": "int8_t", "i16": "int16_t", "i32": "int32_t (int)", "int": "int64_t (long on Linux x86-64 only; long on Windows is 4 bytes: i32)",
                   "u8": "uint8_t", "u16": "uint16_t", "u32": "uint32_t", "u64": "uint64_t (size_t)",
                   "f32": "float", "float": "double"}
for _name, _internal in ARABIC_TYPES.items():
    if _internal in NUMERIC_INFO:
        _bits, _signed, _is_float = NUMERIC_INFO[_internal]
        EXTERN_TYPES[_name] = (_internal,
                               {"c": ("double" if _bits == 64 else "float") if _is_float else "int", "bits": _bits,
                                "signed": _signed})
EXTERN_TYPES["byte"] = EXTERN_TYPES["u8"]
EXTERN_C_NAMES = {
    "bool": "bool", "char": "uint32_t (a code point)",
    "str": "const char * (UTF-8, copied on return; never NULL)", "str?": "const char * accepting NULL (nil)",
    "owned_str": "char * copied and then freed with free (on return)", "raw_pointer": "void *",
    "c_str": "char * ending in a zero, passed as it is (no copy)", "void": "void (on return)",
}
EXTERN_C_NAMES.update({name: C_NUMERIC_NAMES[internal] for name, internal in ARABIC_TYPES.items()
                       if internal in NUMERIC_INFO})
EXTERN_C_NAMES["byte"] = C_NUMERIC_NAMES["u8"]

INTERNAL_TO_ARABIC = {v: k for k, v in ARABIC_TYPES.items()}
NUMERIC_TYPE_NAMES.update({name: internal for name, internal in ARABIC_TYPES.items() if internal in NUMERIC_INFO})
NUMERIC_TYPE_NAMES.update({alias: ARABIC_TYPES[target] for alias, target in TYPE_ALIASES.items()})

# مجموعة الأخطاء القياسية (docs/errors-design.md، القسم 3): رقم الخطأ موضعه فيها + 1 (0 النجاح). أخطاء البرنامج
# (اخطاء:) تُرقَّم بعدها؛ يملأ ERROR_NAMES المحلل الدلالي لكل ترجمة، ويقرؤه المولّد لطباعة الاسم.
STANDARD_ERRORS = ("NotFound", "PermissionDenied", "AlreadyExists", "NotAFile", "NotADirectory", "NotText", "TooLarge", "InvalidFormat",
                   "OutOfRange", "OutOfMemory", "SystemFailure")
ERROR_NAMES = list(STANDARD_ERRORS)


# التعدادات: اسم التعداد -> أسماء أعضائه بترتيبها؛ يملؤه المحلل الدلالي لكل ترجمة ويقرؤه المولّد (الطباعة)
ENUMS = {}
# قيمة كل عضو وعرض التعداد (0.14.0، design-types-survey القرار 5): {الاسم: {"values": [عدد...]، "width": "i32"...}}.
# التعداد يُخزَّن بقيمة عضوه في عرضه؛ وبلا قيم مكتوبة القيمة موضعه والعرض i32، كما كان قبل 0.14.0
ENUM_INFO = {}
# الصفوف (0.14.0، design-types-survey القرارات 2–4): هياكل بلا اسم، اسمها صيغتها «(خارج عدد64, باقي عدد64)»؛ صفّان بالأسماء
# والأنواع نفسها نوع واحد. {الاسم: (أسماء الحقول، أنواعها)}، يملؤه المحلل ويسجّله المولّد قبل توليد الشيفرة
TUPLES = {}

# السمات (0.17.0، design-generics 5): اسم السمة -> {"param": معامل نوعها، "methods": [(الاسم، المعاملات،
# نوع الإرجاع)]، "requires": أسماء سمات تضمّها}. يملؤه المحلل الدلالي لكل ترجمة.
TRAITS = {}
# التحقيقات: مفتاح النوع (type_key) -> مجموعة أسماء السمات التي يحققها، معلنةً أو مدمجةً
TRAIT_IMPLS = {}


# السمات القياسية (design-generics 5.3 و16.7): تعريفها يُسجّله المحلل، وتحقيق الأنواع المدمجة لها
# يعلنه المجمّع. «عددي» للأعداد العشرة وحدها: لا يحققه المبرمج (16.7).
STANDARD_TRAITS = ("Equatable", "Comparable", "Hashable", "Printable", "Numeric")
BUILTIN_ONLY_TRAITS = ("Numeric",)


def builtin_trait_impls():
    """تحقيق الأنواع المدمجة للسمات القياسية: {مفتاح النوع: مجموعة أسماء}."""
    impls = {}

    def add(t, *names):
        impls.setdefault(type_key(t), set()).update(names)

    for t in NUMERIC_INFO:
        # الأعداد كلها تُقارن وتُساوى وتُطبع وتصلح للحساب؛ والصحيحة وحدها تُجزَّأ (الكسور مفاتيح رديئة)
        add(t, "Equatable", "Comparable", "Printable", "Numeric")
        if not NUMERIC_INFO[t][2]:
            add(t, "Hashable")
    for t in ("str", "char", "bool"):
        add(t, "Equatable", "Hashable", "Printable")
    for t in ("str", "char"):
        add(t, "Comparable")       # النص والرمز يُرتَّبان معجمياً
    add("bool", "Comparable")       # خطاء < صواب
    return impls


def type_key(t):
    """مفتاح ثابت للنوع في جداول السمات: النص للأنواع المفردة، وصيغتها للمركّبة."""
    if isinstance(t, str):
        return t
    if isinstance(t, tuple) and len(t) >= 2 and t[0] in ("struct", "enum"):
        return f"{t[0]}:{t[1]}"
    return repr(t)


def implements(t, trait):
    """هل يحقق النوع t السمة trait (مع السمات التي تضمّها السمة)؟"""
    return trait in TRAIT_IMPLS.get(type_key(t), ())


def missing_traits(t, traits):
    """أسماء السمات المطلوبة التي لا يحققها النوع t، بترتيبها."""
    have = TRAIT_IMPLS.get(type_key(t), ())
    return [name for name in traits if name not in have]


def is_tuple(t):
    return isinstance(t, tuple) and len(t) == 2 and t[0] == "struct" and t[1] in TUPLES


def enum_width(name):
    """النوع الصحيح الداخلي لعرض التعداد (i32 افتراضياً)."""
    info = ENUM_INFO.get(name)
    return info["width"] if info else "i32"


def enum_values(name):
    """قيم الأعضاء بترتيب تعريفها."""
    info = ENUM_INFO.get(name)
    return list(info["values"]) if info else list(range(len(ENUMS.get(name, ()))))


def is_enum(t):
    return isinstance(t, tuple) and bool(t) and t[0] == "enum"


def is_tagged_union(name):
    """هل التعداد موسوماً (له حمولة في عضو واحد على الأقل)؟"""
    return bool(ENUM_INFO.get(name, {}).get("is_tagged_union", False))


def member_payload(enum_name, member_index):
    """قائمة حقول الحمولة [(اسم_الحقل، النوع_الداخلي)] للعضو رقم member_index، أو [] إن لم تكن له حمولة."""
    info = ENUM_INFO.get(enum_name)
    if info is None:
        return []
    payloads = info.get("payloads", [])
    if member_index < len(payloads):
        return payloads[member_index]
    return []


def error_code(name):
    return ERROR_NAMES.index(name) + 1


def is_fallible(t):
    """!ن: ("fallible", ن)."""
    return isinstance(t, tuple) and bool(t) and t[0] == "fallible"

# نوع خاص يُعطى للتعابير التي فشل فحصها؛ يمنع تكرار الأخطاء المتسلسلة
UNKNOWN = "<unknown>"

PRIMITIVE_TYPES = tuple(NUMERIC_INFO) + ("str", "char", "bool")
DICT_KEY_TYPES = INTEGER_TYPES + ("str", "char", "bool")


def is_dict_key(t):
    """
    أنواع مفاتيح القاموس: نص، عدد، رمز، منطقي، وعضو تعداد؛ ومنذ 0.17.0 كل نوع يحقق
    'Hashable' (design-generics 5.7) — هيكل المبرمج بتجزئته ومساواته المكتوبتين أو المشتقتين.
    """
    if t in DICT_KEY_TYPES or (isinstance(t, tuple) and t[0] == "enum"):
        return True
    return implements(t, "Hashable")
CONTAINER_KINDS = ("array", "list", "dict")

# أسماء أنواع شائعة قد يكتبها المستخدم بدل أسماء اللغة
TYPE_SYNONYMS = {
    "number": "i64", "randint": "i64", "int": "i64", "integer": "i64", "long": "i64",
    "float": "f64", "float": "f32", "double": "f64", "byte": "byte", "size_t": "u64",
    "string": "str", "string": "str", "string": "str", "str": "str",
    "char": "char", "char": "char",
    "bool": "bool", "boolean": "bool", "boolean": "bool",
    "list": "list", "list": "list", "dict": "map", "void": "void",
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
        return "unknown"
    if isinstance(t, str):
        return INTERNAL_TO_ARABIC.get(t, t)
    if isinstance(t, tuple):
        if t[0] == "struct":
            if t[1] in TUPLES:
                return t[1]                 # الصف باسمه المكتوب (0.14.0)
            return f"struct {struct_display(t[1])}"
        if t[0] == "array":
            return f"array[{type_to_arabic(t[1])}, the size {t[2]}]"
        if t[0] == "list":
            return f"list[{type_to_arabic(t[1])}]"
        if t[0] == "dict":
            return f"map[{type_to_arabic(t[1])}, {type_to_arabic(t[2])}]"
        if t[0] == "ptr":
            return f"pointer[{type_to_arabic(t[1])}]"
        if t[0] == "slice":
            return f"slice[{type_to_arabic(t[1])}]"
        if t[0] == "func":
            return f"func({', '.join(type_to_arabic(p) for p in t[1])}) {type_to_arabic(t[2])}"
        if t[0] == "fallible":                  # 0.19.0: الصيغة في المصدر زوج (قيمة، خطأ؟)
            inner = type_to_arabic(t[1])
            return "error?" if inner == "void" else f"({inner}, error?)"
        if t[0] == "opt":
            inner = type_to_arabic(t[1])
            return f"({inner})?" if " " in inner else f"{inner}?"
        if t[0] == "enum":
            return t[1]
        if t[0] == "kind":
            if t[1] == "struct":
                return f"struct {struct_display(t[2])}"
            return INTERNAL_TO_ARABIC.get(t[1], t[1])
        if t[0] == "param":
            return t[1]  # معامل النوع باسمه
        if t[0] == "generic":
            # نسخة معمَّم لم تكتمل: ("generic", الاسم, وسائطه...)، تُعرض كما تُكتب (كومة[ن])
            # لا تمثيلاً داخلياً (0.17.3)
            args = ", ".join(str(a) if isinstance(a, int) else type_to_arabic(a) for a in t[2:])
            return f"{t[1]}[{args}]" if args else str(t[1])
    return str(t)


def is_numeric(t):
    return t in NUMERIC_INFO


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
    if widens(value, target):
        return True            # التوسيع الآمن الضمني (design-numerics القسم 4.1)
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
            if not inner:
                return None
            return "error?" if inner == "void" else f"({inner}, error?)"
        if t[0] == "opt":
            inner = type_to_source(t[1])
            return f"{inner}?" if inner else None
        if t[0] == "func":
            params = [type_to_source(p) for p in t[1]]
            ret = type_to_source(t[2])
            return f"func({', '.join(params)}) {ret}" if all(params) and ret else None
        parts = [str(x) if isinstance(x, int) else type_to_source(x) for x in t[1:]]
        if t[0] in ("list", "dict", "array", "ptr", "slice") and all(parts):
            return f"{INTERNAL_TO_ARABIC[t[0]]}[{', '.join(parts)}]"
    return None


def is_kind_spec(t):
    """مواصفة «أي حاوية من هذا الصنف» (قائمة بلا نوع عناصر، أو اسم هيكل)."""
    return isinstance(t, tuple) and bool(t) and t[0] == "kind"


def is_type_param(t):
    """معامل نوع صريح: ("param", "ن") من داله اسم[ن](...)."""
    return isinstance(t, tuple) and len(t) == 2 and t[0] == "param"


def is_pending_generic(t):
    """نسخة معمَّم لم تكتمل بعد: ("generic", الاسم, وسائطه) وفيها معامل نوع (0.16.0)."""
    return isinstance(t, tuple) and len(t) >= 2 and t[0] == "generic"


# نسخ المعمَّم المولَّدة: الاسم المشوَّه -> (اسم القالب، وسائطه الملموسة). يملؤه المحلل عند كل نسخة،
# وبه يُوحَّد نوع مكتوب «كومة[ن]» مع نسخة ملموسة «كومة[عدد64]» (0.17.0)
GENERIC_INSTANCE_ARGS = {}


def generic_instance_of(t):
    """(اسم القالب، وسائطه) لنسخة معمَّم ملموسة، أو None لغيرها."""
    if isinstance(t, tuple) and len(t) >= 2 and t[0] in ("struct", "enum"):
        return GENERIC_INSTANCE_ARGS.get(t[1])
    return None


def is_concrete(t):
    """نوع محدد بالكامل: لا مواصفة 'kind' بداخله ولا نوع مجهول."""
    if t == UNKNOWN or is_kind_spec(t):
        return False
    if is_type_param(t) or is_pending_generic(t):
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
    if is_type_param(spec):
        return True  # معامل النوع يطابق أي نوع; التحقق الحقيقي في unify_type_params
    if is_pending_generic(spec):
        # «كومة[ن]» تطابق أي نسخة من «كومة»؛ وسائطها تُفحص في unify_type_params
        instance = generic_instance_of(actual)
        return instance is not None and instance[0] == spec[1] and len(instance[1]) == len(spec) - 2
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


def substitute_type_params(t, bindings):
    """يستبدل معاملات النوع ("param", "ن") في النوع t بقيمها في bindings."""
    if not bindings:
        return t
    if is_type_param(t):
        return bindings.get(t[1], t)
    if isinstance(t, tuple) and t:
        return (t[0],) + tuple(substitute_type_params(e, bindings) for e in t[1:])
    return t


def unify_type_params(spec, actual, bindings):
    """
    يوحّد spec مع actual لاستخراج ربط معاملات النوع.
    يرجع bindings (dict) عند النجاح، أو اسم المعامل المتعارض عند الفشل.
    """
    if actual == UNKNOWN or spec == UNKNOWN:
        return bindings
    if is_type_param(spec):
        param_name = spec[1]
        if param_name in bindings:
            existing = bindings[param_name]
            if existing != actual:
                return param_name  # تعارض
        else:
            bindings[param_name] = actual
        return bindings
    # نوع معمَّم مكتوب بمعاملات (كومة[ن]) مع نسخة ملموسة (كومة[عدد64]): تُوحَّد وسائطهما (0.17.0)
    if is_pending_generic(spec):
        instance = generic_instance_of(actual)
        if instance is None or instance[0] != spec[1] or len(instance[1]) != len(spec) - 2:
            return bindings
        for s, a in zip(spec[2:], instance[1]):
            result = unify_type_params(s, a, bindings)
            if isinstance(result, str):
                return result
        return bindings
    if not isinstance(spec, tuple) or not isinstance(actual, tuple):
        return bindings
    if spec[0] != actual[0] or len(spec) != len(actual):
        return bindings
    for s, a in zip(spec[1:], actual[1:]):
        if isinstance(s, int) or isinstance(a, int):
            continue
        result = unify_type_params(s, a, bindings)
        if isinstance(result, str):
            return result  # تعارض
    return bindings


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
