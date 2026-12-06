# my_compiler/error_context.py
"""
سياق الخطأ (0.11.0، docs/design-0.11.md القسمان 2.1 و2.2): رسالة، وسبب، ورقم النظام، وموضع المنشأ، ومسار جرّب.

قيمة الخطأ تبقى i32: الرمز في البتات الست عشرة الدنيا، ومقبض السياق في العليا (رقم الخانة 6 بتات وجيلها 10 بتات)،
و0 «بلا سياق». فالمقارنة و«حالات» واسم الخطأ على الرمز وحده (مقنَّعاً)، و!ن وتخزين الخطأ كما كانا.

المخزن حلقة ثابتة من 64 خانة في ذاكرة البرنامج الساكنة، لا من مخصص: لا حجز ولا تحرير. الخانة يُكتب فوقها بعد 64
خطأً أحدث، وجيلها يكشف ذلك: السياق «لم يعد متاحاً» ويبقى الاسم سليماً، فلا نفايات ولا سقوط.
"""

import llvmlite.ir as ir

from . import lang_types
from .builtin_funcs import Builtin, register, I8, I32, I64, I8P
from .lang_types import UNKNOWN, type_to_arabic
from .runtime_lib import FnBuilder
from .values import STR_TYPE

I1 = ir.IntType(1)

SLOTS = 64
SLOT_BITS = 6
GENERATIONS = 1023              # الجيل 1..1023 (10 بتات؛ 0 لا يُستعمل)
MESSAGE_BYTES = 256
TRACE_DEPTH = 16
CODE_MASK = 0xFFFF
FORMAT_BYTES = 8192             # مخزن على المكدس لنص الخطأ كله (الاسم والرسالة والسبب...)
CHAIN_DEPTH = 16                # أعمق سلسلة أسباب تُطبع

TRACE_ENTRY = ir.LiteralStructType([I8P, I32, I8P])          # { الملف، السطر، الدالة }
SLOT = ir.LiteralStructType([
    I32,                            # 0 الجيل
    I32,                            # 1 الرمز
    I32,                            # 2 السبب (قيمة خطأ)
    I32,                            # 3 رقم النظام (errno)
    I8P, I32, I8P,                  # 4-6 المنشأ: الملف، السطر، الدالة
    I32,                            # 7 عدد مواضع المسار
    ir.ArrayType(TRACE_ENTRY, TRACE_DEPTH),   # 8 المسار
    I32,                            # 9 طول الرسالة
    I8,                             # 10 قُطعت الرسالة؟
    ir.ArrayType(I8, MESSAGE_BYTES),          # 11 الرسالة
])

# وصف عربي لأرقام النظام الشائعة (لينكس x86-64، glibc وmusl)؛ وغيرها نص strerror
ERRNO_TEXT = {
    1: "the operation is not allowed", 2: "no file or directory by this name", 4: "the call was interrupted by a signal", 5: "an input or output error",
    9: "an invalid file descriptor", 11: "the resource is not available now, try again", 12: "out of memory", 13: "permission denied",
    16: "the resource is busy", 17: "it already exists", 20: "not a directory", 21: "a directory, not a file", 22: "an invalid argument",
    23: "the open-file table is full", 24: "too many open files", 26: "the file is being executed", 27: "the file is larger than allowed",
    28: "no space left on the disk", 29: "seeking is not possible", 30: "a read-only file system", 31: "too many links",
    32: "the other end was closed", 36: "the file name is longer than allowed", 39: "the directory is not empty", 40: "too many nested symbolic links",
    95: "the operation is not supported", 98: "the address is in use", 104: "the other end dropped the connection", 110: "the connection timed out",
    111: "the connection was refused", 113: "no route to the host",
}


def handle_of(b, errval):
    return b.and_(b.lshr(errval, I32(16)), I32(CODE_MASK))


def code_of(b, errval):
    """رمز الخطأ بلا مقبض سياقه: ما تُقارن به القيم وما يُطبع اسمه."""
    return b.and_(errval, I32(CODE_MASK))


