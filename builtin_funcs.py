# my_compiler/builtin_funcs.py
"""
الجدول الموحّد للدوال المدمجة.

كل دالة مدمجة صنف واحد يرث Builtin ويُسجَّل بـ @register، ويحمل كل ما يلزمها:
  * names     : الاسم (الأول هو الأساسي، والبقية مرادفات إملائية).
  * usage     : الصيغة التي تظهر في تلميحات الأخطاء.
  * summary   : وصف من سطر واحد (يُعرض في المحرر مع الصيغة عبر --list-keywords).
  * min_args / max_args : عدد الوسائط المقبول (يُفحص آلياً)؛ max_args = None بلا حد أعلى.
  * returns   : نوع القيمة المرجعة ("void" للأوامر).
  * check()   : الفحص الدلالي لأنواع الوسائط (يُستدعى فقط إن كانت كلها معروفة).
  * emit()    : توليد كود LLVM، ويرجع (القيمة، النوع).

لإضافة دالة مدمجة جديدة يكفي إضافة صنف هنا؛ المحلل النحوي يعاملها كاستدعاء
عادي، والمحلل الدلالي ومولّد الكود يجدانها عبر resolve_builtin().

الأعلام:
  * pure      : بلا أثر جانبي، فاستخدامها كجملة مستقلة يستحق تحذيراً.
  * keyword   : اسم محجوز لا يصلح اسماً لمتغير ويجب أن يتبعه '(' (الأوامر القديمة).
                غير المحجوزة يمكن أن تحجبها دالة أو هيكل يعرّفه المستخدم بالاسم نفسه.
  * loop_only : لا تُستخدم إلا في رأس حلقة 'for' (مثل مدى).
  * joins_args: تأخذ نصاً يُبنى عادةً بالدمج، فتقبل أي عدد من الوسائط مفصولة بفاصلة
                وتدمجها بالترتيب بلا فاصل:  اطبع("يا", " هلا")  ≡  اطبع("يا" + " هلا").
                يكفي ضبط هذا العلم و max_args = None؛ الفحص الدلالي المشترك (ومنه ذكر رقم
                الوسيط في رسائل الأخطاء) يجري في المحلل الدلالي لكل الدوال التي تحمله.
"""

from llvmlite import ir

from .ast_nodes import VarNode, FuncCallNode, GetFieldNode, IndexNode
from . import lang_types
from .lang_types import UNKNOWN, CONTAINER_KINDS, type_to_arabic, is_aggregate_like, is_pointer
from .values import get_llvm_type
from .message_ids import runtime_id

I8 = ir.IntType(8)
I32 = ir.IntType(32)
I64 = ir.IntType(64)
I8P = I8.as_pointer()
DOUBLE = ir.DoubleType()

BUILTINS = {}


class Builtin:
    names = ()
    usage = ""
    summary = ""          # وصف من سطر واحد يظهر في تلميحات المحرر
    returns_label = None  # وصف نوع الإرجاع حين لا يكون نوعاً ثابتاً (مثل نسخ)
    min_args = 1
    max_args = 1
    returns = "void"
    pure = False
    keyword = False
    loop_only = False
    internal = False      # دالة داخلية للمكتبة القياسية (std_intrinsics.py): لا تُرى من برنامج المستخدم
    removed = False       # أُزيلت (0.12.0): لا تُسرد، لكن استدعاؤها يصل إلى check فيقول البديل (E0470) لا «غير معرّفة»
    type_args = ()        # مواضع وسائط هي أنواع مكتوبة لا قيم (احجز(عدد, 10)): يحلّها المحلل نوعاً
    # تبني نصاً جديداً: وسيط مخصص أخير اختياري (يُعرف بنوعه) تُحجز منه، وإلا الافتراضي (0.7.0)
    takes_allocator = False
    joins_args = False
    special = None        # "new" / "deref" / "free": مدمجات المؤشرات التي يعاملها المحلل معاملة خاصة
    # تزيل قيمة من موضعها (حذف من قاموس، تحرير): ترتيب التقييم يُحمى منها (الإلحاق في المكان، codegen)
    releases = False

    @property
    def name(self):
        return self.names[0]

    def check(self, an, node, arg_types):
        """يفحص أنواع الوسائط ويرفع الخطأ عبر an.raise_error عند المخالفة."""

    def expected_arg(self, index, previous_types):
        """النوع المنتظر للوسيط رقم index بحسب أنواع ما سبقه (ليأخذ [] و {} نوعهما منه)، أو None."""
        return None

    def result_type(self, arg_types):
        """نوع القيمة المرجعة (للدوال التي يتبع نوعها أنواع وسائطها)."""
        return self.returns

    def emit(self, cg, node):
        raise NotImplementedError


def register(cls):
    instance = cls()
    for name in cls.names:
        BUILTINS[name] = instance
    return cls


def is_keyword_builtin(name):
    builtin = BUILTINS.get(name)
    return builtin is not None and builtin.keyword


def resolve_builtin(name, scope):
    """الدالة المدمجة التي يشير إليها الاسم في هذا النطاق، أو None إن حجبها تعريف للمستخدم."""
    builtin = BUILTINS.get(name)
    if builtin is None or builtin.keyword:
        return builtin
    if scope.contains_function(name) or scope.contains_struct(name):
        return None
    return builtin


def is_range_call(node, scope):
    if not isinstance(node, FuncCallNode):
        return False
    builtin = resolve_builtin(node.name, scope)
    return builtin is not None and builtin.loop_only


# ===================================================================
#  الأوامر الأساسية
# ===================================================================

@register
class Print(Builtin):
    names = ("print",)
    accepts_optional = True             # ن؟ تُطبع قيمتها أو لاشيء (0.11.0)
    usage = "print(value, value, ...)"
    summary = "prints the values one after another with no separator, then a newline"
    min_args = 0
    max_args = None
    keyword = True
    joins_args = True

    def emit(self, cg, node):
        # كل الوسائط تُقيَّم أولاً ثم تُطبع متتالية بلا فاصل، وسطر جديد واحد في النهاية
        values = cg.eval_all(node.args)
        if len(values) == 1:
            cg.emit_print_value(*values[0])
            return None, "void"
        for val, vtype in values:
            cg.emit_print_value(val, vtype, newline=False)
        b = cg.builder
        b.call(cg.printf, [cg.string_pool.get_global_string_ptr(b, "\n")])
        return None, "void"


