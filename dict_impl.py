# my_compiler/dict_impl.py
"""
القاموس: جدول تجزئة يحفظ ترتيب الإدراج (التصميم والقرارات في docs/hashmap.md).

الرأس (values.dict_header_type)، والحقول الأربعة الأولى بمواضعها منذ التنفيذ الخطي:
    { مفاتيح*، قيم*، الحيّ i32، السعة i32، تجزئات* (i64)، المستعمل i32، فهارس* (i32)، قناع i32 }

  * المدخلات ثلاث مصفوفات متوازية بترتيب الإدراج، من 0 إلى «المستعمل». مدخل محذوف «شاهد»: تجزئته 0 (التجزئة
    الحية لا تكون صفراً: بتّها الأعلى 1 دائماً). «الحيّ» عدد غير المحذوف، وهو ما تعطيه طول().
  * الفهارس جدول عنونة مفتوحة بسبر خطّي، حجمه ضعف السعة (قوة لاثنين)، كل خانة رقم مدخل أو «فارغ» (-1) أو
    «محذوف» (-2). الخانات غير الفارغة عددها «المستعمل» بالضبط، فلا يتجاوز الامتلاء النصف والسبر ينتهي دائماً.
  * قاموس سعته لا تتجاوز العتبة (8) **بلا جدول فهارس ولا تجزئات** (المؤشران فارغان): هو التنفيذ الخطّي كما كان
    قبل المرحلة 5 بلا كلفة إضافية. البحث بمقارنة المفاتيح، والحذف بإزاحة ما بعد المحذوف (فلا شواهد فيه).
    حين يتجاوز العتبة تُحسب تجزئات مدخلاته ويُبنى الجدول، ويبقى جدولاً بعدها.

التجزئة حتمية بلا بذرة: القيمة نفسها تعطي التجزئة نفسها في كل تشغيل وعلى كل منصة. لا تقاوم مفاتيح معادية.
الترتيب المرئي (المرور، الطباعة، النسخ) ترتيب المدخلات، لا علاقة له بالتجزئة.

مفتاح اختبار، يُقرأ عند الترجمة (للاختبارات وحدها؛ ليس من واجهة اللغة):
  MEEM_DICT_SMALL=<ن>    عتبة القاموس الصغير (الافتراضي 8). 0: جدول تجزئة دائماً، حتى لأصغر قاموس. عدد كبير:
                         كل قاموس بلا جدول (المسار الخطّي لكل الأحجام)، وهو المرجع الذي يُقارن به الناتج.
"""

import os

from llvmlite import ir

from .values import get_llvm_type, dict_header_type
from . import lang_types
from .runtime_lib import FnBuilder, compile_fast, box_alloc, box_allocator, mem_alloc, mem_realloc, _copy_bytes, ALLOC_CTX

I1 = ir.IntType(1)
I8 = ir.IntType(8)
I32 = ir.IntType(32)
I64 = ir.IntType(64)
I8P = I8.as_pointer()
VOID = ir.VoidType()

F_KEYS, F_VALS, F_LIVE, F_CAP, F_HASHES, F_USED, F_INDEX, F_MASK = range(8)
INITIAL_CAPACITY = 8
SMALL_DEFAULT = 8
TOMBSTONE = 0                   # تجزئة المدخل المحذوف
LIVE_BIT = 1 << 63              # في كل تجزئة حية
EMPTY, DELETED = -1, -2         # خانتا الفهارس الخاليتان
# عند امتلاء المدخلات: إن كان المحذوف ربع السعة فأكثر رُصّت في مكانها بلا توسعة؛ وإلا ضوعفت السعة (ورُصّت).
# الربع يضمن أن كل رصّ يحرّر ربع السعة على الأقل، فالرصّ التالي بعد ربع السعة من الإدراجات: كلفة الإدراج ثابتة
# في المتوسط، وقاموس يُدرَج فيه ويُحذف منه بلا نهاية لا تتجاوز سعته 2.67 من ذروة عدد مفاتيحه.
COMPACT_DEAD_DIVISOR = 4

FNV_OFFSET = 0xcbf29ce484222325
FNV_PRIME = 0x100000001b3
MIX_1 = 0xbf58476d1ce4e5b9
MIX_2 = 0x94d049bb133111eb

