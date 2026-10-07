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

import re

from .diagnostics import (
    CompilerError, PHASE_SEMANTIC, SEVERITY_WARNING, did_you_mean, suggest_similar
)
from .symbol_table import SymbolTable, Symbol
from .lang_types import (
    ARABIC_TYPES, UNKNOWN, DICT_KEY_TYPES, CONTAINER_KINDS,
    TYPE_SYNONYMS, type_to_arabic, is_numeric, is_aggregate_like, is_assignable
)
from .builtin_funcs import BUILTINS, resolve_builtin, is_range_call
from .ast_nodes import (
    NumberNode, FloatNode, StringNode, CharNode, BoolNode, NoneNode,
    VarNode, IndexNode, BinaryOpNode, UnaryOpNode, ConcatNode, ArrayNode,
    ListNode, DictNode, AssignNode, ConstAssignNode, IndexAssignNode, AugAssignNode,
    GlobalDeclNode, BreakNode, ContinueNode, ForInNode, WhileNode, IfNode,
    CaseNode, SwitchNode, StructDefNode, StructInitNode, GetFieldNode, SetFieldNode,
    FuncDefNode, ReturnNode, FuncCallNode
)


def noun_phrase(n, one, two, few, many):
    """عبارة عددية بصياغة عربية سليمة (واحد / اثنان / 3-10 جمع / أكثر مفرد منصوب)."""
    if n == 1:
        return one
    if n == 2:
        return two
    if 3 <= n <= 10:
        return f"{n} {few}"
    return f"{n} {many}"


# عقد التعابير التي لا فائدة منها كجملة مستقلة
PURE_EXPRESSION_NODES = (
    NumberNode, FloatNode, StringNode, CharNode, BoolNode, NoneNode,
    VarNode, IndexNode, BinaryOpNode, UnaryOpNode, ConcatNode, ArrayNode,
    ListNode, DictNode, GetFieldNode,
)


