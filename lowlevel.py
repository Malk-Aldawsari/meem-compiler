# my_compiler/lowlevel.py
"""
مدمجات الطبقة المنخفضة (docs/low-level.md): ذاكرة خام يحجزها البرنامج ويحررها بيده، داخل منطقة «خطر».

    احجز(نوع, عدد[, م])     كتلة من «عدد» عنصراً متجاوراً مصفَّراً: شريحة[نوع] بفحص حدود، من المخصص م (المتروك
                            الافتراضي). تُحرَّر بـ حرر(ش[, م]). حاول_احجز مثلها ترجع شريحة فارغة (لاشيء) عند الفشل.
    احجز_خام(نوع, عدد[, م]) الكتلة نفسها مؤشراً مؤشر[نوع]، فهرسته بلا فحص. (في خطر)
    م[ف]                    العنصر رقم ف من الكتلة، بلا فحص حدود في الوضع العادي. (في خطر؛ في المحلل والمولّد)
    شريحة(م, طول)           شريحة[نوع]: مؤشر وطول، بالقيمة، لا تملك. فهرستها بفحص حدود في أي مكان. (في خطر)
    شريحة_خام(خ, نوع, طول)  شريحة فوق ذاكرة جاءت من C (مؤشر_خام). (في خطر)
    قطعة(ش, من, الى)        جزء من شريحة (من «من» إلى ما قبل «الى»)، بفحص.
    حوّل(قيمة, نوع)          إعادة تفسير: مؤشر[ا] إلى مؤشر[ب]، مؤشر[ن] إلى مؤشر_خام، شريحة[ا] إلى شريحة[ب]. (في خطر)
    حجم_النوع(نوع)          عدد بايتات عنصر من النوع في الكتلة (ثابت عند الترجمة).

القيم المُدارة (نص، قائمة، قاموس) ممنوعة في الذاكرة الخام: خطأ ترجمة. وضع الكشف (--debug-mem) يسجّل حجم كل
كتلة في رأسها: فهرس خارجها، أو استعمالها (أو شريحة منها) بعد تحريرها، خطأ تشغيل.
"""

from llvmlite import ir

from .builtin_funcs import Builtin, register
from . import lang_types
from .lang_types import UNKNOWN, type_to_arabic, is_pointer, is_slice, C_STRING
from .values import STR_TYPE
from .values import get_llvm_type
from .allocators import is_default_allocator, require_allocator, STATE, KIND_FIXED

I1 = ir.IntType(1)
I8 = ir.IntType(8)
I32 = ir.IntType(32)
I64 = ir.IntType(64)
I8P = I8.as_pointer()
MAX_BLOCK_BYTES = 1 << 46          # حدّ معقول يمنع تجاوز الضرب في حساب حجم الكتلة


def typed(arg_type):
    """النوع المكتوب في وسيط نوع (المحلل يمرّره ("type", النوع))."""
    return arg_type[1]


def new_slice(cg, slice_type, data, length, owner):
    """شريحة جديدة في موضع مؤقت (القيم المركّبة تُمثَّل بمؤشر إلى موضعها)."""
    b = cg.builder
    slot = cg.alloca(get_llvm_type(slice_type), name="slice")
    b.store(data, b.gep(slot, [I32(0), I32(0)]))
    b.store(length, b.gep(slot, [I32(0), I32(1)]))
    b.store(owner, b.gep(slot, [I32(0), I32(2)]))
    return slot


