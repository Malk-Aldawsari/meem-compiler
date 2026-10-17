# my_compiler/runtime_lib.py
"""
دوال وقت التشغيل المساعدة (نصوص ونسخ حاويات)، مولَّدة كـ LLVM IR عند أول حاجة إليها.

تُطلب من مولّد الكود بالاسم:  cg.runtime("str_slice")  ونسخ الحاويات بـ  cg.copy_fn(النوع).
النصوص UTF-8 منتهية بصفر؛ الفهارس والأطوال في واجهة اللغة بعدد الأحرف لا البايتات،
لذلك تمرّ دوال الفهرسة والقص عبر _utf8_offset لتحويل فهرس الحرف إلى إزاحة بايتات.
"""

from llvmlite import ir

from .values import get_llvm_type, STR_TYPE

I1 = ir.IntType(1)
I8 = ir.IntType(8)
I32 = ir.IntType(32)
I64 = ir.IntType(64)
I8P = I8.as_pointer()
DOUBLE = ir.DoubleType()
VOID = ir.VoidType()


def compile_fast(fn):
    """
    دالة مسار بطيء (إعادة ذاكرة، حذف، تقرير): تُترجم بلا تحسين. LLVM يصرف على تحسين كل دالة زمناً ثابتاً،
    وهذه الدوال كثيرة (واحدة لكل نوع حاوية) وقليلة الأثر على زمن التنفيذ؛ فتركها يقصّر زمن الترجمة.
    """
    fn.attributes.add("noinline")
    fn.attributes.add("optnone")
    return fn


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


# ===================================================================
#  القيم المُدارة (نص، قائمة، قاموس): رأس قبل ما يراه البرنامج (انظر docs/refcount.md، الباب 4)
#
#      [رأس الكشف 48 بايت، في --debug-mem وحده] [طول البايتات i64، للنص وحده] [العدّاد i64] [الجسم...]
#                                                                                          ^ القيمة
#  العدّاد دائماً في البايتات الثمانية قبل الجسم. النص الحرفيّ خالد: رأسه ثابت في الصورة وعدّاده
#  RC_IMMORTAL: عدد كبير لا يبلغ الصفر مهما زاد ونقص، فلا يُحرَّر ولا يُوسَّع في مكانه، ولا رأس كشف له.
#  (عدّاده يُزاد ويُنقص كغيره: المسار السريع بلا فحص خاص به؛ فرأسه قابل للكتابة.)
# ===================================================================

RC_IMMORTAL = 1 << 62                  # عدّاد النص الحرفيّ عند البدء
RC_IMMORTAL_FLOOR = 1 << 61            # كل عدّاد فوقه نص حرفيّ (2^61 تخلياً لا تقع)
RC_HEAD_STR = 16                       # طول + عدّاد
RC_HEAD_BOX = 8                        # عدّاد (قائمة، قاموس)
RC_KIND_STR, RC_KIND_LIST, RC_KIND_DICT = 1, 2, 3
RC_KIND_NAMES = {RC_KIND_STR: "نص", RC_KIND_LIST: "قائمة", RC_KIND_DICT: "قاموس"}

# رأس الكشف: { الرقم السحري i64، السابق i8*، التالي i8*، ملف الإنشاء i8*، سطر الإنشاء i32، الصنف i32، حشو i64 }
RC_DEBUG = ir.LiteralStructType([I64, I8P, I8P, I8P, I32, I32, I64])
RC_DEBUG_BYTES = 48
RC_MAGIC_LIVE = 0x4D414E4147454421     # قيمة مُدارة حية
RC_MAGIC_DEAD = 0x4D414E4147454458     # قيمة حُرّرت (ذاكرتها محجورة في وضع الكشف)


def rc_slot(b, value):
    """موضع عدّاد قيمة مُدارة (مؤشرها إلى جسمها)."""
    return b.bitcast(b.gep(b.bitcast(value, I8P), [I64(-8)]), I64.as_pointer())


def str_len_slot(b, text):
    """موضع طول النص بالبايتات (بلا الصفر المنهي)."""
    return b.bitcast(b.gep(text, [I64(-RC_HEAD_STR)]), I64.as_pointer())


# البت الأعلى من خانة الطول: النص مُرِّر لدالة C (قد تحتفظ بعنوان بايتاته)، فلا يُوسَّع في مكانه أبداً
STR_FOREIGN = 1 << 63
STR_LEN_MASK = STR_FOREIGN - 1


def str_byte_len(b, text):
    return b.and_(b.load(str_len_slot(b, text)), I64(STR_LEN_MASK))


def rc_debug_header(b, value, head_bytes):
    raw = b.gep(b.bitcast(value, I8P), [I64(-(head_bytes + RC_DEBUG_BYTES))])
    return b.bitcast(raw, RC_DEBUG.as_pointer())


def _build_rc_alloc(cg):
    """
    دالة الإنشاء الواحدة لكل قيمة مُدارة: (حجم الجسم، حجم الرأس، الصنف) -> مؤشر الجسم، وعدّاده 1.
    لا موضع آخر في الكود المولَّد يحجز نصاً أو رأس قائمة أو قاموس.
    """
    f = FnBuilder(cg, "_rc_alloc", I8P, [I64, I64, I32])
    b = f.b
    body, head, kind = f.args
    prefix = RC_DEBUG_BYTES if cg.debug_mem else 0
    raw = b.call(cg.malloc_fn, [b.add(b.add(body, head), I64(prefix))])
    if cg.debug_mem:
        cg.rc_debug_register(b, b.bitcast(raw, RC_DEBUG.as_pointer()), kind)
    value = b.gep(raw, [b.add(head, I64(prefix))])
    b.store(I64(1), rc_slot(b, value))
    b.ret(value)
    return f.fn


def rc_alloc(cg, b, body_bytes, head_bytes, kind):
    return b.call(cg.runtime("rc_alloc"), [body_bytes, I64(head_bytes), I32(kind)])


def _build_rc_report_sites(cg):
    """
    يطبع مواضع إنشاء القيم المُدارة الباقية، الأحدث أولاً: القيم المتتالية من الموضع والصنف نفسيهما
    سطر واحد بعددها، وعشرة أسطر على الأكثر.
    """
    f = FnBuilder(cg, "_rc_report_sites", VOID, [RC_DEBUG.as_pointer(), I64])
    compile_fast(f.fn)
    b = f.b
    head, live = f.args
    text = lambda t: cg.string_pool.get_global_string_ptr(b, t)
    null = ir.Constant(RC_DEBUG.as_pointer(), None)
    cur = f.var(RC_DEBUG.as_pointer(), head)
    lines = f.var(I64, I64(0))
    listed = f.var(I64, I64(0))
    run = f.var(I64, I64(0))
    limit = I64(10)
    field = lambda header, index: b.load(b.gep(header, [I32(0), I32(index)]))
    following = lambda header: b.bitcast(field(header, 2), RC_DEBUG.as_pointer())

    def more():
        return b.and_(b.icmp_unsigned("!=", b.load(cur), null), b.icmp_signed("<", b.load(lines), limit))

    def show():
        first = b.load(cur)
        b.store(I64(0), run)

        def same_site():
            here = b.load(cur)
            alive = b.icmp_unsigned("!=", here, null)
            # الحقول تُقرأ فقط إن بقيت قيمة: المقارنة على الأولى نفسها حين تنتهي القائمة
            probe = b.select(alive, here, first)
            same = b.and_(b.icmp_signed("==", field(probe, 4), field(first, 4)),
                          b.and_(b.icmp_signed("==", field(probe, 5), field(first, 5)),
                                 b.icmp_unsigned("==", field(probe, 3), field(first, 3))))
            return b.and_(alive, same)

        def advance():
            b.store(b.add(b.load(run), I64(1)), run)
            b.store(following(b.load(cur)), cur)

        f.while_(same_site, advance)
        kind = field(first, 5)
        name = b.select(b.icmp_signed("==", kind, I32(RC_KIND_STR)), text(RC_KIND_NAMES[RC_KIND_STR]),
                        b.select(b.icmp_signed("==", kind, I32(RC_KIND_LIST)), text(RC_KIND_NAMES[RC_KIND_LIST]),
                                 text(RC_KIND_NAMES[RC_KIND_DICT])))
        file_name = field(first, 3)
        with b.if_else(b.icmp_unsigned("!=", file_name, ir.Constant(I8P, None))) as (with_file, without):
            with with_file:
                cg.target.error_printf(cg, b, [text("  %s، سطر %d: %s × %lld\n"),
                                       file_name, field(first, 4), name, b.load(run)])
            with without:
                cg.target.error_printf(cg, b, [text("  سطر %d: %s × %lld\n"), field(first, 4), name, b.load(run)])
        b.store(b.add(b.load(lines), I64(1)), lines)
        b.store(b.add(b.load(listed), b.load(run)), listed)

    f.while_(more, show)
    rest = b.sub(live, b.load(listed))
    f.if_(b.icmp_signed(">", rest, I64(0)),
          lambda: cg.target.error_printf(cg, b, [text("  … و%lld أخرى\n"), rest]))
    b.ret_void()
    return f.fn


