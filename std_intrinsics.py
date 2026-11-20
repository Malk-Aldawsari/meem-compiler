# my_compiler/std_intrinsics.py
"""
الدوال الداخلية للمكتبة القياسية: ما لا يُكتب بلغة ميم نفسها (وسائط سطر الأوامر، الساعة، عشوائية النظام، مولّد
الأعداد العشوائية، تنسيق الكسور) يولّده المجمّع هنا، والوحدات القياسية (stdlib/نظام.م، عشوائي.م، رياضيات.م،
ملفات.م) تستدعيه وتقدّم الواجهة الموثَّقة.

  * كل دالة هنا «داخلية» (internal): اسمها يبدأ بشرطة سفلية، ولا تُرى إلا من ملفات المكتبة القياسية (المحلل الدلالي
    يعامل استدعاءها من برنامج المستخدم كاسم غير معرّف)، ولا تظهر في --list-keywords.
  * لا تمرّ بـ FFI: تعمل مع --no-ffi، وتُولَّد في الوحدة نفسها فتعمل في التشغيل المباشر وفي meem build سواء.
  * ما يعتمد منها على نظام التشغيل يمرّ من طبقة المنصة (target_os.py).

المدمجة العامة الوحيدة هنا: انتهى_الدخل().
"""

from llvmlite import ir

from .builtin_funcs import Builtin, register
from .lang_types import type_to_arabic
from .runtime_lib import FnBuilder, compile_fast, emit_new_list, emit_list_push, fresh_str, make_str
from .values import STR_TYPE

I1 = ir.IntType(1)
I8 = ir.IntType(8)
I32 = ir.IntType(32)
I64 = ir.IntType(64)
I8P = I8.as_pointer()
DOUBLE = ir.DoubleType()
VOID = ir.VoidType()

# xoshiro256** (Blackman و Vigna، 2018) بحالة 256 بت؛ البذرة تُمدَّد إلى الحالة بـ splitmix64 كما يوصي مؤلفاها.
SPLITMIX_GAMMA = 0x9E3779B97F4A7C15
SPLITMIX_1 = 0xBF58476D1CE4E5B9
SPLITMIX_2 = 0x94D049BB133111EB


def _expect(an, node, arg_types, wanted):
    for position, (arg, found, want) in enumerate(zip(node.args, arg_types, wanted), 1):
        if not an.accepts_number(arg, found, want):
            an.raise_error(
                f"الوسيط رقم {position} لـ '{node.name}' يجب أن يكون '{type_to_arabic(want)}' "
                f"لا '{type_to_arabic(found)}'", arg)


class Internal(Builtin):
    internal = True
    wanted = ()

    def check(self, an, node, arg_types):
        _expect(an, node, arg_types, self.wanted)

    def values(self, cg, node):
        out = []
        for arg, want in zip(node.args, self.wanted):
            val, vtype = cg.eval_expr(arg)
            out.append(cg.coerce(val, vtype, want, arg))
        return out


def _shared(cg, name, build):
    cache = cg.__dict__.setdefault("_std_shared", {})
    if name not in cache:
        cache[name] = build()
    return cache[name]


# ===================================================================
#  الإدخال
# ===================================================================

@register
class InputEnded(Builtin):
    names = ("eof",)
    usage = "eof()"
    summary = "has standard input ended (so read_line has no further line to read)?"
    min_args = 0
    max_args = 0
    returns = "bool"

    def emit(self, cg, node):
        return cg.builder.call(_shared(cg, "input_ended", lambda: cg.target.build_input_ended(cg)), []), "bool"


# ===================================================================
#  نظام
# ===================================================================

@register
class ProgramArguments(Internal):
    names = ("_os_args",)
    min_args = 0
    max_args = 0
    returns = ("list", "str")
    takes_allocator = True

    def emit(self, cg, node):
        def build():
            argc, argv = cg.program_args_globals()
            list_ty = ir.LiteralStructType([STR_TYPE.as_pointer(), I32, I32])
            f = FnBuilder(cg, "_meem_arguments", list_ty.as_pointer(), [], ctx="param")
            compile_fast(f.fn)
            b = f.b
            count = b.load(argc)
            capacity = b.select(b.icmp_signed("<", count, I32(4)), I32(4), count)
            header, _data = emit_new_list(cg, b, STR_TYPE, capacity)
            args = b.load(argv)
            # كل نص عرض على argv نفسه (يعيش طوال البرنامج): لا نسخ ولا مالك (0.7.0)
            def push(i):
                text = b.load(b.gep(args, [i]))
                view = make_str(b, text, b.call(cg.extern("strlen", ir.FunctionType(I64, [I8P])), [text]),
                                ir.Constant(I8P, None))
                emit_list_push(cg, b, f.fn, header, view, STR_TYPE)
            f.count_loop(b.sext(count, I64), push)
            b.ret(header)
            return f.fn
        return cg.with_string_allocator(node, lambda: cg.alloc_call(cg.builder, _shared(cg, "arguments", build), [])), \
            ("list", "str")