PROBE = ir.ArrayType(I64, 2)   # ما يكتبه البحث لمن يُدرج أو يحذف: [خانة الفهارس، تجزئة المفتاح]
GENERIC_HEADER = ir.LiteralStructType([I8P, I8P, I32, I32, I64.as_pointer(), I32, I32.as_pointer(), I32])


def settings():
    """عتبة القاموس الصغير (من مفتاح الاختبار MEEM_DICT_SMALL، أو الافتراضية)."""
    try:
        small = int(os.environ.get("MEEM_DICT_SMALL", SMALL_DEFAULT))
    except ValueError:
        small = SMALL_DEFAULT
    return max(0, small)


# خطأ يزرعه الاختبار عمداً في إعادة الذاكرة عند الحذف (tests/test_memory.py)، للتحقق أن الكاشف يلتقطه:
#   "leak": الحذف لا يتخلى عن المفتاح والقيمة.   "double": إعادة القاموس تتخلى عن المحذوف مرة ثانية.
PLANTED_FAULT = None


def planted_fault():
    return PLANTED_FAULT


def _field(b, header, index):
    return b.gep(header, [I32(0), I32(index)])


def _mix(b, x):
    """خاتمة splitmix64: توزّع بتات القيمة كلها على الناتج (مفاتيح متتالية أو مضاعفات لا تتكدس)."""
    x = b.mul(b.xor(x, b.lshr(x, I64(30))), I64(MIX_1))
    x = b.mul(b.xor(x, b.lshr(x, I64(27))), I64(MIX_2))
    x = b.xor(x, b.lshr(x, I64(31)))
    return b.or_(x, I64(LIVE_BIT))


def _shared(cg, name, build):
    cache = cg.__dict__.setdefault("_dict_shared", {})
    if name not in cache:
        cache[name] = build()
    return cache[name]


def hash_int_fn(cg):
    def build():
        f = FnBuilder(cg, "_meem_hash_int", I64, [I64])
        f.b.ret(_mix(f.b, f.args[0]))
        return f.fn
    return _shared(cg, "hash_int", build)


def hash_str_fn(cg):
    """FNV-1a 64 بت على بايتات النص (بطولها)، ثم المازج."""
    def build():
        f = FnBuilder(cg, "_meem_hash_str", I64, [I8P, I64])
        b = f.b
        acc = f.var(I64, I64(FNV_OFFSET))
        data, n = f.args

        def step(i):
            byte = b.zext(b.load(b.gep(data, [i])), I64)
            b.store(b.mul(b.xor(b.load(acc), byte), I64(FNV_PRIME)), acc)

        f.count_loop(n, step)
        b.ret(_mix(b, b.load(acc)))
        return f.fn
    return _shared(cg, "hash_str", build)


def aggregate_key_fields(cg, key_t):
    """
    حقول مفتاح مركّب تُجزَّأ وتُقارَن واحداً واحداً (0.17.0، design-generics 5.7):
    الهيكل حقوله بأنواعها، والتعداد الموسوم وسمه ثم بايتات حمولته (مصفَّرة عند البناء فالحشو محدَّد).
    يرجع [(الفهرس، النوع)] أو None لمفتاح ليس مركّباً.
    """
    if not (isinstance(key_t, tuple) and key_t and key_t[0] in ("struct", "enum")):
        return None
    if key_t[0] == "enum":
        if not lang_types.is_tagged_union(key_t[1]):
            return None             # تعداد بلا حمولة عدد صحيح: المسار العادي
        return [(0, "عدد64"), (1, "بايتات")]
    return list(enumerate(cg.struct_layout(key_t)[1]))


def emit_hash(cg, b, key, key_t):
    fields = aggregate_key_fields(cg, key_t)
    if fields is not None:
        # دمج تجزئات الحقول: h = مزج(h * 31 + تجزئة الحقل)، فمفتاحان متساويان يتجزّآن سواءً
        acc = I64(FNV_OFFSET)
        for idx, ftype in fields:
            part = b.extract_value(key, idx)
            if ftype == "بايتات":
                # [N x i8]: تُجزَّأ بايتاً بايتاً بلا حلقة (N ثابت صغير)
                for i in range(part.type.count):
                    byte = b.zext(b.extract_value(part, i), I64)
                    acc = b.add(b.mul(acc, I64(31)), byte)
                continue
            acc = b.add(b.mul(acc, I64(31)), emit_hash(cg, b, part, ftype))
        return b.call(hash_int_fn(cg), [acc])
    if key_t == "str":
        return b.call(hash_str_fn(cg), [b.extract_value(key, 0), b.extract_value(key, 1)])
    wide = key if key.type == I64 else b.zext(key, I64)
    return b.call(hash_int_fn(cg), [wide])


