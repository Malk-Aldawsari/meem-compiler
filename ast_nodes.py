# my_compiler/ast_nodes.py

class ASTNode:
    def __init__(self, line=0, column=0):
        self.line = line
        self.column = column


class TypeExpr(str):
    """
    تعبير نوع مكتوب في الكود: عدد، نقطة، قائمة[عدد]، قاموس[نص, عدد]، مصفوفة[عدد, 3]، ومتداخلاً.
    هو نص (صيغته المكتوبة) يحمل أيضاً الاسم الأساسي ووسائطه وموضعه، فيصلح مفتاحاً في جداول
    الأنواع وفي رسائل الأخطاء كما كانت أسماء الأنواع البسيطة.
      base : الاسم قبل الأقواس (قائمة)
      args : وسائط النوع، كل منها TypeExpr أو عدد صحيح (حجم المصفوفة)
    """
    def __new__(cls, base, args=(), line=0, column=0, qualifier=None, function=False, fallible=False, optional=False,
                error_set=None, fields=None):
        if fields is not None:
            # الصف (0.14.0): (خارج عدد64, باقي عدد64) بأسماء حقوله وأنواعها
            text = "(" + ", ".join(f"{n} {a}" for n, a in zip(fields, args)) + ")"
        elif fallible and error_set is not None:
            text = f"!{{{', '.join(error_set)}}} {args[0]}"     # !{ا, ب} ن: مجموعة أخطاء معلنة (0.11.0)
        elif fallible:
            text = f"!{args[0]}"                # !ن: نوع إرجاع دالة قد تفشل (docs/errors-design.md)
        elif optional:
            text = f"{args[0]}?"                # ن؟: ن أو لاشيء (0.11.0، docs/design-0.11.md القسم 14)
        elif function:
            # نوع الدالة: داله(عدد, نص) كسر — الوسائط أنواع المعاملات ثم نوع الإرجاع
            text = f"{base}({', '.join(str(a) for a in args[:-1])}) {args[-1]}"
        else:
            text = base if not args else f"{base}[{', '.join(str(a) for a in args)}]"
        self = super().__new__(cls, text)
        self.function = function
        self.fallible = fallible
        self.optional = optional
        self.error_set = tuple(error_set) if error_set is not None else None
        self.fields = tuple(fields) if fields is not None else None     # أسماء حقول الصف، أو None
        self.base = base
        self.qualifier = qualifier      # الوحدة في نوع مؤهَّل (مكتبه.نقطة)؛ يحلّه محمِّل الوحدات
        self.args = tuple(args)
        self.line = line
        self.column = column
        return self

    def __deepcopy__(self, memo):
        return self         # ثابت لا يتغير: نسخ جسم الدالة لكل نسخة منوَّعة يشترك فيه

class TupleNode(ASTNode):
    """قيمة صف (0.14.0): (ا / ب, ا % ب). نوعها صف من السياق (نوع الإرجاع، أو المتغير، أو عنصر القائمة)."""
    def __init__(self, elements, line=0, column=0):
        super().__init__(line, column)
        self.elements = elements


class DestructureNode(ASTNode):
    """
    تفكيك صف (0.14.0): خ, ب = قسم(7, 2). targets: [(الاسم أو "_"، السطر، العمود)] بترتيب حقول الصف. المحلل يوسّعها إلى
    إسنادات عادية (sem_expanded): الصف في متغير مخفي، ثم كل اسم من حقله.
    """
    def __init__(self, targets, value_expr, line=0, column=0):
        super().__init__(line, column)
        self.targets = targets
        self.value_expr = value_expr


class ErrorPartNode(ASTNode):
    """داخلي (0.19.0): خطأ قيمةٍ قد تفشل — الحقل 0 من {رقم الخطأ، القيمة}. نوعه error?."""
    def __init__(self, value_expr, line=0, column=0):
        super().__init__(line, column)
        self.value_expr = value_expr


class ValuePartNode(ASTNode):
    """داخلي (0.19.0): قيمة قيمةٍ قد تفشل — الحقل 1. نوعه النوع الداخلي."""
    def __init__(self, value_expr, line=0, column=0):
        super().__init__(line, column)
        self.value_expr = value_expr


class TypeArgNode(ASTNode):
    """وسيط هو نوع مركّب مكتوب لمدمجة تأخذ نوعاً (حجم_النوع(مصفوفة[كسر64, 3])، 0.14.0): يُقرأ نوعاً لا تعبيراً."""
    def __init__(self, texpr, line=0, column=0):
        super().__init__(line, column)
        self.texpr = texpr


