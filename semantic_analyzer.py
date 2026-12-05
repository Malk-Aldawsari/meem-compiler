# my_compiler/semantic_analyzer.py
"""
المحلل الدلالي وفاحص الأنواع.

الفكرة العامة:
  * يمر على كل الجمل (بما فيها الشروط والحلقات والدوال والهياكل) ويستنتج نوع كل تعبير.
  * لا يتوقف عند أول خطأ: كل جملة تُفحص داخل try/except، وتُجمع الأخطاء كلها
    في self.errors (والتحذيرات في self.warnings) لعرضها معاً.
  * بعد خطأ في تعريف متغير يُعرَّف المتغير بنوع UNKNOWN كي لا تنهال أخطاء متتالية
    ناتجة عن الخطأ الأول.
  * الدوال تُفحص عند استدعائها (لأن الأنواع الفعلية للوسائط معروفة حينها)، تماماً
    كما يفعل مولّد الكود. أما الدوال التي لا تُستدعى أبداً فتُفحص بأنواعها المعلنة
    وتتحول أخطاؤها إلى تحذيرات لأنها لن تؤثر على تشغيل البرنامج.
"""

import copy
import re

from .diagnostics import (
    CompilerError, PHASE_SEMANTIC, SEVERITY_WARNING, did_you_mean, suggest_similar, normalize_name,
    NAME_DISPLAY, related_position, lookup_id,
)
from .symbol_table import SymbolTable, Symbol
from .lang_types import (
    is_optional, optional, strip_optional, nullable_pointer, is_pointer_like,
    ARABIC_TYPES, UNKNOWN, CONTAINER_KINDS, is_dict_key,
    TYPE_SYNONYMS, type_to_arabic, is_numeric, is_aggregate_like, is_assignable,
    is_kind_spec, is_concrete, spec_matches, index_assign_is_array_form, type_to_source, is_pointer,
    is_function_type,
    EXTERN_TYPES, NUMERIC_TYPE_NAMES, REMOVED_TYPE_NAMES, is_sized, is_slice, value_type, C_STRING, is_integer, peer_type, widens,
    is_fallible, STANDARD_ERRORS, is_enum,
    is_type_param, unify_type_params, substitute_type_params,
)
from . import lang_types
from . import warning_policy
from .builtin_funcs import BUILTINS, resolve_builtin, is_range_call
from . import lowlevel              # noqa: F401  (يسجّل مدمجات الطبقة المنخفضة)
from . import std_intrinsics       # noqa: F401  (يسجّل الدوال الداخلية للمكتبة القياسية)
from .allocators import ALLOCATOR_CONSTANTS, is_default_allocator, require_allocator
from .ast_nodes import (ASTNode, TypeExpr, TypeArgNode, TupleNode, DestructureNode, GenericArgsNode,
                        ErrorPartNode, ValuePartNode,
                        TraitDefNode, ImplementsNode)
from .ast_nodes import (
    NumberNode, FloatNode, StringNode, CharNode, BoolNode, NoneNode,
    VarNode, IndexNode, BinaryOpNode, UnaryOpNode, ArrayNode,
    ListNode, DictNode, AssignNode, ConstAssignNode, IndexAssignNode, AugAssignNode,
    GlobalDeclNode, BreakNode, ContinueNode, ForInNode, WhileNode, IfNode,
    CaseNode, SwitchNode, StructDefNode, StructInitNode, GetFieldNode, SetFieldNode,
    FuncDefNode, ReturnNode, FuncCallNode, ExternFuncNode, DeferNode, DefaultAllocatorNode, UnsafeBlockNode,
    NoDefaultNode,
    UncheckedNode, ErrorSetNode, ErrorValueNode, TryNode, CatchNode, ErrorContextNode, EnumDefNode, CallExprNode,
    TaggedUnionPatternNode,
)


# دوال التحويل إلى الأنواع ثابتة الحجم (عدد8(س) ...): تقبل بلا_فحص قبلها
SIZED_CONVERSIONS = set(NUMERIC_TYPE_NAMES)


def mentioned_names(node):
    """أسماء المتغيرات المذكورة في جملة أو تعبير (لتحذيرَي خاتمه)."""
    names = set()

    def walk(value):
        if isinstance(value, VarNode):
            names.add(value.name)
        if isinstance(value, ASTNode):
            for key, child in vars(value).items():
                if not key.startswith("sem_"):
                    walk(child)
        elif isinstance(value, (list, tuple)):
            for child in value:
                walk(child)

    walk(node)
    if isinstance(node, (AssignNode, IndexAssignNode)):
        names.add(node.var_name)        # الهدف اسم لا عقدة
    return names


def noun_phrase(n, noun):
    """'1 argument' / '3 arguments': العدد مع الاسم مجموعاً إن زاد على واحد."""
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


# عقد التعابير التي لا فائدة منها كجملة مستقلة
PURE_EXPRESSION_NODES = (
    NumberNode, FloatNode, StringNode, CharNode, BoolNode, NoneNode,
    VarNode, IndexNode, BinaryOpNode, UnaryOpNode, ArrayNode,
    ListNode, DictNode, GetFieldNode,
)


def callee_text(node):
    """نص قصير للتعبير المستدعى في الرسائل: ق[…]، ع.ف، صانع(…)."""
    if isinstance(node, VarNode):
        return node.name
    if isinstance(node, GetFieldNode):
        return f"{callee_text(node.obj_expr)}.{node.field_name}"
    if isinstance(node, IndexNode):
        base = node.var_name if isinstance(node.var_name, str) else callee_text(node.var_name)
        return f"{base}[…]"
    if isinstance(node, FuncCallNode):
        return f"{node.name}(…)"
    if isinstance(node, CallExprNode):
        return f"{callee_text(node.callee)}(…)"
    return "the expression"



def hoist_c_structs(nodes):
    """
    تعريفات هيكل_سي بعد أول تصريح خارجي تُنقل قبله، فلا يهم ترتيبهما في الملف (6.3 في docs/design-0.11.md؛ كان E0155).
    تعريف الهيكل لا أثر له وقت التشغيل، فنقله لا يغيّر المعنى؛ والترتيب بين الهياكل نفسها يبقى.
    """
    first = next((i for i, n in enumerate(nodes) if isinstance(n, ExternFuncNode)), None)
    if first is None:
        return list(nodes)
    late = [n for n in nodes[first:] if isinstance(n, StructDefNode) and getattr(n, "c_layout", False)]
    if not late:
        return list(nodes)
    rest = [n for n in nodes[first:] if not any(n is m for m in late)]
    return list(nodes[:first]) + late + rest

# استدعاءات لا ترجع (6.1 في docs/design-0.11.md): تُعدّ قفزاً في آخر مسار كتلة «والا» وفي فحص الإرجاع
NORETURN_CALLS = frozenset({"panic", "os.exit"})

# حد عمق نسخ المعمَّم (0.16.0، design-generics 3): «هيكل س[ن]: داخل مؤشر[س[قائمة[ن]]]» ينسخ بلا نهاية،
# فيُرفض عند هذا العمق برسالته لا بـ E0385 المضلِّلة. وفوق GENERIC_INSTANCE_WARN نسخة تحذير استشاري (س9).
GENERIC_DEPTH_LIMIT = 10
GENERIC_INSTANCE_WARN = 256


# السمات القياسية (0.17.0، design-generics 5.3 و16.7): تعريفها في المجمّع لا في برنامج المستخدم، فالأنواع
# المدمجة تحققها مسبقاً. «عددي» بلا تواقيع يكتبها المبرمج: للمدمجة وحدها (BUILTIN_ONLY_TRAITS).
def _std_trait(methods, requires=()):
    return {"param": "T", "methods": methods, "requires": tuple(requires), "node": None, "standard": True}


STANDARD_TRAIT_DEFS = {
    "Equatable": _std_trait([("==", (("a", "T"), ("b", "T")), "bool")]),
    "Comparable": _std_trait([("<", (("a", "T"), ("b", "T")), "bool")], ("Equatable",)),
    "Hashable": _std_trait([("hash", (("x", "T"),), "u64")], ("Equatable",)),
    "Printable": _std_trait([("str", (("x", "T"),), "str")]),
    "Numeric": _std_trait([]),
}


def mangle_generic(name, type_args):
    """اسم نسخة المعمَّم: «زوج[نص,عدد64]». ثابت مشتق من الأنواع لا من عدّاد (design-generics 4)."""
    return f"{name}[{', '.join(type_to_arabic(t) for t in type_args)}]"

def node_at(line, column):
    """عقدة موضع وحدها، لرسالة تشير إلى سطر وعمود معلومين (0.19.0)."""
    return ASTNode(line, column)