def reindex_fn(cg):
    """يعيد بناء جدول الفهارس من التجزئات المخزَّنة: void(تجزئات، المستعمل، فهارس، قناع). لا يعتمد على الأنواع."""
    def build():
        f = FnBuilder(cg, "_meem_dict_reindex", VOID, [I64.as_pointer(), I64, I32.as_pointer(), I64], ctx="default")
        compile_fast(f.fn)
        b = f.b
        hashes, used, index, mask = f.args
        memset = cg.extern("memset", ir.FunctionType(I8P, [I8P, I32, I64]))
        b.call(memset, [b.bitcast(index, I8P), I32(255), b.mul(b.add(mask, I64(1)), I64(4))])
        pos = f.var(I64, I64(0))

        def place(i):
            hashed = b.load(b.gep(hashes, [i]))

            def insert():
                b.store(b.and_(hashed, mask), pos)
                f.while_(lambda: b.icmp_signed("!=", b.load(b.gep(index, [b.load(pos)])), I32(EMPTY)),
                         lambda: b.store(b.and_(b.add(b.load(pos), I64(1)), mask), pos))
                b.store(b.trunc(i, I32), b.gep(index, [b.load(pos)]))

            f.if_(b.icmp_unsigned("!=", hashed, I64(TOMBSTONE)), insert)

        f.count_loop(used, place)
        b.ret_void()
        return f.fn
    return _shared(cg, "reindex", build)


def resize_fn(cg, small):
    """
    المدخلات امتلأت: void(الرأس، حجم المفتاح، حجم القيمة). يرصّ الحيّ في مكانه إن وُجد محذوف (الترتيب محفوظ،
    والعدّادات لا تُمسّ: نقل لا نسخ)، ويضاعف السعة إن كان المحذوف أقل من ربعها، ثم يعيد بناء الفهارس إن
    تجاوزت السعة عتبة القاموس الصغير. لا يعتمد على الأنواع: المدخلات تُنقل بايتات.
    """
    def build():
        f = FnBuilder(cg, "_meem_dict_resize", VOID, [GENERIC_HEADER.as_pointer(), I64, I64], ctx="default")
        compile_fast(f.fn)
        b = f.b
        h, key_size, val_size = f.args
        memmove = cg.extern("memmove", ir.FunctionType(I8P, [I8P, I8P, I64]))
        used = b.zext(b.load(_field(b, h, F_USED)), I64)
        live = b.zext(b.load(_field(b, h, F_LIVE)), I64)
        cap = f.var(I64, b.zext(b.load(_field(b, h, F_CAP)), I64))
        dead = b.sub(used, live)

        def compact():
            keys = b.load(_field(b, h, F_KEYS))
            vals = b.load(_field(b, h, F_VALS))
            hashes = b.load(_field(b, h, F_HASHES))
            to = f.var(I64, I64(0))

            def move(i):
                hashed = b.load(b.gep(hashes, [i]))

                def keep():
                    j = b.load(to)

                    def shift():
                        b.call(memmove, [b.gep(keys, [b.mul(j, key_size)]), b.gep(keys, [b.mul(i, key_size)]), key_size])
                        b.call(memmove, [b.gep(vals, [b.mul(j, val_size)]), b.gep(vals, [b.mul(i, val_size)]), val_size])
                        b.store(hashed, b.gep(hashes, [j]))

                    f.if_(b.icmp_unsigned("!=", i, j), shift)
                    b.store(b.add(j, I64(1)), to)

                f.if_(b.icmp_unsigned("!=", hashed, I64(TOMBSTONE)), keep)

            f.count_loop(used, move)
            b.store(b.trunc(live, I32), _field(b, h, F_USED))

        f.if_(b.icmp_unsigned(">", dead, I64(0)), compact)

        def grow():
            old_cap = b.load(cap)
            new_cap = b.mul(old_cap, I64(2))
            b.store(new_cap, cap)
            allocator = box_allocator(b, h)
            for index, size in ((F_KEYS, key_size), (F_VALS, val_size)):
                slot = _field(b, h, index)
                b.store(mem_realloc(cg, b, allocator, b.load(slot), b.mul(old_cap, size), b.mul(new_cap, size)), slot)
            slot = _field(b, h, F_HASHES)

            def grow_hashes():          # قاموس بلا جدول لا تجزئات له
                moved = mem_realloc(cg, b, box_allocator(b, h), b.load(slot), b.mul(old_cap, I64(8)),
                                    b.mul(new_cap, I64(8)))
                b.store(b.bitcast(moved, I64.as_pointer()), slot)

            f.if_(b.icmp_unsigned("!=", b.load(slot), ir.Constant(I64.as_pointer(), None)), grow_hashes)
            b.store(b.trunc(new_cap, I32), _field(b, h, F_CAP))

        f.if_(b.icmp_unsigned("<", b.mul(dead, I64(COMPACT_DEAD_DIVISOR)), b.load(cap)), grow)

        def reindex():
            size = b.mul(b.load(cap), I64(2))
            slot = _field(b, h, F_INDEX)
            # الجدول القديم (إن وُجد) حجمه من قناعه
            old_index = b.load(slot)
            old_bytes = b.select(b.icmp_unsigned("==", old_index, ir.Constant(old_index.type, None)), I64(0),
                                 b.mul(b.add(b.zext(b.load(_field(b, h, F_MASK)), I64), I64(1)), I64(4)))
            moved = mem_realloc(cg, b, box_allocator(b, h), old_index, old_bytes, b.mul(size, I64(4)))
            index = b.bitcast(moved, I32.as_pointer())
            b.store(index, slot)
            mask = b.sub(size, I64(1))
            b.store(b.trunc(mask, I32), _field(b, h, F_MASK))
            b.call(reindex_fn(cg), [b.load(_field(b, h, F_HASHES)), live, index, mask])

        f.if_(b.icmp_unsigned(">", b.load(cap), I64(small)), reindex)
        b.ret_void()
        return f.fn
    return _shared(cg, "resize", build)