# ===================================================================
#  مخزن النص (0.7.0): النص قيمة { البايتات، الطول، المالك } لا تملك (values.STR_TYPE)؛ والمخزن الذي فيه
#  البايتات يُحجز من المخصص الافتراضي:
#      [السعة i64] [المستعمل i64] [البايتات... ثم صفر منهٍ]
#      ^ المالك (ما حجزه المخصص)         ^ أول البايتات
#  الصفر المنهي بعد المستعمل دائماً، فالنص الذي ينتهي حيث ينتهي المستعمل نص C صالح بلا نسخ (str_cstr).
#  الإلحاق في المكان آمن بلا عدّ: يكتب بعد المستعمل فقط، ولا يُلحق إلا نص تنتهي بايتاته حيث ينتهي المستعمل؛
#  وكل نص آخر في المخزن نفسه يرى بايتاته كما كانت (لا يُكتب داخل ما يراه).
# ===================================================================

STR_BUF_HEAD = 16


def str_cap_slot(b, owner):
    return b.bitcast(owner, I64.as_pointer())


def str_used_slot(b, owner):
    return b.bitcast(b.gep(owner, [I64(8)]), I64.as_pointer())


def str_buffer(cg, b, cap):
    """
    مخزن نص جديد بسعة cap بايتاً: يرجع المالك (المستعمل صفر). من «مخصص النص الجاري» إن ضبطه مدمج بمخصص صريح
    (cg.with_string_allocator)، وإلا من الافتراضي.
    """
    size = b.add(cap, I64(STR_BUF_HEAD + 1))
    current = b.load(cg.string_allocator_global())
    fn = b.block.function
    chosen_bb, default_bb, done_bb = (fn.append_basic_block(x) for x in ("str_chosen", "str_default", "str_owner"))
    b.cbranch(b.icmp_unsigned("!=", current, ir.Constant(I8P, None)), chosen_bb, default_bb)
    b.position_at_end(chosen_bb)
    runtime = cg.allocators()
    chosen = b.call(runtime.function("alloc"), [current, size, b.load(cg._str_allocator_line),
                                                b.load(cg._str_allocator_file)])
    chosen_end = b.block
    b.branch(done_bb)
    b.position_at_end(default_bb)
    if cg.debug_mem:
        # الموضع في التقرير: سطر الجملة الجارية وملفها (يسجّلهما وضع الكشف عند كل جملة)
        runtime = cg.allocators()
        where = cg.rc_debug_globals()
        owner = b.call(runtime.function("alloc"), [runtime.default_value(), size, b.load(where["line"]),
                                                   b.load(where["file"])])
    else:
        owner = b.call(cg.malloc_fn, [size])
    default_end = b.block
    b.branch(done_bb)
    b.position_at_end(done_bb)
    phi = b.phi(I8P, name="str_owner")
    phi.add_incoming(chosen, chosen_end)
    phi.add_incoming(owner, default_end)
    owner = phi
    b.store(cap, str_cap_slot(b, owner))
    b.store(I64(0), str_used_slot(b, owner))
    return owner


def _build_str_alloc(cg):
    """بايتات نص جديد طوله n (المحتوى يكتبه المستدعي): يرجع أول البايتات، والصفر المنهي في مكانه."""
    f = FnBuilder(cg, "_str_alloc", I8P, [I64])
    b = f.b
    n = f.args[0]
    owner = str_buffer(cg, b, n)
    b.store(n, str_used_slot(b, owner))
    text = b.gep(owner, [I64(STR_BUF_HEAD)])
    b.store(I8(0), b.gep(text, [n]))
    b.ret(text)
    return f.fn


def make_str(b, data, length, owner):
    value = b.insert_value(ir.Constant(STR_TYPE, None), data, 0)
    value = b.insert_value(value, length, 1)
    return b.insert_value(value, owner, 2)


def fresh_str(b, text):
    """قيمة النص لبايتات رجعت من _str_alloc (أو ما يبني عليها): طولها المستعمل ومالكها مخزنها."""
    owner = b.gep(text, [I64(-STR_BUF_HEAD)])
    return make_str(b, text, b.load(str_used_slot(b, owner)), owner)


def _build_str_cstr(cg):
    """
    نص C منتهٍ بصفر لقيمة نص: بايتاتها نفسها إن تلاها صفر (النص الحرفيّ، والمخزن الذي ينتهي فيه)، وإلا نسخة.
    قراءة البايت بعد الطول آمنة: كل نص بايتاته في نص حرفيّ أو مخزن نص أو نص C، وكلها تنتهي بصفر بعد ما يُرى منها.
    """
    f = FnBuilder(cg, "_str_cstr", I8P, [I8P, I64])
    b = f.b
    data, n = f.args
    f.if_(b.icmp_unsigned("==", data, ir.Constant(I8P, None)), lambda: b.ret(data))
    f.if_(b.icmp_unsigned("==", b.load(b.gep(data, [n])), I8(0)), lambda: b.ret(data))
    b.ret(_copy_bytes(cg, b, data, n))
    return f.fn


def _build_str_freeze(cg):
    """
    نص مُرِّر لدالة C قد تحتفظ بعنوان بايتاته (putenv): مخزنه لا يُلحق به في مكانه بعد اليوم (السعة تصير المستعمل)،
    فلا يُكتب فوق صفره المنهي ولا بعده. الإلحاق التالي ينسخ.
    """
    f = FnBuilder(cg, "_str_foreign", VOID, [STR_TYPE])
    b = f.b
    owner = b.extract_value(f.args[0], 2)
    f.if_(b.icmp_unsigned("!=", owner, ir.Constant(I8P, None)),
          lambda: b.store(b.load(str_used_slot(b, owner)), str_cap_slot(b, owner)))
    b.ret_void()
    return f.fn


def _build_str_append(cg):
    """
    مكان لـ extra بايتاً بعد نص (ن += ذيل): يرجع النص الأطول (البايتات الجديدة يكتبها المستدعي ثم الصفر). في
    المكان إن انتهت بايتاته حيث ينتهي المستعمل من مخزنه واتسعت السعة؛ وإلا مخزن جديد بضعف الطول المطلوب (فالإلحاق
    المتكرر خطّي)، والقديم يبقى لمن يراه.
    """
    f = FnBuilder(cg, "_str_append", STR_TYPE, [STR_TYPE, I64])
    b = f.b
    s, extra = f.args
    data, n, owner = b.extract_value(s, 0), b.extract_value(s, 1), b.extract_value(s, 2)
    total = b.add(n, extra)

    def in_place():
        used = b.load(str_used_slot(b, owner))
        at_end = b.icmp_unsigned("==", b.gep(data, [n]), b.gep(owner, [b.add(used, I64(STR_BUF_HEAD))]))
        fits = b.icmp_unsigned("<=", b.add(used, extra), b.load(str_cap_slot(b, owner)))

        def grow_here():
            b.store(b.add(used, extra), str_used_slot(b, owner))
            b.ret(make_str(b, data, total, owner))
        f.if_(b.and_(at_end, fits), grow_here)
    f.if_(b.icmp_unsigned("!=", owner, ir.Constant(I8P, None)), in_place)
    doubled = b.mul(total, I64(2))
    cap = b.select(b.icmp_unsigned("<", doubled, I64(32)), I64(32), doubled)
    fresh = str_buffer(cg, b, cap)
    b.store(total, str_used_slot(b, fresh))
    text = b.gep(fresh, [I64(STR_BUF_HEAD)])
    f.if_(b.icmp_unsigned("!=", data, ir.Constant(I8P, None)), lambda: b.call(_c(cg, "memcpy"), [text, data, n]))
    b.ret(make_str(b, text, total, fresh))
    return f.fn


def _rc_internal_error(cg, b, message):
    """خطأ في عدّ المراجع نفسه (لا في برنامج المستخدم): يظهر في وضع الكشف وحده."""
    text = cg.string_pool.get_global_string_ptr(b, "[خطأ داخلي في إدارة الذاكرة] سطر %d: " + message + "\n")
    cg.target.flush_output(cg, b)
    cg.target.error_printf(cg, b, [text, b.load(cg.rc_debug_globals()["line"])])
    cg.target.exit_process(cg, b, I32(1))
    b.unreachable()


def _rc_debug_guard(cg, b, value, head_bytes, what):
    """وضع الكشف: القيمة التي يُمسّ عدّادها يجب أن تكون حية (رأسها سليم وعدّادها موجب)."""
    magic = b.load(b.gep(rc_debug_header(b, value, head_bytes), [I32(0), I32(0)]))
    with b.if_then(b.icmp_unsigned("==", magic, I64(RC_MAGIC_DEAD))):
        _rc_internal_error(cg, b, f"{what} بعد تحريره (عدّاد المراجع نقص أكثر مما زاد)")
    with b.if_then(b.icmp_unsigned("!=", magic, I64(RC_MAGIC_LIVE))):
        _rc_internal_error(cg, b, f"{what} بلا رأس")
    with b.if_then(b.icmp_signed("<=", b.load(rc_slot(b, value)), I64(0))):
        _rc_internal_error(cg, b, f"{what} عدّاده غير موجب")


def emit_str_retain(cg, b, s):
    """المسار السريع لمرجع جديد لنص، مضمَّناً حيث يقف b: فحص لاشيء ثم زيادة."""
    with b.if_then(b.icmp_unsigned("!=", s, ir.Constant(I8P, None))):
        slot = rc_slot(b, s)
        count = b.load(slot)
        if cg.debug_mem:
            with b.if_then(b.icmp_signed("<", count, I64(RC_IMMORTAL_FLOOR))):
                _rc_debug_guard(cg, b, s, RC_HEAD_STR, "نص يُستعمل")
        b.store(b.add(count, I64(1)), slot)