@register
class Length(Builtin):
    names = ("len",)
    usage = "len(collection)"
    summary = "how many items a list, an array or a map holds, or how many characters a str holds"
    returns = "int"
    pure = True
    keyword = True

    def check(self, an, node, arg_types):
        t = arg_types[0]
        if not ((isinstance(t, tuple) and t[0] in CONTAINER_KINDS + ("slice",)) or t == "str"):
            an.raise_error(
                f"'len' only works with lists, arrays, maps and strings but the type '{type_to_arabic(t)}' was found",
                node,
            )

    def emit(self, cg, node):
        b = cg.builder
        arg_val, arg_type = cg.eval_expr(node.args[0])
        if arg_type == "str":
            text, size = cg.require_str(arg_val, node.args[0])
            return cg.builder.call(cg.get_utf8_len_fn(), [text, size]), "int"
        if isinstance(arg_type, tuple):
            kind = arg_type[0]
            if kind == "array":
                return I64(arg_type[2]), "int"
            if kind == "list":
                p_count = b.gep(arg_val, [I32(0), I32(1)])
                return b.zext(b.load(p_count), I64, name="list_len"), "int"
            if kind == "dict":
                p_count = b.gep(arg_val, [I32(0), I32(2)])
                return b.zext(b.load(p_count), I64, name="dict_len"), "int"
            if kind == "slice":
                return b.load(b.gep(arg_val, [I32(0), I32(1)]), name="slice_len"), "int"
        raise cg.error(f"'len' does not work with the type '{type_to_arabic(arg_type)}'", node)


@register
class Append(Builtin):
    names = ("append",)
    usage = "append(list, value)"
    summary = "appends a value to the end of the list"
    min_args = 2
    max_args = 2
    keyword = True

    def expected_arg(self, index, previous_types):
        if index == 1 and previous_types:
            t = previous_types[0]
            if isinstance(t, tuple) and t and t[0] == "list":
                return t[1]
        return None

    def check(self, an, node, arg_types):
        t, val_type = arg_types
        target = node.args[0]
        named = isinstance(target, VarNode)
        desc = f"'{target.name}'" if named else "الوسيط الأول"
        if not isinstance(t, tuple) or t[0] not in CONTAINER_KINDS:
            an.raise_error(
                f"'append' only works with lists but {desc} is of type '{type_to_arabic(t)}'", node,
            )
        if t[0] == "array":
            an.raise_error(
                f"an item cannot be appended to the array {desc} because its size is fixed", node,
                hint="use a list (like [1, 2, 3]) if you want to append items later.",
            )
        if t[0] == "dict":
            dict_name = target.name if named else "القاموس"
            an.raise_error(
                f"'append' cannot be used with the map {desc}", node,
                hint=f"to add an item write: {dict_name}[key] = value",
            )
        an.check_assignable(
            t[1], val_type, node.args[1],
            f"the value's type '{type_to_arabic(val_type)}' does not match the list's item type '{type_to_arabic(t[1])}'",
            holder=("list",),
        )

    def emit(self, cg, node):
        # القائمة قيمة مرجعية: تقييمها يعطي مؤشراً إلى رأسها المشترك على الكومة
        list_ptr, list_type = cg.eval_expr(node.args[0])
        if not (isinstance(list_type, tuple) and list_type[0] == "list"):
            raise cg.error(
                f"'append' only works with lists but the type '{type_to_arabic(list_type)}' was found", node,
            )
        elem_type = list_type[1]
        v_val, v_type = cg.eval_expr(node.args[1])
        v_val = cg.coerce(v_val, v_type, elem_type, node)
        elem_llvm_ty = get_llvm_type(elem_type)
        b = cg.builder

        p_data = b.gep(list_ptr, [I32(0), I32(0)])
        p_count = b.gep(list_ptr, [I32(0), I32(1)])
        p_cap = b.gep(list_ptr, [I32(0), I32(2)])

        data_ptr = b.load(p_data)
        count_val = b.load(p_count)
        cap_val = b.load(p_cap)

        is_full = b.icmp_unsigned(">=", count_val, cap_val)
        realloc_bb = cg.current_func.append_basic_block("realloc_block")
        append_bb = cg.current_func.append_basic_block("append_block")
        b.cbranch(is_full, realloc_bb, append_bb)

        b.position_at_end(realloc_bb)
        new_cap = b.mul(cap_val, I32(2))
        mem_bytes = b.mul(b.zext(new_cap, I64), cg.sizeof(b, elem_llvm_ty))
        from .runtime_lib import mem_realloc, box_allocator
        new_raw_mem = mem_realloc(cg, b, box_allocator(b, list_ptr), data_ptr,
                                  b.mul(b.zext(cap_val, I64), cg.sizeof(b, elem_llvm_ty)), mem_bytes)
        b.store(b.bitcast(new_raw_mem, elem_llvm_ty.as_pointer()), p_data)
        b.store(new_cap, p_cap)
        b.branch(append_bb)

        b.position_at_end(append_bb)
        curr_data_ptr = b.load(p_data)
        curr_count = b.load(p_count)
        cg.init_slot(v_val, elem_type, b.gep(curr_data_ptr, [curr_count]))
        b.store(b.add(curr_count, I32(1)), p_count)
        return None, "void"


# ===================================================================
#  الإدخال والتحويلات
# ===================================================================

