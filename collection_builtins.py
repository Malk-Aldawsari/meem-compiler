# my_compiler/collection_builtins.py
"""
الدوال الرئيسية للنصوص والقوائم والقواميس (بعد 0.7.0، أمر المالك د). مدمجات لا وحدة: دوال القوائم تأخذ معاملاً
بنوع العنصر، وهذا لا يُكتب بلغة ميم اليوم (docs/stdlib-design.md، القسم د).

    بحث(ن, جزء)            موضع أول ظهور (بعدد الأحرف)، أو -1.       بحث(ق, قيمة): فهرس أول عنصر يساويها، أو -1
    يحوي(ن, جزء)           هل يظهر الجزء في النص؟   يحوي(ق, قيمة) في القائمة؟   يحوي(قاموس, مفتاح) كـ يوجد
    قص_الفراغات(ن)         عرض بلا فراغات ASCII في طرفيه (لا حجز)
    يبدأ_بـ(ن, بادئة)  ينتهي_بـ(ن, لاحقة)
    ادرج(ق, موضع, قيمة)    يدرج قبل الموضع (0 إلى الطول)
    احذف(ق, موضع)          يحذف العنصر (احذف على القاموس في builtin_funcs: تُوسَّع هنا)
    رتب(ق)                  ترتيب تصاعدي في المكان: أعداد، كسور (ليس_عدداً في الآخر)، نصوص (بترتيب نقاط الترميز)
    اعكس(ق)                 عكس في المكان
    مفاتيح(ق[, م])  قيم(ق[, م])   قائمة جديدة بترتيب الإدراج، من المخصص؛ المفاتيح النصية تُنسخ إليه

لا تحرير ضمني: احذف من قائمة لا يعيد ذاكرة ما في العنصر (كـ حرر، لا يتبع).
"""

from llvmlite import ir

from .builtin_funcs import Builtin, register, BUILTINS
from .lang_types import UNKNOWN, type_to_arabic, is_assignable
from .values import get_llvm_type, STR_TYPE
from .runtime_lib import FnBuilder, compile_fast, emit_new_list, emit_list_push, make_str, fresh_str, _out_of_memory
from . import dict_impl

I1 = ir.IntType(1)
I8 = ir.IntType(8)
I32 = ir.IntType(32)
I64 = ir.IntType(64)
I8P = I8.as_pointer()
DOUBLE = ir.DoubleType()
VOID = ir.VoidType()

SEARCHABLE = ("int", "float", "bool", "char", "str")       # عناصر يُبحث عنها بالمساواة
SORTABLE = ("int", "float", "str")


def _is_list(t):
    return isinstance(t, tuple) and bool(t) and t[0] == "list"


def _is_dict(t):
    return isinstance(t, tuple) and bool(t) and t[0] == "dict"


def _c_fn(cg, name, fn_type):
    """دالة C بالتوقيع المطلوب، ولو صرّح بها برنامج المستخدم بتوقيع آخر قبلنا."""
    fn = cg.extern(name, fn_type)
    return fn if fn.function_type == fn_type else cg.builder.bitcast(fn, fn_type.as_pointer())


def _shared(cg, key, build):
    cache = cg.__dict__.setdefault("_collection_fns", {})
    if key not in cache:
        cache[key] = build()
    return cache[key]


def _text(cg, arg):
    """(البايتات، الطول) لنص؛ النص لاشيء خطأ تشغيل."""
    value, _ = cg.eval_expr(arg)
    b = cg.builder
    data = b.extract_value(value, 0)
    cg.emit_runtime_error_if(b.icmp_unsigned("==", data, ir.Constant(I8P, None)), arg,
                             "a str whose value is nil cannot be used here (was it freed with free?)")
    cg.check_str_live(value, arg)
    return value, data, cg.builder.extract_value(value, 1)


def _require_text(an, node, position, t):
    if t not in ("str", UNKNOWN):
        an.raise_error(f"argument number {position} to '{node.name}' must be a str but the type '{type_to_arabic(t)}' was found",
                       node.args[position - 1])


def _require_index(an, node, position, t):
    if t not in ("int", UNKNOWN):
        an.raise_error(f"the position in '{node.name}' is an integer, not '{type_to_arabic(t)}'", node.args[position - 1])


# ------------------------------------------------------------------ دوال وقت التشغيل

def _utf8_count_fn(cg):
    """عدد الأحرف (نقاط الترميز) في n بايت: البايتات التي ليست تتمة (10xxxxxx)."""
    def build():
        f = FnBuilder(cg, "_utf8_count", I64, [I8P, I64])
        b = f.b
        p, n = f.args
        count = f.var(I64, I64(0))

        def body(i):
            byte = b.load(b.gep(p, [i]))
            lead = b.icmp_unsigned("!=", b.and_(byte, I8(0xC0)), I8(0x80))
            b.store(b.add(b.load(count), b.zext(lead, I64)), count)

        f.count_loop(n, body)
        b.ret(b.load(count))
        compile_fast(f.fn)
        return f.fn
    return _shared(cg, "utf8_count", build)


def _memmem(cg):
    return _c_fn(cg, "memmem", ir.FunctionType(I8P, [I8P, I64, I8P, I64]))


def _memcmp(cg):
    return _c_fn(cg, "memcmp", ir.FunctionType(I32, [I8P, I8P, I64]))


def _memmove(cg):
    return _c_fn(cg, "memmove", ir.FunctionType(I8P, [I8P, I8P, I64]))