def emit_str_release(cg, b, s):
    """المسار السريع لزوال مرجع لنص، مضمَّناً حيث يقف b؛ عند الصفر نداء لدالة الإعادة (المسار البطيء)."""
    with b.if_then(b.icmp_unsigned("!=", s, ir.Constant(I8P, None))):
        slot = rc_slot(b, s)
        count = b.load(slot)
        if cg.debug_mem:
            with b.if_then(b.icmp_signed("<", count, I64(RC_IMMORTAL_FLOOR))):
                _rc_debug_guard(cg, b, s, RC_HEAD_STR, "نص يُتخلى عنه")
        left = b.sub(count, I64(1))
        b.store(left, slot)
        with b.if_then(b.icmp_signed("<=", left, I64(0))):
            b.call(cg.runtime("str_free"), [s])


def emit_box_retain(cg, b, box):
    """المسار السريع لمرجع جديد لقائمة أو قاموس (المؤشر إلى رأسه، i8*)، مضمَّناً حيث يقف b."""
    with b.if_then(b.icmp_unsigned("!=", box, ir.Constant(I8P, None))):
        if cg.debug_mem:
            _rc_debug_guard(cg, b, box, RC_HEAD_BOX, "حاوية تُستعمل")
        slot = rc_slot(b, box)
        b.store(b.add(b.load(slot), I64(1)), slot)


def emit_box_release(cg, b, box, free_fn):
    """المسار السريع لزوال مرجع لحاوية؛ عند الصفر تُسلَّم لقائمة العمل مع دالة إعادتها (المسار البطيء)."""
    with b.if_then(b.icmp_unsigned("!=", box, ir.Constant(I8P, None))):
        if cg.debug_mem:
            _rc_debug_guard(cg, b, box, RC_HEAD_BOX, "حاوية يُتخلى عنها")
        slot = rc_slot(b, box)
        left = b.sub(b.load(slot), I64(1))
        b.store(left, slot)
        with b.if_then(b.icmp_signed("<=", left, I64(0))):
            b.call(cg.runtime("box_dead"), [box, free_fn])


def _build_str_free(cg):
    """يعيد ذاكرة نص بلغ عدّاده الصفر (في وضع الكشف تُحجر ويُعلَّم رأسه)."""
    f = FnBuilder(cg, "_str_free", VOID, [I8P])
    compile_fast(f.fn)
    rc_free(cg, f.b, f.args[0], RC_HEAD_STR, RC_KIND_STR)
    f.b.ret_void()
    return f.fn


def _build_str_retain(cg):
    """مرجع جديد لنص: عدّاده يزيد."""
    f = FnBuilder(cg, "_str_retain", VOID, [I8P])
    emit_str_retain(cg, f.b, f.args[0])
    f.b.ret_void()
    return f.fn


def _build_str_release(cg):
    """زوال مرجع لنص: عدّاده ينقص، وعند الصفر تُعاد ذاكرته."""
    f = FnBuilder(cg, "_str_release", VOID, [I8P])
    emit_str_release(cg, f.b, f.args[0])
    f.b.ret_void()
    return f.fn


def rc_free(cg, b, value, head_bytes, kind):
    """يعيد ذاكرة قيمة مُدارة بلغ عدّادها الصفر (المحتوى تخلى عنه المستدعي قبل ذلك)."""
    if cg.debug_mem:
        cg.rc_debug_retire(b, rc_debug_header(b, value, head_bytes), I32(kind))
        return
    raw = b.gep(b.bitcast(value, I8P), [I64(-head_bytes)])
    b.call(cg.extern("free", ir.FunctionType(VOID, [I8P])), [raw])


# الدوال المشتركة التالية نداء واحد لكل إسناد أو تخلٍّ، والمسار السريع للعدّاد مضمَّن فيها (لا نداء داخل نداء)

def _build_str_assign(cg):
    """إسناد نص إلى موضع قائم: مرجع للجديد ثم تخلٍّ عن القديم (بهذا الترتيب، فيصح إسناد الموضع إلى نفسه)."""
    f = FnBuilder(cg, "_str_assign", VOID, [I8P.as_pointer(), I8P])
    b = f.b
    slot, value = f.args
    emit_str_retain(cg, b, value)
    old = b.load(slot)
    b.store(value, slot)
    emit_str_release(cg, b, old)
    b.ret_void()
    return f.fn


def _build_str_move(cg):
    """إسناد نص مملوك (+1) إلى موضع قائم: الموضع يأخذ مرجعه نفسه (نقل بلا زيادة)، ثم تخلٍّ عن القديم."""
    f = FnBuilder(cg, "_str_move", VOID, [I8P.as_pointer(), I8P])
    b = f.b
    slot, value = f.args
    old = b.load(slot)
    b.store(value, slot)
    emit_str_release(cg, b, old)
    b.ret_void()
    return f.fn


def _build_str_foreign(cg):
    """
    يعلّم نصاً بأنه مُرِّر لدالة C. C قد تحتفظ بعنوان بايتاته (مؤشر داخلي)، والإلحاق في المكان يغيّر تلك
    البايتات أو ينقلها؛ فالنص المعلَّم يُعامل في الإلحاق كأي نص له حامل آخر: نسخة جديدة والأصل كما هو.
    """
    f = FnBuilder(cg, "_str_foreign", VOID, [I8P])
    b = f.b
    s = f.args[0]
    f.if_(b.icmp_unsigned("==", s, ir.Constant(I8P, None)), b.ret_void)
    slot = str_len_slot(b, s)
    b.store(b.or_(b.load(slot), I64(STR_FOREIGN)), slot)
    b.ret_void()
    return f.fn


def usable_size_fn(cg):
    """دالة مكتبة C التي تعطي الحجم الفعلي لكتلة محجوزة (سعة النص للإلحاق في المكان)."""
    return cg.target.usable_size(cg)


def _build_str_grow(cg):
    """
    الإلحاق في المكان لـ  ن = ن .. ذيل : (موضع المتغير، طول الذيل بالبايتات) -> أين يُكتب الذيل.
    إن كان النص في الموضع لا يحمله غير هذا الموضع (عدّاده 1، ولم يُمرَّر لدالة C) وُسِّع هو نفسه: في مكانه
    إن اتسعت كتلته، وإلا بـ realloc إلى ضعف حجمها (فتكرار الإلحاق خطّي لا تربيعي). وإلا نص جديد فيه نسخة
    القديم ويُتخلى عن القديم. في الحالتين الموضع يحمل النص الناتج وطوله محدَّث، والمستدعي يكتب الذيل وصفره.
    """
    f = FnBuilder(cg, "_str_grow", I8P, [I8P.as_pointer(), I64])
    b = f.b
    slot, tail = f.args
    s = b.load(slot)
    null = ir.Constant(I8P, None)
    memcpy = _c(cg, "memcpy")
    prefix = RC_DEBUG_BYTES if cg.debug_mem else 0
    head = RC_HEAD_STR + prefix

    def fresh(old_bytes, old_len):
        text = b.call(cg.runtime("str_alloc"), [b.add(old_len, tail)])
        b.call(memcpy, [text, old_bytes, old_len])
        b.store(text, slot)
        emit_str_release(cg, b, s)
        b.ret(b.gep(text, [old_len]))

    # نص لاشيء يُعرض «لاشيء» في الدمج
    none_text = cg.string_pool.get_global_string_ptr(b, "لاشيء")
    f.if_(b.icmp_unsigned("==", s, null), lambda: fresh(none_text, I64(len("لاشيء".encode("utf-8")))))

    raw_len = b.load(str_len_slot(b, s))
    length = b.and_(raw_len, I64(STR_LEN_MASK))
    unique = b.and_(b.icmp_signed("==", b.load(rc_slot(b, s)), I64(1)), b.icmp_signed(">=", raw_len, I64(0)))
    f.if_(b.not_(unique), lambda: fresh(s, length))

    raw = b.gep(s, [I64(-head)])
    needed = b.add(b.add(length, tail), I64(head + 1))
    usable = b.call(usable_size_fn(cg), [raw])
    current = f.var(I8P, s)

    def enlarge():
        doubled = b.mul(usable, I64(2))
        new_size = b.select(b.icmp_unsigned(">", needed, doubled), needed, doubled)
        moved = b.call(cg.realloc_fn, [raw, new_size])
        if cg.debug_mem:
            cg.rc_debug_relink(b, b.bitcast(moved, RC_DEBUG.as_pointer()))
        text = b.gep(moved, [I64(head)])
        b.store(text, current)
        b.store(text, slot)

    f.if_(b.icmp_unsigned("<", usable, needed), enlarge)
    text = b.load(current)
    b.store(b.add(length, tail), str_len_slot(b, text))
    b.ret(b.gep(text, [length]))
    return f.fn


def _build_str_drop(cg):
    """التخلي عن نص في موضع مؤقت وتصفير الموضع."""
    f = FnBuilder(cg, "_str_drop", VOID, [I8P.as_pointer()])
    b = f.b
    slot = f.args[0]
    old = b.load(slot)
    b.store(ir.Constant(I8P, None), slot)
    emit_str_release(cg, b, old)
    b.ret_void()
    return f.fn


def _build_box_retain(cg):
    """مرجع جديد لقائمة أو قاموس (المؤشر إلى رأسه): عدّاده يزيد. لاشيء (متغير لم يُسند) لا يُمسّ."""
    f = FnBuilder(cg, "_box_retain", VOID, [I8P])
    emit_box_retain(cg, f.b, f.args[0])
    f.b.ret_void()
    return f.fn