def allocate_block(cg, node, elem_t, attempt, count=None, allocator_arg=2):
    """
    كتلة من عناصر مصفَّرة لـ احجز وأخواتها: (مؤشر أولها، مالكها i8*، عددها). من المخصص إن مُرّر وإلا من الافتراضي.
    attempt: لاشيء (مؤشر فارغ) عند الفشل بدل خطأ التشغيل. المالك ما يُحرَّر به: بداية الكتلة كما رجعت من الحجز.
    count: العدد محسوباً (وإلا الوسيط الثاني)، و allocator_arg: موضع وسيط المخصص إن وُجد.
    """
    elem_ty = get_llvm_type(elem_t)
    if count is None:
        count, _ = cg.eval_expr(node.args[1])
    explicit = len(node.args) > allocator_arg and not is_default_allocator(node.args[allocator_arg])
    allocator = cg.eval_expr(node.args[allocator_arg])[0] if explicit else None
    b = cg.builder
    size = cg.sizeof(b, elem_ty)
    limit = b.sdiv(I64(MAX_BLOCK_BYTES), size)
    too_big = b.icmp_signed(">", count, limit)
    if not attempt:
        bad = b.or_(b.icmp_signed("<", count, I64(0)), too_big)
        cg.emit_runtime_error_if(bad, node, "the block's item count %lld is invalid (negative, or larger than possible)", [count])
        return _allocate(cg, node, elem_t, elem_ty, attempt, count, size, explicit, allocator)
    # حاول_احجز: السالب خطأ برمجة، وما لا يتسع أبداً (أكبر من الحد) خطأ.لا_ذاكرة كالحجم الذي لا يتسع الآن (6.5)
    cg.emit_runtime_error_if(b.icmp_signed("<", count, I64(0)), node,
                             "the block's item count %lld is invalid (negative, or larger than possible)", [count])
    b = cg.builder
    big_bb = cg.current_func.append_basic_block("reserve_too_big")
    go_bb = cg.current_func.append_basic_block("reserve_try")
    join_bb = cg.current_func.append_basic_block("reserve_join")
    b.cbranch(too_big, big_bb, go_bb)
    b.position_at_end(big_bb)
    b.branch(join_bb)
    b.position_at_end(go_bb)
    block, owner, _ = _allocate(cg, node, elem_t, elem_ty, attempt, count, size, explicit, allocator)
    b = cg.builder
    here = b.block
    b.branch(join_bb)
    b.position_at_end(join_bb)
    block_phi = b.phi(elem_ty.as_pointer())
    block_phi.add_incoming(ir.Constant(elem_ty.as_pointer(), None), big_bb)
    block_phi.add_incoming(block, here)
    owner_phi = b.phi(I8P)
    owner_phi.add_incoming(ir.Constant(I8P, None), big_bb)
    owner_phi.add_incoming(owner, here)
    return block_phi, owner_phi, count


def _allocate(cg, node, elem_t, elem_ty, attempt, count, size, explicit, allocator):
    """الحجز نفسه بعد فحص العدد: (مؤشر أولها، مالكها، عددها)؛ attempt: لاشيء عند الفشل."""
    b = cg.builder
    total = b.mul(count, size)
    null = ir.Constant(I8P, None)
    if explicit:
        runtime = cg.allocators()
        runtime.require_live(allocator, node, "an allocation")
        b = cg.builder
        raw = b.call(runtime.function("alloc"), [allocator, total, *cg.site(node)])
        if not attempt:
            cg.emit_runtime_error_if(b.icmp_unsigned("==", raw, null), node,
                                     "out of memory: could not allocate a block of %lld items", [count])
        b = cg.builder
        owner = raw
        if cg.debug_mem:
            # كتل المخزن الثابت بلا رأس كشف: شريحتها بلا مالك يُفحص (allocators.AllocatorRuntime._tracked)
            kind = b.load(b.gep(b.bitcast(allocator, STATE.as_pointer()), [I32(0), I32(0)]))
            owner = b.select(b.icmp_unsigned("==", kind, I64(KIND_FIXED)), null, raw)
        return b.bitcast(raw, elem_ty.as_pointer(), name="block"), owner, count
    calloc = cg.extern("calloc", ir.FunctionType(I8P, [I64, I64]))
    if cg.debug_mem:
        raw = b.call(calloc, [b.add(total, I64(cg.MEM_HEADER_BYTES)), I64(1)])
    else:
        # عنصر واحد على الأقل: كتلة بلا عناصر لها عنوان يُحرَّر كغيرها
        raw = b.call(calloc, [b.select(b.icmp_signed("==", total, I64(0)), I64(1), total), I64(1)])
    failed = b.icmp_unsigned("==", raw, null)
    if attempt:
        fail_bb = cg.current_func.append_basic_block("reserve_fail")
        ok_bb = cg.current_func.append_basic_block("reserve_ok")
        done_bb = cg.current_func.append_basic_block("reserve_done")
        b.cbranch(failed, fail_bb, ok_bb)
        b.position_at_end(fail_bb)
        b.branch(done_bb)
        b.position_at_end(ok_bb)
    else:
        cg.emit_runtime_error_if(failed, node, "out of memory: could not allocate a block of %lld items", [count])
    b = cg.builder
    if cg.debug_mem:
        raw = cg.mem_register(raw, total, node, ("ptr", elem_t), elem_ty)
    if attempt:
        here = b.block
        b.branch(done_bb)
        b.position_at_end(done_bb)
        phi = b.phi(I8P)
        phi.add_incoming(null, fail_bb)
        phi.add_incoming(raw, here)
        raw = phi
    return b.bitcast(raw, elem_ty.as_pointer(), name="block"), raw, count