def _text_offset(cg, hay, hay_len, needle, needle_len):
    """إزاحة أول ظهور بالبايتات، أو -1."""
    b = cg.builder
    found = b.call(_memmem(cg), [hay, hay_len, needle, needle_len])
    missing = b.icmp_unsigned("==", found, ir.Constant(I8P, None))
    offset = b.sub(b.ptrtoint(found, I64), b.ptrtoint(hay, I64))
    return b.select(missing, I64(-1), offset)


def _equal_fn(cg, elem_t):
    """دالة مساواة عنصرين (بقيمتيهما) لنوع يُبحث عنه: i1."""
    def build():
        ty = get_llvm_type(elem_t)
        f = FnBuilder(cg, f"_eq_{SEARCHABLE.index(elem_t)}", I1, [ty, ty])
        b = f.b
        x, y = f.args
        if elem_t == "float":
            b.ret(b.fcmp_ordered("==", x, y))
        elif elem_t != "str":
            b.ret(b.icmp_unsigned("==", x, y))
        else:
            xd, yd = b.extract_value(x, 0), b.extract_value(y, 0)
            xn, yn = b.extract_value(x, 1), b.extract_value(y, 1)
            null = ir.Constant(I8P, None)
            same_null = b.icmp_unsigned("==", b.icmp_unsigned("==", xd, null), b.icmp_unsigned("==", yd, null))
            f.if_(b.not_(b.and_(same_null, b.icmp_unsigned("==", xn, yn))), lambda: b.ret(I1(0)))
            f.if_(b.icmp_unsigned("==", xd, null), lambda: b.ret(I1(1)))
            b.ret(b.icmp_signed("==", b.call(_memcmp(cg), [xd, yd, xn]), I32(0)))
        return f.fn
    return _shared(cg, ("eq", elem_t), build)


def _list_find_fn(cg, elem_t):
    """فهرس أول عنصر يساوي القيمة في القائمة، أو -1."""
    def build():
        ty = get_llvm_type(elem_t)
        list_ty = get_llvm_type(("list", elem_t))
        f = FnBuilder(cg, f"_list_find_{SEARCHABLE.index(elem_t)}", I64, [list_ty, ty])
        b = f.b
        header, value = f.args
        data = b.load(b.gep(header, [I32(0), I32(0)]))
        count = b.zext(b.load(b.gep(header, [I32(0), I32(1)])), I64)
        eq = _equal_fn(cg, elem_t)

        def body(i):
            f.if_(b.call(eq, [b.load(b.gep(data, [i])), value]), lambda: b.ret(i))

        f.count_loop(count, body)
        b.ret(I64(-1))
        return f.fn
    return _shared(cg, ("find", elem_t), build)


def _compare_fn(cg, elem_t):
    """مقارن qsort: int (i8*, i8*). الكسر: ليس_عدداً بعد كل عدد؛ النص: بايتاته (ترتيب نقاط الترميز) ثم طوله."""
    def build():
        ty = get_llvm_type(elem_t)
        f = FnBuilder(cg, f"_cmp_{SORTABLE.index(elem_t)}", I32, [I8P, I8P])
        b = f.b
        x = b.load(b.bitcast(f.args[0], ty.as_pointer()))
        y = b.load(b.bitcast(f.args[1], ty.as_pointer()))
        if elem_t == "int":
            b.ret(b.sub(b.zext(b.icmp_signed(">", x, y), I32), b.zext(b.icmp_signed("<", x, y), I32)))
        elif elem_t == "float":
            f.if_(b.fcmp_ordered("<", x, y), lambda: b.ret(I32(-1)))
            f.if_(b.fcmp_ordered(">", x, y), lambda: b.ret(I32(1)))
            nan_x = b.zext(b.fcmp_unordered("uno", x, x), I32)
            nan_y = b.zext(b.fcmp_unordered("uno", y, y), I32)
            b.ret(b.sub(nan_x, nan_y))
        else:
            xn, yn = b.extract_value(x, 1), b.extract_value(y, 1)
            shorter = b.select(b.icmp_unsigned("<", xn, yn), xn, yn)
            null = ir.Constant(I8P, None)
            xd, yd = b.extract_value(x, 0), b.extract_value(y, 0)
            # لاشيء قبل كل نص
            f.if_(b.icmp_unsigned("==", xd, null),
                  lambda: b.ret(b.select(b.icmp_unsigned("==", yd, null), I32(0), I32(-1))))
            f.if_(b.icmp_unsigned("==", yd, null), lambda: b.ret(I32(1)))
            diff = b.call(_memcmp(cg), [xd, yd, shorter])
            f.if_(b.icmp_signed("!=", diff, I32(0)), lambda: b.ret(diff))
            b.ret(b.sub(b.zext(b.icmp_unsigned(">", xn, yn), I32), b.zext(b.icmp_unsigned("<", xn, yn), I32)))
        return f.fn
    return _shared(cg, ("cmp", elem_t), build)