@register
class Clock(Internal):
    names = ("_os_clock",)
    wanted = ("bool",)
    returns = "float"

    def emit(self, cg, node):
        monotonic, = self.values(cg, node)
        fn = _shared(cg, "clock", lambda: cg.target.build_clock(cg))
        return cg.builder.call(fn, [monotonic]), "float"


def entropy_fn(cg):
    return _shared(cg, "entropy", lambda: cg.target.build_entropy(cg))


# ===================================================================
#  عشوائي: xoshiro256**
# ===================================================================

def _rotl(b, x, k):
    return b.or_(b.shl(x, I64(k)), b.lshr(x, I64(64 - k)))


def _random_state(cg):
    def build():
        state = cg.thread_state("_meem_random_state", ir.ArrayType(I64, 4))
        seeded = cg.thread_state("_meem_random_seeded", I1)
        return state, seeded
    return _shared(cg, "random_state", build)


def random_seed_fn(cg):
    """void(i64): يملأ الحالة من البذرة بأربع خطوات splitmix64."""
    def build():
        state, seeded = _random_state(cg)
        f = FnBuilder(cg, "_meem_random_seed", VOID, [I64])
        compile_fast(f.fn)
        b = f.b
        x = f.var(I64, f.args[0])
        for index in range(4):
            b.store(b.add(b.load(x), I64(SPLITMIX_GAMMA)), x)
            z = b.load(x)
            z = b.mul(b.xor(z, b.lshr(z, I64(30))), I64(SPLITMIX_1))
            z = b.mul(b.xor(z, b.lshr(z, I64(27))), I64(SPLITMIX_2))
            z = b.xor(z, b.lshr(z, I64(31)))
            b.store(z, b.gep(state, [I32(0), I32(index)]))
        b.store(I1(1), seeded)
        b.ret_void()
        return f.fn
    return _shared(cg, "random_seed", build)


def random_next_fn(cg):
    """i64(): العدد التالي من xoshiro256**. أول استدعاء بلا بذرة يأخذها من عشوائية النظام."""
    def build():
        state, seeded = _random_state(cg)
        f = FnBuilder(cg, "_meem_random_next", I64, [])
        b = f.b
        f.if_(b.not_(b.load(seeded)), lambda: b.call(random_seed_fn(cg), [b.call(entropy_fn(cg), [])]))
        slots = [b.gep(state, [I32(0), I32(i)]) for i in range(4)]
        s0, s1, s2, s3 = (b.load(slot) for slot in slots)
        result = b.mul(_rotl(b, b.mul(s1, I64(5)), 7), I64(9))
        t = b.shl(s1, I64(17))
        s2 = b.xor(s2, s0)
        s3 = b.xor(s3, s1)
        s1 = b.xor(s1, s2)
        s0 = b.xor(s0, s3)
        s2 = b.xor(s2, t)
        s3 = _rotl(b, s3, 45)
        for slot, value in zip(slots, (s0, s1, s2, s3)):
            b.store(value, slot)
        b.ret(result)
        return f.fn
    return _shared(cg, "random_next", build)


def random_between_fn(cg):
    """
    i64(من، الى): عدد موزَّع بانتظام في [من، الى] (الطرفان منه)، بلا انحياز: يُرفض ما يقع في الباقي غير المكتمل من
    مدى 64 بت ويُسحب غيره. الحساب بلا إشارة، فيصح لكل مدى ومنه المدى كله.
    """
    def build():
        f = FnBuilder(cg, "_meem_random_between", I64, [I64, I64])
        b = f.b
        low, high = f.args
        span = b.add(b.sub(high, low), I64(1))          # صفر: المدى كله (2^64 قيمة)
        f.if_(b.icmp_unsigned("==", span, I64(0)), lambda: b.ret(b.call(random_next_fn(cg), [])))
        threshold = b.urem(b.sub(I64(0), span), span)   # (2^64 - span) mod span
        drawn = f.var(I64, b.call(random_next_fn(cg), []))
        f.while_(lambda: b.icmp_unsigned("<", b.load(drawn), threshold),
                 lambda: b.store(b.call(random_next_fn(cg), []), drawn))
        b.ret(b.add(low, b.urem(b.load(drawn), span)))
        return f.fn
    return _shared(cg, "random_between", build)


