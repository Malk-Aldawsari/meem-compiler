# my_compiler/allocators.py
"""
المخصصات (docs/manual-memory.md، القسم 2.1؛ المرحلة 1 من 0.7.0): المخصص قيمة من النوع «مخصص» تُمرَّر صراحة،
وكل حجز يأخذ مخصصاً، والمتروك منه هو «الافتراضي».

    النظام                 مخصص النظام: malloc وfree.
    الافتراضي              مخصص البرنامج: النظام في التشغيل العادي، وكاشف حوله مع --debug-mem.
    ساحة(الاصل)            تأخذ كتلاً من أصلها وتحجز منها بتحريك موضع؛ حرر منفرداً لا يفعل شيئاً، و اعد(س) يعيد كل
                           كتلها إلى الأصل دفعة واحدة.
    كاشف(الاصل)            يلفّ أصلاً ويسجّل كل كتلة: التحرير المزدوج، والتحرير بمخصص غير الذي حجز، وما لم يُحرَّر
                           (يُبلَّغ عند اعد أو عند نهاية البرنامج).
    اعد(م)                 ينهي ساحة أو كاشفاً: استعماله بعدها خطأ تشغيل. النظام والافتراضي لا يُعادان.

المخصص في الكود المولَّد مؤشر (i8*) إلى حالة وقت التشغيل STATE. الحجز بمخصص يمرّ بـ _meem_alloc، والتحرير بـ
_meem_free (يرجع رمزاً: 0 تم، 1 تحرير مزدوج، 2 مخصص غير الذي حجز، 3 مخصص أُعيد). ما يعرف المولّد أنه الافتراضي
(وسيط متروك، أو الاسم «الافتراضي») يبقى على مسار جديد/حرر القائم بلا تغيير.

رأس الكتلة (64 بايتاً قبل ما يراه البرنامج) هو رأس كشف الخانات نفسه (codegen.MEM_HEADER)، ويُكتب حين تُتتبَّع
الكتلة: دائماً في الكاشف، ولكل المخصصات مع --debug-mem. في وضع الكشف لا تُعاد ذاكرة إلى النظام (حجر)، فالرأس
يبقى شاهداً على تحرير الكتلة.

قرارات مؤقتة (docs/manual-memory.md، القسم 9): حالة المخصص تُحجز بـ calloc؛ حالة الساحة والمخزن الثابت تعود مع
اعد في التشغيل العادي، وتبقى محجورة مع --debug-mem (فاستعمالها بعد اعد خطأ يُكشف)، وحالة الكاشف تبقى (سجل التقرير)؛
والكاشف في التشغيل العادي يحجر ما يُحرَّر ولا يعيده إلى أصله.
"""

from llvmlite import ir

from .builtin_funcs import Builtin, register
from .lang_types import type_to_arabic

I8 = ir.IntType(8)
I32 = ir.IntType(32)
I1 = ir.IntType(1)
I64 = ir.IntType(64)
I8P = I8.as_pointer()
VOID = ir.VoidType()

# أصناف المخصص
KIND_DEAD, KIND_SYSTEM, KIND_ARENA, KIND_FIXED, KIND_DETECTOR = 0, 1, 2, 3, 4
FLAG_DEFAULT = 1                # المخصص الافتراضي للبرنامج: لا يُعاد، وما لم يُحرَّر منه معلومة لا إنذار

# حالة المخصص:
#   0 الصنف i64، 1 الأصل i8*، 2 الكتلة الجارية (للساحة) i8*، 3 المستعمل منها i64، 4 سعتها i64،
#   5 الكتل الحية i64، 6 بايتاتها i64 (يليان بعضهما: عدّاد الرأس يشير إلى 5)، 7 التالي في سجل المبلَّغ عنها i8*،
#   8 أول الكتل المتتبَّعة i8*، 9 سطر الإنشاء i32، 10 الأعلام i32، 11 ملف الإنشاء i8*
STATE = ir.LiteralStructType([I64, I8P, I8P, I64, I64, I64, I64, I8P, I8P, I32, I32, I8P])
STATE_BYTES = 88
ARENA_CHUNK_HEAD = 16           # كتلة الساحة: { التالية i8*، سعتها i64 } ثم ما يُحجز منها
ARENA_FIRST_CHUNK = 512          # ساحة قصيرة العمر (لكل دورة) لا تصفّر أكثر مما تحتاج؛ الكتل تتضاعف
ARENA_MAX_CHUNK = 1 << 26
REPORT_MAX_SITES = 256          # مواضع الحجز التي يُفصَّل ما لم يُحرَّر منها (0.13.0: كلها عملياً؛ ما زاد سطر واحد)

# رموز _meem_free و _meem_release
FREE_OK, FREE_DOUBLE, FREE_WRONG_ALLOCATOR, FREE_DEAD, RELEASE_FORBIDDEN = 0, 1, 2, 3, 4

ALLOCATOR_CONSTANTS = ("system", "default")


# وضع الكشف (0.10.0): ما يُحرَّر يُملأ بهذا البايت (والرأس يبقى شاهداً): قراءة لم يفحصها الكاشف ترى نفايات ظاهرة
# (0xDF ليس بايت UTF-8 صالحاً بادئاً) لا البيانات القديمة سليمة، فلا يختفي الخطأ تحت الكاشف
FREED_FILL = 0xDF
NO_FILL = -1                    # سطر «التحرير» لقطعة ساحة تعود إلى أصلها: لا تُملأ (_build_free)


def fill_freed(cg, b, ptr, size):
    b.call(cg.extern("memset", ir.FunctionType(I8P, [I8P, I32, I64])), [ptr, I32(FREED_FILL), size])


def field(b, state, index):
    return b.gep(state, [I32(0), I32(index)])


def as_state(b, value):
    return b.bitcast(value, STATE.as_pointer())