def _trim_fns(cg):
    """(أول بايت ليس فراغاً، ونهاية آخر بايت ليس فراغاً): فراغات ASCII (مسافة \\t \\n \\v \\f \\r)."""
    def is_space(b, byte):
        return b.or_(b.icmp_unsigned("==", byte, I8(32)),
                     b.and_(b.icmp_unsigned(">=", byte, I8(9)), b.icmp_unsigned("<=", byte, I8(13))))

    def build_lead():
        f = FnBuilder(cg, "_str_trim_lead", I64, [I8P, I64])
        b = f.b
        p, n = f.args
        i = f.var(I64, I64(0))
        f.while_(lambda: b.and_(b.icmp_signed("<", b.load(i), n), is_space(b, b.load(b.gep(p, [b.load(i)])))),
                 lambda: b.store(b.add(b.load(i), I64(1)), i))
        b.ret(b.load(i))
        return f.fn

    def build_trail():
        f = FnBuilder(cg, "_str_trim_trail", I64, [I8P, I64, I64])
        b = f.b
        p, start, n = f.args
        end = f.var(I64, n)
        f.while_(lambda: b.and_(b.icmp_signed(">", b.load(end), start),
                                is_space(b, b.load(b.gep(p, [b.sub(b.load(end), I64(1))])))),
                 lambda: b.store(b.sub(b.load(end), I64(1)), end))
        b.ret(b.load(end))
        return f.fn
    return _shared(cg, "trim_lead", build_lead), _shared(cg, "trim_trail", build_trail)


def _list_parts(cg, header):
    b = cg.builder
    return (b.gep(header, [I32(0), I32(0)]), b.gep(header, [I32(0), I32(1)]))


def _storable(cg, val, vtype, elem_t, node):
    """القيمة جاهزة لتُكتب في عنصر: تحويل عدد إلى كسر، والهيكل والمصفوفة يُقرآن من موضعهما."""
    val = cg.coerce(val, vtype, elem_t, node)
    return cg.builder.load(val) if cg.is_aggregate(elem_t) else val


# ------------------------------------------------------------------ النصوص والبحث

@register
class Find(Builtin):
    names = ("find",)
    usage = "find(text, part)   or   find(list, value)"
    summary = "the index of the part's first occurrence in the text (counted in characters, from 0), or the index of the first item equal to the value in the list; nil when it is not there (i64? since 0.11.0, it used to be -1)"
    min_args = max_args = 2
    returns = ("opt", "int")
    returns_label = "i64?"
    pure = True

    def expected_arg(self, index, previous_types):
        if index == 1 and previous_types and _is_list(previous_types[0]):
            return previous_types[0][1]
        return None

    def check(self, an, node, arg_types):
        _check_container_search(an, node, arg_types, allow_dict=False)

    def emit(self, cg, node):
        if _is_list(cg.sem(node.args[0])):
            index = _emit_list_find(cg, node)
        else:
            _, hay, hay_len = _text(cg, node.args[0])
            _, needle, needle_len = _text(cg, node.args[1])
            b = cg.builder
            offset = _text_offset(cg, hay, hay_len, needle, needle_len)
            chars = b.call(_utf8_count_fn(cg), [hay, b.select(b.icmp_signed("<", offset, I64(0)), I64(0), offset)])
            index = b.select(b.icmp_signed("<", offset, I64(0)), I64(-1), chars)
        # عدد؟: الموضع، أو لاشيء إن لم يوجد
        b = cg.builder
        result_t = ("opt", "int")
        found = cg.opt_wrap(index, result_t)
        return b.select(b.icmp_signed("<", index, I64(0)), cg.opt_none(result_t), found), result_t


def _check_container_search(an, node, arg_types, allow_dict):
    container, wanted = arg_types
    if UNKNOWN in (container, wanted):
        return
    if container == "str":
        _require_text(an, node, 2, wanted)
        return
    if allow_dict and _is_dict(container):
        if not is_assignable(container[1], wanted):
            an.raise_error(f"the map's key is of type '{type_to_arabic(container[1])}', not '{type_to_arabic(wanted)}'",
                           node.args[1])
        return
    if not _is_list(container):
        what = "a str, a list or a map" if allow_dict else "a str or a list"
        an.raise_error(f"'{node.name}' takes {what} but the type '{type_to_arabic(container)}' was found", node.args[0])
    if container[1] not in SEARCHABLE:
        an.raise_error(
            f"'{node.name}' on a list whose items are '{type_to_arabic(container[1])}' is not supported", node.args[0],
            hint="searching by equality is for lists of integers, fractions, strings, characters and booleans; for anything else write a loop.")
    if not is_assignable(container[1], wanted):
        an.raise_error(f"the value is of type '{type_to_arabic(wanted)}' and the list's items are '{type_to_arabic(container[1])}'", node.args[1])


def _emit_list_find(cg, node):
    header, list_t = cg.eval_expr(node.args[0])
    val, vtype = cg.eval_expr(node.args[1])
    elem_t = list_t[1]
    return cg.builder.call(_list_find_fn(cg, elem_t), [header, cg.coerce(val, vtype, elem_t, node)])


@register
class Contains(Builtin):
    names = ("contains",)
    usage = "contains(text, part)   or   contains(list, value)   or   contains(map, key)"
    summary = "does the part appear in the text, or the value in the list, or the key in the map (as has)?"
    min_args = max_args = 2
    returns = "bool"
    pure = True

    def expected_arg(self, index, previous_types):
        if index == 1 and previous_types and (_is_list(previous_types[0]) or _is_dict(previous_types[0])):
            return previous_types[0][1]
        return None

    def check(self, an, node, arg_types):
        _check_container_search(an, node, arg_types, allow_dict=True)

    def emit(self, cg, node):
        container_t = cg.sem(node.args[0])
        b = cg.builder
        if _is_list(container_t):
            return cg.builder.icmp_signed(">=", _emit_list_find(cg, node), I64(0)), "bool"
        if _is_dict(container_t):
            return BUILTINS["has"].emit(cg, node)
        _, hay, hay_len = _text(cg, node.args[0])
        _, needle, needle_len = _text(cg, node.args[1])
        offset = _text_offset(cg, hay, hay_len, needle, needle_len)
        return cg.builder.icmp_signed(">=", offset, I64(0)), "bool"


