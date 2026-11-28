#!/usr/bin/env python3
# my_compiler/scripts/ar2en.py
"""
Translate Meem source from the Arabic syntax (0.17 and earlier, `.م`) to the English syntax
(0.18.1: `.me`, and `//` or `/* */` comments), following `.specs/english-syntax.md`.

    scripts/ar2en.py FILE.م [-o OUT.me]        one file (prints to stdout with no -o)
    scripts/ar2en.py DIR [-o OUTDIR]           every .م/.meem/.me under DIR, keeping the tree
    scripts/ar2en.py DIR --in-place            rewrite in place, renaming .م and .meem to .me
    scripts/ar2en.py FILE --check              report what could not be translated, change nothing

What it does, in this order, token by token (never inside a string or a comment's text):
  * keywords, types, constants, builtins, standard traits and errors, stdlib modules and their
    members — by the tables below (NAMES), longest name first;
  * `؟` -> `?`, Arabic comma `،` -> `,`, Arabic-Indic digits in numeric literals -> ASCII;
  * identifiers the program itself defines (variables, functions, fields) are **transliterated**
    to ASCII when they are Arabic, because identifiers are ASCII-only in 0.18 (rule 4).

Strings (and the text of comments) keep their UTF-8 bytes untouched (rule 4). A line that
cannot be translated with confidence is left as it is and listed by `--check`.
"""
import argparse
import os
import re
import sys

# ------------------------------------------------------------------ the tables (the spec)
KEYWORDS = {
    "اذا": "if", "غير ذلك اذا": "elif", "غير ذلك": "else", "حالات": "match", "حاله": "case",
    "طالما": "while", "لكل_متوازي": "tzamn for", "لكل": "for", "في": "in", "توقف": "stop",
    "تجاوز": "skip", "ارجع": "return", "داله": "func", "هيكل_سي": "cstruct", "هيكل": "struct",
    "تعداد": "enum", "سمة": "trait", "يحقق": "impl", "ثابت": "const", "عام": "global",
    "خاص": "private", "استورد": "import", "باسم": "as", "خارجي": "extern", "معبّأ": "packed",
    "خطر": "danger", "بلا_فحص": "unchecked", "بلا_افتراضي": "no_default",
    "خاتمه_عند_خطأ": "err_closure", "خاتمه": "closure", "جرّب": "try", "والا": "iferr",
    "اخطاء": "errors", "بسبب": "from", "مع": "with", "و": "and", "او": "or", "تزامن": "tzamn",
    "خطأ": "error",
}
TYPES = {
    "عدد8": "i8", "عدد16": "i16", "عدد32": "i32", "عدد64": "i64",
    "طبيعي8": "u8", "طبيعي16": "u16", "طبيعي32": "u32", "طبيعي64": "u64",
    "كسر32": "f32", "كسر64": "f64", "بايت": "byte", "منطقي": "bool", "نص_مملوك": "owned_str",
    "نص_سي": "c_str", "نص": "str", "رمز": "char", "فراغ": "void", "قائمة": "list", "قاموس": "map",
    "مصفوفة": "array", "شريحة_خام": "raw_slice", "شريحة": "slice", "مؤشر_خام": "raw_pointer",
    "مؤشر": "pointer", "مخصص": "allocator",
}
CONSTANTS = {"صواب": "true", "خطاء": "false", "لاشيء": "nil", "النظام": "system", "الافتراضي": "default"}
BUILTINS = {
    "اطبع": "print", "اقرأ": "read_line", "اقرا": "read_line", "طول_بايت": "byte_len", "طول": "len",
    "اضف": "append", "ادرج": "insert", "احذف": "remove", "يوجد": "has", "نسخ": "copy",
    "قائمة_من": "list_of", "رتب_ب": "sort_by", "رتب": "sort", "اعكس": "reverse", "مفاتيح": "keys",
    "قيم": "values", "مدى": "range", "حلل": "parse", "حوّل": "convert", "حول": "convert",
    "بحث_بايت": "find_byte", "بحث": "find", "يحوي": "contains", "تقسيم": "split",
    "دمج_نصوص": "concat", "دمج": "join", "استبدال": "replace", "قص_الفراغات": "trim", "قص": "substr",
    "جزء_بايت": "byte_slice", "جزء": "sub", "يبدأ_بـ": "starts_with", "ينتهي_بـ": "ends_with",
    "حروف_كبيرة": "upper", "حروف_صغيرة": "lower", "جديد": "new", "محتوى": "deref", "حرر": "free",
    "حاول_احجز": "try_alloc", "احجز_خام": "alloc_raw", "احجز": "alloc", "اعد": "reset",
    "حجم_النوع": "size_of", "ساحة": "arena", "كاشف": "tracker", "مخزن_ثابت": "fixed_buffer",
    "قطعة": "chunk", "من_نص_سي": "from_c_str", "جمع_ملتف": "wrapping_add",
    "طرح_ملتف": "wrapping_sub", "ضرب_ملتف": "wrapping_mul", "ملتف": "wrapping", "خطا_قاتل": "panic",
    "انتهى_الدخل": "eof", "رسالة": "message", "سبب": "cause", "رقم_النظام": "errno",
    "اسم_الخطأ": "error_name", "بايت_عند": "byte_at", "بايتات_نص": "bytes",
    "نص_من_بايتات": "str_from_bytes",
}
TRAITS = {"قابل_للمساواة": "Equatable", "قابل_للمقارنة": "Comparable", "قابل_للتجزئة": "Hashable",
          "قابل_للطباعة": "Printable", "عددي": "Numeric", "تجزئة": "hash"}