# دالة تُعيد ذاكرة حاوية بلغ عدّادها الصفر بعد التخلي عن عناصرها: void(i8*)
BOX_FREE = ir.FunctionType(VOID, [I8P])
# قائمة العمل: حاويات بلغ عدّادها الصفر أثناء إعادة حاوية أخرى. { أزواج (حاوية، دالتها)*، العدد، السعة }
RC_PENDING = ir.LiteralStructType([I8P.as_pointer(), I64, I64])


def _build_box_dead(cg):
    """
    حاوية بلغ عدّادها الصفر: تُعاد هي وما تملكه **بلا عودية**. إن كانت إعادةٌ جارية (هذه الحاوية عنصر في
    حاوية تُعاد الآن) تُؤجَّل في قائمة عمل على الكومة، والإعادة الخارجية تفرغ القائمة في حلقة. فسلسلة
    حاويات متداخلة بأي عمق لا تستهلك المكدس (docs/refcount.md، 5.7).
    """
    f = FnBuilder(cg, "_box_dead", VOID, [I8P, BOX_FREE.as_pointer()])
    compile_fast(f.fn)
    b = f.b
    box, free_fn = f.args

    def gvar(name, ty):
        g = ir.GlobalVariable(cg.module, ty, name=name)
        g.linkage = "internal"
        g.initializer = ir.Constant(ty, None)
        return g

    draining = gvar("_rc_draining", I1)
    pending = gvar("_rc_pending", RC_PENDING)
    p_items, p_count, p_cap = (b.gep(pending, [I32(0), I32(i)]) for i in range(3))
    as_raw = lambda fn: b.bitcast(fn, I8P)

    def defer():
        count, cap = b.load(p_count), b.load(p_cap)

        def grow():
            new_cap = b.select(b.icmp_signed("==", cap, I64(0)), I64(64), b.mul(cap, I64(2)))
            raw = b.call(cg.realloc_fn, [b.bitcast(b.load(p_items), I8P), b.mul(new_cap, I64(16))])
            b.store(b.bitcast(raw, I8P.as_pointer()), p_items)
            b.store(new_cap, p_cap)

        f.if_(b.icmp_signed(">=", count, cap), grow)
        items = b.load(p_items)
        b.store(box, b.gep(items, [b.mul(count, I64(2))]))
        b.store(as_raw(free_fn), b.gep(items, [b.add(b.mul(count, I64(2)), I64(1))]))
        b.store(b.add(count, I64(1)), p_count)
        b.ret_void()

    f.if_(b.load(draining), defer)
    b.store(I1(1), draining)
    b.call(free_fn, [box])

    def drain():
        last = b.sub(b.load(p_count), I64(1))
        b.store(last, p_count)
        items = b.load(p_items)
        dead = b.load(b.gep(items, [b.mul(last, I64(2))]))
        fn = b.bitcast(b.load(b.gep(items, [b.add(b.mul(last, I64(2)), I64(1))])), BOX_FREE.as_pointer())
        b.call(fn, [dead])

    f.while_(lambda: b.icmp_signed(">", b.load(p_count), I64(0)), drain)
    b.store(I1(0), draining)
    b.ret_void()
    return f.fn


def _build_box_release(cg):
    """زوال مرجع لقائمة أو قاموس: (الحاوية، دالة إعادتها). دالة واحدة لكل أنواع الحاويات."""
    f = FnBuilder(cg, "_box_release", VOID, [I8P, BOX_FREE.as_pointer()])
    emit_box_release(cg, f.b, f.args[0], f.args[1])
    f.b.ret_void()
    return f.fn


def box_free_key(cg, t):
    """
    مفتاح دالة الإعادة لنوع حاوية. الحاويات التي لا قيمة مُدارة في عناصرها (قائمة أعداد، قاموس عدد إلى كسر...)
    تشترك في دالة واحدة لكل صنف: الإعادة لا تمسّ العناصر، وموضع البيانات في الرأس واحد لكل الأنواع.
    """
    if t[0] == "list":
        return t if cg.has_managed(t[1]) else ("list", "int")
    # قاموس مفاتيحه نصوص يعيد نسخ مفاتيحه (القرار 3)، فدالته لنوعه
    return t if cg.has_managed(t[1]) or cg.has_managed(t[2]) or t[1] == "str" else ("dict", "int", "int")


def build_box_free(cg, t, name):
    """
    دالة إعادة قائمة أو قاموس (حرر(ق) منذ 0.7.0): void(i8*). تعيد ذاكرة البيانات والرأس إلى مخصص الحاوية؛
    العناصر لا تُتبع (القائمة لا تحرر ما فيها)، إلا نسخ القاموس من مفاتيحه النصية فهي له. تُسجَّل في cg._rc_fns
    قبل بناء جسمها: نوع قد يحوي نفسه عبر هيكل.
    """
    from . import dict_impl          # يستورد هذه الوحدة: الاستيراد عند الحاجة
    llvm_ty = get_llvm_type(t)
    body = FnBuilder(cg, name, VOID, [I8P])
    compile_fast(body.fn)
    cg._rc_fns[("free", t)] = body.fn

    b = body.b
    box = b.bitcast(body.args[0], llvm_ty)
    allocator = box_allocator(b, box)
    if t[0] == "list":
        elem_t = t[1]
        data = b.load(b.gep(box, [I32(0), I32(0)]))
        if cg.has_managed(elem_t):
            count = b.zext(b.load(b.gep(box, [I32(0), I32(1)])), I64)
            body.count_loop(count, lambda i: cg._emit_rc("release", b, b.gep(data, [i]), elem_t))
        mem_free(cg, b, allocator, data)
        arrays = [(0, None)]
    else:
        _, key_t, val_t = t
        keys = b.load(b.gep(box, [I32(0), I32(0)]))
        vals = b.load(b.gep(box, [I32(0), I32(1)]))
        if cg.has_managed(key_t) or cg.has_managed(val_t) or key_t == "str":
            # المدخلات الحية وحدها: المحذوف تُخلّي عن مفتاحه وقيمته عند حذفه
            count = b.zext(dict_impl.used_count(b, box), I64)

            def drop(i):
                if key_t == "str":
                    cg.str_free_buffer(b, b.load(b.gep(keys, [i])), allocator)   # نسخ المفاتيح (القرار 3)
                cg._emit_rc("release", b, b.gep(keys, [i]), key_t)
                cg._emit_rc("release", b, b.gep(vals, [i]), val_t)

            # قاموس بلا تجزئات (صغير) لا محذوف فيه: حلقة بلا فحص، كما كانت
            hashes = b.load(b.gep(box, [I32(0), I32(dict_impl.F_HASHES)]))
            plain_bb = body.fn.append_basic_block("plain")
            checked_bb = body.fn.append_basic_block("checked")
            freed_bb = body.fn.append_basic_block("entries_done")
            b.cbranch(b.icmp_unsigned("==", hashes, ir.Constant(hashes.type, None)), plain_bb, checked_bb)
            b.position_at_end(plain_bb)
            body.count_loop(count, drop)
            b.branch(freed_bb)
            b.position_at_end(checked_bb)
            body.count_loop(count, lambda i: body.if_(dict_impl.entry_is_owned(b, box, i), lambda: drop(i)))
            b.branch(freed_bb)
            b.position_at_end(freed_bb)
        mem_free(cg, b, allocator, keys)
        mem_free(cg, b, allocator, vals)
        table = b.load(b.gep(box, [I32(0), I32(dict_impl.F_HASHES)]))

        def free_table():
            mem_free(cg, b, allocator, table)
            mem_free(cg, b, allocator, b.load(b.gep(box, [I32(0), I32(dict_impl.F_INDEX)])))

        body.if_(b.icmp_unsigned("!=", table, ir.Constant(table.type, None)), free_table)
        arrays = [(0, None), (1, None), (dict_impl.F_HASHES, None), (dict_impl.F_INDEX, None)]
    if cg.debug_mem:
        # الرأس يبقى محجوراً: يُفرَّغ كي لا يُقرأ من بياناته المعادة (قراءة عنصر منه خطأ حدود لا انهيار)
        for index, _ in arrays:
            slot = b.gep(box, [I32(0), I32(index)])
            b.store(ir.Constant(slot.type.pointee, None), slot)
        count_slot = b.gep(box, [I32(0), I32(1 if t[0] == "list" else 2)])
        b.store(I32(0), count_slot)
        if t[0] == "dict":
            b.store(I32(0), b.gep(box, [I32(0), I32(dict_impl.F_USED)]))
    mem_free(cg, b, allocator, b.gep(body.args[0], [I64(-8)]))
    b.ret_void()
    return body.fn


def _copy_bytes(cg, b, src, n):
    """نص جديد على الكومة من n بايت تبدأ عند src."""
    buf = b.call(cg.runtime("str_alloc"), [n])
    b.call(_c(cg, "memcpy"), [buf, src, n])
    return buf


def _build_str_from_c(cg):
    """نص للغة من نص C منتهٍ بصفر (نسخة)؛ المؤشر الفارغ يبقى لاشيء."""
    f = FnBuilder(cg, "_str_from_c", I8P, [I8P])
    b = f.b
    s = f.args[0]
    f.if_(b.icmp_unsigned("==", s, ir.Constant(I8P, None)), lambda: b.ret(s))
    b.ret(_copy_bytes(cg, b, s, b.call(_c(cg, "strlen"), [s])))
    return f.fn