class NumberNode(ASTNode):
    def __init__(self, value, line=0, column=0):
        super().__init__(line, column)
        self.value = value

class FloatNode(ASTNode):
    def __init__(self, value, line=0, column=0):
        super().__init__(line, column)
        self.value = value

class StringNode(ASTNode):
    def __init__(self, value, line=0, column=0):
        super().__init__(line, column)
        self.value = value

class CharNode(ASTNode):
    def __init__(self, value, line=0, column=0):
        super().__init__(line, column)
        self.value = value

class BoolNode(ASTNode):
    def __init__(self, value, line=0, column=0):
        super().__init__(line, column)
        self.value = value

class NoneNode(ASTNode):
    def __init__(self, line=0, column=0):
        super().__init__(line, column)
        self.value = None

class VarNode(ASTNode):
    def __init__(self, name, line=0, column=0):
        super().__init__(line, column)
        self.name = name

class IndexNode(ASTNode):
    def __init__(self, var_name, index_expr, line=0, column=0):
        super().__init__(line, column)
        self.var_name = var_name
        self.index_expr = index_expr

class GenericArgsNode(ASTNode):
    """
    معاملات نوع صريحة بأكثر من نوع في موضع تعبير (0.16.0): زوج[نص, عدد64]("س", 1).
    الفاصلة داخل الأقواس المربعة ليست فهرسة (الفهرسة فهرس واحد)، فلا التباس. والنوع الواحد
    (صندوق[عدد64](...)) يبقى IndexNode يحسمه المحلل الدلالي بالاسم (design-generics 2.3).
    """
    def __init__(self, name, type_exprs, line=0, column=0):
        super().__init__(line, column)
        self.name = name
        self.type_exprs = type_exprs

class BinaryOpNode(ASTNode):
    def __init__(self, left, op, right, line=0, column=0):
        super().__init__(line, column)
        self.left = left
        self.op = op
        self.right = right

class UnaryOpNode(ASTNode):
    def __init__(self, op, expr, line=0, column=0):
        super().__init__(line, column)
        self.op = op
        self.expr = expr

class ArrayNode(ASTNode):
    def __init__(self, elements, capacity=None, line=0, column=0):
        super().__init__(line, column)
        self.elements = elements
        self.capacity = capacity

class ListNode(ASTNode):
    def __init__(self, elements, line=0, column=0):
        super().__init__(line, column)
        self.elements = elements

class DictNode(ASTNode):
    def __init__(self, keys, values, line=0, column=0):
        super().__init__(line, column)
        self.keys = keys
        self.values = values

class AssignNode(ASTNode):
    def __init__(self, var_name, value_expr, expected_type=None, line=0, column=0):
        super().__init__(line, column)
        self.var_name = var_name
        self.value_expr = value_expr
        self.expected_type = expected_type

class ConstAssignNode(ASTNode):
    def __init__(self, var_name, value_expr, expected_type=None, line=0, column=0):
        super().__init__(line, column)
        self.var_name = var_name
        self.value_expr = value_expr
        self.expected_type = expected_type

class IndexAssignNode(ASTNode):
    def __init__(self, var_name, index_expr, value_expr, line=0, column=0):
        super().__init__(line, column)
        self.var_name = var_name
        self.index_expr = index_expr
        self.value_expr = value_expr

class DerefAssignNode(ASTNode):
    """محتوى(مؤشر) = قيمة: الكتابة في الخانة التي يشير إليها المؤشر. target هو استدعاء محتوى(...)."""
    def __init__(self, target, value_expr, line=0, column=0):
        super().__init__(line, column)
        self.target = target
        self.value_expr = value_expr

class AugAssignNode(ASTNode):
    """إسناد مركّب (+= / -=): target متغير أو حقل أو عنصر بالفهرس، و op هو '+' أو '-'."""
    def __init__(self, target, op, value_expr, line=0, column=0):
        super().__init__(line, column)
        self.target = target
        self.op = op
        self.value_expr = value_expr

class ImportNode(ASTNode):
    """
    استورد مكتبه   /   استورد "ادوات/نصوص"   /   استورد مكتبه باسم م
    target: اسم الوحدة أو المسار المقتبس. quoted: هل كُتب بين علامتي اقتباس. alias: ما بعد «باسم» أو None.
    """
    def __init__(self, target, quoted=False, alias=None, line=0, column=0):
        super().__init__(line, column)
        self.target = target
        self.quoted = quoted
        self.alias = alias

    def shown_target(self):
        return f'"{self.target}"' if self.quoted else self.target