@register
class RandomSeed(Internal):
    names = ("_random_seed",)
    wanted = ("int",)

    def emit(self, cg, node):
        cg.builder.call(random_seed_fn(cg), self.values(cg, node))
        return None, "void"


@register
class RandomBetween(Internal):
    names = ("_random_between",)
    min_args = max_args = 2
    wanted = ("int", "int")
    returns = "int"

    def emit(self, cg, node):
        return cg.builder.call(random_between_fn(cg), self.values(cg, node)), "int"


@register
class RandomFloat(Internal):
    names = ("_random_float",)
    min_args = max_args = 0
    returns = "float"

    def emit(self, cg, node):
        # أعلى 53 بتاً مقسومة على 2^53: كسر في [0، 1) بكل دقة الكسر
        b = cg.builder
        bits = b.lshr(b.call(random_next_fn(cg), []), I64(11))
        return b.fmul(b.uitofp(bits, DOUBLE), ir.Constant(DOUBLE, 1.0 / 9007199254740992.0)), "float"


# ===================================================================
#  النصوص
# ===================================================================

@register
class FormatFixed(Internal):
    names = ("_str_format",)
    min_args = max_args = 2
    wanted = ("float", "int")
    returns = "str"
    takes_allocator = True

    def emit(self, cg, node):
        def build():
            f = FnBuilder(cg, "_meem_format_fixed", I8P, [DOUBLE, I32], ctx="param")
            compile_fast(f.fn)
            b = f.b
            value, places = f.args
            fmt = cg.string_pool.get_global_string_ptr(b, "%.*f")
            needed = b.call(cg.snprintf, [ir.Constant(I8P, None), I64(0), fmt, places, value])
            size = b.sext(needed, I64)
            text = cg.alloc_call(b, cg.runtime("str_alloc"), [size])
            b.call(cg.snprintf, [text, b.add(size, I64(1)), fmt, places, value])
            b.ret(text)
            return f.fn
        value, places = self.values(cg, node)
        b = cg.builder
        return cg.with_string_allocator(node, lambda: cg.fresh_str(
            cg.alloc_call(cg.builder, _shared(cg, "format_fixed", build), [value, cg.builder.trunc(places, I32)]))), "str"


@register
class Truncate(Internal):
    """_trunc_float(س): الكسر إلى عدد64 بحذف الجزء العشري (نحو الصفر)؛ خارج المدى أو NaN خطأ تشغيل. أساس رياضيات.بتر
    وارضيه وسقف وقرب (0.12.0: الكسر إلى صحيح لا يكون بلا اختيار التقريب، design-numerics القسم 3أ)."""
    names = ("_trunc_float",)
    min_args = max_args = 1
    wanted = ("float",)
    returns = "int"
    pure = True

    def emit(self, cg, node):
        (value,) = self.values(cg, node)
        return cg.numeric_cast(value, "float", "int", node.args[0]), "int"


@register
class TextFromMemory(Internal):
    names = ("_str_from_memory",)
    min_args = max_args = 2
    wanted = ("rawptr", "int")
    returns = "str"
    takes_allocator = True

    def emit(self, cg, node):
        def build():
            # نص من أول n بايت عند المؤشر، حتى أول بايت صفري إن وُجد قبلها (النص لا يحوي صفراً)
            f = FnBuilder(cg, "_meem_text_from_memory", I8P, [I8P, I64], ctx="param")
            compile_fast(f.fn)
            b = f.b
            source, limit = f.args
            length = b.call(cg.extern("strnlen", ir.FunctionType(I64, [I8P, I64])), [source, limit])
            text = cg.alloc_call(b, cg.runtime("str_alloc"), [length])
            b.call(cg.extern("memcpy", ir.FunctionType(I8P, [I8P, I8P, I64])), [text, source, length])
            b.ret(text)
            return f.fn
        values = self.values(cg, node)
        return cg.with_string_allocator(node, lambda: cg.fresh_str(
            cg.alloc_call(cg.builder, _shared(cg, "text_from_memory", build), values))), "str"


