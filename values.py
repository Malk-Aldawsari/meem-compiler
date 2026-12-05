# my_compiler/values.py

import llvmlite.ir as ir

# قيمة النص (انظر get_llvm_type): { i8* البايتات، i64 الطول بالبايتات، i8* المالك }
STR_TYPE = ir.LiteralStructType([ir.IntType(8).as_pointer(), ir.IntType(64), ir.IntType(8).as_pointer()])

I32 = ir.IntType(32)


# أنواع LLVM المسمّاة للهياكل: اسم الهيكل -> نوعه. نوع الهيكل في المجمّع اسمه وحده ("struct", الاسم)،
# والمولّد يسجّل نوع LLVM عند تعريف الهيكل (ويفرغ السجل عند بدء كل ترجمة).
class _StructTypes(dict):
    """النوع المسمّى يُعلن عند أول طلب (قد يُذكر هيكل قبل تسجيل جسمه)، وجسمه يُملأ عند تسجيله."""
    context = None

    def __missing__(self, name):
        self[name] = self.context.get_identified_type(f"struct.{name}")
        return self[name]


STRUCT_LLVM_TYPES = _StructTypes()

# أنواع LLVM للتعدادات الموسومة: اسم التعداد -> نوعه. يُفرغ عند بدء كل ترجمة.
_TAGGED_UNION_LLVM_TYPES = {}