ERRORS = {
    "غير_موجود": "NotFound", "ممنوع": "PermissionDenied", "موجود": "AlreadyExists",
    "ليس_ملفا": "NotAFile", "ليس_مجلدا": "NotADirectory", "ليس_نصا": "NotText",
    "كبير_جدا": "TooLarge", "صيغة_خاطئة": "InvalidFormat", "خارج_المدى": "OutOfRange",
    "لا_ذاكرة": "OutOfMemory", "فشل_النظام": "SystemFailure",
}
MODULES = {"رياضيات": "math", "نظام": "os", "ملفات": "fs", "عشوائي": "random", "مسارات": "path",
           "مجموعات": "collections"}
STDLIB = {
    # math
    "باي": "pi", "اويلر": "e", "جذر": "sqrt", "اس": "pow", "مطلق_صحيح": "abs_int", "مطلق": "abs",
    "ارضيه": "floor", "سقف": "ceil", "قرب_الى": "round_to", "قرب": "round", "بتر": "trunc",
    "اصغر_صحيح": "min_int", "اكبر_صحيح": "max_int", "اصغر": "min", "اكبر": "max",
    "جيب_تمام_عكسي": "acos", "جيب_تمام": "cos", "جيب_عكسي": "asin", "جيب": "sin",
    "ظل_عكسي2": "atan2", "ظل_عكسي": "atan", "ظل": "tan", "الى_راديان": "to_radians",
    "الى_درجات": "to_degrees", "لوغاريتم10": "log10", "لوغاريتم2": "log2", "لوغاريتم": "log",
    "اسي": "exp", "قاسم_مشترك": "gcd", "مضاعف_مشترك": "lcm", "ليس_عددا": "is_nan",
    "لا_نهائي": "is_inf", "نسق_عدد": "format_int", "نسق": "format_float",
    # os
    "تاريخ": "DateTime", "سنة": "year", "شهر": "month", "يوم": "day", "ساعة": "hour",
    "دقيقة": "minute", "ثانية": "second", "وسائط": "args", "بيئة": "env", "انهِ": "exit",
    "الوقت": "time", "مؤقت": "monotonic", "التاريخ": "now", "نص_التاريخ": "format_date",
    "نم": "sleep", "خطأ_النظام": "last_error",
    # fs
    "قارئ": "Reader", "كاتب": "Writer", "اقرأ_ملف_بايتات": "read_file_bytes",
    "اكتب_ملف_بايتات": "write_file_bytes", "اقرأ_ملف": "read_file", "اكتب_ملف": "write_file",
    "الحق_بملف": "append_file", "يوجد_ملف": "file_exists", "اقرأ_سطور": "read_lines",
    "سرد_مجلد": "list_dir", "انشئ_مجلد": "create_dir", "احذف_ملف": "remove_file",
    "افتح_للقراءة": "open_read", "افتح_للكتابة": "open_write", "افتح_للالحاق": "open_append",
    "الدخل": "stdin", "الخرج": "stdout", "الخطأ": "stderr", "اقرأ_سطر": "read_line",
    "اغلق": "close", "اكتب_سطر": "write_line", "اكتب": "write", "فرّغ": "flush",
    "اقرأ_بايتات": "read_bytes", "اكتب_بايتات": "write_bytes", "انتقل": "seek",
    "الموضع": "position",
    # random
    "بذرة": "seed", "صحيح": "randint", "نسبة": "float",
    # path
    "ضم": "join", "اسم_الملف": "file_name", "المجلد": "dir_name", "الامتداد": "extension",
    # collections
    "كومة_من": "stack_of", "طابور_من": "queue_of", "مجموعة_من": "set_of", "كومة": "Stack",
    "طابور": "Queue", "مجموعة": "Set", "ادفع_خلفاً": "push_back", "ادفع": "push",
    "اسحب_اماماً": "pop_front", "اسحب": "pop", "اعلى": "top", "طول_كومة": "stack_len",
    "حرر_كومة": "free_stack", "طول_طابور": "queue_len", "حرر_طابور": "free_queue",
    "اضف_اليها": "set_add", "يحوي_عنصر": "set_has", "احذف_منها": "set_remove",
    "طول_مجموعة": "set_len", "حرر_مجموعة": "free_set",
}