class _ReserveBase(Builtin):
    min_args = 2
    max_args = 3
    returns = UNKNOWN
    type_args = (0,)
    attempt = False         # حاول_احجز: شريحة فارغة (لاشيء) عند الفشل بدل خطأ التشغيل
    raw = False             # احجز_خام: مؤشر داخل خطر بدل الشريحة

    def check(self, an, node, arg_types):
        if self.raw:
            an.require_unsafe(f"'{node.name}'", node, length=len(node.name))
        an.require_raw_element(typed(arg_types[0]), node.args[0], "the block's items")
        if not an.accepts_number(node.args[1], arg_types[1], "int"):
            an.raise_error(f"the item count in '{node.name}' is an integer, not '{type_to_arabic(arg_types[1])}'", node.args[1])
        if len(arg_types) == 3:
            require_allocator(an, arg_types[2], node.args[2], f"the third argument to '{node.name}'")

    def result_type(self, arg_types):
        t = ("ptr" if self.raw else "slice", typed(arg_types[0]))
        return ("fallible", t) if self.attempt else t

    def emit(self, cg, node):
        elem_t = node.args[0].sem_type_arg
        block, owner, count = allocate_block(cg, node, elem_t, self.attempt)
        if self.raw:
            return block, ("ptr", elem_t)
        b = cg.builder
        if self.attempt:
            # !شريحة: خطأ.لا_ذاكرة إن تعذّر الحجز (docs/errors-design.md، القسم 5)
            from .lang_types import error_code
            failed = b.icmp_unsigned("==", owner, ir.Constant(I8P, None))
            wanted = count
            count = b.select(failed, I64(0), count)
            piece = b.load(new_slice(cg, ("slice", elem_t), block, count, owner))
            result_t = ("fallible", ("slice", elem_t))
            from . import error_context
            context = error_context.runtime(cg)

            def fill(errval):
                # سياق الخطأ (0.11.0): عدد العناصر الذي تعذّر حجزه
                context.append_text(errval, "could not allocate ")
                context.append_value(errval, wanted, "int", node)
                context.append_text(errval, " items")

            code = context.on_failure(b.select(failed, I32(error_code("OutOfMemory")), I32(0)), fill)
            b = cg.builder
            result = b.insert_value(ir.Constant(get_llvm_type(result_t), None), code, 0)
            return b.insert_value(result, piece, 1), result_t
        return new_slice(cg, ("slice", elem_t), block, count, owner), ("slice", elem_t)


@register
class Reserve(_ReserveBase):
    names = ("alloc",)
    usage = "alloc(type, count[, allocator])"
    summary = "allocates a block of adjacent zeroed items and returns a slice over it (indexing it is bounds-checked); from the allocator if passed and otherwise from the default, and it is freed with free(slice[, allocator])"
    returns_label = "slice[type]"