def _llvm_type_align(t):
    """محاذاة ABI للنوع t في x86-64 (بالبايت)."""
    if isinstance(t, ir.IntType):
        return min(t.width // 8, 8)
    if isinstance(t, ir.FloatType):
        return 4
    if isinstance(t, ir.DoubleType):
        return 8
    if isinstance(t, ir.PointerType):
        return 8
    if isinstance(t, ir.ArrayType):
        return _llvm_type_align(t.element)
    if isinstance(t, ir.LiteralStructType):
        return max((_llvm_type_align(e) for e in t.elements), default=1)
    return 8


def _llvm_type_size(t):
    """حجم ABI للنوع t في x86-64 (بالبايت)، مع الحشو النهائي."""
    if isinstance(t, ir.IntType):
        return t.width // 8
    if isinstance(t, ir.FloatType):
        return 4
    if isinstance(t, ir.DoubleType):
        return 8
    if isinstance(t, ir.PointerType):
        return 8
    if isinstance(t, ir.ArrayType):
        return _llvm_type_size(t.element) * t.count
    if isinstance(t, ir.LiteralStructType):
        offset, max_align = 0, 1
        for elem in t.elements:
            a = _llvm_type_align(elem)
            max_align = max(max_align, a)
            offset = (offset + a - 1) & ~(a - 1)
            offset += _llvm_type_size(elem)
        return (offset + max_align - 1) & ~(max_align - 1)
    return 8


def _tagged_union_llvm_type(name):
    """نوع LLVM للتعداد الموسوم: {وسم i64، حمولة [N x i8]} حيث N = أكبر حجم حمولة مقرَّب لأعلى لمضاعف 8."""
    cached = _TAGGED_UNION_LLVM_TYPES.get(name)
    if cached is not None:
        return cached
    from . import lang_types as _lt
    payloads = _lt.ENUM_INFO[name].get("payloads", [])
    max_size = 0
    for payload in payloads:
        if payload:
            field_llvm_types = [get_llvm_type(ft) for _fn, ft in payload]
            payload_struct = ir.LiteralStructType(field_llvm_types)
            size = _llvm_type_size(payload_struct)
            if size > max_size:
                max_size = size
    n = max(((max_size + 7) // 8) * 8, 8)   # مضاعف 8 على الأقل
    tu_type = ir.LiteralStructType([ir.IntType(64), ir.ArrayType(ir.IntType(8), n)])
    _TAGGED_UNION_LLVM_TYPES[name] = tu_type
    return tu_type


def dict_header_type(key_type, val_type):
    """
    رأس القاموس في الذاكرة (على الكومة)، جدول تجزئة يحفظ ترتيب الإدراج (انظر dict_impl.py):
        { مفاتيح*، قيم*، الحيّ (i32)، السعة (i32)، تجزئات* (i64)، المستعمل (i32)، فهارس* (i32)، قناع (i32) }
    «الحيّ» عدد المفاتيح (ما تعطيه طول)؛ «المستعمل» عدد المدخلات ومنها المحذوفة.
    """
    return ir.LiteralStructType([
        get_llvm_type(key_type).as_pointer(),
        get_llvm_type(val_type).as_pointer(),
        ir.IntType(32),
        ir.IntType(32),
        ir.IntType(64).as_pointer(),
        ir.IntType(32),
        ir.IntType(32).as_pointer(),
        ir.IntType(32),
    ])


def get_llvm_type(vtype):
    """
    تحويل أنواع البيانات في المجمع إلى أنواع LLVM IR الموازية لها.

    هذا هو نوع "خانة التخزين" للقيمة:
      - الأنواع المفردة: النوع نفسه (عدد = i64، كسر = double، ...).
      - المصفوفة / الهيكل: النوع المركّب نفسه (يُخزَّن بالنسخ).
      - القائمة: مؤشر إلى رأسها { مؤشر_البيانات, العدد (i32), السعة (i32) } على الكومة (دلالة مرجعية).
      - القاموس: مؤشر إلى رأس القاموس المخزَّن على الكومة (دلالة مرجعية).
      - مؤشر[ن]: مؤشر إلى خانة من نوع تخزين ن أنشأتها جديد().
    """
    if isinstance(vtype, tuple):
        kind = vtype[0]
        if kind == 'array':
            return ir.ArrayType(get_llvm_type(vtype[1]), vtype[2])
        if kind == 'list':
            return ir.LiteralStructType([
                get_llvm_type(vtype[1]).as_pointer(),
                ir.IntType(32),
                ir.IntType(32),
            ]).as_pointer()
        if kind == 'dict':
            return dict_header_type(vtype[1], vtype[2]).as_pointer()
        if kind == 'struct':
            return STRUCT_LLVM_TYPES[vtype[1]]
        if kind == 'ptr':
            # مؤشر إلى خانة على الكومة فيها قيمة من النوع المشار إليه (بنوع تخزينه)
            return get_llvm_type(vtype[1]).as_pointer()
        if kind == 'slice':
            # شريحة: { مؤشر العناصر، عددها i64، مالك الكتلة i8* } بالقيمة. المالك بداية الكتلة التي أُخذت منها
            # (أو فارغ لذاكرة من C): وضع الكشف يعرف به إن حُرّرت الكتلة؛ ولا يُقرأ في الوضع العادي.
            return ir.LiteralStructType([get_llvm_type(vtype[1]).as_pointer(), ir.IntType(64),
                                         ir.IntType(8).as_pointer()])
        if kind == 'enum':
            from . import lang_types as _lt
            if _lt.is_tagged_union(vtype[1]):
                # التعداد الموسوم (0.15.0): {وسم i64، حمولة [N x i8]} حيث N = أكبر حجم حمولة (محاذاة 8 بايت)
                return _tagged_union_llvm_type(vtype[1])
            # التعداد البسيط: قيمة العضو في عرض التعداد (0.14.0؛ بلا عرض مكتوب i32)
            return ir.IntType(_lt.NUMERIC_INFO[_lt.enum_width(vtype[1])][0])
        if kind == 'opt':
            # ن؟ (0.11.0، docs/design-0.11.md القسم 14.2): ما تمثيله مؤشر بالتمثيل نفسه ولاشيء المؤشر الفارغ؛
            # والقيم { موجود i1، القيمة } ولاشيء موجود = 0
            from .lang_types import is_pointer_like
            if vtype[1] == 'error':
                # error? (0.19.0): رقم الخطأ وحده، و«لاشيء» هو الصفر — بلا غلاف ولا بتّ إضافي
                return ir.IntType(32)
            if is_pointer_like(vtype[1]):
                return get_llvm_type(vtype[1])
            return ir.LiteralStructType([ir.IntType(1), get_llvm_type(vtype[1])])
        if kind == 'fallible':
            # !ن: { رقم الخطأ i32 (0 نجاح)، القيمة } بالقيمة؛ و!فراغ { رقم الخطأ } وحده
            inner = [] if vtype[1] == 'void' else [get_llvm_type(vtype[1])]
            return ir.LiteralStructType([ir.IntType(32)] + inner)
        if kind == 'func':
            # مؤشر دالة ميم: بتوقيع نسختها (الهياكل والمصفوفات والشرائح معاملاتٍ بمؤشر، كما في codegen.param_llvm_type)
            params = [get_llvm_type(p).as_pointer() if isinstance(p, tuple) and p[0] in ('array', 'struct', 'slice')
                      else get_llvm_type(p) for p in vtype[1]]
            return ir.FunctionType(get_llvm_type(vtype[2]), params).as_pointer()
        raise TypeError(f"an unsupported compound data type: {kind}")

    if vtype == 'int':
        return ir.IntType(64)
    elif vtype == 'float':
        return ir.DoubleType()
    elif vtype == 'f32':
        return ir.FloatType()
    elif vtype in ('i8', 'i16', 'i32', 'u8', 'u16', 'u32', 'u64'):
        # الأعداد بأحجامها (0.12.0): البتات من الاسم، والإشارة في العمليات لا في النوع
        return ir.IntType(int(vtype[1:]))
    elif vtype == 'str':
        # النص شريحة لا تملك (0.7.0، docs/manual-memory.md): { البايتات، طولها، المالك } بالقيمة. المالك بداية مخزن
        # النص الذي فيه البايتات (رأسه { السعة، المستعمل }) أو لاشيء لنص حرفيّ ونص لا يُلحق به في مكانه.
        return STR_TYPE
    elif vtype == 'bool':
        return ir.IntType(1)
    elif vtype == 'char':
        return ir.IntType(32)
    elif vtype == 'none':
        return ir.PointerType(ir.IntType(8))
    elif vtype == 'rawptr':
        return ir.PointerType(ir.IntType(8))        # مؤشر C خام (void *): معتم، لا يُفك
    elif vtype == 'error':
        return ir.IntType(32)                       # رقم الخطأ (lang_types.ERROR_NAMES)
    elif vtype == 'allocator':
        return ir.PointerType(ir.IntType(8))        # مقبض مخصص: مؤشر إلى حالته (allocators.STATE)
    elif vtype == 'void':
        return ir.VoidType()

    raise TypeError(f"an unsupported data type: {vtype}")


def get_type_size(vtype):
    """حجم تقريبي بالبايت (للاستخدامات القديمة؛ المولّد يستخدم sizeof الحقيقي)."""
    if vtype in ("int", "float", "str", "none"):
        return 8
    elif vtype == "char":
        return 4
    elif vtype == "bool":
        return 1
    elif isinstance(vtype, tuple):
        kind = vtype[0]
        if kind == "array":
            return vtype[2] * get_type_size(vtype[1])
        elif kind == "list":
            return 16
        elif kind == "dict":
            return 8
        elif kind == "struct":
            return 64
    return 8


class StringPool:
    def __init__(self, module):
        self.module = module
        self.cache = {}
        self.counter = 0

    def get_global_string_ptr(self, builder, text):
        if text in self.cache:
            gvar = self.cache[text]
        else:
            self.counter += 1
            name = f"str_pool_{self.counter}"
            encoded = (text + "\0").encode("utf-8")
            char_ty = ir.IntType(8)
            arr_ty = ir.ArrayType(char_ty, len(encoded))
            # bytearray يُكتب في IR كنص واحد c"..." (بناء ثابت لكل بايت أبطأ بمراتب ويضخّم IR)
            c_str = ir.Constant(arr_ty, bytearray(encoded))

            gvar = ir.GlobalVariable(self.module, arr_ty, name=name)
            gvar.linkage = "internal"
            gvar.global_constant = True
            gvar.initializer = c_str
            self.cache[text] = gvar

        # تعبير ثابت (لا تعليمة في الكتلة الحالية): استعمال النص لا يضيف شيئاً إلى الكود المولَّد
        return gvar.gep([ir.IntType(32)(0), ir.IntType(32)(0)])


def create_utf8_encode_func(module):
    i32 = ir.IntType(32)
    i8 = ir.IntType(8)
    fn_ty = ir.FunctionType(ir.VoidType(), [i32, i8.as_pointer()])
    fn = ir.Function(module, fn_ty, name="_utf8_encode")

    entry = fn.append_basic_block("entry")
    builder = ir.IRBuilder(entry)
    cp, buf = fn.args

    b_ascii = fn.append_basic_block("ascii")
    b_2byte_chk = fn.append_basic_block("chk_2byte")
    b_2byte = fn.append_basic_block("two_byte")
    b_3byte_chk = fn.append_basic_block("chk_3byte")
    b_3byte = fn.append_basic_block("three_byte")
    b_4byte = fn.append_basic_block("four_byte")
    b_end = fn.append_basic_block("end")

    is_ascii = builder.icmp_unsigned("<=", cp, i32(127))
    builder.cbranch(is_ascii, b_ascii, b_2byte_chk)

    builder.position_at_end(b_ascii)
    b0 = builder.trunc(cp, i8)
    builder.store(b0, builder.gep(buf, [i32(0)]))
    builder.store(i8(0), builder.gep(buf, [i32(1)]))
    builder.branch(b_end)

    builder.position_at_end(b_2byte_chk)
    is_2b = builder.icmp_unsigned("<=", cp, i32(2047))
    builder.cbranch(is_2b, b_2byte, b_3byte_chk)

    builder.position_at_end(b_2byte)
    b0 = builder.trunc(builder.or_(i32(0xC0), builder.lshr(cp, i32(6))), i8)
    b1 = builder.trunc(builder.or_(i32(0x80), builder.and_(cp, i32(0x3F))), i8)
    builder.store(b0, builder.gep(buf, [i32(0)]))
    builder.store(b1, builder.gep(buf, [i32(1)]))
    builder.store(i8(0), builder.gep(buf, [i32(2)]))
    builder.branch(b_end)

    builder.position_at_end(b_3byte_chk)
    is_3b = builder.icmp_unsigned("<=", cp, i32(65535))
    builder.cbranch(is_3b, b_3byte, b_4byte)

    builder.position_at_end(b_3byte)
    b0 = builder.trunc(builder.or_(i32(0xE0), builder.lshr(cp, i32(12))), i8)
    b1 = builder.trunc(builder.or_(i32(0x80), builder.and_(builder.lshr(cp, i32(6)), i32(0x3F))), i8)
    b2 = builder.trunc(builder.or_(i32(0x80), builder.and_(cp, i32(0x3F))), i8)
    builder.store(b0, builder.gep(buf, [i32(0)]))
    builder.store(b1, builder.gep(buf, [i32(1)]))
    builder.store(b2, builder.gep(buf, [i32(2)]))
    builder.store(i8(0), builder.gep(buf, [i32(3)]))
    builder.branch(b_end)

    builder.position_at_end(b_4byte)
    b0 = builder.trunc(builder.or_(i32(0xF0), builder.lshr(cp, i32(18))), i8)
    b1 = builder.trunc(builder.or_(i32(0x80), builder.and_(builder.lshr(cp, i32(12)), i32(0x3F))), i8)
    b2 = builder.trunc(builder.or_(i32(0x80), builder.and_(builder.lshr(cp, i32(6)), i32(0x3F))), i8)
    b3 = builder.trunc(builder.or_(i32(0x80), builder.and_(cp, i32(0x3F))), i8)
    builder.store(b0, builder.gep(buf, [i32(0)]))
    builder.store(b1, builder.gep(buf, [i32(1)]))
    builder.store(b2, builder.gep(buf, [i32(2)]))
    builder.store(b3, builder.gep(buf, [i32(3)]))
    builder.store(i8(0), builder.gep(buf, [i32(4)]))
    builder.branch(b_end)

    builder.position_at_end(b_end)
    builder.ret_void()
    return fn