# ------------------------------------------------------------------ common identifier words
# Identifiers are the program's own names, so they are not part of the spec. Transliteration
# keeps a program working but reads badly (`اسم` -> `asm`), so the words that appear most in
# Meem programs get a real English name here, word by word, and the rest transliterate.
# Single Arabic letters are the usual stand-ins for x, y, z, a, b, ... in short examples.
IDENTIFIERS = {
    "س": "x", "ص": "y", "ع": "z", "ا": "a", "ب": "b", "ج": "c", "د": "d", "ن": "n", "ق": "q",
    "م": "m", "ك": "k", "ف": "f", "ل": "l", "ه": "h", "ر": "r", "ز": "zz", "ح": "hh", "خ": "e",
    "ش": "sh", "ط": "t", "ت": "tt", "ي": "i", "غ": "g", "ض": "w", "ث": "th", "أ": "a", "إ": "a",
    "اسم": "name", "اسماء": "names", "اسم2": "name2", "الاسم": "name", "لقب": "nickname",
    "نقطة": "point", "نقاط": "points", "نقطه": "point", "مجموع": "total", "قيمة": "value",
    "قيمه": "value", "قيم": "values", "مربع": "square", "مربعات": "squares", "اول": "first",
    "ثان": "second", "ثاني": "second", "ثالث": "third", "اخر": "last", "اخير": "last",
    "عقدة": "node", "عقده": "node", "لون": "color", "الوان": "colors", "اصل": "parent",
    "مكتبه": "library", "مكتبة": "library", "احمر": "red", "اخضر": "green", "ازرق": "blue",
    "اصفر": "yellow", "ابيض": "white", "اسود": "black", "حد": "limit", "اصنع": "make",
    "زوج": "pair", "ازواج": "pairs", "وصف": "describe", "اعمار": "ages", "عمر": "age",
    "جمع": "add", "التالي": "next", "تالية": "next", "تال": "next", "سجل": "record",
    "تحية": "greeting", "جدول": "table", "جداول": "tables", "فارغ": "empty", "فارغة": "empty",
    "فارغه": "empty", "كلمات": "words", "كلمة": "word", "كلمه": "word", "ارقام": "numbers",
    "رقم": "number", "عداد": "counter", "عدّاد": "counter", "عدّادات": "counters",
    "قديم": "old", "ناتج": "result", "نتيجة": "result", "نتيجه": "result", "عدّ": "count",
    "عدد": "count", "عدده": "count", "حساب": "calc", "فهرس": "index", "نسخة": "copy",
    "نسخه": "copy", "راس": "head", "رأس": "head", "مسار": "path", "عناصر": "items",
    "عنصر": "item", "محلي": "local", "محلية": "local", "شبكة": "grid", "شبكه": "grid",
    "كبير": "big", "صغير": "small", "ضعف": "twice", "هدف": "target", "ابناء": "children",
    "ابن": "child", "شجرة": "tree", "لاعب": "player", "دائرة": "circle", "مستطيل": "rect",
    "اقصى": "max", "ادنى": "min", "قارن": "compare", "مقارنة": "comparison", "صندوق": "box",
    "ضاعف": "double", "جذر": "root", "صحه": "health", "سطر": "line", "سطور": "lines",
    "اساس": "base", "وسيط": "arg", "وسيطة": "arg", "حقيبة": "bag", "يسار": "left",
    "يمين": "right", "جديدة": "fresh", "كبّر": "grow", "صفوف": "rows", "صف": "row",
    "حرف": "letter", "حروف": "letters", "خام": "raw", "داخلية": "inner", "داخلي": "inner",
    "رموز": "chars", "زد": "inc", "مخزن": "buffer", "خلية": "cell", "خلايا": "cells",
    "فرز": "sort", "ترتيب": "order", "دالة": "fn", "غريب": "odd", "زوجي": "even",
    "حامل": "holder", "انسخ": "copy_of", "صفّر": "clear", "افتح": "open", "اقفل": "lock",
    "اغلق": "close", "فريق": "team", "مضروب": "factorial", "علبة": "box", "ارتفاع": "height",
    "عرض": "width", "املأ": "fill", "املا": "fill", "اجمع": "sum", "نفّذ": "run",
    "خانات": "slots", "خانة": "slot", "باقي": "rest", "مساحة": "area", "كسور": "fracs",
    "مرر": "pass", "مفتاح": "key", "مفاتيحه": "its_keys", "فرع": "branch", "مركز": "center",
    "عامة": "shared", "عميقة": "deep", "عميق": "deep", "آمنة": "safe", "اخرى": "other",
    "جملة": "sentence", "جمله": "sentence", "درجة": "grade", "درجات": "grades",
    "دورة": "round", "دوره": "round", "رحّب": "welcome", "سالب": "negative", "موجب": "positive",
    "مدخل": "entry", "منطق": "flag", "نشط": "active", "نوع": "kind", "نصف": "half",
    "محمد": "mohamed", "اتجاه": "dir", "شغّل": "start", "مكرر": "repeated", "شخص": "person",
    "وعاء": "vessel", "سيء": "bad", "بكسل": "pixel", "خطوة": "step", "سابق": "prev",
    "ناقص": "missing", "شكل": "shape", "أشكال": "shapes", "ورقة": "leaf", "قوه": "power",
    "طاقة": "power", "الى": "to", "غلاف": "wrapper", "موضع": "pos", "مواضع": "places",
    "مشترك": "shared", "مشتركة": "shared", "اشياء": "things", "شيء": "thing", "اختر": "pick",
    "عمليات": "ops", "عملية": "op", "نصوص": "texts", "اسعار": "prices", "اغراض": "goods",
    "تم": "done", "حالة": "state", "حالي": "current", "فشل": "fail", "اعداد": "numbers",
    "ترتيب_الخاتمات": "closure_order", "حاوية": "box", "حاويات": "boxes", "حاويه": "box",
    "معجم": "dict", "يحذف": "removes", "يستبدل": "replaces", "يكبّر": "grows",
    "عنوان": "address", "معكوس": "reversed", "مرتب": "sorted", "كبيرة": "big",
    "بداية": "start", "نهاية": "end", "مرات": "times", "حلقة": "loop", "حلقه": "loop",
    "طول": "length", "حجم": "size", "ذاكرة": "memory", "كتلة": "block", "كتله": "block",
    "كتل": "blocks", "ساحه": "arena", "ساحة": "arena", "الكاشف": "tracker", "افتراضي": "default",
    "بديل": "fallback", "بدائل": "fallbacks", "مفقود": "missing", "ليس": "not", "نعم": "yes",
    "لا": "no", "ربما": "maybe", "مجهول": "unknown", "مجهولة": "unknown", "عادي": "plain",
    "عادية": "plain", "فاشلة": "failing", "ناجحة": "passing", "تحقق": "verify", "افحص": "check",
    "ابحث": "find", "وجد": "found", "محرر": "freed", "محررة": "freed", "حُرّر": "freed",
    "بقي": "left", "مهمل": "dropped", "مبكر": "early", "متأخر": "late", "لاحق": "later",
    "مقدار": "amount", "بمقدار": "by", "سرعه": "speed", "سعه": "capacity", "صانع": "maker",
    "مبتدئ": "beginner", "منقول": "moved", "موقع": "site", "اقوى": "strongest",
    "القاب": "nicknames", "بطاقة": "card", "رصيد": "balance", "قل": "say", "اعمل": "work",
    "صنع": "made", "صدّر": "export", "ينجح": "succeeds", "عمل": "work", "قفل": "lock",
    "عامل": "worker", "خصائص": "props", "مقبض": "handle", "مختلط": "mixed", "مضغوط": "packed",
    "اطراف": "ends", "بيت": "house", "مدينه": "city", "مدن": "cities", "دوله": "country",
    "موظف": "employee", "موظفون": "employees", "محتويات": "contents", "مجلد": "folder",
    "اقسام": "sections", "قسم": "section", "احياء": "districts", "حي": "district",
    "توائم": "twins", "متوسط": "average", "نسب": "ratios", "فلتر": "filter", "تقرير": "report",
    "ملخص": "summary", "علامة": "mark", "علامات": "marks", "ايام": "days", "ساعات": "hours",
    "سنه": "year", "فصل": "season", "شتاء": "winter", "صيف": "summer", "مدار": "orbit",
    "صورة": "image", "دوار": "spinner", "تصادم": "clash", "بادئة": "prefix", "مرور": "pass",
    "هوية": "id", "نفسها": "itself", "محتواها": "its_content", "استعمل": "use",
    "يستعمل": "uses", "تجاهل": "ignore", "كتب": "wrote", "رف": "shelf", "ارفف": "shelves",
    "خر": "out", "دخل": "in", "مراحل": "stages", "مرحلة": "stage", "حيي": "greet",
    "ذاتي": "self", "ذاتية": "self", "ربّع": "square_of", "اطرح": "sub", "اقسم": "div",
    "ضرب": "mul", "قسمة": "div", "صفر": "zero", "حدود": "bounds", "سين": "x_axis",
    "صاد": "y_axis", "مضاعف": "multiple", "محيط": "perimeter", "ما": "what", "مستقل": "standalone",
    "اب": "parent", "اعمق": "deeper", "عمق": "depth", "كل": "all", "قلم": "pen",
    "حائط": "wall", "لونه": "its_color", "جيوب": "pockets", "حقائب": "bags", "خزائن": "cabinets",
    "شبكات": "grids", "مصفوفات": "arrays", "ثوابت": "consts", "متجه": "vector",
    "قاعدة": "base", "غريبة": "odd", "ارضية": "floor", "وتر": "hypot", "بيئة": "env",
    "وضع": "mode", "عدّل": "update", "احفظ": "save", "بدّل": "swap", "بدل": "swap",
    "غيّر": "change", "ارسم": "draw", "ازاحة": "shift", "ازاحه": "shift", "سليم": "sound",
    "سليمة": "sound", "سليمه": "sound", "يرجع": "returns", "اسرار": "secrets", "سر": "secret",
    "مخفي": "hidden", "علنية": "public", "داخل": "inside", "خارج": "outside", "مساعدة": "helper",
    "ابعاد": "dims", "مخزون": "stock", "المخزون": "stock", "ترحيب": "welcome", "كود": "code",
    "نجح": "passed", "معطل": "disabled", "معطوب": "broken", "خطرة": "unsafe", "صيغة": "form",
    "ركب": "build", "حلّل": "parse", "فاصل": "sep", "ثلاثي": "triple", "عشرة": "ten",
    "اثنان": "two", "اثنين": "two", "احد": "one", "ثلاثمئة": "three_hundred", "شدة": "intensity",
    "هندي": "indic", "هروب": "escape", "متوقف": "stopped", "محاوله": "attempt", "مرتبة": "ranked",
    "مسافات": "spaces", "مسافة": "space", "منسوخ": "copied", "خالية": "empty", "احتياط": "spare",
    "بالطول": "by_length", "امتداد": "ext", "كامل": "full", "طبّق": "apply", "حرّك": "move",
    "اقارب": "neighbors", "قريب": "near", "باق": "rest", "ولد": "born", "ولّد": "gen",
    "مؤكد": "sure", "بعثر": "scatter", "تطبع": "prints", "ادفع": "push", "انزل": "pop",
    "القاع": "bottom", "بجسم": "with_body", "اظهر": "show", "اعرض": "show", "اما": "either",
    "افشل": "fail_now", "فحص": "check", "تقدير": "estimate", "تنفيذ": "exec",
    "صلاحيات": "perms", "قراءة": "read", "كتابة": "write", "ثلاث": "three", "طويل": "long",
    "مهيأ": "initialized", "تهيئة": "init", "مطلق": "abs", "مرجعية": "refcount",
    "فيبوناتشي": "fib", "اوصاف": "descriptions", "وسوم": "tags", "وسم": "tag", "مم": "mm",
    "دن": "dn", "حرر": "release", "اطلق": "release", "احجز": "grab", "طرف": "end",
    "لوحة": "board", "شفافيه": "alpha", "محفوظات": "history", "مهلة": "timeout",
    # كلمات أسماء إضافية (من أسماء ملفات الاختبارات، 0.18.0)
    "اتحاد": "union", "اثناء": "during", "اختياري": "optional", "ادوات": "tools",
    "ارجاع": "return", "ازاله": "removing", "اساسيات": "basics", "استدعاء": "call",
    "استعاره": "borrow", "استعمال": "use", "استيراد": "import", "اسطر": "lines",
    "اسما": "name", "اسمان": "two_names", "اسمية": "nominal", "اسناد": "assign",
    "اصدار": "release", "اغلاقه": "closing_it", "افتراضية": "default", "اقواس": "brackets",
    "الاخطاء": "errors", "الادراج": "insert", "الارجاع": "return", "الاستدعاء": "call",
    "الاستنتاج": "inference", "الاشارة": "sign", "الانواع": "types", "البتات": "bits",
    "الترجمة": "compile", "التصريح": "declaration", "التعريف": "definition", "التفاف": "wrapping",
    "التقييم": "evaluation", "التمرير": "passing", "الحاجز": "guard", "الحد": "limit",
    "الحدود": "bounds", "الحرفيات": "literals", "الحقول": "fields", "الخروج": "exit",
    "الدوال": "functions", "الذاكرة": "memory", "الزامي": "required", "الفهرس": "index",
    "الفهرسة": "indexing", "القائمة": "list", "اللغة": "language", "المؤهل": "qualified",
    "المدمجات": "builtins", "المدى": "range", "المستخدم": "user", "النداء": "call",
    "النوع": "type", "الهروب": "escape", "امان": "safety", "انواع": "types",
    "باحجامها": "sized", "بالاسم": "by_name", "بالبايت": "by_byte", "بالقيمة": "by_value",
    "بالنقطة": "dot", "بايتات": "bytes", "بحقل": "with_field", "بخطوة": "with_step",
    "بسطر": "with_line", "بعد": "after", "بقيم": "with_values", "بقيمة": "by_value",
    "بلا": "no", "بمخصص": "with_allocator", "بمقارن": "with_comparator", "تتبع": "trace",
    "تحذير": "warning", "تحذيرات": "warnings", "تحرير": "free", "تحكم": "control",
    "تحويل": "convert", "تحويلات": "casts", "ترجع": "returns", "ترميز": "encoding",
    "تسريب": "leak", "تشغيل": "runtime", "تعابير": "expressions", "تعاد": "reset",
    "تعارض": "conflict", "تعبير": "expression", "تعدادات": "enums", "تعذر": "failed",
    "تقصد": "you_mean", "تقييم": "evaluation", "تملك": "owns", "توسيع": "widening",
    "جرب": "try", "حاول": "try", "حجب": "shadow", "حذف": "remove",
    "حرفيات": "literals", "حرفية": "literal", "حقل": "field", "خارجها": "outside_it",
    "خاطئ": "wrong", "خاطئة": "bad", "خطا": "error", "خيوط": "threads",
    "دائري": "circular", "دفعة": "batch", "دقة": "precision", "دلالي": "semantic",
    "دوال": "functions", "ذلك": "that", "رئيسي2": "main", "رقمية": "numeric",
    "زائدة": "trailing", "ست": "six", "سداسية": "hex", "سريع": "fast",
    "سلسله": "chain", "سوء": "misuse", "سي": "c", "سيئ": "bad",
    "سيئة": "bad", "سياق": "context", "صارم": "strict", "صالح": "valid",
    "صريحة": "explicit", "صيغ": "forms", "ضمنية": "implicit", "طباعة": "print",
    "طبقة": "layer", "طرح": "sub", "عبر": "through", "عشري": "decimal",
    "عكسي": "callback", "علم": "flag", "على": "by", "عميقه": "deep",
    "عند": "at", "عودية": "recursion", "غموض": "ambiguity", "فاصلة": "comma",
    "فك": "unpack", "فهرسة": "indexing", "فوقه": "over_it", "قاتل": "fatal",
    "قبل": "before", "قديمه": "old", "قوائم": "lists", "قواميس": "maps",
    "قوس": "bracket", "قياس": "measure", "كسر": "float", "كشف": "debug",
    "كشف_الذاكرة": "memory_debug", "كقيمة": "as_value", "لانهاية": "infinity", "لانهايه": "infinity",
    "لفظي": "lexical", "لم": "not", "مؤقتات": "temporaries", "مؤهّل": "qualified",
    "ماسي": "diamond", "مالك": "owner", "مبهم": "opaque", "متتالية": "chained",
    "متروك": "left", "متعارض": "conflicting", "متعدد": "multi", "متعددة": "many",
    "متعدي": "transitive", "متغير": "variable", "متغيرا": "variable", "متغيرات": "variables",
    "متنوعة": "various", "مجلدين": "two_folders", "محجوز": "reserved", "محجوزة": "reserved",
    "مختصر": "short", "مخصصات": "allocators", "مدعوم": "supported", "مدمج": "builtin",
    "مدمجة": "builtin", "مرتبطة": "related", "مرتين": "twice", "مركب": "compound",
    "مزال": "removed", "مزالة": "removed", "مزدوج": "double", "مساواة": "equality",
    "مسموح": "allowed", "مسموحة": "allowed", "مشروع": "project", "معامل": "param",
    "معاملا": "as_param", "معلق": "pending", "معمّم": "generic", "معمّمة": "generic",
    "مغلق": "closed", "مفقودة": "missing", "مكتبات": "libraries", "ملغاة": "cancelled",
    "ملف": "file", "برنامج": "program", "مصحح": "fixed", "ممتدة": "continued", "ممتلئ": "full", "من": "from",
    "منتصف": "middle", "منخفضة": "low", "مهملة": "dropped", "مواد": "items",
    "موسوم": "tagged", "ميزات": "features", "ناقصة": "missing", "نحوي": "syntax",
    "نصوص2": "texts", "نصوصا": "strings", "نصية": "string", "نقطتان": "colon",
    "نوعان": "two_types", "هل": "did", "هندسة": "geometry", "هياكل": "structs",
    "واحد": "one", "واحذف": "and_remove", "والاختياري": "and_optional", "وتكرار": "and_iteration",
    "وثابت": "and_const", "وثنائية": "and_binary", "وحدات": "modules", "وحدة": "module",
    "وحدتين": "two_modules", "وعرض": "and_width", "وقاموس": "and_map", "وكاتب": "and_writer",
    "ومشاركة": "and_sharing", "ونسخ": "and_copy", "وهياكل": "and_structs", "ويوجد": "and_exists",
    "يتسع": "fits", "يحرر": "frees", "يطابق": "matches", "يعالج": "handles",
    "يغلق": "closes", "يفشل": "fails", "يكتب": "writes",
    "غير": "not", "معروف": "known", "معرف": "defined", "معرّف": "defined", "موجود": "present",
    "موجودة": "present", "مستدعاة": "called", "مستورد": "imported", "مستوردة": "imported",
    "متاحة": "available", "تصريح": "declaration", "قائمة": "list", "قائمه": "list",
    "قاموس": "map", "نص": "text", "مصفوفة": "array", "شريحة": "slab", "مؤشر": "ptr",
    "مؤشرات": "ptrs", "رئيسي": "main", "رئيسية": "main", "فرعي": "sub", "المشروع": "project",
    "عام": "shared_name", "خاص": "private_name", "ثابت": "const_name",
}
NAMES = {}
for table in (KEYWORDS, TYPES, CONSTANTS, BUILTINS, TRAITS, ERRORS, MODULES, STDLIB):
    NAMES.update(table)