@register
class Trim(Builtin):
    names = ("trim",)
    usage = "trim(text)"
    summary = ("the text without the spaces at its start and end (space, \\t, \\n, \\r, \\v, \\f), "
               "as a view over its own bytes with no allocation (like sub)")
    returns = "str"
    pure = True

    def check(self, an, node, arg_types):
        _require_text(an, node, 1, arg_types[0])

    def emit(self, cg, node):
        value, data, length = _text(cg, node.args[0])
        lead, trail = _trim_fns(cg)
        b = cg.builder
        start = b.call(lead, [data, length])
        end = b.call(trail, [data, start, length])
        view = b.insert_value(value, b.gep(data, [start]), 0)
        return b.insert_value(view, b.sub(end, start), 1), "str"


class _Affix(Builtin):
    min_args = max_args = 2
    returns = "bool"
    pure = True
    at_end = False

    def check(self, an, node, arg_types):
        _require_text(an, node, 1, arg_types[0])
        _require_text(an, node, 2, arg_types[1])

    def emit(self, cg, node):
        _, hay, hay_len = _text(cg, node.args[0])
        _, affix, affix_len = _text(cg, node.args[1])
        b = cg.builder
        fits = b.icmp_unsigned("<=", affix_len, hay_len)
        n = b.select(fits, affix_len, I64(0))
        start = b.gep(hay, [b.sub(hay_len, n)]) if self.at_end else hay
        same = b.icmp_signed("==", b.call(_memcmp(cg), [start, affix, n]), I32(0))
        return b.and_(fits, same), "bool"


@register
class StartsWith(_Affix):
    names = ("starts_with",)
    usage = "starts_with(text, prefix)"
    summary = "does the text start with the prefix? (an empty prefix: true)"


@register
class EndsWith(_Affix):
    names = ("ends_with",)
    usage = "ends_with(text, suffix)"
    summary = "does the text end with the suffix? (an empty suffix: true)"
    at_end = True


# ------------------------------------------------------------------ القوائم

def _require_list(an, node, t, what=None):
    if t != UNKNOWN and not _is_list(t):
        an.raise_error(f"'{node.name}' works with lists but the type '{type_to_arabic(t)}' was found", node.args[0],
                       hint=what)


@register
class Insert(Builtin):
    names = ("insert",)
    usage = "insert(list, index, value)"
    summary = "inserts the value before the item at that index (0 to the list's length; the length means at its end, as append does)"
    min_args = max_args = 3

    def expected_arg(self, index, previous_types):
        if index == 2 and previous_types and _is_list(previous_types[0]):
            return previous_types[0][1]
        return None

    def check(self, an, node, arg_types):
        _require_list(an, node, arg_types[0])
        _require_index(an, node, 2, arg_types[1])
        if _is_list(arg_types[0]):
            an.check_assignable(
                arg_types[0][1], arg_types[2], node.args[2],
                f"the value's type '{type_to_arabic(arg_types[2])}' does not match the list's item type '{type_to_arabic(arg_types[0][1])}'", holder=("list",))

    def emit(self, cg, node):
        header, list_t = cg.eval_expr(node.args[0])
        idx, _ = cg.eval_expr(node.args[1])
        val, vtype = cg.eval_expr(node.args[2])
        elem_t = list_t[1]
        elem_ty = get_llvm_type(elem_t)
        b = cg.builder
        p_data, p_count = _list_parts(cg, header)
        count = b.zext(b.load(p_count), I64)
        cg.emit_runtime_error_if(b.or_(b.icmp_signed("<", idx, I64(0)), b.icmp_signed(">", idx, count)), node,
                                 "the insert position %lld is outside the list (0 to %lld)", [idx, count])
        b = cg.builder
        value = _storable(cg, val, vtype, elem_t, node)
        emit_list_push(cg, b, cg.current_func, header, value, elem_ty)
        b = cg.builder
        data = b.load(p_data)
        size = cg.sizeof(b, elem_ty)
        moved = b.mul(b.sub(count, idx), size)
        b.call(_memmove(cg), [b.bitcast(b.gep(data, [b.add(idx, I64(1))]), I8P),
                              b.bitcast(b.gep(data, [idx]), I8P), moved])
        b.store(value, b.gep(data, [idx]))
        return None, "void"


def _emit_list_remove(cg, node):
    header, list_t = cg.eval_expr(node.args[0])
    idx, _ = cg.eval_expr(node.args[1])
    elem_ty = get_llvm_type(list_t[1])
    b = cg.builder
    p_data, p_count = _list_parts(cg, header)
    count = b.zext(b.load(p_count), I64)
    cg.emit_runtime_error_if(b.or_(b.icmp_signed("<", idx, I64(0)), b.icmp_signed(">=", idx, count)), node,
                             "the index %lld is outside the list's bounds (its length is %lld)", [idx, count])
    b = cg.builder
    data = b.load(p_data)
    moved = b.mul(b.sub(b.sub(count, idx), I64(1)), cg.sizeof(b, elem_ty))
    b.call(_memmove(cg), [b.bitcast(b.gep(data, [idx]), I8P),
                          b.bitcast(b.gep(data, [b.add(idx, I64(1))]), I8P), moved])
    b.store(b.trunc(b.sub(count, I64(1)), I32), p_count)
    return None, "void"