def _build_str_check(cg):
    """
    وضع الكشف: يتحقق أن قيمة نص تحمل رأساً صحيحاً (أُنشئت بدالة الإنشاء أو حرفيّة) وأن الطول المخزَّن
    يطابق محتواها. نص بلا رأس يعني مصدراً للنصوص لم يمرّ بدالة الإنشاء: خطأ في المجمّع.
    """
    f = FnBuilder(cg, "_str_check", VOID, [I8P, I32])
    compile_fast(f.fn)
    b = f.b
    s, line = f.args
    f.if_(b.icmp_unsigned("==", s, ir.Constant(I8P, None)), b.ret_void)
    text = lambda t: cg.string_pool.get_global_string_ptr(b, t)

    def fail(message):
        def emit():
            cg.target.flush_output(cg, b)
            cg.target.error_printf(cg, b, [text("[خطأ داخلي في إدارة الذاكرة] سطر %d: " + message + "\n"), line])
            cg.target.exit_process(cg, b, I32(1))
            b.unreachable()
        return emit

    immortal = b.icmp_signed(">=", b.load(rc_slot(b, s)), I64(RC_IMMORTAL_FLOOR))
    checked = f.fn.append_basic_block("has_header")
    heap = f.fn.append_basic_block("heap")
    b.cbranch(immortal, checked, heap)
    b.position_at_end(heap)
    magic = b.load(b.gep(rc_debug_header(b, s, RC_HEAD_STR), [I32(0), I32(0)]))
    f.if_(b.icmp_unsigned("==", magic, I64(RC_MAGIC_DEAD)), fail("استعمال نص بعد تحريره"))
    f.if_(b.icmp_unsigned("!=", magic, I64(RC_MAGIC_LIVE)), fail("نص بلا رأس (لم يُنشأ بدالة الإنشاء)"))
    b.branch(checked)
    b.position_at_end(checked)
    f.if_(b.icmp_signed("!=", str_byte_len(b, s), b.call(_c(cg, "strlen"), [s])),
          fail("طول النص المخزَّن لا يطابق محتواه"))
    b.ret_void()
    return f.fn


# ===================================================================
#  ذاكرة الحاويات (0.7.0، الخطوة 4): القائمة والقاموس بلا عدّ. الحاوية تعرف مخصصها: في البايتات الثمانية قبل
#  رأسها (حيث كان عدّادها) مقبض المخصص الذي حُجزت منه، ومنه تُحجز بياناتها وتكبر وتُعاد (حرر(ق)).
#      [المخصص i8*] [الرأس: بيانات*، عدد، سعة]          (القاموس: رأسه في values.dict_header_type)
#                   ^ قيمة الحاوية
# ===================================================================

def box_allocator(b, box):
    return b.load(b.bitcast(b.gep(b.bitcast(box, I8P), [I64(-8)]), I8P.as_pointer()))


def current_allocator(cg, b):
    """المخصص لحاوية أو نص جديد: «المخصص الجاري» إن ضبطه مدمج بمخصص صريح، وإلا الافتراضي."""
    current = b.load(cg.string_allocator_global())
    return b.select(b.icmp_unsigned("==", current, ir.Constant(I8P, None)), cg.allocators().default_value(), current)


def box_alloc(cg, b, body_bytes):
    """رأس حاوية جديد (body_bytes) من المخصص الجاري، ومقبض المخصص قبله: يرجع الرأس (i8*)."""
    allocator = current_allocator(cg, b)
    raw = b.call(cg.runtime("mem_alloc"), [allocator, b.add(body_bytes, I64(8))])
    b.store(allocator, b.bitcast(raw, I8P.as_pointer()))
    return b.gep(raw, [I64(8)])


def mem_alloc(cg, b, allocator, n):
    return b.call(cg.runtime("mem_alloc"), [allocator, n])


def mem_realloc(cg, b, allocator, p, old_n, new_n):
    return b.call(cg.runtime("mem_realloc"), [allocator, b.bitcast(p, I8P), old_n, new_n])


def mem_free(cg, b, allocator, p):
    b.call(cg.runtime("mem_free"), [allocator, b.bitcast(p, I8P)])


def _out_of_memory(cg, b):
    cg.target.flush_output(cg, b)
    cg.target.error_printf(cg, b, [cg.string_pool.get_global_string_ptr(
        b, "[خطأ تشغيل] نفدت الذاكرة: تعذّر حجز ذاكرة حاوية\n")])
    cg.target.exit_process(cg, b, I32(3))
    b.unreachable()


def _system_fast_path(cg, b, allocator):
    """مخصص النظام في التشغيل العادي: malloc وrealloc وfree مباشرة (بلا تصفير ولا نسخ)."""
    if cg.debug_mem:
        return ir.Constant(ir.IntType(1), 0)
    kind = b.load(b.bitcast(allocator, I64.as_pointer()))
    from .allocators import KIND_SYSTEM
    return b.icmp_unsigned("==", kind, I64(KIND_SYSTEM))


def _build_mem_alloc(cg):
    f = FnBuilder(cg, "_mem_alloc", I8P, [I8P, I64])
    b = f.b
    allocator, n = f.args
    fast_bb, slow_bb, check_bb = (f.fn.append_basic_block(x) for x in ("fast", "slow", "check"))
    b.cbranch(_system_fast_path(cg, b, allocator), fast_bb, slow_bb)
    b.position_at_end(fast_bb)
    fast = b.call(cg.malloc_fn, [b.select(b.icmp_unsigned("==", n, I64(0)), I64(1), n)])
    b.branch(check_bb)
    b.position_at_end(slow_bb)
    if cg.debug_mem:
        where = cg.rc_debug_globals()
        line, file_name = b.load(where["line"]), b.load(where["file"])
    else:
        # سطر المدمجة التي ضبطت المخصص الجاري (cg.with_string_allocator): موضع الكتلة في تقرير الكاشف
        cg.string_allocator_global()
        line, file_name = b.load(cg._str_allocator_line), b.load(cg._str_allocator_file)
    slow = b.call(cg.allocators().function("alloc"), [allocator, n, line, file_name])
    slow_end = b.block
    b.branch(check_bb)
    b.position_at_end(check_bb)
    got = b.phi(I8P)
    got.add_incoming(fast, fast_bb)
    got.add_incoming(slow, slow_end)
    f.if_(b.icmp_unsigned("==", got, ir.Constant(I8P, None)), lambda: _out_of_memory(cg, b))
    b.ret(got)
    return f.fn


def _build_mem_realloc(cg):
    f = FnBuilder(cg, "_mem_realloc", I8P, [I8P, I8P, I64, I64])
    b = f.b
    allocator, p, old_n, new_n = f.args

    def fast():
        moved = b.call(cg.realloc_fn, [p, new_n])
        f.if_(b.icmp_unsigned("==", moved, ir.Constant(I8P, None)), lambda: _out_of_memory(cg, b))
        b.ret(moved)
    f.if_(_system_fast_path(cg, b, allocator), fast)
    fresh = b.call(cg.runtime("mem_alloc"), [allocator, new_n])
    keep = b.select(b.icmp_unsigned("<", old_n, new_n), old_n, new_n)

    def copy_old():
        b.call(_c(cg, "memcpy"), [fresh, p, keep])
        b.call(cg.runtime("mem_free"), [allocator, p])
    f.if_(b.icmp_unsigned("!=", p, ir.Constant(I8P, None)), copy_old)
    b.ret(fresh)
    return f.fn


def _build_mem_free(cg):
    f = FnBuilder(cg, "_mem_free", VOID, [I8P, I8P])
    b = f.b
    allocator, p = f.args
    f.if_(b.icmp_unsigned("==", p, ir.Constant(I8P, None)), lambda: b.ret_void())

    def fast():
        b.call(cg.extern("free", ir.FunctionType(VOID, [I8P])), [p])
        b.ret_void()
    f.if_(_system_fast_path(cg, b, allocator), fast)
    status = b.call(cg.allocators().function("free"), [allocator, p, I32(0), ir.Constant(I8P, None)])
    if cg.debug_mem:
        # مخزن حاوية يُعاد مرتين أو بمخصص آخر: خطأ في المجمّع (المستخدم يحرر الحاوية لا مخازنها)
        f.if_(b.icmp_unsigned("!=", status, I32(0)),
              lambda: _rc_internal_error(cg, b, "مخزن حاوية يُعاد مرتين أو بمخصص آخر"))
    b.ret_void()
    return f.fn


# ===================================================================
#  القوائم
# ===================================================================

def emit_new_list(cg, b, elem_llvm_ty, capacity):
    """ينشئ رأس قائمة فارغة على الكومة بسعة معيّنة (i32) ويرجع (الرأس، مؤشر البيانات)."""
    header_ty = ir.LiteralStructType([elem_llvm_ty.as_pointer(), I32, I32])
    header = b.bitcast(box_alloc(cg, b, cg.sizeof(b, header_ty)), header_ty.as_pointer())
    raw = mem_alloc(cg, b, box_allocator(b, header), b.mul(cg.sizeof(b, elem_llvm_ty), b.zext(capacity, I64)))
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
    new_raw = mem_realloc(cg, b, box_allocator(b, header), b.load(p_data),
                          b.mul(b.zext(cap, I64), cg.sizeof(b, elem_llvm_ty)), new_bytes)
    b.store(b.bitcast(new_raw, elem_llvm_ty.as_pointer()), p_data)
    b.store(new_cap, p_cap)
    b.branch(put_bb)

    b.position_at_end(put_bb)
    b.store(value, b.gep(b.load(p_data), [count]))
    b.store(b.add(count, I32(1)), p_count)