# ------------------------------------------------------------------ transliteration (identifiers)
LETTERS = {
    "ا": "a", "أ": "a", "إ": "i", "آ": "aa", "ء": "a", "ب": "b", "ت": "t", "ث": "th", "ج": "j",
    "ح": "h", "خ": "kh", "د": "d", "ذ": "dh", "ر": "r", "ز": "z", "س": "s", "ش": "sh", "ص": "s",
    "ض": "d", "ط": "t", "ظ": "z", "ع": "a", "غ": "gh", "ف": "f", "ق": "q", "ك": "k", "ل": "l",
    "م": "m", "ن": "n", "ه": "h", "و": "w", "ي": "y", "ى": "a", "ة": "a", "ئ": "y", "ؤ": "w",
    "َ": "", "ِ": "", "ُ": "", "ْ": "", "ّ": "", "ً": "", "ٍ": "", "ٌ": "", "ـ": "",
}
# the two Arabic-Indic digit blocks: ٠-٩ (U+0660) and ۰-۹ (U+06F0, the extended block). A number
# written with either is the same number, and the compiler still reads both, but a converted program
# writes it in ASCII.
DIGITS = {"٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4", "٥": "5", "٦": "6", "٧": "7",
          "٨": "8", "٩": "9",
          "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4", "۵": "5", "۶": "6", "۷": "7",
          "۸": "8", "۹": "9"}