@register
class TextViewOfC(Internal):
    names = ("_str_view_c",)
    min_args = max_args = 1
    wanted = ("rawptr",)
    returns = "str"

    def emit(self, cg, node):
        """نص C منتهٍ بصفر عرضاً بلا نسخ ولا مالك (بيئة العملية تعيش طوال البرنامج)؛ المؤشر الفارغ لاشيء."""
        (raw,) = self.values(cg, node)
        b = cg.builder
        start_bb = b.block
        view_bb = cg.current_func.append_basic_block("c_view")
        done_bb = cg.current_func.append_basic_block("c_view_done")
        b.cbranch(b.icmp_unsigned("==", raw, ir.Constant(I8P, None)), done_bb, view_bb)
        b.position_at_end(view_bb)
        view = make_str(b, raw, b.call(cg.extern("strlen", ir.FunctionType(I64, [I8P])), [raw]), ir.Constant(I8P, None))
        b.branch(done_bb)
        b.position_at_end(done_bb)
        phi = b.phi(STR_TYPE)
        phi.add_incoming(cg.STR_NULL, start_bb)
        phi.add_incoming(view, view_bb)
        return phi, "str"


def check_text_fn(cg):
    """دالة فحص UTF-8 المشتركة (اقرأ_ملف، ونص_من_بايتات منذ 0.14.0)."""
    def build():
        """
        i64(بايتات، عددها): هل هي نص UTF-8 صالح بلا بايت صفري؟ 0 صالح، 1 فيها بايت صفري، 2 ليست UTF-8
        (بايت بداية غير صالح، تتمة ناقصة، ترميز أطول من اللازم، نصف زوج بديل، أو فوق U+10FFFF).
        """
        f = FnBuilder(cg, "_meem_check_text", I64, [I8P, I64])
        b = f.b
        data, size = f.args
        at = f.var(I64, I64(0))

        def byte(offset):
            return b.zext(b.load(b.gep(data, [offset])), I32)

        def step():
            i = b.load(at)
            first = byte(i)
            f.if_(b.icmp_unsigned("==", first, I32(0)), lambda: b.ret(I64(1)))

            def ascii_byte():
                b.store(b.add(i, I64(1)), at)

            is_ascii = b.icmp_unsigned("<", first, I32(0x80))
            more = f.fn.append_basic_block("multibyte")
            plain = f.fn.append_basic_block("ascii")
            after = f.fn.append_basic_block("next")
            b.cbranch(is_ascii, plain, more)
            b.position_at_end(plain)
            ascii_byte()
            b.branch(after)
            b.position_at_end(more)
            two = b.icmp_unsigned("==", b.and_(first, I32(0xE0)), I32(0xC0))
            three = b.icmp_unsigned("==", b.and_(first, I32(0xF0)), I32(0xE0))
            four = b.icmp_unsigned("==", b.and_(first, I32(0xF8)), I32(0xF0))
            extra = b.select(two, I64(1), b.select(three, I64(2), b.select(four, I64(3), I64(0))))
            f.if_(b.icmp_unsigned("==", extra, I64(0)), lambda: b.ret(I64(2)))
            f.if_(b.icmp_unsigned(">", b.add(i, extra), b.sub(size, I64(1))), lambda: b.ret(I64(2)))
            lead_bits = b.select(two, I32(0x1F), b.select(three, I32(0x0F), I32(0x07)))
            code = f.var(I32, b.and_(first, lead_bits))
            k = f.var(I64, I64(1))

            def continuation():
                nxt = byte(b.add(i, b.load(k)))
                f.if_(b.icmp_unsigned("!=", b.and_(nxt, I32(0xC0)), I32(0x80)), lambda: b.ret(I64(2)))
                b.store(b.or_(b.shl(b.load(code), I32(6)), b.and_(nxt, I32(0x3F))), code)
                b.store(b.add(b.load(k), I64(1)), k)

            f.while_(lambda: b.icmp_unsigned("<=", b.load(k), extra), continuation)
            point = b.load(code)
            least = b.select(two, I32(0x80), b.select(three, I32(0x800), I32(0x10000)))
            bad = b.or_(b.icmp_unsigned("<", point, least), b.icmp_unsigned(">", point, I32(0x10FFFF)))
            surrogate = b.and_(b.icmp_unsigned(">=", point, I32(0xD800)), b.icmp_unsigned("<=", point, I32(0xDFFF)))
            f.if_(b.or_(bad, surrogate), lambda: b.ret(I64(2)))
            b.store(b.add(b.add(i, extra), I64(1)), at)
            b.branch(after)
            b.position_at_end(after)

        f.while_(lambda: b.icmp_unsigned("<", b.load(at), size), step)
        b.ret(I64(0))
        return f.fn
    return _shared(cg, "check_text", build)