class GlobalDeclNode(ASTNode):
    """عام س, ص — يجعل الإسناد داخل الدالة يعدّل المتغير العام. names: [(الاسم، العمود)]."""
    def __init__(self, names, line=0, column=0):
        super().__init__(line, column)
        self.names = names

class BreakNode(ASTNode):
    def __init__(self, line=0, column=0):
        super().__init__(line, column)

class ContinueNode(ASTNode):
    def __init__(self, line=0, column=0):
        super().__init__(line, column)

class ForInNode(ASTNode):
    def __init__(self, item_name, iterable_expr, body, line=0, column=0):
        super().__init__(line, column)
        self.item_name = item_name
        self.iterable_expr = iterable_expr
        self.body = body

class UnsafeBlockNode(ASTNode):
    """خطر: ثم كتلة. المنطقة التي تُقبل فيها عمليات الطبقة المنخفضة (docs/low-level.md). لا تنشئ نطاقاً."""
    def __init__(self, body, line=0, column=0):
        super().__init__(line, column)
        self.body = body


class UncheckedNode(ASTNode):
    """بلا_فحص حاوية[فهرس]: فهرسة بلا فحص حدود (داخل منطقة خطر وحدها)."""
    def __init__(self, expr, line=0, column=0):
        super().__init__(line, column)
        self.expr = expr


class WhileNode(ASTNode):
    def __init__(self, condition, body, line=0, column=0):
        super().__init__(line, column)
        self.condition = condition
        self.body = body

class IfNode(ASTNode):
    def __init__(self, condition, body, else_body=None, line=0, column=0):
        super().__init__(line, column)
        self.condition = condition
        self.body = body
        self.else_body = else_body if else_body is not None else []

class CaseNode(ASTNode):
    def __init__(self, patterns, body, is_default=False, line=0, column=0):
        super().__init__(line, column)
        self.patterns = patterns
        self.body = body
        self.is_default = is_default

class TaggedUnionPatternNode(ASTNode):
    """حاله شكل.دائرة(نق): — نمط فك تعداد موسوم (0.15.0)."""
    def __init__(self, enum_name, member_name, bindings, line=0, column=0):
        super().__init__(line, column)
        self.enum_name = enum_name      # "شكل"
        self.member_name = member_name  # "دائرة"
        self.bindings = bindings        # ["نق", "_", "ط"]

class SwitchNode(ASTNode):
    def __init__(self, expr, cases, line=0, column=0):
        super().__init__(line, column)
        self.expr = expr
        self.cases = cases

class StructFieldNode(ASTNode):
    """حقل في تعريف هيكل:  الاسم النوع [= قيمة افتراضية]  (الصيغة القديمة بلا نوع: type_expr = None)."""
    def __init__(self, name, type_expr=None, default=None, line=0, column=0):
        super().__init__(line, column)
        self.name = name
        self.type_expr = type_expr
        self.default = default

class StructDefNode(ASTNode):
    def __init__(self, struct_name, fields, line=0, column=0):
        super().__init__(line, column)
        self.struct_name = struct_name
        self.fields = fields            # قائمة StructFieldNode
        self.type_params = []           # معاملات النوع ["ا", "ب"] للهياكل المعمَّمة (0.16.0)
        self.type_constraints = {}      # قيود معاملات النوع: الاسم -> أسماء السمات (0.17.0)
        self.implements = ()            # سمات يعلن الهيكل تحقيقها: يحقق س و ص (0.17.0)
        self.c_layout = False           # هيكل_سي: تخطيط C، وحقوله أنواع C فقط
        self.packed = False             # هيكل_سي معبّأ: بلا حشو
        self.opaque = False             # هيكل_سي بلا جسم (0.14.0): نوع C مبهم، يُستعمل مؤشراً وحده

class StructInitNode(ASTNode):
    def __init__(self, struct_name, args, line=0, column=0):
        super().__init__(line, column)
        self.struct_name = struct_name
        self.args = args

class GetFieldNode(ASTNode):
    def __init__(self, obj_expr, field_name, line=0, column=0):
        super().__init__(line, column)
        self.obj_expr = obj_expr
        self.field_name = field_name

class SetFieldNode(ASTNode):
    def __init__(self, obj_expr, field_name, value_expr, line=0, column=0):
        super().__init__(line, column)
        self.obj_expr = obj_expr
        self.field_name = field_name
        self.value_expr = value_expr

