# my_compiler/scripts/gen_handbook.py
"""
يولّد صفحات الكتاب المرجعي التي مصدرها الكود نفسه (docs/handbook/README.md):

  stdlib/builtins.md       المدمجات: الصيغة والوصف من builtin_funcs.BUILTINS، ومثال مشغَّل لكل منها (BUILTIN_EXAMPLES)
  stdlib/<وحدة>.md          كل وحدة قياسية من meem --list-module --json، وأمثلة «مثال: تعبير ← ناتج» في توثيقها مشغَّلة
  errors/catalog.md        كل رسالة خطأ وتحذير في مصادر المجمّع والمكتبة، بمرحلتها ورمز خروجها وموضعها، ومثال يسببها
                           من البرامج المرجعية إن وُجد
  tools/options.md         خيارات سطر الأوامر من meem --list-options --json
  examples/manifest.json   كل مثال مشغَّل في الكتاب وفي examples/: ناتجه ورمز خروجه والإصدار الذي يعمل فيه

الاستعمال (من مجلد lang):  .env/bin/python -m my_compiler.scripts.gen_handbook
tests/test_docs.py يشغّل كل مثال ويقارنه، ويتحقق أن الصفحات المولَّدة والبيان مطابقة لما يولّده هذا الملف الآن.
"""

import ast
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.dirname(ROOT)
HANDBOOK = os.path.join(ROOT, "docs", "handbook")
# حزمة الإصدار التي يُقارن بها كل مثال؛ MEEM_RELEASE لحزمة في غير dist/ (مثل حزمة الإصدار المفكوكة)
RELEASE = os.environ.get("MEEM_RELEASE") or os.path.join(ROOT, "dist", "meem-linux-x86_64", "meem")
PAIR = re.compile(r"```ميم\n(.*?)```\s*\n\s*```(الناتج|خطأ)\n(.*?)```", re.S)

sys.path.insert(0, PROJECT)
from my_compiler import language                          # noqa: E402  (يسجّل كل المدمجات)
from my_compiler import __version__ as DEV_VERSION         # noqa: E402  (إصدار الشجرة: ما ليس في حزمة الإصدار)
from my_compiler.builtin_funcs import BUILTINS             # noqa: E402


def release_version():
    """رقم إصدار حزمة المقارنة نفسها (`meem --version`)، لا ثابتاً مكتوباً باليد يتقادم مع كل إصدار."""
    try:
        out = subprocess.run([RELEASE, "--version"], capture_output=True, text=True, timeout=120).stdout
    except (OSError, subprocess.SubprocessError):
        return DEV_VERSION
    found = re.search(r"(\d+\.\d+\.\d+)", out)
    return found.group(1) if found else DEV_VERSION


RELEASE_VERSION = release_version()