ARABIC = re.compile(r"[؀-ۿ]")
# a word for our purposes: letters, digits, `_`, and the Arabic marks that sit inside a name
WORD = re.compile(r"[\w\u0640\u064B-\u0652\u0670]+", re.UNICODE)


def transliterate(name):
    """Arabic identifier -> ASCII, so it is a legal 0.18 identifier (a known word by name)."""
    if name in IDENTIFIERS:
        return IDENTIFIERS[name]
    if name.startswith("ال") and name[2:] in IDENTIFIERS:      # «ال» التعريف
        return IDENTIFIERS[name[2:]]
    base = re.match(r"^(.*?)(\d+)$", name)
    if base and base.group(1) in IDENTIFIERS:
        return IDENTIFIERS[base.group(1)] + base.group(2)
    parts = name.split("_")
    if len(parts) > 1 and any(p in IDENTIFIERS for p in parts):
        return "_".join(transliterate(p) if p else "" for p in parts)
    out = []
    for ch in name:
        if ch in LETTERS:
            out.append(LETTERS[ch])
        elif ch in DIGITS:
            out.append(DIGITS[ch])
        elif ch == "_" or ch.isascii():
            out.append(ch)
        # anything else (a stray mark) is dropped
    text = "".join(out) or "x"
    if text[0].isdigit():
        text = "v" + text
    return text