def _extend_delete():
    """احذف(القاموس, المفتاح) تقبل أيضاً احذف(القائمة, الموضع)."""
    delete = BUILTINS["remove"]
    cls = type(delete)
    dict_check, dict_emit = cls.check, cls.emit

    def check(self, an, node, arg_types):
        if _is_list(arg_types[0]):
            _require_index(an, node, 2, arg_types[1])
            return
        dict_check(self, an, node, arg_types)

    def emit(self, cg, node):
        if _is_list(cg.sem(node.args[0])):
            return _emit_list_remove(cg, node)
        return dict_emit(self, cg, node)

    cls.check, cls.emit = check, emit
    cls.usage = "remove(map, key)   or   remove(list, index)"
    cls.summary = ("removes a key from the map and returns its value (since 0.13.0; a runtime error when it "
                   "is not there, and the value is yours: free it if it is a string or a container you do "
                   "not need), or the item at that index from the list (outside it is a runtime error)")


_extend_delete()


@register
class Sort(Builtin):
    names = ("sort",)
    usage = "sort(list)"
    summary = "sorts a list of integers, fractions or strings in place, ascending. A not-a-number fraction goes last; strings go by code point (not Arabic dictionary order)"

    def check(self, an, node, arg_types):
        _require_list(an, node, arg_types[0])
        if _is_list(arg_types[0]) and arg_types[0][1] not in SORTABLE:
            an.raise_error(f"'sort' on a list whose items are '{type_to_arabic(arg_types[0][1])}' is not supported", node.args[0],
                           hint="sorting is for lists of integers, fractions and strings.")

    def emit(self, cg, node):
        header, list_t = cg.eval_expr(node.args[0])
        elem_t = list_t[1]
        b = cg.builder
        p_data, p_count = _list_parts(cg, header)
        cmp = _compare_fn(cg, elem_t)
        qsort = _c_fn(cg, "qsort", ir.FunctionType(VOID, [I8P, I64, I64, cmp.type]))
        b.call(qsort, [b.bitcast(b.load(p_data), I8P), b.zext(b.load(p_count), I64),
                       cg.sizeof(b, get_llvm_type(elem_t)), cmp])
        return None, "void"


@register
class SortBy(Builtin):
    names = ("sort_by",)
    usage = "sort_by(list, before)"
    summary = "sorts the list in place with a comparator: before(a, b) is true when a comes before b. A stable sort (equals keep their order), and for any item type (since 0.8.0)"
    min_args = max_args = 2

    def expected_arg(self, index, previous_types):
        if index == 1 and previous_types and _is_list(previous_types[0]):
            elem = previous_types[0][1]
            return ("func", (elem, elem), "bool")
        return None

    def check(self, an, node, arg_types):
        _require_list(an, node, arg_types[0])
        if not _is_list(arg_types[0]) or UNKNOWN in arg_types:
            return
        elem = arg_types[0][1]
        want = ("func", (elem, elem), "bool")
        if arg_types[1] != want:
            an.raise_error(
                f"the comparator of 'sort_by' is of type '{type_to_arabic(want)}' but '{type_to_arabic(arg_types[1])}' was found",
                node.args[1], hint="a comparator is a function that takes two items and returns true if the first comes before the second.",
            )

    def emit(self, cg, node):
        header, list_t = cg.eval_expr(node.args[0])
        cmp, _ = cg.eval_expr(node.args[1])
        elem_t = list_t[1]
        b = cg.builder
        p_data, p_count = _list_parts(cg, header)
        sort = _shared(cg, ("sort_by", elem_t), lambda: _build_merge_sort(cg, elem_t, cmp.type))
        count = b.load(p_count)
        b.call(sort, [b.load(p_data), count if count.type == I64 else b.zext(count, I64), cmp])
        return None, "void"