class AllocatorRuntime:
    """دوال وقت التشغيل وحالاته العامة لبرنامج واحد، تُولَّد عند أول حاجة (cg.allocators())."""

    def __init__(self, cg):
        self.cg = cg
        self.debug = cg.debug_mem
        module = cg.module
        self.system = ir.GlobalVariable(module, STATE, name="_meem_system")
        self.system.linkage = "internal"
        zero_state = lambda kind, flags, parent, reg_next: ir.Constant(STATE, [
            I64(kind), parent, ir.Constant(I8P, None), I64(0), I64(0), I64(0), I64(0), reg_next,
            ir.Constant(I8P, None), I32(0), I32(flags), ir.Constant(I8P, None)])
        null = ir.Constant(I8P, None)
        if self.debug:
            # الافتراضي كاشف حول النظام؛ والسجل: الافتراضي ثم النظام (ما حُجز من النظام صراحة إنذار)
            self.system.initializer = zero_state(KIND_SYSTEM, 0, null, null)
            self.default = ir.GlobalVariable(module, STATE, name="_meem_default")
            self.default.linkage = "internal"
            self.default.initializer = zero_state(KIND_DETECTOR, FLAG_DEFAULT, self.system.bitcast(I8P),
                                                  self.system.bitcast(I8P))
            head = self.default.bitcast(I8P)
        else:
            self.system.initializer = zero_state(KIND_SYSTEM, FLAG_DEFAULT, null, null)
            self.default = self.system
            head = null
        self.registry = ir.GlobalVariable(module, I8P, name="_meem_allocators")
        self.registry.linkage = "internal"
        self.registry.initializer = head
        self.fns = {}

    # ------------------------------------------------------------ القيم
    def system_value(self):
        return self.system.bitcast(I8P)

    def default_value(self):
        return self.default.bitcast(I8P)

    # ------------------------------------------------------------ أدوات البناء
    def _fn(self, name, ret, args):
        fn = ir.Function(self.cg.module, ir.FunctionType(ret, args), name=name)
        fn.linkage = "internal"
        return fn

    def function(self, name):
        if name not in self.fns:
            builders = {
                "alloc_raw": self._build_alloc_raw, "alloc": self._build_alloc, "free_raw": self._build_free_raw,
                "free": self._build_free, "new": self._build_new, "release": self._build_release,
                "report_one": self._build_report_one, "report": self._build_report,
            }
            # التصريح أولاً ثم الجسم: الدوال يستدعي بعضها بعضاً (الساحة تحجز كتلها من أصلها بـ alloc)
            signatures = {
                "alloc_raw": (I8P, [I8P, I64]), "alloc": (I8P, [I8P, I64, I32, I8P]), "free_raw": (VOID, [I8P, I8P]),
                "free": (I32, [I8P, I8P, I32, I8P]), "new": (I8P, [I64, I8P, I32, I8P]), "release": (I32, [I8P, I32, I8P]),
                "report_one": (VOID, [I8P]), "report": (I64, []),
            }
            ret, args = signatures[name]
            fn = self.fns[name] = self._fn(f"_meem_alloc_{name}", ret, args)
            builders[name](fn)
        return self.fns[name]

    def _tracked(self, b, state):
        """
        هل تُكتب رؤوس كتل هذا المخصص؟ للكاشف دائماً، ولغيره في وضع الكشف، إلا المخزن الثابت: سعته يحددها البرنامج،
        والرأس (64 بايتاً لكل كتلة) يغيّرها، فيفشل في وضع الكشف ما ينجح في غيره.
        """
        kind = b.load(field(b, state, 0))
        if self.debug:
            return b.icmp_unsigned("!=", kind, I64(KIND_FIXED))
        return b.icmp_unsigned("==", kind, I64(KIND_DETECTOR))

    def _calloc(self):
        return self.cg.extern("calloc", ir.FunctionType(I8P, [I64, I64]))

    # ------------------------------------------------------------ الحجز
    def _build_alloc_raw(self, fn):
        """بايتات مصفَّرة بمحاذاة 16 من مخصص، بلا رأس؛ لاشيء عند الفشل أو لمخصص أُعيد."""
        state_raw, n = fn.args
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        state = as_state(b, state_raw)
        size = b.and_(b.add(n, I64(15)), I64(~15))
        size = b.select(b.icmp_unsigned("==", size, I64(0)), I64(16), size)
        kind = b.load(field(b, state, 0))
        system_bb, arena_bb, detector_bb, fixed_bb, fail_bb = (fn.append_basic_block(x) for x in
                                                               ("system", "arena", "detector", "fixed", "fail"))
        switch = b.switch(kind, fail_bb)
        switch.add_case(I64(KIND_SYSTEM), system_bb)
        switch.add_case(I64(KIND_ARENA), arena_bb)
        switch.add_case(I64(KIND_DETECTOR), detector_bb)
        switch.add_case(I64(KIND_FIXED), fixed_bb)

        # المخزن الثابت: بالتتابع من البايتات المعطاة بمحاذاة 16، ولاشيء حين تمتلئ؛ وما يُعطى يُصفَّر
        b.position_at_end(fixed_bb)
        base = b.ptrtoint(b.load(field(b, state, 2)), I64)
        start = b.and_(b.add(b.add(base, b.load(field(b, state, 3))), I64(15)), I64(~15))
        end = b.add(start, size)
        room_bb = fn.append_basic_block("room")
        b.cbranch(b.icmp_unsigned(">", end, b.add(base, b.load(field(b, state, 4)))), fail_bb, room_bb)
        b.position_at_end(room_bb)
        b.store(b.sub(end, base), field(b, state, 3))
        given = b.inttoptr(start, I8P)
        b.call(self.cg.extern("memset", ir.FunctionType(I8P, [I8P, I32, I64])), [given, I32(0), size])
        b.ret(given)

        b.position_at_end(system_bb)
        b.ret(b.call(self._calloc(), [I64(1), size]))

        b.position_at_end(detector_bb)
        b.ret(b.call(fn, [b.load(field(b, state, 1)), n]))

        # الساحة: من الكتلة الجارية، أو كتلة جديدة من الأصل (ضعف السابقة، بين 4 ك.ب و64 م.ب، أو قدر الطلب)
        b.position_at_end(arena_bb)
        chunk = b.load(field(b, state, 2))
        used = b.load(field(b, state, 3))
        cap = b.load(field(b, state, 4))
        fits = b.and_(b.icmp_unsigned("!=", chunk, ir.Constant(I8P, None)),
                      b.icmp_unsigned("<=", b.add(used, size), cap))
        take_bb, grow_bb = fn.append_basic_block("take"), fn.append_basic_block("grow")
        b.cbranch(fits, take_bb, grow_bb)

        b.position_at_end(grow_bb)
        doubled = b.select(b.icmp_unsigned("==", cap, I64(0)), I64(ARENA_FIRST_CHUNK), b.mul(cap, I64(2)))
        doubled = b.select(b.icmp_unsigned(">", doubled, I64(ARENA_MAX_CHUNK)), I64(ARENA_MAX_CHUNK), doubled)
        new_cap = b.select(b.icmp_unsigned(">", size, doubled), size, doubled)
        # كتلة الساحة تُنسب في تقرير الأصل إلى سطر إنشاء الساحة
        fresh = b.call(self.function("alloc"), [b.load(field(b, state, 1)), b.add(new_cap, I64(ARENA_CHUNK_HEAD)),
                                                b.load(field(b, state, 9)), b.load(field(b, state, 11))])
        got_bb = fn.append_basic_block("got")
        b.cbranch(b.icmp_unsigned("==", fresh, ir.Constant(I8P, None)), fail_bb, got_bb)
        b.position_at_end(got_bb)
        head = b.bitcast(fresh, I8P.as_pointer())
        b.store(chunk, head)
        b.store(new_cap, b.bitcast(b.gep(fresh, [I64(8)]), I64.as_pointer()))
        b.store(fresh, field(b, state, 2))
        b.store(I64(0), field(b, state, 3))
        b.store(new_cap, field(b, state, 4))
        b.branch(take_bb)

        b.position_at_end(take_bb)
        chunk = b.load(field(b, state, 2))
        used = b.load(field(b, state, 3))
        b.store(b.add(used, size), field(b, state, 3))
        b.ret(b.gep(chunk, [b.add(used, I64(ARENA_CHUNK_HEAD))]))

        b.position_at_end(fail_bb)
        b.ret(ir.Constant(I8P, None))

    def _where(self, b, line, file_name):
        """
        موضع الحجز أو التحرير في الرأس: المعطى، وإن كان صفراً (حجز أو إعادة داخلية: نسخة مفتاح قاموس، نمو قائمة)
        فسطر الجملة الجارية وملفها اللذان يسجّلهما وضع الكشف (رسالة «بعد التحرير» بموضع لا «السطر 0»).
        """
        if not self.debug:
            return line, file_name
        where = self.cg.rc_debug_globals()
        unknown = b.icmp_signed("==", line, I32(0))
        return b.select(unknown, b.load(where["line"]), line), b.select(unknown, b.load(where["file"]), file_name)

    def _build_alloc(self, fn):
        """بايتات مصفَّرة من مخصص لما يراه البرنامج، برأس كشف إن كانت تُتتبَّع؛ لاشيء عند الفشل."""
        state_raw, n, line, file_name = fn.args
        cg = self.cg
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        state = as_state(b, state_raw)
        tracked_bb, plain_bb = fn.append_basic_block("tracked"), fn.append_basic_block("plain")
        b.cbranch(self._tracked(b, state), tracked_bb, plain_bb)

        b.position_at_end(plain_bb)
        b.ret(b.call(self.function("alloc_raw"), [state_raw, n]))

        b.position_at_end(tracked_bb)
        raw = b.call(self.function("alloc_raw"), [state_raw, b.add(n, I64(cg.MEM_HEADER_BYTES))])
        ok_bb, fail_bb = fn.append_basic_block("ok"), fn.append_basic_block("fail")
        b.cbranch(b.icmp_unsigned("==", raw, ir.Constant(I8P, None)), fail_bb, ok_bb)
        b.position_at_end(fail_bb)
        b.ret(ir.Constant(I8P, None))
        b.position_at_end(ok_bb)
        header = b.bitcast(raw, cg.MEM_HEADER.as_pointer())
        h = lambda index: b.gep(header, [I32(0), I32(index)])
        b.store(I64(cg.MEM_LIVE), h(0))
        b.store(field(b, state, 5), h(1))
        line_at, file_at = self._where(b, line, file_name)
        b.store(line_at, h(2))
        b.store(I32(0), h(3))
        b.store(file_at, h(4))
        # موضع النداء الجاري (0.13.0): سجل {سطر، ملف} لآخر نداء دالة مستخدم، في خانة ملف التحرير ما دامت الكتلة حية
        b.store(b.load(cg.mem_call_site_global()), h(5))
        b.store(n, h(6))
        b.store(state_raw, h(7))
        b.store(b.load(field(b, state, 8)), h(8))
        b.store(raw, field(b, state, 8))
        b.store(b.add(b.load(field(b, state, 5)), I64(1)), field(b, state, 5))
        b.store(b.add(b.load(field(b, state, 6)), n), field(b, state, 6))
        b.ret(b.gep(raw, [I64(cg.MEM_HEADER_BYTES)]))

    # ------------------------------------------------------------ التحرير
    def _build_free_raw(self, fn):
        """يعيد بايتات بلا رأس إلى مخصص: النظام يعيدها، والكاشف إلى أصله، والساحة لا شيء."""
        state_raw, raw = fn.args
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        state = as_state(b, state_raw)
        kind = b.load(field(b, state, 0))
        system_bb, detector_bb, done_bb = (fn.append_basic_block(x) for x in ("system", "detector", "done"))
        switch = b.switch(kind, done_bb)
        switch.add_case(I64(KIND_SYSTEM), system_bb)
        switch.add_case(I64(KIND_DETECTOR), detector_bb)
        b.position_at_end(system_bb)
        if not self.debug:              # وضع الكشف لا يعيد ذاكرة (حجر)
            b.call(self.cg.extern("free", ir.FunctionType(VOID, [I8P])), [raw])
        b.ret_void()
        b.position_at_end(detector_bb)
        b.call(fn, [b.load(field(b, state, 1)), raw])
        b.ret_void()
        b.position_at_end(done_bb)
        b.ret_void()

    def _build_free(self, fn):
        """حرر(ص, م): يفحص الكتلة إن كانت تُتتبَّع ويعلّمها محرَّرة، ثم يعيدها. يرجع رمز النتيجة."""
        state_raw, ptr, line, file_name = fn.args
        cg = self.cg
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        state = as_state(b, state_raw)
        live_bb, dead_bb = fn.append_basic_block("live"), fn.append_basic_block("dead")
        b.cbranch(b.icmp_unsigned("==", b.load(field(b, state, 0)), I64(KIND_DEAD)), dead_bb, live_bb)
        b.position_at_end(dead_bb)
        b.ret(I32(FREE_DEAD))

        b.position_at_end(live_bb)
        tracked_bb, plain_bb = fn.append_basic_block("tracked"), fn.append_basic_block("plain")
        b.cbranch(self._tracked(b, state), tracked_bb, plain_bb)
        b.position_at_end(plain_bb)
        b.call(self.function("free_raw"), [state_raw, ptr])
        b.ret(I32(FREE_OK))

        b.position_at_end(tracked_bb)
        raw = b.gep(ptr, [I64(-cg.MEM_HEADER_BYTES)])
        header = b.bitcast(raw, cg.MEM_HEADER.as_pointer())
        h = lambda index: b.gep(header, [I32(0), I32(index)])
        double_bb, check_owner_bb = fn.append_basic_block("double"), fn.append_basic_block("owner")
        b.cbranch(b.icmp_unsigned("!=", b.load(h(0)), I64(cg.MEM_LIVE)), double_bb, check_owner_bb)
        b.position_at_end(double_bb)
        b.ret(I32(FREE_DOUBLE))

        b.position_at_end(check_owner_bb)
        owner = b.load(h(7))
        is_default = b.icmp_unsigned("!=", b.and_(b.load(field(b, state, 10)), I32(FLAG_DEFAULT)), I32(0))
        # خانة جديد() بلا مخصص (مالكها لاشيء) تُحرَّر بالافتراضي
        owner_ok = b.or_(b.icmp_unsigned("==", owner, state_raw),
                         b.and_(b.icmp_unsigned("==", owner, ir.Constant(I8P, None)), is_default))
        wrong_bb, mark_bb = fn.append_basic_block("wrong"), fn.append_basic_block("mark")
        b.cbranch(owner_ok, mark_bb, wrong_bb)
        b.position_at_end(wrong_bb)
        b.ret(I32(FREE_WRONG_ALLOCATOR))

        b.position_at_end(mark_bb)
        b.store(I64(cg.MEM_FREED), h(0))
        line_at, file_at = self._where(b, line, file_name)
        b.store(line_at, h(3))
        b.store(file_at, h(5))
        counter = b.load(h(1))
        b.store(b.sub(b.load(counter), I64(1)), counter)
        bytes_bb, after_bb = fn.append_basic_block("bytes"), fn.append_basic_block("after")
        b.cbranch(b.icmp_unsigned("!=", owner, ir.Constant(I8P, None)), bytes_bb, after_bb)
        b.position_at_end(bytes_bb)
        held = b.gep(counter, [I64(1)])     # بايتات المخصص تلي عدد كتله الحية
        b.store(b.sub(b.load(held), b.load(h(6))), held)
        b.branch(after_bb)
        b.position_at_end(after_bb)
        if self.debug:
            # قطعة ساحة تعود إلى أصلها (السطر NO_FILL) لا تُملأ: كتلها مُلئت واحدة واحدة ورؤوسها شاهدة بمواضعها
            fill_bb, quiet_bb = fn.append_basic_block("fill"), fn.append_basic_block("quiet")
            b.cbranch(b.icmp_signed("==", line, I32(NO_FILL)), quiet_bb, fill_bb)
            b.position_at_end(fill_bb)
            fill_freed(cg, b, ptr, b.load(h(6)))
            b.branch(quiet_bb)
            b.position_at_end(quiet_bb)
            b.ret(I32(FREE_OK))             # حجر: الذاكرة لا تُعاد في وضع الكشف
        else:
            keep_bb, give_bb = fn.append_basic_block("keep"), fn.append_basic_block("give")
            b.cbranch(b.icmp_unsigned("==", b.load(field(b, state, 0)), I64(KIND_DETECTOR)), keep_bb, give_bb)
            b.position_at_end(keep_bb)
            b.ret(I32(FREE_OK))             # الكاشف يحجر ما حُرّر
            b.position_at_end(give_bb)
            b.call(self.function("free_raw"), [state_raw, raw])
            b.ret(I32(FREE_OK))

    # ------------------------------------------------------------ الإنشاء والإعادة
    def _build_new(self, fn):
        """حالة مخصص جديد من صنف وأصل (ساحة، كاشف)؛ الكاشف يُضاف إلى سجل ما يُبلَّغ عنه عند النهاية."""
        kind, parent, line, file_name = fn.args
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        raw = b.call(self._calloc(), [I64(1), I64(STATE_BYTES)])
        ok_bb, fail_bb = fn.append_basic_block("ok"), fn.append_basic_block("fail")
        b.cbranch(b.icmp_unsigned("==", raw, ir.Constant(I8P, None)), fail_bb, ok_bb)
        b.position_at_end(fail_bb)
        b.ret(raw)
        b.position_at_end(ok_bb)
        state = as_state(b, raw)
        b.store(kind, field(b, state, 0))
        b.store(parent, field(b, state, 1))
        b.store(line, field(b, state, 9))
        b.store(file_name, field(b, state, 11))
        register_bb, done_bb = fn.append_basic_block("register"), fn.append_basic_block("done")
        b.cbranch(b.icmp_unsigned("==", kind, I64(KIND_DETECTOR)), register_bb, done_bb)
        b.position_at_end(register_bb)
        b.store(b.load(self.registry), field(b, state, 7))
        b.store(raw, self.registry)
        b.branch(done_bb)
        b.position_at_end(done_bb)
        b.ret(raw)

    def _build_release(self, fn):
        """اعد(م): الساحة تعيد كتلها إلى أصلها، والكاشف يبلّغ عما لم يُحرَّر؛ ثم يصير المخصص معاداً."""
        state_raw, line, file_name = fn.args
        cg = self.cg
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        state = as_state(b, state_raw)
        kind = b.load(field(b, state, 0))
        dead_bb, check_bb = fn.append_basic_block("dead"), fn.append_basic_block("check")
        b.cbranch(b.icmp_unsigned("==", kind, I64(KIND_DEAD)), dead_bb, check_bb)
        b.position_at_end(dead_bb)
        b.ret(I32(FREE_DEAD))

        b.position_at_end(check_bb)
        forbidden = b.or_(b.icmp_unsigned("==", kind, I64(KIND_SYSTEM)),
                          b.icmp_unsigned("!=", b.and_(b.load(field(b, state, 10)), I32(FLAG_DEFAULT)), I32(0)))
        forbid_bb, go_bb = fn.append_basic_block("forbid"), fn.append_basic_block("go")
        b.cbranch(forbidden, forbid_bb, go_bb)
        b.position_at_end(forbid_bb)
        b.ret(I32(RELEASE_FORBIDDEN))

        b.position_at_end(go_bb)
        arena_bb, detector_bb, done_bb = (fn.append_basic_block(x) for x in ("arena", "detector", "done"))
        switch = b.switch(kind, done_bb)
        switch.add_case(I64(KIND_ARENA), arena_bb)
        switch.add_case(I64(KIND_DETECTOR), detector_bb)

        b.position_at_end(arena_bb)
        cursor = b.alloca(I8P)
        if self.debug:
            # وضع الكشف: كل كتلة حُجزت من الساحة تُعلَّم محرَّرة عند اعد، فاستعمالها بعده خطأ تشغيل
            b.store(b.load(field(b, state, 8)), cursor)
            mark_cond, mark_body, mark_done = (fn.append_basic_block(x) for x in ("mark_cond", "mark_body", "mark_done"))
            b.branch(mark_cond)
            b.position_at_end(mark_cond)
            block = b.load(cursor)
            b.cbranch(b.icmp_unsigned("==", block, ir.Constant(I8P, None)), mark_done, mark_body)
            b.position_at_end(mark_body)
            header = b.bitcast(block, cg.MEM_HEADER.as_pointer())
            h = lambda index: b.gep(header, [I32(0), I32(index)])
            b.store(b.load(h(8)), cursor)
            live_block = b.icmp_unsigned("==", b.load(h(0)), I64(cg.MEM_LIVE))
            stamp_bb = fn.append_basic_block("stamp")
            b.cbranch(live_block, stamp_bb, mark_cond)
            b.position_at_end(stamp_bb)
            b.store(I64(cg.MEM_FREED), h(0))
            b.store(line, h(3))
            b.store(file_name, h(5))
            fill_freed(cg, b, b.gep(block, [I64(cg.MEM_HEADER_BYTES)]), b.load(h(6)))
            b.branch(mark_cond)
            b.position_at_end(mark_done)
        b.store(b.load(field(b, state, 2)), cursor)
        cond_bb, body_bb = fn.append_basic_block("chunk_cond"), fn.append_basic_block("chunk_body")
        b.branch(cond_bb)
        b.position_at_end(cond_bb)
        current = b.load(cursor)
        b.cbranch(b.icmp_unsigned("==", current, ir.Constant(I8P, None)), done_bb, body_bb)
        b.position_at_end(body_bb)
        b.store(b.load(b.bitcast(current, I8P.as_pointer())), cursor)
        b.call(self.function("free"), [b.load(field(b, state, 1)), current, I32(NO_FILL), ir.Constant(I8P, None)])
        b.branch(cond_bb)

        b.position_at_end(detector_bb)
        b.call(self.function("report_one"), [state_raw])
        b.branch(done_bb)

        b.position_at_end(done_bb)
        if not self.debug:
            # التشغيل العادي: حالة الساحة والمخزن الثابت تعود مع اعد (ساحة لكل دورة لا تسرّب حالتها؛ القياس في
            # docs/migration-log.md). الحجز منها بعد اعد سلوك غير معرَّف هنا، ويكشفه --debug-mem حيث تبقى الحالة
            # محجورة. الكاشف يبقى: هو في سجل التقرير.
            free_bb, keep_bb = fn.append_basic_block("state_free"), fn.append_basic_block("state_keep")
            kind_now = b.load(field(b, state, 0))
            b.cbranch(b.or_(b.icmp_unsigned("==", kind_now, I64(KIND_ARENA)),
                            b.icmp_unsigned("==", kind_now, I64(KIND_FIXED))), free_bb, keep_bb)
            b.position_at_end(free_bb)
            b.call(cg.extern("free", ir.FunctionType(VOID, [I8P])), [state_raw])
            b.ret(I32(FREE_OK))
            b.position_at_end(keep_bb)
        b.store(I64(KIND_DEAD), field(b, state, 0))
        b.store(ir.Constant(I8P, None), field(b, state, 2))
        b.ret(I32(FREE_OK))

    # ------------------------------------------------------------ التقرير
    def _build_report_one(self, fn):
        """ما لم يُحرَّر من مخصص متتبَّع (على stderr): الافتراضي معلومة، وغيره إنذار؛ وأول الكتل بمواضعها."""
        (state_raw,) = fn.args
        cg = self.cg
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        text = lambda t: cg.string_pool.get_global_string_ptr(b, t)
        state = as_state(b, state_raw)
        live = b.load(field(b, state, 5))
        some_bb, done_bb = fn.append_basic_block("some"), fn.append_basic_block("done")
        b.cbranch(b.icmp_signed(">", live, I64(0)), some_bb, done_bb)
        b.position_at_end(some_bb)
        cg.target.flush_output(cg, b)
        held = b.load(field(b, state, 6))
        flags = b.load(field(b, state, 10))
        kind = b.load(field(b, state, 0))
        default_bb, system_bb, detector_bb, list_bb = (fn.append_basic_block(x) for x in
                                                       ("default", "system", "detector", "list"))
        is_default = b.icmp_unsigned("!=", b.and_(flags, I32(FLAG_DEFAULT)), I32(0))
        other_bb = fn.append_basic_block("other")
        b.cbranch(is_default, default_bb, other_bb)
        b.position_at_end(other_bb)
        b.cbranch(b.icmp_unsigned("==", kind, I64(KIND_SYSTEM)), system_bb, detector_bb)

        b.position_at_end(default_bb)
        cg.target.error_printf(cg, b, [text("[memory] note: blocks not freed from default: %lld (%lld bytes), "
                                            "returned to the system at exit\n"), live, held])
        b.branch(list_bb)
        b.position_at_end(system_bb)
        cg.target.error_printf(cg, b, [text("[memory] alert: blocks not freed from system: %lld (%lld bytes)\n"),
                                       live, held])
        b.branch(list_bb)
        b.position_at_end(detector_bb)
        cg.target.error_printf(cg, b, [text("[memory] alert: blocks not freed from the tracker made on line %d: "
                                            "%lld (%lld bytes)\n"), b.load(field(b, state, 9)), live, held])
        b.branch(list_bb)

        # الكتل الحية مجمَّعة بموضع حجزها (منذ 0.8.0، التخفيف هـ): لكل سطر عددها وحجمها، الأكبر أولاً، وما زاد على
        # REPORT_MAX_SITES موضعاً يُجمع في سطر واحد. وللافتراضي تلميح خاتمه حرر إن تكرر حجز في سطر (حلقة في الغالب).
        b.position_at_end(list_bb)
        slots = REPORT_MAX_SITES
        lines = b.alloca(ir.ArrayType(I32, slots))
        files = b.alloca(ir.ArrayType(I8P, slots))
        counts = b.alloca(ir.ArrayType(I64, slots))
        sizes = b.alloca(ir.ArrayType(I64, slots))
        calls = b.alloca(ir.ArrayType(I8P, slots))      # سجل موضع النداء (codegen.call_site_record) أو لاشيء
        used, rest_count, rest_bytes, cursor, k, best, repeated = (b.alloca(t) for t in
                                                                   (I64, I64, I64, I8P, I64, I64, I1))
        for var, init in ((used, I64(0)), (rest_count, I64(0)), (rest_bytes, I64(0)), (repeated, ir.Constant(I1, 0))):
            b.store(init, var)
        at = lambda arr, index: b.gep(arr, [I32(0), index])
        b.store(b.load(field(b, state, 8)), cursor)

        def block(name):
            return fn.append_basic_block(name)

        cond_bb, body_bb, live_bb, find_bb, scan_bb, match_bb, miss_bb, new_bb, full_bb, step_bb, group_done = (
            block(x) for x in ("cond", "body", "live", "find", "scan", "match", "miss", "new", "full", "step",
                               "grouped"))
        b.branch(cond_bb)
        b.position_at_end(cond_bb)
        current = b.load(cursor)
        b.cbranch(b.icmp_unsigned("==", current, ir.Constant(I8P, None)), group_done, body_bb)
        b.position_at_end(body_bb)
        header = b.bitcast(current, cg.MEM_HEADER.as_pointer())
        h = lambda index: b.gep(header, [I32(0), I32(index)])
        b.store(b.load(h(8)), cursor)
        b.cbranch(b.icmp_unsigned("==", b.load(h(0)), I64(cg.MEM_LIVE)), live_bb, cond_bb)
        b.position_at_end(live_bb)
        line, file_name, size, call = b.load(h(2)), b.load(h(4)), b.load(h(6)), b.load(h(5))
        b.store(I64(0), k)
        b.branch(find_bb)
        b.position_at_end(find_bb)
        b.cbranch(b.icmp_signed("<", b.load(k), b.load(used)), scan_bb, miss_bb)
        b.position_at_end(scan_bb)
        index = b.load(k)
        same = b.and_(b.and_(b.icmp_signed("==", b.load(at(lines, index)), line),
                             b.icmp_unsigned("==", b.load(at(files, index)), file_name)),
                      b.icmp_unsigned("==", b.load(at(calls, index)), call))
        b.store(b.add(index, I64(1)), k)
        b.cbranch(same, match_bb, find_bb)
        b.position_at_end(match_bb)
        found = b.sub(b.load(k), I64(1))
        b.store(b.add(b.load(at(counts, found)), I64(1)), at(counts, found))
        b.store(b.add(b.load(at(sizes, found)), size), at(sizes, found))
        b.store(ir.Constant(I1, 1), repeated)
        b.branch(step_bb)
        b.position_at_end(miss_bb)
        b.cbranch(b.icmp_signed("<", b.load(used), I64(slots)), new_bb, full_bb)
        b.position_at_end(new_bb)
        fresh = b.load(used)
        b.store(line, at(lines, fresh))
        b.store(file_name, at(files, fresh))
        b.store(call, at(calls, fresh))
        b.store(I64(1), at(counts, fresh))
        b.store(size, at(sizes, fresh))
        b.store(b.add(fresh, I64(1)), used)
        b.branch(step_bb)
        b.position_at_end(full_bb)
        b.store(b.add(b.load(rest_count), I64(1)), rest_count)
        b.store(b.add(b.load(rest_bytes), size), rest_bytes)
        b.branch(step_bb)
        b.position_at_end(step_bb)
        b.branch(cond_bb)

        # الطباعة: في كل دورة أكبر موضع لم يُطبع (حجمه -1 بعد طبعه)
        b.position_at_end(group_done)
        pick_bb, pick_scan, pick_next, pick_done, print_bb, rest_bb, hint_bb = (
            block(x) for x in ("pick", "pick_scan", "pick_next", "pick_done", "print", "rest", "hint"))
        b.branch(pick_bb)
        b.position_at_end(pick_bb)
        b.store(I64(-1), best)
        b.store(I64(0), k)
        b.branch(pick_scan)
        b.position_at_end(pick_scan)
        b.cbranch(b.icmp_signed("<", b.load(k), b.load(used)), pick_next, pick_done)
        b.position_at_end(pick_next)
        index = b.load(k)
        current = b.load(best)
        none_yet = b.icmp_signed("<", current, I64(0))
        # IR لا يختصر: يُقرأ حجم الأفضل بفهرس صالح دائماً (0 قبل أي اختيار)، ثم يُهمل إن لم يكن اختيار
        best_size = b.load(at(sizes, b.select(none_yet, I64(0), current)))
        better = b.and_(b.icmp_signed(">=", b.load(at(sizes, index)), I64(0)),
                        b.or_(none_yet, b.icmp_signed(">", b.load(at(sizes, index)), best_size)))
        b.store(b.select(better, index, b.load(best)), best)
        b.store(b.add(index, I64(1)), k)
        b.branch(pick_scan)
        b.position_at_end(pick_done)
        b.cbranch(b.icmp_signed("<", b.load(best), I64(0)), rest_bb, print_bb)
        b.position_at_end(print_bb)
        chosen = b.load(best)
        self._print_site(b, fn, b.load(at(lines, chosen)), b.load(at(files, chosen)), b.load(at(counts, chosen)),
                         b.load(at(sizes, chosen)), b.load(at(calls, chosen)))
        b.store(I64(-1), at(sizes, chosen))
        b.branch(pick_bb)
        b.position_at_end(rest_bb)
        others_bb, after_others = block("others"), block("after_others")
        b.cbranch(b.icmp_signed(">", b.load(rest_count), I64(0)), others_bb, after_others)
        b.position_at_end(others_bb)
        cg.target.error_printf(cg, b, [text("  and other places: ")])
        self._print_blocks(b, fn, b.load(rest_count), " (%lld byte)\n", [b.load(rest_bytes)])
        b.branch(after_others)
        b.position_at_end(after_others)
        b.cbranch(b.and_(is_default, b.load(repeated)), hint_bb, done_bb)
        b.position_at_end(hint_bb)
        cg.target.error_printf(cg, b, [text("  hint: a repeated allocation on one line (a loop, most likely) is returned with  closure free(...)  "
                                            "right after it is made, or with an arena for the stage\n")])
        b.branch(done_bb)

        b.position_at_end(done_bb)
        b.ret_void()

    def _print_site(self, b, fn, line, file_name, count, size, call=None):
        """
        سطر موضع في التقرير: «سطر س: ن كتلة، ح بايت»، بعدد الكتل بصيغته العربية، ومع الملف إن كان؛ ومنذ 0.13.0 بموضع
        النداء الذي حجز فيه إن كان الحجز داخل دالة مستخدم: «سطر 3 (نداء من سطر 14): ...».
        """
        cg = self.cg
        text = lambda t: cg.string_pool.get_global_string_ptr(b, t)
        named_bb, bare_bb, counted_bb = (fn.append_basic_block(x) for x in ("site_named", "site_bare", "site_count"))
        b.cbranch(b.icmp_unsigned("==", file_name, ir.Constant(I8P, None)), bare_bb, named_bb)
        b.position_at_end(bare_bb)
        cg.target.error_printf(cg, b, [text("  line %d"), line])
        b.branch(counted_bb)
        b.position_at_end(named_bb)
        cg.target.error_printf(cg, b, [text("  %s, line %d"), file_name, line])
        b.branch(counted_bb)
        b.position_at_end(counted_bb)
        if call is not None:
            via_bb, via_named, via_bare, after_bb = (fn.append_basic_block(x) for x in
                                                     ("site_call", "call_named", "call_bare", "site_tail"))
            b.cbranch(b.icmp_unsigned("==", call, ir.Constant(I8P, None)), after_bb, via_bb)
            b.position_at_end(via_bb)
            record = b.bitcast(call, cg.CALL_SITE.as_pointer())
            call_line = b.load(b.gep(record, [I32(0), I32(0)]))
            call_file = b.load(b.gep(record, [I32(0), I32(1)]))
            # الملف يُذكر إن اختلف عن ملف الحجز (برنامج من عدة ملفات)
            b.cbranch(b.or_(b.icmp_unsigned("==", call_file, ir.Constant(I8P, None)),
                            b.icmp_unsigned("==", call_file, file_name)), via_bare, via_named)
            b.position_at_end(via_bare)
            cg.target.error_printf(cg, b, [text(" (called from line %d)"), call_line])
            b.branch(after_bb)
            b.position_at_end(via_named)
            cg.target.error_printf(cg, b, [text(" (called from %s, line %d)"), call_file, call_line])
            b.branch(after_bb)
            b.position_at_end(after_bb)
        cg.target.error_printf(cg, b, [text(": ")])
        self._print_blocks(b, fn, count, ", %lld bytes\n", [size])

    def _print_blocks(self, b, fn, count, tail, tail_args):
        """«ن كتلة» بصيغة العدد العربية (كتلة واحدة، كتلتان، 3–10 كتل، 11 فما فوق كتلة) ثم ذيل printf بوسائطه."""
        cg = self.cg
        text = lambda t: cg.string_pool.get_global_string_ptr(b, t)
        one, two, few, many, end = (fn.append_basic_block(x) for x in ("one", "two", "few", "many", "count_end"))
        switch = b.switch(count, many)
        switch.add_case(I64(1), one)
        switch.add_case(I64(2), two)
        for n in range(3, 11):
            switch.add_case(I64(n), few)
        for block, form in ((one, "one block"), (two, "two blocks"), (few, "%lld blocks"), (many, "%lld blocks")):
            b.position_at_end(block)
            args = [text(form + tail)] + ([count] if "%" in form else []) + list(tail_args)
            cg.target.error_printf(cg, b, args)
            b.branch(end)
        b.position_at_end(end)

    def _build_report(self, fn):
        """عند النهاية الطبيعية للبرنامج: تقرير كل مخصص في السجل لم يُعَد."""
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        cursor = b.alloca(I8P)
        total = b.alloca(I64)
        b.store(I64(0), total)
        b.store(b.load(self.registry), cursor)
        cond_bb, body_bb, done_bb = (fn.append_basic_block(x) for x in ("cond", "body", "done"))
        b.branch(cond_bb)
        b.position_at_end(cond_bb)
        current = b.load(cursor)
        b.cbranch(b.icmp_unsigned("==", current, ir.Constant(I8P, None)), done_bb, body_bb)
        b.position_at_end(body_bb)
        state = as_state(b, current)
        b.store(b.load(field(b, state, 7)), cursor)
        report_bb = fn.append_basic_block("report")
        kind = b.load(field(b, state, 0))
        skip = b.icmp_unsigned("==", kind, I64(KIND_DEAD))
        if not self.cg.mem_report:
            # الكاشف الافتراضي في التشغيل المباشر (0.10.0) بلا تقرير: يُبلَّغ عن كاشف(...) كتبه البرنامج وحده، كما
            # في التشغيل بلا كشف؛ والافتراضي والنظام والساحات مع --debug-mem
            is_default = b.icmp_unsigned("!=", b.and_(b.load(field(b, state, 10)), I32(FLAG_DEFAULT)), I32(0))
            skip = b.or_(skip, b.or_(b.icmp_unsigned("!=", kind, I64(KIND_DETECTOR)), is_default))
        b.cbranch(skip, cond_bb, report_bb)
        b.position_at_end(report_bb)
        b.store(b.add(b.load(total), b.load(field(b, state, 5))), total)
        b.call(self.function("report_one"), [current])
        b.branch(cond_bb)
        b.position_at_end(done_bb)
        b.ret(b.load(total))      # الكتل الحية فيما بُلّغ عنه (--debug-mem=fail)

    # ------------------------------------------------------------ ما يولّده المولّد عند الاستعمال
    def require_live(self, allocator, node, what):
        """خطأ تشغيل إن كان المخصص قد أُعيد بـ اعد."""
        cg = self.cg
        b = cg.builder
        kind = b.load(field(b, as_state(b, allocator), 0))
        cg.emit_runtime_error_if(b.icmp_unsigned("==", kind, I64(KIND_DEAD)), node,
                                 f"{what} from an allocator that was ended with 'reset'")

    def create(self, kind, node):
        """ساحة(الاصل) أو كاشف(الاصل): حالة جديدة فوق الأصل المعطى."""
        cg = self.cg
        parent, _ = cg.eval_expr(node.args[0])
        self.require_live(parent, node, "creating an allocator")
        b = cg.builder
        state = b.call(self.function("new"), [I64(kind), parent, *cg.site(node)])
        cg.emit_runtime_error_if(b.icmp_unsigned("==", state, ir.Constant(I8P, None)), node,
                                 "out of memory: could not create the allocator")
        return state

    def create_fixed(self, node):
        """مخزن_ثابت(شريحة[بايت]): مخصص يحجز من بايتات الشريحة وحدها، بلا نظام."""
        cg = self.cg
        piece, _ = cg.eval_expr(node.args[0])
        b = cg.builder
        data = b.bitcast(b.load(b.gep(piece, [I32(0), I32(0)])), I8P)
        length = b.load(b.gep(piece, [I32(0), I32(1)]))
        state_raw = b.call(self.function("new"), [I64(KIND_FIXED), ir.Constant(I8P, None),
                                                  *cg.site(node)])
        cg.emit_runtime_error_if(b.icmp_unsigned("==", state_raw, ir.Constant(I8P, None)), node,
                                 "out of memory: could not create the allocator")
        b = cg.builder
        state = as_state(b, state_raw)
        b.store(data, field(b, state, 2))
        b.store(length, field(b, state, 4))
        return state_raw

    def allocate(self, allocator, size, node):
        """حجز size بايتاً مصفَّرة من مخصص (قيمته i8*)، مع خطأ تشغيل عند الفشل."""
        cg = self.cg
        self.require_live(allocator, node, "an allocation")
        b = cg.builder
        raw = b.call(self.function("alloc"), [allocator, size, *cg.site(node)])
        cg.emit_runtime_error_if(b.icmp_unsigned("==", raw, ir.Constant(I8P, None)), node,
                                 "out of memory: could not allocate %lld bytes from the allocator", [size])
        return raw

    def free(self, allocator, ptr, node):
        """تحرير كتلة بمخصص صريح، مع خطأ تشغيل لكل رمز فشل."""
        cg = self.cg
        b = cg.builder
        status = b.call(self.function("free"), [allocator, b.bitcast(ptr, I8P), *cg.site(node)])
        for code, message in ((FREE_DOUBLE, "a double free: the slot was already freed"),
                              (FREE_WRONG_ALLOCATOR, "freeing with an allocator other than the one that allocated the slot"),
                              (FREE_DEAD, "freeing with an allocator that was ended with 'reset'")):
            cg.emit_runtime_error_if(cg.builder.icmp_unsigned("==", status, I32(code)), node, message)