# ------------------------------------------------------------------ the pass
STRING = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'')
COMMENT = re.compile(r"#.*$")
# 0.18.1: التعليق «//» لسطر و«/* */» لعدة أسطر، و«#» حُذف. فكل «#» في أول تعليق السطر يصير «//»،
# إلا «#!» في أول سطر الملف (سطر تنفيذ للنظام، يبقى كما هو)
NEW_LINE_COMMENT = "//"
DOC_COMMENT = "///"                 # تعليق التوثيق فوق تعريف (كان «##»)
COMPOUND = [(k, v) for k, v in KEYWORDS.items() if " " in k]


def comment_start(line):
    """
    بداية تعليق السطر خارج النصوص، أو None. «#» (حتى 0.18.0) و«//» (منذ 0.18.1) كلاهما تعليق في
    المصدر الذي نحوّله، ولا يُعدّ ما بين علامتي تنصيص.
    """
    masked = STRING.sub(lambda m: " " * len(m.group(0)), line)
    places = [masked.find("#"), masked.find(NEW_LINE_COMMENT)]
    places = [x for x in places if x >= 0]
    return min(places) if places else None


def split_code(line):
    """[(is_code, text)] for one line: strings and the comment are not code."""
    parts, at = [], 0
    comment = comment_start(line)
    end = comment if comment is not None else len(line)
    for m in STRING.finditer(line, 0, end):
        parts.append((True, line[at:m.start()]))
        parts.append((False, m.group(0)))
        at = m.end()
    parts.append((True, line[at:end]))
    if comment is not None:
        parts.append((False, line[end:]))
    return parts