class FuncDefNode(ASTNode):
    def __init__(self, name, params, return_type, body, type_params=None, line=0, column=0):
        super().__init__(line, column)
        self.name = name
        self.params = params
        self.return_type = return_type
        self.body = body
        self.type_params = type_params or []  # معاملات النوع الصريحة: ["ن", "م", ...]
        self.type_constraints = {}      # قيود معاملات النوع: الاسم -> أسماء السمات (0.17.0)
        self.unsafe = False         # خطر داله: جسمها منطقة خطرة، واستدعاؤها من منطقة خطرة فقط
        # يملؤه المحلل الدلالي للدوال التي ترجع حاوية أو هيكلاً:
        # (أنواع الوسائط) -> النوع الدقيق المُرجَع، ويقرؤه مولّد الكود
        self.return_types = {}
        # الشجرة المنوَّعة: (أنواع الوسائط) -> نسخة من جسم الدالة حلّلها المحلل الدلالي لتلك
        # الأنواع، وعلى كل تعبير فيها نوعه النهائي (sem_type). مولّد الكود يولّد من هذه النسخة.
        self.instances = {}

class ExternFuncNode(ASTNode):
    """
    خارجي "m" داله جذر(س كسر) كسر باسم "sqrt"
    تصريح دالة من مكتبة C: توقيع بلا جسم. library: اسم المكتبة أو None (مكتبة C)، c_name: اسم الرمز في C.
    """
    def __init__(self, name, params, return_type, library=None, c_name=None, line=0, column=0):
        super().__init__(line, column)
        self.name = name
        self.params = params
        self.return_type = return_type
        self.library = library
        self.c_name = c_name or name

class ReturnNode(ASTNode):
    """
    ارجع. value_expr القيمة (أو None). و0.19.0: في دالة قد تفشل يُكتب «ارجع قيمة, خطأ» فتصير
    error_expr تعبير الخطأ وvalue_expr القيمة (أو صفّ القيم)، وmulti يقول إنها كُتبت بفواصل.
    """
    def __init__(self, value_expr=None, line=0, column=0, error_expr=None, multi=False):
        super().__init__(line, column)
        self.value_expr = value_expr
        self.error_expr = error_expr
        self.multi = multi

class NoDefaultNode(ASTNode):
    """بلا_افتراضي: ترويسة في أول الوحدة؛ لا حجز من المخصص الافتراضي فيها (docs/manual-memory.md، القسم 2.11)."""


class DefaultAllocatorNode(ASTNode):
    """المخصص الافتراضي في موضع وسيط مخصص متروك (آخر المعاملات): يضيفه المحلل الدلالي، لا يُكتب في المصدر."""


class DeferNode(ASTNode):
    """
    خاتمه جملة: استدعاء أو إسناد يُؤجَّل إلى الخروج من الكتلة (نهايتها، أو ارجع وتوقف وتجاوز)، بعكس الترتيب.
    on_error: خاتمه_عند_خطأ: لا تُنفَّذ إلا إن خرجت الدالة بخطأ (في مكدس واحد مع خاتمه).
    """
    def __init__(self, stmt, line=0, column=0, on_error=False):
        super().__init__(line, column)
        self.stmt = stmt
        self.on_error = on_error


class CallExprNode(ASTNode):
    """استدعاء قيمة من نوع داله(...) ليست اسماً وحده: ق[0](س)، ع.ف(س)، صانع()(س)."""
    def __init__(self, callee, args, line=0, column=0):
        super().__init__(line, column)
        self.callee = callee
        self.args = args

class EnumDefNode(ASTNode):
    """
    تعداد الاسم[: العرض]:  ثم عضو في كل سطر، «الاسم» أو «الاسم = عدد» (docs/enums.md). بلا قيمة: موضعه من 0، أو السابق
    + 1 بعد عضو بقيمة (كـ C). والعرض نوع صحيح بحجمه (عدد32 افتراضياً، 0.14.0).
    """
    def __init__(self, name, members, line=0, column=0, values=None, width=None, payloads=None, type_params=None):
        super().__init__(line, column)
        self.name = name
        self.members = members          # [(الاسم، السطر، العمود)]
        self.values = values or [None] * len(members)   # قيمة مكتوبة لكل عضو أو None (0.14.0)
        self.width = width              # TypeExpr العرض أو None (0.14.0)
        # payloads[i] = [(field_name, TypeExpr)] للعضو i، أو [] إن لم يكن له حمولة (0.15.0)
        self.payloads = payloads if payloads is not None else [[] for _ in members]
        self.type_params = type_params or []   # معاملات النوع ["ن"] للتعدادات المعمَّمة (0.16.0)
        self.type_constraints = {}      # قيود معاملات النوع: الاسم -> أسماء السمات (0.17.0)
        self.implements = ()            # سمات يعلن التعداد تحقيقها (0.17.0)