# مثال لكل مدمجة: مصدر يُشغَّل ويُسجَّل ناتجه
BUILTIN_EXAMPLES = {
    # النص بالبايت (0.14.0)
    "byte_len": 'print(len("meem"), " ", byte_len("meem"))',
    "byte_at": 'print(byte_at("abc", 1))',
    "byte_slice": 'print(byte_slice("meem: 3", 0, 6))',
    "find_byte": 'print(find_byte("meem: 3", ":"), " ", find_byte("meem", "x"))',
    "bytes": 'sh = bytes("ab")\nprint(sh)\nfree(sh)',
    "str_from_bytes": 'sh = bytes("meem")\nvalue, err = str_from_bytes(sh)\nif err != nil:\n    value = "?"\nprint(value)\nfree(sh)',
    "print": 'print("x = ", 3, " ", [1, 2], " ", true)',
    "len": 'print(len("hello"), " ", len([1, 2, 3]), " ", len({"a": 1}))',
    "append": 'q = [1]\nappend(q, 2)\nprint(q)',
    "read_line": 'x = read_line()\nprint("[", x, "]")',
    "parse": 'n, err = parse("42", i64)\nif err != nil:\n    n = 0\nbad, err = parse("s", i64)\nif err != nil:\n    bad = -1\nprint(n + 1, " ", bad)',
    "wrapping": 'print(wrapping(300, byte), " ", wrapping(-1, u16))',
    "wrapping_add": 'print(wrapping_add(i8(127), i8(1)), " ", wrapping_add(u8(250), 10))',
    "wrapping_sub": 'print(wrapping_sub(u8(0), 1))',
    "wrapping_mul": 'print(wrapping_mul(u8(16), 16), " ", wrapping_mul(i64(4611686018427387904), 2))',
    "str": 'print(str(12) + str(0.5) + str(true))',
    "has": 'q = {"a": 1}\nprint(has(q, "a"), " ", has(q, "b"))',
    "remove": 'q = {"a": 1, "b": 2}\nremove(q, "a")\nl = [10, 20, 30]\nremove(l, 1)\nprint(q, " ", l)',
    "copy": 'a = [[1], [2]]\nb = copy(a)\nappend(b[0], 9)\nprint(a, " ", b)',
    "list_of": 'arena = arena(default)\nq = list_of([1, 2, 3], arena)\nprint(q)\nreset(arena)',
    "panic": 'print("before")\npanic("stopped here")',
    "new": 'm = new(41)\nprint(deref(m) + 1)\nfree(m)',
    "deref": 'm = new("text")\nprint(deref(m))\nfree(m)',
    "free": 'm = new(1)\nfree(m)\nprint(m == nil)',
    "substr": 'print(substr("hello world", 0, 5), "|", substr("hello", 2))',
    "split": 'print(split("a,b,,c", ","))',
    "join": 'print(join(["a", "b", "c"], " - "))',
    "replace": 'print(replace("a cat and a cat", "cat", "dog"))',
    "upper": 'print(upper("Meem meem"))',
    "lower": 'print(lower("MEEM meem"))',
    "concat": 'n = concat("x = ", 3, ", y = ", 4.5)\nprint(n)',
    "sub": 'n = "hello world"\nprint(sub(n, 6), "|", sub(n, 0, 5))',
    "range": 'for z in range(0, 3):\n    print(z)',
    "arena": 'arena = arena(default)\nclosure reset(arena)\nq = split("a b c", " ", arena)\nprint(q)',
    "tracker": 'k = tracker(default)\nm = new(1, k)\nfree(m, k)\nreset(k)\nprint("no leak")',
    "fixed_buffer": 'danger:\n    raw = alloc(byte, 256)\n    m = fixed_buffer(raw)\n    e = new(7, m)\n    print(deref(e))\n    reset(m)\n    free(raw)',
    "reset": 'arena = arena(default)\nq = list_of([1, 2], arena)\nprint(len(q))\nreset(arena)',
    "alloc": 'sh = alloc(i32, 3)\nsh[0] = 7\nprint(sh, " ", len(sh))\nfree(sh)',
    "try_alloc": 'sh, e = try_alloc(i64, 4)\nif e != nil:\n    panic("out of memory")\nprint(len(sh))\nfree(sh)',
    "alloc_raw": 'danger:\n    m = alloc_raw(i64, 2)\n    m[1] = 5\n    print(m[0] + m[1])\n    free(m)',
    "size_of": 'print(size_of(i64), " ", size_of(i32), " ", size_of(byte))',
    "c_str": 'e = c_str("meem")\ndanger:\n    print(from_c_str(e), " ", e[0])\nfree(e)',
    "from_c_str": 'e = c_str("C")\ndanger:\n    print(len(from_c_str(e)))\nfree(e)',
    "slice": 'danger:\n    m = alloc_raw(i64, 3)\n    sh = slice(m, 3)\n    sh[2] = 9\n    print(sh)\n    free(m)',
    "raw_slice": 'extern func copy(n str) raw_pointer as "strdup"\nextern func ahrr_c(m raw_pointer) void as "free"\nraw = copy("abc")\ndanger:\n    sh = raw_slice(raw, byte, 3)\n    print(sh)\nahrr_c(raw)',
    "chunk": 'sh = alloc(i64, 5)\nsh[3] = 3\nprint(chunk(sh, 2, 4))\nfree(sh)',
    "convert": 'danger:\n    m = alloc_raw(u8, 8)\n    m[0] = 1\n    z = convert(m, pointer[i64])\n    print(z[0])\n    free(m)',
    "i8": 'print(i8(100), " ", u8(255))',
    "i16": 'print(i16(-30000))',
    "i32": 'print(i32(2000000000))',
    "u8": 'danger:\n    print(unchecked u8(256 + 7))',
    "u16": 'print(u16(65535))',
    "u32": 'print(u32(4000000000))',
    "u64": 'print(u64(9223372036854775807))',
    "f32": 'print(f32(0.1))',
    "eof": 'lines = 0\nwhile true:\n    if eof():\n        stop\n    x = read_line()\n    lines += 1\nprint("lines: ", lines)',
    "find": 'print(find("hello world", "wel"), " ", find([5, 7, 9], 9), " ", find([1], 4))',
    "contains": 'print(contains("meem", "y"), " ", contains([1, 2], 3), " ", contains({"a": 1}, "a"))',
    "trim": 'print("[", trim("  text  \\n"), "]")',
    "starts_with": 'print(starts_with("hello", "hel"), " ", starts_with("hello", "lo"))',
    "ends_with": 'print(ends_with("file.txt", ".txt"), " ", ends_with("file.txt", ".me"))',
    "insert": 'q = [1, 3]\ninsert(q, 1, 2)\ninsert(q, 3, 4)\nprint(q)',
    "sort": 'q = [3, 1, 2]\nsort(q)\nn = ["b", "a"]\nsort(n)\nprint(q, " ", n)',
    "reverse": 'q = [1, 2, 3]\nreverse(q)\nprint(q)',
    "sort_by": ('struct person:\n    name str\n    age i64\nfunc min(a person, b person) bool:\n    return a.age < b.age\n'
              'n = [person("Alice", 30), person("Mona", 25), person("Sarah", 30)]\nsort_by(n, min)\n'
              'for sh in n:\n    print(sh.name, " ", sh.age)'),
    "keys": 'q = {"a": 1, "b": 2}\nprint(keys(q))',
    "values": 'q = {"a": 1, "b": 2}\nprint(values(q))',
}
# مثال مشغَّل لكل دالة وثابت في الوحدات لا يكفيه «مثال: ← » في توثيقه (يُضاف بعد التوثيق في صفحة الوحدة)
MODULE_EXAMPLES = {
    ("fs", "read_file"): ('import fs\nerr = fs.write_file("note.txt", "first line\\nsecond line\\n")\nif err != nil:\n    return err\n'
                          'n, err = fs.read_file("note.txt")\nif err != nil:\n    return err\nprint(len(n), " characters")\n'
                          'ghayb, e = fs.read_file("missing.txt")\nif e != nil:\n    print("could not read: ", e)\n    ghayb = ""'),
    ("fs", "write_file"): ('import fs\nerr = fs.write_file("out.txt", "hello\\n")\nif err != nil:\n    return err\nerr = fs.write_file("out.txt", "fallback")\nif err != nil:\n    return err\n'
                          'value, err = fs.read_file("out.txt")\nif err != nil:\n    return err\nprint(value)\n'
                          'e = fs.write_file("no_dir/out.txt", "s")\nif e != nil:\n    print("could not write: ", e)'),
    ("fs", "append_file"): ('import fs\nerr = fs.append_file("log.txt", "first event\\n")\nif err != nil:\n    return err\n'
                           'err = fs.append_file("log.txt", "second event\\n")\nif err != nil:\n    return err\nvalue, err = fs.read_file("log.txt")\nif err != nil:\n    return err\nprint(value)'),
    ("fs", "file_exists"): ('import fs\nerr = fs.write_file("here.txt", "")\nif err != nil:\n    return err\n'
                          'print(fs.file_exists("here.txt"), " ", fs.file_exists("missing.txt"), " ", fs.file_exists("."))'),
    ("fs", "read_lines"): ('import fs\nerr = fs.write_file("list.txt", "bread\\nmilk\\ndates")\nif err != nil:\n    return err\n'
                           'value, err = fs.read_lines("list.txt")\nif err != nil:\n    return err\nfor line in value:\n    print("- ", line)'),
    ("fs", "list_dir"): ('import fs\nerr = fs.create_dir("images")\nif err != nil:\n    return err\nerr = fs.write_file("images/b.png", "")\nif err != nil:\n    return err\n'
                          'err = fs.write_file("images/a.png", "")\nif err != nil:\n    return err\nvalue, err = fs.list_dir("images")\nif err != nil:\n    return err\nprint(value)\n'
                          'x, e = fs.list_dir("images/a.png")\nif e != nil:\n    print("not a directory: ", e)\n    x = [""]'),
    ("fs", "create_dir"): ('import fs\nerr = fs.create_dir("out")\nif err != nil:\n    return err\n'
                           'e = fs.create_dir("out")\nif e != nil:\n    print("a second time: ", e)\n'
                           'e = fs.create_dir("no/sub")\nif e != nil:\n    print("without the parent: ", e)'),
    ("fs", "remove_file"): ('import fs\nerr = fs.write_file("temp.txt", "s")\nif err != nil:\n    return err\nerr = fs.remove_file("temp.txt")\nif err != nil:\n    return err\n'
                          'print(fs.file_exists("temp.txt"))\n'
                          'e = fs.remove_file("temp.txt")\nif e != nil:\n    print("a second time: ", e)'),
    ("os", "DateTime"): ('import os\ntt = os.now()\nprint(tt.month >= 1 and tt.month <= 12, " ", tt.day >= 1 and tt.day <= 31, " ",\n'
                       '     tt.hour < 24, " ", tt.minute < 60)'),
    ("os", "exit"): 'import os\nprint("before exiting")\nos.exit(4)\nprint("not printed")',
    ("os", "sleep"): ('import os\nstart = os.monotonic()\nos.sleep(50)\nprint(os.monotonic() - start >= 0.05)'),
    ("math", "format_int"): ('import math\nfor z in [7, 42, 1234]:\n    print("[", math.format_int(z, 4, false), "] ",'
                            ' math.format_int(z, 4, true))'),
    ("random", "seed"): ('import random\nrandom.seed(42)\na = random.randint(1, 100)\nrandom.seed(42)\n'
                         'b = random.randint(1, 100)\nprint(a == b)'),
    ("math", "pi"): 'import math\nprint(math.format_float(math.pi, 5), " ", math.format_float(2 * math.pi * 3.0, 2))',
    ("math", "e"): 'import math\nprint(math.format_float(math.e, 5), " ", math.format_float(math.log(math.e), 1))',
}

