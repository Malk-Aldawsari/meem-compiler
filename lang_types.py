# my_compiler/lang_types.py
"""
أنواع اللغة: أسماؤها العربية، تمثيلها الداخلي، وقواعد التوافق بينها.

التمثيل الداخلي:
  * الأنواع المفردة نصوص: "int" (عدد)، "float" (كسر)، "str" (نص)، "char" (رمز)،
    "bool" (منطقي)، "void" (فراغ)، "none" (لاشيء).
  * الأنواع المركّبة صفوف (tuple) أولها اسم الصنف:
    ("array", نوع_العنصر, الحجم)، ("list", نوع_العنصر)،
    ("dict", نوع_المفتاح, نوع_القيمة)، ("struct", الاسم, ...).
  * ("kind", صنف[, اسم_الهيكل]) مواصفة نوع معلن بلا تفاصيل (مثل: ق قائمة = ...).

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
}

INTERNAL_TO_ARABIC = {v: k for k, v in ARABIC_TYPES.items()}

# نوع خاص يُعطى للتعابير التي فشل فحصها؛ يمنع تكرار الأخطاء المتسلسلة
UNKNOWN = "<unknown>"

PRIMITIVE_TYPES = ("int", "float", "str", "char", "bool")
DICT_KEY_TYPES = ("str", "int", "char", "bool")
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
SCALAR_ARABIC_TYPES = {k: v for k, v in ARABIC_TYPES.items() if v not in CONTAINER_KINDS}


def type_to_arabic(t):
    if t == UNKNOWN:
        return "غير معروف"
    if isinstance(t, str):
        return INTERNAL_TO_ARABIC.get(t, t)
    if isinstance(t, tuple):
        if t[0] == "struct":
            return f"هيكل {t[1]}"
        if t[0] == "array":
            return f"مصفوفة[{type_to_arabic(t[1])}، الحجم {t[2]}]"
        if t[0] == "list":
            return f"قائمة[{type_to_arabic(t[1])}]"
        if t[0] == "dict":
            return f"قاموس[{type_to_arabic(t[1])}, {type_to_arabic(t[2])}]"
        if t[0] == "kind":
            if t[1] == "struct":
                return f"هيكل {t[2]}"
            return INTERNAL_TO_ARABIC.get(t[1], t[1])
    return str(t)


def is_numeric(t):
    return t in ("int", "float")


def is_aggregate_like(t):
    """قوائم/مصفوفات/قواميس/هياكل (أي أي نوع مركّب)."""
    return isinstance(t, tuple) and t[0] in ("array", "list", "dict", "struct")


def is_assignable(target, value):
    """هل يمكن تخزين قيمة من النوع value في موضع من النوع target؟"""
    if target == UNKNOWN or value == UNKNOWN:
        return True
    if target == value:
        return True
    if target == "float" and value == "int":
        return True            # توسيع تلقائي
    if target == "str" and value == "none":
        return True            # نص فارغ المؤشر
    if target == "none" and value in ("str", "none"):
        return True
    return False