class ErrorContextRuntime:
    def __init__(self, cg):
        self.cg = cg
        self.functions = {}
        # لكل خيط حين يأتي التزامن (cg.thread_state)
        self.ring = cg.thread_state("_meem_error_ring", ir.ArrayType(SLOT, SLOTS))
        self.next = cg.thread_state("_meem_error_next", I32)

    def function(self, name):
        if name not in self.functions:
            self.functions[name] = getattr(self, f"_build_{name}")()
        return self.functions[name]

    def field(self, b, slot, index):
        return b.gep(slot, [I32(0), I32(index)])

    # ------------------------------------------------------------------ الإنشاء والوصول

    def _build_make(self):
        """i32 (رمز، سبب، رقم النظام): خانة جديدة في الحلقة، وقيمة الخطأ بمقبضها."""
        f = FnBuilder(self.cg, "_meem_error_make", I32, [I32, I32, I32])
        b = f.b
        code, cause, errno = f.args
        n = b.load(self.next)
        b.store(b.add(n, I32(1)), self.next)
        index = b.and_(n, I32(SLOTS - 1))
        slot = b.gep(self.ring, [I32(0), index])
        gen = b.add(b.urem(b.load(self.field(b, slot, 0)), I32(GENERATIONS)), I32(1))
        b.store(gen, self.field(b, slot, 0))
        b.store(b.and_(code, I32(CODE_MASK)), self.field(b, slot, 1))
        b.store(cause, self.field(b, slot, 2))
        b.store(errno, self.field(b, slot, 3))
        b.store(ir.Constant(I8P, None), self.field(b, slot, 4))
        b.store(I32(0), self.field(b, slot, 5))
        b.store(ir.Constant(I8P, None), self.field(b, slot, 6))
        b.store(I32(0), self.field(b, slot, 7))
        b.store(I32(0), self.field(b, slot, 9))
        b.store(I8(0), self.field(b, slot, 10))
        handle = b.or_(b.shl(gen, I32(SLOT_BITS)), index)
        b.ret(b.or_(b.and_(code, I32(CODE_MASK)), b.shl(handle, I32(16))))
        return f.fn

    def _build_slot(self):
        """الخانة الحية لقيمة الخطأ، أو مؤشر فارغ (بلا سياق، أو كُتب فوقها)."""
        f = FnBuilder(self.cg, "_meem_error_slot", SLOT.as_pointer(), [I32])
        b = f.b
        handle = handle_of(b, f.args[0])
        null = ir.Constant(SLOT.as_pointer(), None)
        f.if_(b.icmp_unsigned("==", handle, I32(0)), lambda: b.ret(null))
        index = b.and_(handle, I32(SLOTS - 1))
        gen = b.lshr(handle, I32(SLOT_BITS))
        slot = b.gep(self.ring, [I32(0), index])
        f.if_(b.icmp_unsigned("!=", b.load(self.field(b, slot, 0)), gen), lambda: b.ret(null))
        b.ret(slot)
        return f.fn

    def _build_append(self):
        """يلحق بايتات برسالة الخطأ، ويقطعها عند 256 بايتاً على حدّ حرف UTF-8."""
        f = FnBuilder(self.cg, "_meem_error_append", ir.VoidType(), [I32, I8P, I64])
        b = f.b
        errval, data, length = f.args
        slot = b.call(self.function("slot"), [errval])
        f.if_(b.icmp_unsigned("==", slot, ir.Constant(SLOT.as_pointer(), None)), lambda: b.ret_void())
        used = b.zext(b.load(self.field(b, slot, 9)), I64)
        room = b.sub(I64(MESSAGE_BYTES), used)
        take = f.var(I64, b.select(b.icmp_signed("<", length, room), length, room))

        def cut():
            b.store(I8(1), self.field(b, slot, 10))

            # لا يُقطع حرف في وسطه: يُترك ما بدايته بايت تكملة (10xxxxxx)
            def back():
                b.store(b.sub(b.load(take), I64(1)), take)

            f.while_(lambda: b.and_(b.icmp_signed(">", b.load(take), I64(0)), b.icmp_unsigned(
                "==", b.and_(b.load(b.gep(data, [b.load(take)])), I8(0xC0)), I8(0x80))), back)

        f.if_(b.icmp_signed("<", b.load(take), length), cut)
        target = b.gep(b.bitcast(self.field(b, slot, 11), I8P), [used])
        b.call(self.cg.extern("memcpy", ir.FunctionType(I8P, [I8P, I8P, I64])), [target, data, b.load(take)])
        b.store(b.trunc(b.add(used, b.load(take)), I32), self.field(b, slot, 9))
        b.ret_void()
        return f.fn

    def _build_errno_text(self):
        """i8* (رقم النظام): وصفه بالعربية للأرقام الشائعة، وإلا strerror."""
        cg = self.cg
        f = FnBuilder(cg, "_meem_errno_text", I8P, [I32])
        b = f.b
        other = f.fn.append_basic_block("other")
        switch = b.switch(f.args[0], other)
        for number, text in ERRNO_TEXT.items():
            bb = f.fn.append_basic_block(f"errno_{number}")
            switch.add_case(I32(number), bb)
            b.position_at_end(bb)
            b.ret(cg.string_pool.get_global_string_ptr(b, text))
        b.position_at_end(other)
        b.ret(b.call(cg.extern("strerror", ir.FunctionType(I8P, [I32])), [f.args[0]]))
        return f.fn

    def _build_format(self):
        """
        i64 (قيمة الخطأ، مخزن، سعته): الخطأ كله نصاً منتهياً بصفر: «الاسم: الرسالة (رقم النظام ن: وصفه) ← السبب: ...»؛
        وخطأ كُتب فوق سياقه: «الاسم (السياق لم يعد متاحاً)».
        """
        cg = self.cg
        f = FnBuilder(cg, "_meem_error_format", I64, [I32, I8P, I64])
        b = f.b
        errval, buf, cap = f.args
        at = f.var(I64, I64(0))
        cur = f.var(I32, errval)
        depth = f.var(I32, I32(0))
        memcpy = cg.extern("memcpy", ir.FunctionType(I8P, [I8P, I8P, I64]))
        strlen = cg.extern("strlen", ir.FunctionType(I64, [I8P]))
        num = b.bitcast(b.alloca(ir.ArrayType(I8, 24)), I8P)

        def put(text, length):
            room = b.sub(b.sub(cap, I64(1)), b.load(at))
            n = b.select(b.icmp_signed("<", length, room), length, room)
            n = b.select(b.icmp_signed("<", n, I64(0)), I64(0), n)
            b.call(memcpy, [b.gep(buf, [b.load(at)]), text, n])
            b.store(b.add(b.load(at), n), at)

        def put_c(text):
            ptr = cg.string_pool.get_global_string_ptr(b, text) if isinstance(text, str) else text
            put(ptr, b.call(strlen, [ptr]) if not isinstance(text, str) else I64(len(text.encode("utf-8"))))

        loop_bb = f.fn.append_basic_block("chain")
        done_bb = f.fn.append_basic_block("done")
        b.branch(loop_bb)
        b.position_at_end(loop_bb)
        value = b.load(cur)
        put_c(b.call(cg.error_name_fn(), [code_of(b, value)]))
        slot = b.call(self.function("slot"), [value])
        live_bb = f.fn.append_basic_block("live")
        dead_bb = f.fn.append_basic_block("dead")
        b.cbranch(b.icmp_unsigned("==", slot, ir.Constant(SLOT.as_pointer(), None)), dead_bb, live_bb)

        b.position_at_end(dead_bb)
        f.if_(b.icmp_unsigned("!=", handle_of(b, value), I32(0)), lambda: put_c(" (the context is no longer available)"))
        b.branch(done_bb)

        b.position_at_end(live_bb)
        length = b.zext(b.load(self.field(b, slot, 9)), I64)

        def message():
            put_c(": ")
            put(b.bitcast(self.field(b, slot, 11), I8P), length)
            f.if_(b.icmp_unsigned("!=", b.load(self.field(b, slot, 10)), I8(0)), lambda: put_c("…"))

        f.if_(b.icmp_signed(">", length, I64(0)), message)
        errno = b.load(self.field(b, slot, 3))

        def system():
            put_c(" (system number ")
            put(num, b.call(cg.runtime("int_text"), [b.sext(errno, I64), num]))
            put_c(": ")
            put_c(b.call(self.function("errno_text"), [errno]))
            put_c(")")

        f.if_(b.icmp_unsigned("!=", errno, I32(0)), system)
        cause = b.load(self.field(b, slot, 2))
        b.store(b.add(b.load(depth), I32(1)), depth)
        more_bb = f.fn.append_basic_block("cause")
        stop = b.or_(b.icmp_unsigned("==", cause, I32(0)), b.icmp_signed(">=", b.load(depth), I32(CHAIN_DEPTH)))
        b.cbranch(stop, done_bb, more_bb)
        b.position_at_end(more_bb)
        put_c(" ← ")
        b.store(cause, cur)
        b.branch(loop_bb)

        b.position_at_end(done_bb)
        b.store(I8(0), b.gep(buf, [b.load(at)]))
        b.ret(b.load(at))
        return f.fn

    def _build_number(self):
        """
        i32 (رمز، بايتات، طولها): سياق خطأ التحويل إلى عدد أو كسر: «النص» ليس عدداً، أو «النص» خارج المدى. النص يُقصّ
        إلى 60 بايتاً على حدّ حرف («…» بعده)، في المخزن الثابت بلا حجز (قرار المالك 2026-11-01).
        """
        cg = self.cg
        f = FnBuilder(cg, "_meem_error_number", I32, [I32, I8P, I64])
        b = f.b
        code, data, length = f.args
        errval = b.call(self.function("make"), [code, I32(0), I32(0)])
        pool = cg.string_pool
        append = self.function("append")

        def text(t):
            b.call(append, [errval, pool.get_global_string_ptr(b, t), I64(len(t.encode("utf-8")))])

        text("«")
        take = f.var(I64, b.select(b.icmp_signed("<", length, I64(60)), length, I64(60)))

        def back():
            b.store(b.sub(b.load(take), I64(1)), take)

        f.if_(b.icmp_signed("<", b.load(take), length), lambda: f.while_(
            lambda: b.and_(b.icmp_signed(">", b.load(take), I64(0)), b.icmp_unsigned(
                "==", b.and_(b.load(b.gep(data, [b.load(take)])), I8(0xC0)), I8(0x80))), back))
        b.call(append, [errval, data, b.load(take)])
        f.if_(b.icmp_signed("<", b.load(take), length), lambda: text("…"))
        out_of_range = b.icmp_unsigned("==", code, I32(lang_types.error_code("OutOfRange")))
        then_bb, else_bb, end_bb = (f.fn.append_basic_block(x) for x in ("range", "format", "number_end"))
        b.cbranch(out_of_range, then_bb, else_bb)
        b.position_at_end(then_bb)
        text("' is outside the range")
        b.branch(end_bb)
        b.position_at_end(else_bb)
        text("' is not a number")
        b.branch(end_bb)
        b.position_at_end(end_bb)
        b.ret(errval)
        return f.fn

    def _build_at(self):
        """
        i32 (قيمة الخطأ، الملف، السطر، الدالة، تتبّع؟): الخطأ بخانة (يُنشئها إن لم تكن)؛ أول موضع منشؤه، وما بعده يُضاف
        إلى المسار حين «تتبّع» (16 موضعاً، وما زاد يُعدّ).
        """
        f = FnBuilder(self.cg, "_meem_error_at", I32, [I32, I8P, I32, I8P, I32])
        b = f.b
        errval, file_name, line, func, trace = f.args
        value = f.var(I32, errval)
        null = ir.Constant(SLOT.as_pointer(), None)
        # 0.19.0: «لاشيء» (صفر) ليس خطأً، فلا خانة له ولا موضع: يرجع كما هو
        zero_bb, work_bb = f.fn.append_basic_block("at_nil"), f.fn.append_basic_block("at_work")
        b.cbranch(b.icmp_unsigned("==", errval, I32(0)), zero_bb, work_bb)
        b.position_at_end(zero_bb)
        b.ret(I32(0))
        b.position_at_end(work_bb)
        slot = b.call(self.function("slot"), [errval])

        def fresh():
            b.store(b.call(self.function("make"), [errval, I32(0), I32(0)]), value)

        f.if_(b.icmp_unsigned("==", slot, null), fresh)
        slot = b.call(self.function("slot"), [b.load(value)])
        origin_bb, step_bb, done_bb = (f.fn.append_basic_block(x) for x in ("origin", "step", "at_done"))
        b.cbranch(b.icmp_unsigned("==", b.load(self.field(b, slot, 5)), I32(0)), origin_bb, step_bb)
        b.position_at_end(origin_bb)
        b.store(file_name, self.field(b, slot, 4))
        b.store(line, self.field(b, slot, 5))
        b.store(func, self.field(b, slot, 6))
        b.branch(done_bb)
        b.position_at_end(step_bb)

        def record():
            n = b.load(self.field(b, slot, 7))

            def store():
                entry = b.gep(slot, [I32(0), I32(8), n])
                b.store(file_name, b.gep(entry, [I32(0), I32(0)]))
                b.store(line, b.gep(entry, [I32(0), I32(1)]))
                b.store(func, b.gep(entry, [I32(0), I32(2)]))

            f.if_(b.icmp_signed("<", n, I32(TRACE_DEPTH)), store)
            b.store(b.add(n, I32(1)), self.field(b, slot, 7))

        f.if_(b.icmp_unsigned("!=", trace, I32(0)), record)
        b.branch(done_bb)
        b.position_at_end(done_bb)
        b.ret(b.load(value))
        return f.fn

    def _build_trace_text(self):
        """i64 (قيمة الخطأ، مخزن، سعته): أسطر «نشأ في: ...» و«ثم: ...» بعد رسالة الخطأ الذي لم يُعالَج، أو لا شيء."""
        cg = self.cg
        f = FnBuilder(cg, "_meem_error_trace_text", I64, [I32, I8P, I64])
        b = f.b
        errval, buf, cap = f.args
        at = f.var(I64, I64(0))
        memcpy = cg.extern("memcpy", ir.FunctionType(I8P, [I8P, I8P, I64]))
        strlen = cg.extern("strlen", ir.FunctionType(I64, [I8P]))
        num = b.bitcast(b.alloca(ir.ArrayType(I8, 24)), I8P)

        def put(text, length):
            room = b.sub(b.sub(cap, I64(1)), b.load(at))
            n = b.select(b.icmp_signed("<", length, room), length, room)
            n = b.select(b.icmp_signed("<", n, I64(0)), I64(0), n)
            b.call(memcpy, [b.gep(buf, [b.load(at)]), text, n])
            b.store(b.add(b.load(at), n), at)

        def put_c(text):
            if isinstance(text, str):
                put(cg.string_pool.get_global_string_ptr(b, text), I64(len(text.encode("utf-8"))))
            else:
                put(text, b.call(strlen, [text]))

        def place(file_name, line, func):
            # «ملف:سطر (دالة)»، و«سطر ن» في برنامج من ملف واحد
            null = ir.Constant(I8P, None)
            named_bb, bare_bb, after_bb = (f.fn.append_basic_block(x) for x in ("named", "bare", "placed"))
            b.cbranch(b.icmp_unsigned("==", file_name, null), bare_bb, named_bb)
            b.position_at_end(named_bb)
            put_c(file_name)
            put_c(":")
            b.branch(after_bb)
            b.position_at_end(bare_bb)
            put_c("line ")
            b.branch(after_bb)
            b.position_at_end(after_bb)
            put(num, b.call(cg.runtime("int_text"), [b.sext(line, I64), num]))

            def with_func():
                put_c(" (")
                put_c(func)
                put_c(")")

            f.if_(b.icmp_unsigned("!=", func, null), with_func)

        slot = b.call(self.function("slot"), [errval])
        f.if_(b.icmp_unsigned("==", slot, ir.Constant(SLOT.as_pointer(), None)), lambda: b.ret(I64(0)))
        line = b.load(self.field(b, slot, 5))
        f.if_(b.icmp_signed("==", line, I32(0)), lambda: b.ret(I64(0)))
        put_c("\n  raised in: ")
        place(b.load(self.field(b, slot, 4)), line, b.load(self.field(b, slot, 6)))
        count = b.load(self.field(b, slot, 7))
        shown = b.select(b.icmp_signed("<", count, I32(TRACE_DEPTH)), count, I32(TRACE_DEPTH))

        def step(i):
            entry = b.gep(slot, [I32(0), I32(8), b.trunc(i, I32)])
            put_c("\n  then:      ")
            place(b.load(b.gep(entry, [I32(0), I32(0)])), b.load(b.gep(entry, [I32(0), I32(1)])),
                  b.load(b.gep(entry, [I32(0), I32(2)])))

        f.count_loop(b.sext(shown, I64), step)

        def more():
            put_c("\n  and ")
            put(num, b.call(cg.runtime("int_text"), [b.sext(b.sub(count, I32(TRACE_DEPTH)), I64), num]))
            put_c(" others")

        f.if_(b.icmp_signed(">", count, I32(TRACE_DEPTH)), more)
        b.store(I8(0), b.gep(buf, [b.load(at)]))
        b.ret(b.load(at))
        return f.fn

    # ------------------------------------------------------------------ ما يُستدعى من المولّد

    def format_with_trace(self, errval):
        """الخطأ كله ثم أسطر منشئه ومساره (لرسالة «خطأ لم يُعالَج»)."""
        cg = self.cg
        buf = cg.builder.bitcast(cg.alloca(ir.ArrayType(I8, FORMAT_BYTES * 2), name="unhandled_text"), I8P)
        b = cg.builder
        length = b.call(self.function("format"), [errval, buf, I64(FORMAT_BYTES)])
        more = b.call(self.function("trace_text"), [errval, b.gep(buf, [length]), I64(FORMAT_BYTES)])
        return buf, b.add(length, more)

    def on_failure(self, code, fill):
        """عند الفشل وحده (الرمز غير 0): قيمة خطأ بسياق يملؤه fill(قيمة_الخطأ)؛ وعند النجاح 0 كما هو."""
        b = self.cg.builder
        start = b.block
        fn = start.function
        fail_bb, done_bb = fn.append_basic_block("context_fail"), fn.append_basic_block("context_done")
        b.cbranch(b.icmp_unsigned("!=", code, I32(0)), fail_bb, done_bb)
        b.position_at_end(fail_bb)
        errval = self.make(code)
        fill(errval)
        here = self.cg.builder.block
        self.cg.builder.branch(done_bb)
        b.position_at_end(done_bb)
        phi = b.phi(I32, name="context_code")
        phi.add_incoming(code, start)
        phi.add_incoming(errval, here)
        return phi

    def with_number_context(self, code, data, length):
        """الرمز كما هو عند النجاح (0)، وعند الفشل قيمة خطأ بسياقها (مسار الفشل وحده يدفع الكلفة)."""
        b = self.cg.builder
        start = b.block
        fn = start.function
        fail_bb, done_bb = fn.append_basic_block("number_error"), fn.append_basic_block("number_done")
        b.cbranch(b.icmp_unsigned("!=", code, I32(0)), fail_bb, done_bb)
        b.position_at_end(fail_bb)
        errval = b.call(self.function("number"), [code, data, length])
        b.branch(done_bb)
        b.position_at_end(done_bb)
        phi = b.phi(I32, name="number_code")
        phi.add_incoming(code, start)
        phi.add_incoming(errval, fail_bb)
        return phi

    def make(self, code, cause=None, errno=None):
        b = self.cg.builder
        return b.call(self.function("make"), [code, cause if cause is not None else I32(0),
                                              errno if errno is not None else I32(0)])

    def append(self, errval, data, length):
        self.cg.builder.call(self.function("append"), [errval, data, length])

    def append_text(self, errval, text):
        """نص ثابت يُلحق بالرسالة."""
        cg = self.cg
        self.append(errval, cg.string_pool.get_global_string_ptr(cg.builder, text), I64(len(text.encode("utf-8"))))

    def append_value(self, errval, val, vtype, node):
        """قيمة مفردة تُلحق بالرسالة كما تطبعها اطبع (مع ...)."""
        cg = self.cg
        b = cg.builder
        strlen = cg.extern("strlen", ir.FunctionType(I64, [I8P]))
        if vtype == "str":
            data, length = cg.printable_str(val)
            self.append(errval, data, length)
            return
        if vtype == "int":
            buf = b.bitcast(cg.alloca(ir.ArrayType(I8, 24), name="err_int"), I8P)
            self.append(errval, buf, b.call(cg.runtime("int_text"), [val, buf]))
            return
        if vtype == "error":
            text = b.call(cg.error_name_fn(), [code_of(b, val)])
        elif lang_types.is_enum(vtype):
            text = b.call(cg.enum_name_fn(vtype[1]), [val])
        elif vtype == "float":
            text = cg.float_text(val)
        elif vtype == "bool":
            text = cg.get_bool_str_ptr(val)
        elif vtype == "char":
            text = cg.get_char_str_ptr(val)
        else:
            raise cg.error(f"the type '{type_to_arabic(vtype)}' cannot be attached to the error's message", node)
        self.append(errval, text, b.call(strlen, [text]))

    def errno_of(self, errval):
        b = self.cg.builder
        slot = b.call(self.function("slot"), [errval])
        null = b.icmp_unsigned("==", slot, ir.Constant(SLOT.as_pointer(), None))
        safe = b.select(null, b.gep(self.ring, [I32(0), I32(0)]), slot)
        return b.select(null, I32(0), b.load(self.field(b, safe, 3)))

    def cause_of(self, errval):
        b = self.cg.builder
        slot = b.call(self.function("slot"), [errval])
        null = b.icmp_unsigned("==", slot, ir.Constant(SLOT.as_pointer(), None))
        safe = b.select(null, b.gep(self.ring, [I32(0), I32(0)]), slot)
        return b.select(null, I32(0), b.load(self.field(b, safe, 2)))

    def format(self, errval):
        """(النص المنتهي بصفر، طوله) في مخزن على المكدس."""
        cg = self.cg
        buf = cg.builder.bitcast(cg.alloca(ir.ArrayType(I8, FORMAT_BYTES), name="error_text"), I8P)
        length = cg.builder.call(self.function("format"), [errval, buf, I64(FORMAT_BYTES)])
        return buf, length

    def message_view(self, errval):
        """(بايتات رسالة هذا الخطأ وحده، طولها): طول 0 إن لم تكن أو لم يعد السياق متاحاً."""
        b = self.cg.builder
        slot = b.call(self.function("slot"), [errval])
        null = b.icmp_unsigned("==", slot, ir.Constant(SLOT.as_pointer(), None))
        safe = b.select(null, b.gep(self.ring, [I32(0), I32(0)]), slot)
        length = b.select(null, I64(0), b.zext(b.load(self.field(b, safe, 9)), I64))
        return b.bitcast(self.field(b, safe, 11), I8P), length