def _build_merge_sort(cg, elem_t, cmp_ty):
    """void(عناصر، العدد، المقارن): دمج من الأسفل إلى الأعلى بمخزن مؤقت من C، مستقر: الأيمن يتقدم إن كان قبل الأيسر فقط."""
    ty = get_llvm_type(elem_t)
    f = FnBuilder(cg, f"_list_sort_by_{len(cg.__dict__.get('_collection_fns', {}))}", VOID, [ty.as_pointer(), I64, cmp_ty])
    b = f.b
    data, n, cmp = f.args
    by_pointer = cg.is_aggregate(elem_t)          # الهيكل والمصفوفة يُمرَّران إلى دالة ميم بمؤشرهما
    size = cg.sizeof(b, ty)
    malloc = cg.malloc_fn
    free = cg.extern("free", ir.FunctionType(VOID, [I8P]))
    memcpy = cg.extern("memcpy", ir.FunctionType(I8P, [I8P, I8P, I64]))
    done = f.fn.append_basic_block("done")
    work = f.fn.append_basic_block("work")
    b.cbranch(b.icmp_signed("<", n, I64(2)), done, work)
    b.position_at_end(work)
    raw = b.call(malloc, [b.mul(n, size)])
    f.if_(b.icmp_unsigned("==", raw, ir.Constant(I8P, None)), lambda: _out_of_memory(cg, b))
    tmp = b.bitcast(raw, ty.as_pointer())
    width, i, lo, mid, hi, a, c, k = (f.var(I64, I64(0)) for _ in range(8))
    take_right = f.var(I1, I1(0))
    b.store(I64(1), width)
    least = lambda x, y: b.select(b.icmp_signed("<", x, y), x, y)

    def arg(base, index):
        slot = b.gep(base, [index])
        return slot if by_pointer else b.load(slot)

    def merge_step():
        b.store(I1(0), take_right)
        f.if_(b.icmp_signed("<", b.load(c), b.load(hi)), lambda: b.store(
            b.or_(b.icmp_signed(">=", b.load(a), b.load(mid)),
                  b.call(cmp, [arg(data, b.load(c)), arg(data, b.load(a))])), take_right))
        right, left, after = (f.fn.append_basic_block(x) for x in ("right", "left", "after"))
        b.cbranch(b.load(take_right), right, left)
        for block, src in ((right, c), (left, a)):
            b.position_at_end(block)
            b.store(b.load(b.gep(data, [b.load(src)])), b.gep(tmp, [b.load(k)]))
            b.store(b.add(b.load(src), I64(1)), src)
            b.branch(after)
        b.position_at_end(after)
        b.store(b.add(b.load(k), I64(1)), k)

    def run():
        b.store(I64(0), i)

        def run_pair():
            b.store(b.load(i), lo)
            b.store(least(b.add(b.load(i), b.load(width)), n), mid)
            b.store(least(b.add(b.load(i), b.mul(b.load(width), I64(2))), n), hi)
            b.store(b.load(lo), a)
            b.store(b.load(mid), c)
            b.store(b.load(lo), k)
            f.while_(lambda: b.icmp_signed("<", b.load(k), b.load(hi)), merge_step)
            b.store(b.add(b.load(i), b.mul(b.load(width), I64(2))), i)

        f.while_(lambda: b.icmp_signed("<", b.load(i), n), run_pair)
        b.call(memcpy, [b.bitcast(data, I8P), raw, b.mul(n, size)])
        b.store(b.mul(b.load(width), I64(2)), width)

    f.while_(lambda: b.icmp_signed("<", b.load(width), n), run)
    b.call(free, [raw])
    b.branch(done)
    b.position_at_end(done)
    b.ret_void()
    compile_fast(f.fn)
    return f.fn


@register
class Reverse(Builtin):
    names = ("reverse",)
    usage = "reverse(list)"
    summary = "reverses the order of the list's items in place"

    def check(self, an, node, arg_types):
        _require_list(an, node, arg_types[0])

    def emit(self, cg, node):
        header, list_t = cg.eval_expr(node.args[0])
        elem_t = list_t[1]

        def build():
            f = FnBuilder(cg, f"_list_reverse_{len(cg.__dict__.get('_collection_fns', {}))}", VOID,
                          [get_llvm_type(list_t)])
            fb = f.b
            h = f.args[0]
            data = fb.load(fb.gep(h, [I32(0), I32(0)]))
            count = fb.zext(fb.load(fb.gep(h, [I32(0), I32(1)])), I64)

            def body(i):
                j = fb.sub(fb.sub(count, I64(1)), i)
                pi, pj = fb.gep(data, [i]), fb.gep(data, [j])
                vi, vj = fb.load(pi), fb.load(pj)
                fb.store(vj, pi)
                fb.store(vi, pj)

            f.count_loop(fb.sdiv(count, I64(2)), body)
            fb.ret_void()
            return f.fn

        cg.builder.call(_shared(cg, ("reverse", list_t), build), [header])
        return None, "void"


# ------------------------------------------------------------------ القواميس

class _DictView(Builtin):
    min_args = max_args = 1
    pure = True
    takes_allocator = True
    returns = UNKNOWN
    field = 0           # 0 المفاتيح، 1 القيم

    def check(self, an, node, arg_types):
        if arg_types[0] != UNKNOWN and not _is_dict(arg_types[0]):
            an.raise_error(f"'{node.name}' works with maps but the type '{type_to_arabic(arg_types[0])}' was found",
                           node.args[0])

    def result_type(self, arg_types):
        t = arg_types[0]
        return ("list", t[1 + self.field]) if _is_dict(t) else UNKNOWN

    def emit(self, cg, node):
        header, dict_t = cg.eval_expr(node.args[0])
        elem_t = dict_t[1 + self.field]
        elem_ty = get_llvm_type(elem_t)

        def build():
            b = cg.builder
            fn = cg.current_func
            live = b.load(dict_impl._field(b, header, dict_impl.F_LIVE))
            out, _ = emit_new_list(cg, b, elem_ty, b.select(b.icmp_unsigned("==", live, I32(0)), I32(1), live))
            entries = b.load(dict_impl._field(b, header, dict_impl.F_VALS if self.field else dict_impl.F_KEYS))
            used = b.zext(dict_impl.used_count(b, header), I64)
            i_slot = cg.alloca(I64, name="dict_view_i")
            b.store(I64(0), i_slot)
            cond_bb, body_bb = fn.append_basic_block("dict_view_cond"), fn.append_basic_block("dict_view_body")
            step_bb, end_bb = fn.append_basic_block("dict_view_step"), fn.append_basic_block("dict_view_end")
            b.branch(cond_bb)
            b.position_at_end(cond_bb)
            b.cbranch(b.icmp_signed("<", b.load(i_slot), used), body_bb, end_bb)
            b.position_at_end(body_bb)
            i = b.load(i_slot)
            alive = dict_impl.entry_is_live(b, header, i)
            put_bb = fn.append_basic_block("dict_view_put")
            b.cbranch(alive, put_bb, step_bb)
            b.position_at_end(put_bb)
            value = b.load(b.gep(entries, [i]))
            if elem_t == "str" and self.field == 0:
                # المفتاح النصي يملكه القاموس (يُعاد عند حذفه): القائمة تأخذ نسخة من المخصص
                from .runtime_lib import _copy_bytes
                copied = _copy_bytes(cg, b, b.extract_value(value, 0), b.extract_value(value, 1))
                value = fresh_str(b, copied)
            emit_list_push(cg, b, fn, out, value, elem_ty)
            b.branch(step_bb)
            b.position_at_end(step_bb)
            b.store(b.add(b.load(i_slot), I64(1)), i_slot)
            b.branch(cond_bb)
            b.position_at_end(end_bb)
            return out, ("list", elem_t)

        return cg.with_string_allocator(node, build)