@register
class TryReserve(_ReserveBase):
    error_set = ("OutOfMemory",)
    names = ("try_alloc",)
    usage = "try_alloc(type, count[, allocator])"
    summary = "like alloc, but it returns !slice: error.OutOfMemory when the allocation fails, instead of the runtime error"
    returns_label = "!slice[type]"
    attempt = True


@register
class RawReserve(_ReserveBase):
    names = ("alloc_raw",)
    usage = "alloc_raw(type, count[, allocator])"
    summary = "allocates a block and returns a pointer to its start, whose indexing is not bounds-checked (inside danger); it is freed with free(pointer[, allocator])"
    returns_label = "pointer[type]"
    raw = True


@register
class TypeSize(Builtin):
    names = ("size_of",)
    usage = "size_of(type)"
    summary = "how many bytes one item of this type takes in a block or a slice"
    returns = "int"
    pure = True
    type_args = (0,)

    def emit(self, cg, node):
        return cg.sizeof(cg.builder, get_llvm_type(node.args[0].sem_type_arg)), "int"


@register
class ToCString(Builtin):
    names = ("c_str",)
    usage = "c_str(text[, allocator])"
    summary = "a copy of the text ending in a zero for C functions (char *, the type c_str), allocated from the allocator if passed and otherwise from the default; it is freed with free(s[, allocator])"
    returns = C_STRING
    returns_label = "c_str"
    takes_allocator = True

    def check(self, an, node, arg_types):
        if arg_types[0] != "str":
            an.raise_error(f"'c_str' takes a str but '{type_to_arabic(arg_types[0])}' was found", node.args[0],
                           hint="c_str(s) copies the str's bytes and adds a zero at the end.")

    def emit(self, cg, node):
        text, _ = cg.eval_expr(node.args[0])
        b = cg.builder
        data, length = b.extract_value(text, 0), b.extract_value(text, 1)
        cg.emit_runtime_error_if(b.icmp_unsigned("==", data, ir.Constant(I8P, None)), node.args[0],
                                 "'c_str' on a str whose value is nil (was it freed with free?)")
        b = cg.builder
        allocator_arg = 1 if getattr(node, "sem_allocator_last", False) else len(node.args)
        block, _owner, _ = allocate_block(cg, node, "u8", False, count=b.add(length, I64(1)),
                                          allocator_arg=allocator_arg)
        b = cg.builder
        memcpy = cg.extern("memcpy", ir.FunctionType(I8P, [I8P, I8P, I64]))
        b.call(memcpy, [block, data, length])
        b.store(I8(0), b.gep(block, [length]))
        return block, C_STRING


@register
class FromCString(Builtin):
    names = ("from_c_str",)
    usage = "from_c_str(s)"
    summary = "a str viewing the bytes of a c_str with no copy, its length up to the first zero (inside danger); it stays valid as long as the memory does. A c_str whose value is nil gives nil (str? since 0.11.0)"
    returns = ("opt", "str")
    returns_label = "str?"
    pure = True

    def check(self, an, node, arg_types):
        an.require_unsafe("'from_c_str'", node, length=len(node.name))
        if arg_types[0] != C_STRING:
            an.raise_error(f"'from_c_str' takes a c_str (pointer[u8]) but '{type_to_arabic(arg_types[0])}' was found",
                           node.args[0], hint="for a raw_pointer from C: from_c_str(cast(p, c_str)).")

    def emit(self, cg, node):
        ptr, _ = cg.eval_expr(node.args[0])
        b = cg.builder
        data = b.bitcast(ptr, I8P)
        fn = b.block.function
        start_bb = b.block
        known_bb, done_bb = fn.append_basic_block("cstr_view"), fn.append_basic_block("cstr_view_done")
        b.cbranch(b.icmp_unsigned("==", data, ir.Constant(I8P, None)), done_bb, known_bb)
        b.position_at_end(known_bb)
        length = b.call(cg.extern("strlen", ir.FunctionType(I64, [I8P])), [data])
        # عرض بلا مالك: لا يُلحق به في مكانه ولا يُحرَّر بـ حرر
        view = b.insert_value(b.insert_value(ir.Constant(STR_TYPE, None), data, 0), length, 1)
        b.branch(done_bb)
        b.position_at_end(done_bb)
        phi = b.phi(STR_TYPE, name="cstr_text")
        phi.add_incoming(ir.Constant(STR_TYPE, None), start_bb)
        phi.add_incoming(view, known_bb)
        return phi, ("opt", "str")