def build_helpers(cg, key_t, val_t, tag):
    """
    دوال القاموس لزوج (نوع المفتاح، نوع القيمة): new و find و set و lookup و delete. كل دالة تُولَّد عند أول
    طلب لها (helpers["set"])، فالبرنامج لا يدفع زمن ترجمة ما لا يستدعيه.
    """
    small = settings()
    kty, vty = get_llvm_type(key_t), get_llvm_type(val_t)
    hdr = dict_header_type(key_t, val_t)
    hp, kp, vp = hdr.as_pointer(), kty.as_pointer(), vty.as_pointer()
    hashes_p, index_p = I64.as_pointer(), I32.as_pointer()

    def key_equal(b, stored, key):
        if key_t == "str":
            # الطول أولاً، ثم البايتات (بلا تحويل إلى نص C ولا نسخ): أرخص مقارنة في البحث الخطّي والسبر
            n = b.extract_value(key, 1)
            # الطول، ثم البايت الأول بلا نداء (أغلب المفاتيح المختلفة تختلف فيه؛ الطول صفر يكفيه الطول)
            first = lambda value: b.load(b.extract_value(value, 0))
            same_len = b.and_(b.icmp_unsigned("==", b.extract_value(stored, 1), n),
                              b.or_(b.icmp_unsigned("==", n, I64(0)),
                                    b.icmp_unsigned("==", first(stored), first(key))))
            fn = b.block.function
            cmp_bb, done_bb = fn.append_basic_block("key_bytes"), fn.append_basic_block("key_equal")
            start_bb = b.block
            b.cbranch(same_len, cmp_bb, done_bb)
            b.position_at_end(cmp_bb)
            memcmp = cg.extern("memcmp", ir.FunctionType(I32, [I8P, I8P, I64]))
            bytes_equal = b.icmp_signed("==", b.call(memcmp, [b.extract_value(stored, 0), b.extract_value(key, 0),
                                                              b.extract_value(key, 1)]), I32(0))
            cmp_end = b.block
            b.branch(done_bb)
            b.position_at_end(done_bb)
            result = b.phi(I1)
            result.add_incoming(I1(0), start_bb)
            result.add_incoming(bytes_equal, cmp_end)
            return result
        fields = aggregate_key_fields(cg, key_t)
        if fields is not None:
            # مفتاح مركّب: حقلاً حقلاً، وحقل النص بمقارنة بايتاته (0.17.0)
            result = None
            for idx, ftype in fields:
                ls, rs = b.extract_value(stored, idx), b.extract_value(key, idx)
                if ftype == "بايتات":
                    for i in range(ls.type.count):
                        part = b.icmp_unsigned("==", b.extract_value(ls, i), b.extract_value(rs, i))
                        result = part if result is None else b.and_(result, part)
                    continue
                part = key_equal_of(b, ls, rs, ftype)
                result = part if result is None else b.and_(result, part)
            return result if result is not None else I1(1)
        return b.icmp_unsigned("==", stored, key)

    def key_equal_of(b, stored, key, t):
        """مساواة قيمتين من النوع t داخل مقارنة مفتاح مركّب."""
        if t == "str":
            memcmp = cg.extern("memcmp", ir.FunctionType(I32, [I8P, I8P, I64]))
            n = b.extract_value(key, 1)
            same_len = b.icmp_unsigned("==", b.extract_value(stored, 1), n)
            # الطول مختلف ← غير متساويين؛ وإلا بايتات بطول المفتاح (memcmp بطول صفر يرجع 0)
            bytes_equal = b.icmp_signed("==", b.call(memcmp, [b.extract_value(stored, 0),
                                                             b.extract_value(key, 0), n]), I32(0))
            return b.and_(same_len, bytes_equal)
        nested = aggregate_key_fields(cg, t)
        if nested is not None:
            result = None
            for idx, ftype in nested:
                part = key_equal_of(b, b.extract_value(stored, idx), b.extract_value(key, idx), ftype)
                result = part if result is None else b.and_(result, part)
            return result if result is not None else I1(1)
        return b.icmp_unsigned("==", stored, key)

    # ---------------- موضع مفتاح: رقم مدخله أو -1. مع جدول الفهارس يكتب في probe زوجاً: [0] الخانة التي انتهى عندها
    #                  السبر (خانة المدخل إن وُجد، وأول خانة فارغة إن لم يوجد)، و[1] تجزئة المفتاح.
    #                  بلا جدول: بحث خطّي في المدخلات بمقارنة المفاتيح، بلا حساب تجزئة ولا كتابة في probe.
    def build_locate():
        f = FnBuilder(cg, f"_dict_locate_{tag}", I64, [hp, kty, PROBE.as_pointer()])
        f.fn.attributes.add("alwaysinline")     # نداء أقل في كل بحث وإدراج؛ الحذف (optnone) يستدعيها نداءً
        b = f.b
        h, key, probe_out = f.args
        slot_out = b.gep(probe_out, [I32(0), I32(0)])
        hash_out = b.gep(probe_out, [I32(0), I32(1)])
        keys = b.load(_field(b, h, F_KEYS))
        index = b.load(_field(b, h, F_INDEX))

        def scan():
            # بلا جدول لا شواهد (الحذف هناك بالإزاحة): كل مدخل حيّ
            used = b.zext(b.load(_field(b, h, F_USED)), I64)
            f.count_loop(used, lambda i: f.if_(key_equal(b, b.load(b.gep(keys, [i])), key), lambda: b.ret(i)))
            b.ret(I64(-1))

        f.if_(b.icmp_unsigned("==", index, ir.Constant(index_p, None)), scan)
        hashes = b.load(_field(b, h, F_HASHES))
        hashed = emit_hash(cg, b, key, key_t)
        b.store(hashed, hash_out)
        mask = b.zext(b.load(_field(b, h, F_MASK)), I64)
        pos = f.var(I64, b.and_(hashed, mask))

        def probe():
            at = b.load(pos)
            entry = b.load(b.gep(index, [at]))

            def stop():
                b.store(at, slot_out)
                b.ret(I64(-1))

            f.if_(b.icmp_signed("==", entry, I32(EMPTY)), stop)

            def candidate():
                e = b.zext(entry, I64)

                def found():
                    b.store(at, slot_out)
                    b.ret(e)

                f.if_(b.icmp_unsigned("==", b.load(b.gep(hashes, [e])), hashed),
                      lambda: f.if_(key_equal(b, b.load(b.gep(keys, [e])), key), found))

            f.if_(b.icmp_signed(">=", entry, I32(0)), candidate)
            b.store(b.and_(b.add(at, I64(1)), mask), pos)

        f.while_(lambda: I1(1), probe)
        b.unreachable()
        return f.fn

    # ---------------- البحث عن مفتاح: رقم مدخله أو -1
    def build_find():
        locate_fn = built("locate")
        f = FnBuilder(cg, f"_dict_find_{tag}", I64, [hp, kty])
        b = f.b
        h, key = f.args
        b.ret(b.call(locate_fn, [h, key, b.alloca(PROBE)]))
        return f.fn

    # ---------------- إنشاء قاموس فارغ
    def build_new():
        f = FnBuilder(cg, f"_dict_new_{tag}", hp, [], ctx="param")
        b = f.b
        h = b.bitcast(box_alloc(cg, b, cg.sizeof(b, hdr)), hp)
        allocator = box_allocator(b, h)
        cap = I64(INITIAL_CAPACITY)
        b.store(b.bitcast(mem_alloc(cg, b, allocator, b.mul(cg.sizeof(b, kty), cap)), kp), _field(b, h, F_KEYS))
        b.store(b.bitcast(mem_alloc(cg, b, allocator, b.mul(cg.sizeof(b, vty), cap)), vp), _field(b, h, F_VALS))
        b.store(I32(0), _field(b, h, F_LIVE))
        b.store(I32(INITIAL_CAPACITY), _field(b, h, F_CAP))
        b.store(I32(0), _field(b, h, F_USED))
        if INITIAL_CAPACITY > small:
            size = INITIAL_CAPACITY * 2
            raw = mem_alloc(cg, b, allocator, I64(size * 4))
            b.call(cg.extern("memset", ir.FunctionType(I8P, [I8P, I32, I64])), [raw, I32(255), I64(size * 4)])
            b.store(b.bitcast(raw, index_p), _field(b, h, F_INDEX))
            b.store(I32(size - 1), _field(b, h, F_MASK))
            b.store(b.bitcast(mem_alloc(cg, b, allocator, b.mul(I64(8), cap)), hashes_p), _field(b, h, F_HASHES))
        else:
            # قاموس صغير: لا جدول ولا تجزئات (التنفيذ الخطّي كما كان، بلا كلفة إضافية)
            b.store(ir.Constant(index_p, None), _field(b, h, F_INDEX))
            b.store(I32(0), _field(b, h, F_MASK))
            b.store(ir.Constant(hashes_p, None), _field(b, h, F_HASHES))
        b.ret(h)
        return f.fn

    # ---------------- إضافة/تعديل عنصر
    def build_set():
        locate_fn = built("locate")
        f = FnBuilder(cg, f"_dict_set_{tag}", VOID, [hp, kty, vty], ctx="default")
        b = f.b
        h, key, val = f.args
        probe = b.alloca(PROBE)
        slot = b.gep(probe, [I32(0), I32(0)])
        entry = b.call(locate_fn, [h, key, probe])

        def update():
            # مفتاح موجود: القيمة تُستبدل في موضعها (موضع المفتاح ونسخته لا يتغيران)
            target = b.gep(b.load(_field(b, h, F_VALS)), [entry])
            b.store(val, target)
            b.ret_void()

        f.if_(b.icmp_signed(">=", entry, I64(0)), update)

        def no_index():
            return b.icmp_unsigned("==", b.load(_field(b, h, F_INDEX)), ir.Constant(index_p, None))

        def make_room():
            # قاموس صغير يتجاوز العتبة بهذه التوسعة: يصير جدول تجزئة. تُحسب تجزئات مدخلاته (كلها حية:
            # لا شواهد بلا جدول) قبل أن يبني resize جدول الفهارس منها.
            def hash_entries():
                keys = b.load(_field(b, h, F_KEYS))
                cap64 = b.zext(b.load(_field(b, h, F_CAP)), I64)
                hashes = b.bitcast(mem_alloc(cg, b, box_allocator(b, h), b.mul(cap64, I64(8))), hashes_p)
                b.store(hashes, _field(b, h, F_HASHES))
                f.count_loop(b.zext(b.load(_field(b, h, F_USED)), I64),
                             lambda i: b.store(emit_hash(cg, b, b.load(b.gep(keys, [i])), key_t), b.gep(hashes, [i])))

            crossing = b.icmp_unsigned(">", b.mul(b.zext(b.load(_field(b, h, F_CAP)), I64), I64(2)), I64(small))
            f.if_(b.and_(no_index(), crossing), hash_entries)
            generic = b.bitcast(h, GENERIC_HEADER.as_pointer())
            b.call(resize_fn(cg, small), [generic, cg.sizeof(b, kty), cg.sizeof(b, vty)])
            # الفهارس أُعيد بناؤها (أو أُنشئت): خانة المدخل الجديد وتجزئته تُحسبان من جديد
            f.if_(b.not_(no_index()), lambda: b.call(locate_fn, [h, key, probe]))

        f.if_(b.icmp_unsigned(">=", b.load(_field(b, h, F_USED)), b.load(_field(b, h, F_CAP))), make_room)
        used = b.load(_field(b, h, F_USED))
        at = b.zext(used, I64)
        key_slot = b.gep(b.load(_field(b, h, F_KEYS)), [at])
        val_slot = b.gep(b.load(_field(b, h, F_VALS)), [at])
        if key_t == "str":
            # القاموس ينسخ مفتاحه النصي من مخصصه هو (القرار 3): لا يتبع عمر نص قد يحرره صاحبه
            # بسياق حجز محلي مخصصه مخصص القاموس (runtime_lib.alloc_ctx)، يُرى في هذه الدالة وحدها
            entry = ir.IRBuilder(b.block.function.entry_basic_block)
            entry.position_at_start(b.block.function.entry_basic_block)
            local = entry.alloca(ALLOC_CTX)          # في أول الدالة: لا ينمو المكدس إن كان الموضع في حلقة
            for index, value in enumerate((box_allocator(b, h), I32(0), ir.Constant(I8P, None))):
                b.store(value, b.gep(local, [I32(0), I32(index)]))
            cg.alloc_ctx_stack.append((b.block.function, b.bitcast(local, I8P)))
            try:
                key = cg.fresh_str(_copy_bytes(cg, b, b.extract_value(key, 0), b.extract_value(key, 1)), b)
            finally:
                cg.alloc_ctx_stack.pop()
        b.store(key, key_slot)
        b.store(val, val_slot)
        b.store(b.add(used, I32(1)), _field(b, h, F_USED))
        b.store(b.add(b.load(_field(b, h, F_LIVE)), I32(1)), _field(b, h, F_LIVE))
        index = b.load(_field(b, h, F_INDEX))

        def enter_index():
            b.store(b.load(b.gep(probe, [I32(0), I32(1)])), b.gep(b.load(_field(b, h, F_HASHES)), [at]))
            b.store(used, b.gep(index, [b.load(slot)]))

        f.if_(b.icmp_unsigned("!=", index, ir.Constant(index_p, None)), enter_index)
        b.ret_void()
        return f.fn

    # ---------------- مؤشر إلى قيمة مفتاح (أو null)
    def build_lookup():
        locate_fn = built("locate")
        f = FnBuilder(cg, f"_dict_lookup_{tag}", vp, [hp, kty])
        b = f.b
        h, key = f.args
        entry = b.call(locate_fn, [h, key, b.alloca(PROBE)])
        f.if_(b.icmp_signed("<", entry, I64(0)), lambda: b.ret(ir.Constant(vp, None)))
        b.ret(b.gep(b.load(_field(b, h, F_VALS)), [entry]))
        return f.fn

    # ---------------- حذف مفتاح: يرجع هل كان موجوداً
    def build_delete():
        locate_fn = built("locate")
        f = FnBuilder(cg, f"_dict_del_{tag}", I1, [hp, kty], ctx="default")
        compile_fast(f.fn)
        b = f.b
        h, key = f.args
        probe = b.alloca(PROBE)
        slot = b.gep(probe, [I32(0), I32(0)])
        entry = b.call(locate_fn, [h, key, probe])
        f.if_(b.icmp_signed("<", entry, I64(0)), lambda: b.ret(I1(0)))
        keys = b.load(_field(b, h, F_KEYS))
        vals = b.load(_field(b, h, F_VALS))
        if key_t == "str" and planted_fault() != "leak":
            cg.str_free_buffer(b, b.load(b.gep(keys, [entry])), box_allocator(b, h))     # نسخة القاموس من المفتاح
        live = b.sub(b.load(_field(b, h, F_LIVE)), I32(1))
        b.store(live, _field(b, h, F_LIVE))
        index = b.load(_field(b, h, F_INDEX))
        has_index = b.icmp_unsigned("!=", index, ir.Constant(index_p, None))

        def shift():
            # بلا جدول (قاموس صغير): ما بعد المحذوف يُزاح مكانه، فلا شواهد
            memmove = cg.extern("memmove", ir.FunctionType(I8P, [I8P, I8P, I64]))
            following = b.add(entry, I64(1))
            tail = b.sub(b.zext(b.load(_field(b, h, F_USED)), I64), following)
            for array, size in ((keys, cg.sizeof(b, kty)), (vals, cg.sizeof(b, vty))):
                b.call(memmove, [b.bitcast(b.gep(array, [entry]), I8P), b.bitcast(b.gep(array, [following]), I8P),
                                 b.mul(tail, size)])
            b.store(live, _field(b, h, F_USED))
            b.ret(I1(1))

        f.if_(b.not_(has_index), shift)
        # مع الجدول: المدخل يبقى في موضعه شاهداً (لا إزاحة): الحذف ثابت الزمن، وإدراج المفتاح ثانيةً يذهب إلى الآخر
        if planted_fault() != "double":
            b.store(ir.Constant(kty, None), b.gep(keys, [entry]))
        b.store(I64(TOMBSTONE), b.gep(b.load(_field(b, h, F_HASHES)), [entry]))
        b.store(I32(DELETED), b.gep(index, [b.load(slot)]))

        def reset():
            # فرغ القاموس: لا شواهد تبقى
            b.store(I32(0), _field(b, h, F_USED))
            memset = cg.extern("memset", ir.FunctionType(I8P, [I8P, I32, I64]))
            size = b.mul(b.add(b.zext(b.load(_field(b, h, F_MASK)), I64), I64(1)), I64(4))
            b.call(memset, [b.bitcast(index, I8P), I32(255), size])

        f.if_(b.icmp_unsigned("==", live, I32(0)), reset)
        b.ret(I1(1))
        return f.fn

    builders = {"locate": build_locate, "find": build_find, "new": build_new, "set": build_set,
                "lookup": build_lookup, "delete": build_delete}
    functions = {}

    def built(name):
        if name not in functions:
            functions[name] = builders[name]()
        return functions[name]

    return LazyHelpers(built)


