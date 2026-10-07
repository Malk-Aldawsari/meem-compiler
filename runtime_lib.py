# my_compiler/runtime_lib.py
"""
دوال وقت التشغيل المساعدة (نصوص ونسخ حاويات)، مولَّدة كـ LLVM IR عند أول حاجة إليها.

تُطلب من مولّد الكود بالاسم:  cg.runtime("str_slice")  ونسخ الحاويات بـ  cg.copy_fn(النوع).
النصوص UTF-8 منتهية بصفر؛ الفهارس والأطوال في واجهة اللغة بعدد الأحرف لا البايتات،
لذلك تمرّ دوال الفهرسة والقص عبر _utf8_offset لتحويل فهرس الحرف إلى إزاحة بايتات.
"""

from llvmlite import ir

from .values import get_llvm_type

I1 = ir.IntType(1)
I8 = ir.IntType(8)
I32 = ir.IntType(32)
I64 = ir.IntType(64)
I8P = I8.as_pointer()
VOID = ir.VoidType()


class FnBuilder:
    """أدوات صغيرة لكتابة دالة IR ذات حلقات وشروط دون إدارة الكتل يدوياً."""

    def __init__(self, cg, name, ret_ty, arg_tys):
        self.cg = cg
        self.fn = ir.Function(cg.module, ir.FunctionType(ret_ty, arg_tys), name=name)
        self.fn.linkage = "internal"
        self.b = ir.IRBuilder(self.fn.append_basic_block("entry"))
        self.args = self.fn.args

    def var(self, ty, init):
        """متغير محلي (يُنشأ خارج الحلقات فقط كي لا ينمو المكدس)."""
        slot = self.b.alloca(ty)
        self.b.store(init, slot)
        return slot

    def while_(self, cond_fn, body_fn):
        b = self.b
        cond_bb = self.fn.append_basic_block("cond")
        body_bb = self.fn.append_basic_block("body")
        end_bb = self.fn.append_basic_block("end")
        b.branch(cond_bb)
        b.position_at_end(cond_bb)
        b.cbranch(cond_fn(), body_bb, end_bb)
        b.position_at_end(body_bb)
        body_fn()
        if not b.block.is_terminated:
            b.branch(cond_bb)
        b.position_at_end(end_bb)

    def if_(self, cond, then_fn):
        b = self.b
        then_bb = self.fn.append_basic_block("then")
        end_bb = self.fn.append_basic_block("endif")
        b.cbranch(cond, then_bb, end_bb)
        b.position_at_end(then_bb)
        then_fn()
        if not b.block.is_terminated:
            b.branch(end_bb)
        b.position_at_end(end_bb)

    def count_loop(self, count, body_fn):
        """ينفّذ body_fn(i) لكل i من 0 إلى count - 1 (i64)."""
        b = self.b
        i_slot = self.var(I64, I64(0))

        def body():
            i = b.load(i_slot)
            body_fn(i)
            b.store(b.add(i, I64(1)), i_slot)

        self.while_(lambda: b.icmp_signed("<", b.load(i_slot), count), body)


def _c(cg, name):
    """دوال C القياسية المستخدمة هنا."""
    types = {
        "strlen": ir.FunctionType(I64, [I8P]),
        "strstr": ir.FunctionType(I8P, [I8P, I8P]),
        "strcpy": ir.FunctionType(I8P, [I8P, I8P]),
        "memcpy": ir.FunctionType(I8P, [I8P, I8P, I64]),
    }
    return cg.extern(name, types[name])


def _ptr_diff(b, hi, lo):
    return b.sub(b.ptrtoint(hi, I64), b.ptrtoint(lo, I64))


def _copy_bytes(cg, b, src, n):
    """نص جديد على الكومة من n بايت تبدأ عند src."""
    buf = b.call(cg.malloc_fn, [b.add(n, I64(1))])
    b.call(_c(cg, "memcpy"), [buf, src, n])
    b.store(I8(0), b.gep(buf, [n]))
    return buf


# ===================================================================
#  القوائم
# ===================================================================

def emit_new_list(cg, b, elem_llvm_ty, capacity):
    """ينشئ رأس قائمة فارغة على الكومة بسعة معيّنة (i32) ويرجع (الرأس، مؤشر البيانات)."""
    header_ty = ir.LiteralStructType([elem_llvm_ty.as_pointer(), I32, I32])
    header = b.bitcast(b.call(cg.malloc_fn, [cg.sizeof(b, header_ty)]), header_ty.as_pointer())
    raw = b.call(cg.malloc_fn, [b.mul(cg.sizeof(b, elem_llvm_ty), b.zext(capacity, I64))])
    data = b.bitcast(raw, elem_llvm_ty.as_pointer())
    b.store(data, b.gep(header, [I32(0), I32(0)]))
    b.store(I32(0), b.gep(header, [I32(0), I32(1)]))
    b.store(capacity, b.gep(header, [I32(0), I32(2)]))
    return header, data