@register
class Keys(_DictView):
    names = ("keys",)
    usage = "keys(map[, allocator])"
    summary = "a new list of the map's keys in insertion order, from the allocator (if left out, the default); string keys are copies"
    returns_label = "list[the key type]"


@register
class Values(_DictView):
    names = ("values",)
    usage = "values(map[, allocator])"
    summary = "a new list of the map's values in insertion order, from the allocator (if left out, the default); the values themselves are not copied (a list in the map is that same list)"
    returns_label = "list[the value type]"
    field = 1


# مدمجات أُضيفت بعد 0.7.0: تعريف المستخدم باسمها يحذَّر منه تحذيراً استشارياً لا يصير خطأً مع --strict، كي لا ينكسر
# برنامج كان صحيحاً قبلها (برامج مرجعية تعرّف بحث وادرج ويحوي واعكس)
for _name in ("find", "contains", "trim", "starts_with", "ends_with", "insert", "sort", "reverse", "keys", "values",
              "c_str", "from_c_str", "sort_by"):
    type(BUILTINS[_name]).shadow_advisory = True


# ------------------------------------------------------------------ النص بالبايت (0.14.0، design-0.11 القسم 4)
# المواضع بالحرف للنص قيمةً (طول، جزء، بحث، ن[ف])، وبالبايت للنص بيانات (الملفات الثنائية والشبكة وC).

def _req_text_arg(an, node, position, t):
    from .builtin_funcs import _require
    _require(an, node, position, t, "str", "a str")


def _req_int_arg(an, node, position, t):
    from .builtin_funcs import _require
    _require(an, node, position, t, "int", "an integer")


def _utf8_boundary_check(cg, data, size, pos, node):
    """الموضع بالبايت على حدّ حرف UTF-8 (لا بايت تتمة 10xxxxxx)، وإلا خطأ تشغيل."""
    b = cg.builder
    inside = b.and_(b.icmp_signed(">", pos, I64(0)), b.icmp_signed("<", pos, size))
    safe = b.select(inside, pos, I64(0))
    byte = b.load(b.gep(data, [safe]))
    continuation = b.icmp_unsigned("==", b.and_(byte, ir.IntType(8)(0xC0)), ir.IntType(8)(0x80))
    cg.emit_runtime_error_if(b.and_(inside, continuation), node,
                             "the position %lld is in the middle of a character: cutting by byte happens on a UTF-8 character boundary", [pos])


@register
class ByteLength(Builtin):
    names = ("byte_len",)
    usage = "byte_len(text)"
    summary = "how many bytes the text holds in UTF-8 (not how many characters, as len gives), at no cost"
    min_args = max_args = 1
    returns = "int"
    pure = True

    def check(self, an, node, arg_types):
        _req_text_arg(an, node, 1, arg_types[0])

    def emit(self, cg, node):
        _, _data, size = _text(cg, node.args[0])
        return size, "int"


@register
class ByteAt(Builtin):
    names = ("byte_at",)
    usage = "byte_at(text, index)"
    summary = "the byte at that index (from 0) in the text, as a number from 0 to 255; outside the text is a runtime error"
    min_args = max_args = 2
    returns = "int"
    pure = True

    def check(self, an, node, arg_types):
        _req_text_arg(an, node, 1, arg_types[0])
        _req_int_arg(an, node, 2, arg_types[1])

    def emit(self, cg, node):
        _, data, size = _text(cg, node.args[0])
        pos, _ = cg.eval_expr(node.args[1])
        b = cg.builder
        outside = b.or_(b.icmp_signed("<", pos, I64(0)), b.icmp_signed(">=", pos, size))
        cg.emit_runtime_error_if(outside, node.args[1], "the index %lld is out of bounds (the size is %lld)", [pos, size])
        b = cg.builder
        return b.zext(b.load(b.gep(data, [pos])), I64), "int"


@register
class ByteSlice(Builtin):
    names = ("byte_slice",)
    usage = "byte_slice(text, start, end)   or   byte_slice(text, start)"
    summary = "a part of the text by byte positions, a view with no allocation like sub; both ends must fall on a UTF-8 character boundary or it is a runtime error, so the text stays valid. What falls outside the text is clipped to its ends"
    min_args = 2
    max_args = 3
    returns = "str"
    pure = True

    def check(self, an, node, arg_types):
        _req_text_arg(an, node, 1, arg_types[0])
        for position, t in enumerate(arg_types[1:], 2):
            _req_int_arg(an, node, position, t)

    def emit(self, cg, node):
        value, data, size = _text(cg, node.args[0])
        start, _ = cg.eval_expr(node.args[1])
        end = cg.eval_expr(node.args[2])[0] if len(node.args) == 3 else size
        b = cg.builder

        def clamp(v):
            v = b.select(b.icmp_signed("<", v, I64(0)), I64(0), v)
            return b.select(b.icmp_signed(">", v, size), size, v)
        lo, hi = clamp(start), clamp(end)
        hi = b.select(b.icmp_signed("<", hi, lo), lo, hi)
        _utf8_boundary_check(cg, data, size, lo, node.args[1])
        _utf8_boundary_check(cg, data, size, hi, node.args[2] if len(node.args) == 3 else node)
        b = cg.builder
        view = b.insert_value(value, b.gep(data, [lo]), 0)
        return b.insert_value(view, b.sub(hi, lo), 1), "str"