@register
class Read(Builtin):
    names = ("read_line", "read_line")
    usage = 'read_line()   or   read_line("message", value, ...)'
    summary = "reads a line from the user's input (after showing an optional message); nil at the end of the input (str? since 0.11.0, it used to be an empty string indistinguishable from an empty line)"
    min_args = 0
    max_args = None
    returns = ("opt", "str")
    returns_label = "str?"
    joins_args = True
    takes_allocator = True

    def check(self, an, node, arg_types):
        # الرسالة تُبنى من القيم المفردة فقط (كما تدمجها اطبع)
        for position, (arg, t) in enumerate(zip(node.args, arg_types), 1):
            if is_aggregate_like(t):
                an.raise_error(
                    f"argument number {position} to '{node.name}' is of type '{type_to_arabic(t)}' and cannot be put in a message",
                    arg,
                    hint="a message is built from strings, numbers and single values; take out an item by index or field first.",
                )

    def emit(self, cg, node):
        b = cg.builder
        if cg.value_args(node):
            parts = [cg.eval_expr(arg) for arg in cg.value_args(node)]
            if len(parts) == 1 and parts[0][1] == "str":
                prompt = parts[0][0]
            else:
                prompt = cg.emit_to_string(parts, node)
            text, length = cg.printable_str(prompt)
            b.call(cg.printf, [cg.string_pool.get_global_string_ptr(b, "%.*s"), b.trunc(length, I32), text])
        # نُفرغ المخرجات أولاً كي تظهر الرسالة (وكل ما طُبع قبلها) قبل انتظار الإدخال
        cg.target.flush_output(cg, b)
        line = cg.with_string_allocator(node, lambda: cg.fresh_str(cg.alloc_call(cg.builder, cg.get_read_line_fn(), [])))
        return line, ("opt", "str")


def removed_conversion(an, node, t, target):
    """
    عدد(...) وكسر(...) أُزيلتا مع اسمي النوعين (0.12.0، design-numerics القسم 3أ): الرسالة تقول البديل بحسب الوسيط،
    وتعديلات الترحيل تكتبه (scripts/migrate-numerics.py).
    """
    line, col, name = getattr(node, "line", 0), getattr(node, "column", 0), node.name
    if t == "str":
        replacement, fix = f"حلل(النص, {target})", [(line, col, len(name), "parse"), (line, col, 0, f", {target}", "close")]
    elif lang_types.is_float_type(t) and target == "i64":
        replacement, fix = "رياضيات.بتر(س) (أو ارضيه، سقف، قرب)", [(line, col, len(name), "math.trunc", "import")]
    elif lang_types.is_numeric(t) or t in ("bool", "char") or lang_types.is_enum(t):
        replacement, fix = f"{target}(س)", [(line, col, len(name), target)]
    else:
        replacement, fix = f"{target}(س)", None
    an.report(f"'{name}(...)' was removed along with the type's name: write {replacement}", node,
              hint="since 0.12.0: converting between numbers is by the type's name, reading text is with parse, and a fraction to an integer takes a named rounding.",
              length=len(name), fix=fix)


@register
class ToInt(Builtin):
    internal = True        # أُزيلت في 0.12.0: تبقى مسجّلة لرسالة E0470 وحدها، ولا تُسرد
    removed = True
    names = ("عدد",)
    error_set = ("InvalidFormat", "OutOfRange")    # مجموعة أخطاء عدد(نص) (القسم 2.7)
    usage = "عدد(القيمة)"
    summary = ("يحوّل كسراً أو قيمة منطقية إلى عدد صحيح، ونصاً إلى !عدد (خطأ.صيغة_خاطئة لنص ليس عدداً، "
               "وخطأ.خارج_المدى لعدد لا يتسع في 64 بتاً)")
    returns = "int"
    pure = True

    def result_type(self, arg_types):
        return ("fallible", "int") if arg_types[0] == "str" else "int"

    def check(self, an, node, arg_types):
        t = arg_types[0]
        removed_conversion(an, node, t, "i64")    # E0470 وحده: لا خطأ ثانٍ بتلميح الاسم المزال

    def emit(self, cg, node):
        b = cg.builder
        val, t = cg.eval_expr(node.args[0])
        if t == "int":
            return val, "int"
        if t == "float":
            # خارج المدى أو ما لا نهاية أو «ليس عدداً»: التحويل غير معرّف، فنوقف البرنامج برسالة
            in_range = b.and_(b.fcmp_ordered(">=", val, DOUBLE(-9223372036854775808.0)),
                              b.fcmp_ordered("<", val, DOUBLE(9223372036854775808.0)))
            cg.emit_runtime_error_if(
                b.not_(in_range), node.args[0],
                "cannot convert the fraction %s to an integer: outside the integer range, or not a number",
                lambda: [cg.float_text(val)],
            )
            return cg.builder.fptosi(val, I64, name="to_int"), "int"
        if t == "bool":
            return b.zext(val, I64, name="to_int"), "int"
        if isinstance(t, tuple) and t[0] == "enum":
            return b.zext(val, I64, name="enum_index"), "int"
        if t == "str":
            return cg.emit_parse_number(val, "int", node), ("fallible", "int")
        raise cg.error(f"cannot convert the type '{type_to_arabic(t)}' to an integer", node)


@register
class ToFloat(Builtin):
    internal = True        # أُزيلت في 0.12.0: تبقى مسجّلة لرسالة E0470 وحدها، ولا تُسرد
    removed = True
    error_set = ("InvalidFormat", "OutOfRange")
    names = ("كسر",)
    usage = "كسر(القيمة)"
    summary = ("يحوّل عدداً إلى كسر، ونصاً إلى !كسر (خطأ.صيغة_خاطئة لنص ليس كسراً، وخطأ.خارج_المدى لكسر لا يتسع "
               "مثل 1e400)")
    returns = "float"
    pure = True

    def result_type(self, arg_types):
        return ("fallible", "float") if arg_types[0] == "str" else "float"

    def check(self, an, node, arg_types):
        t = arg_types[0]
        removed_conversion(an, node, t, "f64")    # E0470 وحده: لا خطأ ثانٍ بتلميح الاسم المزال

    def emit(self, cg, node):
        val, t = cg.eval_expr(node.args[0])
        if t == "float":
            return val, "float"
        if t == "int":
            return cg.builder.sitofp(val, DOUBLE, name="to_float"), "float"
        if t == "str":
            return cg.emit_parse_number(val, "float", node), ("fallible", "float")
        raise cg.error(f"cannot convert the type '{type_to_arabic(t)}' to a fraction", node)