def is_default_allocator(node):
    """هل الوسيط هو المخصص الافتراضي كما يُعرف عند الترجمة (وسيط متروك، أو الاسم «الافتراضي»)؟"""
    from .ast_nodes import DefaultAllocatorNode
    return node is None or isinstance(node, DefaultAllocatorNode) or getattr(node, "sem_allocator_const", None) == "default"


def require_allocator(an, arg_type, node, what):
    if arg_type != "allocator":
        an.raise_error(f"{what} is an allocator (of type 'allocator'), not '{type_to_arabic(arg_type)}'", node,
                       hint="the allocators: system, default, arena(parent), tracker(parent), fixed_buffer(slice).")


@register
class Arena(Builtin):
    names = ("arena",)
    usage = "arena(parent)"
    summary = "an allocator that takes blocks from its parent and allocates from them in sequence; reset(a) returns them all at once (free alone returns nothing)"
    returns = "allocator"
    min_args = max_args = 1

    def check(self, an, node, arg_types):
        require_allocator(an, arg_types[0], node.args[0], "the arena's parent")

    def emit(self, cg, node):
        return cg.allocators().create(KIND_ARENA, node), "allocator"


@register
class Detector(Builtin):
    names = ("tracker",)
    usage = "tracker(parent)"
    summary = "an allocator that wraps its parent and records every block: it catches a double free and a free with another allocator, and reports whatever was not freed at reset or at the end of the program"
    returns = "allocator"
    min_args = max_args = 1

    def check(self, an, node, arg_types):
        require_allocator(an, arg_types[0], node.args[0], "the tracker's parent")

    def emit(self, cg, node):
        return cg.allocators().create(KIND_DETECTOR, node), "allocator"