def emit_list_push(cg, b, fn, header, value, elem_llvm_ty):
    """يلحق قيمة (جاهزة للتخزين) بنهاية القائمة، مع مضاعفة السعة عند الامتلاء."""
    p_data = b.gep(header, [I32(0), I32(0)])
    p_count = b.gep(header, [I32(0), I32(1)])
    p_cap = b.gep(header, [I32(0), I32(2)])
    count = b.load(p_count)
    cap = b.load(p_cap)

    grow_bb = fn.append_basic_block("list_grow")
    put_bb = fn.append_basic_block("list_put")
    b.cbranch(b.icmp_unsigned(">=", count, cap), grow_bb, put_bb)

    b.position_at_end(grow_bb)
    # سعة صفرية ممكنة لقائمة لم تُهيَّأ؛ نضمن سعة موجبة دائماً
    new_cap = b.select(b.icmp_unsigned("==", cap, I32(0)), I32(4), b.mul(cap, I32(2)))
    new_bytes = b.mul(b.zext(new_cap, I64), cg.sizeof(b, elem_llvm_ty))
    new_raw = b.call(cg.realloc_fn, [b.bitcast(b.load(p_data), I8P), new_bytes])
    b.store(b.bitcast(new_raw, elem_llvm_ty.as_pointer()), p_data)
    b.store(new_cap, p_cap)
    b.branch(put_bb)

    b.position_at_end(put_bb)
    b.store(value, b.gep(b.load(p_data), [count]))
    b.store(b.add(count, I32(1)), p_count)


def build_copy_fn(cg, t, name):
    """نسخة مستقلة من قائمة أو قاموس؛ القوائم والقواميس المتداخلة تُنسخ هي أيضاً."""
    llvm_ty = get_llvm_type(t)
    f = FnBuilder(cg, name, llvm_ty, [llvm_ty])
    b = f.b
    src = f.args[0]

    def is_container(x):
        return isinstance(x, tuple) and x[0] in ("list", "dict")

    def copied(val, vt):
        return b.call(cg.copy_fn(vt), [val]) if is_container(vt) else val

    if t[0] == "list":
        elem_t = t[1]
        elem_ty = get_llvm_type(elem_t)
        count = b.load(b.gep(src, [I32(0), I32(1)]))
        cap = b.select(b.icmp_unsigned("<", count, I32(4)), I32(4), count)
        header, data = emit_new_list(cg, b, elem_ty, cap)
        b.store(count, b.gep(header, [I32(0), I32(1)]))
        src_data = b.load(b.gep(src, [I32(0), I32(0)]))
        count64 = b.zext(count, I64)
        if is_container(elem_t):
            f.count_loop(count64, lambda i: b.store(
                copied(b.load(b.gep(src_data, [i])), elem_t), b.gep(data, [i])))
        else:
            b.call(_c(cg, "memcpy"), [b.bitcast(data, I8P), b.bitcast(src_data, I8P),
                                      b.mul(count64, cg.sizeof(b, elem_ty))])
        b.ret(header)
    else:
        _, key_t, val_t = t
        rt = cg.dict_runtime(key_t, val_t)
        new_dict = b.call(rt["new"], [])
        keys = b.load(b.gep(src, [I32(0), I32(0)]))
        vals = b.load(b.gep(src, [I32(0), I32(1)]))
        count64 = b.zext(b.load(b.gep(src, [I32(0), I32(2)])), I64)
        f.count_loop(count64, lambda i: b.call(rt["set"], [
            new_dict, b.load(b.gep(keys, [i])), copied(b.load(b.gep(vals, [i])), val_t)]))
        b.ret(new_dict)
    return f.fn


# ===================================================================
#  النصوص
# ===================================================================

def _build_utf8_offset(cg):
    """إزاحة البايت لبداية الحرف رقم n (أو طول النص بالبايتات إن كان n خارج النص)."""
    f = FnBuilder(cg, "_utf8_offset", I64, [I8P, I64])
    b = f.b
    s, n = f.args
    i_slot = f.var(I64, I64(0))
    c_slot = f.var(I64, I64(0))

    def byte_at_i():
        return b.load(b.gep(s, [b.load(i_slot)]))

    def body():
        is_start = b.icmp_unsigned("!=", b.and_(byte_at_i(), I8(0xC0)), I8(0x80))

        def on_char_start():
            f.if_(b.icmp_signed("==", b.load(c_slot), n), lambda: b.ret(b.load(i_slot)))
            b.store(b.add(b.load(c_slot), I64(1)), c_slot)

        f.if_(is_start, on_char_start)
        b.store(b.add(b.load(i_slot), I64(1)), i_slot)

    f.while_(lambda: b.icmp_unsigned("!=", byte_at_i(), I8(0)), body)
    b.ret(b.load(i_slot))
    return f.fn