@register
class Parse(Builtin):
    """
    حلل(ن, النوع) (0.12.0، design-numerics القسم 3أ): قراءة نص عدداً من الأنواع العشرة، ترجع !النوع:
    خطأ.صيغة_خاطئة لنص ليس عدداً، وخطأ.خارج_المدى لعدد لا يتسع في النوع (بسياقهما: النص الفاسد).
    """
    names = ("parse",)
    error_set = ("InvalidFormat", "OutOfRange")
    usage = "parse(text, type)"
    summary = "reads the text as a number of the written type (i64, u8, f64...): !type, with error.InvalidFormat for text that is not a number, and error.OutOfRange for a number that does not fit in it"
    returns = UNKNOWN
    min_args = max_args = 2
    type_args = (1,)
    pure = True

    def result_type(self, arg_types):
        return ("fallible", arg_types[1][1])

    def check(self, an, node, arg_types):
        if arg_types[0] != "str":
            an.raise_error(f"'parse' reads text, not '{type_to_arabic(arg_types[0])}'", node.args[0],
                           hint="to convert between numbers write the type's name: i32(x)")
        target = arg_types[1][1]
        if target not in lang_types.NUMERIC_INFO:
            an.raise_error(f"'parse' reads a number of the numeric types, not '{type_to_arabic(target)}'", node.args[1],
                           hint="the types: i8 ... i64, u8 ... u64, f32, f64")

    def emit(self, cg, node):
        from . import error_context
        val, _t = cg.eval_expr(node.args[0])
        target = node.args[1].sem_type[1] if isinstance(getattr(node.args[1], "sem_type", None), tuple) \
            else cg.sem(node)[1]
        bits, signed, is_float = lang_types.NUMERIC_INFO[target]
        base = "float" if is_float else "int"
        parsed = cg.emit_parse_number(val, base, node)
        if target == base:
            return parsed, ("fallible", target)
        b = cg.builder
        code, number = b.extract_value(parsed, 0), b.extract_value(parsed, 1)
        if is_float:
            narrow = b.fptrunc(number, ir.FloatType())
            outside = b.and_(b.fcmp_ordered("==", b.call(cg.extern("llvm.fabs.f32", ir.FunctionType(
                ir.FloatType(), [ir.FloatType()])), [narrow]), ir.Constant(ir.FloatType(), float("inf"))),
                b.fcmp_ordered("!=", b.call(cg.extern("llvm.fabs.f64", ir.FunctionType(DOUBLE, [DOUBLE])), [number]),
                               DOUBLE(float("inf"))))
            value = narrow
        else:
            low, high = lang_types.int_bounds(target)
            # طبيعي64 فوق 2^63-1 لا يُقرأ (القارئ بعدد64): خارج_المدى، حدّ موثَّق
            outside = b.or_(b.icmp_signed("<", number, I64(max(low, -(1 << 63)))),
                            b.icmp_signed(">", number, I64(min(high, (1 << 63) - 1))))
            value = b.trunc(number, ir.IntType(bits)) if bits < 64 else number
        failed_here = b.and_(b.icmp_unsigned("==", code, I32(0)), outside)
        text, size = cg.require_str(val, node)
        b = cg.builder
        wide = error_context.runtime(cg).with_number_context(
            b.select(failed_here, I32(lang_types.error_code("OutOfRange")), I32(0)), text, size)   # السياق عند الفشل وحده
        b = cg.builder
        code = b.select(failed_here, wide, code)
        result = b.insert_value(ir.Constant(get_llvm_type(("fallible", target)), None), code, 0)
        return b.insert_value(result, value, 1), ("fallible", target)


class WrappingArith(Builtin):
    """جمع_ملتف(ا, ب) وأخواها (0.12.0، design-numerics القسم 5): العملية بالمتمم الثنائي بعرض النوع، بلا فحص تجاوز."""
    min_args = max_args = 2
    pure = True
    returns = UNKNOWN
    op = None

    def check(self, an, node, arg_types):
        left, right = arg_types
        for arg, t in zip(node.args, arg_types):
            if not lang_types.is_integer(t):
                an.raise_error(f"'{node.name}' is for integers, not '{type_to_arabic(t)}'", arg)
        if left != right and an.literal_value(node.args[1]) is not None and an.adapt_literal(node.args[1], left):
            arg_types[1] = left             # الحرفية تكيّفت: النوع الذي يراه result_type
        elif left != right and an.literal_value(node.args[0]) is not None and an.adapt_literal(node.args[0], right):
            arg_types[0] = right
        elif left != right:
            if lang_types.peer_type(left, right) is None:
                an.raise_error(f"'{node.name}' between '{type_to_arabic(left)}' and '{type_to_arabic(right)}': no type holds them both",
                               node, hint="convert one of them explicitly", length=len(node.name))

    def result_type(self, arg_types):
        left, right = arg_types
        return lang_types.peer_type(left, right) or left

    def emit(self, cg, node):
        (lv, lt), (rv, rt) = cg.eval_all(node.args)
        t = lang_types.peer_type(lt, rt) or lt
        lv, rv = cg.numeric_cast(lv, lt, t, node), cg.numeric_cast(rv, rt, t, node)
        return cg.int_arith(self.op, lv, rv, node, t, wrap=True), t


for _name, _op, _what in (("wrapping_add", "+", "adds"), ("wrapping_sub", "-", "subtracts"),
                          ("wrapping_mul", "*", "multiplies")):
    register(type(f"Wrap_{_op}", (WrappingArith,), {
        "names": (_name,), "op": _op, "usage": f"{_name}(a, b)",
        "summary": f"{_what} two integers with defined wrapping on overflow (two's complement at their "
                   f"type's width), with no runtime error",
    }))


@register
class WrapTo(Builtin):
    """ملتف(س, النوع): القيمة في نوع صحيح أضيق بقطع بتاتها (الالتفاف)، لا بفحص المدى كالتحويل باسم النوع."""
    names = ("wrapping",)
    usage = "wrapping(value, type)"
    summary = "the value in the written integer type by cutting its bits (defined wrapping): wrapping(300, byte) is 44"
    min_args = max_args = 2
    type_args = (1,)
    pure = True
    returns = UNKNOWN

    def check(self, an, node, arg_types):
        if not lang_types.is_integer(arg_types[0]) or not lang_types.is_integer(arg_types[1][1]):
            an.raise_error("'wrapping' converts an integer into an integer type", node, length=len(node.name))

    def result_type(self, arg_types):
        return arg_types[1][1]

    def emit(self, cg, node):
        val, t = cg.eval_expr(node.args[0])
        target = cg.sem(node)
        return cg.numeric_cast(val, t, target, node, checked=False), target