class TraitDefNode(ASTNode):
    """
    سمة قابل_للمقارنة[ن]:  ثم  داله <(ا ن, ب ن) منطقي  في كل سطر (0.17.0، design-generics 5.2).
    تواقيع بلا جسم؛ ومعامل النوع يقوم مقام «النوع نفسه» فلا كلمة لـ Self.
      type_param : اسم معامل النوع ("ن")
      methods    : [(الاسم، [(اسم المعامل، نوعه)]، نوع الإرجاع، السطر، العمود)]
      requires   : أسماء سمات تطلبها هذه السمة (سمة قابل_للتجزئة[ن] يحقق قابل_للمساواة:)
    """
    def __init__(self, name, type_param, methods, requires=(), line=0, column=0):
        super().__init__(line, column)
        self.name = name
        self.type_param = type_param
        self.methods = methods
        self.requires = tuple(requires)


class ImplementsNode(ASTNode):
    """
    إعلان تحقيق لنوع معرَّف في مكان آخر (0.17.0، design-generics 5.3): جملة في المستوى الأعلى
        نقطة يحقق قابل_للطباعة
    وتجوز في وحدة النوع أو وحدة السمة وحدهما (قاعدة اليتيم).
    """
    def __init__(self, type_name, traits, line=0, column=0):
        super().__init__(line, column)
        self.type_name = type_name
        self.traits = tuple(traits)


class ErrorSetNode(ASTNode):
    """اخطاء: ثم اسم خطأ في كل سطر (المستوى الأعلى). الأسماء عامة في البرنامج كله."""
    def __init__(self, names, line=0, column=0):
        super().__init__(line, column)
        self.names = names              # [(الاسم، السطر، العمود)]


class ErrorValueNode(ASTNode):
    """خطأ.اسم: قيمة خطأ ثابتة."""
    def __init__(self, name, line=0, column=0):
        super().__init__(line, column)
        self.name = name


class TryNode(ASTNode):
    """جرّب تعبير: ناتج !ن الناجح، أو خروج الدالة الحالية بالخطأ نفسه."""
    def __init__(self, expr, line=0, column=0):
        super().__init__(line, column)
        self.expr = expr


class CatchNode(ASTNode):
    """
    تعبير والا قيمة   أو   تعبير والا اسم:  ثم كتلة. fallback للصيغة الأولى؛ name و body للثانية (الخطأ في المتغير name،
    وآخر سطر في كل مسار تعبير هو قيمة البديل أو قفز).
    """
    def __init__(self, expr, fallback=None, name=None, body=None, line=0, column=0, ignore=False):
        super().__init__(line, column)
        self.expr = expr
        self.fallback = fallback
        self.name = name
        self.body = body
        self.ignore = ignore            # «والا _»: يُهمَل الفشل صراحةً (جملة وحدها، منذ 0.11.0)

class ErrorContextNode(ASTNode):
    """قيمة خطأ بسياق (0.11.0): التعبير [بسبب سبب] [مع قيمة, قيمة ...] — docs/design-0.11.md القسم 2.1."""
    def __init__(self, expr, cause=None, values=(), line=0, column=0):
        super().__init__(line, column)
        self.expr = expr
        self.cause = cause
        self.values = list(values)

class FuncCallNode(ASTNode):
    def __init__(self, name, args, line=0, column=0, arg_names=None, arg_name_positions=None):
        super().__init__(line, column)
        self.name = name
        self.args = args
        # استدعاء مؤهَّل  وحدة.دالة(...): اسم الوحدة كما كُتب (يحلّه محمِّل الوحدات ثم يصير None)
        self.qualifier = None
        self.qualifier_column = column
        # لكل وسيط: اسم الحقل إن كُتب  اسم = قيمة  (إنشاء هيكل بالأسماء)، وإلا None؛ ومعه موضع الاسم
        self.arg_names = arg_names if arg_names is not None else [None] * len(args)
        self.arg_name_positions = (arg_name_positions if arg_name_positions is not None
                                   else [None] * len(args))