def runtime(cg):
    if getattr(cg, "_error_context", None) is None:
        cg._error_context = ErrorContextRuntime(cg)
    return cg._error_context


# ===================================================================
#  المدمجات: رسالة، سبب، رقم_النظام، اسم_الخطأ (منذ 0.11.0)
# ===================================================================

def _require_error(an, node, t, what):
    if t not in ("error", UNKNOWN):
        an.raise_error(f"'{node.name}' takes an error value but '{type_to_arabic(t)}' was found", node.args[0],
                       hint=f"{what}: the  err  of  value, err = f()  (a value of type error?)")


@register
class ErrorMessage(Builtin):
    names = ("message",)
    usage = "message(e[, allocator])"
    summary = ("a copy of the error's message (what followed 'with' when it was made) as text from "
               "the allocator, or nil when it has no message or its context was overwritten (since "
               "0.12.0; it used to be an empty string). An empty message is nil too")
    returns = ("opt", "str")
    returns_label = "str?"
    takes_allocator = True

    def check(self, an, node, arg_types):
        _require_error(an, node, arg_types[0], "the message of an error value")

    def emit(self, cg, node):
        errval, _ = cg.eval_expr(node.args[0])
        data, length = runtime(cg).message_view(errval)
        b = cg.builder
        fn = b.block.function
        some_bb, none_bb, done_bb = (fn.append_basic_block(x) for x in ("message_some", "message_none", "message_done"))
        b.cbranch(b.icmp_unsigned("!=", length, I64(0)), some_bb, none_bb)
        b.position_at_end(some_bb)
        text = cg.with_string_allocator(node, lambda: cg.copy_to_string(data, length))     # لا حجز بلا رسالة
        some_end = cg.builder.block
        cg.builder.branch(done_bb)
        b = cg.builder
        b.position_at_end(none_bb)
        b.branch(done_bb)
        b.position_at_end(done_bb)
        phi = b.phi(text.type)
        phi.add_incoming(text, some_end)
        phi.add_incoming(cg.opt_none(("opt", "str")), none_bb)
        return phi, ("opt", "str")