@register
class ToStr(Builtin):
    names = ("str",)
    usage = "str(value[, allocator])"
    summary = "turns one single value (i64 and its siblings, f64, bool, char, nil) into text; a str stays as it is"
    returns = "str"
    pure = True
    takes_allocator = True

    def check(self, an, node, arg_types):
        t = arg_types[0]
        if is_aggregate_like(t):
            an.raise_error(
                f"cannot convert {type_to_arabic(t)} into a str", node.args[0],
                hint="convert the items one by one, or print them with print(...) directly.",
            )
        if is_pointer(t) or t == "rawptr":
            an.raise_error(
                f"cannot convert {type_to_arabic(t)} into a str", node.args[0],
                hint="convert what it points at: str(deref(pointer)); and the pointer itself is printed with print(...) directly.",
            )

    def emit(self, cg, node):
        val, t = cg.eval_expr(node.args[0])
        if t == "str":
            return val, "str"
        return cg.with_string_allocator(node, lambda: cg.emit_to_string([(val, t)], node)), "str"


# ===================================================================
#  القواميس
# ===================================================================

def _check_dict_and_key(an, node, arg_types):
    dict_type, key_type = arg_types
    name = node.name
    if not (isinstance(dict_type, tuple) and dict_type[0] == "dict"):
        hint = None
        if isinstance(dict_type, tuple) and dict_type[0] in ("list", "array"):
            hint = f"'{name}' لا تعمل مع القوائم والمصفوفات حالياً؛ مرّ على العناصر بحلقة 'لكل'."
        an.raise_error(
            f"'{name}' only works with maps but the type '{type_to_arabic(dict_type)}' was found",
            node.args[0], hint=hint,
        )
    if key_type != dict_type[1]:
        an.raise_error(
            f"the map's key should be of type '{type_to_arabic(dict_type[1])}', not '{type_to_arabic(key_type)}'",
            node.args[1],
        )


def _eval_dict_and_key(cg, node):
    hdr, dict_type = cg.eval_expr(node.args[0])
    key, key_type = cg.eval_expr(node.args[1])
    if not (isinstance(dict_type, tuple) and dict_type[0] == "dict"):
        raise cg.error(
            f"'{node.name}' only works with maps but the type '{type_to_arabic(dict_type)}' was found", node,
        )
    _, key_t, val_t = dict_type
    rt = cg.dict_runtime(key_t, val_t, node)
    return rt, hdr, cg.dict_key(key, key_type, key_t, node.args[1]), key_t


@register
class DictHas(Builtin):
    names = ("has",)
    usage = "has(map, key)"
    summary = "is the key in the map?"
    min_args = 2
    max_args = 2
    returns = "bool"
    pure = True

    def check(self, an, node, arg_types):
        _check_dict_and_key(an, node, arg_types)

    def emit(self, cg, node):
        rt, hdr, key, _ = _eval_dict_and_key(cg, node)
        idx = cg.builder.call(rt["find"], [hdr, key])
        return cg.builder.icmp_signed(">=", idx, I64(0), name="has_key"), "bool"


def _dict_value_type(cg, node):
    t = getattr(node.args[0], "sem_type", None)
    return t[2] if isinstance(t, tuple) and t[0] == "dict" else None


@register
class DictDelete(Builtin):
    releases = True
    names = ("remove",)
    usage = "احذف(القاموس, المفتاح)"
    summary = "removes a key from the map and returns its value (since 0.13.0; a runtime error when it is not there, and the value is yours: free it if it is a string or a container you do not need), or the item at that index from the list (outside it is a runtime error)"
    returns_label = "the map's value type"
    returns = UNKNOWN
    min_args = 2
    max_args = 2

    def check(self, an, node, arg_types):
        _check_dict_and_key(an, node, arg_types)

    def result_type(self, arg_types):
        t = arg_types[0]
        return t[2] if isinstance(t, tuple) and t[0] == "dict" else "void"

    def emit(self, cg, node):
        rt, hdr, key, key_t = _eval_dict_and_key(cg, node)
        b = cg.builder
        val_t = _dict_value_type(cg, node)
        slot = b.call(rt["lookup"], [hdr, key])
        cg.emit_missing_key_error(b.icmp_unsigned("==", slot, ir.Constant(slot.type, None)), key, key_t, node)
        value = cg.value_from_slot(slot, val_t)
        if cg.is_aggregate(val_t):
            value = cg.materialize(value, val_t)        # الهيكل والمصفوفة: نسخة قبل أن يُخلى موضعها
        cg.builder.call(rt["delete"], [hdr, key])
        return value, val_t


@register
class Copy(Builtin):
    names = ("copy",)
    usage = "copy(value[, allocator])"
    summary = "an independent deep copy of a list, a map, a struct or an array (with every container inside it), or a copy of a str (since 0.13.0), from the allocator if passed and otherwise from the default; strings inside containers are shared, not copied"
    returns_label = "the same type as the argument"
    returns = UNKNOWN
    pure = True
    takes_allocator = True

    def check(self, an, node, arg_types):
        t = arg_types[0]
        if not is_aggregate_like(t) and t != "str":
            an.raise_error(
                f"'copy' works with lists, maps, structs, arrays and strings but the type '{type_to_arabic(t)}' was found",
                node.args[0], hint="single values are copied on assignment on their own.",
            )

    def result_type(self, arg_types):
        return arg_types[0]

    def emit(self, cg, node):
        from .ast_nodes import ListNode, DictNode
        if cg.allocator_arg(node) is not None and isinstance(node.args[0], (ListNode, DictNode)):
            # قيمة حرفية: تُبنى في المخصص مباشرة (نسخها العميق لا يختلف عنها)، بلا نسخة مؤقتة من الافتراضي
            return cg.with_string_allocator(node, lambda: cg.eval_expr(node.args[0]))
        val, t = cg.eval_expr(node.args[0])
        if t == "str":
            # نص مستقل بمخزنه (منذ 0.13.0، قرار المالك 7): يبقى بعد تحرير الأصل أو بنيته، ويُحرَّر بـ حرر
            return cg.with_string_allocator(node, lambda: cg.emit_to_string([(val, t)], node)), "str"
        if not is_aggregate_like(t):
            raise cg.error(f"'copy' does not work with the type '{type_to_arabic(t)}'", node)
        return cg.with_string_allocator(node, lambda: cg.emit_deep_copy(val, t, node)), t


