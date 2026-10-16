# my_compiler/lowlevel.py
"""
مدمجات الطبقة المنخفضة (docs/low-level.md): ذاكرة خام يحجزها البرنامج ويحررها بيده، داخل منطقة «خطر».

    احجز(نوع, عدد[, م])     كتلة من «عدد» عنصراً متجاوراً مصفَّراً: مؤشر[نوع]، من المخصص م (المتروك الافتراضي).
                            تُحرَّر بـ حرر بالمخصص نفسه. حاول_احجز مثلها ترجع لاشيء عند الفشل. (في خطر)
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
from .lang_types import UNKNOWN, type_to_arabic, is_pointer, is_slice
from .values import get_llvm_type
from .allocators import is_default_allocator, require_allocator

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


@register
class Reserve(Builtin):
    fresh = False
    quiet_shadow = True
    names = ("احجز",)
    usage = "احجز(نوع, عدد[, المخصص])"
    summary = ("يحجز كتلة من عناصر متجاورة مصفَّرة ويرجع مؤشراً إلى أولها (داخل خطر؛ من المخصص إن مُرّر وإلا من "
               "الافتراضي، وتُحرَّر بـ حرر بالمخصص نفسه)")
    returns_label = "مؤشر[النوع]"
    min_args = 2
    max_args = 3
    returns = UNKNOWN
    type_args = (0,)
    attempt = False         # حاول_احجز: لاشيء عند الفشل بدل خطأ التشغيل

    def check(self, an, node, arg_types):
        an.require_unsafe(f"'{node.name}'", node, length=len(node.name))
        an.require_raw_element(typed(arg_types[0]), node.args[0], "عناصر الكتلة")
        if arg_types[1] != "int":
            an.raise_error(f"عدد العناصر في '{node.name}' عدد صحيح لا '{type_to_arabic(arg_types[1])}'", node.args[1])
        if len(arg_types) == 3:
            require_allocator(an, arg_types[2], node.args[2], f"الوسيط الثالث لـ '{node.name}'")

    def result_type(self, arg_types):
        return ("ptr", typed(arg_types[0]))

    def emit(self, cg, node):
        pointer_type = ("ptr", node.args[0].sem_type_arg)
        elem_ty = get_llvm_type(pointer_type[1])
        count, _ = cg.eval_expr(node.args[1])
        explicit = len(node.args) == 3 and not is_default_allocator(node.args[2])
        allocator = cg.eval_expr(node.args[2])[0] if explicit else None
        b = cg.builder
        size = cg.sizeof(b, elem_ty)
        limit = b.sdiv(I64(MAX_BLOCK_BYTES), size)
        bad = b.or_(b.icmp_signed("<", count, I64(0)), b.icmp_signed(">", count, limit))
        cg.emit_runtime_error_if(bad, node, "عدد عناصر الكتلة %lld غير صالح (سالب أو أكبر من الممكن)", [count])
        b = cg.builder
        total = b.mul(count, size)
        null = ir.Constant(I8P, None)
        if explicit:
            runtime = cg.allocators()
            runtime.require_live(allocator, node, "حجز")
            b = cg.builder
            raw = b.call(runtime.function("alloc"), [allocator, total, I32(getattr(node, "line", 0)), cg.file_ptr()])
            if not self.attempt:
                cg.emit_runtime_error_if(b.icmp_unsigned("==", raw, null), node,
                                         "نفدت الذاكرة: تعذّر حجز كتلة من %lld عنصراً", [count])
            return cg.builder.bitcast(raw, elem_ty.as_pointer(), name="block"), pointer_type
        calloc = cg.extern("calloc", ir.FunctionType(I8P, [I64, I64]))
        if cg.debug_mem:
            raw = b.call(calloc, [b.add(total, I64(cg.MEM_HEADER_BYTES)), I64(1)])
        else:
            # عنصر واحد على الأقل: كتلة بلا عناصر لها عنوان يُحرَّر كغيرها
            raw = b.call(calloc, [b.select(b.icmp_signed("==", total, I64(0)), I64(1), total), I64(1)])
        failed = b.icmp_unsigned("==", raw, null)
        if self.attempt:
            fail_bb = cg.current_func.append_basic_block("reserve_fail")
            ok_bb = cg.current_func.append_basic_block("reserve_ok")
            done_bb = cg.current_func.append_basic_block("reserve_done")
            b.cbranch(failed, fail_bb, ok_bb)
            b.position_at_end(fail_bb)
            b.branch(done_bb)
            b.position_at_end(ok_bb)
        else:
            cg.emit_runtime_error_if(failed, node, "نفدت الذاكرة: تعذّر حجز كتلة من %lld عنصراً", [count])
        b = cg.builder
        if cg.debug_mem:
            raw = cg.mem_register(raw, total, node, pointer_type, elem_ty)
        block = b.bitcast(raw, elem_ty.as_pointer(), name="block")
        if self.attempt:
            here = b.block
            b.branch(done_bb)
            b.position_at_end(done_bb)
            phi = b.phi(block.type)
            phi.add_incoming(ir.Constant(block.type, None), fail_bb)
            phi.add_incoming(block, here)
            return phi, pointer_type
        return block, pointer_type


@register
class TryReserve(Reserve):
    names = ("حاول_احجز",)
    usage = "حاول_احجز(نوع, عدد[, المخصص])"
    summary = "مثل احجز، لكنه يرجع لاشيء إن تعذّر الحجز بدل خطأ التشغيل (داخل خطر)"
    attempt = True


@register
class TypeSize(Builtin):
    fresh = False
    quiet_shadow = True
    names = ("حجم_النوع",)
    usage = "حجم_النوع(نوع)"
    summary = "عدد البايتات التي يأخذها عنصر من هذا النوع في كتلة أو شريحة"
    returns = "int"
    pure = True
    type_args = (0,)

    def emit(self, cg, node):
        return cg.sizeof(cg.builder, get_llvm_type(node.args[0].sem_type_arg)), "int"


@register
class MakeSlice(Builtin):
    fresh = False
    quiet_shadow = True
    names = ("شريحة",)
    usage = "شريحة(مؤشر, الطول)"
    summary = "شريحة فوق كتلة: مؤشر وطول، لا تملك الكتلة؛ فهرستها بفحص حدود (تُنشأ داخل خطر)"
    returns_label = "شريحة[نوع عناصر الكتلة]"
    min_args = max_args = 2
    returns = UNKNOWN
    pure = True

    def check(self, an, node, arg_types):
        an.require_unsafe("إنشاء 'شريحة'", node, length=len(node.name))
        if not is_pointer(arg_types[0]):
            an.raise_error(
                f"'شريحة' تأخذ مؤشراً إلى كتلة لكن وُجد '{type_to_arabic(arg_types[0])}'", node.args[0],
                hint="الصيغة: شريحة(احجز(عدد, 100), 100). ولذاكرة من C: شريحة_خام(المؤشر, النوع, الطول).")
        if arg_types[1] != "int":
            an.raise_error(f"طول الشريحة عدد صحيح لا '{type_to_arabic(arg_types[1])}'", node.args[1])

    def result_type(self, arg_types):
        return ("slice", arg_types[0][1])

    def emit(self, cg, node):
        ptr, ptr_type = cg.eval_expr(node.args[0])
        length, _ = cg.eval_expr(node.args[1])
        slice_type = ("slice", ptr_type[1])
        cg.require_pointer(ptr, node)
        b = cg.builder
        cg.emit_runtime_error_if(b.icmp_signed("<", length, I64(0)), node, "طول الشريحة %lld سالب", [length])
        b = cg.builder
        if cg.debug_mem:
            needed = b.mul(length, cg.sizeof(b, get_llvm_type(ptr_type[1])))
            cg.emit_runtime_error_if(
                b.icmp_signed(">", needed, cg.block_bytes(ptr)), node,
                "الشريحة أطول من كتلتها: طولها %lld عنصراً والكتلة %lld بايتاً", [length, cg.block_bytes(ptr)])
            b = cg.builder
        return new_slice(cg, slice_type, ptr, length, b.bitcast(ptr, I8P)), slice_type


@register
class RawSlice(Builtin):
    fresh = False
    quiet_shadow = True
    names = ("شريحة_خام",)
    usage = "شريحة_خام(مؤشر_خام, نوع, الطول)"
    summary = "شريحة فوق ذاكرة جاءت من مكتبة C (داخل خطر؛ الطول على مسؤولية كاتبها)"
    returns_label = "شريحة[النوع]"
    min_args = max_args = 3
    returns = UNKNOWN
    pure = True
    type_args = (1,)

    def check(self, an, node, arg_types):
        an.require_unsafe("إنشاء 'شريحة_خام'", node, length=len(node.name))
        if arg_types[0] != "rawptr":
            an.raise_error(f"'شريحة_خام' تأخذ مؤشر_خام لكن وُجد '{type_to_arabic(arg_types[0])}'", node.args[0])
        an.require_raw_element(typed(arg_types[1]), node.args[1], "عناصر الشريحة")
        if arg_types[2] != "int":
            an.raise_error(f"طول الشريحة عدد صحيح لا '{type_to_arabic(arg_types[2])}'", node.args[2])

    def result_type(self, arg_types):
        return ("slice", typed(arg_types[1]))

    def emit(self, cg, node):
        raw, _ = cg.eval_expr(node.args[0])
        length, _ = cg.eval_expr(node.args[2])
        slice_type = ("slice", node.args[1].sem_type_arg)
        b = cg.builder
        bad = b.or_(b.icmp_signed("<", length, I64(0)),
                    b.and_(b.icmp_unsigned("==", raw, ir.Constant(I8P, None)), b.icmp_signed("!=", length, I64(0))))
        cg.emit_runtime_error_if(bad, node, "شريحة_خام: طول سالب، أو مؤشر لاشيء بطول %lld", [length])
        b = cg.builder
        data = b.bitcast(raw, get_llvm_type(slice_type[1]).as_pointer())
        return new_slice(cg, slice_type, data, length, ir.Constant(I8P, None)), slice_type


@register
class SubSlice(Builtin):
    fresh = False
    quiet_shadow = True
    names = ("قطعة",)
    usage = "قطعة(شريحة, من, الى)"
    summary = "جزء من شريحة: من الفهرس «من» إلى ما قبل «الى»، على الذاكرة نفسها (بفحص الحدود)"
    returns_label = "شريحة من النوع نفسه"
    min_args = max_args = 3
    returns = UNKNOWN
    pure = True

    def check(self, an, node, arg_types):
        if not is_slice(arg_types[0]):
            an.raise_error(f"'قطعة' تأخذ شريحة لكن وُجد '{type_to_arabic(arg_types[0])}'", node.args[0],
                           hint="لجزء من نص استعمل قص(النص, البداية, النهاية).")
        for position in (1, 2):
            if arg_types[position] != "int":
                an.raise_error(f"حدّا القطعة عددان صحيحان لا '{type_to_arabic(arg_types[position])}'", node.args[position])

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
        cg.emit_runtime_error_if(bad, node, "القطعة من %lld إلى %lld خارج الشريحة (طولها %lld)", [start, end, length])
        b = cg.builder
        data = b.gep(b.load(b.gep(source, [I32(0), I32(0)])), [start])
        return new_slice(cg, slice_type, data, b.sub(end, start), b.load(b.gep(source, [I32(0), I32(2)]))), slice_type


@register
class Reinterpret(Builtin):
    fresh = False
    quiet_shadow = True
    names = ("حوّل", "حول")
    usage = "حوّل(قيمة, نوع)"
    summary = "يعيد تفسير مؤشر أو شريحة بنوع آخر: مؤشر[ا] إلى مؤشر[ب] أو مؤشر_خام، شريحة[ا] إلى شريحة[ب] (داخل خطر)"
    returns_label = "النوع المطلوب"
    min_args = max_args = 2
    returns = UNKNOWN
    pure = True
    type_args = (1,)

    def check(self, an, node, arg_types):
        an.require_unsafe("'حوّل'", node, length=len(node.name))
        source, target = arg_types[0], typed(arg_types[1])
        allowed = ((is_pointer(source) and (is_pointer(target) or target == "rawptr"))
                   or (is_slice(source) and is_slice(target)))
        if not allowed:
            an.raise_error(
                f"لا تحويل من '{type_to_arabic(source)}' إلى '{type_to_arabic(target)}'", node,
                hint="المتاح: مؤشر[ا] إلى مؤشر[ب]، مؤشر[ن] إلى مؤشر_خام، شريحة[ا] إلى شريحة[ب]. ولذاكرة من C: "
                     "شريحة_خام(المؤشر, النوع, الطول). ولتحويل القيم: عدد(...)، كسر(...)، نص(...).",
                length=len(node.name))
        if is_pointer(target):
            an.require_raw_element(target[1], node.args[1], "ما يشير إليه المؤشر الناتج")

    def result_type(self, arg_types):
        return typed(arg_types[1])

    def emit(self, cg, node):
        value, source = cg.eval_expr(node.args[0])
        target = node.args[1].sem_type_arg
        b = cg.builder
        if is_pointer(source):
            return b.bitcast(value, get_llvm_type(target)), target
        # شريحة إلى شريحة: البايتات نفسها بطول يُحسب من حجم العنصر الجديد (يجب أن تنقسم عليه)
        old_size = cg.sizeof(b, get_llvm_type(source[1]))
        new_size = cg.sizeof(b, get_llvm_type(target[1]))
        total = b.mul(b.load(b.gep(value, [I32(0), I32(1)])), old_size)
        cg.emit_runtime_error_if(
            b.icmp_signed("!=", b.srem(total, new_size), I64(0)), node,
            "حوّل: حجم الشريحة %lld بايتاً لا ينقسم على حجم العنصر الجديد %lld", [total, new_size])
        b = cg.builder
        data = b.bitcast(b.load(b.gep(value, [I32(0), I32(0)])), get_llvm_type(target[1]).as_pointer())
        return new_slice(cg, target, data, b.sdiv(total, new_size), b.load(b.gep(value, [I32(0), I32(2)]))), target