@register
class ErrorCause(Builtin):
    names = ("cause",)
    usage = "cause(e)"
    summary = "the earlier error that caused this one (after \"from\" when it was made), or nil"
    returns = ("opt", "error")
    returns_label = "error?"
    pure = True

    def check(self, an, node, arg_types):
        _require_error(an, node, arg_types[0], "the cause of an error value")

    def emit(self, cg, node):
        errval, _ = cg.eval_expr(node.args[0])
        b = cg.builder
        cause = runtime(cg).cause_of(errval)
        t = ("opt", "error")
        some = cg.opt_wrap(cause, t)
        return b.select(b.icmp_unsigned("==", cause, I32(0)), cg.opt_none(t), some), t


@register
class ErrorSystemNumber(Builtin):
    names = ("errno",)
    usage = "errno(e)"
    summary = "the system error number (errno) carried by the error, or 0"
    returns = "int"
    pure = True

    def check(self, an, node, arg_types):
        _require_error(an, node, arg_types[0], "the system number of an error value")

    def emit(self, cg, node):
        errval, _ = cg.eval_expr(node.args[0])
        return cg.builder.sext(runtime(cg).errno_of(errval), I64), "int"


@register
class ErrorName(Builtin):
    names = ("error_name",)
    usage = "error_name(e)"
    summary = "the error's name alone as text (without its message and cause), with no allocation: for a map key or a comparison"
    returns = "str"
    pure = True

    def check(self, an, node, arg_types):
        _require_error(an, node, arg_types[0], "the name of an error value")

    def emit(self, cg, node):
        errval, _ = cg.eval_expr(node.args[0])
        b = cg.builder
        text = b.call(cg.error_name_fn(), [code_of(b, errval)])
        length = b.call(cg.extern("strlen", ir.FunctionType(I64, [I8P])), [text])
        view = b.insert_value(b.insert_value(ir.Constant(STR_TYPE, None), text, 0), length, 1)
        return view, "str"