@register
class ListFrom(Builtin):
    names = ("list_of",)
    usage = "list_of(list, allocator)"
    summary = "a new list from the allocator with the same items as the list (a one-level copy: the containers and strings in it are shared); it grows from its allocator and is freed with free (0.7.0)"
    returns_label = "the same list type"
    min_args = max_args = 1
    returns = UNKNOWN
    pure = True
    takes_allocator = True

    def check(self, an, node, arg_types):
        if not (isinstance(arg_types[0], tuple) and arg_types[0][0] == "list"):
            an.raise_error(f"'list_of' takes a list, not '{type_to_arabic(arg_types[0])}'", node.args[0],
                           hint="like: list_of([1, 2, 3], a); and for a map: copy(the_map, a).")

    def result_type(self, arg_types):
        return arg_types[0]

    def emit(self, cg, node):
        from .runtime_lib import emit_new_list
        from .ast_nodes import ListNode
        if isinstance(node.args[0], ListNode):
            # قائمة حرفية: تُبنى في المخصص مباشرة، بلا نسخة مؤقتة من الافتراضي
            return cg.with_string_allocator(node, lambda: cg.eval_expr(node.args[0]))
        source, t = cg.eval_expr(node.args[0])

        def build():
            b = cg.builder
            elem_ty = get_llvm_type(t[1])
            count = b.load(b.gep(source, [I32(0), I32(1)]))
            capacity = b.select(b.icmp_unsigned("<", count, I32(4)), I32(4), count)
            header, data = emit_new_list(cg, b, elem_ty, capacity)
            memcpy = cg.extern("memcpy", ir.FunctionType(I8P, [I8P, I8P, I64]))
            b.call(memcpy, [b.bitcast(data, I8P), b.bitcast(b.load(b.gep(source, [I32(0), I32(0)])), I8P),
                            b.mul(b.zext(count, I64), cg.sizeof(b, elem_ty))])
            b.store(count, b.gep(header, [I32(0), I32(1)]))
            return b.bitcast(header, get_llvm_type(t))
        return cg.with_string_allocator(node, build), t


@register
class Fatal(Builtin):
    names = ("panic",)
    usage = "panic(message)"
    summary = "ends the program with a runtime error (exit code 3) and its message: for a programmer's mistake that cannot be carried on from"

    def check(self, an, node, arg_types):
        _require(an, node, 1, arg_types[0], "str", "نصاً (رسالة الخطأ)")

    def emit(self, cg, node):
        message, _ = cg.eval_expr(node.args[0])
        # في المكتبة القياسية: معرّف الرسالة من أجزائها الثابتة (نص، أو دمج_نصوص و+ بأجزاء ثابتة)، كما في فهرسها
        ident = runtime_id(fatal_template(node.args[0])) if cg.in_std_module() else None
        cg.emit_runtime_error(node, "%.*s", lambda: [cg.builder.trunc(cg.printable_str(message)[1], I32),
                                                     cg.printable_str(message)[0]], ident=ident)
        return None, "void"


def fatal_template(expr):
    """قالب رسالة خطا_قاتل: النص الثابت، و«…» لكل جزء متغير؛ أو None إن لم يكن فيها جزء ثابت."""
    from .ast_nodes import StringNode, BinaryOpNode
    if isinstance(expr, StringNode):
        return expr.value
    parts = []
    if isinstance(expr, FuncCallNode) and expr.name == "concat":
        parts = [a for a in expr.args if not (isinstance(a, VarNode) and a.name in ("system", "default"))]
    elif isinstance(expr, BinaryOpNode) and expr.op == "+":
        stack = [expr]
        while stack:
            e = stack.pop()
            if isinstance(e, BinaryOpNode) and e.op == "+":
                stack += [e.right, e.left]
            else:
                parts.append(e)
    if not any(isinstance(p, StringNode) for p in parts):
        return None
    text = "".join(p.value if isinstance(p, StringNode) else "…" for p in parts)
    return text


# ===================================================================
#  المؤشرات: خانات على الكومة تُنشأ بـ جديد وتُحرَّر بـ حرر (انظر docs/pointers.md)
# ===================================================================

def _require_pointer(an, node, t, what):
    if not is_pointer(t):
        hint = "المؤشر يُنشأ بـ جديد(قيمة)، ونوعه مؤشر[نوع القيمة]."
        if what == "free" and is_aggregate_like(t):
            hint = "الهياكل والمصفوفات قيم لا تُحرَّر؛ 'free' لخانات 'new' وكتل 'alloc' والنصوص والقوائم والقواميس."
        an.raise_error(
            f"'{what}' needs a pointer but the argument is of type '{type_to_arabic(t)}'", node.args[0], hint=hint,
        )


@register
class New(Builtin):
    names = ("new",)
    usage = "new(value[, allocator])"
    summary = "allocates a new slot on the heap holding the value and returns a pointer to it (from the allocator if passed, otherwise from the default)"
    returns_label = "pointer[the value's type]"
    returns = UNKNOWN
    max_args = 2
    special = "new"         # نوع النتيجة يقرره المحلل (semantic_analyzer.analyze_new)

    def emit(self, cg, node):
        return cg.emit_new(node)


@register
class Deref(Builtin):
    names = ("deref",)
    usage = "deref(pointer)"
    summary = "the slot the pointer points at: it is read and assigned to (deref(p) = value)"
    returns_label = "the pointee's type"
    returns = UNKNOWN
    special = "deref"

    def check(self, an, node, arg_types):
        _require_pointer(an, node, arg_types[0], "deref")
        target = arg_types[0][1] if isinstance(arg_types[0], tuple) and len(arg_types[0]) > 1 else None
        if isinstance(target, tuple) and target[0] == "struct" and target[1] in an.opaque_structs:
            an.opaque_by_value(target[1], node)

    def result_type(self, arg_types):
        from .lang_types import value_type
        return value_type(arg_types[0][1])

    def emit(self, cg, node):
        slot, pointee = cg.deref_slot(node)
        val, vtype = cg.load_element(slot, pointee)
        return cg.check_freed_container(val, vtype, ("deref",), node, "deref(...)"), vtype