# أكثر الرسائل ظهوراً في البرامج المرجعية (عُدّت بـ build_catalog) مما ليس في errors/common.md: مثال يسبب كلاً منها
# (0.17.0: الدرجات التي خرجت من الوضع الافتراضي إلى --warn-unproven لا مثال لها هنا، فأمثلة الفهرس
#  تُشغَّل بلا خيارات؛ وجدول مصائر التحذيرات في docs/release-0.17.0.md)
CATALOG_EXAMPLES = [
    ("وسيط مدمجة من نوع آخر", 'print(len(5))'),
    ("وسيط دالة من نوع آخر", 'func twice(x i64) i64:\n    return x * 2\nprint(twice("two"))'),
    ("هيكل غير معرَّف", 'n = point(1, 2)'),
    ("متوقع شيء ووُجد غيره (نحوي)", 'print(1 2)'),
    ("عملية لا تدعمها الأنواع", 'print(true * 2)'),
    ("خطأ لم يُعالَج في المستوى الأعلى", 'n, err = parse("ليس عدداً", i64)\nif err != nil:\n    return err'),
    ("وضع بلا_افتراضي", 'no_default\nq = [1, 2]'),
    ("مفتاح غائب (تشغيل)", 'q = {"a": 1}\nprint(q["b"])'),
    # منذ 0.8.0: مثال لكل رسالة ظهرت مرتين على الأقل في مخرجات البرامج المرجعية ولا مثال لها في الكتاب؛ والعنصر الثالث
    # جزء من نص الرسالة: التوليد يفشل إن لم يطبعه المثال
    ('وسيط مدمجة يجب أن يكون نصاً', 'print(upper(5))', "argument number 1 to 'upper' must be a str but the type 'i64' was found"),
    ('اسم خاص بوحدة', 'import math\nprint(math.root_c(4.0))', "the module 'math' does not hold 'root_c'"),
    ('حقل بلا نوع (صيغة مُزالة)', 'struct point:\n    x\n    y i64\nn = point(1, 2)\nprint(n.y)', "the field 'x' in the struct 'point' has no type"),
    ('تعبير بلا عمل (خطأ)', 'x = 1\nx + 1\nprint(x)', "this expression does no work as a statement of its own"),
    ('نوع غير مسموح في توقيع خارجي', 'extern "c" func length_c(n list[i64]) i64 as "strlen"', "the type 'list[i64]' in the parameter 'n' of the extern function 'length_c': is not passed to C"),
    ('تعريف يحجب اسماً مستورداً (خطأ)', 'import math\nfunc sqrt(x f64) f64:\n    return x\nprint(sqrt(4.0))', "defining the function 'sqrt' here shadows 'sqrt' imported from 'math'"),
    ('حقل هيكل_سي بلا تخطيط C', 'cstruct window:\n    address str', "it has no layout in C"),
    ('كسر خارج مدى العدد (تشغيل)', 'import math\nx = 1.0\nfor z in range(0, 30):\n    x = x * 10000000000.0\nprint(math.trunc(x))', "cannot convert the fraction 9.999999999999998e+299 to an integer: outside the integer range, or not a number"),
    ('نص قيمته لاشيء (تشغيل)', 'n = "a" + str(1)\nfree(n)\nprint(len(n))', "a str whose value is nil cannot be used here (was it freed with free?)"),
    ('تجاوز حدود 64 بت (تشغيل)', 'x = 9223372036854775807\nprint(x + 1)', "the type 'i64' overflowed in the operation '+'"),
    ('قيمة حقل من نوع آخر', 'struct person:\n    name str\n    age i64\nsh = person("Sarah", "thirty")', "the value of the field 'age' is of type 'str' but the field in the struct 'person' is of type 'i64'"),
    ('حقل غير موجود', 'struct point:\n    x i64\nn = point(1)\nprint(n.z)', "the struct 'point' has no field named 'z'"),
    ('نوع القيمة المرجعة', 'func half(x i64) i64:\n    return "half"\nprint(half(4))', "the returned value's type 'str' does not match the declared return type 'i64' of the function 'half'"),
    ('قيمة لا تُطبع', 'func log_line() void:\n    x = 1\nprint("the result: ", log_line())', "argument number 2 to 'print' cannot be printed: the function 'log_line' is of type 'void' and returns no value"),
    ('تعديل ثابت', 'const limit = 10\nlimit = 20', "the value of the constant 'limit' cannot be changed"),
    ('مخصص من نوع آخر', 'm = new(1, 5)', 'allocator'),
    ('فك مؤشر قيمته لاشيء (تشغيل)', 'm pointer[i64] = nil\nprint(deref(m))', "dereferencing a pointer whose value is nil (check it first: pointer != nil)"),
    ('جملة غير بسيطة بعد خاتمه', 'closure if true:\n    print(1)', "after 'closure' comes one simple statement: a function call or an assignment"),
    ('تعديل متغير عام في دالة', 'counter list[i64] = [0]\nx = 0\nfunc inc() void:\n    x += 1\ninc()', "'x' is a global variable and cannot be changed inside the function 'inc' without declaring that"),
    ('نوع غير معروف', 'x Numeric = 1', "unknown type 'Numeric'"),
    ('صيغة نوع غير صحيحة', 'q list[i64, str] = []', "the form of the type 'list[i64, str]' is not correct"),
    ('حقل إلزامي متروك', 'struct point:\n    x i64\n    y i64\nn = point(x = 1)', "the field 'y' of the struct 'point' has no default value and its value must be passed"),
    ('قيم مسمّاة لغير هيكل', 'func add(a i64, b i64) i64:\n    return a + b\nprint(add(a = 1, b = 2))', "named values (name = value) are only for building structs, and 'add' is not a struct"),
    ('نتيجة جديد مهملة (خطأ)', 'new(5)\nprint("done")', "the result of 'new' is dropped: the slot cannot be reached or freed after this line"),
    ('عملية بتات على غير عدد64', 'print(1.5 & 1)', "the bitwise operation '&' is only for integers but the type 'f64' was found"),
    ('مدمجة تحجز بلا مخصص في بلا_افتراضي', 'no_default\nn = str(5)', "'str' with no allocator allocates from the default one (or frees to it): the unit is in no_default mode (nothing allocates from the default allocator)"),
    ('نسخ على غير حاوية', 'print(copy(5))', "'copy' works with lists, maps, structs, arrays and strings but the type 'i64' was found"),
    ('الوحدة لا تحوي الاسم', 'import math\nprint(math.square_root(4.0))', "the module 'math' does not hold 'square_root'"),
    ('العامل .. ملغى', 'print("a" .. "b")', 'the \'..\' operator was removed from the language: use "+" between two strings, or a comma inside print'),
    ('نص غير مغلق', 'print("mrhba)', "an unclosed double quote"),
    ('تعبير غير مكتمل', 'x = 1 +\nprint(x)', "an incomplete expression: expected a value but found the end of the line"),
    ('وحدة في موضع قيمة', 'import math\nx = math\nprint(x)', "'math' is an imported module, not a value"),
    ('نوع بلا أنواع عناصر يأخذها', 'x i64[str] = 1', "the type 'i64' does not take item types in brackets"),
    ('مقارنة غير مدعومة', 'enum color:\n    red\n    green\nprint(color.red < color.green)', "the comparison '<' is not supported for the type 'color'"),
    ('هيكل معرّف مرتين', 'struct point:\n    x i64\nstruct point:\n    y i64', "is already defined"),
    ('مقارنة نوعين مختلفين', 'print(1 == "1")', "cannot compare the different types 'i64' and 'str'"),
    ('عناصر من أنواع مختلفة', 'q = [1, "two", 3]', "every item of the list must be of the same type (expected 'i64' and found 'str')"),
    ('مصفوفة بحجم مخالف', 'm array[i64, 3] = [1, 2]', "the array is declared with size 3 but the value holds 2 items"),
    ('متغير الحلقة بنوع آخر', 'z = "text"\nfor z in range(0, 3):\n    print(z)', "the loop variable 'z' was defined earlier with the type 'str' and cannot take items of type 'i64'"),
    ('هيكل يحوي نفسه', 'struct node:\n    value i64\n    next node', "holds itself by value in the field"),
    ('دمج على غير قائمة نصوص', 'print(join([1, 2], ","))', "argument number 1 to 'join' must be a list of strings but the type 'list[i64]' was found"),
    ('اضف على غير قائمة', 'n = "text"\nappend(n, "s")', "'append' only works with lists but 'n' is of type 'str'"),
    ('خطوة مدى صفر', 'for z in range(0, 10, 0):\n    print(z)', "the step of 'range' cannot be zero"),
    ('أمر في موضع قيمة', 'x = print("a")', "'print' is a command, not a function that returns a value"),
]