@register
class FixedBuffer(Builtin):
    names = ("fixed_buffer",)
    usage = "fixed_buffer(byte_slice)"
    summary = "an allocator that allocates in sequence from the bytes of a given slice, with no system call; allocating from it after it fills is a runtime error (or error.OutOfMemory with try_alloc). free on it returns nothing"
    returns = "allocator"
    min_args = max_args = 1

    def check(self, an, node, arg_types):
        if arg_types[0] != ("slice", "u8"):
            an.raise_error(f"'fixed_buffer' takes a slice[byte], not '{type_to_arabic(arg_types[0])}'", node.args[0],
                           hint="like:  a = fixed_buffer(alloc(byte, 4096))")

    def emit(self, cg, node):
        return cg.allocators().create_fixed(node), "allocator"


@register
class Release(Builtin):
    names = ("reset",)
    usage = "reset(allocator)"
    summary = "ends an arena (returning all of its blocks to its parent) or a tracker (reporting whatever was not freed); the allocator is not used afterwards"
    min_args = max_args = 1

    def check(self, an, node, arg_types):
        require_allocator(an, arg_types[0], node.args[0], "the argument of 'reset'")

    def emit(self, cg, node):
        runtime = cg.allocators()
        allocator, _ = cg.eval_expr(node.args[0])
        b = cg.builder
        status = b.call(runtime.function("release"), [allocator, *cg.site(node)])
        cg.emit_runtime_error_if(b.icmp_unsigned("==", status, I32(FREE_DEAD)), node,
                                 "the allocator was already ended with 'reset'")
        cg.emit_runtime_error_if(cg.builder.icmp_unsigned("==", status, I32(RELEASE_FORBIDDEN)), node,
                                 "system and default are not reset: 'reset' is for an arena and a tracker")
        return None, "void"