def needs_deep_copy(cg, t, _seen=None):
    """هل في قيمة من هذا النوع قائمة أو قاموس (مباشرة أو داخل هيكل/مصفوفة بالقيمة) يجب نسخه؟"""
    if not isinstance(t, tuple):
        return False
    if t[0] in ("list", "dict"):
        return True
    if t[0] == "array":
        return needs_deep_copy(cg, t[1], _seen)
    if t[0] == "struct":
        _seen = set() if _seen is None else _seen
        if t[1] in _seen:
            return False
        _seen.add(t[1])
        return any(needs_deep_copy(cg, ft, _seen) for ft in cg.struct_layout(t)[1])
    return False


def _copy_slot(cg, b, src_ptr, dst_ptr, t):
    """ينسخ قيمة من النوع t من موضع إلى موضع نسخاً عميقاً (النصوص ثابتة فلا تُنسخ: تُشارَك بمرجع جديد)."""
    if isinstance(t, tuple) and t[0] in ("list", "dict"):
        b.store(b.call(cg.copy_fn(t), [b.load(src_ptr)]), dst_ptr)
    elif needs_deep_copy(cg, t):
        b.call(cg.copy_fn(t), [src_ptr, dst_ptr])
    else:
        b.store(b.load(src_ptr), dst_ptr)
        cg.emit_retain_slot(b, dst_ptr, t)      # النسخة تملك مراجعها إلى القيم المُدارة (نصوص)


def build_copy_fn(cg, t, name):
    """
    دالة النسخ العميق لنوع: القوائم والقواميس تُنسخ هي وما بداخلها، ومنه ما في الهياكل والمصفوفات.
      * قائمة/قاموس: دالة(الأصل) ترجع نسخة جديدة.
      * هيكل/مصفوفة (فيهما حاوية): دالة(موضع الأصل، موضع النسخة) تملأ النسخة.
    البنية الدائرية (قائمة تحوي نفسها عبر هيكل) تُكشف بعدّاد عمق: خطأ تشغيل بدل نسخ لا ينتهي.
    """
    if t[0] in ("struct", "array"):
        ptr_ty = get_llvm_type(t).as_pointer()
        f = FnBuilder(cg, name, ir.VoidType(), [ptr_ty, ptr_ty])
        cg._copy_fns[t] = f.fn      # يُحجز قبل بناء الجسم: نوع قد يحوي نفسه عبر قائمة
        b = f.b
        src, dst = f.args
        if t[0] == "struct":
            for idx, field_t in enumerate(cg.struct_layout(t)[1]):
                _copy_slot(cg, b, b.gep(src, [I32(0), I32(idx)]), b.gep(dst, [I32(0), I32(idx)]), field_t)
        else:
            f.count_loop(I64(t[2]), lambda i: _copy_slot(
                cg, b, b.gep(src, [I32(0), i]), b.gep(dst, [I32(0), i]), t[1]))
        b.ret_void()
        return f.fn

    llvm_ty = get_llvm_type(t)
    f = FnBuilder(cg, name, llvm_ty, [llvm_ty])
    cg._copy_fns[t] = f.fn
    b = f.b
    src = f.args[0]

    # كل دورة في البنية تمر بقائمة أو قاموس: يُعدّ العمق هنا
    depth_var = cg.copy_depth_var()
    depth = b.add(b.load(depth_var), I64(1))
    b.store(depth, depth_var)
    f.if_(b.icmp_signed(">", depth, I64(cg.max_copy_depth)), lambda: cg.emit_copy_cycle_error(b))

    def leave():
        b.store(b.sub(b.load(depth_var), I64(1)), depth_var)

    if t[0] == "list":
        elem_t = t[1]
        elem_ty = get_llvm_type(elem_t)
        count = b.load(b.gep(src, [I32(0), I32(1)]))
        cap = b.select(b.icmp_unsigned("<", count, I32(4)), I32(4), count)
        header, data = emit_new_list(cg, b, elem_ty, cap)
        b.store(count, b.gep(header, [I32(0), I32(1)]))
        src_data = b.load(b.gep(src, [I32(0), I32(0)]))
        count64 = b.zext(count, I64)
        if needs_deep_copy(cg, elem_t):
            f.count_loop(count64, lambda i: _copy_slot(
                cg, b, b.gep(src_data, [i]), b.gep(data, [i]), elem_t))
        else:
            b.call(_c(cg, "memcpy"), [b.bitcast(data, I8P), b.bitcast(src_data, I8P),
                                      b.mul(count64, cg.sizeof(b, elem_ty))])
            if cg.has_managed(elem_t):
                f.count_loop(count64, lambda i: cg.emit_retain_slot(b, b.gep(data, [i]), elem_t))
        leave()
        b.ret(header)
    else:
        from . import dict_impl
        _, key_t, val_t = t
        rt = cg.dict_runtime(key_t, val_t)
        new_dict = b.call(rt["new"], [])
        keys = b.load(b.gep(src, [I32(0), I32(0)]))
        vals = b.load(b.gep(src, [I32(0), I32(1)]))
        # المدخلات الحية بترتيبها: النسخة مرصوصة (بلا شواهد) وبترتيب الإدراج نفسه
        count64 = b.zext(dict_impl.used_count(b, src), I64)
        if needs_deep_copy(cg, val_t):
            tmp = b.alloca(get_llvm_type(val_t))        # خارج الحلقة: موضع النسخة قبل إدراجها

            def copy_entry(i):
                _copy_slot(cg, b, b.gep(vals, [i]), tmp, val_t)
                b.call(rt["set"], [new_dict, b.load(b.gep(keys, [i])), b.load(tmp)])
                cg.emit_release_slot(b, tmp, val_t)     # القاموس أخذ مراجعه؛ مراجع النسخة المؤقتة تزول
        else:
            def copy_entry(i):
                b.call(rt["set"], [new_dict, b.load(b.gep(keys, [i])), b.load(b.gep(vals, [i]))])

        f.count_loop(count64, lambda i: f.if_(dict_impl.entry_is_live(b, src, i), lambda: copy_entry(i)))
        leave()
        b.ret(new_dict)
    return f.fn


# ===================================================================
#  النصوص
# ===================================================================

def _build_utf8_char_len(cg):
    """
    عدد بايتات الحرف الذي يبدأ عند المؤشر (والمؤشر ليس عند الصفر المنهي). تسلسل UTF-8 غير صالح أو ناقص
    (بايت تتمة يتيم، بايت بدء لا تتبعه تتماته) طوله 1: يُعامل بايته حرفاً بديلاً. بايتات التتمة تُفحص واحداً
    واحداً، والصفر المنهي ليس تتمة، فلا يُقرأ ما بعد نهاية النص.
    """
    f = FnBuilder(cg, "_utf8_char_len", I64, [I8P])
    b = f.b
    p = f.args[0]

    def is_cont(k):
        return b.icmp_unsigned("==", b.and_(b.load(b.gep(p, [I64(k)])), I8(0xC0)), I8(0x80))

    def need(count):
        # كل بايت يُقرأ فقط إن كان ما قبله تتمة صالحة (التقييم المختصر بالتفريع)
        for k in range(1, count):
            f.if_(b.not_(is_cont(k)), lambda: b.ret(I64(1)))
        b.ret(I64(count))

    b0 = b.load(p)
    f.if_(b.icmp_unsigned("<", b0, I8(0x80)), lambda: b.ret(I64(1)))
    f.if_(b.icmp_unsigned("<", b0, I8(0xC2)), lambda: b.ret(I64(1)))        # تتمة يتيمة، أو C0/C1
    f.if_(b.icmp_unsigned("<", b0, I8(0xE0)), lambda: need(2))
    f.if_(b.icmp_unsigned("<", b0, I8(0xF0)), lambda: need(3))
    f.if_(b.icmp_unsigned("<", b0, I8(0xF5)), lambda: need(4))
    b.ret(I64(1))
    return f.fn


def _build_utf8_len(cg):
    """طول النص بعدد الأحرف (نقاط الترميز) لا البايتات."""
    f = FnBuilder(cg, "_utf8_len", I64, [I8P])
    b = f.b
    s = f.args[0]
    i_slot = f.var(I64, I64(0))
    n_slot = f.var(I64, I64(0))

    def body():
        i = b.load(i_slot)
        b.store(b.add(i, b.call(cg.runtime("utf8_char_len"), [b.gep(s, [i])])), i_slot)
        b.store(b.add(b.load(n_slot), I64(1)), n_slot)

    f.while_(lambda: b.icmp_unsigned("!=", b.load(b.gep(s, [b.load(i_slot)])), I8(0)), body)
    b.ret(b.load(n_slot))
    return f.fn


def _build_utf8_offset(cg):
    """إزاحة البايت لبداية الحرف رقم n (أو طول النص بالبايتات إن كان n خارج النص)."""
    f = FnBuilder(cg, "_utf8_offset", I64, [I8P, I64])
    b = f.b
    s, n = f.args
    i_slot = f.var(I64, I64(0))
    c_slot = f.var(I64, I64(0))

    def body():
        i = b.load(i_slot)
        f.if_(b.icmp_signed("==", b.load(c_slot), n), lambda: b.ret(i))
        b.store(b.add(b.load(c_slot), I64(1)), c_slot)
        b.store(b.add(i, b.call(cg.runtime("utf8_char_len"), [b.gep(s, [i])])), i_slot)

    f.while_(lambda: b.icmp_unsigned("!=", b.load(b.gep(s, [b.load(i_slot)])), I8(0)), body)
    b.ret(b.load(i_slot))
    return f.fn