def _build_utf8_decode(cg):
    """نقطة الترميز (Unicode) للحرف الذي يبدأ عند المؤشر."""
    f = FnBuilder(cg, "_utf8_decode", I32, [I8P])
    b = f.b
    p = f.args[0]

    def byte(k):
        return b.zext(b.load(b.gep(p, [I64(k)])), I32)

    def cont(k, shift):
        return b.shl(b.and_(byte(k), I32(0x3F)), I32(shift))

    b0 = byte(0)
    f.if_(b.icmp_unsigned("<", b0, I32(0x80)), lambda: b.ret(b0))
    f.if_(b.icmp_unsigned("<", b0, I32(0xE0)), lambda: b.ret(
        b.or_(b.shl(b.and_(b0, I32(0x1F)), I32(6)), cont(1, 0))))
    f.if_(b.icmp_unsigned("<", b0, I32(0xF0)), lambda: b.ret(
        b.or_(b.or_(b.shl(b.and_(b0, I32(0x0F)), I32(12)), cont(1, 6)), cont(2, 0))))
    b.ret(b.or_(b.or_(b.or_(b.shl(b.and_(b0, I32(0x07)), I32(18)), cont(1, 12)), cont(2, 6)), cont(3, 0)))
    return f.fn


def _build_str_char_at(cg):
    """الحرف رقم idx (الفهرس مفحوص الحدود قبل الاستدعاء)."""
    f = FnBuilder(cg, "_str_char_at", I32, [I8P, I64])
    b = f.b
    s, idx = f.args
    offset = b.call(cg.runtime("utf8_offset"), [s, idx])
    b.ret(b.call(cg.runtime("utf8_decode"), [b.gep(s, [offset])]))
    return f.fn


def _build_str_slice(cg):
    """الأحرف من start إلى ما قبل end؛ الحدود الخارجة عن النص تُقصّ إلى أطرافه."""
    f = FnBuilder(cg, "_str_slice", I8P, [I8P, I64, I64])
    b = f.b
    s, start, end = f.args
    start = b.select(b.icmp_signed("<", start, I64(0)), I64(0), start)
    end = b.select(b.icmp_signed("<", end, I64(0)), I64(0), end)
    offset_fn = cg.runtime("utf8_offset")
    lo = b.call(offset_fn, [s, start])
    hi = b.call(offset_fn, [s, end])
    hi = b.select(b.icmp_signed("<", hi, lo), lo, hi)
    b.ret(_copy_bytes(cg, b, b.gep(s, [lo]), b.sub(hi, lo)))
    return f.fn


def _build_str_replace(cg):
    """يستبدل كل ظهور لـ old بـ new (old غير فارغ: مفحوص قبل الاستدعاء)."""
    f = FnBuilder(cg, "_str_replace", I8P, [I8P, I8P, I8P])
    b = f.b
    s, old, new = f.args
    strlen, strstr, memcpy = _c(cg, "strlen"), _c(cg, "strstr"), _c(cg, "memcpy")
    old_len = b.call(strlen, [old])
    new_len = b.call(strlen, [new])
    count = f.var(I64, I64(0))
    pos = f.var(I8P, s)
    hit = f.var(I8P, ir.Constant(I8P, None))

    def find_next():
        found = b.call(strstr, [b.load(pos), old])
        b.store(found, hit)
        return b.icmp_unsigned("!=", found, ir.Constant(I8P, None))

    def count_body():
        b.store(b.add(b.load(count), I64(1)), count)
        b.store(b.gep(b.load(hit), [old_len]), pos)

    f.while_(find_next, count_body)

    n = b.load(count)
    total = b.sub(b.add(b.call(strlen, [s]), b.mul(n, new_len)), b.mul(n, old_len))
    buf = b.call(cg.malloc_fn, [b.add(total, I64(1))])
    out = f.var(I8P, buf)
    b.store(s, pos)

    def copy_body():
        segment = _ptr_diff(b, b.load(hit), b.load(pos))
        b.call(memcpy, [b.load(out), b.load(pos), segment])
        b.store(b.gep(b.load(out), [segment]), out)
        b.call(memcpy, [b.load(out), new, new_len])
        b.store(b.gep(b.load(out), [new_len]), out)
        b.store(b.gep(b.load(hit), [old_len]), pos)

    f.while_(find_next, copy_body)
    b.call(_c(cg, "strcpy"), [b.load(out), b.load(pos)])
    b.ret(buf)
    return f.fn