class SemanticAnalyzer:
    def __init__(self, source_code: str = ""):
        self.source_code = source_code
        self.freed_containers = set()
        self.source_lines = source_code.splitlines() if source_code else []
        # الجذر يحمل سجلات الدوال والهياكل فقط؛ للمتغيرات نطاقات منفصلة
        self.root_scope = SymbolTable()
        self.main_scope = SymbolTable(parent=self.root_scope)
        self.current_scope = self.main_scope

        self.errors = []
        self.warnings = []
        # الأخطاء المعلّقة (0.19.0): {اسم المتغير: (سطر، عمود) إسنادِه} حتى تُقرأ
        self.error_pendings = {}

        self.in_loop = False
        self.loop_depth = 0
        self.current_func = None
        self.current_func_ret_type = None
        self.current_type_params = set()   # معاملات النوع الصريحة للدالة التي يُحلَّل تعريفها الآن
        self.type_param_bindings = {}      # ربطها بأنواع النسخة الجارية (جسم الدالة المعمَّمة)
        self.function_infos = []
        # المتغيرات المسندة حتماً عند النقطة الحالية: مجموعة للبرنامج الرئيسي ثم واحدة لكل دالة قيد
        # التحليل. التعريف يُسجَّل في النطاق عند أول إسناد ولو كان في فرع قد لا يُنفَّذ؛ هذه المجموعات
        # تميّز «معرّف» عن «أُسند له فعلاً في كل المسارات المؤدية إلى هنا».
        self.assigned_stack = [set()]
        # خاتمه: لكل كتلة جارية في الدالة الحالية (أو المستوى الأعلى) قائمة (أسماء ما ذُكر فيها، عقدتها)
        self.defer_frames = []
        self.unassigned_reported = set()
        # مواضع الصيغ القديمة مع النوع الذي استُنتج لها؛ يقرؤها fixer.py (الخيار --fix)
        self.fixes = []
        self.struct_defs = []           # (الاسم، تعريفه) لكل هيكل، للفحص الختامي
        self.struct_sites = {}          # اسم الهيكل -> (سطر، عمود) تعريفه الوحيد
        # الهياكل والتعدادات المعمَّمة (0.16.0، design-generics القسم 3): القالب يُسجَّل باسمه بلا معاملات،
        # ولكل تركيبة أنواع ملموسة نسخة باسم مشوَّه «الاسم[نوع,نوع]» هي نوع مستقل (هيكل أو تعداد عادي).
        self.generic_struct_templates = {}      # الاسم -> {type_params, node, module}
        self.generic_enum_templates = {}        # الاسم -> {type_params, node, module}
        self.generic_instances = {}             # (الاسم، أنواع ملموسة) -> الاسم المشوَّه
        self.generic_depth = 0                  # عمق النسخ الجاري (حد GENERIC_DEPTH_LIMIT)
        self.generic_binding_stack = []          # ربط معاملات النوع للنسخة التي تُبنى الآن
        self.generic_warned = set()             # أسماء حُذِّر لها فوق 256 نسخة (تحذير واحد لكل اسم)
        # السمات (0.17.0): مواضع التعريف، وتحقيقات تُفحص عند نهاية التحليل (الدوال موجودة أو تُشتق)
        self.trait_sites = {}
        self.pending_impls = []
        self.derived = {}                        # مفتاح النوع -> أسماء الدوال المشتقة تلقائياً
        self.forward_structs = set()    # أسماء هياكل المستوى الأعلى التي يجوز ذكرها قبل تعريفها
        self.defining_struct = None     # الهيكل الذي يُحلَّل نوع أحد حقوله الآن
        self.struct_table = {}          # اسم الهيكل -> تخطيطه؛ يُعلَّق على كل تعريف ليقرأه المولّد
        self.c_structs = {}             # هيكل_سي: اسمه -> معبّأ؟ (يُعلَّق مع جدول الهياكل)
        self.opaque_structs = set()     # هيكل_سي بلا جسم (0.14.0): يُستعمل مؤشراً وحده
        self.opaque_pointee = None      # اسم الهيكل الذي يُحَل الآن نوعاً مباشراً لـ مؤشر[...]
        # برنامج متعدد الملفات (modules.Program): لكل وحدة نطاقها الأعلى ونصها. None لبرنامج من ملف واحد
        self.allow_ffi = True           # --no-ffi: تصريح «خارجي» خارج المكتبة القياسية خطأ
        self.allow_system = True        # --no-system: استيراد ملفات ونظام في برنامج المستخدم خطأ (للملعب)
        # الطبقة المنخفضة (docs/low-level.md)
        self.allow_unsafe = True        # --no-unsafe: «خطر» خارج المكتبة القياسية خطأ
        self.warn_unproven = False      # --warn-unproven: يعرض ما لا يثبته المجمّع (warning_policy)
        # --strict-memory (درجة الذاكرة 2): كل حجز يلزمه تحرير مثبت. افتراضي للمكتبة القياسية وحدها
        self.strict_memory = False
        self.advise_manual = False      # --strict: تحذير استشاري عند جديد/حرر/محتوى واستدعاء «خارجي» في برنامج المستخدم
        self.narrowing = [{}]           # تضييق ن؟ (القسم 14.1): مكدس {مفتاح المتغير: النوع الداخلي}، مستوى لكل كتلة
        # مجموعات الأخطاء (0.11.0، docs/design-0.11.md القسم 2.7): ما قد ترجعه كل دالة، وحالات على الأخطاء تُفحص بعد التحليل
        self.error_sources = {}         # اسم الدالة → {(الصنف، البيانات، القيد): موضعه}
        self.error_switches = []        # (حالات، المصدر، القيد، الوصف، الوحدة)
        self.error_bindings = [{}]      # «خ» في والا خ: → (المصدر، القيد)
        self.unsafe_depth = 0           # > 0 داخل كتلة خطر أو جسم دالة خطر
        self.unsafe_sites = {"block": set(), "function": set()}     # مواضعها في برنامج المستخدم (للخلاصة)
        self.element_context = 0        # > 0 أثناء حلّ نوع العنصر في مؤشر[...] و شريحة[...] (تُقبل أنواع الحجم الثابت)
        # هل تُفحص الدوال التي لم تُستدعَ في الوحدات المستوردة؟ الفحص (--check) نعم؛ التشغيل العادي يفحص
        # الملف الرئيسي كاملاً والمستدعى فقط من الوحدات (زمن الاستيراد)
        self.check_unused_in_imports = True
        self.program = None
        self.module = None
        # بلا_افتراضي (docs/manual-memory.md، القسم 2.11): الوحدات التي تبدأ بالترويسة، والعلَم للبرنامج كله
        self.no_default_flag = False            # --no-default-allocator: كل وحدة غير المكتبة القياسية
        self.no_default_keys = set()            # مفاتيح الوحدات بالترويسة (None لبرنامج من ملف واحد)
        self.no_default_headers = set()         # id ترويسة في أول ملفها (غيرها خطأ)
        self.contexts = {}              # مفتاح الوحدة -> {"module", "scope", "assigned"}

    # ------------------------------------------------------------ الأخطاء

    def make_error(self, message, node, hint=None, length=None, notes=None, column=None, fix=None):
        line = getattr(node, "line", 0)
        col = column if column is not None else getattr(node, "column", 0)
        error = CompilerError(
            message, line, col, self.source_code,
            kind=PHASE_SEMANTIC, hint=hint, length=length or 1, notes=notes, file=self.file_label(),
            path=self.module.path if self.module is not None else None,
        )
        # fix: تعديلات الترحيل (diagnostics.CompilerError.migration_fixes)، كل منها (السطر، العمود، الطول، النص)
        error.migration_fixes = [{"line": f[0], "column": f[1], "length": f[2], "text": f[3],
                                  "kind": f[4] if len(f) > 4 else "replace"} for f in fix or ()]
        return error

    def raise_error(self, message, node, hint=None, length=None, notes=None, column=None, fix=None):
        raise self.make_error(message, node, hint, length, notes, column, fix)

    def report(self, message, node, hint=None, length=None, notes=None, column=None, fix=None):
        """يسجل الخطأ دون إيقاف الفحص."""
        self.errors.append(self.make_error(message, node, hint, length, notes, column, fix))

    def warn(self, message, node, hint=None, length=None):
        """
        تحذير، ومصيره من warning_policy (قرار المالك 2026-11-09): المؤكد يصير خطأ ترجمة، وما لا
        يثبته المجمّع لا يُعرض إلا مع --warn-unproven.
        """
        fate = warning_policy.severity(lookup_id(PHASE_SEMANTIC, SEVERITY_WARNING, message))
        if fate == "error":
            self.errors.append(self.make_error(message, node, hint=hint, length=length))
            return False
        if fate == "unproven" and not self.warn_unproven:
            return False
        line = getattr(node, "line", 0)
        col = getattr(node, "column", 0)
        warning = CompilerError(
            message, line, col, self.source_code,
            kind=PHASE_SEMANTIC, hint=hint, length=length or 1, severity=SEVERITY_WARNING,
            file=self.file_label(), path=self.module.path if self.module is not None else None,
        )
        self.warnings.append(warning)
        return True

    def warn_advisory(self, message, node, hint=None, length=None, extra_hint=None):
        """
        تحذير استشاري (لا يصير خطأ مع --strict). يمرّ بسياسة التحذيرات كغيره، فقد تُسقطه أو ترفعه
        خطأً؛ ولا يُلمس warnings[-1] إلا إن بقي تحذيراً فعلاً.
        """
        if not self.warn(message, node, hint=hint, length=length):
            return False
        self.warnings[-1].advisory = True
        if extra_hint:
            self.warnings[-1].hint = (self.warnings[-1].hint or "") + extra_hint
        return True

    def removed_form(self, message, node, hint, length=None):
        """صيغة أُزيلت في 0.8.0 (كانت مهجورة بتحذير): خطأ ترجمة لا يوقف الفحص، و--fix يكتب البديل (self.fixes)."""
        error = self.make_error(message, node, hint + " (or run --fix and it writes them for you)", length)
        error.removed_form = True
        self.errors.append(error)

    # ------------------------------------------------------------ الوحدات

    def file_label_of(self, module_key):
        """اسم ملف وحدة كما يظهر في تشخيصاتها (None في برنامج من ملف واحد)."""
        if self.program is None or module_key is None or not self.program.multi_file:
            return None
        return self.contexts[module_key]["module"].display

    def file_label(self):
        """اسم الملف في التشخيص: يُذكر في برنامج متعدد الملفات فقط."""
        if self.program is not None and self.program.multi_file and self.module is not None:
            return self.module.display
        return None

    def enter_module(self, key):
        """ينتقل إلى سياق وحدة (نصها ونطاقها الأعلى) ويرجع مفتاح السياق السابق."""
        previous = self.module.key if self.module is not None else None
        if key is None or key == previous or key not in self.contexts:
            return previous
        if previous is not None:
            self.contexts[previous]["assigned"] = self.assigned_stack[0]
        context = self.contexts[key]
        self.module = context["module"]
        self.source_code = self.module.code
        self.source_lines = self.source_code.splitlines()
        self.main_scope = context["scope"]
        self.assigned_stack[0] = context["assigned"]
        return previous

    def imported_constant(self, name, node):
        """ثابت علني من وحدة مستوردة في الملف الحالي (يُذكر باسمه مباشرة)، أو None."""
        if self.module is None:
            return None
        found = {}
        for _n, imported, alias in self.module.imports:
            if imported.exports_constant(name):
                found.setdefault(imported.key, (imported, alias))     # الوحدة مرة ولو استُوردت باسمين
        found = list(found.values())
        if len(found) > 1:
            qualified = " or ".join(f"{alias}.{name}" for _m, alias in found)
            files = " and ".join(f"'{m.display}'" for m, _a in found)
            self.raise_error(
                f"the name '{name}' is defined in more than one imported file: {files}", node,
                hint=f"write the name qualified to say which you mean: {qualified}", length=len(name),
            )
        if not found:
            return None
        return self.module_constant(found[0][0].key, name, node)

    def module_constant(self, key, name, node):
        symbol = self.contexts[key]["scope"].symbols.get(name)
        if symbol is None:
            return None
        node.sem_module = key           # الشجرة المنوَّعة: الثابت يعيش في نطاق تلك الوحدة
        return symbol["symbol"]

    def other_module_hint(self, name, callable_wanted):
        """اسم غير معرَّف هنا لكنه في وحدة محمَّلة لم يستوردها هذا الملف، أو متغير خاص بوحدة مستوردة."""
        if self.program is None or self.module is None:
            return None
        imported = {m.key for _n, m, _a in self.module.imports}
        for module in self.program.modules:
            if module is self.module:
                continue
            exported = module.exports(name) if callable_wanted else module.exports_constant(name)
            if exported and module.key not in imported:
                return (f"'{name}' is defined in the module '{module.name}', which this file has not imported "
                        f"(an import does not pass through modules); add at the top of the file: import {module.name}")
            if not callable_wanted and module.key in imported and name in module.variables:
                return (f"'{name}' is a variable private to the module '{module.name}': a module's non-constant variables "
                        "are not imported; a module exposes them through functions.")
        return None

    # --------------------------------------------------------- الواجهة العامة

    def analyze_program(self, nodes):
        """
        يفحص البرنامج كاملاً ويرجع (الأخطاء، التحذيرات). nodes: جمل برنامج من ملف واحد، أو
        modules.Program (وحداته مرتبة بحيث يسبق المستورَد مستورِده، ولكلٍّ نطاقه الأعلى).
        """
        program = nodes if hasattr(nodes, "modules") else None
        all_nodes = program.all_nodes() if program is not None else nodes
        # الحاويات (قائمة، قاموس) التي يحررها البرنامج في أي موضع: المولّد يفحص «لاشيء» عند قراءتها وحدها (القسم 1 من 0.10)
        self.freed_containers = set()
        for key, module_nodes in ([(m.key, m.nodes) for m in program.modules] if program is not None else [(None, nodes)]):
            if module_nodes and isinstance(module_nodes[0], NoDefaultNode):
                self.no_default_keys.add(key)
                self.no_default_headers.add(id(module_nodes[0]))
        # التعدادات (تعداد الاسم:) تُعرف قبل التحليل: نوع يُذكر قبل سطر تعريفه كالهياكل (docs/enums.md)
        lang_types.ENUMS.clear()
        lang_types.ENUM_INFO.clear()
        lang_types.TUPLES.clear()
        # السمات (0.17.0): تُعرف قبل التحليل كالتعدادات، فسمة تُذكر في قيد قبل سطر تعريفها؛ وتحقيق
        # الأنواع المدمجة يعلنه المجمّع (design-generics 5.3)
        lang_types.TRAITS.clear()
        lang_types.TRAIT_IMPLS.clear()
        lang_types.GENERIC_INSTANCE_ARGS.clear()
        lang_types.TRAIT_IMPLS.update(lang_types.builtin_trait_impls())
        lang_types.TRAITS.update(STANDARD_TRAIT_DEFS)
        for n in all_nodes:
            if isinstance(n, TraitDefNode):
                lang_types.TRAITS.setdefault(n.name, {
                    "param": n.type_param,
                    "methods": [(m[0], m[1], m[2]) for m in n.methods],
                    "requires": n.requires,
                    "node": n,
                })
        SymbolTable.SHARED_STRUCTS.clear()
        for n in all_nodes:
            # التعداد المعمَّم (0.16.0): القالب ليس نوعاً؛ نسخه تُسجَّل عند استعمالها
            if isinstance(n, EnumDefNode) and n.type_params:
                continue
            if isinstance(n, EnumDefNode) and n.name not in lang_types.ENUMS:
                lang_types.ENUMS[n.name] = [m for m, _l, _c in n.members]
                # القيم والعرض (0.14.0): تُحسب هنا لأن النوع يُذكر قبل سطره؛ وتُفحص في visit_EnumDefNode
                width_name = str(n.width) if n.width is not None else None
                width = lang_types.TYPE_ALIASES.get(width_name, width_name)
                width = ARABIC_TYPES.get(width, None) if width is not None else "i32"
                values, previous = [], -1
                for given in n.values:
                    previous = given if given is not None else previous + 1
                    values.append(previous)
                is_tagged = any(bool(p) for p in n.payloads)
                lang_types.ENUM_INFO[n.name] = {
                    "values": values, "width": width if lang_types.is_integer(width) else "i32",
                    "is_tagged_union": is_tagged,
                    "payloads": [],           # يُملأ بالأنواع المحلولة في visit_EnumDefNode
                }
        # قوالب المعمَّم (0.16.0): تُعرف قبل التحليل كالتعدادات، فنوع معمَّم يُذكر في توقيع قبل سطر تعريفه
        self.generic_struct_templates.clear()
        self.generic_enum_templates.clear()
        self.generic_instances.clear()
        self.generic_warned.clear()
        for n in all_nodes:
            if isinstance(n, StructDefNode) and n.type_params:
                self.generic_struct_templates.setdefault(
                    n.struct_name, {"type_params": list(n.type_params), "node": n, "module": None})
            elif isinstance(n, EnumDefNode) and n.type_params:
                self.generic_enum_templates.setdefault(
                    n.name, {"type_params": list(n.type_params), "node": n, "module": None})
        # أسماء الأخطاء (اخطاء:) في كل ملفات البرنامج: عامة، تُعرف قبل تحليل أي ملف (docs/errors-design.md)
        lang_types.ERROR_NAMES[:] = list(STANDARD_ERRORS)
        for n in all_nodes:
            if isinstance(n, ErrorSetNode):
                for name, _line, _col in n.names:
                    if name not in lang_types.ERROR_NAMES:
                        lang_types.ERROR_NAMES.append(name)
        # هياكل المستوى الأعلى المكتوبة أنواع حقولها كلها: يجوز لهيكل قبلها أن يذكرها عبر قائمة أو قاموس
        self.forward_structs = {
            n.struct_name for n in all_nodes
            if isinstance(n, StructDefNode) and all(f.type_expr is not None for f in n.fields)
        }
        if program is None:
            nodes[:] = hoist_c_structs(nodes)
            self.analyze_block(nodes)
            self.error_pendings_check(None, "program")   # 0.19.0: خطأ لم يُفحص في المستوى الأعلى
        else:
            for module in program.modules:
                module.nodes[:] = hoist_c_structs(module.nodes)
            self.program = program
            self.warnings.extend(program.warnings)
            for module in program.modules:
                self.contexts[module.key] = {
                    "module": module, "scope": SymbolTable(parent=self.root_scope), "assigned": set(),
                }
            if not self.allow_system:
                self.check_system_imports(program)
            for module in program.modules:
                self.enter_module(module.key)
                self.current_scope = self.main_scope
                self.analyze_block(module.nodes)
                self.error_pendings_check(None, "module")   # 0.19.0: خطأ لم يُفحص في المستوى الأعلى
        if not self.errors:
            # تحليلة الهروب الواحدة: ملخص لكل دالة، وتحذيرا الذاكرة E0471 وE0472 (0.13.0، memory_check.py)، قبل فحص
            # الدوال غير المستدعاة (ما لا يُستدعى لا يسرّب)
            from .memory_check import MemoryCheck
            MemoryCheck(self).run(program, nodes if program is None else None)
        self.finalize()
        self.check_error_sets()
        if program is not None:
            program.freed_containers = self.freed_containers
        return self.errors, self.warnings

    SYSTEM_MODULES = ("fs", "os")

    def check_system_imports(self, program):
        """--no-system: برنامج المستخدم لا يستورد وحدتي الملفات والنظام (لا ملفات ولا بيئة ولا وسائط ولا إنهاء)."""
        for module in program.modules:
            if module.is_std:
                continue
            self.enter_module(module.key)
            for node, imported, _alias in module.imports:
                if imported.is_std and imported.name in self.SYSTEM_MODULES:
                    self.report(
                        f"the module '{imported.name}' is refused by the --no-system option", node, length=len("import"),
                        hint="this mode is for the playground: no files, no environment variables and no arguments. What is available from the standard library: math and random.")

    def analyze(self, node):
        """إرسال إلى دالة الزيارة المناسبة (قد يرفع CompilerError)."""
        if node is None:
            return None
        if isinstance(node, list):
            return self.analyze_block(node)
        pre = node.__dict__.pop("_pre_analyzed", None) if isinstance(node, ASTNode) else None
        if pre is not None:
            return pre                          # حُلّل قبلُ (الاستدعاء الموحَّد) ونوعه معلَّق عليه
        method_name = f"visit_{type(node).__name__}"
        visitor = getattr(self, method_name, self.generic_visit)
        result = visitor(node)
        if result is not None:
            # الشجرة المنوَّعة: النوع النهائي للتعبير يُعلَّق على عقدته (الجمل ترجع None)
            node.sem_type = result
        return result

    def generic_visit(self, node):
        return None

    def analyze_block(self, stmts):
        self.defer_frames.append([])
        self.push_narrowing({})
        try:
            return self._analyze_block(stmts)
        finally:
            self.last_block_narrowing = self.narrowing[-1]     # تضييق نهاية الكتلة: يجمعه analyze_branches
            self.pop_narrowing()
            self.defer_frames.pop()

    def _analyze_block(self, stmts):
        res = None
        terminated_by = None
        warned = False
        for stmt in stmts:
            if terminated_by and not warned:
                self.warn(
                    "this code will never run",
                    stmt,
                    hint=f"the '{terminated_by}' statement before it ends this block's execution.",
                )
                warned = True
            errors_before = len(self.errors)
            res = self.analyze_statement(stmt)
            if isinstance(stmt, IfNode):
                # «اذا س == لاشيء:» ثم قفز، بلا غير ذلك: ما بعدها في الكتلة يرى س من نوعه الداخلي (وعكسها)
                if not stmt.else_body and self.terminates(stmt.body):
                    self.narrowing[-1].update(self.narrowing_facts(stmt.condition, False))
            if len(self.errors) == errors_before:   # لا نحذّر بعد جملة خاطئة أصلاً
                if isinstance(stmt, ReturnNode):
                    terminated_by = "return"
                elif isinstance(stmt, BreakNode):
                    terminated_by = "stop"
                elif isinstance(stmt, ContinueNode):
                    terminated_by = "skip"
        return res

    # ----------------------------------------------- «قد يُستخدم قبل إسناده»

    @property
    def assigned(self):
        return self.assigned_stack[-1]

    @assigned.setter
    def assigned(self, value):
        self.assigned_stack[-1] = value

    def check_assigned(self, name, node):
        """يحذّر إن قُرئ متغير معرّف لكنه لم يُسند له في كل المسارات المؤدية إلى هذا الموضع."""
        local = self.current_scope.contains_locally(name)
        known = name in self.assigned if local else name in self.assigned_stack[0]
        if known:
            return
        try:
            node.maybe_unassigned = True       # مولّد الكود يضيف فحصاً وقت التشغيل للحاويات
        except AttributeError:
            pass
        key = (name, getattr(node, "line", 0), getattr(node, "column", 0))
        if key in self.unassigned_reported:
            return
        self.unassigned_reported.add(key)
        self.warn(
            f"the variable '{name}' may be used here before a value is assigned to it", node,
            hint="assign it an initial value before the condition or the loop that defines it; if that path never runs its value is zero or empty.",
            length=len(name),
        )

    @staticmethod
    def is_noreturn_call(node):
        """استدعاء لا يرجع: خطا_قاتل، ونظام.انهِ (الاسم الداخلي المؤهَّل بعد محمّل الوحدات)."""
        return isinstance(node, FuncCallNode) and node.name in NORETURN_CALLS

    def terminates(self, stmts):
        """هل تنتهي الكتلة حتماً بخروج (ارجع/توقف/تجاوز، أو استدعاء لا يرجع)، فلا يتابع التنفيذ ما بعدها؟"""
        for s in stmts:
            if isinstance(s, (ReturnNode, BreakNode, ContinueNode)) or self.is_noreturn_call(s):
                return True
            if isinstance(s, UnsafeBlockNode) and self.terminates(s.body):
                return True
            if isinstance(s, IfNode) and s.else_body and self.terminates(s.body) and self.terminates(s.else_body):
                return True
        return False

    # ------------------------------------------- تضييق النوع الاختياري (0.11.0، القسم 14.1)

    @staticmethod
    def describe_operand(node):
        return node.name if isinstance(node, VarNode) else "the value"

    def symbol_key(self, name):
        """هوية المتغير للتضييق: النطاق الذي عُرّف فيه واسمه."""
        scope = self.current_scope
        while scope is not None:
            if name in scope.symbols:
                return (id(scope), name)
            scope = scope.parent
        return None

    def narrowed_type(self, name):
        key = self.symbol_key(name)
        return self.narrowing[-1].get(key) if key is not None else None

    def narrowing_facts(self, cond, positive):
        """المتغيرات التي يثبت الشرط أنها ليست لاشيء حين يكون صواباً (positive) أو خطاءً: {مفتاح: النوع الداخلي}."""
        if not isinstance(cond, BinaryOpNode):
            return {}
        if cond.op in ("!=", "=="):
            var = cond.left if isinstance(cond.right, NoneNode) else cond.right if isinstance(cond.left, NoneNode) \
                else None
            if not isinstance(var, VarNode) or getattr(var, "module_key", None) is not None:
                return {}
            if (cond.op == "!=") != positive:
                return {}
            symbol = self.current_scope.lookup(var.name)
            key = self.symbol_key(var.name)
            if symbol is None or key is None or not is_optional(symbol.type):
                return {}
            return {key: symbol.type[1]}
        if cond.op == "and" and positive or cond.op == "or" and not positive:
            facts = dict(self.narrowing_facts(cond.left, positive))
            facts.update(self.narrowing_facts(cond.right, positive))
            return facts
        return {}

    def push_narrowing(self, facts):
        level = dict(self.narrowing[-1])
        level.update(facts)
        self.narrowing.append(level)

    def pop_narrowing(self):
        self.narrowing.pop()

    def after_assignment(self, name, var_type, val_type):
        """إسناد قيمة قد تكون لاشيء يلغي التضييق في كل المستويات؛ وقيمة غير اختيارية تضيّقه في الكتلة الجارية."""
        key = self.symbol_key(name)
        if key is None or not is_optional(var_type):
            return
        for level in self.narrowing:
            level.pop(key, None)
        if val_type not in ("none", UNKNOWN) and not is_optional(val_type):
            self.narrowing[-1][key] = var_type[1]

    def forget_assigned_in(self, stmts):
        """قبل جسم حلقة: ما يُسند إليه في الجسم لا يبقى مضيَّقاً (الدورة التالية تراه بعد الإسناد)."""
        names = set()

        def walk(node):
            if isinstance(node, list):
                for n in node:
                    walk(n)
                return
            if isinstance(node, (AssignNode, AugAssignNode)):
                names.add(node.var_name if isinstance(node, AssignNode) else getattr(node.target, "name", None))
            for value in getattr(node, "__dict__", {}).values():
                if isinstance(value, (list, ASTNode)):
                    walk(value)
        walk(stmts)
        for name in names:
            key = self.symbol_key(name) if name else None
            if key is not None:
                for level in self.narrowing:
                    level.pop(key, None)

    def analyze_branches(self, branches, may_skip, narrowings=None, error_restrictions=None):
        """
        يحلل فروعاً بديلة (جسما اذا/غير ذلك، فروع حالات) من حالة الإسناد نفسها، ثم يجعل الحالة
        بعدها تقاطع ما أُسند في الفروع التي يتابع التنفيذ بعدها. may_skip: قد لا يُنفَّذ أي فرع.
        """
        before = set(self.assigned)
        outcomes = [before] if may_skip else []
        # التضييق بعد الفروع: ما يثبت في نهاية كل فرع لا يقفز (ومعه حالة «لم يُنفَّذ فرع» إن أمكن)
        narrow_outcomes = []
        if may_skip:
            skipped = dict(self.narrowing[-1])
            if narrowings and len(narrowings) > len(branches):
                skipped.update(narrowings[len(branches)])
            narrow_outcomes.append(skipped)
        for index, stmts in enumerate(branches):
            self.assigned = set(before)
            self.push_narrowing(narrowings[index] if narrowings else {})
            bindings = dict(self.error_bindings[-1])
            bindings.update(error_restrictions[index] if error_restrictions else {})
            self.error_bindings.append(bindings)
            try:
                self.analyze_block(stmts)
            finally:
                self.pop_narrowing()
                self.error_bindings.pop()
            if not self.terminates(stmts):
                outcomes.append(self.assigned)
                narrow_outcomes.append(self.last_block_narrowing)
        if outcomes:
            self.assigned = set.intersection(*outcomes)
        if narrow_outcomes:
            common = {k: v for k, v in narrow_outcomes[0].items()
                      if all(o.get(k) == v for o in narrow_outcomes[1:])}
            self.narrowing[-1].update(common)
        # كل الفروع تخرج: ما بعدها لا يُنفَّذ، فلا معنى للتحذير فيه؛ تبقى حالة آخر فرع

    def analyze_statement(self, node):
        """يفحص جملة واحدة ويلتقط أخطاءها كي يستمر الفحص بعدها."""
        try:
            if isinstance(node, CatchNode):
                node.sem_statement = True       # جملة وحدها: لا ناتج يُنتظر من كتلتها
            if (isinstance(node, PURE_EXPRESSION_NODES) or self.is_pure_builtin_call(node)) \
                    and not getattr(node, "sem_yield_candidate", False):
                self.warn(
                    "this expression does no work as a statement of its own",
                    node,
                    hint="use print(...) to show the value, or assign it to a variable.",
                )
            if getattr(node, "unchecked", None) is not None:
                # بلا_فحص قبل جملة إسناد إلى عنصر: كالصيغة داخل التعبير، في منطقة خطر وحدها
                self.require_unsafe("'unchecked' indexing", node, length=len("unchecked"))
                if not isinstance(node, (IndexAssignNode, AugAssignNode)):
                    self.raise_error("'unchecked' comes before an assignment to an item: unchecked container[index] = value", node,
                                     length=len("unchecked"))
            result = self.analyze(node)
            if is_fallible(result):
                self.fallible_misuse(node, result, discarded=True)
            if self.is_new_call(node):
                self.warn(
                    "the result of 'new' is dropped: the slot cannot be reached or freed after this line", node,
                    hint="assign the pointer to a variable: p = new(...)", length=len(node.name),
                )
            if isinstance(node, (AssignNode, ConstAssignNode)):
                self.assigned.add(node.var_name)
                self.annotate_variable(node)
            return result
        except CompilerError as e:
            self.errors.append(e)
            self.recover(node)
            if isinstance(node, (AssignNode, ConstAssignNode)):
                self.assigned.add(node.var_name)
            return None

    def annotate_variable(self, node):
        """الشجرة المنوَّعة: نوع المتغير بعد جملة الإسناد (يقرؤه المولّد لتعريف المتغير وتحويل القيمة)."""
        symbol = self.current_scope.lookup(node.var_name)
        if symbol is not None:
            node.sem_var_type = symbol.type

    def is_pure_builtin_call(self, node):
        if not isinstance(node, FuncCallNode):
            return False
        builtin = resolve_builtin(node.name, self.current_scope)
        return builtin is not None and builtin.pure

    def recover(self, node):
        """بعد فشل جملة: نعرّف المتغير المتأثر بنوع UNKNOWN لتفادي أخطاء متسلسلة."""
        if isinstance(node, (AssignNode, ConstAssignNode)):
            scope = self.current_scope
            known = scope.contains_locally(node.var_name) if self.current_func else scope.contains(node.var_name)
            if not known:
                self.current_scope.define(
                    node.var_name,
                    Symbol(node.var_name, UNKNOWN, is_const=isinstance(node, ConstAssignNode)),
                )

    # ------------------------------------------------- تحديد مواضع دقيقة في السطر

    def _line_text(self, node):
        line = getattr(node, "line", 0)
        if 1 <= line <= len(self.source_lines):
            return self.source_lines[line - 1]
        return ""

    def annotation_column(self, node, var_name, type_name):
        """عمود اسم النوع في:  الاسم النوع = ...  (أو None إن تعذر تحديده)."""
        if getattr(type_name, "column", 0):
            return type_name.column
        text = self._line_text(node)
        m = re.search(re.escape(var_name) + r"\s+" + re.escape(type_name), text)
        return (m.end() - len(type_name) + 1) if m else None

    def return_type_column(self, node):
        text = self._line_text(node)
        close = text.rfind(")")
        if close < 0:
            return None
        idx = text.find(node.return_type, close)
        return idx + 1 if idx >= 0 else None

    # ----------------------------------------------------------- أدوات الأسماء

    def visible_variable_names(self):
        names = []
        scope = self.current_scope
        while scope is not None:
            names.extend(scope.symbols.keys())
            scope = scope.parent
        return names

    def callable_names(self):
        """كل ما يُستدعى بأقواس: دوال الملف وهياكله، والمدمجات."""
        scope = self.current_scope
        names = list(scope.functions.keys()) + list(scope.structs.keys()) + \
            [name for name, builtin in BUILTINS.items() if not builtin.internal]
        if self.module is None:
            return names
        # في برنامج متعدد الملفات: أسماء هذا الملف (بلا بادئة وحدة) وما يستورده من أسماء علنية
        own_prefix = self.module.internal("")
        visible = [n[len(own_prefix):] for n in names if own_prefix and n.startswith(own_prefix)]
        visible += [n for n in names if "." not in n]
        for _node, imported, _alias in self.module.imports:
            visible += [n for n in imported.public_names() if imported.exports(n)]
        return visible

    def undefined_name_error(self, name, node, column=None):
        scope = self.current_scope
        length = len(name)

        if scope.contains_function(name):
            return self.make_error(
                f"'{name}' is a function's name, not a variable", node,
                hint=f"to call the function write {name}(...) with the brackets and the arguments.",
                length=length, column=column,
            )
        if scope.contains_struct(name):
            return self.make_error(
                f"'{name}' is a struct's name, not a variable", node,
                hint=f"to build a value of the struct write {name}(...).",
                length=length, column=column,
            )
        if self.module is not None and any(alias == name for _n, _m, alias in self.module.imports):
            return self.make_error(
                f"'{name}' is an imported module, not a value", node,
                hint=f"write what you want from it after the dot: {name}.name or {name}.function(...)",
                length=length, column=column,
            )
        # مع المتغيرات: دالة أو هيكل أو مدمجة تطابق الاسم بعد التطبيع (إطبع ← اطبع)
        wanted = normalize_name(name)
        same_callables = [c for c in self.callable_names() if normalize_name(c) == wanted]
        hint = self.other_module_hint(name, callable_wanted=False) or did_you_mean(
            name, self.visible_variable_names() + same_callables,
            extra="make sure the variable is defined (by assigning a value to it) before it is used, and that its name is spelled right.",
        )
        return self.make_error(
            f"the variable '{name}' is not defined in this scope", node,
            hint=hint, length=length, column=column,
        )

    def lookup_variable(self, name, node, column=None):
        symbol = self.current_scope.lookup(name)
        if not symbol:
            symbol = self.imported_constant(name, node)
            if symbol is not None:
                return symbol
            raise self.undefined_name_error(name, node, column)
        if self.current_func is not None and not self.current_scope.contains_locally(name):
            self.current_func["global_reads"].add(name)
        self.check_assigned(name, node)
        return symbol

    # ---------------------------------------------- المتغيرات العامة داخل الدوال

    def global_write_error(self, name, node, column=None):
        return self.make_error(
            f"'{name}' is a global variable and cannot be changed inside the function '{self.current_func['name']}' without declaring that",
            node,
            hint=f"add the line \"global {name}\" at the start of the function to change the global variable, or pick another name if you want a local one.",
            length=len(name), column=column,
        )

    def is_undeclared_global(self, name):
        """اسم يُقرأ داخل دالة من النطاق العام دون تصريح 'global' ودون متغير محلي يحجبه."""
        return (self.current_func is not None
                and not self.current_scope.contains_locally(name)
                and self.main_scope.contains_locally(name))

    def assignment_symbol(self, name, node):
        """الرمز الذي سيُسند إليه، أو None إن كان الإسناد سينشئ متغيراً جديداً.

        داخل الدوال: الإسناد إلى اسم غير محلي ينشئ متغيراً محلياً (يحجب العام إن وُجد)،
        إلا إذا قرأت الدالة المتغير العام قبل ذلك — فهذا خطأ يُرجَّح أن المقصود به 'global'.
        """
        if self.current_func is None or self.current_scope.contains_locally(name):
            return self.current_scope.lookup(name)
        if name in self.current_func["global_reads"] and self.main_scope.contains_locally(name):
            raise self.global_write_error(name, node)
        return None

    def visit_GlobalDeclNode(self, node):
        if self.current_func is None:
            self.raise_error(
                "'global' is only used inside functions", node,
                hint="outside functions every variable is global already.", length=len("global"),
            )
        scope = self.current_scope
        for name, column in node.names:
            main_entry = self.main_scope.symbols.get(name)
            if scope.contains_locally(name):
                if scope.symbols[name] is not main_entry:
                    self.report(
                        f"'{name}' is defined locally in the function before it is declared global", node,
                        hint=f"put \"global {name}\" at the start of the function before any assignment to it, and do not use the same name for a parameter.",
                        length=len(name), column=column,
                    )
                continue
            if main_entry is None:
                self.report(
                    f"there is no global variable named '{name}'", node,
                    hint=did_you_mean(
                        name, self.main_scope.symbols.keys(),
                        extra="define the variable outside the functions before the first call to this one.",
                    ),
                    length=len(name), column=column,
                )
                continue
            scope.symbols[name] = main_entry      # الاسم المحلي يشير إلى المتغير العام نفسه
            if name in self.assigned_stack[0]:
                self.assigned.add(name)
        return None

    # ------------------------------------------------------ تحليل القيم والأنواع

    def analyze_value(self, node):
        """يحلل تعبيراً يجب أن ينتج قيمة (أي ليس استدعاء دالة من نوع فراغ)."""
        t = self.analyze(node)
        if is_fallible(t) and not self.fallible_allowed():
            self.fallible_misuse(node, t)
        if t == "void":
            name = node.name if isinstance(node, FuncCallNode) else "the function"
            if isinstance(node, FuncCallNode) and resolve_builtin(name, self.current_scope):
                self.raise_error(
                    f"'{name}' is a command, not a function that returns a value", node,
                    hint="use it as a statement of its own only.", length=len(name),
                )
            self.raise_error(
                f"the function '{name}' is of type 'void' and returns no value that can be used",
                node,
                hint="call it as a statement of its own, or change its return type if you want to use its result.",
                length=len(name) if isinstance(node, FuncCallNode) else 1,
            )
        return t

    def fallible_allowed(self):
        """هل الموضع الجاري يقبل قيمة قد تفشل (الإسناد يفحصها بنفسه، 0.19.0)؟"""
        return getattr(self, "allow_fallible_value", False)

    def fallible_misuse(self, node, t, discarded=False):
        """قيمة !ن في موضع لا يقبلها: خطأ ترجمة يقول ما يُكتب (docs/errors-design.md، القسم 4)."""
        what = f"'{node.name}(...)'" if isinstance(node, FuncCallNode) else "this expression"
        source = f"{node.name}(...)" if isinstance(node, FuncCallNode) else "the expression"
        no_value = t[1] == "void"
        # 0.19.0: الخطأ قيمة إرجاع أخيرة، فالنداء يُفكَّك (docs/design-errors-go.md)
        if discarded:
            message = f"the result of {what} may be an error and is dropped"
        else:
            message = f"{what} returns {'an error' if no_value else 'a value and an error'}: take them both"
        take = f"err = {source}" if no_value else f"value, err = {source}"
        drop = f"_ = {source}" if no_value else f"value, _ = {source}"
        self.raise_error(
            message, node,
            hint=f"write  {take}  and then  if err != nil:  (or  match err), "
                 f"or drop the error on purpose with  {drop}",
            length=len(node.name) if isinstance(node, FuncCallNode) else None,
        )

    def resolve_optional(self, type_name, inner_expr, node, column):
        """ن؟ (0.11.0، docs/design-0.11.md القسم 14): لأي نوع كامل يقبله التصميم."""
        inner = self.resolve_declared(inner_expr, node, column)
        bad = None
        if inner in ("void", "none", "allocator") or is_fallible(inner):
            bad = "it has no value that is or is not there" if inner == "void" else "is never optional"
        elif nullable_pointer(inner) or inner == C_STRING:
            bad = "a pointer accepts nil already: write it without the ?"
        elif isinstance(inner, tuple) and inner[0] in ("array", "slice"):
            # الهيكل والصف يكونان اختياريين منذ 0.14.0 (design-types-survey القرار 4)؛ المصفوفة والشريحة لا
            bad = "an array and a slice are never optional (use a list)"
        if bad:
            self.raise_error(f"the type '{type_name}' is not valid: '{inner_expr}' {bad}", node,
                             hint="T? is for a value type, a str, a container, a struct or a tuple: i64?  str?  list[str]?  Point?",
                             length=len(str(type_name)), column=column)
        return ("opt", inner)

    def resolve_declared(self, type_name, node, column=None):
        """
        يحوّل نوعاً مكتوباً في الكود إلى النوع الداخلي. النتيجة نوع كامل (عدد، قائمة[عدد]) أو
        مواصفة جزئية: ('kind', ...) لحاوية بلا نوع عناصر أو لاسم هيكل، وقد تقع داخل نوع حاوية
        (قائمة[نقطة]). انظر lang_types.spec_matches و is_concrete.
        """
        column = getattr(type_name, "column", None) or column
        args = getattr(type_name, "args", ())
        if not args and str(type_name) in self.current_type_params:
            # داخل نسخة: المعامل مربوط بنوعها الملموس؛ وفي التعريف يبقى مواصفةً
            return self.type_param_bindings.get(str(type_name), ("param", str(type_name)))
        if getattr(type_name, "fields", None) is not None:
            return self.resolve_tuple_type(type_name, node, column)
        if getattr(type_name, "optional", False):
            return self.resolve_optional(type_name, args[0], node, column)
        if getattr(type_name, "fallible", False):
            if not getattr(self, "allow_fallible_type", False):
                self.raise_error(
                    f"the type '{type_name}' is only a function's return type", node,
                    hint="a !T value is not stored: handle it where the function is called, with try or iferr. And write the variable's type without the '!'.",
                    length=len(str(type_name)), column=column,
                )
            for error_name in getattr(type_name, "error_set", None) or ():
                if error_name not in lang_types.ERROR_NAMES:
                    self.raise_error(
                        f"the error '{error_name}' is not defined", node, length=len(str(type_name)), column=column,
                        hint=did_you_mean(error_name, lang_types.ERROR_NAMES,
                                          extra="define the program's errors in a block:  errors:  then one name per line"))
            self.allow_fallible_type = False
            try:
                inner = self.resolve_declared(args[0], node, column)
            finally:
                self.allow_fallible_type = True
            # معامل نوع بعد '!' يجوز (داله ف[ن](...) !ن): يكتمل لكل نسخة (design-generics 8)
            pending = is_type_param(inner) or lang_types.is_pending_generic(inner)
            if inner in ("none", "error") or is_fallible(inner) or not (is_concrete(inner) or pending):
                self.raise_error(
                    f"the return type '{type_name}' is not valid", node,
                    hint="after '!' comes a complete type or void:  !i64  !str  !list[str]  !void",
                    length=len(str(type_name)), column=column,
                )
            return ("fallible", inner)
        if args:
            return self.resolve_container_type(type_name, node, column)
        if type_name == "c_str":
            return C_STRING
        if not args and type_name in lang_types.ENUMS and not self.current_scope.contains_struct(type_name):
            return ("enum", str(type_name))
        type_name_text = str(type_name)
        if type_name_text in lang_types.TYPE_ALIASES:
            type_name = lang_types.TYPE_ALIASES[type_name_text]
        elif type_name_text in lang_types.REMOVED_TYPE_NAMES:
            replacement = lang_types.REMOVED_TYPE_NAMES[type_name_text]
            line = getattr(type_name, "line", None) or getattr(node, "line", 0)
            col = column or getattr(node, "column", 0)
            self.report(
                f"the type '{type_name_text}' was removed: write its width, usually {replacement}", node,
                hint=f"integers come with their widths since 0.12.0: i8 i16 i32 i64, u8 ... u64, f32 f64. The common one is {replacement}.",
                length=len(type_name_text), column=column, fix=[(line, col, len(type_name_text), replacement)])
            type_name = replacement
        if type_name in ARABIC_TYPES:
            internal = ARABIC_TYPES[type_name]
            if internal == "slice":
                self.raise_error(
                    "the type 'slice' needs its item type", node,
                    hint="write slice[i64] or slice[byte] or slice[StructName].", length=len(type_name), column=column,
                )
            if internal in ("dict", "list", "array"):
                return ("kind", internal)
            if internal == "ptr":
                self.raise_error(
                    "the type 'pointer' needs its pointee type", node,
                    hint="write pointer[i64] or pointer[StructName].", length=len(type_name), column=column,
                )
            return internal
        if type_name in self.opaque_structs and type_name != self.opaque_pointee:
            self.opaque_by_value(type_name, node, column)
        if self.current_scope.contains_struct(type_name):
            # نوع الهيكل الكامل إن تحدد؛ وإلا (حقول بلا أنواع لم يُنشأ بعد) مواصفة بالاسم
            known = self.current_scope.get_struct(type_name)["type"]
            if known is None and type_name == self.defining_struct:
                return ("struct", type_name)        # الهيكل يذكر نفسه في نوع حقله (عبر قائمة أو قاموس)
            return known if known is not None else ("kind", "struct", type_name)
        if self.defining_struct is not None and type_name in self.forward_structs:
            return ("struct", type_name)            # هيكل معرَّف لاحقاً في المستوى الأعلى (إشارة متبادلة)
        candidates = list(ARABIC_TYPES.keys()) + list(self.current_scope.structs.keys())
        synonym = TYPE_SYNONYMS.get(type_name) or TYPE_SYNONYMS.get(type_name.lower())
        if synonym:
            hint = f"did you mean '{synonym}'?"
        else:
            hint = did_you_mean(
                type_name, candidates,
                extra="the available types: i64, f64 (and the other widths), str, char, bool, map, list, array, or the name of a defined struct.",
            )
        self.raise_error(f"unknown type '{type_name}'", node, hint=hint, length=len(type_name), column=column)

    def resolve_tuple_type(self, texpr, node, column):
        """
        (خارج عدد64, باقي عدد64): هيكل بلا اسم (0.14.0، design-types-survey القرارات 2–4). اسمه صيغته بالأنواع الداخلية
        المكتوبة بالعربية، فصفّان بالأسماء والأنواع نفسها بالترتيب نفسه نوع واحد في البرنامج كله (lang_types.TUPLES).
        """
        types = []
        for fname, ftexpr in zip(texpr.fields, texpr.args):
            self.element_context += 1
            try:
                t = self.resolve_declared(ftexpr, node)
            finally:
                self.element_context -= 1
            if t in ("void", "none") or not is_concrete(t) or is_fallible(t):
                self.raise_error(f"the type of the field '{fname}' in the tuple is not valid: '{ftexpr}'", node,
                                 length=len(str(ftexpr)), column=getattr(ftexpr, "column", column))
            types.append(t)
        name = "(" + ", ".join(f"{n} {type_to_arabic(t)}" for n, t in zip(texpr.fields, types)) + ")"
        if name not in lang_types.TUPLES:
            layout = (tuple(texpr.fields), tuple(types))
            lang_types.TUPLES[name] = layout
            sdef = {"fields": [{"name": n, "type": t, "default": None, "node": None} for n, t in zip(*layout)],
                    "node": None, "nodes": [], "type": ("struct", name), "module": None, "tuple": True}
            SymbolTable.SHARED_STRUCTS[name] = sdef
            self.struct_table[name] = layout
        return ("struct", name)

    def analyze_tuple(self, node, expected):
        """قيمة صف (ا, ب) حيث يُنتظر صف: عدد العناصر عدد حقوله، وكل عنصر بنوع حقله."""
        names, types = lang_types.TUPLES[expected[1]]
        if len(node.elements) != len(names):
            self.raise_error(
                f"the tuple '{expected[1]}' has {len(names)} fields but the value holds {len(node.elements)}", node,
                hint=f"write a value for every field in order: ({', '.join(names)})", length=1)
        for element, fname, ftype in zip(node.elements, names, types):
            got = self.analyze_expected(element, value_type(ftype))
            self.check_assignable(value_type(ftype), got, element,
                                  f"the field '{fname}' in the tuple is of type '{type_to_arabic(ftype)}' but the value is of type '{type_to_arabic(got)}'")
        node.sem_type = expected
        return expected

    def visit_TupleNode(self, node):
        for element in node.elements:
            self.analyze_value(element)
        self.raise_error(
            "a tuple value with no known type: its type comes from its place", node,
            hint="write a tuple where its type is known: a return in a function whose return type is a tuple, or a variable with its type: n (quotient i64, rest i64) = (3, 1), or an item in a list whose type is known.",
            length=1)

    def visit_ErrorPartNode(self, node):
        """داخلي: خطأ قيمةٍ قد تفشل."""
        self.analyze(node.value_expr)
        return ("opt", "error")

    def visit_ValuePartNode(self, node):
        """داخلي: قيمة قيمةٍ قد تفشل."""
        t = self.analyze(node.value_expr)
        return t[1] if is_fallible(t) else UNKNOWN

    def error_pending(self, name, line, column):
        """
        خطأ أُسند ولم يُقرأ بعد (0.19.0، docs/design-errors-go.md القرار 2د). يُغلق عند أول قراءة،
        وما بقي معلَّقاً عند نهاية الكتلة أو عند الإرجاع خطأُ ترجمة.
        """
        pending = self.error_pendings
        if name in pending:
            first = pending[name]
            self.raise_error(
                f"the error in '{name}' is written over before it was checked", node_at(line, column),
                hint=f"check the first error (if {name} != nil) before the next call, "
                     f"or ignore it with _ — it was set on line {first[0]}", length=len(name))
        pending[name] = (line, column)

    def error_read(self, name):
        """قراءة خطأ: تُغلق تعليقه."""
        self.error_pendings.pop(name, None)

    def error_pendings_check(self, node, where):
        """ما بقي من أخطاء معلّقة: خطأ ترجمة واحد عن أولها."""
        if not self.error_pendings:
            return
        if self.errors:                 # فوق خطأ آخر: لا رسالة ثانية مشتقّة منه
            self.error_pendings.clear()
            return
        name, (line, column) = next(iter(self.error_pendings.items()))
        self.error_pendings.clear()
        self.raise_error(
            f"the error in '{name}' is never checked", node_at(line, column),
            hint=f"write  if {name} != nil:  (or match {name}), or pass it on with  return {name}, "
                 f"or ignore it on purpose with  _  in place of the name", length=len(name))

    def destructure_fallible(self, node, value_t):
        """
        n, err = f() حيث f ترجع (ن, error?) — 0.19.0: القيمة والخطأ في متغير مخفي واحد
        {رقم الخطأ، القيمة}، ثم إسناد عادي لكل اسم: الأخير يأخذ الخطأ، والباقي القيمة أو حقولها.
        """
        inner = value_t[1]
        hidden = f"·res{node.line}_{node.column}"
        holder = AssignNode(hidden, node.value_expr, line=node.line, column=node.column)
        holder.sem_var_type = value_t               # القيمة قد تفشل: تُخزَّن كما هي في المخفي
        self.current_scope.define(hidden, value_t)
        expanded = [holder]
        *value_targets, (err_target, err_line, err_column) = node.targets
        wanted = 0 if inner == "void" else (len(lang_types.TUPLES[inner[1]][0])
                                            if lang_types.is_tuple(inner) else 1)
        if len(value_targets) != wanted:
            shape = ("err = f()" if wanted == 0 else
                     "value, err = f()" if wanted == 1 else
                     ", ".join(lang_types.TUPLES[inner[1]][0]) + ", err = f()")
            self.raise_error(
                f"the call gives {wanted} value(s) and an error, and {len(value_targets)} name(s) "
                f"were written before the error", node,
                hint=f"write:  {shape}   (and _ for what you do not want)", length=1)
        if wanted:
            value_holder = f"·val{node.line}_{node.column}"
            part = ValuePartNode(VarNode(hidden, line=node.line, column=node.column),
                                 line=node.line, column=node.column)
            part.sem_type = inner
            value_assign = AssignNode(value_holder, part, line=node.line, column=node.column)
            value_assign.sem_var_type = inner
            self.current_scope.define(value_holder, inner)
            expanded.append(value_assign)
            if wanted == 1:
                target, line, column = value_targets[0]
                if target != "_":
                    one = AssignNode(target, VarNode(value_holder, line=line, column=column),
                                     line=line, column=column)
                    self.analyze_statement(one)
                    expanded.append(one)
            else:
                names, _types = lang_types.TUPLES[inner[1]]
                for (target, line, column), fname in zip(value_targets, names):
                    if target == "_":
                        continue
                    one = AssignNode(target, GetFieldNode(VarNode(value_holder, line=line, column=column),
                                                          fname, line=line, column=column),
                                     line=line, column=column)
                    self.analyze_statement(one)
                    expanded.append(one)
        if err_target != "_":
            err_part = ErrorPartNode(VarNode(hidden, line=err_line, column=err_column),
                                     line=err_line, column=err_column)
            err_part.sem_type = ("opt", "error")
            err_assign = AssignNode(err_target, err_part, line=err_line, column=err_column)
            self.analyze_statement(err_assign)
            expanded.append(err_assign)
            self.error_pending(err_target, err_line, err_column)
        node.sem_expanded = expanded
        return None

    def visit_DestructureNode(self, node):
        """خ, ب = قسم(7, 2): الصف في متغير مخفي، ثم إسناد عادي لكل اسم من حقله (والمولّد يُنفّذ sem_expanded)."""
        hidden = f"·row{node.line}_{node.column}"
        probe = self.analyze(node.value_expr)
        if is_fallible(probe):                     # 0.19.0: قيمة وخطأ
            return self.destructure_fallible(node, probe)
        holder = AssignNode(hidden, node.value_expr, line=node.line, column=node.column)
        self.analyze_statement(holder)
        symbol = self.current_scope.lookup(hidden)
        value_t = symbol.type if symbol is not None else UNKNOWN
        if value_t == UNKNOWN:
            node.sem_expanded = [holder]
            return None
        if not lang_types.is_tuple(value_t):
            if len(node.targets) == 1 and node.targets[0][0] == "_" \
                    and value_t in ("error", ("opt", "error")):
                # 0.19.0: «_ = err» إهمال صريح لخطأ في يدك (وتحليله أعلاه قرأه فأغلق تعليقه)
                node.sem_expanded = []
                return None
            if len(node.targets) == 1 and node.targets[0][0] == "_":
                self.raise_error(
                    "'_ =' is for dropping the error of a call that may fail, and this value cannot fail",
                    node.value_expr,
                    hint="call it as a statement of its own, or put the value in a variable.")
            self.raise_error(
                f"destructuring is for a tuple, and the value is of type '{type_to_arabic(value_t)}'", node.value_expr,
                hint="q, r = f() where f returns a tuple:  func f() (quotient i64, rest i64):")
        names, _types = lang_types.TUPLES[value_t[1]]
        if len(node.targets) != len(names):
            self.raise_error(
                f"the destructuring has {len(node.targets)} names and the tuple '{value_t[1]}' has {len(names)} fields", node,
                hint=f"a name for every field in order ({', '.join(names)}), and _ for a field you do not want.", length=1)
        expanded = [holder]
        for (target, line, column), fname in zip(node.targets, names):
            if target == "_":
                continue
            assign = AssignNode(target, GetFieldNode(VarNode(hidden, line=line, column=column), fname,
                                                     line=line, column=column), line=line, column=column)
            self.analyze_statement(assign)
            expanded.append(assign)
        node.sem_expanded = expanded
        return None

    def resolve_function_type(self, texpr, node, column):
        """داله(عدد, نص) كسر: نوع مؤشر دالة. المعاملات أنواع قيم كاملة، والإرجاع مثلها أو فراغ."""
        *params, ret = texpr.args
        resolved = []
        for p in params:
            t = self.resolve_declared(p, node)
            if t in ("void", "none") or not is_concrete(t):
                self.raise_error(f"the type of the parameter '{p}' in '{texpr}' is not valid", node,
                                 hint="a function's parameter types are complete: i64, list[str], StructName...",
                                 length=len(str(p)), column=getattr(p, "column", column))
            resolved.append(t)
        # الإرجاع قد يكون !ن (0.14.0، design-0.11 القسم 2.5): الاستدعاء عبره ناتجه !ن يُعالَج بـ جرّب أو والا. والمجموعة
        # المكتوبة (!{ا} ن) تُقبل للتوثيق ولا يُفحص احتواؤها بعد: الاستدعاء عبر المؤشر مجموعته مفتوحة
        saved = getattr(self, "allow_fallible_type", False)
        self.allow_fallible_type = True
        try:
            r = self.resolve_declared(ret, node)
        finally:
            self.allow_fallible_type = saved
        if r == "none" or not is_concrete(r) or (is_fallible(r) and not is_concrete(r[1])):
            self.raise_error(f"the return type '{ret}' in '{texpr}' is not valid", node,
                             hint="a complete return type, or void for a function that returns no value.",
                             length=len(str(ret)), column=getattr(ret, "column", column))
        return ("func", tuple(resolved), r)

    def resolve_container_type(self, texpr, node, column):
        """قائمة[نوع]، قاموس[نوع_المفتاح, نوع_القيمة]، مصفوفة[نوع, الحجم]."""
        if getattr(texpr, "function", False):
            return self.resolve_function_type(texpr, node, column)
        base = texpr.base
        # نوع معمَّم مكتوب في موضع نوع (0.16.0): زوج[نص, عدد64] و نتيجة[ن] في توقيع أو حقل أو تصريح
        if base in self.generic_struct_templates or base in self.generic_enum_templates:
            return self.resolve_generic_type(texpr, base, node, column)
        kind = ARABIC_TYPES.get(base)
        forms = {"list": "list[item_type]", "dict": "map[key_type, value_type]",
                 "array": "array[item_type, size]", "ptr": "pointer[pointee_type]",
                 "slice": "slice[item_type]"}
        if kind not in forms:
            self.raise_error(
                f"the type '{base}' does not take item types in brackets", node,
                hint=did_you_mean(
                    base, [name for name, internal in ARABIC_TYPES.items() if internal in forms],
                    extra="the brackets are for containers and pointers only: list[i64] map[str, i64] array[i64, 3] pointer[i64]",
                ),
                length=len(base), column=column,
            )

        def bad_form():
            self.raise_error(
                f"the form of the type '{texpr}' is not correct", node,
                hint=f"the form is: {forms[kind]}", length=len(base), column=column,
            )

        def element(arg):
            if isinstance(arg, int):
                bad_form()
            t = self.resolve_declared(arg, node)
            if t in ("void", "none"):
                self.raise_error(
                    f"the items of '{base}' cannot be of type '{arg}'", node,
                    length=len(arg), column=getattr(arg, "column", column),
                )
            return t

        args = texpr.args
        if kind == "ptr":
            if len(args) != 1 or isinstance(args[0], int):
                bad_form()
            arg = args[0]
            self.element_context += 1
            self.opaque_pointee = getattr(arg, "base", None) if not getattr(arg, "args", ()) else None
            try:
                pointee = self.resolve_declared(arg, node)
            finally:
                self.element_context -= 1
                self.opaque_pointee = None
            arg_column = getattr(arg, "column", column)
            if pointee in ("void", "none"):
                self.raise_error(
                    f"cannot make a pointer to '{arg}'", node, length=len(str(arg)), column=arg_column,
                )
            # داخل تعريف معمَّم: مؤشر[كومة[ن]] و مؤشر[ن] يكتملان عند النسخ (0.17.0)
            if not is_concrete(pointee) and self.current_type_params \
                    and (is_type_param(pointee) or lang_types.is_pending_generic(pointee)):
                return ("ptr", pointee)
            if not is_concrete(pointee):
                if is_kind_spec(pointee) and pointee[1] == "struct":
                    hint = (f"the struct '{pointee[2]}' is defined with fields that have no types, so its type is not settled yet; "
                            "write its fields' types (or run --fix).")
                else:
                    hint = "write the item type, like: pointer[list[i64]]"
                self.raise_error(
                    f"the pointee's type is not fully specified: '{arg}'", node,
                    hint=hint, length=len(str(arg)), column=arg_column,
                )
            return ("ptr", pointee)
        if kind == "slice":
            if len(args) != 1 or isinstance(args[0], int):
                bad_form()
            self.element_context += 1
            try:
                elem = element(args[0])
            finally:
                self.element_context -= 1
            self.require_raw_element(elem, node, f"the items of '{texpr}'", column=getattr(args[0], "column", column))
            return ("slice", elem)
        if kind == "list":
            if len(args) != 1:
                bad_form()
            return ("list", element(args[0]))
        if kind == "dict":
            if len(args) != 2:
                bad_form()
            key, value = element(args[0]), element(args[1])
            # داخل تعريف معمَّم: قاموس[ن, منطقي] يُفحص مفتاحه عند النسخ بنوع ملموس (0.17.0)،
            # والقيد [ن يحقق قابل_للتجزئة] هو ما يضمنه عند التعريف
            if (is_type_param(key) or lang_types.is_pending_generic(key)) and self.current_type_params:
                return ("dict", key, value)
            if not is_dict_key(key):
                self.raise_error(
                    f"the key type '{args[0]}' is not supported in maps", node,
                    hint="the supported keys are: str, the integers with their widths (i64, u8...), char, bool and an enum; and a type of your own if it declares 'impl Hashable' in its definition (so its hash and equality are derived).",
                    length=len(args[0]), column=getattr(args[0], "column", column),
                )
            return ("dict", key, value)
        if len(args) != 2 or not isinstance(args[1], int) or isinstance(args[0], int):
            bad_form()
        if args[1] < 1:
            self.raise_error(
                "an array's size must be 1 or more", node, length=len(base), column=column,
            )
        return ("array", element(args[0]), args[1])

    def matches_kind(self, spec, actual):
        return spec_matches(spec, actual)

    def try_resolve_declared(self, type_name, node, column=None):
        """
        يرجع (النوع، None) أو (None، الخطأ) دون رفعه: القيمة تُحلَّل أولاً (ليُبلَّغ خطؤها قبل خطأ
        النوع كما كان)، لكن النوع المصرّح به يلزم قبلها ليُعطى للقوائم والقواميس الحرفية.
        """
        try:
            return self.resolve_declared(type_name, node, column), None
        except CompilerError as e:
            return None, e

    # ------------------------------------- القوائم والقواميس الحرفية والنوع المتوقع

    def accepts_number(self, arg, found, want):
        """
        وسيط مدمجة من النوع found حيث تنتظر want: نفسه، أو يتسع فيه بالتوسيع الآمن (يُعلَّق sem_cast فيحوّله المولّد)،
        أو حرفية تتكيف. وفي الترحيل المؤقت: الصحيح حيث يُنتظر كسر64 كما كان.
        """
        if found == want or found == UNKNOWN:
            return True
        if self.literal_value(arg) is not None and self.adapt_literal(arg, want):
            return True
        if widens(found, want):
            arg.sem_cast = want
            return True
        return False

    @staticmethod
    def literal_value(expr):
        """قيمة حرفية عددية (5، 2.5، -3) أو None: ما يتكيف مع النوع المطلوب (design-numerics القسم 2.3)."""
        if isinstance(expr, (NumberNode, FloatNode)):
            return expr.value
        if isinstance(expr, UnaryOpNode) and expr.op == "-" and isinstance(expr.expr, (NumberNode, FloatNode)):
            return -expr.expr.value
        return None

    def literal_fits(self, expr, target):
        """هل تتكيف الحرفية مع النوع بلا خطأ؟ الصحيحة مع كل عدد في مداه، والكسرية مع الكسر وحده."""
        value = self.literal_value(expr)
        if value is None or target not in lang_types.NUMERIC_INFO:
            return False
        if lang_types.is_float_type(target):
            return True
        if isinstance(value, float):
            return False
        low, high = lang_types.int_bounds(target)
        return low <= value <= high

    def adapt_literal(self, expr, target):
        """
        الحرفية العددية تأخذ النوع العددي المطلوب وتُفحص سعته عند الترجمة (E0457)؛ والكسرية حيث يُطلب صحيح E0464.
        يرجع النوع، أو None إن لم تكن حرفية أو لم يكن الهدف عدداً.
        """
        value = self.literal_value(expr)
        if value is None or target not in lang_types.NUMERIC_INFO:
            return None
        if isinstance(value, float) and lang_types.is_integer(target):
            self.raise_error(f"the fraction literal {value} where an integer '{type_to_arabic(target)}' is expected", expr,
                             hint="write an integer, or convert with a rounding: math.round(...)")
        if lang_types.is_integer(target):
            low, high = lang_types.int_bounds(target)
            if not low <= value <= high:
                self.raise_error(f"the literal {value} is outside the range of '{type_to_arabic(target)}' ({low} to {high})", expr,
                                 hint="pick a wider type, or write a value inside the range.")
            value = int(value)
        else:
            value = float(value)
            if target == "f32" and abs(value) > 3.4028234663852886e38 and value != float("inf"):
                low, high = "-3.4028235e38", "3.4028235e38"
                self.raise_error(f"the literal {value} is outside the range of '{type_to_arabic(target)}' ({low} to {high})", expr,
                                 hint="pick f64, or write a value inside the range.")
        expr.sem_const = (target, value)
        expr.sem_type = target
        return target

    def analyze_expected(self, expr, expected):
        """
        يحلل تعبيراً يُنتظر منه نوع معيّن (من تصريح، أو نوع متغير موجود، أو معامل، أو نوع إرجاع).
        القائمة أو القاموس الحرفي يأخذ نوعه من المتوقع: [] و {} بلا عناصر، والأعداد الصحيحة حيث
        يُنتظر كسر، والقائمة الحرفية حيث تُنتظر مصفوفة. بقية التعابير تُحلَّل كالمعتاد.
        """
        if isinstance(expected, tuple) and expected and not is_kind_spec(expected):
            if isinstance(expr, ListNode) and expected[0] in ("list", "array"):
                expr.sem_type = self.check_literal_allocation(expr, self.list_literal(expr, expected))
                return expr.sem_type
            if isinstance(expr, DictNode) and expected[0] == "dict":
                expr.sem_type = self.check_literal_allocation(expr, self.dict_literal(expr, expected))
                return expr.sem_type
            if isinstance(expr, TupleNode) and lang_types.is_tuple(expected):
                return self.analyze_tuple(expr, expected)
            if expected[0] == "ptr" and self.is_new_call(expr):
                result = self.analyze_new(expr, expected[1])
                if result != UNKNOWN:
                    expr.sem_type = result
                return result
        expected_base = expected[1] if isinstance(expected, tuple) and (is_optional(expected) or is_fallible(expected)) \
            else expected
        if isinstance(expr, TupleNode) and lang_types.is_tuple(expected_base):
            return self.analyze_tuple(expr, expected_base)
        if expected_base in lang_types.NUMERIC_INFO and self.literal_value(expr) is not None:
            adapted = self.adapt_literal(expr, expected_base)
            if adapted is not None:
                return adapted
        return self.analyze_value(expr)

    @staticmethod
    def is_empty_literal(expr):
        return (isinstance(expr, ListNode) and not expr.elements) or (isinstance(expr, DictNode) and not expr.keys)

    def empty_literal_type(self, node, expected, default, what):
        """نوع قائمة/قاموس حرفي بلا عناصر: من السياق إن حدّده كاملاً، وإلا النوع القديم مع تحذير."""
        if expected is not None and expected[0] != "array":
            if is_concrete(expected):
                return expected
            self.raise_error(
                f"cannot build {what} of type '{type_to_arabic(expected)}': the item type is not fully specified",
                node,
                hint="the type holds a struct whose fields have no types, so its type is not settled yet; write its fields' types in its definition (or run --fix).",
            )
        example = "name list[str] = []" if default[0] == "list" else "name map[str, f64] = {}"
        self.removed_form(f"{what} with no item type", node, hint=f"give the type at the definition, like: {example}")
        self.fixes.append({"module": self.module.key if self.module is not None else None, "line": node.line, "kind": "empty", "name": None, "type": type_to_source(default)})
        return default

    def widen(self, types, spec):
        """
        عناصر عددية تتوسّع كلها بأمان إلى النوع المنتظر تُعدّ منه (عدد32 في قائمة[عدد64]، كسر32 في قائمة[كسر64]؛ والحرفية
        تكيّفت قبلها: 1 ← 1.0). والمتغير الصحيح لا يصير كسراً ضمناً (lang_types.widens، design-numerics القسم 4.1).
        """
        known = [t for t in types if t != UNKNOWN]
        return spec in lang_types.NUMERIC_INFO and bool(known) and all(lang_types.widens(t, spec) for t in known)

    def list_literal(self, node, expected=None):
        elem_spec = expected[1] if expected else None
        if not node.elements and (expected is None or expected[0] == "list"):
            list_type = self.empty_literal_type(node, expected, ("list", "int"), "an empty list")
            return list_type

        elem_types = [self.analyze_expected(e, elem_spec) for e in node.elements]
        as_array = expected is not None and expected[0] == "array"
        if is_optional(elem_spec) and is_concrete(elem_spec):
            first_t = self.optional_elements(elem_types, node.elements, elem_spec, "the list")
        elif self.widen(elem_types, elem_spec):
            first_t = elem_spec
        else:
            first_t = self._unify_element_types(elem_types, node, "the array" if as_array else "the list")
        if as_array:
            if len(node.elements) != expected[2]:
                got = noun_phrase(len(node.elements), "item") \
                    if node.elements else "no items"
                self.raise_error(
                    f"the array is declared with size {expected[2]} but the value holds {got}", node,
                    hint="how many items are in the brackets must equal the size written in the type.",
                )
            list_type = ("array", first_t, len(node.elements))
        else:
            list_type = ("list", first_t)
        return list_type

    def dict_literal(self, node, expected=None):
        if not node.keys:
            dict_type = self.empty_literal_type(node, expected, ("dict", "str", "int"), "an empty map")
            return dict_type

        key_spec, val_spec = (expected[1], expected[2]) if expected else (None, None)
        key_types = [self.analyze_expected(k, key_spec) for k in node.keys]
        val_types = [self.analyze_expected(v, val_spec) for v in node.values]
        first_k = self._unify_element_types(key_types, node, "the map's keys")
        if is_optional(val_spec) and is_concrete(val_spec):
            first_v = self.optional_elements(val_types, node.values, val_spec, "the map's values")
        elif self.widen(val_types, val_spec):
            first_v = val_spec
        else:
            first_v = self._unify_element_types(val_types, node, "the map's values")

        if first_k != UNKNOWN and not is_dict_key(first_k):
            bad_key = next(k for k in node.keys)
            self.raise_error(
                f"the key type '{type_to_arabic(first_k)}' is not supported in maps",
                bad_key,
                hint="the supported keys are: str, the integers with their widths (i64, u8...), char, bool and an enum; and a type of your own if it declares 'impl Hashable' in its definition (so its hash and equality are derived).",
            )

        seen = {}
        for k in node.keys:
            if isinstance(k, (StringNode, NumberNode, CharNode, BoolNode)):
                key_id = (type(k).__name__, k.value)
                if key_id in seen:
                    self.warn(
                        f"the key {k.value!r} is repeated in the map",
                        k,
                        hint="only the last value for this key will be kept.",
                    )
                seen[key_id] = True
        dict_type = ("dict", first_k, first_v)
        return dict_type

    def apply_declared(self, declared, val_type, node, what="the assigned value"):
        """يتحقق من مطابقة قيمة للنوع المعلن ويرجع نوع المتغير الناتج."""
        if val_type == UNKNOWN:
            return declared if isinstance(declared, str) else UNKNOWN
        if is_optional(declared):
            if is_assignable(declared, val_type) or spec_matches(declared, val_type):
                return declared
            self.raise_error(
                f"the type of {what} '{type_to_arabic(val_type)}' does not match the declared type '{type_to_arabic(declared)}'",
                node, hint=self.optional_hint(val_type),
            )
        if isinstance(declared, tuple):  # حاوية بنوع عناصرها، أو مواصفة جزئية
            if not self.matches_kind(declared, val_type):
                self.raise_error(
                    f"the type of {what} '{type_to_arabic(val_type)}' does not match the declared type '{type_to_arabic(declared)}'",
                    node, hint=self.struct_mismatch_hint(declared, val_type) or self.pointer_mismatch_hint(declared, val_type),
                )
            return declared if is_pointer(declared) else val_type      # لاشيء في مؤشر: النوع هو المصرّح به
        if declared == val_type:
            return declared
        if is_numeric(declared) and is_assignable(declared, val_type):
            return declared                     # التوسيع الآمن الضمني (design-numerics القسم 4.1)
        if declared == "rawptr" and val_type == "none":
            return declared
        if is_numeric(declared) and is_numeric(val_type) and not (
                lang_types.is_float_type(val_type) and lang_types.is_integer(declared)):
            self.raise_error(
                f"'{type_to_arabic(val_type)}' is not assigned to '{type_to_arabic(declared)}' implicitly: the value may not fit", node,
                hint=f"narrowing is explicit and its range is checked: {type_to_arabic(declared)}(value)")
        hint = self.optional_hint(val_type, declared)
        if declared == "int" and val_type == "float":
            hint = "there is no automatic conversion from a fraction to an integer."
        elif declared in ("void", "none"):
            hint = "a variable of this type cannot be made."
        self.raise_error(
            f"the type of {what} '{type_to_arabic(val_type)}' does not match the declared type '{type_to_arabic(declared)}'",
            node, hint=hint,
        )

    @staticmethod
    def none_typed_hint(holder, val_type):
        """
        موضع بدأ بـ لاشيء بلا نوع (فنوعه «لاشيء») ثم أُسندت إليه قيمة من نوع آخر: التلميح يقترح
        التصريح بالنوع بالصيغة التي تناسب الموضع (متغير، قائمة، قاموس، حقل هيكل).
        """
        wanted = type_to_source(val_type) or "the type"
        if holder and holder[0] == "list":
            return f"declare the list's item type when it is defined, like: name list[{wanted}] = [nil]"
        if holder and holder[0] == "dict":
            key = type_to_source(holder[1]) or "str"
            return f"declare the map's value type when it is defined, like: name map[{key}, {wanted}] = {{...}}"
        if holder and holder[0] == "field":
            return f"write the field's type in the struct's definition, like: {holder[1]} {wanted} = nil"
        return f"declare the type when the variable is defined, like: name {wanted} = nil"

    @staticmethod
    def optional_hint(val_type, target=None):
        """تلميح القيمة الاختيارية حيث يُنتظر غير اختياري، ولاشيء حيث لا يُقبل (القسم 14.5)."""
        if val_type == "none" and target is not None and not is_optional(target):
            source = type_to_source(target)
            return (f"nil is never of the type '{type_to_arabic(target)}': write the optional type '{source}?'"
                    if source else "nil is for an optional type only (T?).")
        if is_optional(val_type):
            return ("the value may be nil: check it first with  if x != nil:  (inside the block it has its own type), "
                    "or give a fallback  x iferr value")
        return None

    def check_assignable(self, target, val_type, node, message, hint=None, holder=None):
        if is_assignable(target, val_type):
            return
        if hint is None:
            hint = self.optional_hint(val_type, target)
        if hint is None and target == "none" and is_pointer(val_type):
            hint = self.none_typed_hint(holder, val_type)
        if hint is None:
            hint = self.struct_mismatch_hint(target, val_type) or self.pointer_mismatch_hint(target, val_type)
        if hint is None:
            if target == "int" and val_type == "float":
                hint = "there is no automatic conversion from a fraction to an integer."
            elif target == "none":
                hint = "this variable was made with the value nil; start it with a value of its real type."
            elif is_numeric(target) and val_type == "str":
                hint = "strings are not turned into numbers on their own."
        self.raise_error(message, node, hint=hint)

    # ------------------------------------------------------------- القيم الأولية

    def visit_NumberNode(self, node):
        if node.value > 9223372036854775807:
            self.raise_error(
                "the number is too large", node,
                hint="the largest supported integer is 9223372036854775807 (64 bits).",
                length=len(str(node.value)),
            )
        return "int"

    def visit_FloatNode(self, node):
        return "float"

    def visit_StringNode(self, node):
        return "str"

    def visit_CharNode(self, node):
        return "char"

    def visit_BoolNode(self, node):
        return "bool"

    def visit_NoneNode(self, node):
        return "none"

    def visit_VarNode(self, node):
        key = getattr(node, "module_key", None)
        if key is not None:             # وحدة.ثابت (حلّه محمِّل الوحدات إلى ثابت علني في تلك الوحدة)
            symbol = self.module_constant(key, node.name, node)
            if symbol is None:
                self.raise_error(f"the constant '{node.name}' is not defined in its module", node, length=len(node.name))
            return symbol.type
        if node.name in ALLOCATOR_CONSTANTS and self.current_scope.lookup(node.name) is None \
                and self.imported_constant(node.name, node) is None:
            # النظام والافتراضي: مخصصان مدمجان (اسم يعرّفه البرنامج يحجبهما)
            node.sem_allocator_const = node.name
            if node.name == "default":
                self.no_default_error("'default' is named", node, hint="pass an explicit allocator (a parameter, or system, or an arena).",
                                      length=len(node.name))
            return "allocator"
        if (self.current_scope.lookup(node.name) is None and self.current_scope.contains_function(node.name)
                and self.imported_constant(node.name, node) is None):
            return self.function_value(node)
        symbol = self.lookup_variable(node.name, node)
        if symbol.type == ("opt", "error"):
            self.error_read(node.name)          # 0.19.0: قراءة الخطأ تُغلق تعليقه
        if is_optional(symbol.type):
            narrowed = self.narrowed_type(node.name)
            if narrowed is not None:
                node.sem_unwrap = True          # المولّد يأخذ القيمة الداخلية (القسم 14.1)
                return narrowed
        return symbol.type

    def visit_DefaultAllocatorNode(self, node):
        return "allocator"

    # ---------------------------------------------------------------- بلا_افتراضي
    def no_default(self):
        """هل الوحدة الجارية في وضع بلا_افتراضي؟"""
        key = self.module.key if self.module is not None else None
        if key in self.no_default_keys:
            return True
        return self.no_default_flag and not (self.module is not None and self.module.is_std)

    def no_default_error(self, what, node, hint, length=None):
        if self.no_default():
            self.raise_error(f"{what}: the unit is in no_default mode (nothing allocates from the default allocator)", node,
                             hint=hint, length=length)

    @staticmethod
    def constant_text(node):
        """هل الدمج كله نصوص حرفية (يُطوى وقت الترجمة، القرار 2)؟"""
        if isinstance(node, StringNode):
            return True
        return (isinstance(node, BinaryOpNode) and node.op == "+"
                and SemanticAnalyzer.constant_text(node.left) and SemanticAnalyzer.constant_text(node.right))

    def visit_NoDefaultNode(self, node):
        if id(node) not in self.no_default_headers:
            self.raise_error("'no_default' is a header written at the top of the file before any statement", node,
                             hint="move it to the first line of the file (after the comments).", length=len("no_default"))
        return None

    def mark_built_in_allocator(self, node):
        """القيمة الحرفية وما فيها من حرفيّات تُبنى في مخصص قائمة_من أو نسخ مباشرة: تُقبل في وضع بلا_افتراضي."""
        if isinstance(node, (ListNode, DictNode)):
            node.sem_in_allocator = True
            for child in (node.elements if isinstance(node, ListNode) else list(node.keys) + list(node.values)):
                self.mark_built_in_allocator(child)

    def check_literal_allocation(self, node, literal_type):
        if (isinstance(literal_type, tuple) and literal_type[0] in ("list", "dict")
                and not getattr(node, "sem_in_allocator", False)):
            form = "list_of([...], a)" if literal_type[0] == "list" else "copy({...}, a)"
            self.no_default_error("a literal value that allocates from the default allocator", node,
                                  hint=f"write it as {form} with an explicit allocator, so it is built there directly.")
        return literal_type

    def type_has_managed(self, t, _seen=None):
        """هل في قيمة من هذا النوع نص أو قائمة أو قاموس (مباشرة أو في حقل هيكل أو عنصر مصفوفة)؟"""
        if t == "str" or (isinstance(t, tuple) and t and t[0] in ("list", "dict")):
            return True
        if isinstance(t, tuple) and t and t[0] == "array":
            return self.type_has_managed(t[1], _seen)
        if isinstance(t, tuple) and t and t[0] == "struct":
            _seen = set() if _seen is None else _seen
            if t[1] in _seen:
                return False
            _seen.add(t[1])
            try:
                fields = self.current_scope.get_struct(t[1])["fields"]
            except Exception:
                return False
            return any(self.type_has_managed(f["type"], _seen) for f in fields)
        return False

    def check_explicit_allocator(self, node, pointee, verb):
        """
        جديد(قيمة, م) و حرر(ص, م) بمخصص صريح: كانت الخانة لا تحمل قيمة مُدارة (العدّ لا يعرف المخصص). لا عدّ منذ
        الخطوة 4 من الترحيل: القيد ساقط (القرار المؤقت 15، معتمد).
        """
        if True or len(node.args) < 2 or is_default_allocator(node.args[1]):
            return
        if pointee != UNKNOWN and self.type_has_managed(pointee):
            self.raise_error(
                f"no {verb} with an explicit allocator for a slot of type '{type_to_arabic(pointee)}': it holds a managed value (a str, a list or a map)", node.args[1],
                hint="managed values allocate from the default allocator until their move to allocators is complete (0.7.0). Leave the allocator argument out.",
            )

    # ------------------------------------------------------------------ العمليات

    def numeric_peer(self, node, left_type, right_type, op):
        """
        نوع طرفي عملية عددية (design-numerics القسم 4.2): الحرفية تتكيف مع الطرف الآخر، ثم التوسيع الآمن بين النظيرين؛
        وما لا يسعه نوع واحد خطأ ترجمة (E0458). يرجع (اليسار، اليمين، المشترك).
        """
        if left_type != right_type:
            if self.literal_fits(node.right, left_type) and self.adapt_literal(node.right, left_type):
                right_type = left_type
            elif self.literal_fits(node.left, right_type) and self.adapt_literal(node.left, right_type):
                left_type = right_type
        common = peer_type(left_type, right_type)
        if common is None:
            hint = ("convert one of them explicitly: " + (f"{type_to_arabic(right_type)}(...) or {type_to_arabic(left_type)}(...)"))
            self.raise_error(f"'{op}' between '{type_to_arabic(left_type)}' and '{type_to_arabic(right_type)}': no type holds them both",
                             node, hint=hint, length=len(op))
        return left_type, right_type, common

    def visit_BinaryOpNode(self, node):
        left_type = self.analyze_value(node.left)
        right_type = self.analyze_value(node.right)
        op = node.op
        oplen = len(op)
        if op not in ("and", "or") and is_numeric(left_type) and is_numeric(right_type):
            left_type, right_type, common = self.numeric_peer(node, left_type, right_type, op)
            node.sem_numeric = common           # المولّد يحوّل الطرفين إليه

        if op in ("and", "or"):
            if UNKNOWN in (left_type, right_type):
                return "bool"
            if left_type != "bool" or right_type != "bool":
                bad = left_type if left_type != "bool" else right_type
                self.raise_error(
                    f"the logical operator '{op}' needs boolean values but the type '{type_to_arabic(bad)}' was found",
                    node,
                    hint="use a comparison that gives true/false, like:  x > 0   or   x != 0",
                    length=oplen,
                )
            return "bool"

        if op in ("&", "|", "^", "<<", ">>"):
            if UNKNOWN in (left_type, right_type):
                return "int"
            if not is_integer(left_type) or not is_integer(right_type):
                bad = left_type if not is_integer(left_type) else right_type
                logical = {"&": "and", "|": "or"}.get(op)
                self.raise_error(
                    f"the bitwise operation '{op}' is only for integers but the type '{type_to_arabic(bad)}' was found", node,
                    hint=(f"for the logical operation use '{logical}'." if logical and "bool" in (left_type, right_type)
                          else "the bitwise operations are on integers (in two's complement)."),
                    length=oplen,
                )
            if op in ("<<", ">>"):
                node.sem_numeric = left_type        # الإزاحة بعرض اليسار، ومقدارها أي صحيح
                return left_type
            return node.sem_numeric

        if op in (">", "<", ">=", "<=", "==", "!="):
            if UNKNOWN in (left_type, right_type):
                return "bool"
            if is_pointer(left_type) or is_pointer(right_type):
                if op not in ("==", "!="):
                    self.raise_error(
                        "pointers are only compared with '==' and '!='", node,
                        hint="to compare what they point at write deref(a) and deref(b).", length=oplen,
                    )
                if "none" not in (left_type, right_type) and left_type != right_type:
                    both = is_pointer(left_type) and is_pointer(right_type)
                    self.raise_error(
                        f"cannot compare '{type_to_arabic(left_type)}' with '{type_to_arabic(right_type)}'"
                        + (": two different kinds of pointer" if both else ""),
                        node, hint=None if both else "a pointer is compared with a pointer of its type, or with nil. "
                        "To compare what it points at write deref(pointer).", length=oplen,
                    )
                return "bool"           # مقارنة بالهوية: هل هما الخانة نفسها؟
            if op in ("==", "!="):
                if left_type == "none" or right_type == "none":
                    other, side = (right_type, node.right) if left_type == "none" else (left_type, node.left)
                    if getattr(side, "sem_unwrap", False):
                        # متغير مضيَّق يُقارن بلاشيء: المقارنة على قيمته الاختيارية نفسها
                        side.sem_unwrap = False
                        other = self.current_scope.lookup(side.name).type
                        side.sem_type = other           # المولّد يقرأ القيمة الاختيارية نفسها
                    if other not in ("none", "rawptr") and not is_optional(other) and not nullable_pointer(other) \
                            and not is_slice(other):        # شريحة بلا بيانات (حُرّرت) تساوي لاشيء، كالمؤشرات
                        self.raise_error(
                            f"'{self.describe_operand(side)}' of type '{type_to_arabic(other)}' is never nil", node,
                            hint="nil is only for an optional type (str?, i64?...) and for pointers. And a name freed with free is not used after it.",
                            length=oplen,
                        )
                    return "bool"
                # نوع المبرمج يحقق 'Equatable' (0.17.0): '==' دالته المكتوبة أو المشتقة حقلاً حقلاً
                if self.trait_operator(node, op, left_type, right_type):
                    return "bool"
                # اتحاد موسوم بلا 'Equatable': كان يُقبل ويرجع خطاء دائماً (عطب 0.17.x). خطأ بتلميح.
                for side_type in (left_type, right_type):
                    if is_enum(side_type) and lang_types.is_tagged_union(side_type[1]):
                        self.raise_error(
                            f"'{op}' between two values of the tagged union '{type_to_arabic(side_type)}' needs 'impl Equatable'", node,
                            hint=f"declare  enum {side_type[1]} impl Equatable:  so '==' is derived by the tag and then the payload; or unpack both values with 'match' and compare their payloads.",
                            length=oplen,
                        )
                if is_optional(left_type) and is_optional(right_type):
                    # لا يولّد المولّد مقارنة لاثنتين اختياريتين: كان E0289 يصل المستخدم من مرحلة التوليد
                    self.raise_error(
                        f"'{op}' between two optional values ('{type_to_arabic(left_type)}') is not supported", node,
                        hint="check for 'nil' first (if x != nil) so the type is narrowed inside the block, or compare after a fallback: (x iferr 0) == (y iferr 0).",
                        length=oplen,
                    )
                if is_aggregate_like(left_type) or is_aggregate_like(right_type):
                    self.raise_error(
                        "comparing lists, arrays, maps and structs directly is not supported",
                        node,
                        hint="compare the items one by one (like a[0] == b[0]), or declare 'impl Equatable' in the struct's definition so '==' is derived.",
                        length=oplen,
                    )
                if is_numeric(left_type) and is_numeric(right_type):
                    return "bool"
                if left_type != right_type:
                    self.raise_error(
                        f"cannot compare the different types '{type_to_arabic(left_type)}' and '{type_to_arabic(right_type)}'",
                        node, length=oplen,
                        hint=self.optional_hint(left_type if is_optional(left_type) else right_type),
                    )
                return "bool"
            # مقارنات الترتيب
            if is_numeric(left_type) and is_numeric(right_type):
                return "bool"
            if left_type == "char" and right_type == "char":
                return "bool"
            if left_type == "str" and right_type == "str":
                return "bool"           # بترتيب نقاط الترميز (لا ترتيباً معجمياً عربياً)
            # نوع المبرمج يحقق 'Comparable' (0.17.0): '<' دالته، و'>' و'<=' و'>=' تُشتق منها
            if self.trait_operator(node, op, left_type, right_type):
                return "bool"
            if left_type != right_type:
                self.raise_error(
                    f"cannot compare the different types '{type_to_arabic(left_type)}' and '{type_to_arabic(right_type)}'",
                    node, length=oplen,
                )
            self.raise_error(
                f"the comparison '{op}' is not supported for the type '{type_to_arabic(left_type)}'",
                node, length=oplen,
                hint=f"declare 'impl Comparable' in the type's definition and define  func <(a {type_to_source(left_type) or ''}, b {type_to_source(left_type) or ''}) bool",
            )

        # العمليات الحسابية
        if UNKNOWN in (left_type, right_type):
            return UNKNOWN
        if op == "+" and "str" in (left_type, right_type):
            # '+' على نصين يدمجهما في نص جديد. لا تحويل ضمنياً: نص مع أي نوع آخر خطأ، والتحويل صريح.
            if left_type == right_type:
                if not self.constant_text(node):
                    self.no_default_error("'+' on two non-constant strings allocates from the default allocator", node,
                                          hint="join them with an explicit allocator: concat(a, b, alloc); two constants are folded.",
                                          length=1)
                return "str"
            other = right_type if left_type == "str" else left_type
            if other in ("int", "float", "bool", "char"):
                hint = ("convert the value explicitly so both sides are strings: \"the number \" + str(5)   "
                        "or separate the values with a comma inside print: print(\"the number \", 5)")
            else:
                hint = ("'+' joins a str with a str only. Inside print separate the values with a comma: print(\"the value \", x)   "
                        "or join an item or a field of it after converting it: \"...\" + str(a[0])")
            self.raise_error(
                f"cannot add '{type_to_arabic(left_type)}' and '{type_to_arabic(right_type)}' with '+': the two types differ and there is no automatic conversion",
                node, hint=hint, length=oplen,
            )
        if not is_numeric(left_type) or not is_numeric(right_type):
            hint = None
            if is_pointer(left_type) or is_pointer(right_type):
                hint = "no arithmetic on pointers. Did you mean deref(pointer)?"
            elif "bool" in (left_type, right_type):
                hint = "boolean values do not take part in arithmetic."
            self.raise_error(
                f"the operation '{op}' is not supported for the types '{type_to_arabic(left_type)}' and '{type_to_arabic(right_type)}'",
                node, hint=hint, length=oplen,
            )

        if (op in ("/", "%") and is_integer(left_type) and is_integer(right_type)
                and isinstance(node.right, NumberNode) and node.right.value == 0):
            self.raise_error(
                "division by zero",
                node, hint="the divisor here is always zero.", length=oplen,
            )

        return node.sem_numeric

    def visit_UnaryOpNode(self, node):
        expr_type = self.analyze_value(node.expr)
        if expr_type == UNKNOWN:
            return {"-": UNKNOWN, "~": "int"}.get(node.op, "bool")
        if node.op == "~":
            if not is_integer(expr_type):
                self.raise_error(
                    f"the bitwise not '~' is only for integers but the type '{type_to_arabic(expr_type)}' was found", node,
                    hint="for a logical not use '!'." if expr_type == "bool" else None,
                )
            return expr_type
        if node.op == "!":
            if expr_type != "bool":
                self.raise_error(
                    f"the not operator '!' needs a boolean value but the type '{type_to_arabic(expr_type)}' was found",
                    node, hint="for example: !(x > 5)",
                )
            return "bool"
        elif node.op == "-":
            if not is_numeric(expr_type):
                self.raise_error(
                    f"the minus operator '-' only applies to numbers but the type '{type_to_arabic(expr_type)}' was found",
                    node,
                )
            if lang_types.NUMERIC_INFO[expr_type][1] is False:
                self.raise_error(f"'-' on '{type_to_arabic(expr_type)}': an unsigned type has no negative", node,
                                 hint="convert it to a signed type first: i64(x)")
            return expr_type
        return expr_type

    # -------------------------------------------------------------- الحاويات

    def optional_elements(self, elem_types, elements, spec, kind_desc):
        """عناصر حرفية حيث يُنتظر ن؟: كل عنصر من ن أو لاشيء أو ن؟، والنوع هو المتوقع (القسم 14.1)."""
        for t, element in zip(elem_types, elements):
            self.check_assignable(spec, t, element,
                                  f"item {kind_desc} is of type '{type_to_arabic(t)}' and '{type_to_arabic(spec)}' was expected")
        return spec

    def _unify_element_types(self, elem_types, node, kind_desc, hint_mix=True):
        known = [t for t in elem_types if t != UNKNOWN]
        if not known:
            return UNKNOWN
        pointer = next((t for t in known if is_pointer(t)), None)
        if pointer is not None:
            known = [pointer if t == "none" else t for t in known]      # لاشيء بين مؤشرات: مؤشر فارغ
        first_t = known[0]
        for t in known[1:]:
            if t != first_t:
                hint = None
                if hint_mix and {first_t, t} == {"int", "float"}:
                    hint = "write the integers as fractions (like 1.0) so the types match."
                self.raise_error(
                    f"every item of {kind_desc} must be of the same type (expected '{type_to_arabic(first_t)}' and found '{type_to_arabic(t)}')",
                    node, hint=hint,
                )
        return first_t

    def visit_ArrayNode(self, node):
        if not node.elements:
            self.raise_error("an array needs at least one item", node)
        elem_types = [self.analyze_value(e) for e in node.elements]
        first_t = self._unify_element_types(elem_types, node, "the array")

        if node.capacity is not None:
            cap_type = self.analyze_value(node.capacity)
            if cap_type not in ("int", UNKNOWN):
                self.raise_error(
                    f"an array's size must be an integer but '{type_to_arabic(cap_type)}' was found",
                    node.capacity,
                )
            if isinstance(node.capacity, NumberNode) and node.capacity.value != len(node.elements):
                self.warn(
                    f"the declared size ({node.capacity.value}) differs from how many items there are ({len(node.elements)})",
                    node.capacity,
                    hint=f"the array's size will actually be {len(node.elements)}.",
                )

        arr_type = ("array", first_t, len(node.elements))
        return arr_type

    def visit_ListNode(self, node):
        return self.check_literal_allocation(node, self.list_literal(node))

    def visit_DictNode(self, node):
        return self.check_literal_allocation(node, self.dict_literal(node))

    # ----------------------------------------------------------- الإسناد

    def visit_ConstAssignNode(self, node):
        declared, type_error = None, None
        if node.expected_type:
            declared, type_error = self.try_resolve_declared(node.expected_type, node)
        if type_error and self.is_empty_literal(node.value_expr):
            raise type_error            # لا تحذير «بلا نوع عناصر» فوق خطأ في النوع المكتوب نفسه
        val_type = self.analyze_expected(node.value_expr, declared)

        if self.current_scope.contains_locally(node.var_name):
            self.raise_error(
                f"the variable or constant '{node.var_name}' is already defined in this scope", node,
                hint="pick another name for the constant.", length=len(node.var_name),
                column=node.column + len("const") + 1,
            )

        if type_error:
            raise type_error
        if node.expected_type:
            var_type = self.apply_declared(declared, val_type, node.value_expr, what="the assigned value")
        else:
            var_type = val_type

        self.current_scope.define(node.var_name, Symbol(node.var_name, var_type, is_const=True))

    def visit_AssignNode(self, node):
        if self.deferred_mention(node.var_name):
            self.warn(
                f"a new assignment to '{node.var_name}' after it was named in 'closure': the closure will work on the new value, not the old one",
                node, hint="a closure is evaluated when the block is left, with the variables' values at that moment. Put the new value in another variable.",
                length=len(node.var_name),
            )
        declared, type_error = None, None
        if node.expected_type:
            declared, type_error = self.try_resolve_declared(node.expected_type, node)
        # النوع المتوقع للقيمة: المصرّح به، أو نوع المتغير إن كان معرّفاً (دون رفع خطأ هنا)
        try:
            existing = self.assignment_symbol(node.var_name, node)
        except CompilerError:
            existing = None
        expected = declared if declared is not None else (existing.type if existing else None)
        if type_error and self.is_empty_literal(node.value_expr):
            raise type_error            # لا تحذير «بلا نوع عناصر» فوق خطأ في النوع المكتوب نفسه
        saved_allow = getattr(self, "allow_fallible_value", False)
        self.allow_fallible_value = True
        try:
            val_type = self.analyze_expected(node.value_expr, expected)
        finally:
            self.allow_fallible_value = saved_allow
        if is_fallible(val_type):
            if val_type[1] != "void":
                self.fallible_misuse(node.value_expr, val_type)
            # 0.19.0: err = g() حيث g ترجع error? وحده — المتغير خطأٌ اختياري
            part = ErrorPartNode(node.value_expr, line=node.value_expr.line, column=node.value_expr.column)
            part.sem_type = ("opt", "error")
            node.value_expr = part
            val_type = ("opt", "error")
            self.error_pending(node.var_name, node.line, node.column)
        symbol = self.assignment_symbol(node.var_name, node)
        name_len = len(node.var_name)
        if type_error:
            raise type_error

        if symbol:
            if symbol.is_const:
                self.raise_error(
                    f"the value of the constant '{node.var_name}' cannot be changed", node,
                    hint="constants do not change after they are defined; use an ordinary variable if you want to change the value.",
                    length=name_len,
                )
            if node.expected_type:
                same = (declared == symbol.type if is_optional(declared) or is_optional(symbol.type)
                        else self.matches_kind(declared, symbol.type) if isinstance(declared, tuple)
                        else declared == symbol.type or symbol.type == UNKNOWN)
                if not same:
                    self.raise_error(
                        f"the variable '{node.var_name}' was defined earlier with the type '{type_to_arabic(symbol.type)}' and cannot be defined again with the type '{node.expected_type}'",
                        node, length=name_len,
                    )
            if symbol.type == UNKNOWN:
                symbol.type = val_type
                return None
            if val_type == UNKNOWN:
                return None
            self.check_assignable(
                symbol.type, val_type, node,
                f"cannot assign a value of type '{type_to_arabic(val_type)}' to the variable '{node.var_name}' of type '{type_to_arabic(symbol.type)}'",
            )
            self.after_assignment(node.var_name, symbol.type, val_type)
        else:
            if node.expected_type:
                var_type = self.apply_declared(declared, val_type, node.value_expr)
            else:
                var_type = val_type
                if val_type == "none":
                    self.raise_error(
                        f"'{node.var_name}' starts with the value nil and no type", node,
                        hint=f"write its optional type: {node.var_name} str? = nil (or i64?, list[str]?...)",
                        length=len(node.var_name),
                    )
            self.warn_shadowed_global(node)
            self.warn_type_name(node.var_name, node, "the variable")
            symbol = Symbol(node.var_name, var_type)
            symbol.def_line = node.line
            symbol.def_node = node
            self.current_scope.define(node.var_name, symbol)
        return None

    def warn_shadowed_global(self, node):
        """
        إسناد داخل دالة إلى اسم يطابق متغيراً من أعلى الملف، بلا «عام» وبلا تصريح نوع: يُنشئ متغيراً محلياً
        بصمت. يُحذَّر منه حين يكون المتغير العام معرَّفاً في الملف قبل الدالة (فصاحب الدالة رآه على الأرجح)؛
        اسم عام يأتي تعريفه بعد الدالة مصادفة أسماء في الغالب. التحذير استشاري: لا يصير خطأ مع --strict.
        """
        if self.current_func is None or node.expected_type:
            return
        entry = self.main_scope.symbols.get(node.var_name)
        if entry is None or entry["symbol"].is_const:
            return
        defined_at = getattr(entry["symbol"], "def_line", None)
        if defined_at is None or defined_at >= self.current_func["node"].line:
            return
        name = node.var_name
        self.warn_advisory(
            f"this assignment creates a local variable that shadows the global '{name}'", node,
            hint=f"if you meant to change the global, add \"global {name}\" at the start of the function; and if you meant a local variable, give it another name.",
            length=len(name),
        )

    # ------------------------------------------------------------- الفهرسة

    def container_type_of(self, var_name, node):
        if isinstance(var_name, str):
            col = max(1, getattr(node, "column", 1) - len(var_name))
            symbol = self.lookup_variable(var_name, node, column=col)
            return symbol.type
        return self.analyze_value(var_name)

    @staticmethod
    def _const_int_value(expr):
        if isinstance(expr, NumberNode):
            return expr.value
        if isinstance(expr, UnaryOpNode) and expr.op == "-" and isinstance(expr.expr, NumberNode):
            return -expr.expr.value
        return None

    def _check_array_bounds(self, container_type, index_expr):
        if isinstance(container_type, tuple) and container_type[0] == "array":
            v = self._const_int_value(index_expr)
            if v is not None and not (0 <= v < container_type[2]):
                self.raise_error(
                    f"the index {v} is outside the array's bounds (the size is {container_type[2]})",
                    index_expr,
                    hint=f"the valid indexes are 0 to {container_type[2] - 1}.",
                )

    def _index_container_error(self, container_type, node):
        hint = None
        if container_type == "str":
            hint = "strings are not changed in place; build a new one with replace() or with cut() and '+'."
        elif is_pointer(container_type):
            self.raise_error(
                "a pointer cannot be indexed", node, hint="indexing does not dereference a pointer on its own; write deref(pointer)[index].",
            )
        self.raise_error(
            f"the type '{type_to_arabic(container_type)}' does not support indexing", node,
            hint=hint or "indexing is available for arrays, lists and maps only.",
        )

    def visit_IndexNode(self, node):
        container_type = self.container_type_of(node.var_name, node)
        idx_type = self.analyze_value(node.index_expr)

        if container_type == UNKNOWN or idx_type == UNKNOWN:
            return UNKNOWN
        if (isinstance(container_type, tuple) and container_type[0] == "dict" and container_type[1] != idx_type
                and self.adapt_literal(node.index_expr, container_type[1])):
            idx_type = container_type[1]            # الحرفية تأخذ نوع المفتاح

        low = self.index_low_level(container_type, idx_type, node)
        if low is not None:
            return low
        if isinstance(container_type, tuple):
            kind = container_type[0]
            if kind in ("array", "list"):
                if not is_integer(idx_type):
                    self.raise_error(
                        f"a list's or an array's index must be an integer but '{type_to_arabic(idx_type)}' was found",
                        node.index_expr,
                    )
                self._check_array_bounds(container_type, node.index_expr)
                return value_type(container_type[1])
            elif kind == "dict":
                key_type, val_type = container_type[1], container_type[2]
                if idx_type != key_type and not widens(idx_type, key_type):
                    self.raise_error(
                        f"the map's key should be of type '{type_to_arabic(key_type)}', not '{type_to_arabic(idx_type)}'",
                        node.index_expr,
                    )
                return val_type

        if container_type == "str":
            if not is_integer(idx_type):
                self.raise_error(
                    f"a string's index must be an integer but '{type_to_arabic(idx_type)}' was found",
                    node.index_expr,
                )
            return "char"

        self._index_container_error(container_type, node)

    def visit_IndexAssignNode(self, node):
        # اسم[حجم] = [عناصر]: إسناد إلى عنصر حاوية معرّفة، أو الصيغة القديمة لتعريف مصفوفة
        array_form = getattr(node, "array_form", None)
        if array_form is not None:
            existing = self.current_scope.lookup(node.var_name)
            # الشجرة المنوَّعة: قرار الصيغة (تعريف مصفوفة أم إسناد إلى عنصر) يُعلَّق للمولّد
            node.sem_array_form = index_assign_is_array_form(existing.type if existing else None)
            if node.sem_array_form:
                count = len(array_form.value_expr.elements)
                name_at = VarNode(node.var_name, line=node.line,
                                  column=max(1, node.column - len(node.var_name)))
                self.removed_form(
                    "the old form for defining an array was removed", name_at,
                    hint=(f"to assign the whole array again write: {node.var_name} = [...]" if existing else
                          f"write: {node.var_name} array[item_type, {count}] = [...]"),
                    length=len(node.var_name),
                )
                result = self.analyze(array_form)
                self.assigned.add(node.var_name)
                self.annotate_variable(array_form)
                defined = self.current_scope.lookup(node.var_name)
                self.fixes.append({"module": self.module.key if self.module is not None else None, 
                    "line": node.line, "name": node.var_name,
                    "kind": "array_reassign" if existing else "array_decl",
                    "type": type_to_source(defined.type) if defined else None,
                })
                return result

        container_type = self.container_type_of(node.var_name, node)
        idx_type = self.analyze_value(node.index_expr)
        slot_type = None
        if isinstance(container_type, tuple) and container_type:
            if container_type[0] in ("list", "array", "ptr", "slice"):
                slot_type = value_type(container_type[1])       # الحرفية تتكيف مع نوع العنصر
            elif container_type[0] == "dict":
                slot_type = container_type[2]
        val_type = self.analyze_expected(node.value_expr, slot_type)

        if UNKNOWN in (container_type, idx_type, val_type):
            return None

        low = self.index_low_level(container_type, idx_type, node, writing=True)
        if low is not None:
            self.check_assignable(
                low, val_type, node.value_expr,
                f"the value's type '{type_to_arabic(val_type)}' does not match the item type '{type_to_arabic(container_type[1])}'",
            )
            return None
        if isinstance(container_type, tuple):
            kind = container_type[0]
            if kind in ("array", "list"):
                if not is_integer(idx_type):
                    self.raise_error(
                        f"a list's or an array's index must be an integer but '{type_to_arabic(idx_type)}' was found",
                        node.index_expr,
                    )
                self._check_array_bounds(container_type, node.index_expr)
                self.check_assignable(
                    value_type(container_type[1]), val_type, node.value_expr,
                    f"the value's type '{type_to_arabic(val_type)}' does not match the list's item type '{type_to_arabic(container_type[1])}'",
                    holder=("list",),
                )
                return None
            elif kind == "dict":
                key_type, expected_val_type = container_type[1], container_type[2]
                if idx_type != key_type:
                    self.raise_error(
                        f"the map's key type '{type_to_arabic(idx_type)}' does not match the expected '{type_to_arabic(key_type)}'",
                        node.index_expr,
                    )
                self.check_assignable(
                    expected_val_type, val_type, node.value_expr,
                    f"the value's type '{type_to_arabic(val_type)}' does not match the map's value type '{type_to_arabic(expected_val_type)}'",
                    holder=("dict", container_type[1]),
                )
                return None

        self._index_container_error(container_type, node)

    def is_deref_call(self, node):
        """هل العقدة استدعاء محتوى(...) المدمجة (لا دالة للمستخدم بالاسم نفسه)؟"""
        if not isinstance(node, FuncCallNode):
            return False
        builtin = resolve_builtin(node.name, self.current_scope)
        return builtin is not None and builtin.special == "deref"

    def require_deref_target(self, call, op_text):
        if not self.is_deref_call(call):
            for a in call.args:
                self.analyze_value(a)
            self.raise_error(
                f"the left side of '{op_text}' cannot be assigned to: the result of calling '{call.name}' is not a place", call,
                hint="you can assign to a variable, to an item by index a[i], to a struct's field value.field, or to deref(pointer).",
                length=len(call.name),
            )

    def visit_DerefAssignNode(self, node):
        self.require_deref_target(node.target, "=")
        target_type = self.analyze_value(node.target)
        val_type = self.analyze_expected(node.value_expr, target_type if target_type != UNKNOWN else None)
        if UNKNOWN in (target_type, val_type):
            return None
        self.check_assignable(
            target_type, val_type, node.value_expr,
            f"the value's type '{type_to_arabic(val_type)}' does not match the pointee's type '{type_to_arabic(target_type)}'",
        )
        return None

    def pointer_mismatch_hint(self, target, value):
        if is_pointer(target) and is_pointer(value) and target != value:
            return "no conversion between pointer types: every pointer[T] points at a slot of that very type T."
        if is_pointer(target) and not is_pointer(value) and value not in ("none", UNKNOWN) \
                and is_assignable(target[1], value):
            return "a pointer is made with new(value); and writing into its slot is deref(pointer) = value."
        if is_pointer(value) and not is_pointer(target) and is_assignable(target, value[1]):
            return "this value is a pointer; what it points at is read with deref(pointer)."
        return None

    def analyze_new(self, node, expected_pointee=None):
        """جديد(قيمة): نوعها مؤشر[نوع القيمة]، والسياق يكمّله (عدد حيث يُنتظر كسر، [] و لاشيء بنوعها)."""
        if len(node.args) == 1:
            self.no_default_error("'new' with no allocator allocates from the default one", node, hint="new(value, a).",
                                  length=len(node.name))
        val_type = self.analyze_expected(node.args[0], expected_pointee)
        if len(node.args) == 2:
            require_allocator(self, self.analyze_value(node.args[1]), node.args[1], "the second argument to 'new'")
        if val_type == UNKNOWN:
            return UNKNOWN
        if val_type == "void":
            self.raise_error("cannot make a pointer to 'void'", node.args[0],
                             hint="the function called returns no value.")
        pointee = val_type
        if expected_pointee is not None and expected_pointee != UNKNOWN and is_assignable(expected_pointee, val_type):
            pointee = expected_pointee
        if pointee == "none":
            self.raise_error(
                "cannot make a pointer to 'nil' without a type", node.args[0],
                hint="declare the pointer's type so the slot's type is known, like:  p pointer[pointer[i64]] = new(nil)   or   p pointer[str] = new(nil)",
            )
        self.check_explicit_allocator(node, pointee, "an allocation")
        return ("ptr", pointee)

    def is_new_call(self, node):
        if not (isinstance(node, FuncCallNode) and len(node.args) in (1, 2)
                and all(name is None for name in node.arg_names)):
            return False
        builtin = resolve_builtin(node.name, self.current_scope)
        return builtin is not None and builtin.special == "new"

    def visit_AugAssignNode(self, node):
        target = node.target
        op_text = node.op + "="
        if isinstance(target, VarNode):
            if self.is_undeclared_global(target.name):
                raise self.global_write_error(target.name, target)
            symbol = self.lookup_variable(target.name, target)
            if symbol.is_const:
                self.raise_error(
                    f"the value of the constant '{target.name}' cannot be changed", target,
                    hint="constants do not change after they are defined; use an ordinary variable if you want to change the value.",
                    length=len(target.name),
                )
            target_type = symbol.type
        else:
            if isinstance(target, FuncCallNode):
                self.require_deref_target(target, op_text)
            target_type = self.analyze_value(target)
        val_type = self.analyze_value(node.value_expr)

        if UNKNOWN in (target_type, val_type):
            return None
        if node.op == "+" and "str" in (target_type, val_type):
            # نص += نص: اختصار لـ س = س + ذيل. نص مع نوع آخر خطأ كما في '+'، بلا تحويل ضمني.
            if target_type == val_type:
                self.no_default_error("'+=' on a str allocates from the default allocator", node,
                                      hint="build the string with an explicit allocator: x = concat(x, tail, a).", length=2)
                return None
            if target_type == "str" and val_type in ("int", "float", "bool", "char"):
                hint = "convert the value explicitly so both sides are strings: x += str(5)"
            elif target_type == "str":
                hint = "'+=' appends a str to a str only; append an item or a field of it after converting it: x += str(a[0])"
            else:
                hint = "the place is not a str, so a str is not appended to it. To join them into a new str: s = str(x) + \"...\""
            self.raise_error(
                f"cannot add '{type_to_arabic(target_type)}' and '{type_to_arabic(val_type)}' with '+=': the two types differ and there is no automatic conversion",
                node, hint=hint, length=len(op_text),
            )
        if not is_numeric(target_type) or not is_numeric(val_type):
            hint = None
            if is_pointer(target_type) or is_pointer(val_type):
                hint = "no arithmetic on pointers. Did you mean deref(pointer)?"
            elif "bool" in (target_type, val_type):
                hint = "boolean values do not take part in arithmetic."
            elif node.op != "+" and target_type == "str":
                hint = "this operation is for numbers only."
            self.raise_error(
                f"the operation '{op_text}' is not supported for the types '{type_to_arabic(target_type)}' and '{type_to_arabic(val_type)}'",
                node, hint=hint, length=len(op_text),
            )
        if target_type == "int" and val_type == "float":
            self.raise_error(
                f"the result of '{op_text}' here is of type '{type_to_arabic(val_type)}' and cannot be stored in a place of type '{type_to_arabic(target_type)}'",
                node, hint="no automatic conversion from a fraction to an integer: round with math.trunc, floor, ceil or round.",
                length=len(op_text),
            )
        if (node.op in ("/", "%") and target_type == "int" and val_type == "int"
                and self._const_int_value(node.value_expr) == 0):
            self.raise_error(
                "division by zero", node,
                hint="the divisor here is always zero.", length=len(op_text),
            )
        return None

    # ------------------------------------------------------------ التحكم

    def check_condition(self, expr, what):
        """يفحص شرطاً (يجب أن يكون منطقياً) ويسجل الخطأ دون إيقاف فحص الجسم."""
        try:
            t = self.analyze_value(expr)
            if t not in ("bool", UNKNOWN):
                self.raise_error(
                    f"{what} must be a boolean value (true/false) but it is of type '{type_to_arabic(t)}'",
                    expr,
                    hint="use a comparison like:  x != 0   or   x > 5",
                )
        except CompilerError as e:
            self.errors.append(e)

    def visit_IfNode(self, node):
        self.check_condition(node.condition, "the condition of 'if'")
        branches = [node.body] + ([node.else_body] if node.else_body else [])
        narrowings = [self.narrowing_facts(node.condition, True), self.narrowing_facts(node.condition, False)]
        self.analyze_branches(branches, may_skip=not node.else_body, narrowings=narrowings)
        return None

    # ------------------------------------------------------ الطبقة المنخفضة: المنطقة الخطرة

    def in_std_module(self):
        return self.module is not None and self.module.is_std

    def unsafe_error(self, message, node, code, hint=None, length=None):
        """خطأ من أخطاء المنطقة الخطرة: يحمل معرّفاً ثابتاً (الحقل unsafe في --check --json)."""
        error = self.make_error(message, node, hint, length)
        error.unsafe = code
        return error

    def require_unsafe(self, what, node, length=None):
        if self.unsafe_depth == 0:
            raise self.unsafe_error(
                f"{what} is only written inside a 'danger' region", node, "unsafe-required",
                hint="put it in a  danger:  block, or in a function defined with  danger func ...", length=length,
            )

    def forbid_when_no_unsafe(self, what, node, length=None):
        if not self.allow_unsafe and not self.in_std_module():
            raise self.unsafe_error(
                f"{what} is refused by the --no-unsafe option", node, "unsafe-disabled",
                hint="this run does not allow manual memory; use lists, maps and the standard modules.", length=length,
            )

    def note_unsafe_site(self, kind, node):
        if not self.in_std_module():
            self.unsafe_sites[kind].add((self.file_label(), getattr(node, "line", 0), getattr(node, "column", 0)))

    def require_raw_element(self, t, node, what, column=None):
        """
        كانت القيم المُدارة ممنوعة في الذاكرة الخام ما دام العدّ قائماً (docs/low-level.md، القسم 4). منذ الخطوة 4
        من ترحيل 0.7.0 لا عدّ: النص والقائمة والقاموس مقابض تُخزَّن في الكتلة كأي بيانات، والملكية على كاتبها
        (القرار المؤقت 15 في docs/manual-memory.md، معتمد). الفحص يبقى نقطة واحدة إن عاد قيد، وهو معطَّل (لا يظهر تلميحه).
        """
        if False and t != UNKNOWN and self.type_has_managed(t):
            error = self.make_error(
                f"{what} cannot be of type '{type_to_arabic(t)}': it holds a managed value (a str, a list or a map)", node,
                hint="raw memory does not know what is in it: a str, a list or a map inside it is not freed with it and --debug-mem does not see it. Store integers, fractions and structs of those in it; and for strings and containers use a list, or a new(...) slot for every value.", column=column,
            )
            error.unsafe = "unsafe-managed"
            raise error

    def type_argument(self, arg, call):
        """وسيط هو نوع مكتوب (احجز(عدد, 10)، حوّل(م, مؤشر[بايت])): يُحل نوعاً، ولا يُحلَّل تعبيراً."""
        def written(node):
            if isinstance(node, TypeArgNode):
                return node.texpr
            if isinstance(node, VarNode):
                return TypeExpr(node.name, (), line=node.line, column=node.column)
            if isinstance(node, IndexNode) and isinstance(node.var_name, str):
                return TypeExpr(node.var_name, (written(node.index_expr),), line=node.line,
                                column=max(1, node.column - len(node.var_name)))
            self.raise_error(
                "the argument here is a written type (i64, byte, a struct's name, pointer[...], slice[...]), not a value", node,
                hint=f"the form is: {BUILTINS[call.name].usage}",
            )
        texpr = written(arg)
        self.element_context += 1
        try:
            resolved = self.resolve_declared(texpr, arg, column=texpr.column)
        finally:
            self.element_context -= 1
        if not is_concrete(resolved) or resolved in ("void", "none"):
            self.raise_error(f"the type '{texpr}' is not fully specified or does not fit here", arg, length=len(texpr))
        arg.sem_type_arg = resolved
        return resolved

    def visit_UnsafeBlockNode(self, node):
        self.forbid_when_no_unsafe("a 'danger' region", node, length=3)
        self.note_unsafe_site("block", node)
        self.unsafe_depth += 1
        try:
            return self.analyze_block(node.body)
        finally:
            self.unsafe_depth -= 1

    def visit_UncheckedNode(self, node):
        self.require_unsafe("'unchecked'", node, length=len("unchecked"))
        conversion = (isinstance(node.expr, FuncCallNode) and node.expr.name in SIZED_CONVERSIONS
                      and resolve_builtin(node.expr.name, self.current_scope) is not None)
        if not (isinstance(node.expr, IndexNode) or conversion):
            self.raise_error("'unchecked' comes before an indexing or a conversion to a fixed-size type: unchecked container[index], unchecked i8(x)", node, length=len("unchecked"))
        return self.analyze_value(node.expr)

    def index_low_level(self, container_type, idx_type, node, writing=False):
        """نوع قيمة حاوية[فهرس] لمؤشر (كتلة احجز) أو شريحة؛ None لغيرهما."""
        if not (is_pointer(container_type) or is_slice(container_type)):
            return None
        if is_pointer(container_type):
            self.require_unsafe("indexing a pointer p[i]", node)
            if isinstance(container_type[1], tuple) and container_type[1][0] == "struct" \
                    and container_type[1][1] in self.opaque_structs:
                self.opaque_by_value(container_type[1][1], node)
        if not is_integer(idx_type):
            self.raise_error(
                f"the index must be an integer but '{type_to_arabic(idx_type)}' was found", node.index_expr)
        return value_type(container_type[1])

    def visit_WhileNode(self, node):
        self.forget_assigned_in(node.body)
        self.check_condition(node.condition, "the condition of 'while'")
        old_in_loop = self.in_loop
        self.in_loop = True
        self.loop_depth += 1
        before = set(self.assigned)
        self.push_narrowing(self.narrowing_facts(node.condition, True))
        try:
            self.analyze_block(node.body)
        finally:
            self.pop_narrowing()
            self.loop_depth -= 1
            self.in_loop = old_in_loop
        # الجسم قد لا يُنفَّذ ولا مرة، إلا في «طالما صواب» التي لا يُخرَج منها إلا من داخل الجسم
        always_enters = isinstance(node.condition, BoolNode) and node.condition.value is True
        if not always_enters:
            self.assigned = before
        return None

    def visit_ForInNode(self, node):
        is_range = is_range_call(node.iterable_expr, self.current_scope)
        enum = self.enum_type_name(node.iterable_expr)
        node.sem_enum_iter = enum               # لكل ل في لون: أعضاء التعداد بترتيبها
        try:
            if enum is not None:
                iter_type = UNKNOWN
            elif is_range:
                self.analyze_builtin(node.iterable_expr, in_loop_header=True)
                iter_type = UNKNOWN
            else:
                iter_type = self.analyze_value(node.iterable_expr)
        except CompilerError as e:
            self.errors.append(e)
            iter_type = UNKNOWN

        elem_type = ("enum", enum) if enum is not None else "int" if is_range else UNKNOWN
        if iter_type != UNKNOWN:
            if isinstance(iter_type, tuple) and iter_type[0] in ("array", "list"):
                elem_type = value_type(iter_type[1])        # مصفوفة[طبيعي8, ن]: العنصر يُقرأ عدداً
            elif is_slice(iter_type):
                elem_type = value_type(iter_type[1])
            elif isinstance(iter_type, tuple) and iter_type[0] == "dict":
                elem_type = iter_type[1]
            elif iter_type == "str":
                elem_type = "char"      # حروف النص بالترتيب (نقاط ترميز)
            else:
                hint = ("iteration is available for arrays and lists (their items), maps (their keys), strings (their characters) "
                        "and an enum (its members), and over range(start, end).")
                self.report(
                    f"cannot iterate over the type '{type_to_arabic(iter_type)}'",
                    node.iterable_expr, hint=hint,
                )

        self.check_loop_variable(node, elem_type)

        old_in_loop = self.in_loop
        self.in_loop = True
        self.loop_depth += 1
        self.warn_type_name(node.item_name, node, "the loop variable")
        self.current_scope.define(node.item_name, Symbol(node.item_name, elem_type))
        node.sem_item_type = elem_type          # الشجرة المنوَّعة: نوع متغير الحلقة
        before = set(self.assigned)
        self.assigned.add(node.item_name)
        try:
            self.analyze_block(node.body)
        finally:
            self.loop_depth -= 1
            self.in_loop = old_in_loop
        # الحلقة قد لا تدور ولا مرة: ما أُسند داخلها (ومتغيرها نفسه) غير مضمون بعدها
        self.assigned = before
        return None

    def check_loop_variable(self, node, elem_type):
        """متغير الحلقة لا يتجاوز ثابتاً ولا يغيّر نوع متغير موجود في النطاق نفسه."""
        name = node.item_name
        if not self.current_scope.contains_locally(name):
            return
        existing = self.current_scope.lookup(name)
        column = node.column + len("for") + 1
        if existing.is_const:
            self.report(
                f"the constant '{name}' cannot be used as the loop variable", node,
                hint="constants do not change after they are defined; pick another name for the loop variable.",
                length=len(name), column=column,
            )
        elif UNKNOWN not in (existing.type, elem_type) and existing.type != elem_type:
            self.report(
                f"the loop variable '{name}' was defined earlier with the type '{type_to_arabic(existing.type)}' and cannot take items of type '{type_to_arabic(elem_type)}'", node,
                hint="pick another name for the loop variable.",
                length=len(name), column=column,
            )

    def visit_BreakNode(self, node):
        if self.loop_depth == 0:
            self.raise_error(
                "'stop' cannot be used outside a loop", node,
                hint="it is only used inside a 'while' or a 'for' loop.", length=len("stop"),
            )
        return None

    def visit_ContinueNode(self, node):
        if self.loop_depth == 0:
            self.raise_error(
                "'skip' cannot be used outside a loop", node,
                hint="it is only used inside a 'while' or a 'for' loop.", length=len("skip"),
            )
        return None

    def visit_SwitchNode(self, node):
        try:
            target_type = self.analyze_value(node.expr)
            is_tagged = is_enum(target_type) and lang_types.is_tagged_union(target_type[1])
            if not is_tagged and is_aggregate_like(target_type):
                self.raise_error(
                    f"the type '{type_to_arabic(target_type)}' cannot be used in 'match'",
                    node.expr,
                    hint="'match' works with integers, strings, characters, booleans and tagged unions.",
                )
            if lang_types.is_float_type(target_type):
                self.raise_error(
                    f"the fraction type '{type_to_arabic(target_type)}' cannot be used in 'match'", node.expr,
                    hint="equality of fractions is not dependable; compare with 'if' and a range (like:  if x > 1.4 and x < 1.6). 'match' works with integers, strings, characters and booleans.",
                )
        except CompilerError as e:
            self.errors.append(e)
            target_type = UNKNOWN
            is_tagged = False

        seen_default = False
        seen_patterns = {}
        is_tagged = is_enum(target_type) and lang_types.is_tagged_union(target_type[1])
        enum_name = target_type[1] if is_tagged else None
        members_list = lang_types.ENUMS.get(enum_name, []) if is_tagged else []

        for case in node.cases:
            if case.is_default:
                if seen_default:
                    self.report("the default branch 'case _' is repeated", case, hint="only one default branch is allowed.")
                seen_default = True
            for pattern in case.patterns:
                if isinstance(pattern, TaggedUnionPatternNode):
                    # نمط تعداد موسوم: تحقق من الاسم والعضو وعدد الروابط
                    if target_type == UNKNOWN:
                        continue
                    if not is_tagged:
                        self.report(
                            f"the pattern 'case {pattern.enum_name}.{pattern.member_name}(...)' needs a tagged union but the expression is of type '{type_to_arabic(target_type)}'", pattern)
                        continue
                    if not self.enum_pattern_matches(pattern.enum_name, enum_name):
                        self.report(
                            f"the enum '{pattern.enum_name}' does not match the expression's enum '{enum_name}'", pattern,
                            length=len(pattern.enum_name))
                        continue
                    if pattern.member_name not in members_list:
                        self.report(
                            f"the enum '{enum_name}' has no member named '{pattern.member_name}'", pattern,
                            hint=did_you_mean(pattern.member_name, members_list),
                            length=len(pattern.member_name))
                        continue
                    idx = members_list.index(pattern.member_name)
                    payload = lang_types.member_payload(enum_name, idx)
                    if len(pattern.bindings) != len(payload):
                        self.report(
                            f"the member '{pattern.member_name}' in the enum '{enum_name}' has {len(payload)} fields but the case gave {len(pattern.bindings)}",
                            pattern, length=len(pattern.member_name))
                        continue
                    # علّم الحالة بالوسم والحقول للمولّد
                    pattern.sem_member_index = idx
                    pattern.sem_payload_types = payload
                    # الروابط المسمّاة تُضاف إلى النطاق في جسم الحالة
                    case.sem_tu_bindings = [
                        (bname, ft) for bname, (_, ft) in zip(pattern.bindings, payload)
                        if bname != "_"
                    ]
                    case.sem_tu_target_name = enum_name
                    case.sem_tu_member_index = idx
                    seen_patterns[("tu", enum_name, pattern.member_name)] = True
                else:
                    try:
                        pt = self.analyze_value(pattern)
                        # 0.19.0: match على error? — الحالات أخطاء، و«لاشيء» النجاح
                        error_case = target_type == ("opt", "error") and pt in ("error", "none")
                        if (target_type != UNKNOWN and pt != UNKNOWN and not error_case
                                and not (is_numeric(target_type) and is_numeric(pt))
                                and pt != target_type):
                            self.raise_error(
                                f"the case's type '{type_to_arabic(pt)}' does not match the expression's type '{type_to_arabic(target_type)}'",
                                pattern,
                            )
                    except CompilerError as e:
                        self.errors.append(e)
                    if isinstance(pattern, (StringNode, NumberNode, CharNode, BoolNode)):
                        pid = (type(pattern).__name__, pattern.value)
                        if pid in seen_patterns:
                            self.warn(
                                f"the value {pattern.value!r} is repeated in 'match'", pattern,
                                hint="only the first matching branch will run.",
                            )
                        seen_patterns[pid] = True

        if is_enum(target_type) and not seen_default:
            if is_tagged:
                # التعداد الموسوم: الاكتمال بالنمط اسم_تعداد.عضو(...)
                covered = set()
                for c in node.cases:
                    for p in c.patterns:
                        if isinstance(p, TaggedUnionPatternNode) and self.enum_pattern_matches(p.enum_name, enum_name):
                            if hasattr(p, "sem_member_index"):
                                covered.add(p.sem_member_index)
                        elif hasattr(p, "sem_enum_value") and p.sem_enum_value is not None:
                            covered.add(p.sem_enum_value[1])
                missing = [m for i, m in enumerate(members_list) if i not in covered]
            else:
                covered = {getattr(p, "sem_enum_value", (None, None))[1] for c in node.cases for p in c.patterns}
                missing = [m for i, m in enumerate(lang_types.ENUMS[target_type[1]]) if i not in covered]
            if missing:
                self.report(
                    f"the 'match' on the enum '{target_type[1]}' does not name: " + ", ".join(missing), node,
                    hint="name every member in a 'case', or add  case _:  for the rest.", length=len("match"))

        restrictions = None
        if target_type == "error":
            restrictions = self.error_switch(node)

        # تحليل أجسام الحالات مع حقن روابط الحمولة في نطاق كل حالة
        if is_tagged:
            self._analyze_tagged_union_branches(node.cases, may_skip=not seen_default,
                                                error_restrictions=restrictions)
        else:
            self.analyze_branches([case.body for case in node.cases], may_skip=not seen_default,
                                  error_restrictions=restrictions)
        return None

    def _analyze_tagged_union_branches(self, cases, may_skip, error_restrictions=None):
        """تحليل أجسام الحالات الموسومة مع إدخال روابط الحمولة في النطاق (نسخة من analyze_branches)."""
        before = set(self.assigned)
        outcomes = [before] if may_skip else []
        narrow_outcomes = []
        if may_skip:
            narrow_outcomes.append(dict(self.narrowing[-1]))
        saved_scope = self.current_scope
        for index, case in enumerate(cases):
            self.assigned = set(before)
            # حقن روابط الحمولة في نطاق جسم الحالة
            tu_bindings = getattr(case, "sem_tu_bindings", [])
            if tu_bindings:
                self.current_scope = SymbolTable(parent=saved_scope)
                for bname, btype in tu_bindings:
                    self.current_scope.define(bname, Symbol(bname, btype))
                    self.assigned.add(bname)
            self.push_narrowing({})
            bindings = dict(self.error_bindings[-1])
            if error_restrictions and index < len(error_restrictions):
                bindings.update(error_restrictions[index])
            self.error_bindings.append(bindings)
            try:
                self.analyze_block(case.body)
            finally:
                self.pop_narrowing()
                self.error_bindings.pop()
                self.current_scope = saved_scope
            if not self.terminates(case.body):
                outcomes.append(self.assigned)
                narrow_outcomes.append(self.last_block_narrowing)
        if outcomes:
            self.assigned = set.intersection(*outcomes)
        if narrow_outcomes:
            common = {k: v for k, v in narrow_outcomes[0].items()
                      if all(o.get(k) == v for o in narrow_outcomes[1:])}
            self.narrowing[-1].update(common)

    # ------------------------------------------------- مجموعات الأخطاء (0.11.0، القسم 2.7)

    def error_source(self, expr):
        """ما قد يفشل به تعبير !ن: ("func", اسم) لدالة ميم، و("names", مجموعة) لمدمجة، و("open",) لما لا يُعرف."""
        if isinstance(expr, FuncCallNode):
            builtin = resolve_builtin(expr.name, self.current_scope)
            if builtin is not None:
                names = getattr(builtin, "error_set", None)
                return ("names", frozenset(names)) if names is not None else ("open",)
            if expr.name in lang_types.ENUMS and not self.current_scope.contains_function(expr.name):
                return ("names", frozenset({"OutOfRange"}))         # لون(ن): العضو برقمه
            info = self.current_scope.get_function(expr.name) if self.current_scope.contains_function(expr.name) \
                else None
            if info is not None and not info.get("extern") and getattr(expr, "sem_indirect", None) is None:
                return ("func", expr.name)
        return ("open",)

    def returned_error_source(self, expr):
        """مصدر قيمة خطأ تُرجَع: خطأ.اسم، أو «خ» من والا (بقيد حالات)، أو خطأ بسياق على أحدهما."""
        if isinstance(expr, ErrorContextNode):
            return self.returned_error_source(expr.expr)
        if isinstance(expr, ErrorValueNode):
            return ("names", frozenset({expr.name})), None
        if isinstance(expr, VarNode) and expr.name in self.error_bindings[-1]:
            return self.error_bindings[-1][expr.name][:2]
        if isinstance(expr, FuncCallNode):
            source = self.error_source(expr)
            if source[0] == "names":
                return source, None                                 # _os_last_error() ونظائرها: مجموعتها
        return ("open",), None

    def contribute_error(self, source, restrict, node):
        func = self.current_func
        if func is None or not is_fallible(func["ret_type"]):
            return
        self.error_sources.setdefault(func["name"], {}).setdefault((source, restrict), (node, self.module_key()))

    def error_switch(self, node):
        """حالات على خطأ: تُسجَّل للفحص بعد التحليل، وقيد كل فرع لـ«خ» المرجَع منه (حاله خطأ.ا: يضيّقه إلى {ا})."""
        named = []
        for case in node.cases:
            named.append(frozenset(p.name for p in case.patterns if isinstance(p, ErrorValueNode)))
        expr = node.expr
        bound = isinstance(expr, VarNode) and expr.name in self.error_bindings[-1]
        source, restrict, desc = self.error_bindings[-1][expr.name] if bound else (
            ("open",), None, expr.name if isinstance(expr, VarNode) else "stderr")
        node.sem_error_switch = bound and not any(c.is_default for c in node.cases)
        self.error_switches.append((node, source, restrict, desc, self.module_key(),
                                    getattr(self, "unused_function_analysis", False)))
        if not bound:
            return None
        every = frozenset().union(*named) if named else frozenset()
        restrictions = []
        for case, names in zip(node.cases, named):
            narrowed = ("only", names) if not case.is_default else ("minus", every)
            restrictions.append({expr.name: (source, self.combine_restrict(restrict, narrowed), desc)})
        return restrictions

    def module_key(self):
        return self.module.key if self.module is not None else None

    def declared_error_set(self, name):
        """المجموعة المكتوبة في التوقيع (!{ا, ب} ن) أو None."""
        info = self.root_scope.functions.get(name) if hasattr(self.root_scope, "functions") else None
        fnode = (info or {}).get("node") if isinstance(info, dict) else None
        written = getattr(getattr(fnode, "return_type", None), "error_set", None)
        return frozenset(written) if written is not None else None

    @staticmethod
    def apply_restrict(restrict, is_open, names):
        if restrict is None:
            return is_open, names
        if restrict[0] == "only":
            return False, restrict[1] if is_open else names & restrict[1]
        if restrict[0] == "minus":
            return is_open, names - restrict[1]
        is_open, names = SemanticAnalyzer.apply_restrict(restrict[1], is_open, names)
        return SemanticAnalyzer.apply_restrict(restrict[2], is_open, names)

    def compute_error_sets(self):
        """نقطة ثابتة على رسم الاستدعاء: لكل دالة (مفتوحة؟، الأسماء)؛ والمعلنة بمجموعتها لمستدعيها."""
        sets = {name: (False, frozenset()) for name in self.error_sources}

        def resolve(source):
            if source[0] == "names":
                return False, source[1]
            if source[0] == "func":
                declared = self.declared_error_set(source[1])
                if declared is not None:
                    return False, declared
                return sets.get(source[1], (False, frozenset()))
            return True, frozenset()

        changed = True
        while changed:
            changed = False
            for name, contributions in self.error_sources.items():
                is_open, names = False, frozenset()
                for source, restrict in contributions:
                    o, n = self.apply_restrict(restrict, *resolve(source))
                    is_open, names = is_open or o, names | n
                if (is_open, names) != sets[name]:
                    sets[name] = (is_open, names)
                    changed = True
        self.inferred_error_sets = sets
        return resolve

    def check_error_sets(self):
        """بعد التحليل: المجموعات المعلنة تحوي ما يُستنتج (E0453)، وحالات على الأخطاء مكتملة (E0449–E0452)."""
        resolve = self.compute_error_sets()
        for name, contributions in self.error_sources.items():
            declared = self.declared_error_set(name)
            if declared is None:
                continue
            for (source, restrict), (node, module) in contributions.items():
                is_open, names = self.apply_restrict(restrict, *resolve(source))
                outside = sorted(names - declared)
                if outside:
                    self.enter_module(module)
                    self.report(
                        f"'{NAME_DISPLAY.get(name, name)}' may return the error '{outside[0]}', which is not in its declared set {{{', '.join(sorted(declared))}}}", node,
                        hint="add it to the set in braces in the function's signature, or handle it here with iferr.")
        for node, source, restrict, desc, module, unused in self.error_switches:
            is_open, names = self.apply_restrict(restrict, *resolve(source))
            self.enter_module(module)
            errors_before = len(self.errors)
            mentioned = {}
            for case in node.cases:
                for pattern in case.patterns:
                    if isinstance(pattern, ErrorValueNode):
                        mentioned.setdefault(pattern.name, pattern)
            default = any(c.is_default for c in node.cases)
            if is_open:
                if not default:
                    self.report(f"the error set of '{desc}' is not known here: add  case _", node, length=len("match"),
                                hint="the error may be any name (a parameter, a field, or a function pointer), so  case _:  catches whatever is not named.")
                self.demote_unused(errors_before, unused)
                continue
            listing = ", ".join(sorted(names)) if names else "nothing (it does not fail)"
            for error_name, pattern in mentioned.items():
                if error_name not in names:
                    self.report(f"'{desc}' does not return the error '{error_name}'", pattern,
                                length=len("error.") + len(error_name), hint=f"what it returns: {listing}")
            missing = sorted(names - set(mentioned))
            if missing and not default:
                self.report(f"the 'match' on the error of '{desc}' does not name: " + ", ".join(missing), node, length=len("match"),
                            hint="add  " + ", ".join(f"case error.{m}:" for m in missing[:3]) + "  or  case _:")
            elif default and not missing:
                # لا يصير خطأ مع --strict: حماية مما يُضاف لاحقاً
                self.warn_advisory(f"'case _' is never reached: every error of '{desc}' is named",
                                   next(c for c in node.cases if c.is_default),
                                   hint="remove it, or keep it for whatever may be added to the function later.",
                                   length=len("case"))
            self.demote_unused(errors_before, unused)

    def demote_unused(self, errors_before, unused):
        """في دالة لم تُستدعَ: ما بُلّغ هنا تحذير كبقية أخطائها (finalize)."""
        if not unused:
            return
        for e in self.errors[errors_before:]:
            self.warnings.append(CompilerError(
                f"(in a function that was never called) {e.message}", e.line, e.column, e.source_code or self.source_code,
                kind=PHASE_SEMANTIC, hint=e.hint, length=e.length, severity=SEVERITY_WARNING, notes=e.notes, file=e.file,
            ))
            self.warnings[-1].migration_fixes = e.migration_fixes     # الترحيل يصل الدوال غير المستدعاة أيضاً
        del self.errors[errors_before:]

    @staticmethod
    def combine_restrict(outer, inner):
        if outer is None:
            return inner
        return ("and", outer, inner)

    @staticmethod
    def describe_call(expr):
        """وصف التعبير الذي يفشل في الرسائل: اسم الدالة كما كتبه المستخدم ثم (...)."""
        if isinstance(expr, FuncCallNode):
            return f"{NAME_DISPLAY.get(expr.name, expr.name)}(...)"
        return "the expression"

    # ------------------------------------------------------------- الهياكل

    # ----------------------------------------------------- السمات (0.17.0)

    # العوامل على أنواع المبرمج عبر السمات (0.17.0، design-generics 5.2 و5.6)
    # '>' و'<=' و'>=' تُشتق من '<'، و'!=' من '=='؛ فمن يحقق السمة بدالة واحدة تعمل العوامل الأربعة.
    TRAIT_OPERATORS = {
        "==": ("Equatable", "==", False), "!=": ("Equatable", "==", False),
        "<": ("Comparable", "<", False), ">": ("Comparable", "<", True),
        "<=": ("Comparable", "<", False), ">=": ("Comparable", "<", False),
    }

    def trait_operator(self, node, op, left_type, right_type):
        """
        عامل مقارنة على نوع يحقق سمته: يُعلَّق على العقدة ما يناديه المولّد. يرجع True إن حُسم.
        """
        entry = self.TRAIT_OPERATORS.get(op)
        if entry is None or left_type != right_type:
            return False
        if not (isinstance(left_type, tuple) and left_type and left_type[0] in ("struct", "enum")):
            return False
        if lang_types.is_tuple(left_type):
            return False            # الصفوف تُقارن بحقولها لا بسمة
        trait, method, swap = entry
        if not lang_types.implements(left_type, trait):
            return False
        key = lang_types.type_key(left_type)
        # الدالة المكتوبة أولاً (دوال الملف مسجَّلة قبل تحليل الأجسام)، وإلا الاشتقاق حقلاً حقلاً
        info = self.root_scope.lookup_function(method) or self.main_scope.lookup_function(method)
        specs = (info.get("param_specs") or ()) if info is not None else ()
        if info is not None and len(specs) == 2 and specs[0] == left_type:
            self.instantiate(info, (left_type, left_type), node)
            node.sem_trait_op = (op, method, left_type, method, swap)
            return True
        if method in self.derived.get(key, ()) or self.can_derive(method, left_type) is None:
            self.derived.setdefault(key, set()).add(method)
            node.sem_trait_op = (op, method, left_type, None, swap)
            return True
        return False

    def check_constraints_declared(self, node):
        """
        القيد يُفحص عند التعريف (design-generics 5.1، س3): السمة معرَّفة، ولا تُكتب على اسم ليس
        معامل نوع، ولا سمة للمدمجة وحدها. وفحص الجسم نفسه يقع عند النسخ (10، المثال 1).
        """
        constraints = getattr(node, "type_constraints", None) or {}
        params = set(getattr(node, "type_params", ()) or ())
        for param, traits in constraints.items():
            if param not in params:
                self.report(f"'{param}' is not a type parameter in '{self.definition_name(node)}'", node,
                            length=len(param))
            for name in traits:
                if name not in lang_types.TRAITS:
                    self.report(f"the trait '{name}' is not defined", node, length=len(name),
                                hint=did_you_mean(name, list(lang_types.TRAITS)))

    @staticmethod
    def definition_name(node):
        return getattr(node, "name", None) or getattr(node, "struct_name", "")

    def visit_TraitDefNode(self, node):
        """سمة اسم[ن]: تواقيع بلا جسم. التسجيل سبق التحليل؛ هنا الفحص."""
        if self.current_func is not None:
            self.raise_error("'trait' is only at the top level of the file", node, length=len("trait"))
        if node.name in STANDARD_TRAIT_DEFS:
            self.raise_error(
                f"'{node.name}' is a standard trait in the compiler and is not defined in a program", node, length=len(node.name),
                hint="the standard traits: " + ", ".join(lang_types.STANDARD_TRAITS))
        site = (node.line, node.column)
        first = self.trait_sites.setdefault(node.name, site)
        if first != site:
            self.raise_error(f"the trait '{node.name}' is already defined (line {first[0]})", node, length=len(node.name))
        if self.current_scope.contains_struct(node.name) or node.name in lang_types.ENUMS:
            self.raise_error(f"the name '{node.name}' is already defined as a type", node, length=len(node.name))
        for required in node.requires:
            if required not in lang_types.TRAITS:
                self.raise_error(
                    f"the trait '{required}' is not defined", node, length=len(required),
                    hint=did_you_mean(required, list(lang_types.TRAITS)))
        seen = set()
        for m_name, m_params, m_ret, m_line, m_col in node.methods:
            at = VarNode(m_name, line=m_line, column=m_col)
            if m_name in seen:
                self.report(f"the function '{m_name}' is repeated in the trait '{node.name}'", at, length=len(m_name))
            seen.add(m_name)
            if not any(str(ptype) == node.type_param for _pname, ptype in m_params):
                self.report(
                    f"the function '{m_name}' in the trait '{node.name}' takes no parameter of '{node.type_param}'", at,
                    hint=f"every function in a trait works on the type itself:  func {m_name}(x {node.type_param}) ...",
                    length=len(m_name))
        return None

    def visit_ImplementsNode(self, node):
        """الاسم يحقق سمة: إعلان تحقيق لنوع معرَّف في مكان آخر (قاعدة اليتيم، design-generics 5.3)."""
        if self.current_func is not None:
            self.raise_error("an impl declaration is only at the top level of the file", node, length=len(node.type_name))
        t = self.named_type_for_impl(node.type_name, node)
        self.register_impl(t, node.traits, node, declared_here=True)
        return None

    def named_type_for_impl(self, name, node):
        """النوع الذي يُعلن تحقيقه: هيكل أو تعداد أو نوع مدمج."""
        if self.current_scope.contains_struct(name):
            sdef = self.current_scope.get_struct(name)
            return sdef["type"] or ("struct", name)
        if name in lang_types.ENUMS:
            return ("enum", name)
        internal = ARABIC_TYPES.get(lang_types.TYPE_ALIASES.get(name, name))
        if internal is not None:
            return internal
        self.raise_error(
            f"the type '{name}' is not defined", node, length=len(name),
            hint="an impl declaration is for a struct, an enum or a builtin type.")

    def register_impl(self, t, traits, node, declared_here):
        """يسجّل تحقيق النوع t للسمات، ويضمّ ما تطلبه كل سمة (س6)."""
        if t is None or t == UNKNOWN:
            return
        key = lang_types.type_key(t)
        have = lang_types.TRAIT_IMPLS.setdefault(key, set())
        for name in traits:
            trait = lang_types.TRAITS.get(name)
            if trait is None:
                self.report(f"the trait '{name}' is not defined", node, length=len(name),
                            hint=did_you_mean(name, list(lang_types.TRAITS)))
                continue
            if name in lang_types.BUILTIN_ONLY_TRAITS:
                self.report(
                    f"the trait '{name}' is for the builtin types only and a type of your own does not implement it", node, length=len(name),
                    hint="'Numeric' describes the ten number types; define your own trait if you want arithmetic on your type.")
                continue
            have.add(name)
            # السمة تطلب سمة: التحقيق يضمّها (design-generics 5.7، س6)
            for required in trait["requires"]:
                have.add(required)
        self.pending_impls.append((t, tuple(traits), node, declared_here))

    def trait_methods_needed(self, traits):
        """كل تواقيع السمات المطلوبة ومعها ما تضمّه، بلا تكرار."""
        out, seen = [], set()
        stack = list(traits)
        while stack:
            name = stack.pop(0)
            trait = lang_types.TRAITS.get(name)
            if trait is None or name in seen:
                continue
            seen.add(name)
            stack.extend(trait["requires"])
            for m in trait["methods"]:
                out.append((name, m))
        return out

    # ------------------------------------------- الهياكل والتعدادات المعمَّمة (0.16.0)

    def register_generic_template(self, node, name, type_params, registry, what, dup_fmt):
        """يسجّل قالب هيكل أو تعداد معمَّم. لا نسخة تُولَّد حتى أول استعمال (design-generics 4)."""
        site = (node.line, node.column)
        first = self.struct_sites.setdefault(name, site)
        if first != site:
            # نص رسالة التكرار كما هو للهيكل (E0165) وللتعداد (E0103)
            self.raise_error(dup_fmt.format(name=name, line=first[0]), node, length=len(name))
        seen = set()
        # مواضع المعاملات (0.17.1): الرسالة تشير إلى المعامل المخطئ نفسه لا إلى أول السطر
        sites = getattr(node, "type_param_sites", None) or []
        for index, param in enumerate(type_params):
            at = node
            if index < len(sites):
                at = VarNode(param, line=sites[index][0], column=sites[index][1])
            if param in seen:
                self.raise_error(f"the type parameter '{param}' is repeated in the {what} '{name}'", at, length=len(param))
            seen.add(param)
            if param in ARABIC_TYPES or param in lang_types.TYPE_ALIASES:
                self.raise_error(
                    f"the type parameter '{param}' in the {what} '{name}' is named after a builtin type", at,
                    hint="name type parameters with a letter or a name that is not a builtin type (the convention: T, U, K).", length=len(param))
        self.check_constraints_declared(node)
        registry[name] = {"type_params": list(type_params), "node": node,
                          "module": self.module.key if self.module is not None else None}
        return None

    def is_generic_name(self, name):
        return name in self.generic_struct_templates or name in self.generic_enum_templates

    def generic_instance_count(self, name):
        return sum(1 for key in self.generic_instances if key[0] == name)

    def check_generic_budget(self, name, node, what):
        """حد العمق (النسخ الذي لا ينتهي) وتحذير فوق 256 نسخة (س9، استشاري)."""
        if self.generic_depth >= GENERIC_DEPTH_LIMIT:
            self.raise_error(
                f"instantiating the generic {what} '{name}' never ends: every instance asks for one with a larger type (the depth limit is {GENERIC_DEPTH_LIMIT})", node, length=len(name),
                hint="the type grows with every instance. Make the recursive field pointer[Name[T]] with the same parameters, not with a type built from them.")
        count = self.generic_instance_count(name)
        if count >= GENERIC_INSTANCE_WARN and name not in self.generic_warned:
            self.generic_warned.add(name)
            self.warn(
                f"the generic {what} '{name}' passed {GENERIC_INSTANCE_WARN} instances", node,
                hint="every instance is separate code in the built file; cut down the type combinations if the output's size or the build time grows.",
                length=len(name))

    def generic_bindings(self, name, type_params, type_args, node, what):
        """يربط معاملات النوع بالأنواع الملموسة، ويرفض العدد المختلف."""
        if len(type_args) != len(type_params):
            need = noun_phrase(len(type_params), "type parameter")
            self.raise_error(
                f"the {what} '{name}' takes {need} ({', '.join(type_params)}), got {len(type_args)}",
                node, length=len(name),
                hint=f"write it with its parameters: {name}[{', '.join(type_params)}]")
        return dict(zip(type_params, type_args))

    def instantiate_generic_struct(self, name, type_args, node):
        """ينشئ (أو يعيد) نسخة الهيكل المعمَّم لهذه الأنواع: هيكل عادي باسم مشوَّه."""
        key = (name,) + tuple(type_args)
        existing = self.generic_instances.get(key)
        if existing is not None and self.current_scope.contains_struct(existing):
            return ("struct", existing)
        self.check_generic_budget(name, node, "the struct")
        template = self.generic_struct_templates[name]
        bindings = self.generic_bindings(name, template["type_params"], type_args, node, "the struct")
        mangled = mangle_generic(name, type_args)
        self.generic_instances[key] = mangled
        lang_types.GENERIC_INSTANCE_ARGS[mangled] = (name, tuple(type_args))
        tnode = template["node"]
        # الاسم يُسجَّل قبل حقوله كي يُكشف الهيكل الذي يذكر نفسه في نوع أحد حقوله
        sdef = {"fields": [], "node": tnode, "nodes": [tnode], "type": None,
                "module": template["module"], "name": mangled}
        self.current_scope.define_struct(mangled, sdef)
        self.struct_defs.append((mangled, sdef))
        saved_params, saved_defining = self.current_type_params, self.defining_struct
        self.current_type_params = set(template["type_params"])
        saved_bindings, self.type_param_bindings = self.type_param_bindings, {}
        self.generic_binding_stack.append(bindings)
        self.generic_depth += 1
        try:
            for field in tnode.fields:
                ftype = self.generic_field_type(mangled, field, bindings)
                sdef["fields"].append({"name": field.name, "type": ftype,
                                       "default": field.default, "node": field})
        finally:
            self.current_type_params, self.defining_struct = saved_params, saved_defining
            self.type_param_bindings = saved_bindings
            self.generic_binding_stack.pop()
            self.generic_depth -= 1
        self.finish_struct_type(mangled, sdef)
        return ("struct", mangled)

    def instantiate_generic_enum(self, name, type_args, node):
        """ينشئ (أو يعيد) نسخة التعداد المعمَّم: تعداد عادي باسم مشوَّه في ENUMS وENUM_INFO."""
        key = (name,) + tuple(type_args)
        existing = self.generic_instances.get(key)
        if existing is not None and existing in lang_types.ENUMS:
            return ("enum", existing)
        self.check_generic_budget(name, node, "the enum")
        template = self.generic_enum_templates[name]
        bindings = self.generic_bindings(name, template["type_params"], type_args, node, "the enum")
        mangled = mangle_generic(name, type_args)
        self.generic_instances[key] = mangled
        lang_types.GENERIC_INSTANCE_ARGS[mangled] = (name, tuple(type_args))
        tnode = template["node"]
        values, previous = [], -1
        for given in tnode.values:
            previous = given if given is not None else previous + 1
            values.append(previous)
        lang_types.ENUMS[mangled] = [m for m, _l, _c in tnode.members]
        lang_types.ENUM_INFO[mangled] = {
            "values": values, "width": "i32",
            "is_tagged_union": any(bool(p) for p in tnode.payloads),
            "payloads": [],
        }
        saved_params = self.current_type_params
        self.current_type_params = set(template["type_params"])
        saved_bindings, self.type_param_bindings = self.type_param_bindings, {}
        self.generic_binding_stack.append(bindings)
        self.generic_depth += 1
        try:
            resolved = []
            for (member, m_line, m_col), payload in zip(tnode.members, tnode.payloads):
                fields = []
                for field_name, field_texpr in payload:
                    at = VarNode(field_name, line=m_line, column=m_col)
                    try:
                        ft = self.finalize_generic(
                            substitute_type_params(self.resolve_declared(field_texpr, at), bindings), at)
                    except CompilerError as e:
                        self.errors.append(e)
                        ft = UNKNOWN
                    fields.append((field_name, ft))
                resolved.append(fields)
            lang_types.ENUM_INFO[mangled]["payloads"] = resolved
        finally:
            self.current_type_params = saved_params
            self.type_param_bindings = saved_bindings
            self.generic_binding_stack.pop()
            self.generic_depth -= 1
        return ("enum", mangled)

    def finalize_generic(self, t, node):
        """بعد التعويض: كل ("generic", الاسم, وسائط) اكتملت وسائطه يصير نسخة ملموسة."""
        if not isinstance(t, tuple) or not t:
            return t
        if t[0] == "generic":
            base = t[1]
            args = [self.finalize_generic(a, node) for a in t[2:]]
            if any(not is_concrete(a) for a in args):
                return ("generic", base) + tuple(args)
            if base in self.generic_struct_templates:
                return self.instantiate_generic_struct(base, args, node)
            return self.instantiate_generic_enum(base, args, node)
        return (t[0],) + tuple(e if isinstance(e, int) else self.finalize_generic(e, node) for e in t[1:])

    def generic_field_type(self, mangled, field, bindings):
        """نوع حقل في نسخة: يُحلّ بمعاملات القالب ثم تُستبدل بالأنواع الملموسة."""
        if field.type_expr is None:
            self.report(f"the field '{field.name}' in the generic struct has no type", field,
                        hint=f"the fields of a generic struct are written with their types: {field.name} T", length=len(field.name))
            return UNKNOWN
        self.defining_struct = mangled
        self.element_context += 1
        try:
            raw = self.resolve_declared(field.type_expr, field)
        except CompilerError as e:
            self.errors.append(e)
            return UNKNOWN
        finally:
            self.defining_struct = None
            self.element_context -= 1
        ftype = self.finalize_generic(substitute_type_params(raw, bindings), field)
        if not is_concrete(ftype):
            self.raise_error(
                f"the type of the field '{field.name}' is not fully specified: '{field.type_expr}'", field,
                hint="write the item type, like:  list[T]   map[str, T]", length=len(str(field.type_expr)),
                column=field.type_expr.column)
        return ftype

    def enum_pattern_matches(self, pattern_name, enum_name):
        """
        اسم التعداد في نمط 'case': اسمه نفسه، أو — للمعمَّم — اسم قالبه بلا معاملات
        (حاله نتيجة.تم(ق) على قيمة من نتيجة[عدد64])، فالنمط يُقرأ كما كُتب التعريف.
        """
        if pattern_name == enum_name:
            return True
        return (pattern_name in self.generic_enum_templates
                and isinstance(enum_name, str) and enum_name.startswith(pattern_name + "["))

    def generic_enum_ctor(self, callee):
        """
        يتعرّف على بناء عضو في تعداد معمَّم: نتيجة.تم(...) أو نتيجة[عدد64].تم(...).
        يرجع (اسم التعداد، اسم العضو، تعابير أنواع صريحة أو None) أو None.
        """
        if not isinstance(callee, GetFieldNode):
            return None
        obj = callee.obj_expr
        if isinstance(obj, VarNode) and obj.name in self.generic_enum_templates \
                and self.current_scope.lookup(obj.name) is None:
            return obj.name, callee.field_name, None
        if isinstance(obj, GenericArgsNode) and obj.name in self.generic_enum_templates:
            return obj.name, callee.field_name, obj.type_exprs
        if isinstance(obj, IndexNode) and isinstance(obj.var_name, str) \
                and obj.var_name in self.generic_enum_templates \
                and self.current_scope.lookup(obj.var_name) is None:
            texpr = self.index_as_type(obj.index_expr)
            if texpr is not None:
                return obj.var_name, callee.field_name, [texpr]
        return None

    def analyze_generic_enum_ctor(self, node, callee, name, member, texprs):
        """بناء عضو تعداد معمَّم: يستنتج معاملات النوع من الحمولة، أو يأخذها صريحة، ثم ينسخ."""
        template = self.generic_enum_templates[name]
        tnode = template["node"]
        members = [m for m, _l, _c in tnode.members]
        if member not in members:
            self.raise_error(f"the enum '{name}' has no member named '{member}'", callee,
                             hint=did_you_mean(member, members), length=len(member))
        idx = members.index(member)
        payload = tnode.payloads[idx]
        if not payload:
            self.raise_error(f"the member '{member}' in the enum '{name}' has no payload: use it without brackets",
                             callee, length=len(member))
        if len(node.args) != len(payload):
            need = noun_phrase(len(payload), "argument")
            got = noun_phrase(len(node.args), "argument")
            self.raise_error(f"the member '{member}' in '{name}' needs {need}, got {got}", node,
                             length=len(member))
        if texprs is not None:
            type_args = self.generic_explicit_args(texprs, callee)
        else:
            type_args = self.infer_enum_args(node, name, member, payload, template, callee)
        enum_type = self.instantiate_generic_enum(name, type_args, node)
        mangled = enum_type[1]
        for arg, (_fn, ftype) in zip(node.args, lang_types.member_payload(mangled, idx)):
            self.analyze_expected(arg, ftype)
        node.sem_tagged_union_ctor = (mangled, idx)
        return enum_type

    def infer_enum_args(self, node, name, member, payload, template, at):
        """يستنتج معاملات النوع من حمولة العضو المبنيّ: نتيجة.تم(5) يعطي ن = عدد64."""
        type_params = template["type_params"]
        bindings = {}
        saved = self.current_type_params
        self.current_type_params = set(type_params)
        saved_bindings, self.type_param_bindings = self.type_param_bindings, {}
        errors_before, warnings_before, fixes_before = len(self.errors), len(self.warnings), len(self.fixes)
        try:
            for arg, (_fn, field_texpr) in zip(node.args, payload):
                if self.is_empty_literal(arg):
                    continue        # [] و{} بلا عناصر لا تحددان معامل النوع
                try:
                    spec = self.resolve_declared(field_texpr, at)
                    actual = self.analyze_value(arg)
                except CompilerError:
                    continue
                if actual not in (UNKNOWN, None):
                    unify_type_params(spec, actual, bindings)
        finally:
            self.current_type_params = saved
            self.type_param_bindings = saved_bindings
            del self.errors[errors_before:]
            del self.warnings[warnings_before:]
            del self.fixes[fixes_before:]
        missing = [p for p in type_params if p not in bindings]
        if missing:
            shown = [(type_to_source(bindings[p]) or str(p)) if p in bindings else str(p) for p in type_params]
            self.raise_error(
                f"could not infer the type parameter '{missing[0]}' in '{name}'", node, length=len(member),
                hint=f"the payload of the member '{member}' does not settle it. Write the types explicitly: {name}[{', '.join(shown)}].{member}(...)")
        return [bindings[p] for p in type_params]

    def resolve_generic_type(self, texpr, base, node, column):
        """
        نوع معمَّم مكتوب: زوج[نص, عدد64]. وداخل دالة أو هيكل معمَّم قد يكون وسيطه معامل نوع
        (نتيجة[ن])، فيُترك مواصفةً غير ملموسة تُستبدل عند النسخ.
        """
        generic = self.generic_struct_templates.get(base) or self.generic_enum_templates[base]
        what = "the struct" if base in self.generic_struct_templates else "the enum"
        args = texpr.args
        if any(isinstance(a, int) for a in args):
            self.raise_error(f"the type parameters in '{texpr}' are types, not numbers", node,
                             length=len(str(texpr)), column=column)
        type_args = [self.resolve_declared(a, node) for a in args]
        self.generic_bindings(base, generic["type_params"], type_args, node, what)
        if self.generic_binding_stack:
            # داخل نسخة تُبنى الآن: معاملاتها معروفة، فـ عقدة[ن] في حقلها هي النسخة نفسها
            bindings = self.generic_binding_stack[-1]
            type_args = [substitute_type_params(t, bindings) for t in type_args]
        if any(not is_concrete(t) for t in type_args):
            # وسيطه معامل نوع: النوع يكتمل عند نسخ الدالة أو الهيكل الحاوي
            return ("generic", base) + tuple(type_args)
        if base in self.generic_struct_templates:
            return self.instantiate_generic_struct(base, type_args, node)
        return self.instantiate_generic_enum(base, type_args, node)

    def explicit_generic_call(self, callee):
        """
        يحسم الأقواس المربعة قبل الاستدعاء: اسم هيكل معمَّم ← معاملات نوع صريحة، وإلا فهرسة
        (design-generics 2.3، س1). يرجع (الاسم، تعابير الأنواع) أو None.
        """
        if isinstance(callee, GenericArgsNode):
            if callee.name in self.generic_struct_templates and self.current_scope.lookup(callee.name) is None:
                return callee.name, callee.type_exprs
            return None
        # نوع واحد: صندوق[عدد64](...) تأتي IndexNode بالاسم نصّاً وبالنوع تعبيراً
        if isinstance(callee, IndexNode) and isinstance(callee.var_name, str) \
                and callee.var_name in self.generic_struct_templates \
                and self.current_scope.lookup(callee.var_name) is None:
            texpr = self.index_as_type(callee.index_expr)
            if texpr is not None:
                return callee.var_name, [texpr]
        return None

    @staticmethod
    def index_as_type(expr):
        """تعبير الفهرسة مقروءاً نوعاً: عدد64 (VarNode) و قائمة[نص] (IndexNode) و نص؟. أو None."""
        if isinstance(expr, VarNode):
            return TypeExpr(expr.name, line=expr.line, column=expr.column)
        if isinstance(expr, TypeArgNode):
            return expr.texpr
        if isinstance(expr, IndexNode) and isinstance(expr.var_name, str):
            inner = SemanticAnalyzer.index_as_type(expr.index_expr)
            if inner is not None:
                return TypeExpr(expr.var_name, (inner,), line=expr.line, column=expr.column)
        return None

    def generic_explicit_args(self, texprs, node):
        """أنواع مكتوبة صريحة بين قوسين مربعين: زوج[نص, عدد64](...)."""
        args = []
        for texpr in texprs:
            args.append(self.resolve_declared(texpr, node))
        return args

    def analyze_generic_struct_init(self, node, name, args, explicit=None):
        """
        بناء هيكل معمَّم: زوج("عمر", 31) يستنتج [نص, عدد64] من قيم الحقول (design-generics 3)،
        و زوج[نص, عدد64](...) يكتبها صراحةً. ثم البناء كهيكل عادي بالاسم المشوَّه.
        """
        template = self.generic_struct_templates[name]
        type_params = template["type_params"]
        if explicit is not None:
            type_args = explicit
        else:
            type_args = self.infer_generic_args(node, name, args, template, type_params, "the struct")
        struct_type = self.instantiate_generic_struct(name, type_args, node)
        result = self.analyze_struct_init(node, struct_type[1], args)
        # الصيغة الصريحة تأتي CallExprNode: تُعلَّم ليبنيها المولّد هيكلاً لا استدعاءً غير مباشر
        if not isinstance(node, FuncCallNode):
            node.sem_generic_struct = name
        return result

    def infer_generic_args(self, node, name, args, template, type_params, what):
        """
        يستنتج معاملات النوع من قيم البناء بالتوحيد: الحقل 'اول ا' مع الوسيط "عمر" يعطي ا = نص.
        الوسائط تُحلَّل هنا بلا نوع متوقع، وتُعاد تحليلها بأنواع الحقول في البناء الفعلي.
        """
        fields = template["node"].fields
        bindings = {}
        saved = self.current_type_params
        self.current_type_params = set(type_params)
        saved_bindings, self.type_param_bindings = self.type_param_bindings, {}
        errors_before, warnings_before = len(self.errors), len(self.warnings)
        fixes_before = len(self.fixes)
        try:
            for field, (arg, arg_name) in zip(fields, zip(args, node.arg_names)):
                if arg_name is not None:
                    break           # القيم المسمّاة: ترتيبها ليس ترتيب الحقول؛ تُوحَّد أدناه
                if field.type_expr is None or self.is_empty_literal(arg):
                    continue        # [] و{} بلا عناصر لا تحددان معامل النوع (design-generics 2.4)
                try:
                    spec = self.resolve_declared(field.type_expr, field)
                    actual = self.analyze_value(arg)
                except CompilerError:
                    continue
                if actual not in (UNKNOWN, None):
                    unify_type_params(spec, actual, bindings)
            # القيم المسمّاة (اسم = قيمة): كل واحدة مع حقلها باسمه
            field_by_name = {f.name: f for f in fields}
            for arg, arg_name in zip(args, node.arg_names):
                if arg_name is None or arg_name not in field_by_name:
                    continue
                field = field_by_name[arg_name]
                if field.type_expr is None or self.is_empty_literal(arg):
                    continue
                try:
                    spec = self.resolve_declared(field.type_expr, field)
                    actual = self.analyze_value(arg)
                except CompilerError:
                    continue
                if actual not in (UNKNOWN, None):
                    unify_type_params(spec, actual, bindings)
        finally:
            self.current_type_params = saved
            self.type_param_bindings = saved_bindings
            # الاستنتاج تمرير استطلاعي: أخطاؤه وتحذيراته تظهر في البناء الفعلي بأنواع الحقول
            del self.errors[errors_before:]
            del self.warnings[warnings_before:]
            del self.fixes[fixes_before:]
        missing = [p for p in type_params if p not in bindings]
        if missing:
            shown = [(type_to_source(bindings[p]) or str(p)) if p in bindings else str(p) for p in type_params]
            self.raise_error(
                f"could not infer the type parameter '{missing[0]}' in '{name}'", node, length=len(name),
                hint=f"the values passed do not settle it (an empty list, say). Write the types explicitly: {name}[{', '.join(shown)}](...)")
        return [bindings[p] for p in type_params]

    def visit_StructDefNode(self, node):
        scope = self.current_scope
        name = node.struct_name
        if node.type_params:
            return self.register_generic_template(
                node, name, node.type_params, self.generic_struct_templates, "the struct",
                "the struct '{name}' is already defined (line {line})")
        # اسم الهيكل فريد في البرنامج كله (النوع يُعرف باسمه) ولو عُرّف داخل دالة
        site = (node.line, node.column)
        first = self.struct_sites.setdefault(name, site)
        if first != site:
            error = self.make_error(
                f"the struct '{name}' is already defined (line {first[0]})", node,
                hint="struct names are unique in the whole program even when they are defined inside different functions; pick another name.",
            )
            error.related = [related_position("first_definition", first[0], first[1], file=error.file, path=error.path)]
            raise error
        if scope.contains_struct(name):
            # التعريف نفسه في نسخة أخرى من دالته (تُحلَّل مرة لكل أنواع وسائطها): النوع هو هو، وتُعلَّق
            # الأنواع على القيم الافتراضية في هذه النسخة من الشجرة
            sdef = scope.get_struct(name)
            sdef["nodes"].append(node)
            self.annotate_struct_def(sdef)
            known = {f["name"]: f["type"] for f in sdef["fields"]}
            for field in node.fields:
                if field.default is not None:
                    fixes_before = len(self.fixes)
                    expected = known.get(field.name)
                    self.analyze_expected(field.default, expected if expected not in (None, UNKNOWN) else None)
                    del self.fixes[fixes_before:]
            return None
        self.warn_builtin_name(name, node, "the struct")
        # الحقول ذات القيمة الافتراضية في آخر الهيكل: ما يُترك عند الإنشاء بالترتيب هو الحقول الأخيرة
        defaulted = None
        for field in node.fields:
            if field.default is not None:
                defaulted = defaulted or field
            elif defaulted is not None and field.type_expr is not None:
                self.report(
                    f"the field '{field.name}' has no default value and comes after the field '{defaulted.name}', which has one",
                    field, hint="put the fields that have default values at the end of the struct, or give this field a default value.",
                )
        field_names = [f.name for f in node.fields]
        for i, fname in enumerate(field_names):
            if fname in field_names[:i]:
                self.report(f"the field '{fname}' is repeated in the struct '{name}'", node)

        # الاسم يُسجَّل قبل حقوله كي يُكشف الهيكل الذي يذكر نفسه في نوع أحد حقوله
        sdef = {"fields": [], "node": node, "nodes": [node], "type": None,
                "module": self.module.key if self.module is not None else None}
        scope.define_struct(name, sdef)
        self.struct_defs.append((name, sdef))
        if node.c_layout:
            self.c_structs[name] = node.packed      # قبل حقوله: مؤشر[الاسم] نفسه حقل C
        if getattr(node, "opaque", False):
            self.opaque_structs.add(name)
        for field in node.fields:
            try:
                ftype = self.struct_field_type(name, field)
            except CompilerError as e:
                self.errors.append(e)
                ftype = UNKNOWN
            sdef["fields"].append({"name": field.name, "type": ftype, "default": field.default, "node": field})
            if node.c_layout and field.type_expr is None:
                self.report(f"the field '{field.name}' in the cstruct '{name}' has no type", field,
                            hint=f"a cstruct's fields are written with their types: {field.name} i32", length=len(field.name))
            elif node.c_layout and ftype not in (None, UNKNOWN):
                self.check_c_field(name, field, ftype)
        struct_type = self.finish_struct_type(name, sdef)
        if node.implements:
            self.register_impl(struct_type or ("struct", name), node.implements, node, declared_here=True)
        return None

    def is_c_type(self, t):
        """نوع له تخطيط C: الأحجام الثابتة، عدد (int64_t)، كسر (double)، المؤشرات، مصفوفة منها، هيكل_سي."""
        if t in lang_types.NUMERIC_INFO or t == "rawptr":
            return True
        if is_pointer(t):
            return self.is_c_type(t[1])
        if isinstance(t, tuple) and t[0] == "array":
            return self.is_c_type(t[1])
        if lang_types.is_enum(t):
            return True             # التعداد عدد صحيح بعرضه (0.14.0): حقل في هيكل_سي كـ enum في C
        return isinstance(t, tuple) and t[0] == "struct" and t[1] in self.c_structs

    def check_c_field(self, struct_name, field, ftype):
        if not self.is_c_type(ftype):
            self.report(
                f"the field '{field.name}' in the cstruct '{struct_name}' is of type '{type_to_arabic(ftype)}': it has no layout in C",
                field,
                hint="a cstruct's fields are C types: i8..i32, u8..u64, i64 (int64_t), f64 and f32, pointer[...], raw_pointer and c_str, an array of those, and another cstruct. A str, a list, a map and a bool are not put in one.",
                column=field.type_expr.column if field.type_expr is not None else None,
                length=len(str(field.type_expr)) if field.type_expr is not None else None,
            )

    def struct_field_type(self, struct_name, field):
        """نوع حقل من تعريفه: المكتوب، أو (في الصيغة القديمة) نوع قيمته الافتراضية، أو None إن لم يُعرف بعد."""
        if field.type_expr is None:
            # الصيغة القديمة: النوع يُستنتج من القيمة الافتراضية، أو من أول إنشاء للهيكل
            if field.default is None:
                return None
            fixes_before = len(self.fixes)
            ftype = self.analyze_value(field.default)
            del self.fixes[fixes_before:]       # إصلاح السطر واحد: كتابة نوع الحقل (انظر untyped_field_error)
            self.untyped_field_error(struct_name, field, ftype)
            return ftype

        self.check_field_references(struct_name, field.type_expr, field, by_value=True)
        self.defining_struct = struct_name
        self.element_context += 1           # الحقول تقبل الأنواع ثابتة الحجم (القرار 12)
        try:
            ftype = self.resolve_declared(field.type_expr, field)
        finally:
            self.defining_struct = None
            self.element_context -= 1
        if ftype in ("void", "none"):
            self.raise_error(
                f"the field '{field.name}' cannot be of type '{type_to_arabic(ftype)}'", field,
                column=field.type_expr.column, length=len(str(field.type_expr)),
            )
        if not is_concrete(ftype):
            if is_kind_spec(ftype) and ftype[1] == "struct":
                hint = (f"the struct '{ftype[2]}' is defined with fields that have no types, so its type is not settled yet; "
                        "write its fields' types (or run --fix).")
            else:
                hint = "write the item type, like:  list[i64]  map[str, f64]  array[i64, 3]"
            self.raise_error(
                f"the type of the field '{field.name}' is not fully specified: '{field.type_expr}'", field,
                hint=hint, column=field.type_expr.column, length=len(str(field.type_expr)),
            )
        if field.default is not None:
            val_type = self.analyze_expected(field.default, value_type(ftype))
            self.check_assignable(
                value_type(ftype), val_type, field.default,
                f"the default value of the field '{field.name}' is of type '{type_to_arabic(val_type)}' but the field is of type '{type_to_arabic(ftype)}'",
            )
        return ftype

    def check_field_references(self, struct_name, texpr, field, by_value):
        """
        هيكل يذكر نفسه، أو هيكلاً معرَّفاً بعده، في نوع حقله: مقبول عبر قائمة أو قاموس (الحاوية مرجع)،
        وخطأ بالقيمة (مباشرة أو داخل مصفوفة) لأن حجم الهيكل يصير لا نهائياً أو غير معروف بعد.
        """
        args = getattr(texpr, "args", ())
        base = getattr(texpr, "base", texpr)
        if not args and by_value:
            if base == struct_name:
                self.raise_error(
                    f"the struct '{struct_name}' holds itself by value in the field '{field.name}' (its size would be infinite)",
                    field,
                    hint=f"to refer to a struct of the same type use pointer[{struct_name}], and for several of them list[{struct_name}].",
                    column=texpr.column, length=len(struct_name),
                )
            if base in self.forward_structs and not self.current_scope.contains_struct(base):
                self.raise_error(
                    f"the struct '{base}' is defined after '{struct_name}' and is not held by value before it is defined", field,
                    hint=f"define '{base}' before '{struct_name}', or make the field pointer[{base}] or list[{base}].",
                    column=texpr.column, length=len(base),
                )
        inner_by_value = by_value and ARABIC_TYPES.get(base) == "array"
        for arg in args:
            if not isinstance(arg, int):
                self.check_field_references(struct_name, arg, field, inner_by_value)

    def untyped_field_error(self, struct_name, field, ftype):
        """حقل بلا نوع (أُزيل في 0.8.0): خطأ، وإصلاح يكتب النوع المستنتج (--fix)."""
        type_text = type_to_source(ftype) if ftype not in (None, UNKNOWN, "none", "void") else None
        example = f"{field.name} {type_text or 'the type'}" + (" = value" if field.default is not None else "")
        self.removed_form(
            f"the field '{field.name}' in the struct '{struct_name}' has no type", field,
            hint=f"write the field's type, like: {example}",
            length=len(field.name),
        )
        self.fixes.append({"module": self.module.key if self.module is not None else None, "line": field.line, "kind": "field", "name": field.name, "type": type_text})

    def finish_struct_type(self, name, sdef):
        """نوع الهيكل يتحدد حين تُعرف أنواع كل حقوله (فوراً، أو عند أول إنشاء في الصيغة القديمة)."""
        fields = sdef["fields"]
        if sdef["type"] is None and all(f["type"] is not None for f in fields):
            # النوع اسم الهيكل وحده (الاسم فريد في البرنامج)؛ الحقول في سجل الهياكل
            sdef["type"] = ("struct", name)
            self.annotate_struct_def(sdef)
        return sdef["type"]

    def annotate_struct_def(self, sdef):
        """الشجرة المنوَّعة: أسماء الحقول وأنواعها تُعلَّق على تعريف الهيكل (في كل نسخ دالته) ليقرأها المولّد."""
        if sdef["type"] is not None:
            layout = (tuple(f["name"] for f in sdef["fields"]), tuple(f["type"] for f in sdef["fields"]))
            # نسخة هيكل معمَّم: الاسم المشوَّه في sdef، لا اسم عقدة القالب (0.16.0)
            self.struct_table[sdef.get("name") or sdef["node"].struct_name] = layout
            for def_node in sdef["nodes"]:
                def_node.sem_struct = layout
                # جدول كل الهياكل (يكتمل بنهاية التحليل): تعريف قد يذكر هيكلاً يأتي بعده
                def_node.sem_struct_table = self.struct_table
                def_node.sem_c_structs = self.c_structs

    def struct_layout(self, struct_type):
        """(أسماء الحقول، أنواعها) لنوع هيكل، من سجل الهياكل."""
        fields = self.current_scope.get_struct(struct_type[1])["fields"]
        return tuple(f["name"] for f in fields), tuple(f["type"] for f in fields)

    def struct_mismatch_hint(self, target, value):
        """هيكلان مختلفان لا يحل أحدهما محل الآخر ولو تطابقت حقولهما (نوعية اسمية)."""
        def as_struct(t):
            if isinstance(t, tuple) and t and t[0] == "struct":
                return t[1], self.struct_layout(t)
            if is_kind_spec(t) and t[1] == "struct":
                sdef = self.current_scope.lookup_struct(t[2])
                return t[2], (self.struct_layout(sdef["type"]) if sdef and sdef["type"] else None)
            return None
        a, b = as_struct(target), as_struct(value)
        if a is None or b is None or a[0] == b[0]:
            return None
        if a[1] is not None and a[1] == b[1]:
            return (f"'{a[0]}' and '{b[0]}' are two different structs even when their fields match: a struct's type is its name, "
                    f"not the shape of its fields. Build the value with {a[0]}(...).")
        return f"'{a[0]}' and '{b[0]}' are two different structs and one does not stand in for the other."

    @staticmethod
    def arg_name_node(call, position):
        """موضع اسم الحقل في  اسم = قيمة  (لسهم رسالة الخطأ)."""
        line, column = call.arg_name_positions[position]
        return VarNode(call.arg_names[position], line=line, column=column)

    def opaque_by_value(self, name, node, column=None):
        """الهيكل المبهم (هيكل_سي بلا جسم، 0.14.0) بالقيمة: لا حقول له ولا حجم يعرفه ميم."""
        self.raise_error(
            f"the opaque struct '{name}' is not used by value: it has no fields and no size", node,
            hint=f"use it as a pointer: pointer[{name}], which comes from a C function, is passed to one, and is compared with nil; it is never dereferenced with deref and never indexed.",
            length=len(name), column=column,
        )

    def analyze_struct_init(self, node, name, args):
        if name in self.opaque_structs:
            self.opaque_by_value(name, node)
        sdef = self.current_scope.get_struct(name)
        fields = sdef["fields"]
        arg_names = node.arg_names
        field_names = [f["name"] for f in fields]

        def fail(message, at, hint=None, length=None):
            for a in args:              # تُحلَّل الوسائط كلها كي تظهر أخطاؤها هي أيضاً
                try:
                    self.analyze_value(a)
                except CompilerError as e:
                    self.errors.append(e)
            self.raise_error(message, at, hint=hint, length=length)

        if len(args) > len(fields):
            if fields:
                fphrase = noun_phrase(len(fields), "field")
                vphrase = noun_phrase(len(args), "value")
                msg = f"the struct '{name}' has only {fphrase}, got {vphrase}"
                hint = "the fields: " + ", ".join(field_names)
            else:
                msg = f"the struct '{name}' has no fields, but values were passed to it"
                hint = "add fields to the struct's definition, or build it with no arguments."
            fail(msg, node, hint, len(name))

        # لكل حقل: رقم الوسيط الذي يملؤه. بالترتيب أولاً ثم بالأسماء (اسم = قيمة)
        field_arg = [None] * len(fields)
        seen_named = False
        for pos, (arg, arg_name) in enumerate(zip(args, arg_names)):
            if arg_name is None:
                if seen_named:
                    fail(
                        f"a value with no name after named values when building the struct '{name}'", arg,
                        "the values in order come first and the named ones after, like: " + f"{name}(value, field = value)",
                    )
                index = pos
            else:
                seen_named = True
                name_at = self.arg_name_node(node, pos)
                if arg_name not in field_names:
                    fail(
                        f"the struct '{name}' has no field named '{arg_name}'", name_at,
                        did_you_mean(arg_name, field_names, extra="the fields: " + ", ".join(field_names)),
                        len(arg_name),
                    )
                index = field_names.index(arg_name)
                if field_arg[index] is not None:
                    fail(
                        f"the field '{arg_name}' was given a value more than once when building the struct '{name}'", name_at,
                        "drop one of the two values: the field takes one value, in order or by name.", len(arg_name),
                    )
            field_arg[index] = pos

        was_pending = sdef["type"] is None
        # الوسائط تُحلَّل بترتيب كتابتها (وهو ترتيب تقييمها)، وكل قيمة تُنتظر بنوع حقلها
        arg_field = {pos: index for index, pos in enumerate(field_arg) if pos is not None}
        for pos, arg in enumerate(args):
            field = fields[arg_field[pos]]
            ftype = field["type"] if field["type"] is None else value_type(field["type"])
            val_type = self.analyze_expected(arg, ftype if ftype not in (None, UNKNOWN) else None)
            if ftype is None:
                # الصيغة القديمة بلا قيمة افتراضية: نوع الحقل هو نوع أول قيمة تُمرَّر له
                field["type"] = val_type
                field["inferred_at"] = node.line
                continue
            if val_type == UNKNOWN or ftype == UNKNOWN or is_assignable(ftype, val_type):
                continue
            hint = self.struct_mismatch_hint(ftype, val_type)
            if hint is None and field.get("inferred_at"):
                hint = (f"the field's type was inferred from the first time the struct was built (line {field['inferred_at']}). "
                        f"Write the type in the struct's definition to settle it yourself.")
            elif hint is None and field["node"].type_expr is None:
                hint = (f"the field's type was inferred from its default value. Write the type in the struct's definition, "
                        f"like: {field['name']} {type_to_source(val_type) or 'the type'} = ...")
            elif hint is None and ftype == "int" and val_type == "float":
                hint = "there is no automatic conversion from a fraction to an integer."
            self.raise_error(
                f"the value of the field '{field['name']}' is of type '{type_to_arabic(val_type)}' but the field in the struct '{name}' is of type '{type_to_arabic(ftype)}'",
                arg, hint=hint,
            )

        for index, field in enumerate(fields):
            if field_arg[index] is not None or field["default"] is not None or is_optional(field["type"]):
                continue                        # الحقل ن؟ بلا قيمة يبدأ لاشيء (القسم 14.2)
            self.raise_error(
                f"the field '{field['name']}' of the struct '{name}' has no default value and its value must be passed", node,
                hint=f"pass its value in order or by name ({name}({field['name']} = ...)), or give it a default value in the definition: {field['name']} {type_to_source(field['type']) or 'the type'} = ...",
                length=len(name),
            )

        struct_type = self.finish_struct_type(name, sdef)
        if was_pending and struct_type is not None:
            for field in fields:
                if field["node"].type_expr is None and field["default"] is None:
                    self.untyped_field_error(name, field["node"], field["type"])
        if struct_type is None or any(f["type"] == UNKNOWN for f in fields):
            return UNKNOWN
        # الشجرة المنوَّعة: لكل حقل رقم الوسيط الذي يملؤه (None: القيمة الافتراضية)
        node.sem_field_args = field_arg
        return struct_type

    def visit_StructInitNode(self, node):
        if not self.current_scope.contains_struct(node.struct_name):
            self.raise_error(f"the struct '{node.struct_name}' is not defined", node, length=len(node.struct_name))
        t = self.analyze_struct_init(node, node.struct_name, node.args)
        return t

    def _struct_field(self, node, obj_type):
        # الفك التلقائي: مؤشر إلى هيكل يُفك مرة واحدة عند الوصول إلى حقل (القرار يُعلَّق للمولّد)
        node.sem_deref = is_pointer(obj_type) and isinstance(obj_type[1], tuple) and obj_type[1][0] == "struct"
        if node.sem_deref:
            obj_type = obj_type[1]
        elif is_pointer(obj_type):
            self.raise_error(
                f"the pointer of type '{type_to_arabic(obj_type)}' has no fields", node,
                hint="dot access works on a pointer to a struct (and dereferences one level only); for anything else write deref(pointer).",
            )
        if lang_types.is_pending_generic(obj_type):
            # نسخة معمَّم لم تكتمل: أثر خطأ سابق (تعذّر استنتاج معامل النوع، E0506) بُلّغ في موضعه،
            # فلا رسالة ثانية هنا عن «نوع لا يملك حقولاً» (0.17.3)
            return UNKNOWN
        if not (isinstance(obj_type, tuple) and obj_type[0] == "struct"):
            self.raise_error(
                f"the type '{type_to_arabic(obj_type)}' has no fields", node,
                hint="dot access (value.field) is only for structs.",
            )
        names, types = self.struct_layout(obj_type)
        if node.field_name not in names:
            hint = did_you_mean(
                node.field_name, names,
                extra=("the available fields: " + ", ".join(names)) if names else None,
            )
            self.raise_error(
                f"the struct '{obj_type[1]}' has no field named '{node.field_name}'", node,
                hint=hint, length=len(node.field_name), column=node.column + 1,
            )
        return types[names.index(node.field_name)]

    def enum_type_name(self, expr):
        """اسم تعداد يُذكر وحده في موضع قيمة (لكل ل في لون)، لا متغير بالاسم نفسه؛ وإلا None."""
        if isinstance(expr, VarNode) and expr.name in lang_types.ENUMS and not self.current_scope.lookup(expr.name):
            return expr.name
        return None

    def enum_member(self, node):
        """لون.احمر: (اسم التعداد، الرقم) إن كان الطرف الأيسر اسم تعداد لا متغيراً، وإلا None."""
        obj = node.obj_expr
        if not isinstance(obj, VarNode) or obj.name not in lang_types.ENUMS or self.current_scope.lookup(obj.name):
            return None
        members = lang_types.ENUMS[obj.name]
        if node.field_name not in members:
            self.raise_error(
                f"the enum '{obj.name}' has no member named '{node.field_name}'", node,
                hint=did_you_mean(node.field_name, members, extra="its members: " + ", ".join(members)),
            )
        idx = members.index(node.field_name)
        payload = lang_types.member_payload(obj.name, idx)
        if payload:
            self.raise_error(
                f"the member '{node.field_name}' in the tagged union '{obj.name}' has a payload: build it with brackets, like {obj.name}.{node.field_name}({', '.join((fn for fn, _ft in payload))})",
                node, length=len(node.field_name),
                hint=f"the form is: {obj.name}.{node.field_name}({', '.join((fn + ' = ...' for fn, _ft in payload[:2]))}{'...' if len(payload) > 2 else ''})"
            )
        return obj.name, idx

    def visit_EnumDefNode(self, node):
        if self.current_func is not None:
            self.raise_error("'enum' is only at the top level of the file", node, length=len("enum"))
        if node.type_params:
            return self.register_generic_template(
                node, node.name, node.type_params, self.generic_enum_templates, "the enum",
                "the enum '{name}' is already defined (line {line})")
        if self.current_scope.contains_struct(node.name):
            self.raise_error(f"the name '{node.name}' is already defined as a struct", node, length=len("enum"))
        site = (node.line, node.column)
        first = self.struct_sites.setdefault(node.name, site)
        if first != site:
            self.raise_error(f"the enum '{node.name}' is already defined (line {first[0]})", node, length=len("enum"))
        if node.width is not None:
            width_name = lang_types.TYPE_ALIASES.get(str(node.width), str(node.width))
            if not lang_types.is_integer(ARABIC_TYPES.get(width_name)):
                self.report(f"the width of the enum '{node.name}' is an integer type with its size, not '{node.width}'", node,
                            hint="the width: i8 i16 i32 i64 u8 u16 u32 u64 (or byte):  enum Color: u8",
                            length=len(str(node.width)), column=getattr(node.width, "column", None))
        info = lang_types.ENUM_INFO.get(node.name, {"values": [], "width": "i32"})
        low, high = lang_types.int_bounds(info["width"])
        by_value = {}
        for (member, line, column), value in zip(node.members, info["values"]):
            at = VarNode(member, line=line, column=column)
            if not low <= value <= high:
                self.report(f"the value of the member '{member}' ({value}) is outside the range of '{type_to_arabic(info['width'])}' ({low} to {high})",
                            at, hint="widen the enum (enum Name: i64) or make the value smaller.", length=len(member))
            elif value in by_value:
                self.report(f"the value {value} is repeated in the enum '{node.name}': the members '{by_value[value]}' and '{member}'", at,
                            hint="every member has a different value; a member with no value takes the previous one's value + 1.", length=len(member))
            by_value.setdefault(value, member)
        seen = set()
        for name, line, column in node.members:
            if name in seen:
                self.report(f"the member '{name}' is repeated in the enum '{node.name}'", VarNode(name, line=line, column=column),
                            length=len(name))
            seen.add(name)
        # الحمولة (0.15.0): تحليل أنواع الحقول وتسجيلها في ENUM_INFO
        if lang_types.is_tagged_union(node.name):
            if node.width is not None:
                self.report(f"the tagged union '{node.name}': a width is not given for a tagged union (its tag is always i64)",
                            node, length=len(str(node.width)), column=getattr(node.width, "column", None))
            resolved_payloads = []
            for (member, m_line, m_col), payload in zip(node.members, node.payloads):
                resolved_fields = []
                field_names_seen = set()
                for field_name, field_type_expr in payload:
                    at = VarNode(field_name, line=m_line, column=m_col)
                    if field_name in field_names_seen:
                        self.report(f"the field name '{field_name}' is repeated in the payload of the member '{member}'", at,
                                    length=len(field_name))
                    field_names_seen.add(field_name)
                    try:
                        ft = self.resolve_declared(field_type_expr, at)
                    except CompilerError as e:
                        self.errors.append(e)
                        ft = UNKNOWN
                    # لا تعداد موسوم بالقيمة (يجب استعمال مؤشر)
                    if (isinstance(ft, tuple) and ft[0] == "enum" and ft[1] == node.name
                            and not lang_types.is_tagged_union(ft[1])):
                        pass  # هذا التعداد البسيط
                    elif (isinstance(ft, tuple) and ft[0] == "enum" and ft[1] == node.name):
                        self.report(
                            f"the tagged union '{node.name}' does not name itself by value: use pointer[{node.name}]",
                            at, length=len(field_name))
                        ft = UNKNOWN
                    if ft != UNKNOWN:
                        resolved_fields.append((field_name, ft))
                resolved_payloads.append(resolved_fields)
            lang_types.ENUM_INFO[node.name]["payloads"] = resolved_payloads
        else:
            lang_types.ENUM_INFO[node.name]["payloads"] = [[] for _ in node.members]
        if node.implements:
            self.register_impl(("enum", node.name), node.implements, node, declared_here=True)
        return None

    def visit_GetFieldNode(self, node):
        member = self.enum_member(node)
        if member is not None:
            node.sem_enum_value = member
            return ("enum", member[0])
        obj_type = self.analyze_value(node.obj_expr)
        if obj_type == UNKNOWN:
            return UNKNOWN
        t = self._struct_field(node, obj_type)
        return value_type(t)                 # حقل بحجم ثابت يُقرأ عدداً أو كسراً

    def visit_SetFieldNode(self, node):
        obj_type = self.analyze_value(node.obj_expr)
        field_hint = None
        struct_type = obj_type[1] if is_pointer(obj_type) else obj_type
        if isinstance(struct_type, tuple) and struct_type[0] == "struct":
            names, types = self.struct_layout(struct_type)
            if node.field_name in names:
                field_hint = value_type(types[names.index(node.field_name)])
        val_type = self.analyze_expected(node.value_expr, field_hint)
        if UNKNOWN in (obj_type, val_type):
            return None
        field_type = value_type(self._struct_field(node, obj_type))
        self.check_assignable(
            field_type, val_type, node.value_expr,
            f"the value's type '{type_to_arabic(val_type)}' does not match the type of the field '{node.field_name}', which is '{type_to_arabic(field_type)}'",
            holder=("field", node.field_name),
        )
        return None

    # ------------------------------------------------------------- الدوال

    def visit_FuncDefNode(self, node):
        scope = self.current_scope
        if scope.contains_function(node.name):
            self.warn(
                f"the function '{node.name}' was defined again",
                node, hint="the newer definition will be used for the calls that follow it.",
                length=len(node.name),
            )
        if scope.contains_struct(node.name):
            self.report(f"the name '{node.name}' is already used for a struct", node, length=len(node.name))
        self.warn_builtin_name(node.name, node, "the function")
        if node.unsafe:
            self.forbid_when_no_unsafe("a danger function 'danger func'", node, length=3)
            self.note_unsafe_site("function", node)

        self.current_type_params = set(node.type_params)
        self.type_param_bindings = {}
        self.check_constraints_declared(node)
        param_specs = []
        seen = []
        for pname, ptype in node.params:
            if pname in seen:
                self.report(f"the parameter name '{pname}' is repeated in the function '{node.name}'", node)
            seen.append(pname)
            if not self.in_std_module():
                self.warn_type_name(pname, node, "the parameter")
            try:
                pcol = getattr(ptype, "column", None)
                spec = self.resolve_declared(ptype, node, column=pcol)
                if spec in ("void", "none"):
                    self.raise_error(
                        f"the type of the parameter '{pname}' cannot be '{type_to_arabic(spec)}'", node,
                        length=len(ptype), column=pcol,
                    )
            except CompilerError as e:
                self.errors.append(e)
                spec = UNKNOWN
            param_specs.append(spec)

        ret_type = UNKNOWN
        try:
            rcol = getattr(node.return_type, "column", None) or self.return_type_column(node)
            self.allow_fallible_type = True
            try:
                spec = self.resolve_declared(node.return_type, node, column=rcol)
            finally:
                self.allow_fallible_type = False
            if spec == "none":
                self.raise_error(
                    "the return type 'nil' is not supported; use 'void' for functions that return no value", node,
                    length=len(node.return_type), column=rcol,
                )
            ret_type = spec
        except CompilerError as e:
            self.errors.append(e)
        finally:
            self.current_type_params = set()
            self.type_param_bindings = {}

        info = {
            "node": node,
            "param_specs": param_specs,
            "ret_type": ret_type,
            "instances": {},
            "module": self.module.key if self.module is not None else None,     # الملف الذي عُرّفت فيه
        }
        scope.define_function(node.name, info)
        self.function_infos.append(info)

        if ret_type not in ("void", UNKNOWN, ("fallible", "void")) and not self.always_returns(node.body):
            self.warn(
                f"the function '{node.name}' may end without returning a value",
                node,
                hint="add 'return value' at the end of the function and on every path through the conditions.",
                length=len(node.name),
            )
        return None

    def visit_ExternFuncNode(self, node):
        """خارجي "m" داله جذر(س كسر) كسر باسم "sqrt": دالة من مكتبة C بتوقيع أنواعه أنواع C."""
        name = node.name
        if self.current_func is not None:
            self.raise_error("an 'extern' declaration is only at the top level of the file, not inside a function", node,
                             length=len("extern"))
        if not self.allow_ffi and not (self.module is not None and self.module.is_std):
            self.raise_error(
                "an 'extern' declaration is refused by the --no-ffi option", node,
                hint="extern functions are called without the compiler checking what they do; use the standard library's modules, or run without --no-ffi if you trust the program.",
                length=len("extern"),
            )
        scope = self.current_scope
        if scope.contains_function(name) or scope.contains_struct(name):
            self.raise_error(f"the name '{name}' is already defined", node, length=len("extern"))
        self.warn_builtin_name(name, node, "the function")

        def c_type(texpr, what, is_return):
            text = str(texpr)
            if text == "str_or_nil":
                self.raise_error("the type 'str_or_nil' was removed: write str?", node,
                                 hint="since 0.11.0 a string that may be NULL has the type str? in parameters and returns; and a str is never nil.",
                                 length=len(text), column=getattr(texpr, "column", None))
            if text in REMOVED_TYPE_NAMES:
                self.resolve_declared(texpr, node)      # E0456 (أو قبوله مؤقتاً في الترحيل)
                text = REMOVED_TYPE_NAMES[text]
            entry = None if getattr(texpr, "args", ()) and not getattr(texpr, "optional", False) \
                else EXTERN_TYPES.get(text)
            if getattr(texpr, "function", False) and not is_return:
                # استدعاء عكسي: داله(أنواع C) نوع_C — يُمرَّر إليه اسم دالة ميم مباشرة (مولّد الكود يلفّها بتوقيع C)
                *cparams, cret = texpr.args
                pspecs = [c_type(p, f"the parameter of the function passed in {what}", is_return=False) for p in cparams]
                rspec = c_type(cret, f"the return of the function passed in {what}", is_return=True)
                for (_, spec), written in zip(pspecs + [rspec], list(cparams) + [cret]):
                    if spec["c"] == "str" or (spec.get("nullable") or spec.get("owned")):
                        self.raise_error(
                            f"the type '{written}' in a function passed to C is not supported", node,
                            hint="the callback types: the integers with their widths, f64, f32, bool, raw_pointer, c_str, pointer[a C type], and void for the return. A str is passed as c_str.",
                            length=len(str(written)), column=getattr(written, "column", None))
                lang = ("func", tuple(t for t, _ in pspecs), rspec[0])
                entry = (lang, {"c": "fn", "params": [dict(sp, written=str(w)) for (_, sp), w in zip(pspecs, cparams)],
                                "ret": dict(rspec[1], written=str(cret)), "type": lang})
            if entry is None and getattr(texpr, "base", None) == "pointer":
                # مؤشر[هيكل_سي] ومؤشر[عدد32]...: العنوان يمرّ كما هو (C تقرأ وتكتب بتخطيطه)
                self.element_context += 1
                try:
                    target = self.resolve_declared(texpr, node)
                except CompilerError:
                    target = None
                finally:
                    self.element_context -= 1
                if target is not None and is_pointer(target) and self.is_c_type(target[1]):
                    entry = (target, {"c": "ptr", "type": target})
            bad = None
            base = getattr(texpr, "base", None)
            if entry is None and getattr(texpr, "fields", None) is not None:
                base, text = "()", str(texpr)       # الصف هيكل بلا اسم: القاعدة نفسها
            if entry is None and (base == "()" or (not getattr(texpr, "args", ()) and base
                                                    and self.current_scope.contains_struct(base))):
                # الهيكل بالقيمة (0.14.0، design-types-survey القرار 8): C تمرّره بقواعد ABI لا يكتبها المجمّع بعد
                # (هيكل {عدد32, عدد32} يعود في سجل واحد، فالتوقيع الساذج يعطي نتيجة خاطئة صامتة)؛ فخطأ واضح
                self.raise_error(
                    f"the struct '{text}' by value in {what} of the extern function '{name}': Meem does not pass structs to C by value",
                    node,
                    hint=f"pass a pointer to it: pointer[{text}], with a C layout (cstruct). And if a C function takes it or returns it by value, write it a small wrapper in C that takes a pointer and writes into it.",
                    length=len(text), column=getattr(texpr, "column", None),
                )
            if entry is None:
                bad = "is not passed to C"
            elif entry[1]["c"] == "void" and not is_return:
                bad = "for the return only"
            elif entry[1].get("owned") and not is_return:
                bad = "for the return only"
            if bad:
                self.raise_error(
                    f"the type '{text}' in {what} of the extern function '{name}': {bad}", node,
                    hint="the types of an extern function's signature: " + ", ".join(EXTERN_TYPES)
                         + ", and pointer[a C type] (cstruct, i32...)",
                    length=len(text), column=getattr(texpr, "column", None),
                )
            return entry

        seen, lang_types, c_params = [], [], []
        try:
            for pname, ptype in node.params:
                if pname in seen:
                    self.raise_error(f"the parameter name '{pname}' is repeated in the function '{name}'", node)
                seen.append(pname)
                lang_type, spec = c_type(ptype, f"the parameter '{pname}'", is_return=False)
                lang_types.append(lang_type)
                c_params.append(dict(spec, name=pname, written=str(ptype)))
            ret_lang, ret_spec = c_type(node.return_type, "the return type", is_return=True)
        except CompilerError:
            # التصريح المرفوض يبقى معرَّفاً بأنواع مجهولة: استدعاؤه لا يعطي «غير معرّف» أثراً للخطأ الأول (6.4)
            scope.define_function(name, {
                "node": node, "extern": True, "poisoned": True, "param_specs": [UNKNOWN] * len(node.params),
                "ret_type": UNKNOWN, "instances": {}, "module": self.module.key if self.module is not None else None,
            })
            raise
        # الشجرة المنوَّعة: توقيع C للمولّد
        node.sem_extern = {"params": c_params, "ret": dict(ret_spec, written=str(node.return_type)),
                           "param_types": tuple(lang_types), "ret_type": ret_lang}
        scope.define_function(name, {
            "node": node, "extern": True, "param_specs": lang_types, "ret_type": ret_lang, "instances": {},
            "module": self.module.key if self.module is not None else None,
        })
        return None

    def analyze_extern_call(self, node, info):
        name = node.name
        fnode = info["node"]
        if info.get("poisoned"):
            for a in node.args:
                self.analyze_value(a)
            return UNKNOWN
        specs = info["param_specs"]
        arg_types = [self.analyze_expected(a, spec) for a, spec in zip(node.args, list(specs) + [None] * len(node.args))]
        if len(node.args) != len(specs):
            sig = ", ".join(f"{p} {t}" for p, t in fnode.params)
            need = ("needs no arguments" if not specs else
                    "needs " + noun_phrase(len(specs), "argument"))
            got = ("none" if not node.args else
                   noun_phrase(len(node.args), "argument"))
            self.raise_error(
                f"the function '{name}' {need}, got {got}", node,
                hint=f"the declaration: extern func {NAME_DISPLAY.get(name, name)}({sig}) {fnode.return_type}",
                length=len(name),
            )
        for (pname, ptype), spec, at, arg in zip(fnode.params, specs, arg_types, node.args):
            if is_function_type(spec) and getattr(arg, "sem_function", None) is None:
                self.raise_error(
                    f"the parameter '{pname}' in the extern function '{name}' is a function C will call: pass the name of a defined function directly",
                    arg, hint="the compiler generates a C-signature wrapper for every function passed by name; a variable holding a function is not wrapped.")
            if spec == "u64" and at == "int":
                # الأطوال عدد64 ومعاملات size_t طبيعي64 (design-numerics القسم 3ب): يُفحص أنه غير سالب عند التمرير
                arg.sem_cast = "u64"
                continue
            if at != UNKNOWN and not is_assignable(spec, at):
                hint = "there is no automatic conversion from a fraction to an integer." if (spec == "int" and at == "float") else None
                self.raise_error(
                    f"the argument for the parameter '{pname}' in the extern function '{name}' must be of type '{type_to_arabic(spec)}' ({ptype}) but '{type_to_arabic(at)}' was passed",
                    arg, hint=hint,
                )
        return info["ret_type"]

    def always_returns(self, stmts):
        for s in stmts:
            if isinstance(s, ReturnNode) or self.is_noreturn_call(s):
                return True
            # كتلة خطر: تُنفَّذ دائماً، فإرجاعها إرجاع الدالة (كان تحذيراً كاذباً E0266)
            if isinstance(s, UnsafeBlockNode) and self.always_returns(s.body):
                return True
            if isinstance(s, IfNode) and s.else_body:
                if self.always_returns(s.body) and self.always_returns(s.else_body):
                    return True
            # حالات فيها الفرع الافتراضي (أو تذكر كل أعضاء تعداد) وكل فروعها تُرجع
            if isinstance(s, SwitchNode) and (any(c.is_default for c in s.cases) or self.covers_enum(s)
                                              or getattr(s, "sem_error_switch", False)):
                if all(self.always_returns(c.body) for c in s.cases):
                    return True
        return False

    def covers_enum(self, switch):
        """
        هل أنماط حالات كلها لتعداد واحد وتذكر كل أعضائه؟ (يُعرف من النص قبل التحليل)
        يقبل الشكلين: «لون.عضو» بلا حمولة، و«تعداد.عضو(ربط)» للاتحاد الموسوم (0.15.0)؛ وللمعمَّم
        يُقرأ اسم القالب فأعضاؤه هي أعضاء كل نسخه (0.17.0).
        """
        names, members = set(), set()
        for case in switch.cases:
            for p in case.patterns:
                if isinstance(p, TaggedUnionPatternNode):
                    names.add(p.enum_name)
                    members.add(p.member_name)
                elif isinstance(p, GetFieldNode) and isinstance(p.obj_expr, VarNode):
                    names.add(p.obj_expr.name)
                    members.add(p.field_name)
                else:
                    return False
        if len(names) != 1:
            return False
        enum = names.pop()
        all_members = lang_types.ENUMS.get(enum)
        if all_members is None:
            template = self.generic_enum_templates.get(enum)
            if template is None:
                return False
            all_members = [m for m, _line, _col in template["node"].members]
        return members >= set(all_members)

    def visit_DeferNode(self, node):
        """
        خاتمه جملة: الجملة تُحلَّل هنا في موضعها (أنواعها وأسماؤها كما هي الآن)، وتُنفَّذ عند الخروج من الكتلة.
        إسنادها لا يُعدّ إسناداً في هذا الموضع (لا يحدث إلا عند الخروج).
        """
        stmt = node.stmt
        if node.on_error and self.current_func is not None and not is_fallible(self.current_func["ret_type"]) \
                and self.current_func["ret_type"] != UNKNOWN:
            self.raise_error(
                f"'err_closure' in the function '{self.current_func['name']}', which does not return an error", node,
                length=len("err_closure"),
                hint="this function never leaves with an error; use closure, or make its return type !type.")
        if isinstance(stmt, AssignNode) and self.current_scope.lookup(stmt.var_name) is None:
            self.raise_error(
                f"the variable '{stmt.var_name}' is not defined: an assignment in 'closure' does not define a new variable", stmt,
                hint=f"define it before: {stmt.var_name} = ... and then closure {stmt.var_name} = ...", length=len(stmt.var_name),
            )
        if isinstance(stmt, CatchNode) and stmt.body is not None:
            # التنظيف يفشل فتُنفَّذ الكتلة؛ ولا يُخرج منها: الدالة تخرج أصلاً (0.11.0، القسم 2.4)
            for jump, word in self.jumps_in(stmt.body):
                self.report(f"an 'iferr' block in a 'closure' is not left with '{word}': the function is leaving already", jump,
                            hint="the block handles a failure of the cleanup (a print, or logging); the exit happens after it, on its own.", length=len(word))
        before = set(self.assigned)
        try:
            self.analyze_statement(stmt)
        finally:
            self.assigned = before
        self.defer_frames[-1].append((mentioned_names(stmt), node))
        return None

    @staticmethod
    def jumps_in(stmts):
        """ارجع وتوقف وتجاوز وجرّب في كتلة (لا في كتل والا متداخلة بأسمائها)."""
        found = []

        def walk(node):
            if isinstance(node, list):
                for n in node:
                    walk(n)
                return
            if isinstance(node, ReturnNode):
                found.append((node, "return"))
            elif isinstance(node, BreakNode):
                found.append((node, "stop"))
            elif isinstance(node, ContinueNode):
                found.append((node, "skip"))
            elif isinstance(node, TryNode):
                found.append((node, "try"))
            for value in getattr(node, "__dict__", {}).values():
                if isinstance(value, (list, ASTNode)):
                    walk(value)
        walk(stmts)
        return found

    def refers_to_memory(self, name):
        """قيمة المتغير تشير إلى ذاكرة قد تحررها الخاتمة أو تغيّرها (لا عدد ولا كسر ولا منطقي ولا رمز ولا نص)."""
        symbol = self.current_scope.lookup(name)
        return symbol is not None and symbol.type not in ("int", "float", "bool", "char", "str", UNKNOWN)

    def deferred_mention(self, name):
        """هل الاسم مذكور في خاتمه سابقة لم تُنفَّذ بعد (في كتلة جارية من الدالة الحالية)؟"""
        return any(name in names for frame in self.defer_frames for names, _ in frame)

    def visit_ReturnNode(self, node):
        func = self.current_func
        if func is None:
            if node.value_expr is not None:
                self.analyze_value(node.value_expr)
            self.raise_error(
                "'return' cannot be used outside a function", node,
                hint="to end the program it is enough for the statements to end; 'return' belongs to functions.", length=len("return"),
            )
        ret = func["ret_type"]
        if is_fallible(ret):
            return self.fallible_return(func, ret, node)
        if (isinstance(node.value_expr, VarNode) and self.deferred_mention(node.value_expr.name)
                and self.refers_to_memory(node.value_expr.name)):
            self.warn(
                f"'{node.value_expr.name}' is named in a 'closure' that runs after this return: it may return what you freed", node.value_expr,
                hint="a 'return' value is computed first and the closure runs after it. Return a copy, or leave the freeing to the caller.",
                length=len(node.value_expr.name),
            )
        if node.value_expr is None:
            if ret not in ("void", UNKNOWN):
                self.raise_error(
                    f"the function '{func['name']}' must return a value of type '{type_to_arabic(ret)}'", node,
                    hint="write:  return value", length=len("return"),
                )
            node.sem_ret_type = ret
            return None
        # النوع المتوقع للقيمة المرجعة: المصرّح به كاملاً، أو ما استُنتج من 'return' سابقة في هذه النسخة
        expected = func["node"].return_types.get(func["key"]) if isinstance(ret, tuple) and not is_optional(ret) else None
        if expected is None and isinstance(ret, tuple) and not is_optional(ret):
            expected = ret
        if expected is None and (ret in lang_types.NUMERIC_INFO or is_optional(ret)):
            expected = ret                          # الحرفية تتكيف مع نوع الإرجاع (ارجع 0 في دالة كسر64)
        vt = self.analyze_expected(node.value_expr, expected)
        if ret == "void":
            self.raise_error(
                f"the function '{func['name']}' is of type 'void' and cannot return a value", node,
                hint="change the return type in the function's definition, or drop the value after 'return'.", length=len("return"),
            )
        if ret == UNKNOWN or vt == UNKNOWN:
            return None
        if isinstance(ret, tuple) and not is_optional(ret):
            self.check_container_return(func, ret, vt, node)
            # الشجرة المنوَّعة: نوع إرجاع هذه النسخة من الدالة كما تحدّد عند هذه الجملة
            node.sem_ret_type = func["node"].return_types[func["key"]]
            return None
        self.check_assignable(
            ret, vt, node.value_expr,
            f"the returned value's type '{type_to_arabic(vt)}' does not match the declared return type '{type_to_arabic(ret)}' of the function '{func['name']}'",
        )
        node.sem_ret_type = ret
        return None

    def fallible_return(self, func, ret, node):
        """
        ارجع في دالة ترجع (ن, error?) — 0.19.0:
            return value, nil       نجاح بقيمة
            return value, err       فشل، والقيمة محفوظة كما كُتبت
            return err              فشل بلا قيمة (القيمة بتات صفرية)
            return                  في دالة ترجع error? وحده: نجاح
        """
        inner = ret[1]
        node.sem_ret_type = ret
        node.sem_error_return = False
        shape = (f"the shape is:  return value, nil   (success)   or   return value, err   (failure)"
                 if inner not in ("void", UNKNOWN) else
                 "the shape is:  return nil   (success)   or   return err   (failure), or 'return' alone for success")
        if node.error_expr is not None:
            # ارجع قيمة, خطأ: آخر العناصر هو الخطأ
            et = self.analyze_expected(node.error_expr, ("opt", "error"))
            if et not in ("error", "none", ("opt", "error"), UNKNOWN):
                self.raise_error(
                    f"the last value of 'return' in a function that may fail is the error, but the type "
                    f"'{type_to_arabic(et)}' was found", node.error_expr, hint=shape)
            node.sem_error_return = et in ("error", ("opt", "error"))
            if node.sem_error_return:
                source, restrict = self.returned_error_source(node.error_expr)
                self.contribute_error(source, restrict, node.error_expr)
            if inner in ("void", UNKNOWN):
                if node.value_expr is not None:
                    self.raise_error(
                        f"the function '{func['name']}' returns 'error?' alone, so there is no value before the error",
                        node.value_expr, hint="write:  return nil   or   return err")
                return None
            if node.value_expr is None:
                self.raise_error(
                    f"the function '{func['name']}' returns a value and an error: the value is missing", node,
                    hint=shape, length=len("return"))
            vt = self.analyze_expected(node.value_expr, inner)
            if UNKNOWN not in (inner, vt):
                if isinstance(inner, tuple) and not is_pointer(inner) and not is_optional(inner):
                    if not spec_matches(inner, vt):
                        self.raise_error(
                            f"the returned value's type '{type_to_arabic(vt)}' does not match "
                            f"'{type_to_arabic(inner)}' in the return type of the function '{func['name']}'",
                            node.value_expr)
                else:
                    self.check_assignable(
                        inner, vt, node.value_expr,
                        f"the returned value's type '{type_to_arabic(vt)}' does not match "
                        f"'{type_to_arabic(inner)}' in the return type of the function '{func['name']}'")
            return None
        if node.value_expr is None:
            if inner not in ("void", UNKNOWN):
                self.raise_error(
                    f"the function '{func['name']}' returns a value and an error", node,
                    hint=shape, length=len("return"))
            return None
        vt = self.analyze_expected(node.value_expr, inner if inner not in ("void", UNKNOWN) else None)
        if vt in ("error", "none", ("opt", "error")):
            # «return err» وحده: الخطأ يمرّ والقيمة بتات صفرية (0.19.0)
            node.sem_error_return = vt in ("error", ("opt", "error"))
            if node.sem_error_return:
                source, restrict = self.returned_error_source(node.value_expr)
                self.contribute_error(source, restrict, node.value_expr)
            node.error_expr, node.value_expr = node.value_expr, None
            return None
        if inner not in ("void", UNKNOWN):
            self.raise_error(
                f"the function '{func['name']}' may fail, so 'return' names the error too", node.value_expr,
                hint=shape)
        if inner == "void":
            self.raise_error(
                f"the function '{func['name']}' returns '!void': either 'return' alone or 'return error.name'", node.value_expr,
                hint="drop the value after 'return', or change the return type (!i64, say).")
        if UNKNOWN not in (inner, vt):
            if isinstance(inner, tuple) and not is_pointer(inner) and not is_optional(inner):
                if not spec_matches(inner, vt):
                    self.raise_error(
                        f"the returned value's type '{type_to_arabic(vt)}' does not match '{type_to_arabic(inner)}' in the return type '!{type_to_arabic(inner)}' of the function '{func['name']}'", node.value_expr)
            else:
                self.check_assignable(
                    inner, vt, node.value_expr,
                    f"the returned value's type '{type_to_arabic(vt)}' does not match '{type_to_arabic(inner)}' in the return type '!{type_to_arabic(inner)}' of the function '{func['name']}'")
        return None

    # ---------------------------------------------------------------- الأخطاء (docs/errors-design.md)
    def visit_ErrorSetNode(self, node):
        if self.current_func is not None:
            self.raise_error("'errors:' is only at the top level of the file", node, length=len("errors"))
        seen = set()
        for name, line, column in node.names:
            at = ErrorValueNode(name, line=line, column=column)
            if name in STANDARD_ERRORS:
                self.report(f"the error '{name}' is from the standard set: it is not defined again", at, length=len(name),
                            hint="use it directly: error." + name)
            elif name in seen:
                self.report(f"the error '{name}' is repeated in 'errors:'", at, length=len(name))
            seen.add(name)
        return None

    def visit_ErrorValueNode(self, node):
        if node.name not in lang_types.ERROR_NAMES:
            self.raise_error(
                f"the error '{node.name}' is not defined", node, length=len("error.") + len(node.name),
                hint=did_you_mean(node.name, lang_types.ERROR_NAMES,
                                  extra="define the program's errors in a block:  errors:  then one name per line"),
            )
        node.sem_error_code = lang_types.ERROR_NAMES.index(node.name) + 1
        return "error"

    def visit_TryNode(self, node):
        t = self.analyze(node.expr)
        func = self.current_func
        if func is not None and not is_fallible(func["ret_type"]) and func["ret_type"] != UNKNOWN:
            self.raise_error(
                f"'try' in the function '{func['name']}', which does not return an error (its type is '{type_to_arabic(func['ret_type'])}')",
                node, length=len("try"),
                hint=f"make its return type '!{type_to_arabic(func['ret_type'])}' so the error passes to its caller, or handle it here with iferr: expression iferr fallback",
            )
        if t == UNKNOWN:
            return UNKNOWN
        if not is_fallible(t):
            self.raise_error(f"'try' on an expression that cannot fail (its type is '{type_to_arabic(t)}')", node, length=len("try"),
                             hint="drop the 'try': it is only for expressions of type !T.")
        self.contribute_error(self.error_source(node.expr), None, node)
        return t[1]

    def visit_ErrorContextNode(self, node):
        """خطأ.اسم بسبب خ مع قيم (0.11.0، docs/design-0.11.md القسم 2.1): قيمة خطأ بسياق."""
        t = self.analyze_value(node.expr)
        if t not in ("error", UNKNOWN):
            self.raise_error(f"'with' and 'from' follow an error value, but '{type_to_arabic(t)}' was found", node,
                             hint="the form is:  return error.name from e with \"detail\", value", length=3)
        if node.cause is not None:
            ct = self.analyze_value(node.cause)
            if ct not in ("error", UNKNOWN):
                self.raise_error(f"'from' takes a value of type 'error' but '{type_to_arabic(ct)}' was found", node.cause,
                                 hint="the cause is an earlier error: \"e\" in  f() iferr e:")
        for value in node.values:
            vt = self.analyze_value(value)
            if vt not in (UNKNOWN, "str", "int", "float", "bool", "char", "error") and not is_enum(vt):
                self.raise_error(
                    f"'with' takes single values (a str, an integer, a fraction, a bool, a char, an enum, an error) but '{type_to_arabic(vt)}' was found",
                    value, hint=self.optional_hint(vt) or "attach an item or a field of it, or its length.")
        return "error"

    def visit_CatchNode(self, node):
        t = self.analyze(node.expr)
        if t != UNKNOWN and not is_fallible(t) and not is_optional(t):
            self.raise_error(f"'iferr' after an expression that cannot fail and is never nil (its type is '{type_to_arabic(t)}')", node,
                             length=len("iferr"),
                             hint="drop the 'iferr' and what follows it: it is only for expressions of type !T and T?.")
        node.sem_optional = is_optional(t)      # ن؟ والا بديل: القيمة أو البديل إن كانت لاشيء (القسم 14.1)
        if node.sem_optional and node.body is not None and node.name is not None:
            self.raise_error(f"an optional value holds no error to name '{node.name}'", node, length=len("iferr"),
                             hint="write the block with no name:  x iferr:  then the fallback or a jump")
        inner = t[1] if (is_fallible(t) or is_optional(t)) else UNKNOWN
        node.sem_inner = inner
        if node.ignore:
            if not getattr(node, "sem_statement", False):
                self.raise_error("'iferr _' in a statement of its own: no fallback value is given", node, length=len("iferr"),
                                 hint="for an expression whose result is expected write a fallback: expression iferr value")
            return inner
        if node.body is None:
            if inner == "void":
                self.raise_error("'iferr value' on a '!void' expression, which has no result", node, length=len("iferr"),
                                 hint="handle it with a block: expression iferr e: then what to do on the error")
            ft = self.analyze_expected(node.fallback, inner if inner != UNKNOWN else None)
            if UNKNOWN not in (inner, ft):
                self.check_assignable(inner, ft, node.fallback,
                                      f"the fallback value is of type '{type_to_arabic(ft)}' and the expression returns '{type_to_arabic(inner)}' on success")
            return inner
        if node.name is not None:
            existing = self.current_scope.lookup(node.name)
            if existing is not None and existing.type not in ("error", UNKNOWN):
                self.raise_error(f"'{node.name}' is a variable of type '{type_to_arabic(existing.type)}': it does not hold the error",
                                 node, hint="pick another name for the error after 'iferr'.")
            if existing is None:
                self.current_scope.define(node.name, Symbol(node.name, "error"))
            self.assigned.add(node.name)
        needs_value = not getattr(node, "sem_statement", False) and inner not in ("void", UNKNOWN)
        if needs_value:
            self.mark_yield_candidates(node.body)
        bindings = dict(self.error_bindings[-1])
        if node.name is not None and not node.sem_optional:
            bindings[node.name] = (self.error_source(node.expr), None, self.describe_call(node.expr))
        self.error_bindings.append(bindings)
        try:
            self.analyze_block(node.body)
        finally:
            self.error_bindings.pop()
        if needs_value and not self.yields_on_every_path(node.body, inner):
            self.raise_error(
                f"an 'iferr' block is expected to give a value of type '{type_to_arabic(inner)}'", node, length=len("iferr"),
                hint="make the last line of every path in the block the fallback value (or return or stop or skip). For example:  n = parse(some_text, i64) iferr e: print(\"not a number\") 0",
            )
        return inner

    @staticmethod
    def _branches(stmt):
        if isinstance(stmt, IfNode):
            return [stmt.body, stmt.else_body]
        if isinstance(stmt, SwitchNode):
            return [c.body for c in stmt.cases]
        return None

    def mark_yield_candidates(self, stmts):
        """آخر سطر في كل مسار قد يكون قيمة البديل: لا يُحذَّر منه «لا يؤدي عملاً»."""
        if not stmts:
            return
        last = stmts[-1]
        last.sem_yield_candidate = True
        for branch in self._branches(last) or ():
            self.mark_yield_candidates(branch)

    def yields_on_every_path(self, stmts, inner):
        """كل مسار ينتهي بقفز أو بتعبير من نوع inner (يُعلَّم sem_yield ليولّده المولّد قيمةً للبديل)."""
        if not stmts:
            return False
        last = stmts[-1]
        if isinstance(last, (ReturnNode, BreakNode, ContinueNode)) or self.is_noreturn_call(last):
            return True
        if isinstance(last, IfNode):
            return bool(last.else_body) and all(self.yields_on_every_path(b, inner) for b in self._branches(last))
        if isinstance(last, SwitchNode):
            # بلا حاله _: التعداد المكتمل، أو خطأ مجموعته معروفة (اكتماله يُفحص بعد التحليل، E0449)
            complete = any(c.is_default for c in last.cases) or getattr(last, "sem_error_switch", False)
            return complete and all(self.yields_on_every_path(b, inner) for b in self._branches(last))
        vt = getattr(last, "sem_type", None)
        if vt is None or vt == "void" or isinstance(last, (AssignNode, AugAssignNode, CatchNode)):
            return False
        if vt != inner and self.literal_value(last) is not None and self.adapt_literal(last, inner):
            vt = inner                              # الحرفية تتكيف مع نوع التعبير (حلل(ن, بايت) والا خ: ... 0)
        if vt != UNKNOWN and not is_assignable(inner, vt) and not spec_matches(inner, vt):
            self.raise_error(f"the fallback value is of type '{type_to_arabic(vt)}' and the expression returns '{type_to_arabic(inner)}'",
                             last)
        last.sem_yield = inner
        return True

    def check_container_return(self, func, spec, vt, node):
        """دالة معلنة بإرجاع حاوية/هيكل: نوعها الدقيق يُحدَّد من أول 'return' ويجب أن يتفق الباقي معه."""
        name = func["name"]
        if is_pointer(spec) and vt == "none":
            vt = spec                   # ارجع لاشيء من دالة ترجع مؤشراً
        if not self.matches_kind(spec, vt):
            self.raise_error(
                f"the returned value's type '{type_to_arabic(vt)}' does not match the declared return type '{type_to_arabic(spec)}' of the function '{name}'",
                node.value_expr, hint=self.struct_mismatch_hint(spec, vt),
            )
        known = func["node"].return_types.get(func["key"])
        if known is None:
            func["node"].return_types[func["key"]] = vt
        elif known != vt and is_concrete(spec):
            self.raise_error(
                f"the returned value's type '{type_to_arabic(vt)}' does not match the declared return type '{type_to_arabic(spec)}' of the function '{name}'",
                node.value_expr,
            )
        elif known != vt:
            self.raise_error(
                f"the function '{name}' returns '{type_to_arabic(known)}' in one place and '{type_to_arabic(vt)}' in another",
                node.value_expr,
                hint="the function must return the same type on every path; declaring the item type settles it, like: list[str].",
            )

    def apply_std_dispatch(self, node):
        """
        ملفات.اغلق(ك) و ملفات.اكتب(ك, قيم...) (0.14.0): دالة وحدة قياسية واحدة لعدة أنواع، بلا تحميل في اللغة.
        الاسم ونوع الوسيط الأول يختاران تنفيذها في الوحدة؛ والقيم بعد الأول في «*join» تُدمج نصاً واحداً بـ دمج_نصوص.
        """
        from .modules import STD_DISPATCH, SEPARATOR
        member, internal = node.std_dispatch
        node.std_dispatch = None
        module = next(m for m, table in STD_DISPATCH.items() if member in table)
        rule = STD_DISPATCH[module][member]
        if rule == "*join":
            rest = node.args[1:]
            if len(rest) == 1 and isinstance(rest[0], StringNode):
                return
            if rest:
                joined = FuncCallNode("concat", rest, line=rest[0].line, column=rest[0].column)
                node.args = node.args[:1] + [joined]
                node.arg_names = node.arg_names[:1] + [None]
            return
        if not node.args:
            return
        first = self.analyze_value(node.args[0])
        if isinstance(first, tuple) and first and first[0] == "struct":
            short = first[1].rsplit(SEPARATOR, 1)[-1]
            if short in rule:
                node.name = internal(rule[short])

    def visit_FuncCallNode(self, node):
        if getattr(node, "std_dispatch", None):
            self.apply_std_dispatch(node)
        name = node.name
        scope = self.current_scope
        internal = BUILTINS.get(name)
        if internal is not None and internal.internal and not internal.removed \
                and not (self.module is not None and self.module.is_std):
            # دالة داخلية للمكتبة القياسية: لبرنامج المستخدم اسم غير معرّف
            self.raise_error(f"the function '{name}' is not defined", node, length=len(name),
                             hint="names starting with an underscore are internal to the standard library; import the module and use its functions.")
        is_builtin = resolve_builtin(name, scope) is not None
        named = next((i for i, n in enumerate(node.arg_names) if n is not None), None)
        if named is not None and (is_builtin or not (scope.contains_struct(name)
                                                     or name in self.generic_struct_templates)):
            for a in node.args:
                self.analyze_value(a)
            self.raise_error(
                f"named values (name = value) are only for building structs, and '{name}' is not a struct",
                self.arg_name_node(node, named),
                hint="pass the arguments in order, or use '==' if you meant a comparison.",
                length=len(node.arg_names[named]),
            )
        if is_builtin and name in ("list_of", "copy") and len(node.args) == 2:
            self.mark_built_in_allocator(node.args[0])
        if is_builtin:
            if self.is_new_call(node):
                return self.analyze_new(node)
            return self.analyze_builtin(node)
        if name in lang_types.ENUMS and not scope.contains_struct(name) and scope.lookup(name) is None:
            # لون(ن): من رقم العضو إلى العضو، !لون (خارج الأعضاء خطأ.خارج_المدى)
            if len(node.args) != 1:
                self.raise_error(f"'{name}(...)' takes the member's number only", node, length=len(name))
            at = self.analyze_value(node.args[0])
            if at not in ("int", UNKNOWN):
                self.raise_error(f"'{name}(...)' takes a number (the member's number from 0), not '{type_to_arabic(at)}'", node.args[0])
            node.sem_enum_conversion = name
            return ("fallible", ("enum", name))
        if name in self.generic_struct_templates and scope.lookup(name) is None:
            # بناء هيكل معمَّم بالاستنتاج: زوج("عمر", 31) (0.16.0)
            return self.analyze_generic_struct_init(node, name, node.args)
        if scope.contains_struct(name):
            t = self.analyze_struct_init(node, name, node.args)
            return t
        if scope.contains_function(name):
            t = self.analyze_call(node)
            return t

        symbol = scope.lookup(name)
        if symbol is not None and symbol.type == UNKNOWN:
            # متغير رُفض نوعه أو قيمته: الخطأ الأول بُلّغ، فلا «متغير وليس دالة» أثراً له (6.4)
            for a in node.args:
                self.analyze_value(a)
            return UNKNOWN
        if symbol is not None and is_function_type(symbol.type):
            self.lookup_variable(name, node)
            return self.analyze_indirect_call(node, symbol.type)

        for a in node.args:
            self.analyze_value(a)

        if scope.lookup(name):
            self.raise_error(
                f"'{name}' is a variable, not a function", node,
                hint="brackets () are only used to call functions.", length=len(name),
            )
        self.raise_if_shadowing_definition_comes_later(name, node)
        hint = self.other_module_hint(name, callable_wanted=True) or did_you_mean(
            name, self.callable_names(),
            extra="define the function with 'func' before calling it (its definition must appear in the file before the first call).",
        )
        self.raise_error(f"the function or struct '{name}' is not defined", node, hint=hint, length=len(name))

    def raise_if_shadowing_definition_comes_later(self, name, node):
        """
        الاسم معرَّف في هذا الملف بعد موضع استعماله، وتعريفه يحجب اسماً مستورداً في الملف كله: «غير معرّف»
        وحدها تضلّل (الاسم موجود في الوحدة المستوردة)، فتُشرح القاعدة ويُقترح الاسم المؤهَّل.
        """
        if self.module is None:
            return
        written = name.rsplit(".", 1)[-1] if not self.module.is_main else name
        if written not in self.module.local_defs:
            return
        providers = {}
        for _n, imported, alias in self.module.imports:
            if imported.exports(written):
                providers.setdefault(imported.key, (imported, alias))
        if not providers:
            return
        definition = self.module.functions.get(written) or self.module.structs.get(written)
        where = f" on line {definition.line}" if definition is not None else " in this file"
        imported, alias = next(iter(providers.values()))
        error = self.make_error(
            f"your definition of '{written}'{where} shadows '{written}' imported from '{imported.name}' in the whole file, and it is not defined yet at this line", node,
            hint=f"write it qualified to call the imported one: {alias}.{written}, or move your definition before this line.",
            length=len(written),
        )
        if definition is not None:
            error.related = [related_position("shadowing_definition", definition.line, definition.column,
                                              file=error.file, path=error.path)]
        raise error

    def warn_type_name(self, name, node, what):
        """
        متغير أو معامل باسم نوع أو دالة (0.14.0، design-types-survey 1.6؛ Q2 لـ0.16.0): أسماء الأنواع والدوال
        ليست محجوزة، لكن الاسم المشترك يلتبس على القارئ. يبقى مقبولاً (لا كسر)، ويحذَّر.
        """
        if name in ARABIC_TYPES or name in lang_types.TYPE_ALIASES:
            kind = "the builtin type"
            hint = f"the same name as a type and as a value confuses the reader; give it a name that says what is in it (like {name}_now)."
        elif self.current_scope.contains_struct(name):
            kind = "the struct"
            hint = f"the same name as a type and as a value confuses the reader; give it a name that says what is in it (like {name}_now)."
        elif name in lang_types.ENUMS:
            kind = "the enum"
            hint = f"the same name as a type and as a value confuses the reader; give it a name that says what is in it (like {name}_now)."
        elif self.current_scope.contains_function(name):
            kind = "the function"
            hint = f"the variable shadows the function '{name}'; give it a name that says what is in it (like {name}_value)."
        else:
            return
        self.warn(f"{what} '{name}' named after {kind} '{name}'", node,
                  hint=hint, length=len(name))

    def warn_builtin_name(self, name, node, what):
        builtin = BUILTINS.get(name)
        if builtin is None:
            return
        if builtin.keyword:
            self.warn(
                f"the name '{name}' is reserved for a builtin", node,
                hint=f"the call {name}(...) will always use the builtin; pick another name.",
            )
        else:
            verb = "shadows" if what == "the function" else "shadows"
            # مدمجة أُضيفت بعد 0.7.0: برنامج كان صحيحاً مع --strict يبقى صحيحاً (التحذير استشاري)
            advisory = getattr(builtin, "shadow_advisory", False)
            hint = f"after this definition the builtin '{name}' will not be available."
            if advisory:
                hint += " (an advisory warning with --strict: the builtin is newer than your program, and it does not stop the run.)"
            if self.warn(f"{what} '{name}' {verb} the builtin with the same name", node, hint=hint) and advisory:
                self.warnings[-1].advisory = True

    def analyze_builtin(self, node, in_loop_header=False):
        """فحص موحّد لاستدعاء دالة مدمجة: عدد الوسائط ثم أنواعها (حسب الجدول)."""
        name = node.name
        builtin = BUILTINS[name]
        if builtin.joins_args:
            arg_types = [self.analyze_joined_arg(node, a, i) for i, a in enumerate(node.args, 1)]
        else:
            arg_types = []
            for i, a in enumerate(node.args):
                if i in builtin.type_args:
                    arg_types.append(("type", self.type_argument(a, node)))
                else:
                    arg_types.append(self.analyze_expected(a, builtin.expected_arg(i, arg_types)))
        # --no-unsafe يمنع «خطر» وحدها: جديد وحرر ومحتوى عمليات عادية بالمخصص (docs/manual-memory.md، القسم 3)
        if builtin.special in ("new", "deref", "free") and not self.in_std_module():
            if self.advise_manual:
                self.warn_advisory(
                    f"'{name}' is manual memory: a double free and use after free are only caught with --debug-mem", node,
                    hint="an advisory warning with --strict: it does not stop the run.", length=len(name),
                )

        count = len(node.args)
        if builtin.takes_allocator and arg_types and arg_types[-1] == "allocator":
            # مدمجة تبني نصاً: المخصص الأخير اختياري (القرار 1)، ويُعرف بنوعه
            node.sem_allocator_last = True
            arg_types = arg_types[:-1]
            count -= 1
        elif builtin.takes_allocator or (getattr(builtin, "type_args", ()) == (0,) and builtin.max_args == 3
                                         and name in ("alloc", "try_alloc", "alloc_raw") and count == 2) \
                or (builtin.special == "free" and count == 1):
            self.no_default_error(f"'{name}' with no allocator allocates from the default one (or frees to it)", node,
                                  hint=f"pass the allocator last: {name}(..., a).", length=len(name))
        lo, hi = builtin.min_args, builtin.max_args
        if count < lo or (hi is not None and count > hi):
            if hi is None:
                need = "needs at least " + noun_phrase(lo, "argument")
            elif lo == hi:
                need = ("needs no arguments" if lo == 0 else
                        "needs " + noun_phrase(lo, "argument"))
            elif lo == 0:
                need = "takes at most " + noun_phrase(hi, "argument")
            else:
                need = f"needs {lo} to {hi} arguments"
            got = ("none" if count == 0 else
                   noun_phrase(count, "argument"))
            self.raise_error(
                f"'{name}' {need}, got {got}", node,
                hint=f"the form is: {builtin.usage}", length=len(name),
            )

        if not getattr(builtin, "accepts_optional", False):
            for index, (arg_t, arg) in enumerate(zip(arg_types, node.args)):
                if is_optional(arg_t):
                    self.raise_error(
                        f"argument number {index + 1} to '{name}' is of type '{type_to_arabic(arg_t)}' and may be nil", arg,
                        hint=self.optional_hint(arg_t))
        if UNKNOWN not in arg_types:
            builtin.check(self, node, arg_types)
        if builtin.loop_only and not in_loop_header:
            self.raise_error(
                f"'{name}' is only used in the head of a 'for' loop", node,
                hint=f"the form is: {builtin.usage}", length=len(name),
            )
        result = builtin.result_type(arg_types) if UNKNOWN not in arg_types else builtin.returns
        return result

    def analyze_joined_arg(self, call, arg, position):
        """وسيط لدالة مدمجة تدمج وسائطها (اطبع، اقرأ): خطؤه يذكر رقم الوسيط."""
        t = self.analyze(arg)
        if is_fallible(t):
            self.fallible_misuse(arg, t)
        if t == "void":
            fname = arg.name if isinstance(arg, FuncCallNode) else None
            what = f"the function '{fname}' is of type 'void' and returns no value" if fname else "this expression produces no value"
            self.raise_error(
                f"argument number {position} to '{call.name}' cannot be printed: {what}",
                arg,
                hint="call it on a line of its own before this line, or change its return type if you want to print its result.",
                length=len(fname) if fname else 1,
            )
        return t

    def analyze_call(self, node):
        name = node.name
        info = self.current_scope.get_function(name)
        if info.get("extern"):
            return self.analyze_extern_call(node, info)
        fnode = info["node"]
        params = fnode.params
        if (len(node.args) == len(params) - 1 and info["param_specs"] and info["param_specs"][-1] == "allocator"):
            # معامل المخصص الأخير متروك: يُمرَّر الافتراضي (القرار 1 في docs/manual-memory.md)
            self.no_default_error(f"the last allocator argument to '{name}' is left out", node,
                                  hint=f"pass the allocator last: {name}(..., a).", length=len(name))
            node.args.append(DefaultAllocatorNode(line=node.line, column=node.column))
            node.arg_names.append(None)
            if getattr(node, "arg_name_positions", None) is not None:
                node.arg_name_positions.append(None)
        if fnode.unsafe:
            self.require_unsafe(f"calling the danger function '{name}'", node, length=len(name))

        specs = list(info["param_specs"]) + [None] * len(node.args)
        arg_types = [self.analyze_expected(a, spec) for a, spec in zip(node.args, specs)]

        if len(node.args) != len(params):
            sig = ", ".join(f"{p} {t}" for p, t in params)
            need = ("needs no arguments" if not params else
                    "needs " + noun_phrase(len(params), "argument"))
            got = ("none" if not node.args else
                   noun_phrase(len(node.args), "argument"))
            self.raise_error(
                f"the function '{name}' {need}, got {got}", node,
                hint=f"the definition: func {NAME_DISPLAY.get(name, name)}({sig}) {fnode.return_type}", length=len(name),
            )

        resolved = []
        for (pname, ptype), spec, at, arg in zip(params, info["param_specs"], arg_types, node.args):
            if at == UNKNOWN or spec == UNKNOWN:
                resolved.append(at if spec == UNKNOWN else spec)
                continue
            if isinstance(spec, tuple) and not is_optional(spec):
                if not self.matches_kind(spec, at):
                    self.raise_error(
                        f"the argument for the parameter '{pname}' in the function '{name}' must be of type '{type_to_arabic(spec)}' but '{type_to_arabic(at)}' was passed",
                        arg, hint=self.struct_mismatch_hint(spec, at) or self.pointer_mismatch_hint(spec, at),
                    )
                # المعمَّم: المواصفة فيها معامل نوع أو نسخة لم تكتمل، فنوع هذه النسخة هو الفعلي
                keep_spec = is_pointer(spec) and is_concrete(spec)
                resolved.append(spec if keep_spec else at)
            else:
                if not is_assignable(spec, at):
                    hint = "there is no automatic conversion from a fraction to an integer." if (spec == "int" and at == "float") else None
                    self.raise_error(
                        f"the argument for the parameter '{pname}' in the function '{name}' must be of type '{type_to_arabic(spec)}' but '{type_to_arabic(at)}' was passed",
                        arg, hint=hint,
                    )
                resolved.append(spec)

        ret_spec = info["ret_type"]
        if UNKNOWN in resolved or ret_spec == UNKNOWN:
            return UNKNOWN if isinstance(ret_spec, tuple) and not is_optional(ret_spec) else ret_spec

        key = tuple(resolved)
        # القيد على معامل النوع (0.17.0): النوع الملموس في هذا الاستدعاء يحقق سمات القيد، وإلا خطأ بموضعه
        self.check_type_constraints(info, resolved, node, name)
        # الشجرة المنوَّعة: نسخة الدالة التي يستدعيها هذا الموضع (أنواع معاملاتها بعد التحويل)
        node.sem_instance = key
        self.instantiate(info, key, node)
        # الدالة المعمَّمة: نوع الإرجاع المكتوب بمعاملات النوع (ن، ن؟، !ن، قائمة[ن]) يصير نوع هذه النسخة
        ret_spec = self.instance_return_type(info, resolved, node)
        if not isinstance(ret_spec, tuple) or is_optional(ret_spec):
            return ret_spec

        concrete = fnode.return_types.get(key)
        if concrete is None:
            if info["instances"][key] == "analyzing":
                self.raise_error(
                    f"could not settle what the function '{name}' returns at this recursive call", node,
                    hint="put the stopping case (a return with a direct value) before the recursive call inside the function.",
                    length=len(name),
                )
            return UNKNOWN
        return concrete

    def check_type_constraints(self, info, param_types, node, name):
        """
        القيد `[ن يحقق قابل_للمقارنة]`: النوع الذي حلّ محل ن في هذا الاستدعاء يحقق السمة، وإلا
        الخطأ عند الاستدعاء بسلسلته (design-generics 10، المثال 2).
        """
        constraints = getattr(info["node"], "type_constraints", None)
        if not constraints:
            return
        bindings = {}
        for spec, actual in zip(info["param_specs"], param_types):
            unify_type_params(spec, actual, bindings)
        for param, traits in constraints.items():
            actual = bindings.get(param)
            if actual is None or actual == UNKNOWN:
                continue
            missing = lang_types.missing_traits(actual, traits)
            if not missing:
                continue
            shown = type_to_arabic(actual)
            written = type_to_source(actual) or shown
            self.raise_error(
                f"'{written}' does not implement '{missing[0]}', which '{name}' requires", node, length=len(name),
                hint=f"declare the implementation in the type's definition:  struct {written} impl {missing[0]}:  then define the trait's functions, or leave them to be derived in field order.")

    def instance_return_type(self, info, param_types, node):
        """
        نوع إرجاع نسخة دالة معمَّمة: معاملات النوع في النوع المعلن تُستبدل بأنواع وسائط هذه النسخة
        (design-generics 8). يرجع النوع المعلن كما هو لدالة بلا معاملات نوع.
        """
        declared = info["ret_type"]
        if not getattr(info["node"], "type_params", None):
            return declared
        bindings = {}
        for spec, actual in zip(info["param_specs"], param_types):
            unify_type_params(spec, actual, bindings)
        if not bindings:
            return declared
        return self.finalize_generic(substitute_type_params(declared, bindings), node)

    def instantiate(self, info, key, node):
        """يحلّل نسخة الدالة لهذه الأنواع إن لم تُحلَّل بعد (لاستدعاء، أو لأخذ الدالة قيمة)."""
        fnode, name = info["node"], info["node"].name
        # فحص «لا تُرجع قيمة» بنوع إرجاع هذه النسخة: المعمَّمة المعلنة 'ن' نوعها هنا ملموس
        ret_spec = self.instance_return_type(info, list(key), node)
        if key in info["instances"]:
            return
        info["instances"][key] = "analyzing"
        errors_before = len(self.errors)
        self.analyze_function_body(info, list(key))
        self.blame_call_site(info, node, errors_before)
        info["instances"][key] = "done"
        if (isinstance(ret_spec, tuple) and not is_optional(ret_spec) and key not in fnode.return_types
                and len(self.errors) == errors_before):
            self.report(
                f"the function '{name}' is declared with the return type '{type_to_arabic(ret_spec)}' but it returns no value",
                fnode, hint="add 'return value' inside the function.", length=len(name),
            )

    def function_value(self, node):
        """اسم دالة بلا أقواس: مؤشر دالة بنوع توقيعها المعلن (docs/low-level.md)."""
        name = node.name
        info = self.current_scope.get_function(name)
        if info.get("extern"):
            self.raise_error(
                f"the extern function '{name}' cannot be taken as a value", node, length=len(name),
                hint=f"define a Meem function that calls it and take that one as a value:  func wrapper(...) ...:  return {name}(...)",
            )
        fnode = info["node"]
        if fnode.unsafe:
            self.require_unsafe(f"taking the danger function '{name}' as a value", node, length=len(name))
        specs, ret = tuple(info["param_specs"]), info["ret_type"]
        # دالة ترجع !ن تُؤخذ قيمة منذ 0.14.0 (design-0.11 القسم 2.5)، ونوعها داله(...) !ن: المطابقة في الفشل تامة
        if UNKNOWN in specs or ret == UNKNOWN:
            return UNKNOWN
        if not all(is_concrete(t) for t in specs) or not is_concrete(ret):
            self.raise_error(
                f"the function '{name}' cannot be taken as a value: its parameter or return types are not fully specified", node,
                hint="a function pointer is one instance with fixed types: write the types in full (list[i64], not list).",
                length=len(name),
            )
        self.instantiate(info, specs, node)
        node.sem_function = (name, specs)
        return ("func", specs, ret)

    def analyze_indirect_call(self, node, ftype, name=None):
        """استدعاء عبر متغير من نوع داله(...)، أو عبر تعبير (CallExprNode، name نصّه للرسائل)."""
        name = name or node.name
        params, ret = ftype[1], ftype[2]
        arg_types = [self.analyze_expected(a, p) for a, p in zip(node.args, list(params) + [None] * len(node.args))]
        if len(node.args) != len(params):
            need = ("needs no arguments" if not params else
                    "needs " + noun_phrase(len(params), "argument"))
            got = ("none" if not node.args else
                   noun_phrase(len(node.args), "argument"))
            self.raise_error(f"'{name}' of type '{type_to_arabic(ftype)}' {need}, got {got}", node,
                             length=len(name))
        for position, (p, at, arg) in enumerate(zip(params, arg_types, node.args), 1):
            if at != UNKNOWN and not is_assignable(p, at) and not spec_matches(p, at):
                self.raise_error(
                    f"argument number {position} to '{name}' must be of type '{type_to_arabic(p)}' but '{type_to_arabic(at)}' was passed", arg)
        node.sem_indirect = ftype
        return ret

    def has_function_field(self, obj_type, field):
        """هل للقيمة (هيكل، أو مؤشر إلى هيكل) حقل بهذا الاسم من نوع داله(...)؟ (استدعاء الحقل يغلب الموحَّد)"""
        if is_pointer(obj_type) and isinstance(obj_type[1], tuple) and obj_type[1][0] == "struct":
            obj_type = obj_type[1]
        if not (isinstance(obj_type, tuple) and obj_type[0] == "struct"):
            return False
        names, types = self.struct_layout(obj_type)
        return field in names and is_function_type(types[names.index(field)])

    def try_uniform_call(self, node):
        """
        الاستدعاء الموحَّد (0.12.0، design-numerics القسم 8.1): س.ف(...) = ف(س, ...) إن لم يكن ف حقلاً من نوع داله.
        يحوّل العقدة في مكانها إلى FuncCallNode ويرجع نوعها، أو None ليبقى الاستدعاء استدعاء قيمة.
        """
        callee = node.callee
        if not isinstance(callee, GetFieldNode):
            return None
        obj, name = callee.obj_expr, callee.field_name
        if isinstance(obj, VarNode):
            info = self.current_scope.lookup(obj.name)
            if info is None:
                return None                     # اسم ليس متغيراً ولا وحدة: الرسالة القائمة
            obj_type = info.type
        else:
            obj_type = self.analyze_value(obj)
            obj._pre_analyzed = obj_type        # يُحلَّل مرة واحدة (analyze)
        if obj_type == UNKNOWN or self.has_function_field(obj_type, name):
            obj.__dict__.pop("_pre_analyzed", None)
            return None
        candidates = getattr(node, "ufcs_candidates", None)
        if candidates is None:                  # برنامج من ملف واحد: لا محمِّل وحدات
            known = self.current_scope.contains_function(name) or resolve_builtin(name, self.current_scope)
            candidates = [(name, name)] if known else []
        if len(candidates) > 1:
            fitting = []
            for written, internal in candidates:
                params = self.current_scope.get_function(internal).get("param_specs") or []
                if params and (is_assignable(params[0], obj_type) or spec_matches(params[0], obj_type)):
                    fitting.append(written)
            if len(fitting) > 1:
                self.raise_error(f"'{name}' is ambiguous in a dot call: {' and'.join(fitting)}", callee,
                                 hint=f"write the call in full: {fitting[0]}(...)", length=len(name),
                                 column=callee.column + 1)
            candidates = [c for c in candidates if c[0] in fitting] or candidates[:1]
        if not candidates:
            obj.__dict__.pop("_pre_analyzed", None)
            if isinstance(obj_type, tuple) and obj_type[0] in ("struct", "ptr"):
                return None                     # رسالة الحقل القائمة («لا يملك حقلاً باسم ...»)
            self.raise_error(f"no function '{name}' is called with a dot on a value of type '{type_to_arabic(obj_type)}'",
                             callee, hint="a dot call x.f(...) is f(x, ...): define the function or import it.",
                             length=len(name), column=callee.column + 1)
        written, internal = candidates[0]
        args = [obj] + list(node.args)
        node.__class__ = FuncCallNode
        for key in ("callee", "ufcs_candidates", "not_module_hint"):
            node.__dict__.pop(key, None)
        node.__init__(internal, args, line=callee.line, column=callee.column + 1)
        node.uniform_call = written
        return self.analyze(node)

    def visit_CallExprNode(self, node):
        """ق[0](س)، ع.ف(س)، صانع()(س): التعبير قبل القوسين قيمة من نوع داله(...)."""
        # المعمَّم (0.16.0) قبل الاستدعاء الموحَّد: اسم النوع ليس متغيراً، فتحليل الأقواس المربعة فهرسةً يخطئ.
        # معاملات نوع صريحة (س1): زوج[نص, عدد64](...) و صندوق[عدد64](...). والواحدة IndexNode تُحسم
        # بالاسم: اسم نوع معمَّم ← معاملات نوع، وإلا فهرسة (design-generics 2.3)
        if not isinstance(node, FuncCallNode):
            explicit = self.explicit_generic_call(node.callee)
            if explicit is not None:
                gname, texprs = explicit
                type_args = self.generic_explicit_args(texprs, node.callee)
                if getattr(node, "arg_names", None) is None:
                    node.arg_names = [None] * len(node.args)
                return self.analyze_generic_struct_init(node, gname, node.args, explicit=type_args)
            # بناء عضو في تعداد معمَّم: نتيجة.تم(5) بالاستنتاج، و نتيجة[عدد64].تم(5) صريحاً
            generic_enum = self.generic_enum_ctor(node.callee)
            if generic_enum is not None:
                return self.analyze_generic_enum_ctor(node, node.callee, *generic_enum)
        uniform = self.try_uniform_call(node)
        if uniform is not None or isinstance(node, FuncCallNode):
            return uniform
        callee = node.callee
        # بناء تعداد موسوم: شكل.دائرة(1.0) → CallExprNode(GetFieldNode(VarNode("شكل"), "دائرة"), [FloatNode(1.0)])
        if (isinstance(callee, GetFieldNode) and isinstance(callee.obj_expr, VarNode)
                and callee.obj_expr.name in lang_types.ENUMS
                and self.current_scope.lookup(callee.obj_expr.name) is None):
            enum_nm = callee.obj_expr.name
            member_nm = callee.field_name
            if lang_types.is_tagged_union(enum_nm):
                members = lang_types.ENUMS[enum_nm]
                if member_nm not in members:
                    self.raise_error(
                        f"the enum '{enum_nm}' has no member named '{member_nm}'", callee,
                        hint=did_you_mean(member_nm, members), length=len(member_nm))
                idx = members.index(member_nm)
                payload = lang_types.member_payload(enum_nm, idx)
                if not payload:
                    self.raise_error(
                        f"the member '{member_nm}' in the enum '{enum_nm}' has no payload: use it without brackets",
                        callee, length=len(member_nm))
                if len(node.args) != len(payload):
                    need = noun_phrase(len(payload), "argument")
                    got = noun_phrase(len(node.args), "argument")
                    self.raise_error(
                        f"the member '{member_nm}' in '{enum_nm}' needs {need}, got {got}", node,
                        length=len(member_nm))
                for arg, (field_name, field_type) in zip(node.args, payload):
                    self.analyze_expected(arg, field_type)
                node.sem_tagged_union_ctor = (enum_nm, idx)
                return ("enum", enum_nm)
        if isinstance(callee, GetFieldNode) and isinstance(callee.obj_expr, VarNode) \
                and self.current_scope.lookup(callee.obj_expr.name) is None:
            # اسم.دالة(...) واسم ليس وحدة مستوردة (حلّها المحمِّل) ولا متغيراً
            qualifier = callee.obj_expr.name
            self.raise_error(
                f"'{qualifier}' is not a module imported in this file", callee.obj_expr,
                hint=getattr(node, "not_module_hint", None)
                or "a call after a dot (name.function(...)) is for an imported module's functions, or for a field of a func(...) type.",
                length=len(qualifier),
            )
        text = callee_text(callee)
        ftype = self.analyze_value(callee)
        if ftype == UNKNOWN:
            for a in node.args:
                self.analyze_value(a)
            return UNKNOWN
        if not is_function_type(ftype):
            for a in node.args:
                self.analyze_value(a)
            self.raise_error(
                f"'{text}' is of type '{type_to_arabic(ftype)}' and is not a function to call", node,
                hint="brackets () after an expression are only for a value of a func(...) type.", length=1,
            )
        return self.analyze_indirect_call(node, ftype, name=text)

    def blame_call_site(self, info, call, errors_before):
        """
        خطأ ظهر داخل دالة من ملف آخر أثناء تحليلها بأنواع وسائط هذا الاستدعاء: سببه في الغالب وسيط
        المستدعي، فيُعرض عند موضع الاستدعاء، وموضعه في الملف الآخر ملاحظة تحته.
        """
        if self.module is None or info.get("module") in (None, self.module.key):
            return
        callee = self.contexts[info["module"]]["module"]
        written = call.name.rsplit(".", 1)[-1]
        for position in range(errors_before, len(self.errors)):
            inner = self.errors[position]
            lines = inner.source_code.splitlines() if inner.source_code else []
            text = lines[inner.line - 1].strip() if 1 <= inner.line <= len(lines) else ""
            where = f"in {inner.file or callee.display}, line {inner.line}" + (f": {text}" if text else "")
            blamed = self.make_error(
                inner.message, call, hint=inner.hint, length=len(written), notes=[where] + list(inner.notes),
            )
            blamed.related = [related_position(
                "origin", inner.line, inner.column, file=inner.file or callee.display,
                path=inner.path or callee.path,
            )] + list(inner.related)
            self.errors[position] = blamed

    def analyze_function_body(self, info, param_types):
        fnode = info["node"]
        saved = (self.current_scope, self.current_func, self.loop_depth, self.in_loop, self.defer_frames)
        saved_unsafe = self.unsafe_depth
        saved_narrowing, self.narrowing = self.narrowing, [{}]   # جسم الدالة لا يرى تضييق موضع الاستدعاء
        saved_bindings, self.error_bindings = self.error_bindings, [{}]
        saved_pendings, self.error_pendings = self.error_pendings, {}   # 0.19.0: لكل دالة تتبّعها
        caller_module = self.module.key if self.module is not None else None
        # كل تغيير في الحالة داخل try: خطأ في أي موضع (ومنه RecursionError في نسخ جسم عميق) يعيدها كلها، فلا يرى
        # المستدعي defer_frames فارغة (كشفه ملف مصدر بخمسة آلاف دالة متسلسلة: IndexError يخفي RecursionError، 0.9)
        try:
            self.defer_frames = []          # خاتمه المستدعي لا تخص جسم الدالة
            self.unsafe_depth = 1 if fnode.unsafe else 0
            # جسم الدالة يُحلَّل في سياق ملفها: نصه، ونطاقه الأعلى، وما استورده هو
            self.enter_module(info.get("module"))
            self._analyze_function_body(info, fnode, param_types)
            self.error_pendings_check(fnode, "function")
        finally:
            self.enter_module(caller_module)
            self.current_scope, self.current_func, self.loop_depth, self.in_loop, self.defer_frames = saved
            self.narrowing = saved_narrowing
            self.error_bindings = saved_bindings
            self.error_pendings = saved_pendings
            self.unsafe_depth = saved_unsafe
            self.current_func_ret_type = self.current_func["ret_type"] if self.current_func else None

    def _analyze_function_body(self, info, fnode, param_types):
        # الأب هو النطاق العام: الدوال ترى المتغيرات العامة المعرّفة قبل استدعائها
        self.current_scope = SymbolTable(parent=self.main_scope)
        # الدالة المعمَّمة: الجسم يُفحص بنوع إرجاع هذه النسخة لا بالمكتوب بمعاملات النوع
        ret_type = self.instance_return_type(info, param_types, fnode)
        # ومعاملات نوعها تُربط بأنواع النسخة، فنوع مكتوب في الجسم (ق قائمة[ن] = []) يكتمل (0.17.0)
        self.current_type_params = set(getattr(fnode, "type_params", ()) or ())
        self.type_param_bindings = {}
        if self.current_type_params:
            for spec, actual in zip(info["param_specs"], param_types):
                unify_type_params(spec, actual, self.type_param_bindings)
        self.current_func = {
            "name": fnode.name, "ret_type": ret_type, "node": fnode,
            "key": tuple(param_types), "global_reads": set(),
        }
        self.current_func_ret_type = ret_type
        self.loop_depth = 0
        self.in_loop = False
        if isinstance(ret_type, tuple) and is_concrete(ret_type):
            # نوع إرجاع مصرّح به كاملاً (قائمة[عدد]): معروف قبل تحليل الجسم، فتعمل العودية بلا قيود
            fnode.return_types[tuple(param_types)] = ret_type
        # لكل نسخة من الدالة (تركيبة أنواع وسائط) نسخة من جسمها تحمل أنواعها هي؛ الجسم الأصلي
        # مشترك بين النسخ فلا يصلح لحمل نوع واحد لكل تعبير.
        body = copy.deepcopy(fnode.body)
        fnode.instances[tuple(param_types)] = body
        self.assigned_stack.append({pname for pname, _ in fnode.params})
        try:
            for (pname, _), t in zip(fnode.params, param_types):
                self.current_scope.define(pname, Symbol(pname, t))
            self.analyze_block(body)
        finally:
            self.assigned_stack.pop()

    # --------------------------------------------------------------- الختام

    def verify_impls(self):
        """
        لكل تحقيق معلن: إما دالة مكتوبة بتوقيع السمة، أو اشتقاق تلقائي حقلاً حقلاً (design-generics 5.5).
        يُعلَّق ما يُشتق على جدول الاشتقاق ليولّده المولّد.
        """
        for t, traits, node, _declared in self.pending_impls:
            type_name = type_to_arabic(t)
            # ما يُكتب في المصدر: «نقطة» لا «هيكل نقطة»
            written = type_to_source(t) or type_name
            for trait_name, (m_name, m_params, m_ret) in self.trait_methods_needed(traits):
                if self.impl_function_exists(m_name, t, len(m_params)):
                    continue
                reason = self.can_derive(m_name, t)
                if reason is None:
                    self.derived.setdefault(lang_types.type_key(t), set()).add(m_name)
                    continue
                self.report(
                    f"'{type_name}' declares '{trait_name}' and has no '{m_name}' function, and one cannot be derived: {reason}", node,
                    hint=f"write the function:  func {m_name}("
                         + ", ".join(f"{p} {written if str(ty) == 'T' else ty}" for p, ty in m_params)
                         + f") {m_ret}",
                    length=len(type_name))

    def impl_function_exists(self, m_name, t, arity):
        """هل في البرنامج دالة بهذا الاسم أول معاملها من النوع t (الاستدعاء الموحَّد: س.ف())؟"""
        info = self.root_scope.lookup_function(m_name) or self.main_scope.lookup_function(m_name)
        if info is None:
            return False
        specs = info.get("param_specs") or ()
        return len(specs) == arity and bool(specs) and specs[0] == t

    def can_derive(self, m_name, t):
        """None إن كان الاشتقاق ممكناً، وإلا سبب المنع نصاً (design-generics 5.5)."""
        if isinstance(t, tuple) and t[0] == "struct":
            fields = self.current_scope.lookup_struct(t[1])
            if fields is None:
                return f"the struct '{t[1]}' is not known"
            need = {"==": "Equatable", "<": "Comparable",
                    "hash": "Hashable", "str": "Printable"}.get(m_name)
            if need is None:
                return f"no derivation for '{m_name}'"
            for field in fields["fields"]:
                ft = field["type"]
                if ft in (None, UNKNOWN):
                    return f"the type of the field '{field['name']}' is not known"
                if not lang_types.implements(ft, need):
                    return f"the field '{field['name']}' of type '{type_to_arabic(ft)}' does not implement '{need}'"
            return None
        if lang_types.is_enum(t):
            # التعداد الموسوم: == يُشتق بالوسم ثم الحمولة (0.17.0)؛ وبلا حمولة بالوسم وحده
            if m_name in ("==", "str"):
                return None
            if m_name == "hash":
                return None
            return f"no derivation for '{m_name}' for the enum"
        return f"'{type_to_arabic(t)}' has nothing derived for it"

    def finalize(self):
        """يفحص الدوال التي لم تُستدعَ أبداً بأنواعها المعلنة؛ أخطاؤها تصبح تحذيرات."""
        self.verify_impls()
        for name, sdef in self.struct_defs:
            if sdef["type"] is not None:
                continue
            self.enter_module(sdef.get("module"))
            # هيكل بحقول بلا أنواع لم يُنشأ قط: لا نوع يُستنتج لها
            for field in sdef["fields"]:
                if field["type"] is None:
                    self.removed_form(
                        f"the field '{field['name']}' in the struct '{name}' has no type", field["node"],
                        hint=f"write the field's type, like: {field['name']} i64", length=len(field["name"]),
                    )
                    self.fixes.append({"module": self.module.key if self.module is not None else None, "line": field["node"].line, "kind": "field", "name": field["name"], "type": None})
        for info in self.function_infos:
            if info["instances"] or info["ret_type"] == UNKNOWN:
                continue
            specs = info["param_specs"]
            if any(not isinstance(s, str) or s == UNKNOWN for s in specs):
                continue
            home = self.contexts.get(info.get("module"))
            if home is not None and home["module"].is_std:
                continue        # وحدات المكتبة القياسية لا تُفحص دوالها غير المستدعاة (كلفة على كل برنامج)
            if home is not None and not home["module"].is_main and not self.check_unused_in_imports:
                continue
            self.enter_module(info.get("module"))
            saved_errors = self.errors
            self.errors = []
            self.unused_function_analysis = True
            try:
                self.analyze_function_body(info, list(specs))
            finally:
                self.unused_function_analysis = False
                captured = self.errors
                self.errors = saved_errors
            for e in captured:
                self.warnings.append(CompilerError(
                    f"(in a function that was never called) {e.message}", e.line, e.column, e.source_code or self.source_code,
                    kind=PHASE_SEMANTIC, hint=e.hint, length=e.length,
                    severity=SEVERITY_WARNING, notes=e.notes, file=e.file,
                ))