def normalise(text):
    """What is the same in every pass: the compound keywords, Arabic punctuation, Arabic-Indic digits."""
    for arabic, english in COMPOUND:              # «غير ذلك اذا» before «غير ذلك» and «اذا»
        text = text.replace(arabic, english)
    text = text.replace("؟", "?").replace("،", ",").replace("؛", ";")
    return "".join(DIGITS.get(ch, ch) for ch in text)


def identifier_map(source):
    """
    {Arabic identifier: ASCII name} for one file, **with collisions resolved**: `س` and `ص` both
    transliterate to `s`, so the second becomes `s2`. Without this the translated program would
    silently merge two different variables into one.
    """
    found = []
    for line in source.split("\n"):
        for code, part in split_code(line):
            if not code:
                continue
            for word in WORD.findall(normalise(part)):
                if word not in NAMES and ARABIC.search(word) and word not in found:
                    found.append(word)
    mapping, taken = {}, set()
    for name in found:
        ascii_name = transliterate(name)
        if ascii_name in taken:
            n = 2
            while f"{ascii_name}{n}" in taken:
                n += 1
            ascii_name = f"{ascii_name}{n}"
        taken.add(ascii_name)
        mapping[name] = ascii_name
    return mapping


def translate_code(text, unknown, mapping):
    text = normalise(text)

    def one(match):
        word = match.group(0)
        if word in NAMES:
            return NAMES[word]
        return mapping.get(word, word)

    text = WORD.sub(one, text)
    if ARABIC.search(text):
        unknown.append(text.strip())
    return text