@register
class CheckTextBytes(Internal):
    names = ("_mem_check_str",)
    min_args = max_args = 2
    wanted = ("rawptr", "int")
    returns = "int"

    def emit(self, cg, node):
        return cg.builder.call(check_text_fn(cg), self.values(cg, node)), "int"


@register
class PointerOffset(Internal):
    names = ("_pointer_offset",)
    min_args = max_args = 2
    wanted = ("rawptr", "int")
    returns = "rawptr"

    def emit(self, cg, node):
        """مؤشر C بعد ن بايتاً (لحقل في هيكل من C لا يُعرف عنوانه بغيره، مثل d_name في dirent)."""
        raw, offset = self.values(cg, node)
        return cg.builder.gep(raw, [offset]), "rawptr"


@register
class SliceData(Internal):
    """مؤشر بيانات الشريحة (أياً كان نوع عنصرها) لدوال C (fread وfwrite)، 0.14.0."""
    names = ("_slice_data",)
    min_args = max_args = 1
    returns = "rawptr"

    def check(self, an, node, arg_types):
        if not (isinstance(arg_types[0], tuple) and arg_types[0][0] == "slice"):
            an.raise_error(f"'_slice_data' تأخذ شريحة لا '{type_to_arabic(arg_types[0])}'", node.args[0])

    def emit(self, cg, node):
        val, _ = cg.eval_expr(node.args[0])
        b = cg.builder
        if isinstance(val.type, ir.PointerType):
            val = b.load(val)                   # الشريحة قيمة مركّبة: مؤشر إلى موضعها
        return b.bitcast(b.extract_value(val, 0), I8P), "rawptr"


@register
class MemoryByte(Internal):
    """البايت رقم ف (0–255) في ذاكرة من C، بلا فحص (مخزن getline في اقرأ_سطر، 0.14.0)."""
    names = ("_mem_byte",)
    min_args = max_args = 2
    wanted = ("rawptr", "int")
    returns = "int"

    def emit(self, cg, node):
        raw, offset = self.values(cg, node)
        b = cg.builder
        return b.zext(b.load(b.gep(raw, [offset])), I64), "int"


@register
class StandardStream(Internal):
    """FILE* للدخل (0) والخرج (1) والخطأ (2) القياسية (ملفات.الدخل() وأخواتها، 0.14.0): الخرج مخزن اطبع نفسه."""
    names = ("_fs_stream",)
    min_args = max_args = 1
    wanted = ("int",)
    returns = "rawptr"

    def emit(self, cg, node):
        (which,) = self.values(cg, node)
        b = cg.builder
        streams = [b.load(cg.extern_global(name, I8P)) for name in ("stdin", "stdout", "stderr")]
        return b.select(b.icmp_signed("==", which, I64(0)), streams[0],
                        b.select(b.icmp_signed("==", which, I64(1)), streams[1], streams[2])), "rawptr"


# errno على لينكس (glibc وmusl) ← اسم الخطأ القياسي (docs/errors-design.md، القسم 5)
ERRNO_ERRORS = {2: "NotFound", 1: "PermissionDenied", 13: "PermissionDenied", 17: "AlreadyExists", 21: "NotAFile", 20: "NotADirectory",
                12: "OutOfMemory", 39: "AlreadyExists"}


@register
class SystemError(Internal):
    names = ("_os_last_error",)
    # ما يترجم إليه errno (ERRNO_ERRORS) وما لا يقابله شيء
    error_set = ("NotFound", "PermissionDenied", "AlreadyExists", "NotAFile", "NotADirectory", "OutOfMemory", "SystemFailure")
    min_args = max_args = 0
    returns = "error"

    def emit(self, cg, node):
        """الخطأ القياسي المقابل لـ errno الآن (بعد دالة نظام فشلت)؛ ما لا يقابله شيء فشل_النظام."""
        from .lang_types import error_code
        b = cg.builder
        errno = b.load(b.call(cg.extern("__errno_location", ir.FunctionType(I32.as_pointer(), [])), []))
        code = I32(error_code("SystemFailure"))
        for number, name in ERRNO_ERRORS.items():
            code = b.select(b.icmp_signed("==", errno, I32(number)), I32(error_code(name)), code)
        # رقم النظام يُرفق بالخطأ ووصفه يُطبع معه (0.11.0، docs/design-0.11.md القسم 2.1)
        from . import error_context
        return error_context.runtime(cg).make(code, I32(0), errno), "error"