# الأمثلة تُشغَّل بإدخال فارغ (كما في tests/test_docs.py): اقرأ ترجع نصاً فارغاً، وانتهى_الدخل صواب
STDIN_FOR = {}


EXAMPLE_FLAGS = ("--debug-mem", "--strict")      # كما يشغّل tests/test_examples.py أمثلة examples/


def run(source, meem=None, stdin="", flags=()):
    """(stdout، stderr، رمز الخروج) لمصدر في مجلد مؤقت؛ بالمجمّع الجاري أو بحزمة."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "example.me")
        with open(path, "w", encoding="utf-8") as f:
            f.write(source)
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT)
        env.pop("MEEM_PATH", None)
        command = ([meem, path] if meem else [sys.executable, "-m", "my_compiler.main", path]) + list(flags)
        proc = subprocess.run(command, input=stdin.encode("utf-8"), capture_output=True, cwd=tmp, env=env, timeout=60)
        return proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8"), proc.returncode


def example_block(source, stdin=""):
    out, err, code = run(source, stdin=stdin)
    if code == 0 and not err:
        return f"```ميم\n{source}\n```\n\n```الناتج\n{out}```\n"
    return f"```ميم\n{source}\n```\n\n```خطأ\n{error_body(code, out, err)}```\n"


def error_body(code, out, err):
    """كتلة ```خطأ: رمز الخروج ثم stdout ثم stderr كما هما (tests/test_docs.py يقرؤها بـ parse_error_body)."""
    return f"رمز الخروج: {code}\n--- stdout ---\n{out}--- stderr ---\n{err}"


def parse_error_body(body):
    head, rest = body.split("\n", 1)
    code = int(head.split(":")[1])
    out, err = rest[len("--- stdout ---\n"):].split("--- stderr ---\n", 1)
    return code, out, err


# ------------------------------------------------------------------ المدمجات

def builtins_page(catalog):
    lines = ["# المدمجات", "",
             "**مولَّدة** من `builtin_funcs.BUILTINS` بـ`scripts/gen_handbook.py`؛ لا تُحرَّر باليد. المدمجة لا تحتاج استيراداً.",
             "كل مثال يُشغَّل في `tests/test_docs.py`. الأخطاء المذكورة لكل مدمجة هي رسائل مصدرها (الفهرس:",
             "[../errors/catalog.md](../errors/catalog.md)).", ""]
    seen = set()
    for name, b in sorted(BUILTINS.items(), key=lambda kv: kv[0]):
        if b.internal or id(b) in seen or name != b.names[0]:
            continue
        seen.add(id(b))
        lines += [f"## `{name}`", "", f"**الصيغة:** `{b.usage}`" if b.usage else "", ""]
        if len(b.names) > 1:
            lines += ["صيغ أخرى للاسم: " + "، ".join(f"`{n}`" for n in b.names[1:]), ""]
        lines += [b.summary, ""]
        if getattr(b, "takes_allocator", False):
            lines += ["المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.", ""]
        errors = sorted({e["message"] for e in catalog if e["owner"] == type(b).__name__})
        if errors:
            lines += ["**أخطاؤها:**", ""] + [f"- {m}" for m in errors] + [""]
        source = BUILTIN_EXAMPLES.get(name)
        if source:
            lines += [example_block(source, STDIN_FOR.get(name, ""))]
        else:
            lines += ["(لا مثال بعد)", ""]
    return "\n".join(lines).rstrip() + "\n"


# ------------------------------------------------------------------ الوحدات القياسية

def module_info(name):
    proc = subprocess.run([sys.executable, "-m", "my_compiler.main", "--list-module", name, "--json"],
                          capture_output=True, cwd=PROJECT, env=dict(os.environ, PYTHONPATH=PROJECT), timeout=60)
    return json.loads(proc.stdout.decode("utf-8"))


def module_page(name):
    info = module_info(name)
    lines = [f"# الوحدة `{name}`", "",
             f"**مولَّدة** من تعليقات الشرح في `stdlib/{name}.me` (`meem --list-module {name} --json`). تُستورد بـ`import {name}`",
             f"وتُستدعى دوالها `{name}.fn(...)`. الشرح الأطول وأمثلته في [../../stdlib.md](../../stdlib.md).", ""]
    for fn in info.get("functions", []):
        lines += [f"## `{fn['name']}`", "", f"**التوقيع:** `{fn['usage']}`" + (f" ← `{fn['returns']}`" if fn.get("returns") else ""), ""]
        examples = []
        for doc in fn.get("doc", []):
            m = re.match(r"\s*example:\s*(.+?)\s+←\s+(.+)$", doc)
            if m:
                examples.append((m.group(1), m.group(2)))
            else:
                lines.append(doc)
        lines.append("")
        if fn["params"] and fn["params"][-1]["type"] == "allocator":
            lines += ["المخصص الأخير اختياري: إن تُرك فالافتراضي.", ""]
        for expr, result in examples:
            source = f"import {name}\nprint({name}.{expr})" if expr.split("(")[0] == fn["name"] else \
                f"import {name}\nprint({expr})"
            lines.append(example_block(source))
        if (name, fn["name"]) in MODULE_EXAMPLES:
            lines.append(example_block(MODULE_EXAMPLES[(name, fn["name"])]))
    for const in info.get("constants", []):
        lines += [f"## `{const['name']}` (const)", "", f"النوع: `{const.get('type')}`. " + " ".join(const.get("doc", [])), ""]
        if (name, const["name"]) in MODULE_EXAMPLES:
            lines.append(example_block(MODULE_EXAMPLES[(name, const["name"])]))
    for struct in info.get("structs", []):
        fields = "، ".join(f"`{f['name']} {f['type']}`" for f in struct.get("fields", []))
        lines += [f"## `{struct['name']}` (struct)", "", fields, ""] + list(struct.get("doc", [])) + [""]
        if (name, struct["name"]) in MODULE_EXAMPLES:
            lines.append(example_block(MODULE_EXAMPLES[(name, struct["name"])]))
    return "\n".join(lines).rstrip() + "\n"


# ------------------------------------------------------------------ فهرس الأخطاء

SOURCES = ("lexer.py", "parser.py", "semantic_analyzer.py", "builtin_funcs.py", "lowlevel.py", "allocators.py",
           "collection_builtins.py", "std_intrinsics.py", "modules.py", "codegen.py", "runtime_lib.py", "dict_impl.py",
           "target_os.py", "main.py", "memory_check.py")
COMPILE_CALLS = {"raise_error", "report", "make_error", "no_default_error", "error", "removed_form", "unsafe_error"}
# warn_advisory: غلاف warn للتحذير الاستشاري (0.17.0)؛ ونصوصه تُجمع كما تُجمع نصوص warn
WARN_CALLS = {"warn", "warn_advisory"}
RUNTIME_CALLS = {"emit_runtime_error_if": 2, "emit_runtime_error": 1, "runtime_text": 0}
PHASE_OF = {"lexer.py": "lexical", "parser.py": "syntax", "codegen.py": "codegen", "main.py": "command line"}


def template(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts = []
        for value in node.values:
            parts.append(value.value if isinstance(value, ast.Constant) else "…")
        return "".join(parts)
    return None


def templates(node, assigns, depth=0):
    """
    قوالب نص الرسالة في وسيط نداء (منذ 0.8.0): النص الحرفي، وفرعا الشرط (ا if ش else ب)، والدمج بـ +، والمتغير المحلي
    بكل ما أُسند إليه في دالته. وما لا يُعرف «…» (فالدمج الذي كله «…» يُهمل لاحقاً).
    """
    if depth > 4:
        return ["…"]
    single = template(node)
    if single is not None:
        return [single]
    if isinstance(node, ast.IfExp):
        return templates(node.body, assigns, depth + 1) + templates(node.orelse, assigns, depth + 1)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return [a + b for a in templates(node.left, assigns, depth + 1) for b in templates(node.right, assigns, depth + 1)]
    if isinstance(node, ast.Name) and node.id in assigns:
        found = []
        for value in assigns[node.id]:
            found += [t for t in templates(value, assigns, depth + 1) if t != "…"]
        return found or ["…"]
    return ["…"]


def _local_assigns(function):
    """{الاسم: [القيم المسندة إليه]} في دالة (بلا الدوال المتداخلة فيها)."""
    assigns = {}
    for node in ast.walk(function):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            assigns.setdefault(node.targets[0].id, []).append(node.value)
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Tuple) \
                and isinstance(node.value, ast.Tuple) and len(node.targets[0].elts) == len(node.value.elts):
            for target, value in zip(node.targets[0].elts, node.value.elts):
                if isinstance(target, ast.Name):
                    assigns.setdefault(target.id, []).append(value)
        elif isinstance(node, ast.For) and isinstance(node.iter, (ast.Tuple, ast.List)):
            # for رمز, رسالة in ((ا, "..."), (ب, "...")): كل عنصر من الأزواج قيمة للمتغير المقابل
            targets = node.target.elts if isinstance(node.target, ast.Tuple) else [node.target]
            for item in node.iter.elts:
                values = item.elts if isinstance(item, ast.Tuple) else [item]
                for target, value in zip(targets, values):
                    if isinstance(target, ast.Name):
                        assigns.setdefault(target.id, []).append(value)
    return assigns


KIND_PHASE = {"PHASE_LEXICAL": "lexical", "PHASE_SYNTAX": "syntax", "PHASE_SEMANTIC": "semantic", "PHASE_CODEGEN": "codegen"}


def scan_python():
    found = []
    for name in SOURCES:
        path = os.path.join(ROOT, name)
        tree = ast.parse(open(path, encoding="utf-8").read())
        owners, funcs, scopes = {}, {}, {}
        for cls in ast.walk(tree):
            if isinstance(cls, ast.ClassDef):
                for child in ast.walk(cls):
                    owners[id(child)] = cls.name
        # الدالة المحيطة (الأعمق): الموضع في الفهرس «الملف (الدالة)» لا رقم السطر، كي لا يتغير مع كل تعديل
        def mark(node, name, scope):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    inner, inner_scope = child.name, _local_assigns(child)
                else:
                    inner, inner_scope = name, scope
                funcs[id(child)] = inner
                scopes[id(child)] = inner_scope
                mark(child, inner, inner_scope)
        mark(tree, None, {})

        def add(arg, phase, code, node):
            for text in templates(arg, scopes.get(id(node), {})):
                found.append((text, phase, code, name, funcs.get(id(node)), owners.get(id(node))))

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            if isinstance(node.func, ast.Name):
                callee = node.func.id
                if callee in ("lex_error", "EscapeError"):
                    add(node.args[0], "lexical", 2, node)
                elif callee in ("runtime_id", "runtime_label"):
                    add(node.args[0], "runtime", 3, node)
                elif callee == "_emit_not_empty" and len(node.args) > 3:
                    add(node.args[3], "runtime", 3, node)
                elif callee == "fail":           # دالة محلية تبلّغ خطأ ترجمة (المولّد، وإنشاء الهيكل في المحلل)
                    add(node.args[0], PHASE_OF.get(name, "semantic"), 2, node)
                elif callee == "CompilerError":
                    kind = next((k.value for k in node.keywords if k.arg == "kind"), None)
                    phase = KIND_PHASE.get(getattr(kind, "id", None)) or (kind.value if isinstance(kind, ast.Constant)
                                                                        else "semantic")
                    severity = next((k.value for k in node.keywords if k.arg == "severity"), None)
                    if getattr(severity, "id", None) == "SEVERITY_WARNING":
                        phase = "warning"
                    if phase in PHASE_ORDER:
                        add(node.args[0], phase, 0 if phase == "warning" else 2, node)
                continue
            if not isinstance(node.func, ast.Attribute):
                continue
            attr = node.func.attr
            if attr in RUNTIME_CALLS:
                index = RUNTIME_CALLS[attr]
                if len(node.args) > index:
                    add(node.args[index], "runtime", 3, node)
                continue
            if attr == "check_assignable" and len(node.args) > 3:
                add(node.args[3], "semantic", 2, node)
                continue
            if attr in COMPILE_CALLS | WARN_CALLS:
                if name == "main.py" and attr != "error":
                    continue
                warn = attr in WARN_CALLS
                phase = "warning" if warn else PHASE_OF.get(name, "semantic")
                add(node.args[0], phase, 0 if warn else (1 if name == "main.py" else 2), node)
    return found


def scan_stdlib():
    """رسائل خطا_قاتل في الوحدات القياسية، بقالبها كما يحسبه المولّد (builtin_funcs.fatal_template)."""
    from my_compiler.parser import parse_code
    from my_compiler.ast_nodes import ASTNode, FuncCallNode
    from my_compiler.builtin_funcs import fatal_template
    found = []
    for name in sorted(os.listdir(os.path.join(ROOT, "stdlib"))):
        with open(os.path.join(ROOT, "stdlib", name), encoding="utf-8") as f:
            stack = list(parse_code(f.read()))
        while stack:
            node = stack.pop()
            if isinstance(node, (list, tuple)):
                stack.extend(node)
                continue
            if not isinstance(node, ASTNode):
                continue
            if isinstance(node, FuncCallNode) and node.name == "panic" and node.args:
                text = fatal_template(node.args[0])
                if text:
                    found.append((text, "runtime", 3, f"stdlib/{name}", None, None))
            stack.extend(v for v in vars(node).values() if isinstance(v, (ASTNode, list, tuple)))
    return found


def reference_outputs():
    texts = []
    base = os.path.join(ROOT, "tests", "programs")
    for root, dirs, files in os.walk(base):
        dirs.sort()                 # ترتيب ثابت في كل نظام ملفات: الفهرس يذكر أول برنامج بكل رسالة
        for f in sorted(files):
            if f.endswith(".out"):
                with open(os.path.join(root, f), encoding="utf-8") as fh:
                    texts.append((os.path.relpath(os.path.join(root, f[:-4] + ".me"), ROOT), fh.read()))
    return texts


PHASE_ORDER = {"lexical": 0, "syntax": 1, "semantic": 2, "warning": 3, "codegen": 4, "runtime": 5, "command line": 6}


def scanned_messages():
    """كل رسالة ثابتة القالب في مصادر المجمّع والمكتبة القياسية، مرة لكل (المرحلة، النص)، بأول موضع لها."""
    found, seen = [], set()
    for text, phase, code, source, line, owner in scan_python() + scan_stdlib():
        text = " ".join(text.split())
        if not re.sub(r"%[-.*0-9]*l*[a-z]|…|[\W_]", "", text) or (phase, text) in seen:   # بلا نص ثابت (%.*s)
            continue
        seen.add((phase, text))
        found.append({"message": text, "phase": phase, "exit": code, "source": f"{source} ({line})" if line else source,
                      "owner": owner})
    return found


def build_catalog():
    """الفهرس: كل رسالة بمعرّفها الثابت من سجلّ message_ids.py، وأول برنامج مرجعي يطبعها (بمعرّفها في خرجه)."""
    from my_compiler.message_ids import MESSAGES
    from my_compiler import memory_policy, warning_policy
    ids = {(phase, text): ident for ident, phase, text in MESSAGES}
    outputs = reference_outputs()
    entries = []
    for entry in scanned_messages():
        ident = ids.get((entry["phase"], entry["message"]))
        marker = f" {ident}]" if ident else None
        entry["id"] = ident or "—"
        if ident in memory_policy.LEVELS and memory_policy.severity(ident) == "error":
            entry["exit"] = 2       # درجة ذاكرة صارت خطأ بإعداد memory_policy (E0472 منذ 0.14.0)
        elif warning_policy.severity(ident) == "error":
            entry["exit"] = 2       # تحذير صار خطأ ترجمة بسياسة التحذيرات (0.17.0، warning_policy.py)
        entry["example"] = next((path for path, out in outputs if marker and marker in out), None)
        entries.append(entry)
    entries.sort(key=lambda e: (PHASE_ORDER.get(e["phase"], 9), e["id"]))
    return entries


def catalog_page(entries):
    lines = ["# فهرس رسائل الأخطاء والتحذيرات", "",
             "**مولَّد** من مصادر المجمّع والمكتبة القياسية بـ`scripts/gen_handbook.py` (كل نداء يبلّغ رسالة ثابتة النص؛ `…`",
             "موضع جزء متغير). لا يُحرَّر باليد.", "",
             "- **المعرّف** ثابت (منذ 0.8.0): يطبعه المجمّع في وسم الرسالة (`[semantic error E0123]`) وفي `--check --json`",
             "  (الحقل `id`)، وسجلّه الواحد `message_ids.py`. لا يتغير بتحسين نص الرسالة، ولا يُعاد استعمال معرّف رسالة حُذفت.",
             "  رسالة يكتبها البرنامج نفسه (`panic` في شيفرتك) بلا معرّف.",
             "- **رمز الخروج:** 2 لأخطاء الترجمة (لا يُنفَّذ شيء)، 3 لأخطاء التشغيل، 1 لسطر الأوامر، 0 للتحذير (يصير 2 مع",
             "  `--strict` إلا الاستشاري). ([cli.md](../../cli.md))",
             "- **ما في قسم «تحذير» ورمز خروجه 2** تحذير صار **خطأ ترجمة** بسياسة التحذيرات (منذ 0.17.0،",
             "  `my_compiler/warning_policy.py`): مرحلته في السجلّ تبقى «تحذير» لأن معرّفه لا يتغير. وما بقي منها برمز 0",
             "  إمّا خلف `--warn-unproven` فلا يُعرض افتراضياً، وإمّا تحذير افتراضي.",
             "- **مثال يسببها:** أول برنامج مرجعي في `tests/programs/` يطبع معرّفها؛ «—» حين لا برنامج يطبعها بعد. الأخطاء الشائعة",
             "  بسببها وإصلاحها مشغَّلين في [common.md](common.md).",
             "- رسائل `توليد الكود` غير رمز خارجي مفقود شبكة أمان: لا يبلغها برنامج يمرّ من الفحص الدلالي.", ""]
    lines += ["## أكثر الرسائل ظهوراً، بمثال", "",
              "عُدّت في مخرجات البرامج المرجعية. ما ليس منها في [common.md](common.md) (هناك بسببه وإصلاحه):", ""]
    for title, source, *want in CATALOG_EXAMPLES:
        block = example_block(source)
        if want and want[0] not in block:
            raise SystemExit(f"مثال الفهرس «{title}» لا يطبع رسالته: {want[0]}")
        lines += [f"### {title}", "", block]
    phase = None
    for e in entries:
        if e["phase"] != phase:
            phase = e["phase"]
            lines += ["", f"## {phase}", "", "| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |", "|---|---|---|---|---|"]
        message = e["message"].replace("|", "\\|")
        example = f"`{e['example']}`" if e["example"] else "—"
        lines.append(f"| `{e['id']}` | {message} | {e['exit']} | `{e['source']}` | {example} |")
    covered = sum(1 for e in entries if e["example"])
    lines += ["", f"الرسائل: {len(entries)}، ولها مثال من البرامج المرجعية: {covered}."]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ المفردات

def lexicon_page():
    d = language.describe_language()
    esc = lambda t: str(t).replace("|", "\\|")
    lines = ["# المفردات", "",
             "**مولَّدة** من `language.describe_language()` (ما يطبعه `meem --list-keywords --json`)؛ والاختبار",
             "`tests/test_language.py` يتحقق أنها تطابق ما يعرفه المحلل اللفظي والنحوي.", "",
             f"- امتداد الملفات: `{d['file_extension']}`. التعليق: `{d['comment']}` إلى آخر السطر، و"
             f"`{d['block_comment']['open']} ... {d['block_comment']['close']}` لعدة أسطر "
             f"({'متداخلة مسموحة' if d['block_comment']['nested'] else 'بلا تداخل'})، "
             f"و`{d['block_comment']['shebang']}` في أول سطر الملف وحده.",
             f"- الكتل بالمسافة البادئة بعد `:`، لا بأقواس: المستوى {d['indent']['unit']} مسافات، والجدولة تُعدّ "
             f"{d['indent']['tab_width']}.",
             f"- النص بين `\"` و`\"`، والرمز (حرف واحد) بين `'` و`'`. الصيغ داخل النص والرمز: `\\n` `\\r` `\\t` `\\\\` `\\'` `\\\"`"
             " `\\0` (`lexer._ESCAPES`)، و`\\xHH` برقمين ست عشريين و`\\uHHHH` بأربعة: الحرف بنقطة ترميزه (`\\x41` هو `A`،"
             " و`\\u0628` هو `ب`) (منذ 0.8.0). صيغة رقمية ناقصة خطأ لفظي، وأي صيغة أخرى تبقى كما كُتبت.",
             "- الاسم تتابع أحرف ASCII (ومنها الأرقام و`_`) ينتهي عند مسافة أو أحد هذه: "
             + " ".join(f"`{c}`" for c in d["identifier_stop_chars"]) + "." if d.get("identifier_stop_chars") else "", "",
             "## الكلمات المفتاحية", "",
             "«سياقية» تبقى اسماً عادياً خارج صيغتها؛ وغيرها محجوز.", "",
             "| الكلمة | صيغ أخرى | الصنف | سياقية | الوصف |", "|---|---|---|---|---|"]
    for k in d["keywords"]:
        lines.append(f"| `{k['word']}` | {'، '.join(k['aliases']) or '—'} | {k['kind']} | {'نعم' if k['contextual'] else '—'} "
                     f"| {esc(k['description'])} |")
    for c in d["compound_keywords"]:
        lines.append(f"| `{c['words']}` | — | {c['kind']} | — | {esc(c['description'])} |")
    lines += ["", "## القيم الثابتة", "", "| الاسم | النوع | الوصف |", "|---|---|---|"]
    lines += [f"| `{c['word']}` | {c['type']} | {esc(c['description'])} |" for c in d["constants"]]
    lines += ["", "## الأنواع", "", "| النوع | الوصف |", "|---|---|"]
    lines += [f"| `{t['word']}` | {esc(t['description'])} |" for t in d["types"]]
    lines += ["", "صيغ الأنواع المركّبة:", "", "| الصيغة | مثال |", "|---|---|"]
    lines += [f"| `{f['form']}` | `{f['example']}` |" for f in d["type_forms"]]
    lines += ["", "أنواع تواقيع `خارجي` وما يقابلها في C:", "", "| النوع | C |", "|---|---|"]
    lines += [f"| `{t['word']}` | {esc(t['c_type'])} |" for t in d["extern_types"]]
    lines += ["", "## المعاملات", "", "| الرمز | الصنف | الوصف |", "|---|---|---|"]
    lines += [f"| `{esc(o['symbol'])}` | {o['kind']} | {esc(o['description'])} |" for o in d["operators"]]
    lines += ["", "علامات الترقيم: " + " ".join(f"`{p}`" for p in d["punctuation"]) + "."]
    lines += ["", "المدمجات في [../stdlib/builtins.md](../stdlib/builtins.md)."]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ الخيارات