def comment_marker(part, first_line):
    """
    علامة التعليق في 0.18.1: «#» تصير «//»، و«##» (تعليق التوثيق فوق تعريف) تصير «///» كما في
    Rust وC#، و«#!» في أول سطر الملف تبقى كما هي.
    """
    if not part.startswith("#") or (first_line and part.startswith("#!")):
        return part
    if part.startswith("##"):
        return DOC_COMMENT + part[2:]
    return NEW_LINE_COMMENT + part[1:]


def translate(source):
    """(translated text, identifiers transliterated, lines that kept Arabic in code)."""
    mapping = identifier_map(source)
    unknown, out = [], []
    for index, line in enumerate(source.split("\n")):
        pieces = []
        for code, part in split_code(line):
            if code:
                pieces.append(translate_code(part, unknown, mapping))
            else:
                pieces.append(comment_marker(part, index == 0) if part.startswith("#") else part)
        out.append("".join(pieces))
    return "\n".join(out), sorted(mapping), unknown


SOURCE_EXTENSIONS = (".م", ".meem", ".me")   # ‎.م حتى 0.17، و.meem في 0.18.0، و.me منذ 0.18.1
EXTENSION = ".me"


def new_name(path):
    """اسم الملف بامتداد 0.18.1: «.م» و«.meem» تصيران «.me»، و«.me» تبقى."""
    for old in (".م", ".meem"):
        if path.endswith(old):
            return path[:-len(old)] + EXTENSION
    return path


def target_path(path, out_dir, root=None, in_place=False):
    base = new_name(path)
    if in_place or out_dir is None:
        return base
    if root is None:
        # a single file: --out is the output file itself (a directory only if it already is one)
        return os.path.join(out_dir, os.path.basename(base)) if os.path.isdir(out_dir) else out_dir
    return os.path.join(out_dir, os.path.relpath(base, root))


def convert_file(path, destination, check=False, quiet=False):
    try:
        with open(path, encoding="utf-8") as f:
            source = f.read()
    except UnicodeDecodeError as e:
        if not quiet:
            print(f"{path}: not UTF-8 ({e.reason}) — left alone")
        return [], [], False
    text, names, unknown = translate(source)
    if check:
        if unknown and not quiet:
            print(f"{path}: {len(unknown)} line(s) still hold Arabic in code:")
            for line in unknown[:5]:
                print(f"    {line[:90]}")
        return names, unknown, False
    if destination is None:
        sys.stdout.write(text)
    else:
        os.makedirs(os.path.dirname(os.path.abspath(destination)) or ".", exist_ok=True)
        with open(destination, "w", encoding="utf-8") as f:
            f.write(text)
        if not quiet:
            print(f"{path} -> {destination}" + (f"  ({len(unknown)} line(s) need a human)" if unknown else ""))
    return names, unknown, True


def main():
    parser = argparse.ArgumentParser(description="Translate Meem source from Arabic to English syntax.")
    parser.add_argument("source", help="a .م/.meem/.me file, or a directory to walk")
    parser.add_argument("-o", "--out", help="output file, or output directory for a directory source")
    parser.add_argument("--in-place", action="store_true", help="rewrite next to the source as .me")
    parser.add_argument("--check", action="store_true", help="report only; change nothing")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--keep-old", action="store_true",
                        help="with --in-place: keep the file under its old name (.م or .meem)")
    args = parser.parse_args()

    files, root = [], None
    if os.path.isdir(args.source):
        root = args.source
        for base, dirs, names in os.walk(args.source):
            dirs.sort()
            # ‎.م وكذلك .meem: ملف أُعيدت تسميته قبل ترجمة محتواه يبقى عربياً داخله
            files += [os.path.join(base, n) for n in sorted(names)
                      if n.endswith(SOURCE_EXTENSIONS)]
    else:
        files = [args.source]

    all_names, bad = {}, 0
    for path in files:
        destination = None if (args.check or (args.out is None and not args.in_place and root is None)) \
            else target_path(path, args.out, root, args.in_place)
        names, unknown, written = convert_file(path, destination, args.check, args.quiet)
        for name in names:
            all_names[name] = transliterate(name)
        bad += len(unknown)
        if written and args.in_place and not args.keep_old and not args.check \
                and path.endswith((".م", ".meem")) and destination != path:
            os.remove(path)
    if not args.quiet and len(files) > 1:
        print(f"\n{len(files)} file(s), {len(all_names)} identifier(s) transliterated, "
              f"{bad} line(s) need a human.")
    return 1 if (args.check and bad) else 0


if __name__ == "__main__":
    sys.exit(main())