@register
class Free(Builtin):
    releases = True
    names = ("free",)
    usage = "free(pointer[, allocator])"
    summary = "frees the slot the pointer points at and makes the pointer nil (with the allocator that allocated it; if left out, the default)"
    max_args = 2
    special = "free"

    def check(self, an, node, arg_types):
        from .lang_types import is_slice
        # شريحة من احجز تُحرَّر كالمؤشر (كتلتها)، والنص يعيد مخزنه، والقائمة والقاموس ذاكرتهما (0.7.0)
        container = isinstance(arg_types[0], tuple) and arg_types[0][0] in ("list", "dict")
        if not is_slice(arg_types[0]) and arg_types[0] != "str" and not container:
            _require_pointer(an, node, arg_types[0], "free")
        if len(arg_types) == 2:
            from .allocators import require_allocator
            require_allocator(an, arg_types[1], node.args[1], "الوسيط الثاني لـ 'حرر'")
            if arg_types[0] != "str" and not container:
                an.check_explicit_allocator(node, arg_types[0][1], "تحرير")
        target = node.args[0]
        # حرر يفرّغ وسيطه إن كان موضعاً يُسند إليه (متغير، حقل، عنصر، محتوى(...))؛ وإلا يحرر فقط
        node.sem_free_nulls = isinstance(target, (VarNode, GetFieldNode, IndexNode)) or an.is_deref_call(target)
        if container and node.sem_free_nulls:
            an.freed_containers.add(freed_container_key(target, an.is_deref_call(target)))
        if isinstance(target, VarNode):
            if an.is_undeclared_global(target.name):
                raise an.global_write_error(target.name, target)
            symbol = an.lookup_variable(target.name, target)
            if symbol.is_const:
                an.raise_error(
                    f"the constant '{target.name}' cannot be freed: 'free' makes the pointer nil, which changes the constant", target,
                    hint="define the pointer as an ordinary variable, or free the slot under another name holding the address.",
                    length=len(target.name),
                )

    def emit(self, cg, node):
        cg.emit_free(node)
        return None, "void"


# ===================================================================
#  النصوص (الفهارس والأطوال بعدد الأحرف)
# ===================================================================

def _require(an, node, position, actual, expected, expected_desc):
    """يفحص أن الوسيط رقم position من النوع المتوقع، ويذكر رقمه في رسالة الخطأ."""
    if not an.accepts_number(node.args[position - 1], actual, expected):
        an.raise_error(
            f"argument number {position} to '{node.name}' must be {expected_desc} but the type '{type_to_arabic(actual)}' was found",
            node.args[position - 1],
        )


def freed_container_key(target, is_deref):
    """مفتاح موضع حاوية يحرره البرنامج: المتغير باسمه، والحقل باسمه، وكل عنصر بالفهرس، وكل محتوى(...)."""
    if isinstance(target, VarNode):
        return ("var", target.name)
    if isinstance(target, GetFieldNode):
        return ("field", target.field_name)
    return ("deref",) if is_deref else ("elem",)


def _eval_strings(cg, node, count):
    """يقيّم أول count وسائط كنصوص: (البايتات، الطول) لكل منها؛ النص لاشيء خطأ تشغيل عربي (لا انهيار)."""
    values = cg.eval_all(node.args[:count])
    return [cg.require_str(val, arg) for (val, _), arg in zip(values, node.args)]


def _emit_not_empty(cg, text, node, message):
    b = cg.builder
    is_empty = b.icmp_unsigned("==", text[1], I64(0))
    cg.emit_runtime_error_if(is_empty, node, message)


@register
class Slice(Builtin):
    names = ("substr",)
    usage = "substr(text, start, end[, allocator])   or   substr(text, start)"
    summary = "a part of the text from start up to but not including end (counted in characters)"
    min_args = 2
    max_args = 3
    returns = "str"
    pure = True
    takes_allocator = True

    def check(self, an, node, arg_types):
        _require(an, node, 1, arg_types[0], "str", "نصاً")
        for position, t in enumerate(arg_types[1:], 2):
            _require(an, node, position, t, "int", "عدداً صحيحاً")

    def emit(self, cg, node):
        text, size = _eval_strings(cg, node, 1)[0]
        start, _ = cg.eval_expr(node.args[1])
        if len(cg.value_args(node)) == 3:
            end, _ = cg.eval_expr(node.args[2])
        else:
            end = I64(2**63 - 1)        # حتى نهاية النص
        return cg.with_string_allocator(node, lambda: cg.fresh_str(
            cg.alloc_call(cg.builder, cg.runtime("str_slice"), [text, size, start, end]))), "str"


@register
class Split(Builtin):
    names = ("split",)
    usage = "split(text, separator[, allocator])"
    summary = "splits the text at every occurrence of the separator into a list of strings"
    min_args = 2
    max_args = 2
    returns = ("list", "str")
    pure = True

    takes_allocator = True

    def check(self, an, node, arg_types):
        _require(an, node, 1, arg_types[0], "str", "نصاً")
        _require(an, node, 2, arg_types[1], "str", "نصاً")

    def emit(self, cg, node):
        text, sep = _eval_strings(cg, node, 2)
        _emit_not_empty(cg, sep, node.args[1], "the separator of 'split' cannot be an empty string")
        # القطع من المخصص (والقائمة نفسها من الافتراضي حتى ترحيل القوائم)
        return cg.with_string_allocator(node, lambda: cg.alloc_call(cg.builder, cg.runtime("str_split"), [*text, *sep])), \
            ("list", "str")


@register
class Join(Builtin):
    names = ("join",)
    usage = "join(strings, separator[, allocator])"
    summary = "joins a list of strings into one string with the separator between them"
    min_args = 2
    max_args = 2
    returns = "str"
    pure = True

    takes_allocator = True

    def check(self, an, node, arg_types):
        t = arg_types[0]
        if t != ("list", "str"):
            hint = None
            if isinstance(t, tuple) and t[0] == "list":
                hint = "حوّل العناصر إلى نصوص أولاً بـ نص() وأضفها إلى قائمة نصوص."
            an.raise_error(
                f"argument number 1 to 'join' must be a list of strings but the type '{type_to_arabic(t)}' was found",
                node.args[0], hint=hint,
            )
        _require(an, node, 2, arg_types[1], "str", "نصاً")

    def emit(self, cg, node):
        items, _ = cg.eval_expr(node.args[0])
        sep = cg.require_str(cg.eval_expr(node.args[1])[0], node.args[1])
        return cg.with_string_allocator(node, lambda: cg.fresh_str(
            cg.alloc_call(cg.builder, cg.runtime("str_join"), [items, *sep]))), "str"


