#!/usr/bin/env python3
# my_compiler/scripts/ar2en.py
"""
Translate Meem source from the Arabic syntax (0.17 and earlier, `.م`) to the English syntax
(0.18.0, `.meem`), following `.specs/english-syntax.md`.

    scripts/ar2en.py FILE.م [-o OUT.meem]      one file (prints to stdout with no -o)
    scripts/ar2en.py DIR [-o OUTDIR]           every .م under DIR, keeping the tree
    scripts/ar2en.py DIR --in-place            rewrite in place, renaming .م to .meem
    scripts/ar2en.py FILE --check              report what could not be translated, change nothing

What it does, in this order, token by token (never inside a string or a comment's text):
  * keywords, types, constants, builtins, standard traits and errors, stdlib modules and their
    members — by the tables below (NAMES), longest name first;
  * `؟` -> `?`, Arabic comma `،` -> `,`, Arabic-Indic digits in numeric literals -> ASCII;
  * identifiers the program itself defines (variables, functions, fields) are **transliterated**
    to ASCII when they are Arabic, because identifiers are ASCII-only in 0.18 (rule 4).

Strings (and the text of `#` comments) keep their UTF-8 bytes untouched (rule 4). A line that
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
DIGITS = {"٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4", "٥": "5", "٦": "6", "٧": "7",
          "٨": "8", "٩": "9"}
ARABIC = re.compile(r"[؀-ۿ]")
# a word for our purposes: letters, digits, `_`, and the Arabic marks that sit inside a name
WORD = re.compile(r"[\w\u0640\u064B-\u0652\u0670]+", re.UNICODE)


def transliterate(name):
    """Arabic identifier -> ASCII, so it is a legal 0.18 identifier."""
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
COMPOUND = [(k, v) for k, v in KEYWORDS.items() if " " in k]


def split_code(line):
    """[(is_code, text)] for one line: strings and the comment are not code."""
    parts, at = [], 0
    comment = COMMENT.search(line)
    end = comment.start() if comment else len(line)
    for m in STRING.finditer(line, 0, end):
        parts.append((True, line[at:m.start()]))
        parts.append((False, m.group(0)))
        at = m.end()
    parts.append((True, line[at:end]))
    if comment:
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


def translate(source):
    """(translated text, identifiers transliterated, lines that kept Arabic in code)."""
    mapping = identifier_map(source)
    unknown, out = [], []
    for line in source.split("\n"):
        out.append("".join(part if not code else translate_code(part, unknown, mapping)
                           for code, part in split_code(line)))
    return "\n".join(out), sorted(mapping), unknown


def target_path(path, out_dir, root=None, in_place=False):
    base = path[:-2] + ".meem" if path.endswith(".م") else path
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
        return [], []
    text, names, unknown = translate(source)
    if check:
        if unknown and not quiet:
            print(f"{path}: {len(unknown)} line(s) still hold Arabic in code:")
            for line in unknown[:5]:
                print(f"    {line[:90]}")
        return names, unknown
    if destination is None:
        sys.stdout.write(text)
    else:
        os.makedirs(os.path.dirname(os.path.abspath(destination)) or ".", exist_ok=True)
        with open(destination, "w", encoding="utf-8") as f:
            f.write(text)
        if not quiet:
            print(f"{path} -> {destination}" + (f"  ({len(unknown)} line(s) need a human)" if unknown else ""))
    return names, unknown


def main():
    parser = argparse.ArgumentParser(description="Translate Meem source from Arabic to English syntax.")
    parser.add_argument("source", help="a .م file, or a directory to walk")
    parser.add_argument("-o", "--out", help="output file, or output directory for a directory source")
    parser.add_argument("--in-place", action="store_true", help="rewrite next to the source as .meem")
    parser.add_argument("--check", action="store_true", help="report only; change nothing")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--keep-old", action="store_true", help="with --in-place: keep the .م file")
    args = parser.parse_args()

    files, root = [], None
    if os.path.isdir(args.source):
        root = args.source
        for base, dirs, names in os.walk(args.source):
            dirs.sort()
            files += [os.path.join(base, n) for n in sorted(names) if n.endswith(".م")]
    else:
        files = [args.source]

    all_names, bad = {}, 0
    for path in files:
        destination = None if (args.check or (args.out is None and not args.in_place and root is None)) \
            else target_path(path, args.out, root, args.in_place)
        names, unknown = convert_file(path, destination, args.check, args.quiet)
        for name in names:
            all_names[name] = transliterate(name)
        bad += len(unknown)
        if args.in_place and not args.keep_old and not args.check and path.endswith(".م") \
                and destination != path:
            os.remove(path)
    if not args.quiet and len(files) > 1:
        print(f"\n{len(files)} file(s), {len(all_names)} identifier(s) transliterated, "
              f"{bad} line(s) need a human.")
    return 1 if (args.check and bad) else 0


if __name__ == "__main__":
    sys.exit(main())