class SemanticAnalyzer:
    def __init__(self, source_code: str = ""):
        self.source_code = source_code
        self.source_lines = source_code.splitlines() if source_code else []
        # الجذر يحمل سجلات الدوال والهياكل فقط؛ للمتغيرات نطاقات منفصلة
        self.root_scope = SymbolTable()
        self.main_scope = SymbolTable(parent=self.root_scope)
        self.current_scope = self.main_scope

        self.errors = []
        self.warnings = []

        self.in_loop = False
        self.loop_depth = 0
        self.current_func = None
        self.current_func_ret_type = None
        self.function_infos = []

    # ------------------------------------------------------------ الأخطاء

    def make_error(self, message, node, hint=None, length=None, notes=None, column=None):
        line = getattr(node, "line", 0)
        col = column if column is not None else getattr(node, "column", 0)
        return CompilerError(
            message, line, col, self.source_code,
            kind=PHASE_SEMANTIC, hint=hint, length=length or 1, notes=notes,
        )

    def raise_error(self, message, node, hint=None, length=None, notes=None, column=None):
        raise self.make_error(message, node, hint, length, notes, column)

    def report(self, message, node, hint=None, length=None, notes=None, column=None):
        """يسجل الخطأ دون إيقاف الفحص."""
        self.errors.append(self.make_error(message, node, hint, length, notes, column))

    def warn(self, message, node, hint=None, length=None):
        line = getattr(node, "line", 0)
        col = getattr(node, "column", 0)
        self.warnings.append(CompilerError(
            message, line, col, self.source_code,
            kind=PHASE_SEMANTIC, hint=hint, length=length or 1, severity=SEVERITY_WARNING,
        ))

    # --------------------------------------------------------- الواجهة العامة

    def analyze_program(self, nodes):
        """يفحص البرنامج كاملاً ويرجع (الأخطاء، التحذيرات)."""
        self.analyze_block(nodes)
        self.finalize()
        return self.errors, self.warnings

    def analyze(self, node):
        """إرسال إلى دالة الزيارة المناسبة (قد يرفع CompilerError)."""
        if node is None:
            return None
        if isinstance(node, list):
            return self.analyze_block(node)
        method_name = f"visit_{type(node).__name__}"
        visitor = getattr(self, method_name, self.generic_visit)
        return visitor(node)

    def generic_visit(self, node):
        return None

    def analyze_block(self, stmts):
        res = None
        terminated_by = None
        warned = False
        for stmt in stmts:
            if terminated_by and not warned:
                self.warn(
                    "هذا الكود لن يُنفَّذ أبداً",
                    stmt,
                    hint=f"الجملة '{terminated_by}' قبله تنهي تنفيذ هذه الكتلة.",
                )
                warned = True
            errors_before = len(self.errors)
            res = self.analyze_statement(stmt)
            if len(self.errors) == errors_before:   # لا نحذّر بعد جملة خاطئة أصلاً
                if isinstance(stmt, ReturnNode):
                    terminated_by = "ارجع"
                elif isinstance(stmt, BreakNode):
                    terminated_by = "توقف"
                elif isinstance(stmt, ContinueNode):
                    terminated_by = "تجاوز"
        return res

    def analyze_statement(self, node):
        """يفحص جملة واحدة ويلتقط أخطاءها كي يستمر الفحص بعدها."""
        try:
            if isinstance(node, PURE_EXPRESSION_NODES) or self.is_pure_builtin_call(node):
                self.warn(
                    "هذا التعبير لا يؤدي أي عمل كجملة مستقلة",
                    node,
                    hint="استخدم اطبع(...) لعرض القيمة، أو أسندها إلى متغير.",
                )
            return self.analyze(node)
        except CompilerError as e:
            self.errors.append(e)
            self.recover(node)
            return None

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
        scope = self.current_scope
        return list(scope.functions.keys()) + list(scope.structs.keys())

    def undefined_name_error(self, name, node, column=None):
        scope = self.current_scope
        length = len(name)

        if scope.contains_function(name):
            return self.make_error(
                f"'{name}' اسم دالة وليس متغيراً", node,
                hint=f"لاستدعاء الدالة اكتب {name}(...) مع الأقواس والوسائط.",
                length=length, column=column,
            )
        if scope.contains_struct(name):
            return self.make_error(
                f"'{name}' اسم هيكل وليس متغيراً", node,
                hint=f"لإنشاء كائن من الهيكل اكتب {name}(...).",
                length=length, column=column,
            )
        hint = did_you_mean(
            name, self.visible_variable_names(),
            extra="تأكد من تعريف المتغير (بإسناد قيمة له) قبل استخدامه، ومن كتابة اسمه بشكل صحيح.",
        )
        return self.make_error(
            f"المتغير '{name}' غير معرف في هذا النطاق", node,
            hint=hint, length=length, column=column,
        )

    def lookup_variable(self, name, node, column=None):
        symbol = self.current_scope.lookup(name)
        if not symbol:
            raise self.undefined_name_error(name, node, column)
        if self.current_func is not None and not self.current_scope.contains_locally(name):
            self.current_func["global_reads"].add(name)
        return symbol

    # ---------------------------------------------- المتغيرات العامة داخل الدوال

    def global_write_error(self, name, node, column=None):
        return self.make_error(
            f"'{name}' متغير عام، ولا يمكن تعديله داخل الدالة '{self.current_func['name']}' دون التصريح بذلك",
            node,
            hint=f"أضف السطر «عام {name}» في بداية الدالة لتعديل المتغير العام، "
                 "أو اختر اسماً آخر إن أردت متغيراً محلياً.",
            length=len(name), column=column,
        )

    def is_undeclared_global(self, name):
        """اسم يُقرأ داخل دالة من النطاق العام دون تصريح 'عام' ودون متغير محلي يحجبه."""
        return (self.current_func is not None
                and not self.current_scope.contains_locally(name)
                and self.main_scope.contains_locally(name))

    def assignment_symbol(self, name, node):
        """الرمز الذي سيُسند إليه، أو None إن كان الإسناد سينشئ متغيراً جديداً.

        داخل الدوال: الإسناد إلى اسم غير محلي ينشئ متغيراً محلياً (يحجب العام إن وُجد)،
        إلا إذا قرأت الدالة المتغير العام قبل ذلك — فهذا خطأ يُرجَّح أن المقصود به 'عام'.
        """
        if self.current_func is None or self.current_scope.contains_locally(name):
            return self.current_scope.lookup(name)
        if name in self.current_func["global_reads"] and self.main_scope.contains_locally(name):
            raise self.global_write_error(name, node)
        return None

    def visit_GlobalDeclNode(self, node):
        if self.current_func is None:
            self.raise_error(
                "'عام' تُستخدم داخل الدوال فقط", node,
                hint="خارج الدوال كل المتغيرات عامة أصلاً.", length=len("عام"),
            )
        scope = self.current_scope
        for name, column in node.names:
            main_entry = self.main_scope.symbols.get(name)
            if scope.contains_locally(name):
                if scope.symbols[name] is not main_entry:
                    self.report(
                        f"'{name}' معرّف محلياً في الدالة قبل التصريح بأنه عام", node,
                        hint=f"ضع «عام {name}» في بداية الدالة قبل أي إسناد له، ولا تستخدم الاسم نفسه لمعامل.",
                        length=len(name), column=column,
                    )
                continue
            if main_entry is None:
                self.report(
                    f"لا يوجد متغير عام باسم '{name}'", node,
                    hint=did_you_mean(
                        name, self.main_scope.symbols.keys(),
                        extra="عرّف المتغير خارج الدوال قبل أول استدعاء لهذه الدالة.",
                    ),
                    length=len(name), column=column,
                )
                continue
            scope.symbols[name] = main_entry      # الاسم المحلي يشير إلى المتغير العام نفسه
        return None

    # ------------------------------------------------------ تحليل القيم والأنواع

    def analyze_value(self, node):
        """يحلل تعبيراً يجب أن ينتج قيمة (أي ليس استدعاء دالة من نوع فراغ)."""
        t = self.analyze(node)
        if t == "void":
            name = node.name if isinstance(node, FuncCallNode) else "الدالة"
            if isinstance(node, FuncCallNode) and resolve_builtin(name, self.current_scope):
                self.raise_error(
                    f"'{name}' أمر وليست دالة تُرجع قيمة", node,
                    hint="استخدمها كجملة مستقلة فقط.", length=len(name),
                )
            self.raise_error(
                f"الدالة '{name}' من نوع 'فراغ' ولا تُرجع قيمة يمكن استخدامها",
                node,
                hint="استدعِها كجملة مستقلة، أو غيّر نوع إرجاعها إذا أردت استخدام نتيجتها.",
                length=len(name) if isinstance(node, FuncCallNode) else 1,
            )
        return t

    def resolve_declared(self, type_name, node, column=None):
        """يحوّل اسم نوع مكتوب في الكود إلى النوع الداخلي (أو مواصفة 'kind')."""
        if type_name in ARABIC_TYPES:
            internal = ARABIC_TYPES[type_name]
            if internal in ("dict", "list", "array"):
                return ("kind", internal)
            return internal
        if self.current_scope.contains_struct(type_name):
            return ("kind", "struct", type_name)
        candidates = list(ARABIC_TYPES.keys()) + list(self.current_scope.structs.keys())
        synonym = TYPE_SYNONYMS.get(type_name) or TYPE_SYNONYMS.get(type_name.lower())
        if synonym:
            hint = f"هل تقصد '{synonym}'؟"
        else:
            hint = did_you_mean(
                type_name, candidates,
                extra="الأنواع المتاحة: عدد، كسر، نص، رمز، منطقي، قاموس، قائمة، مصفوفة، أو اسم هيكل معرّف.",
            )
        self.raise_error(f"نوع غير معروف '{type_name}'", node, hint=hint, length=len(type_name), column=column)

    def matches_kind(self, spec, actual):
        if actual == UNKNOWN:
            return True
        if not isinstance(actual, tuple):
            return False
        if spec[1] == "struct":
            return actual[0] == "struct" and actual[1] == spec[2]
        return actual[0] == spec[1]

    def apply_declared(self, declared, val_type, node, what="القيمة المسندة"):
        """يتحقق من مطابقة قيمة للنوع المعلن ويرجع نوع المتغير الناتج."""
        if val_type == UNKNOWN:
            return declared if isinstance(declared, str) else UNKNOWN
        if isinstance(declared, tuple):  # kind
            if not self.matches_kind(declared, val_type):
                self.raise_error(
                    f"نوع {what} '{type_to_arabic(val_type)}' لا يطابق النوع المحدد '{type_to_arabic(declared)}'",
                    node,
                )
            return val_type
        if declared == val_type:
            return declared
        if declared == "float" and val_type == "int":
            return "float"
        if declared == "str" and val_type == "none":
            return "str"
        hint = None
        if declared == "int" and val_type == "float":
            hint = "لا يوجد تحويل تلقائي من كسر إلى عدد."
        elif declared in ("void", "none"):
            hint = "لا يمكن إنشاء متغير من هذا النوع."
        self.raise_error(
            f"نوع {what} '{type_to_arabic(val_type)}' لا يطابق النوع المحدد '{type_to_arabic(declared)}'",
            node, hint=hint,
        )

    def check_assignable(self, target, val_type, node, message, hint=None):
        if is_assignable(target, val_type):
            return
        if hint is None:
            if target == "int" and val_type == "float":
                hint = "لا يوجد تحويل تلقائي من كسر إلى عدد."
            elif target == "none":
                hint = "هذا المتغير أُنشئ بالقيمة لاشيء؛ ابدأه بقيمة من نوعه الحقيقي."
            elif is_numeric(target) and val_type == "str":
                hint = "النصوص لا تتحول إلى أعداد تلقائياً."
        self.raise_error(message, node, hint=hint)

    # ------------------------------------------------------------- القيم الأولية

    def visit_NumberNode(self, node):
        if node.value > 9223372036854775807:
            self.raise_error(
                "العدد كبير جداً", node,
                hint="أكبر عدد صحيح مدعوم هو 9223372036854775807 (64 بت).",
                length=len(str(node.value)),
            )
        node.inferred_type = "int"
        return "int"

    def visit_FloatNode(self, node):
        node.inferred_type = "float"
        return "float"

    def visit_StringNode(self, node):
        node.inferred_type = "str"
        return "str"

    def visit_CharNode(self, node):
        node.inferred_type = "char"
        return "char"

    def visit_BoolNode(self, node):
        node.inferred_type = "bool"
        return "bool"

    def visit_NoneNode(self, node):
        node.inferred_type = "none"
        return "none"

    def visit_VarNode(self, node):
        symbol = self.lookup_variable(node.name, node)
        node.inferred_type = symbol.type
        return symbol.type

    # ------------------------------------------------------------------ العمليات

    def visit_BinaryOpNode(self, node):
        left_type = self.analyze_value(node.left)
        right_type = self.analyze_value(node.right)
        op = node.op
        oplen = len(op)

        if op in ("و", "او"):
            node.inferred_type = "bool"
            if UNKNOWN in (left_type, right_type):
                return "bool"
            if left_type != "bool" or right_type != "bool":
                bad = left_type if left_type != "bool" else right_type
                self.raise_error(
                    f"المعامل المنطقي '{op}' يتطلب قيماً منطقية لكن وُجد النوع '{type_to_arabic(bad)}'",
                    node,
                    hint="استخدم مقارنة تنتج صواب/خطاء، مثل: س > 0   أو   س != 0",
                    length=oplen,
                )
            return "bool"

        if op in (">", "<", ">=", "<=", "==", "!="):
            node.inferred_type = "bool"
            if UNKNOWN in (left_type, right_type):
                return "bool"
            if op in ("==", "!="):
                if left_type == "none" or right_type == "none":
                    return "bool"
                if is_aggregate_like(left_type) or is_aggregate_like(right_type):
                    self.raise_error(
                        "المقارنة المباشرة للقوائم والمصفوفات والقواميس والهياكل غير مدعومة",
                        node,
                        hint="قارن العناصر واحداً واحداً (مثل م[0] == ن[0]).",
                        length=oplen,
                    )
                if is_numeric(left_type) and is_numeric(right_type):
                    return "bool"
                if left_type != right_type:
                    self.raise_error(
                        f"لا يمكن مقارنة أنواع مختلفة '{type_to_arabic(left_type)}' و '{type_to_arabic(right_type)}'",
                        node, length=oplen,
                    )
                return "bool"
            # مقارنات الترتيب
            if is_numeric(left_type) and is_numeric(right_type):
                return "bool"
            if left_type == "char" and right_type == "char":
                return "bool"
            if left_type != right_type:
                self.raise_error(
                    f"لا يمكن مقارنة أنواع مختلفة '{type_to_arabic(left_type)}' و '{type_to_arabic(right_type)}'",
                    node, length=oplen,
                )
            hint = "مقارنة النصوص بالترتيب غير مدعومة؛ استخدم == أو !=." if left_type == "str" else None
            self.raise_error(
                f"المقارنة '{op}' غير مدعومة للنوع '{type_to_arabic(left_type)}'",
                node, hint=hint, length=oplen,
            )

        # العمليات الحسابية
        if UNKNOWN in (left_type, right_type):
            node.inferred_type = UNKNOWN
            return UNKNOWN
        if not is_numeric(left_type) or not is_numeric(right_type):
            hint = None
            if op == "+" and "str" in (left_type, right_type):
                hint = "لدمج النصوص استخدم '..' بدلاً من '+' (مثال: \"أ\" .. \"ب\")."
            elif "bool" in (left_type, right_type):
                hint = "القيم المنطقية لا تدخل في العمليات الحسابية."
            self.raise_error(
                f"العملية '{op}' غير مدعومة للأنواع '{type_to_arabic(left_type)}' و '{type_to_arabic(right_type)}'",
                node, hint=hint, length=oplen,
            )

        if (op in ("/", "%") and left_type == "int" and right_type == "int"
                and isinstance(node.right, NumberNode) and node.right.value == 0):
            self.raise_error(
                "القسمة على صفر",
                node, hint="المقسوم عليه هنا هو الصفر دائماً.", length=oplen,
            )

        res_type = "float" if (left_type == "float" or right_type == "float") else "int"
        node.inferred_type = res_type
        return res_type

    def visit_UnaryOpNode(self, node):
        expr_type = self.analyze_value(node.expr)
        if expr_type == UNKNOWN:
            node.inferred_type = UNKNOWN if node.op == "-" else "bool"
            return node.inferred_type
        if node.op == "!":
            if expr_type != "bool":
                self.raise_error(
                    f"معامل النفي '!' يتطلب قيمة منطقية لكن وُجد النوع '{type_to_arabic(expr_type)}'",
                    node, hint="مثال: !(س > 5)",
                )
            node.inferred_type = "bool"
            return "bool"
        elif node.op == "-":
            if not is_numeric(expr_type):
                self.raise_error(
                    f"معامل السالب '-' ينطبق فقط على الأعداد لكن وُجد النوع '{type_to_arabic(expr_type)}'",
                    node,
                )
            node.inferred_type = expr_type
            return expr_type
        node.inferred_type = expr_type
        return expr_type

    def visit_ConcatNode(self, node):
        for part in node.parts:
            p_type = self.analyze_value(part)
            if is_aggregate_like(p_type):
                self.raise_error(
                    f"لا يمكن دمج {type_to_arabic(p_type)} مباشرة مع النصوص",
                    part,
                    hint="استخرج عنصراً منها بالفهرس أو الحقل (مثل م[0]) ثم ادمجه، أو اطبعها بـ اطبع(...) مباشرة.",
                )
        node.inferred_type = "str"
        return "str"

    # -------------------------------------------------------------- الحاويات

    def _unify_element_types(self, elem_types, node, kind_desc, hint_mix=True):
        known = [t for t in elem_types if t != UNKNOWN]
        if not known:
            return UNKNOWN
        first_t = known[0]
        for t in known[1:]:
            if t != first_t:
                hint = None
                if hint_mix and {first_t, t} == {"int", "float"}:
                    hint = "اكتب الأعداد الصحيحة ككسور (مثل 1.0) لتتطابق الأنواع."
                self.raise_error(
                    f"جميع عناصر {kind_desc} يجب أن تكون من نفس النوع "
                    f"(متوقع '{type_to_arabic(first_t)}' ووجد '{type_to_arabic(t)}')",
                    node, hint=hint,
                )
        return first_t

    def visit_ArrayNode(self, node):
        if not node.elements:
            self.raise_error("المصفوفات تتطلب عنصراً واحداً على الأقل", node)
        elem_types = [self.analyze_value(e) for e in node.elements]
        first_t = self._unify_element_types(elem_types, node, "المصفوفة")

        if node.capacity is not None:
            cap_type = self.analyze_value(node.capacity)
            if cap_type not in ("int", UNKNOWN):
                self.raise_error(
                    f"حجم المصفوفة يجب أن يكون عدداً صحيحاً لكن وُجد '{type_to_arabic(cap_type)}'",
                    node.capacity,
                )
            if isinstance(node.capacity, NumberNode) and node.capacity.value != len(node.elements):
                self.warn(
                    f"الحجم المحدد ({node.capacity.value}) يختلف عن عدد العناصر ({len(node.elements)})",
                    node.capacity,
                    hint=f"سيكون حجم المصفوفة {len(node.elements)} فعلياً.",
                )

        arr_type = ("array", first_t, len(node.elements))
        node.inferred_type = arr_type
        return arr_type

    def visit_ListNode(self, node):
        if not node.elements:
            list_type = ("list", "int")
        else:
            elem_types = [self.analyze_value(e) for e in node.elements]
            first_t = self._unify_element_types(elem_types, node, "القائمة")
            list_type = ("list", first_t)
        node.inferred_type = list_type
        return list_type

    def visit_DictNode(self, node):
        if not node.keys:
            dict_type = ("dict", "str", "int")
        else:
            key_types = [self.analyze_value(k) for k in node.keys]
            val_types = [self.analyze_value(v) for v in node.values]
            first_k = self._unify_element_types(key_types, node, "مفاتيح القاموس")
            first_v = self._unify_element_types(val_types, node, "قيم القاموس")

            if first_k != UNKNOWN and first_k not in DICT_KEY_TYPES:
                bad_key = next(k for k in node.keys)
                self.raise_error(
                    f"نوع المفتاح '{type_to_arabic(first_k)}' غير مدعوم في القواميس",
                    bad_key,
                    hint="المفاتيح المدعومة: نص، عدد، رمز، منطقي.",
                )

            seen = {}
            for k in node.keys:
                if isinstance(k, (StringNode, NumberNode, CharNode, BoolNode)):
                    key_id = (type(k).__name__, k.value)
                    if key_id in seen:
                        self.warn(
                            f"المفتاح {k.value!r} مكرر في القاموس",
                            k,
                            hint="ستُحفظ القيمة الأخيرة فقط لهذا المفتاح.",
                        )
                    seen[key_id] = True
            dict_type = ("dict", first_k, first_v)
        node.inferred_type = dict_type
        return dict_type

    # ----------------------------------------------------------- الإسناد

    def visit_ConstAssignNode(self, node):
        val_type = self.analyze_value(node.value_expr)

        if self.current_scope.contains_locally(node.var_name):
            self.raise_error(
                f"المتغير أو الثابت '{node.var_name}' معرف بالفعل في هذا النطاق", node,
                hint="اختر اسماً آخر للثابت.", length=len(node.var_name),
                column=node.column + len("ثابت") + 1,
            )

        if node.expected_type:
            declared = self.resolve_declared(
                node.expected_type, node,
                column=self.annotation_column(node, node.var_name, node.expected_type),
            )
            var_type = self.apply_declared(declared, val_type, node.value_expr, what="القيمة المسندة")
        else:
            var_type = val_type

        self.current_scope.define(node.var_name, Symbol(node.var_name, var_type, is_const=True))

    def visit_AssignNode(self, node):
        val_type = self.analyze_value(node.value_expr)
        symbol = self.assignment_symbol(node.var_name, node)
        name_len = len(node.var_name)

        if symbol:
            if symbol.is_const:
                self.raise_error(
                    f"لا يمكن تعديل قيمة الثابت '{node.var_name}'", node,
                    hint="الثوابت لا تتغير بعد تعريفها؛ استخدم متغيراً عادياً إذا أردت تعديل القيمة.",
                    length=name_len,
                )
            if node.expected_type:
                declared = self.resolve_declared(
                    node.expected_type, node,
                    column=self.annotation_column(node, node.var_name, node.expected_type),
                )
                same = (self.matches_kind(declared, symbol.type) if isinstance(declared, tuple)
                        else declared == symbol.type or symbol.type == UNKNOWN)
                if not same:
                    self.raise_error(
                        f"المتغير '{node.var_name}' معرّف سابقاً بنوع '{type_to_arabic(symbol.type)}' "
                        f"ولا يمكن إعادة تعريفه بنوع '{node.expected_type}'",
                        node, length=name_len,
                    )
            if symbol.type == UNKNOWN:
                symbol.type = val_type
                return None
            if val_type == UNKNOWN:
                return None
            self.check_assignable(
                symbol.type, val_type, node,
                f"لا يمكن تعيين قيمة من النوع '{type_to_arabic(val_type)}' للمتغير '{node.var_name}' "
                f"من النوع '{type_to_arabic(symbol.type)}'",
            )
            if symbol.type == "none" and val_type == "str":
                symbol.type = "str"
        else:
            if node.expected_type:
                declared = self.resolve_declared(
                    node.expected_type, node,
                    column=self.annotation_column(node, node.var_name, node.expected_type),
                )
                var_type = self.apply_declared(declared, val_type, node.value_expr)
            else:
                var_type = val_type
            self.current_scope.define(node.var_name, Symbol(node.var_name, var_type))
        return None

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
                    f"الفهرس {v} خارج حدود المصفوفة (الحجم {container_type[2]})",
                    index_expr,
                    hint=f"الفهارس الصالحة من 0 إلى {container_type[2] - 1}.",
                )

    def _index_container_error(self, container_type, node):
        hint = None
        if container_type == "str":
            hint = "النصوص لا تُعدَّل في مكانها؛ أنشئ نصاً جديداً بـ استبدال() أو بـ قص() مع '..'."
        self.raise_error(
            f"النوع '{type_to_arabic(container_type)}' لا يدعم الفهرسة", node,
            hint=hint or "الفهرسة متاحة للمصفوفات والقوائم والقواميس فقط.",
        )

    def visit_IndexNode(self, node):
        container_type = self.container_type_of(node.var_name, node)
        idx_type = self.analyze_value(node.index_expr)

        if container_type == UNKNOWN or idx_type == UNKNOWN:
            node.inferred_type = UNKNOWN
            return UNKNOWN

        if isinstance(container_type, tuple):
            kind = container_type[0]
            if kind in ("array", "list"):
                if idx_type != "int":
                    self.raise_error(
                        f"فهرس القائمة أو المصفوفة يجب أن يكون عدداً صحيحاً لكن وُجد '{type_to_arabic(idx_type)}'",
                        node.index_expr,
                    )
                self._check_array_bounds(container_type, node.index_expr)
                node.inferred_type = container_type[1]
                return container_type[1]
            elif kind == "dict":
                key_type, val_type = container_type[1], container_type[2]
                if idx_type != key_type:
                    self.raise_error(
                        f"مفتاح القاموس ينبغي أن يكون من النوع '{type_to_arabic(key_type)}' وليس '{type_to_arabic(idx_type)}'",
                        node.index_expr,
                    )
                node.inferred_type = val_type
                return val_type

        if container_type == "str":
            if idx_type != "int":
                self.raise_error(
                    f"فهرس النص يجب أن يكون عدداً صحيحاً لكن وُجد '{type_to_arabic(idx_type)}'",
                    node.index_expr,
                )
            node.inferred_type = "char"
            return "char"

        self._index_container_error(container_type, node)

    def visit_IndexAssignNode(self, node):
        container_type = self.container_type_of(node.var_name, node)
        idx_type = self.analyze_value(node.index_expr)
        val_type = self.analyze_value(node.value_expr)

        if UNKNOWN in (container_type, idx_type, val_type):
            return None

        if isinstance(container_type, tuple):
            kind = container_type[0]
            if kind in ("array", "list"):
                if idx_type != "int":
                    self.raise_error(
                        f"فهرس القائمة أو المصفوفة يجب أن يكون عدداً صحيحاً لكن وُجد '{type_to_arabic(idx_type)}'",
                        node.index_expr,
                    )
                self._check_array_bounds(container_type, node.index_expr)
                self.check_assignable(
                    container_type[1], val_type, node.value_expr,
                    f"نوع القيمة '{type_to_arabic(val_type)}' لا يطابق نوع عناصر القائمة '{type_to_arabic(container_type[1])}'",
                )
                return None
            elif kind == "dict":
                key_type, expected_val_type = container_type[1], container_type[2]
                if idx_type != key_type:
                    self.raise_error(
                        f"نوع مفتاح القاموس '{type_to_arabic(idx_type)}' لا يطابق المتوقع '{type_to_arabic(key_type)}'",
                        node.index_expr,
                    )
                self.check_assignable(
                    expected_val_type, val_type, node.value_expr,
                    f"نوع القيمة '{type_to_arabic(val_type)}' لا يطابق نوع قيم القاموس '{type_to_arabic(expected_val_type)}'",
                )
                return None

        self._index_container_error(container_type, node)

    def visit_AugAssignNode(self, node):
        target = node.target
        op_text = node.op + "="
        if isinstance(target, VarNode):
            if self.is_undeclared_global(target.name):
                raise self.global_write_error(target.name, target)
            symbol = self.lookup_variable(target.name, target)
            if symbol.is_const:
                self.raise_error(
                    f"لا يمكن تعديل قيمة الثابت '{target.name}'", target,
                    hint="الثوابت لا تتغير بعد تعريفها؛ استخدم متغيراً عادياً إذا أردت تعديل القيمة.",
                    length=len(target.name),
                )
            target_type = symbol.type
        else:
            target_type = self.analyze_value(target)
        val_type = self.analyze_value(node.value_expr)

        if UNKNOWN in (target_type, val_type):
            return None
        if not is_numeric(target_type) or not is_numeric(val_type):
            hint = None
            if node.op == "+" and target_type == "str":
                hint = "لإلحاق نص بآخر استخدم '..' (مثال: س = س .. \"نص\")."
            elif "bool" in (target_type, val_type):
                hint = "القيم المنطقية لا تدخل في العمليات الحسابية."
            elif node.op != "+" and target_type == "str":
                hint = "هذه العملية للأعداد فقط."
            self.raise_error(
                f"العملية '{op_text}' غير مدعومة للأنواع '{type_to_arabic(target_type)}' و '{type_to_arabic(val_type)}'",
                node, hint=hint, length=len(op_text),
            )
        if target_type == "int" and val_type == "float":
            self.raise_error(
                f"ناتج '{op_text}' هنا من النوع 'كسر' ولا يمكن تخزينه في موضع من النوع 'عدد'",
                node, hint="لا يوجد تحويل تلقائي من كسر إلى عدد.", length=len(op_text),
            )
        if (node.op in ("/", "%") and target_type == "int" and val_type == "int"
                and self._const_int_value(node.value_expr) == 0):
            self.raise_error(
                "القسمة على صفر", node,
                hint="المقسوم عليه هنا هو الصفر دائماً.", length=len(op_text),
            )
        return None

    # ------------------------------------------------------------ التحكم

    def check_condition(self, expr, what):
        """يفحص شرطاً (يجب أن يكون منطقياً) ويسجل الخطأ دون إيقاف فحص الجسم."""
        try:
            t = self.analyze_value(expr)
            if t not in ("bool", UNKNOWN):
                self.raise_error(
                    f"{what} يجب أن يكون قيمة منطقية (صواب/خطاء) لكنه من النوع '{type_to_arabic(t)}'",
                    expr,
                    hint="استخدم مقارنة مثل: س != 0   أو   س > 5",
                )
        except CompilerError as e:
            self.errors.append(e)

    def visit_IfNode(self, node):
        self.check_condition(node.condition, "شرط 'اذا'")
        self.analyze_block(node.body)
        if node.else_body:
            self.analyze_block(node.else_body)
        return None

    def visit_WhileNode(self, node):
        self.check_condition(node.condition, "شرط 'طالما'")
        old_in_loop = self.in_loop
        self.in_loop = True
        self.loop_depth += 1
        try:
            self.analyze_block(node.body)
        finally:
            self.loop_depth -= 1
            self.in_loop = old_in_loop
        return None

    def visit_ForInNode(self, node):
        is_range = is_range_call(node.iterable_expr, self.current_scope)
        try:
            if is_range:
                self.analyze_builtin(node.iterable_expr, in_loop_header=True)
                iter_type = UNKNOWN
            else:
                iter_type = self.analyze_value(node.iterable_expr)
        except CompilerError as e:
            self.errors.append(e)
            iter_type = UNKNOWN

        elem_type = "int" if is_range else UNKNOWN
        if iter_type != UNKNOWN:
            if isinstance(iter_type, tuple) and iter_type[0] in ("array", "list"):
                elem_type = iter_type[1]
            elif isinstance(iter_type, tuple) and iter_type[0] == "dict":
                elem_type = iter_type[1]
            else:
                hint = "لا يمكن التكرار على النصوص حالياً." if iter_type == "str" else \
                       "التكرار متاح للمصفوفات والقوائم (عناصرها) والقواميس (مفاتيحها) و مدى(البداية, النهاية)."
                self.report(
                    f"لا يمكن التكرار على النوع '{type_to_arabic(iter_type)}'",
                    node.iterable_expr, hint=hint,
                )

        old_in_loop = self.in_loop
        self.in_loop = True
        self.loop_depth += 1
        self.current_scope.define(node.item_name, Symbol(node.item_name, elem_type))
        try:
            self.analyze_block(node.body)
        finally:
            self.loop_depth -= 1
            self.in_loop = old_in_loop
        return None

    def visit_BreakNode(self, node):
        if self.loop_depth == 0:
            self.raise_error(
                "'توقف' لا يمكن استخدامها خارج حلقة", node,
                hint="تُستخدم داخل حلقة 'طالما' أو 'لكل' فقط.", length=len("توقف"),
            )
        return None

    def visit_ContinueNode(self, node):
        if self.loop_depth == 0:
            self.raise_error(
                "'تجاوز' لا يمكن استخدامها خارج حلقة", node,
                hint="تُستخدم داخل حلقة 'طالما' أو 'لكل' فقط.", length=len("تجاوز"),
            )
        return None

    def visit_SwitchNode(self, node):
        try:
            target_type = self.analyze_value(node.expr)
            if is_aggregate_like(target_type):
                self.raise_error(
                    f"لا يمكن استخدام النوع '{type_to_arabic(target_type)}' في 'حالات'",
                    node.expr,
                    hint="'حالات' تعمل مع الأعداد والنصوص والرموز والقيم المنطقية.",
                )
        except CompilerError as e:
            self.errors.append(e)
            target_type = UNKNOWN

        seen_default = False
        seen_patterns = {}
        for case in node.cases:
            if case.is_default:
                if seen_default:
                    self.report("الفرع الافتراضي 'حاله _' مكرر", case, hint="يُسمح بفرع افتراضي واحد فقط.")
                seen_default = True
            for pattern in case.patterns:
                try:
                    pt = self.analyze_value(pattern)
                    if (target_type != UNKNOWN and pt != UNKNOWN
                            and not (is_numeric(target_type) and is_numeric(pt))
                            and pt != target_type):
                        self.raise_error(
                            f"نوع الحالة '{type_to_arabic(pt)}' لا يطابق نوع التعبير '{type_to_arabic(target_type)}'",
                            pattern,
                        )
                except CompilerError as e:
                    self.errors.append(e)
                if isinstance(pattern, (StringNode, NumberNode, CharNode, BoolNode)):
                    pid = (type(pattern).__name__, pattern.value)
                    if pid in seen_patterns:
                        self.warn(
                            f"القيمة {pattern.value!r} مكررة في 'حالات'", pattern,
                            hint="سيُنفَّذ أول فرع مطابق فقط.",
                        )
                    seen_patterns[pid] = True
            self.analyze_block(case.body)
        return None

    # ------------------------------------------------------------- الهياكل

    def visit_StructDefNode(self, node):
        scope = self.current_scope
        if scope.contains_struct(node.struct_name):
            self.raise_error(
                f"الهيكل '{node.struct_name}' معرّف بالفعل", node,
                hint="اختر اسماً آخر للهيكل.",
            )
        self.warn_builtin_name(node.struct_name, node, "الهيكل")
        field_names = [f for f, _ in node.fields]
        for i, fname in enumerate(field_names):
            if fname in field_names[:i]:
                self.report(f"الحقل '{fname}' مكرر في الهيكل '{node.struct_name}'", node)

        fields = []
        for fname, fexpr in node.fields:
            ftype = None
            if fexpr is not None:
                try:
                    ftype = self.analyze_value(fexpr)
                except CompilerError as e:
                    self.errors.append(e)
                    ftype = UNKNOWN
            fields.append((fname, ftype, fexpr))
        scope.define_struct(node.struct_name, {"fields": fields, "node": node})
        return None

    def analyze_struct_init(self, node, name, args):
        sdef = self.current_scope.get_struct(name)
        fields = sdef["fields"]
        if len(args) > len(fields):
            for a in args:
                self.analyze_value(a)
            if fields:
                fphrase = noun_phrase(len(fields), "حقلاً واحداً", "حقلين", "حقول", "حقلاً")
                vphrase = noun_phrase(len(args), "قيمة واحدة", "قيمتان", "قيم", "قيمة")
                msg = f"الهيكل '{name}' يملك {fphrase} فقط لكن مُرّر {vphrase}"
                hint = "الحقول: " + "، ".join(f for f, _, _ in fields)
            else:
                msg = f"الهيكل '{name}' بلا حقول لكن مُرّرت له قيم"
                hint = "أضف حقولاً إلى تعريف الهيكل أو استدعِه بلا وسائط."
            self.raise_error(msg, node, hint=hint, length=len(name))
        types = []
        for i, (fname, default_type, _) in enumerate(fields):
            if i < len(args):
                t = self.analyze_value(args[i])
            elif default_type is not None:
                t = default_type
            else:
                t = "int"
                self.warn(
                    f"الحقل '{fname}' من الهيكل '{name}' بلا قيمة افتراضية ولم تُمرَّر قيمته",
                    node,
                    hint="سيُملأ بالصفر (عدد). مرّر قيمة له أو أعطه قيمة افتراضية في تعريف الهيكل.",
                    length=len(name),
                )
            types.append(t)
        return ("struct", name, tuple(f for f, _, _ in fields), tuple(types))

    def visit_StructInitNode(self, node):
        if not self.current_scope.contains_struct(node.struct_name):
            self.raise_error(f"الهيكل '{node.struct_name}' غير معرّف", node, length=len(node.struct_name))
        t = self.analyze_struct_init(node, node.struct_name, node.args)
        node.inferred_type = t
        return t

    def _struct_field(self, node, obj_type):
        if not (isinstance(obj_type, tuple) and obj_type[0] == "struct"):
            self.raise_error(
                f"النوع '{type_to_arabic(obj_type)}' لا يملك حقولاً", node,
                hint="الوصول بالنقطة (كائن.حقل) متاح للهياكل فقط.",
            )
        names, types = obj_type[2], obj_type[3]
        if node.field_name not in names:
            hint = did_you_mean(
                node.field_name, names,
                extra=("الحقول المتاحة: " + "، ".join(names)) if names else None,
            )
            self.raise_error(
                f"الهيكل '{obj_type[1]}' لا يملك حقلاً باسم '{node.field_name}'", node,
                hint=hint, length=len(node.field_name), column=node.column + 1,
            )
        return types[names.index(node.field_name)]

    def visit_GetFieldNode(self, node):
        obj_type = self.analyze_value(node.obj_expr)
        if obj_type == UNKNOWN:
            node.inferred_type = UNKNOWN
            return UNKNOWN
        t = self._struct_field(node, obj_type)
        node.inferred_type = t
        return t

    def visit_SetFieldNode(self, node):
        obj_type = self.analyze_value(node.obj_expr)
        val_type = self.analyze_value(node.value_expr)
        if UNKNOWN in (obj_type, val_type):
            return None
        field_type = self._struct_field(node, obj_type)
        self.check_assignable(
            field_type, val_type, node.value_expr,
            f"نوع القيمة '{type_to_arabic(val_type)}' لا يطابق نوع الحقل '{node.field_name}' "
            f"وهو '{type_to_arabic(field_type)}'",
        )
        return None

    # ------------------------------------------------------------- الدوال

    def visit_FuncDefNode(self, node):
        scope = self.current_scope
        if scope.contains_function(node.name):
            self.warn(
                f"الدالة '{node.name}' أُعيد تعريفها",
                node, hint="سيُستخدم التعريف الأحدث للاستدعاءات التي تليه.",
                length=len(node.name),
            )
        if scope.contains_struct(node.name):
            self.report(f"الاسم '{node.name}' مستخدم لهيكل بالفعل", node, length=len(node.name))
        self.warn_builtin_name(node.name, node, "الدالة")

        param_specs = []
        seen = []
        for pname, ptype in node.params:
            if pname in seen:
                self.report(f"اسم المعامل '{pname}' مكرر في الدالة '{node.name}'", node)
            seen.append(pname)
            try:
                m = re.search(re.escape(pname) + r"\s+" + re.escape(ptype), self._line_text(node))
                pcol = (m.end() - len(ptype) + 1) if m else None
                spec = self.resolve_declared(ptype, node, column=pcol)
                if spec in ("void", "none"):
                    self.raise_error(
                        f"لا يمكن أن يكون نوع المعامل '{pname}' هو '{type_to_arabic(spec)}'", node,
                        length=len(ptype), column=pcol,
                    )
            except CompilerError as e:
                self.errors.append(e)
                spec = UNKNOWN
            param_specs.append(spec)

        ret_type = UNKNOWN
        try:
            rcol = self.return_type_column(node)
            spec = self.resolve_declared(node.return_type, node, column=rcol)
            if spec == "none":
                self.raise_error(
                    "نوع الإرجاع 'لاشيء' غير مدعوم؛ استخدم 'فراغ' للدوال التي لا تُرجع قيمة", node,
                    length=len(node.return_type), column=rcol,
                )
            ret_type = spec
        except CompilerError as e:
            self.errors.append(e)

        info = {
            "node": node,
            "param_specs": param_specs,
            "ret_type": ret_type,
            "instances": {},
        }
        scope.define_function(node.name, info)
        self.function_infos.append(info)

        if ret_type not in ("void", UNKNOWN) and not self.always_returns(node.body):
            self.warn(
                f"الدالة '{node.name}' قد تنتهي دون إرجاع قيمة",
                node,
                hint="أضف 'ارجع قيمة' في نهاية الدالة وفي كل مسار من مسارات الشروط.",
                length=len(node.name),
            )
        return None

    def always_returns(self, stmts):
        for s in stmts:
            if isinstance(s, ReturnNode):
                return True
            if isinstance(s, IfNode) and s.else_body:
                if self.always_returns(s.body) and self.always_returns(s.else_body):
                    return True
        return False

    def visit_ReturnNode(self, node):
        func = self.current_func
        if func is None:
            if node.value_expr is not None:
                self.analyze_value(node.value_expr)
            self.raise_error(
                "'ارجع' لا يمكن استخدامها خارج دالة", node,
                hint="لإنهاء البرنامج يكفي أن تنتهي الجمل؛ 'ارجع' خاصة بالدوال.", length=len("ارجع"),
            )
        ret = func["ret_type"]
        if node.value_expr is None:
            if ret not in ("void", UNKNOWN):
                self.raise_error(
                    f"الدالة '{func['name']}' يجب أن تُرجع قيمة من النوع '{type_to_arabic(ret)}'", node,
                    hint="اكتب: ارجع القيمة", length=len("ارجع"),
                )
            return None
        vt = self.analyze_value(node.value_expr)
        if ret == "void":
            self.raise_error(
                f"الدالة '{func['name']}' من نوع 'فراغ' ولا يمكنها إرجاع قيمة", node,
                hint="غيّر نوع الإرجاع في تعريف الدالة، أو احذف القيمة بعد 'ارجع'.", length=len("ارجع"),
            )
        if ret == UNKNOWN or vt == UNKNOWN:
            return None
        if isinstance(ret, tuple):
            self.check_container_return(func, ret, vt, node)
            return None
        self.check_assignable(
            ret, vt, node.value_expr,
            f"نوع القيمة المرجعة '{type_to_arabic(vt)}' لا يطابق نوع الإرجاع المعلن '{type_to_arabic(ret)}' "
            f"للدالة '{func['name']}'",
        )
        return None

    def check_container_return(self, func, spec, vt, node):
        """دالة معلنة بإرجاع حاوية/هيكل: نوعها الدقيق يُحدَّد من أول 'ارجع' ويجب أن يتفق الباقي معه."""
        name = func["name"]
        if not self.matches_kind(spec, vt):
            self.raise_error(
                f"نوع القيمة المرجعة '{type_to_arabic(vt)}' لا يطابق نوع الإرجاع المعلن "
                f"'{type_to_arabic(spec)}' للدالة '{name}'",
                node.value_expr,
            )
        known = func["node"].return_types.get(func["key"])
        if known is None:
            func["node"].return_types[func["key"]] = vt
        elif known != vt:
            self.raise_error(
                f"الدالة '{name}' تُرجع '{type_to_arabic(known)}' في موضع و '{type_to_arabic(vt)}' في موضع آخر",
                node.value_expr,
                hint="يجب أن تُرجع الدالة النوع نفسه (بنفس نوع العناصر) في كل المسارات.",
            )

    def visit_FuncCallNode(self, node):
        name = node.name
        scope = self.current_scope
        if resolve_builtin(name, scope) is not None:
            return self.analyze_builtin(node)
        if scope.contains_struct(name):
            t = self.analyze_struct_init(node, name, node.args)
            node.inferred_type = t
            return t
        if scope.contains_function(name):
            t = self.analyze_call(node)
            node.inferred_type = t
            return t

        for a in node.args:
            self.analyze_value(a)

        if scope.lookup(name):
            self.raise_error(
                f"'{name}' متغير وليس دالة", node,
                hint="الأقواس () تُستخدم لاستدعاء الدوال فقط.", length=len(name),
            )
        hint = did_you_mean(
            name, self.callable_names(),
            extra="عرّف الدالة بـ 'داله' قبل استدعائها (يجب أن يظهر تعريفها في الملف قبل أول استدعاء).",
        )
        self.raise_error(f"الدالة أو الهيكل '{name}' غير معرّف", node, hint=hint, length=len(name))

    def warn_builtin_name(self, name, node, what):
        builtin = BUILTINS.get(name)
        if builtin is None:
            return
        if builtin.keyword:
            self.warn(
                f"الاسم '{name}' محجوز لدالة مدمجة", node,
                hint=f"الاستدعاء {name}(...) سيستخدم الدالة المدمجة دائماً؛ اختر اسماً آخر.",
            )
        else:
            verb = "تحجب" if what == "الدالة" else "يحجب"
            self.warn(
                f"{what} '{name}' {verb} الدالة المدمجة بالاسم نفسه", node,
                hint=f"بعد هذا التعريف لن تكون الدالة المدمجة '{name}' متاحة.",
            )

    def analyze_builtin(self, node, in_loop_header=False):
        """فحص موحّد لاستدعاء دالة مدمجة: عدد الوسائط ثم أنواعها (حسب الجدول)."""
        name = node.name
        builtin = BUILTINS[name]
        if builtin.joins_args:
            arg_types = [self.analyze_joined_arg(node, a, i) for i, a in enumerate(node.args, 1)]
        else:
            arg_types = [self.analyze_value(a) for a in node.args]

        count = len(node.args)
        lo, hi = builtin.min_args, builtin.max_args
        if count < lo or (hi is not None and count > hi):
            if hi is None:
                need = "تتطلب على الأقل " + noun_phrase(lo, "وسيطاً واحداً", "وسيطين", "وسطاء", "وسيطاً")
            elif lo == hi:
                need = ("لا تتطلب أي وسيط" if lo == 0 else
                        "تتطلب " + noun_phrase(lo, "وسيطاً واحداً", "وسيطين", "وسطاء", "وسيطاً"))
            elif lo == 0:
                need = "تقبل على الأكثر " + noun_phrase(hi, "وسيطاً واحداً", "وسيطين", "وسطاء", "وسيطاً")
            else:
                need = f"تتطلب من {lo} إلى {hi} وسطاء"
            got = ("لم يُمرَّر أي وسيط" if count == 0 else
                   "مُرّر " + noun_phrase(count, "وسيط واحد", "وسيطان", "وسطاء", "وسيطاً"))
            self.raise_error(
                f"'{name}' {need} لكن {got}", node,
                hint=f"الصيغة: {builtin.usage}", length=len(name),
            )

        if UNKNOWN not in arg_types:
            builtin.check(self, node, arg_types)
        if builtin.loop_only and not in_loop_header:
            self.raise_error(
                f"'{name}' تُستخدم فقط في رأس حلقة 'لكل'", node,
                hint=f"الصيغة: {builtin.usage}", length=len(name),
            )
        result = builtin.result_type(arg_types) if UNKNOWN not in arg_types else builtin.returns
        node.inferred_type = result
        return result

    def analyze_joined_arg(self, call, arg, position):
        """وسيط لدالة مدمجة تدمج وسائطها (اطبع، اقرأ): خطؤه يذكر رقم الوسيط."""
        t = self.analyze(arg)
        if t == "void":
            fname = arg.name if isinstance(arg, FuncCallNode) else None
            what = f"الدالة '{fname}' من نوع 'فراغ' ولا تُرجع قيمة" if fname else "هذا التعبير لا يُنتج قيمة"
            self.raise_error(
                f"الوسيط رقم {position} لـ '{call.name}' لا يمكن طباعته: {what}",
                arg,
                hint="استدعِها في سطر مستقل قبل هذا السطر، أو غيّر نوع إرجاعها إذا أردت طباعة نتيجتها.",
                length=len(fname) if fname else 1,
            )
        return t

    def analyze_call(self, node):
        name = node.name
        info = self.current_scope.get_function(name)
        fnode = info["node"]
        params = fnode.params

        arg_types = [self.analyze_value(a) for a in node.args]

        if len(node.args) != len(params):
            sig = "، ".join(f"{p} {t}" for p, t in params)
            need = ("لا تتطلب أي وسيط" if not params else
                    "تتطلب " + noun_phrase(len(params), "وسيطاً واحداً", "وسيطين", "وسطاء", "وسيطاً"))
            got = ("لم يُمرَّر أي وسيط" if not node.args else
                   "مُرّر " + noun_phrase(len(node.args), "وسيط واحد", "وسيطان", "وسطاء", "وسيطاً"))
            self.raise_error(
                f"الدالة '{name}' {need} لكن {got}", node,
                hint=f"التعريف: داله {name}({sig}) {fnode.return_type}", length=len(name),
            )

        resolved = []
        for (pname, ptype), spec, at, arg in zip(params, info["param_specs"], arg_types, node.args):
            if at == UNKNOWN or spec == UNKNOWN:
                resolved.append(at if spec == UNKNOWN else spec)
                continue
            if isinstance(spec, tuple):
                if not self.matches_kind(spec, at):
                    self.raise_error(
                        f"الوسيط للمعامل '{pname}' في الدالة '{name}' يجب أن يكون من النوع "
                        f"'{type_to_arabic(spec)}' لكن مُرّر '{type_to_arabic(at)}'",
                        arg,
                    )
                resolved.append(at)
            else:
                if not is_assignable(spec, at):
                    hint = "لا يوجد تحويل تلقائي من كسر إلى عدد." if (spec == "int" and at == "float") else None
                    self.raise_error(
                        f"الوسيط للمعامل '{pname}' في الدالة '{name}' يجب أن يكون من النوع "
                        f"'{type_to_arabic(spec)}' لكن مُرّر '{type_to_arabic(at)}'",
                        arg, hint=hint,
                    )
                resolved.append(spec)

        ret_spec = info["ret_type"]
        if UNKNOWN in resolved or ret_spec == UNKNOWN:
            return UNKNOWN if isinstance(ret_spec, tuple) else ret_spec

        key = tuple(resolved)
        if key not in info["instances"]:
            info["instances"][key] = "analyzing"
            errors_before = len(self.errors)
            self.analyze_function_body(info, resolved)
            info["instances"][key] = "done"
            if (isinstance(ret_spec, tuple) and key not in fnode.return_types
                    and len(self.errors) == errors_before):
                self.report(
                    f"الدالة '{name}' معلنة بنوع الإرجاع '{type_to_arabic(ret_spec)}' لكنها لا تُرجع أي قيمة",
                    fnode, hint="أضف 'ارجع القيمة' داخل الدالة.", length=len(name),
                )
        if not isinstance(ret_spec, tuple):
            return ret_spec

        concrete = fnode.return_types.get(key)
        if concrete is None:
            if info["instances"][key] == "analyzing":
                self.raise_error(
                    f"تعذّر تحديد نوع ما تُرجعه الدالة '{name}' عند هذا الاستدعاء العودي", node,
                    hint="اجعل حالة التوقف (ارجع بقيمة مباشرة) تسبق الاستدعاء العودي داخل الدالة.",
                    length=len(name),
                )
            return UNKNOWN
        return concrete

    def analyze_function_body(self, info, param_types):
        fnode = info["node"]
        saved = (self.current_scope, self.current_func, self.loop_depth, self.in_loop)
        # الأب هو النطاق العام: الدوال ترى المتغيرات العامة المعرّفة قبل استدعائها
        self.current_scope = SymbolTable(parent=self.main_scope)
        self.current_func = {
            "name": fnode.name, "ret_type": info["ret_type"], "node": fnode,
            "key": tuple(param_types), "global_reads": set(),
        }
        self.current_func_ret_type = info["ret_type"]
        self.loop_depth = 0
        self.in_loop = False
        try:
            for (pname, _), t in zip(fnode.params, param_types):
                self.current_scope.define(pname, Symbol(pname, t))
            self.analyze_block(fnode.body)
        finally:
            self.current_scope, self.current_func, self.loop_depth, self.in_loop = saved
            self.current_func_ret_type = self.current_func["ret_type"] if self.current_func else None

    # --------------------------------------------------------------- الختام

    def finalize(self):
        """يفحص الدوال التي لم تُستدعَ أبداً بأنواعها المعلنة؛ أخطاؤها تصبح تحذيرات."""
        for info in self.function_infos:
            if info["instances"] or info["ret_type"] == UNKNOWN:
                continue
            specs = info["param_specs"]
            if any(not isinstance(s, str) or s == UNKNOWN for s in specs):
                continue
            saved_errors = self.errors
            self.errors = []
            try:
                self.analyze_function_body(info, list(specs))
            finally:
                captured = self.errors
                self.errors = saved_errors
            for e in captured:
                self.warnings.append(CompilerError(
                    f"(في دالة لم تُستدعَ) {e.message}", e.line, e.column, self.source_code,
                    kind=PHASE_SEMANTIC, hint=e.hint, length=e.length,
                    severity=SEVERITY_WARNING, notes=e.notes,
                ))