class LazyHelpers:
    """helpers["set"]: دالة القاموس بهذا الاسم، مولَّدةً عند أول طلب."""

    def __init__(self, built):
        self._built = built

    def __getitem__(self, name):
        return self._built(name)


def entry_is_owned(b, header, i):
    """هل يملك القاموس مرجعَي المدخل رقم i (فيتخلى عنهما عند إعادته)؟ الحيّ نعم، والمحذوف لا."""
    if planted_fault() == "double":
        return I1(1)
    return entry_is_live(b, header, i)


def entry_is_live(b, header, i):
    """
    هل المدخل رقم i (i64) حيّ (ليس شاهداً محذوفاً)؟ قاموس بلا تجزئات (صغير، بلا جدول) كل مدخلاته حية.
    يولّد كتلتين: المولّد يتابع بعد الاستدعاء في الكتلة التي ينتهي عندها.
    """
    hashes = b.load(_field(b, header, F_HASHES))
    start = b.block
    check = b.append_basic_block("entry_hash")
    done = b.append_basic_block("entry_live")
    b.cbranch(b.icmp_unsigned("==", hashes, ir.Constant(hashes.type, None)), done, check)
    b.position_at_end(check)
    alive = b.icmp_unsigned("!=", b.load(b.gep(hashes, [i])), I64(TOMBSTONE))
    b.branch(done)
    b.position_at_end(done)
    result = b.phi(I1)
    result.add_incoming(I1(1), start)
    result.add_incoming(alive, check)
    return result


def used_count(b, header):
    """عدد المدخلات ومنها المحذوفة (i32): حدّ المرور على المدخلات."""
    return b.load(_field(b, header, F_USED))