def options_page():
    proc = subprocess.run([sys.executable, "-m", "my_compiler.main", "--list-options", "--json"], capture_output=True,
                          cwd=PROJECT, env=dict(os.environ, PYTHONPATH=PROJECT), timeout=60)
    info = json.loads(proc.stdout.decode("utf-8"))
    lines = ["# خيارات سطر الأوامر", "",
             "**مولَّدة** من `meem --list-options --json` (العقد " + str(info.get("contract")) + "؛ الشرح في",
             "[../../cli.md](../../cli.md) و[../../tools-contract.md](../../tools-contract.md).", "",
             "| الخيار | القيمة | النطاق | منذ | الوصف |", "|---|---|---|---|---|"]
    for o in info["options"]:
        value = o.get("value") or ("—" if not o.get("takes_value") else "قيمة")
        lines.append(f"| `{o['name']}` | {value} | {o.get('scope')} | {o.get('since') or '—'} | "
                     f"{o.get('description', '').replace('|', '\\|')} |")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ البيان

def manifest(pages):
    items = []
    for page in sorted(pages):
        with open(os.path.join(HANDBOOK, page), encoding="utf-8") as f:
            text = f.read()
        title = next((l[2:].strip() for l in text.splitlines() if l.startswith("# ")), page)
        topic = page.split("/")[0] if "/" in page else "global"
        for index, (source, kind, expected) in enumerate(PAIR.findall(text), 1):
            items.append(_entry(f"docs/handbook/{page}#{index}", title, topic, source, ()))
    examples = os.path.join(ROOT, "examples")
    for root, dirs, files in os.walk(examples):
        dirs.sort()
        for f in sorted(files):
            if f.endswith(".me"):
                path = os.path.join(root, f)
                with open(path, encoding="utf-8") as fh:
                    source = fh.read()
                items.append(_entry(os.path.relpath(path, ROOT), f[:-2], os.path.basename(root), source, EXAMPLE_FLAGS))
    return items