@register
class ByteFind(Builtin):
    names = ("find_byte",)
    usage = "find_byte(text, part)   or   find_byte(text, part, from)"
    summary = "the index of the part's first occurrence in the text in bytes (from the index `from` if passed), or nil when it is not there"
    min_args = 2
    max_args = 3
    returns = ("opt", "int")
    returns_label = "i64?"
    pure = True

    def check(self, an, node, arg_types):
        _req_text_arg(an, node, 1, arg_types[0])
        _req_text_arg(an, node, 2, arg_types[1])
        if len(arg_types) == 3:
            _req_int_arg(an, node, 3, arg_types[2])

    def emit(self, cg, node):
        _, hay, hay_len = _text(cg, node.args[0])
        _, needle, needle_len = _text(cg, node.args[1])
        b = cg.builder
        start = cg.eval_expr(node.args[2])[0] if len(node.args) == 3 else I64(0)
        b = cg.builder
        start = b.select(b.icmp_signed("<", start, I64(0)), I64(0), start)
        start = b.select(b.icmp_signed(">", start, hay_len), hay_len, start)
        offset = _text_offset(cg, b.gep(hay, [start]), b.sub(hay_len, start), needle, needle_len)
        b = cg.builder
        result_t = ("opt", "int")
        found = cg.opt_wrap(b.add(offset, start), result_t)
        return b.select(b.icmp_signed("<", offset, I64(0)), cg.opt_none(result_t), found), result_t


@register
class TextBytes(Builtin):
    names = ("bytes",)
    usage = "bytes(text[, allocator])"
    summary = "a copy of the text's bytes as a slice[byte] (for binary writing, the network and C); it is freed with free(s[, allocator])"
    min_args = 1
    max_args = 2
    returns = ("slice", "u8")
    returns_label = "slice[byte]"
    takes_allocator = True

    def check(self, an, node, arg_types):
        _req_text_arg(an, node, 1, arg_types[0])

    def emit(self, cg, node):
        from .lowlevel import allocate_block, new_slice
        _, data, size = _text(cg, node.args[0])
        block, owner, count = allocate_block(cg, node, "u8", False, count=size, allocator_arg=1)
        b = cg.builder
        b.call(cg.extern("memcpy", ir.FunctionType(I8P, [I8P, I8P, I64])), [block, data, size])
        return new_slice(cg, ("slice", "u8"), block, count, owner), ("slice", "u8")


@register
class TextFromBytes(Builtin):
    names = ("str_from_bytes",)
    usage = "str_from_bytes(slice[, allocator])"
    summary = "an independent str from the bytes of a slice[byte] after a UTF-8 check; NotText when they are not UTF-8 or hold a zero byte. The caller owns it and frees it with free"
    min_args = 1
    max_args = 2
    returns = ("fallible", "str")
    returns_label = "!str"
    takes_allocator = True

    def check(self, an, node, arg_types):
        if arg_types[0] not in (("slice", "u8"), UNKNOWN):
            an.raise_error(f"'str_from_bytes' takes a slice[byte], not '{type_to_arabic(arg_types[0])}'", node.args[0])

    def emit(self, cg, node):
        from .std_intrinsics import check_text_fn
        from .lang_types import error_code
        value, _ = cg.eval_expr(node.args[0])
        b = cg.builder
        if isinstance(value.type, ir.PointerType):
            value = b.load(value)               # الشريحة قيمة مركّبة: مؤشر إلى موضعها
        data = b.bitcast(b.extract_value(value, 0), I8P)
        size = b.extract_value(value, 1)
        bad = b.icmp_signed("!=", b.call(check_text_fn(cg), [data, size]), I64(0))
        result_t = ("fallible", "str")
        slot = cg.alloca(get_llvm_type(result_t), name="text_from_bytes")
        b.store(ir.Constant(get_llvm_type(result_t), None), slot)
        bad_bb = cg.current_func.append_basic_block("not_text")
        ok_bb = cg.current_func.append_basic_block("is_text")
        done_bb = cg.current_func.append_basic_block("text_done")
        b.cbranch(bad, bad_bb, ok_bb)
        b.position_at_end(bad_bb)
        failed = b.insert_value(ir.Constant(get_llvm_type(result_t), None), I32(error_code("NotText")), 0)
        b.store(failed, slot)
        b.branch(done_bb)
        b.position_at_end(ok_bb)

        def build_copy():
            text = cg.alloc_call(cg.builder, cg.runtime("str_alloc"), [size])
            cg.builder.call(cg.extern("memcpy", ir.FunctionType(I8P, [I8P, I8P, I64])), [text, data, size])
            return cg.fresh_str(text)
        text_value = cg.with_string_allocator(node, build_copy)
        b = cg.builder
        b.store(b.insert_value(ir.Constant(get_llvm_type(result_t), None), text_value, 1), slot)
        b.branch(done_bb)
        b.position_at_end(done_bb)
        return b.load(slot), result_t