def _build_utf8_decode(cg):
    """نقطة الترميز للحرف الذي يبدأ عند المؤشر؛ بايت غير صالح يعطي الحرف البديل U+FFFD."""
    f = FnBuilder(cg, "_utf8_decode", I32, [I8P])
    b = f.b
    p = f.args[0]

    def byte(k):
        return b.zext(b.load(b.gep(p, [I64(k)])), I32)

    def cont(k, shift):
        return b.shl(b.and_(byte(k), I32(0x3F)), I32(shift))

    b0 = byte(0)
    length = b.call(cg.runtime("utf8_char_len"), [p])
    f.if_(b.icmp_unsigned("<", b0, I32(0x80)), lambda: b.ret(b0))
    f.if_(b.icmp_signed("==", length, I64(1)), lambda: b.ret(I32(0xFFFD)))
    f.if_(b.icmp_signed("==", length, I64(2)), lambda: b.ret(
        b.or_(b.shl(b.and_(b0, I32(0x1F)), I32(6)), cont(1, 0))))
    f.if_(b.icmp_signed("==", length, I64(3)), lambda: b.ret(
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
    buf = b.call(cg.runtime("str_alloc"), [total])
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
    result, _ = emit_new_list(cg, b, STR_TYPE, I32(4))
    pos = f.var(I8P, s)
    hit = f.var(I8P, ir.Constant(I8P, None))

    def find_next():
        found = b.call(strstr, [b.load(pos), sep])
        b.store(found, hit)
        return b.icmp_unsigned("!=", found, ir.Constant(I8P, None))

    def body():
        piece = _copy_bytes(cg, b, b.load(pos), _ptr_diff(b, b.load(hit), b.load(pos)))
        emit_list_push(cg, b, f.fn, result, fresh_str(b, piece), STR_TYPE)
        b.store(b.gep(b.load(hit), [sep_len]), pos)

    f.while_(find_next, body)
    emit_list_push(cg, b, f.fn, result, fresh_str(b, b.call(cg.runtime("str_from_c"), [b.load(pos)])), STR_TYPE)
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
    # العنصر لاشيء يُدمج «لاشيء» كما في الدمج بـ +
    none_text = cg.string_pool.get_global_string_ptr(b, "لاشيء")

    def piece(i):
        item = b.load(b.gep(data, [i]))
        text = b.extract_value(item, 0)
        missing = b.icmp_unsigned("==", text, ir.Constant(I8P, None))
        return (b.select(missing, none_text, text),
                b.select(missing, I64(len("لاشيء".encode("utf-8"))), b.extract_value(item, 1)))

    f.count_loop(count, lambda i: b.store(b.add(b.load(total), piece(i)[1]), total))
    gaps = b.select(b.icmp_signed(">", count, I64(0)), b.sub(count, I64(1)), I64(0))
    buf = b.call(cg.runtime("str_alloc"), [b.add(b.load(total), b.mul(gaps, sep_len))])
    out = f.var(I8P, buf)

    def append(src, n):
        b.call(memcpy, [b.load(out), src, n])
        b.store(b.gep(b.load(out), [n]), out)

    def body(i):
        f.if_(b.icmp_signed(">", i, I64(0)), lambda: append(sep, sep_len))
        append(*piece(i))

    f.count_loop(count, body)
    b.store(I8(0), b.load(out))
    b.ret(buf)
    return f.fn


def _build_case_fn(name, first, last, delta):
    def build(cg):
        """نسخة من النص بتحويل الحروف اللاتينية (ASCII) فقط؛ بقية الأحرف كما هي."""
        f = FnBuilder(cg, name, I8P, [I8P])
        b = f.b
        buf = b.call(cg.runtime("str_from_c"), [f.args[0]])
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


def _build_str_dup(cg):
    """نسخة من النص على الكومة؛ النص لاشيء (مؤشر فارغ) يبقى لاشيء بدل انهيار strdup."""
    f = FnBuilder(cg, "_str_dup", I8P, [I8P])
    b = f.b
    s = f.args[0]
    b.ret(b.call(cg.runtime("str_from_c"), [s]))
    return f.fn


# حجم المخزن الذي يكتب فيه _fmt_double (أطول ناتج: 17 خانة مع إشارة وأس، أو 20 خانة بلا أس)
FLOAT_TEXT_SIZE = 40


def _build_fmt_double(cg):
    """
    يكتب الكسر في المخزن بأقصر تمثيل يعود للقيمة نفسها عند قراءته (كما يفعل repr في بايثون).
    الصيغة العادية حين يكون الأس بين -4 و15 (والقيمة الصحيحة تُكتب 5.0 لا 5)، والأسية خارج ذلك.

    الطريقة: أي عدد عشري من 15 خانة معنوية أو أقل يعود كما هو بعد المرور بـ double، فإن أعادت
    صيغة الـ 15 خانة القيمةَ نفسها فأقصر تمثيل هو تلك الخانات بعد حذف الأصفار الأخيرة؛ وإلا
    نجرّب 16 ثم 17 خانة (17 تكفي دائماً). أي ثلاث محاولات على الأكثر.
    """
    f = FnBuilder(cg, "_fmt_double", VOID, [DOUBLE, I8P])
    b = f.b
    x, buf = f.args
    strtod = cg.extern("strtod", ir.FunctionType(DOUBLE, [I8P, I8P.as_pointer()]))
    strchr = cg.extern("strchr", ir.FunctionType(I8P, [I8P, I32]))
    atoi = cg.extern("atoi", ir.FunctionType(I32, [I8P]))
    strcpy = _c(cg, "strcpy")
    text = lambda t: cg.string_pool.get_global_string_ptr(b, t)
    size = I64(FLOAT_TEXT_SIZE)
    no_end = ir.Constant(I8P.as_pointer(), None)

    def write(value):
        b.call(strcpy, [buf, text(value)])
        b.ret_void()

    f.if_(b.fcmp_unordered("!=", x, x), lambda: write("nan"))
    f.if_(b.fcmp_ordered("==", x, DOUBLE(float("inf"))), lambda: write("inf"))
    f.if_(b.fcmp_ordered("==", x, DOUBLE(float("-inf"))), lambda: write("-inf"))

    tmp = b.gep(b.alloca(ir.ArrayType(I8, FLOAT_TEXT_SIZE)), [I32(0), I32(0)])
    digits = f.var(I32, I32(15))
    sci = text("%.*e")

    def attempt(count):
        """يكتب القيمة بعدد الخانات المعطى في tmp ويرجع هل تعود للقيمة نفسها."""
        b.call(cg.snprintf, [tmp, size, sci, I32(count - 1), x])
        return b.fcmp_ordered("==", b.call(strtod, [tmp, no_end]), x)

    def need_more():
        b.store(I32(16), digits)
        f.if_(b.not_(attempt(16)), lambda: (attempt(17), b.store(I32(17), digits)))

    f.if_(b.not_(attempt(15)), need_more)

    # حذف الأصفار الأخيرة من الجزء العشري (قبل 'e') لمعرفة عدد الخانات الأدنى
    e_ptr = b.call(strchr, [tmp, I32(ord("e"))])
    exponent = b.call(atoi, [b.gep(e_ptr, [I64(1)])])
    last = f.var(I64, b.sub(b.sub(b.ptrtoint(e_ptr, I64), b.ptrtoint(tmp, I64)), I64(1)))

    def trailing_zero():
        return b.and_(b.icmp_signed(">", b.load(digits), I32(1)),
                      b.icmp_unsigned("==", b.load(b.gep(tmp, [b.load(last)])), I8(ord("0"))))

    def drop():
        b.store(b.sub(b.load(digits), I32(1)), digits)
        b.store(b.sub(b.load(last), I64(1)), last)

    f.while_(trailing_zero, drop)

    n = b.load(digits)
    plain = b.and_(b.icmp_signed(">=", exponent, I32(-4)), b.icmp_signed("<", exponent, I32(16)))

    def write_plain():
        decimals = b.sub(b.sub(n, I32(1)), exponent)
        # القيمة الصحيحة تُكتب بخانة عشرية واحدة (5.0) ليتميز الكسر عن العدد، كما في بايثون
        decimals = b.select(b.icmp_signed("<", decimals, I32(1)), I32(1), decimals)
        b.call(cg.snprintf, [buf, size, text("%.*f"), decimals, x])
        b.ret_void()

    f.if_(plain, write_plain)
    b.call(cg.snprintf, [buf, size, sci, b.sub(n, I32(1)), x])
    b.ret_void()
    return f.fn


# نتائج _parse_int
PARSE_OK, PARSE_INVALID, PARSE_OVERFLOW = 0, 1, 2


def _build_parse_int(cg):
    """
    يحوّل نصاً إلى عدد صحيح: فراغات، إشارة اختيارية، أرقام، فراغات. يرجع PARSE_INVALID إن لم يكن
    النص عدداً، و PARSE_OVERFLOW إن تجاوز 64 بت (بدل الاقتطاع الصامت عند الحد الذي يفعله sscanf).
    """
    f = FnBuilder(cg, "_parse_int", I32, [I8P, I64.as_pointer()])
    b = f.b
    s, out = f.args
    i = f.var(I64, I64(0))
    acc = f.var(I64, I64(0))            # نجمع بالسالب: مداه يتسع لأصغر عدد
    count = f.var(I64, I64(0))
    overflow = f.var(I1, I1(0))
    negative = f.var(I1, I1(0))

    def cur():
        return b.load(b.gep(s, [b.load(i)]))

    def advance():
        b.store(b.add(b.load(i), I64(1)), i)

    def is_space():
        c = cur()
        return b.or_(b.or_(b.icmp_unsigned("==", c, I8(32)), b.icmp_unsigned("==", c, I8(9))),
                     b.or_(b.icmp_unsigned("==", c, I8(10)), b.icmp_unsigned("==", c, I8(13))))

    f.while_(is_space, advance)

    def minus():
        b.store(I1(1), negative)
        advance()

    sign = cur()
    f.if_(b.icmp_unsigned("==", sign, I8(ord("-"))), minus)
    f.if_(b.icmp_unsigned("==", sign, I8(ord("+"))), advance)

    def is_digit():
        c = cur()
        return b.and_(b.icmp_unsigned(">=", c, I8(ord("0"))), b.icmp_unsigned("<=", c, I8(ord("9"))))

    def digit():
        d = b.zext(b.sub(cur(), I8(ord("0"))), I64)
        times_ten = b.smul_with_overflow(b.load(acc), I64(10))
        minus_d = b.ssub_with_overflow(b.extract_value(times_ten, 0), d)
        b.store(b.extract_value(minus_d, 0), acc)
        b.store(b.or_(b.load(overflow), b.or_(b.extract_value(times_ten, 1), b.extract_value(minus_d, 1))), overflow)
        b.store(b.add(b.load(count), I64(1)), count)
        advance()

    f.while_(is_digit, digit)
    f.while_(is_space, advance)

    invalid = b.or_(b.icmp_unsigned("!=", cur(), I8(0)), b.icmp_signed("==", b.load(count), I64(0)))
    f.if_(invalid, lambda: b.ret(I32(PARSE_INVALID)))
    value = b.load(acc)
    # الموجب الذي مقابله السالب هو أصغر عدد لا يتسع له المدى
    too_big = b.and_(b.not_(b.load(negative)), b.icmp_signed("==", value, I64(-(2**63))))
    f.if_(b.or_(b.load(overflow), too_big), lambda: b.ret(I32(PARSE_OVERFLOW)))
    b.store(b.select(b.load(negative), value, b.sub(I64(0), value)), out)
    b.ret(I32(PARSE_OK))
    return f.fn


def _build_latin_digits(cg):
    """
    نسخة من النص وقد صارت أرقامه الهندية (٠–٩، بايتا UTF-8: D9 A0..A9) أرقاماً غربية والفاصلة العشرية
    العربية (٫) نقطة، للتحويل إلى عدد أو كسر. النص بلا أرقام هندية يُرجَع كما هو دون نسخ.
    """
    f = FnBuilder(cg, "_latin_digits", I8P, [I8P])
    b = f.b
    s = f.args[0]
    i_slot = f.var(I64, I64(0))
    found = f.var(ir.IntType(1), ir.IntType(1)(0))

    def is_digit_at(i):
        """رقم هندي (D9 A0..A9) أو الفاصلة العشرية العربية ٫ (D9 AB)."""
        lead = b.icmp_unsigned("==", b.load(b.gep(s, [i])), I8(0xD9))
        # البايت التالي مقروء دائماً: s[i] ليس الصفر المنهي
        second = b.load(b.gep(s, [b.add(i, I64(1))]))
        in_range = b.and_(b.icmp_unsigned(">=", second, I8(0xA0)), b.icmp_unsigned("<=", second, I8(0xAB)))
        return b.and_(lead, b.and_(in_range, b.icmp_unsigned("!=", second, I8(0xAA))))

    def scan():
        i = b.load(i_slot)
        f.if_(is_digit_at(i), lambda: b.store(ir.IntType(1)(1), found))
        b.store(b.add(i, I64(1)), i_slot)

    f.while_(lambda: b.icmp_unsigned("!=", b.load(b.gep(s, [b.load(i_slot)])), I8(0)), scan)
    f.if_(b.not_(b.load(found)), lambda: b.ret(s))

    out = b.call(cg.malloc_fn, [b.add(b.load(i_slot), I64(1))])
    j_slot = f.var(I64, I64(0))
    b.store(I64(0), i_slot)

    def copy():
        i, j = b.load(i_slot), b.load(j_slot)
        digit_bb = f.fn.append_basic_block("digit")
        plain_bb = f.fn.append_basic_block("plain")
        next_bb = f.fn.append_basic_block("next")
        b.cbranch(is_digit_at(i), digit_bb, plain_bb)
        b.position_at_end(digit_bb)
        second = b.load(b.gep(s, [b.add(i, I64(1))]))
        as_digit = b.add(b.sub(second, I8(0xA0)), I8(ord("0")))
        b.store(b.select(b.icmp_unsigned("==", second, I8(0xAB)), I8(ord(".")), as_digit), b.gep(out, [j]))
        b.store(b.add(i, I64(2)), i_slot)
        b.branch(next_bb)
        b.position_at_end(plain_bb)
        b.store(b.load(b.gep(s, [i])), b.gep(out, [j]))
        b.store(b.add(i, I64(1)), i_slot)
        b.branch(next_bb)
        b.position_at_end(next_bb)
        b.store(b.add(j, I64(1)), j_slot)

    f.while_(lambda: b.icmp_unsigned("!=", b.load(b.gep(s, [b.load(i_slot)])), I8(0)), copy)
    b.store(I8(0), b.gep(out, [b.load(j_slot)]))
    b.ret(out)
    return f.fn


def _build_str_piece_len(cg):
    """طول نص بالبايتات كما يُدمج: من رأسه، ولاشيء بطول ما يُعرض به («لاشيء»)."""
    f = FnBuilder(cg, "_str_piece_len", I64, [I8P])
    b = f.b
    s = f.args[0]
    f.if_(b.icmp_unsigned("==", s, ir.Constant(I8P, None)), lambda: b.ret(I64(len("لاشيء".encode("utf-8")))))
    b.ret(str_byte_len(b, s))
    return f.fn


def _build_int_text(cg):
    """
    يكتب عدداً صحيحاً بأرقامه العشرية في مخزن (24 بايتاً تكفي) ويرجع عدد البايتات، بلا صفر منهٍ. ما تكتبه
    ‎"%lld"‎ نفسه: إشارة سالب ثم الأرقام. الأرقام تُستخرج من الآخر بالقيمة المطلقة بلا إشارة (فيصح أصغر عدد).
    """
    f = FnBuilder(cg, "_int_text", I64, [I64, I8P])
    b = f.b
    value, out = f.args
    negative = b.icmp_signed("<", value, I64(0))
    rest = f.var(I64, b.select(negative, b.sub(I64(0), value), value))
    digits = b.alloca(ir.ArrayType(I8, 24))
    count = f.var(I64, I64(0))

    def step():
        n = b.load(rest)
        b.store(b.trunc(b.add(b.urem(n, I64(10)), I64(48)), I8), b.gep(digits, [I32(0), b.load(count)]))
        b.store(b.add(b.load(count), I64(1)), count)
        b.store(b.udiv(n, I64(10)), rest)

    step()                                              # الصفر يُكتب رقماً واحداً
    f.while_(lambda: b.icmp_unsigned("!=", b.load(rest), I64(0)), step)
    written = f.var(I64, I64(0))
    f.if_(negative, lambda: (b.store(I8(45), out), b.store(I64(1), written)))
    remaining = f.var(I64, b.load(count))

    def emit_digit():
        left = b.sub(b.load(remaining), I64(1))
        b.store(left, remaining)
        b.store(b.load(b.gep(digits, [I32(0), left])), b.gep(out, [b.load(written)]))
        b.store(b.add(b.load(written), I64(1)), written)

    f.while_(lambda: b.icmp_unsigned("!=", b.load(remaining), I64(0)), emit_digit)
    b.ret(b.load(written))
    return f.fn


RUNTIME_BUILDERS = {
    "str_piece_len": _build_str_piece_len,
    "int_text": _build_int_text,
    "rc_alloc": _build_rc_alloc,
    "mem_alloc": _build_mem_alloc,
    "mem_realloc": _build_mem_realloc,
    "mem_free": _build_mem_free,
    "rc_report_sites": _build_rc_report_sites,
    "str_alloc": _build_str_alloc,
    "str_cstr": _build_str_cstr,
    "str_append": _build_str_append,
    "str_foreign": _build_str_freeze,
    "str_from_c": _build_str_from_c,
    "str_check": _build_str_check,
    "str_retain": _build_str_retain,
    "str_release": _build_str_release,
    "str_free": _build_str_free,
    "box_retain": _build_box_retain,
    "str_assign": _build_str_assign,
    "str_drop": _build_str_drop,
    "str_grow": _build_str_grow,
    "str_move": _build_str_move,
    "box_dead": _build_box_dead,
    "box_release": _build_box_release,
    "latin_digits": _build_latin_digits,
    "str_dup": _build_str_dup,
    "fmt_double": _build_fmt_double,
    "parse_int": _build_parse_int,
    "utf8_char_len": _build_utf8_char_len,
    "utf8_len": _build_utf8_len,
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