def _tags(source):
    words = ("closure", "arena", "free", "danger", "extern", "cstruct", "struct", "func", "import", "for", "while", "map",
             "pointer", "slice", "no_default")
    return [w for w in words if w in source]


def _entry(path, title, topic, source, flags):
    out, err, code = run(source, flags=flags)
    version = DEV_VERSION
    if os.path.exists(RELEASE) and run(source, meem=RELEASE, flags=flags) == (out, err, code):
        version = RELEASE_VERSION
    return {"path": path, "title": title, "topic": topic, "tags": _tags(source), "flags": list(flags), "stdout": out,
            "stderr": err, "exit": code, "version": version}


def generated():
    """الصفحات المولَّدة: {المسار داخل الكتاب: النص}."""
    catalog = build_catalog()
    pages = {"stdlib/builtins.md": builtins_page(catalog), "errors/catalog.md": catalog_page(catalog),
             "tools/options.md": options_page(), "language/01-lexicon.md": lexicon_page()}
    for name in sorted(os.listdir(os.path.join(ROOT, "stdlib"))):
        if name.endswith(".me"):
            stem = name[:-len(".me")]
            pages[f"stdlib/{stem}.md"] = module_page(stem)
    return pages


def main(argv):
    pages = generated()
    for rel, text in pages.items():
        path = os.path.join(HANDBOOK, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    md = []
    for root, dirs, files in os.walk(HANDBOOK):
        dirs.sort()
        md += [os.path.relpath(os.path.join(root, f), HANDBOOK) for f in files if f.endswith(".md")]
    data = {"generated_by": "scripts/gen_handbook.py", "release": RELEASE_VERSION, "development": DEV_VERSION,
            "examples": manifest(md)}
    os.makedirs(os.path.join(HANDBOOK, "examples"), exist_ok=True)
    with open(os.path.join(HANDBOOK, "examples", "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"{len(pages)} صفحة مولَّدة، و{len(data['examples'])} مثالاً في البيان")


if __name__ == "__main__":
    main(sys.argv)


def refresh_ids(path):
    """
    صفحة يدوية: كل ```خطأ يخالف ما يطبعه مثاله الآن بمعرّفات الرسائل وحدها (منذ 0.8.0) يُكتب بالخرج الجديد. ما يخالفه بغير
    ذلك يُترك ويُرجَع (للمراجعة باليد). أداة كتابة لا تُستدعى في الاختبار.
    """
    with open(path, encoding="utf-8") as f:
        text = f.read()
    strip = lambda t: re.sub(r" E[0-9]{4}\]", "]", t)
    left = []

    def refresh(m):
        source, kind, body = m.group(1), m.group(2), m.group(3)
        if kind != "error":
            return m.group(0)
        out, err, code = run(source.rstrip("\n"))
        new = error_body(code, out, err)
        if new == body or strip(new) != strip(body):
            if new != body:
                left.append(source.splitlines()[0])
            return m.group(0)
        return m.group(0).replace(body, new)

    text = PAIR.sub(refresh, text)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return left


def fill_placeholders(path):
    """
    صفحة يدوية: كل ```الناتج فيها «؟؟» وحدها تُملأ بما يطبعه المثال فعلاً (أو تصير ```خطأ). أداة كتابة لا تُستدعى في
    الاختبار؛ ما تكتبه يُراجَع باليد ثم يتحقق منه tests/test_docs.py.
    """
    with open(path, encoding="utf-8") as f:
        text = f.read()

    def fill(m):
        source = m.group(1)
        if m.group(3).strip() != "؟؟":
            return m.group(0)
        return example_block(source.rstrip("\n"))

    text = PAIR.sub(fill, text)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