@register
class MakeSlice(Builtin):
    names = ("slice",)
    usage = "slice(pointer, length)"
    summary = "a slice over a block: a pointer and a length that do not own the block; indexing it is bounds-checked (made inside danger)"
    returns_label = "slice[the block's item type]"
    min_args = max_args = 2
    returns = UNKNOWN
    pure = True

    def check(self, an, node, arg_types):
        an.require_unsafe("building a 'slice'", node, length=len(node.name))
        if not is_pointer(arg_types[0]):
            an.raise_error(
                f"'slice' takes a pointer to a block but '{type_to_arabic(arg_types[0])}' was found", node.args[0],
                hint="the form: slice(raw_alloc(i64, 100), 100); and alloc(i64, 100) returns a slice directly. For memory from C: raw_slice(pointer, type, length).")
        if not an.accepts_number(node.args[1], arg_types[1], "int"):
            an.raise_error(f"a slice's length is an integer, not '{type_to_arabic(arg_types[1])}'", node.args[1])

    def result_type(self, arg_types):
        return ("slice", arg_types[0][1])

    def emit(self, cg, node):
        ptr, ptr_type = cg.eval_expr(node.args[0])
        length, _ = cg.eval_expr(node.args[1])
        slice_type = ("slice", ptr_type[1])
        cg.require_pointer(ptr, node)
        b = cg.builder
        cg.emit_runtime_error_if(b.icmp_signed("<", length, I64(0)), node, "the slice's length %lld is negative", [length])
        b = cg.builder
        if cg.debug_mem:
            needed = b.mul(length, cg.sizeof(b, get_llvm_type(ptr_type[1])))
            cg.emit_runtime_error_if(
                b.icmp_signed(">", needed, cg.block_bytes(ptr)), node,
                "the slice is longer than its block: its length is %lld items and the block is %lld bytes", [length, cg.block_bytes(ptr)])
            b = cg.builder
        return new_slice(cg, slice_type, ptr, length, b.bitcast(ptr, I8P)), slice_type


@register
class RawSlice(Builtin):
    names = ("raw_slice",)
    usage = "raw_slice(raw_pointer, type, length)"
    summary = "a slice over memory that came from a C library (inside danger; the length is the writer's responsibility)"
    returns_label = "slice[type]"
    min_args = max_args = 3
    returns = UNKNOWN
    pure = True
    type_args = (1,)

    def check(self, an, node, arg_types):
        an.require_unsafe("building a 'raw_slice'", node, length=len(node.name))
        if arg_types[0] != "rawptr":
            an.raise_error(f"'raw_slice' takes a raw_pointer but '{type_to_arabic(arg_types[0])}' was found", node.args[0])
        an.require_raw_element(typed(arg_types[1]), node.args[1], "the slice's items")
        if not an.accepts_number(node.args[2], arg_types[2], "int"):
            an.raise_error(f"a slice's length is an integer, not '{type_to_arabic(arg_types[2])}'", node.args[2])

    def result_type(self, arg_types):
        return ("slice", typed(arg_types[1]))

    def emit(self, cg, node):
        raw, _ = cg.eval_expr(node.args[0])
        length, _ = cg.eval_expr(node.args[2])
        slice_type = ("slice", node.args[1].sem_type_arg)
        b = cg.builder
        bad = b.or_(b.icmp_signed("<", length, I64(0)),
                    b.and_(b.icmp_unsigned("==", raw, ir.Constant(I8P, None)), b.icmp_signed("!=", length, I64(0))))
        cg.emit_runtime_error_if(bad, node, "raw_slice: a negative length, or a nil pointer with the length %lld", [length])
        b = cg.builder
        data = b.bitcast(raw, get_llvm_type(slice_type[1]).as_pointer())
        return new_slice(cg, slice_type, data, length, ir.Constant(I8P, None)), slice_type