def _build_str_split(cg):
    """يقسّم النص عند كل ظهور للفاصل إلى قائمة نصوص (الفاصل غير فارغ: مفحوص قبل الاستدعاء)."""
    list_ty = get_llvm_type(("list", "str"))
    f = FnBuilder(cg, "_str_split", list_ty, [I8P, I8P])
    b = f.b
    s, sep = f.args
    strstr = _c(cg, "strstr")
    sep_len = b.call(_c(cg, "strlen"), [sep])
    result, _ = emit_new_list(cg, b, I8P, I32(4))
    pos = f.var(I8P, s)
    hit = f.var(I8P, ir.Constant(I8P, None))

    def find_next():
        found = b.call(strstr, [b.load(pos), sep])
        b.store(found, hit)
        return b.icmp_unsigned("!=", found, ir.Constant(I8P, None))

    def body():
        piece = _copy_bytes(cg, b, b.load(pos), _ptr_diff(b, b.load(hit), b.load(pos)))
        emit_list_push(cg, b, f.fn, result, piece, I8P)
        b.store(b.gep(b.load(hit), [sep_len]), pos)

    f.while_(find_next, body)
    emit_list_push(cg, b, f.fn, result, b.call(cg.strdup_fn, [b.load(pos)]), I8P)
    b.ret(result)
    return f.fn


def _build_str_join(cg):
    """يدمج عناصر قائمة نصوص في نص واحد يفصل بينها الفاصل."""
    list_ty = get_llvm_type(("list", "str"))
    f = FnBuilder(cg, "_str_join", I8P, [list_ty, I8P])
    b = f.b
    lst, sep = f.args
    strlen, memcpy = _c(cg, "strlen"), _c(cg, "memcpy")
    data = b.load(b.gep(lst, [I32(0), I32(0)]))
    count = b.zext(b.load(b.gep(lst, [I32(0), I32(1)])), I64)
    sep_len = b.call(strlen, [sep])

    total = f.var(I64, I64(0))
    f.count_loop(count, lambda i: b.store(
        b.add(b.load(total), b.call(strlen, [b.load(b.gep(data, [i]))])), total))
    gaps = b.select(b.icmp_signed(">", count, I64(0)), b.sub(count, I64(1)), I64(0))
    buf = b.call(cg.malloc_fn, [b.add(b.add(b.load(total), b.mul(gaps, sep_len)), I64(1))])
    out = f.var(I8P, buf)

    def append(src, n):
        b.call(memcpy, [b.load(out), src, n])
        b.store(b.gep(b.load(out), [n]), out)

    def body(i):
        f.if_(b.icmp_signed(">", i, I64(0)), lambda: append(sep, sep_len))
        item = b.load(b.gep(data, [i]))
        append(item, b.call(strlen, [item]))

    f.count_loop(count, body)
    b.store(I8(0), b.load(out))
    b.ret(buf)
    return f.fn


def _build_case_fn(name, first, last, delta):
    def build(cg):
        """نسخة من النص بتحويل الحروف اللاتينية (ASCII) فقط؛ بقية الأحرف كما هي."""
        f = FnBuilder(cg, name, I8P, [I8P])
        b = f.b
        buf = b.call(cg.strdup_fn, [f.args[0]])
        i_slot = f.var(I64, I64(0))

        def cell():
            return b.gep(buf, [b.load(i_slot)])

        def body():
            ch = b.load(cell())
            in_range = b.and_(b.icmp_unsigned(">=", ch, I8(ord(first))),
                              b.icmp_unsigned("<=", ch, I8(ord(last))))
            b.store(b.select(in_range, b.add(ch, I8(delta)), ch), cell())
            b.store(b.add(b.load(i_slot), I64(1)), i_slot)

        f.while_(lambda: b.icmp_unsigned("!=", b.load(cell()), I8(0)), body)
        b.ret(buf)
        return f.fn
    return build


RUNTIME_BUILDERS = {
    "utf8_offset": _build_utf8_offset,
    "utf8_decode": _build_utf8_decode,
    "str_char_at": _build_str_char_at,
    "str_slice": _build_str_slice,
    "str_replace": _build_str_replace,
    "str_split": _build_str_split,
    "str_join": _build_str_join,
    "str_upper": _build_case_fn("_str_upper", "a", "z", -32),
    "str_lower": _build_case_fn("_str_lower", "A", "Z", 32),
}