@register
class Replace(Builtin):
    names = ("replace",)
    usage = "replace(text, old, new[, allocator])"
    summary = "replaces every occurrence of the old text with the new one"
    min_args = 3
    max_args = 3
    returns = "str"
    pure = True

    takes_allocator = True

    def check(self, an, node, arg_types):
        for position, t in enumerate(arg_types, 1):
            _require(an, node, position, t, "str", "نصاً")

    def emit(self, cg, node):
        text, old, new = _eval_strings(cg, node, 3)
        _emit_not_empty(cg, old, node.args[1], "the text to replace in 'replace' cannot be empty")
        return cg.with_string_allocator(node, lambda: cg.fresh_str(
            cg.alloc_call(cg.builder, cg.runtime("str_replace"), [*text, *old, *new]))), "str"


class _CaseConversion(Builtin):
    returns = "str"
    pure = True
    runtime_name = ""

    takes_allocator = True

    def check(self, an, node, arg_types):
        _require(an, node, 1, arg_types[0], "str", "نصاً")

    def emit(self, cg, node):
        text = _eval_strings(cg, node, 1)[0]
        return cg.with_string_allocator(node, lambda: cg.fresh_str(
            cg.alloc_call(cg.builder, cg.runtime(self.runtime_name), [*text]))), "str"


@register
class Upper(_CaseConversion):
    names = ("upper",)
    usage = "upper(text[, allocator])"
    summary = "turns Latin letters into upper case"
    runtime_name = "str_upper"


@register
class Lower(_CaseConversion):
    names = ("lower",)
    usage = "lower(text[, allocator])"
    summary = "turns Latin letters into lower case"
    runtime_name = "str_lower"


@register
class JoinPieces(Builtin):
    names = ("concat",)
    usage = "concat(part, part, ...[, allocator])"
    summary = "builds a new string from single values (strings, integers, fractions, booleans and characters) as '+' joins them, from the allocator if passed and otherwise from the default (0.7.0)"
    min_args = 1
    max_args = None
    returns = "str"
    joins_args = True
    takes_allocator = True

    def check(self, an, node, arg_types):
        for position, (arg, t) in enumerate(zip(node.args, arg_types), 1):
            if is_aggregate_like(t) or is_pointer(t) or t in ("rawptr", "allocator"):
                an.raise_error(f"argument number {position} to 'concat' is of type '{type_to_arabic(t)}' and is not joined into a str",
                               arg, hint="the pieces are single values: a str, an integer, a fraction, a bool, a char, nil.")

    def emit(self, cg, node):
        parts = [cg.concat_part(arg) for arg in cg.value_args(node)]
        return cg.with_string_allocator(node, lambda: cg.emit_to_string(parts, node)), "str"


@register
class TextPart(Builtin):
    names = ("sub",)
    usage = "sub(text, start, end)   or   sub(text, start)"
    summary = "a part of the text (counted in characters) as a view over its own bytes, with no allocation and no copy (0.7.0); it lives as long as the original text does, and is never freed"
    min_args = 2
    max_args = 3
    returns = "str"
    pure = True

    def check(self, an, node, arg_types):
        _require(an, node, 1, arg_types[0], "str", "نصاً")
        for position, t in enumerate(arg_types[1:], 2):
            _require(an, node, position, t, "int", "عدداً صحيحاً")

    def emit(self, cg, node):
        value, _ = cg.eval_expr(node.args[0])
        text, size = cg.require_str(value, node.args[0])
        start, _ = cg.eval_expr(node.args[1])
        end = cg.eval_expr(node.args[2])[0] if len(node.args) == 3 else I64(2**63 - 1)
        b = cg.builder
        # الحدود كما في قص: الخارجة عن النص تُقصّ إلى أطرافه
        start = b.select(b.icmp_signed("<", start, I64(0)), I64(0), start)
        end = b.select(b.icmp_signed("<", end, I64(0)), I64(0), end)
        lo = b.call(cg.runtime("utf8_offset"), [text, size, start])
        hi = b.call(cg.runtime("utf8_offset"), [text, size, end])
        hi = b.select(b.icmp_signed("<", hi, lo), lo, hi)
        # العرض على بايتات القيمة نفسها (لا على نسخة C إن وُجدت)، بمالكها: الإلحاق به في مكانه يصح إن انتهى حيث ينتهي
        data = b.extract_value(value, 0)
        view = b.insert_value(value, b.gep(data, [lo]), 0)
        return b.insert_value(view, b.sub(hi, lo), 1), "str"


# ===================================================================
#  مدى: تُعالَج في حلقة 'for' مباشرة (المحلل الدلالي ومولّد الكود)
# ===================================================================

@register
class Range(Builtin):
    names = ("range",)
    usage = "for i in range(end):   or   range(start, end)   or   range(start, end, step)"
    summary = "consecutive numbers for a for loop, from start up to but not including end"
    min_args = 1
    max_args = 3
    loop_only = True

    def check(self, an, node, arg_types):
        for arg, t in zip(node.args, arg_types):
            if not an.accepts_number(arg, t, "int"):
                hint = "حوّل الكسر إلى عدد صحيح بتقريب: رياضيات.بتر(...)" if t == "float" else None
                an.raise_error(
                    f"the bounds of 'range' must be integers but the type '{type_to_arabic(t)}' was found",
                    arg, hint=hint,
                )
        if len(node.args) == 3 and an._const_int_value(node.args[2]) == 0:
            an.raise_error(
                "the step of 'range' cannot be zero", node.args[2],
                hint="use a positive step to count up, or a negative one to count down.",
            )

    def emit(self, cg, node):
        raise cg.error(
            "'range' is only used in the head of a 'for' loop", node,
            hint=f"the form is: {self.usage}", length=len(node.name),
        )