@register
class SubSlice(Builtin):
    names = ("chunk",)
    usage = "chunk(slice, from, to)"
    summary = "a part of a slice: from the index `from` up to but not including `to`, over the same memory (bounds-checked)"
    returns_label = "a slice of the same type"
    min_args = max_args = 3
    returns = UNKNOWN
    pure = True

    def check(self, an, node, arg_types):
        if not is_slice(arg_types[0]):
            an.raise_error(f"'piece' takes a slice but '{type_to_arabic(arg_types[0])}' was found", node.args[0],
                           hint="for part of a str use cut(text, start, end).")
        for position in (1, 2):
            if not an.accepts_number(node.args[position], arg_types[position], "int"):
                an.raise_error(f"a piece's two bounds are integers, not '{type_to_arabic(arg_types[position])}'", node.args[position])

    def result_type(self, arg_types):
        return arg_types[0]

    def emit(self, cg, node):
        source, slice_type = cg.eval_expr(node.args[0])
        start, _ = cg.eval_expr(node.args[1])
        end, _ = cg.eval_expr(node.args[2])
        b = cg.builder
        length = b.load(b.gep(source, [I32(0), I32(1)]))
        bad = b.or_(b.or_(b.icmp_signed("<", start, I64(0)), b.icmp_signed(">", start, end)),
                    b.icmp_signed(">", end, length))
        cg.emit_runtime_error_if(bad, node, "the piece from %lld to %lld is outside the slice (its length is %lld)", [start, end, length])
        b = cg.builder
        data = b.gep(b.load(b.gep(source, [I32(0), I32(0)])), [start])
        return new_slice(cg, slice_type, data, b.sub(end, start), b.load(b.gep(source, [I32(0), I32(2)]))), slice_type


@register
class Reinterpret(Builtin):
    names = ("convert", "convert")
    usage = "convert(value, type)"
    summary = "reinterprets a pointer or a slice as another type: pointer[A] to pointer[B] or raw_pointer, slice[A] to slice[B] (inside danger)"
    returns_label = "the requested type"
    min_args = max_args = 2
    returns = UNKNOWN
    pure = True
    type_args = (1,)

    def check(self, an, node, arg_types):
        an.require_unsafe("'cast'", node, length=len(node.name))
        source, target = arg_types[0], typed(arg_types[1])
        allowed = ((is_pointer(source) and (is_pointer(target) or target == "rawptr"))
                   or (source == "rawptr" and is_pointer(target))      # void * من C إلى مؤشر[ن] (ونص_سي)
                   or (is_slice(source) and is_slice(target)))
        if not allowed:
            an.raise_error(
                f"no cast from '{type_to_arabic(source)}' to '{type_to_arabic(target)}'", node,
                hint="what is available: pointer[A] to pointer[B], pointer[T] to raw_pointer and back, slice[A] to slice[B]. For memory from C: raw_slice(pointer, type, length). For converting values: i64(...), f64(...), str(...).",
                length=len(node.name))
        if is_pointer(target):
            an.require_raw_element(target[1], node.args[1], "what the resulting pointer points at")

    def result_type(self, arg_types):
        return typed(arg_types[1])

    def emit(self, cg, node):
        value, source = cg.eval_expr(node.args[0])
        target = node.args[1].sem_type_arg
        b = cg.builder
        if is_pointer(source) or source == "rawptr":
            return b.bitcast(value, get_llvm_type(target)), target
        # شريحة إلى شريحة: البايتات نفسها بطول يُحسب من حجم العنصر الجديد (يجب أن تنقسم عليه)
        old_size = cg.sizeof(b, get_llvm_type(source[1]))
        new_size = cg.sizeof(b, get_llvm_type(target[1]))
        total = b.mul(b.load(b.gep(value, [I32(0), I32(1)])), old_size)
        cg.emit_runtime_error_if(
            b.icmp_signed("!=", b.srem(total, new_size), I64(0)), node,
            "cast: the slice's size of %lld bytes does not divide by the new item's size %lld", [total, new_size])
        b = cg.builder
        data = b.bitcast(b.load(b.gep(value, [I32(0), I32(0)])), get_llvm_type(target[1]).as_pointer())
        return new_slice(cg, target, data, b.sdiv(total, new_size), b.load(b.gep(value, [I32(0), I32(2)]))), target


# ---------------------------------------------------------------- التحويل باسم النوع (0.12.0، design-numerics القسم 3أ)
class NumericConversion(Builtin):
    """
    عدد8(س)، طبيعي32(س)، كسر32(س)، عدد64(س) ...: القيمة بالنوع المسمّى. التوسيع لا يفشل؛ والتضييق خارج مدى النوع خطأ
    تشغيل، وداخل بلا_فحص يلتف (تُقطع بتاته). والكسر إلى صحيح لا يكون بلا اختيار التقريب (E0460)؛ والرمز إلى رقمه.
    """
    min_args = max_args = 1
    pure = True
    target = None

    def check(self, an, node, arg_types):
        source = arg_types[0]
        if (source in ("char", "bool") or lang_types.is_enum(source)) and lang_types.is_integer(self.target):
            return          # رقم الرمز، وصواب 1 وخطاء 0، ورقم عضو التعداد (كانت عدد(...) قبل 0.12.0)
        if not lang_types.is_numeric(source):
            an.raise_error(f"'{node.name}' converts a number, not '{type_to_arabic(source)}'", node.args[0],
                           hint="to read a str as a number: parse(s, type) iferr fallback." if source == "str" else None)
        if lang_types.is_float_type(source) and lang_types.is_integer(self.target):
            line, col = getattr(node, "line", 0), getattr(node, "column", 0)
            an.report(f"'{node.name}' on a fraction needs a rounding: math.trunc, floor, ceil or round", node,
                      hint=f"trunc(x) rounds toward zero, and then {node.name}(...) if the width is needed",
                      length=len(node.name), fix=[(line, col, len(node.name), "math.trunc")]
                      if self.target == "int" else None)

    def emit(self, cg, node):
        unchecked = cg._unchecked
        cg._unchecked = False                   # بلا_فحص تخص التحويل نفسه لا ما في وسيطه
        try:
            value, value_t = cg.eval_expr(node.args[0])
        finally:
            cg._unchecked = unchecked
        if value_t == "char":
            value, value_t = value, "u32"
        elif lang_types.is_enum(value_t):
            value_t = lang_types.enum_width(value_t[1])     # قيمة العضو بعرض التعداد وإشارته (0.14.0)
        elif value_t == "bool":
            value, value_t = cg.builder.zext(value, ir.IntType(32)) if value.type.width < 32 else value, "u32"
        return cg.numeric_cast(value, value_t, self.target, node, checked=not unchecked), self.target


def _register_conversions():
    names = {}
    for name, internal in lang_types.NUMERIC_TYPE_NAMES.items():
        names.setdefault(internal, []).append(name)
    for internal, written in names.items():
        register(type(f"To_{internal}", (NumericConversion,), {
            "names": tuple(written), "target": internal,
            "usage": f"{written[0]}(value)",
            "summary": (f"the value in the type '{written[0]}': widening never fails, narrowing outside the "
                        "range is a runtime error, and inside unchecked it wraps; and a fraction to an "
                        "integer needs a named rounding (math.trunc ...)"),
            "returns": internal,
        }))


_register_conversions()
