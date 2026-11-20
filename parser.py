# my_compiler/parser.py

from .lexer import tokenize, ASSIGN_OPERATORS, OPTIONAL_MARK
from .tokens import (
    TOKEN_STRING, TOKEN_CHAR, TOKEN_NUMBER, TOKEN_FLOAT,
    TOKEN_BOOL, TOKEN_NONE, TOKEN_IDENT, TOKEN_OP, TOKEN_PUNCT,
    TOKEN_INDENT, TOKEN_DEDENT, TOKEN_NEWLINE, Token
)
from .ast_nodes import (
    TypeExpr, NumberNode, FloatNode, StringNode, CharNode, BoolNode, NoneNode,
    VarNode, IndexNode, BinaryOpNode, UnaryOpNode, ArrayNode,
    ListNode, DictNode, AssignNode, ConstAssignNode, IndexAssignNode, AugAssignNode, DerefAssignNode,
    GlobalDeclNode, ImportNode, BreakNode, ContinueNode, ForInNode, WhileNode, IfNode,
    CaseNode, SwitchNode, StructDefNode, StructFieldNode, StructInitNode, GetFieldNode, SetFieldNode,
    FuncDefNode, ReturnNode, FuncCallNode, ExternFuncNode, DeferNode, UnsafeBlockNode, UncheckedNode,
    NoDefaultNode, ErrorSetNode, ErrorValueNode, TryNode, CatchNode, EnumDefNode, CallExprNode, ErrorContextNode,
    TypeArgNode, TupleNode, DestructureNode, TaggedUnionPatternNode, GenericArgsNode,
    TraitDefNode, ImplementsNode,
)
from .diagnostics import CompilerError, CompilationFailed, PHASE_SYNTAX
from .builtin_funcs import BUILTINS, is_keyword_builtin

# وصف عربي لأنواع الرموز، يُستخدم في رسائل الأخطاء
TOKEN_TYPE_DESC = {
    TOKEN_STRING: "str",
    TOKEN_CHAR: "رمز مفرد",
    TOKEN_NUMBER: "عدد",
    TOKEN_FLOAT: "عدد كسري",
    TOKEN_BOOL: "قيمة منطقية",
    TOKEN_NONE: "nil",
    TOKEN_IDENT: "اسم",
    TOKEN_OP: "عامل أو قوس",
    TOKEN_PUNCT: "char",
}

# الجمل المركبة (تنتهي بكتلة) — لا يُفحص ما بعدها على نفس السطر
COMPOUND_STATEMENTS = (FuncDefNode, StructDefNode, IfNode, SwitchNode, WhileNode, ForInNode, UnsafeBlockNode,
                       ErrorSetNode, EnumDefNode, TraitDefNode)
# ما يُكتب بعد «خاتمه»: استدعاء أو إسناد (لا جملة تحكم ولا تعريف ولا خاتمه أخرى)
DEFERRABLE_STATEMENTS = (FuncCallNode, AssignNode, AugAssignNode, IndexAssignNode, SetFieldNode, DerefAssignNode)

MAX_SYNTAX_ERRORS = 20

# كلمات تبقى اسماً عادياً مع أنها ليست سياقية في KEYWORDS: «خطأ» قيمة خطأ قبل '.' وحدها (docs/errors-design.md)
NAME_KEYWORDS = frozenset({"error"})
_RESERVED = None


OPERATOR_METHODS = frozenset({"<", "<=", ">", ">=", "==", "!=", "+", "-", "*", "/", "%"})


def reserved_words():
    """الكلمات المحجوزة: لا تكون اسماً لمتغير ولا دالة ولا معامل ولا حقل ولا هيكل (KEYWORDS غير السياقية وصيغها)."""
    global _RESERVED
    if _RESERVED is None:
        from .language import KEYWORDS      # متأخراً: language يستورد ما يستورد هذا الملف
        words = set()
        for kw in KEYWORDS:
            if not kw.contextual and kw.word not in NAME_KEYWORDS:
                words.add(kw.word)
                words.update(kw.aliases)
        _RESERVED = frozenset(words)
    return _RESERVED
# حدود صريحة للتعقيد (المحلل والمراحل التالية عودية): تجاوزها خطأ نحوي واضح لا خطأ داخلي
MAX_EXPRESSION_DEPTH = 500      # عمق تداخل الأقواس، أو طول سلسلة عمليات في تعبير واحد
MAX_BLOCK_DEPTH = 200           # عمق تداخل الكتل (اذا داخل طالما داخل داله ...)


class Parser:
    def __init__(self, tokens, source_code=""):
        self.tokens = tokens
        self.pos = 0
        self.source_code = source_code
        self.errors = []
        self.expression_depth = 0
        self.block_depth = 0
        self.ended_with_block = False   # جملة انتهت بكتلة «والا اسم:» (لا سطر جديد ينتظر بعدها)
        self.enclosing_function = None      # اسم الدالة التي يُحلَّل جسمها الآن

    # ---------------------------------------------------------------- أدوات

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def describe(self, tok):
        if tok is None:
            return "نهاية الملف"
        if tok.type == TOKEN_NEWLINE:
            return "نهاية السطر"
        if tok.type == TOKEN_INDENT:
            return "مسافة بادئة غير متوقعة"
        if tok.type == TOKEN_DEDENT:
            return "نهاية الكتلة"
        if tok.type == TOKEN_STRING:
            return f'النص "{tok.value}"'
        if tok.type == TOKEN_CHAR:
            return f"الرمز '{tok.value}'"
        if tok.type == TOKEN_NONE:
            return "'لاشيء'"
        if tok.type == TOKEN_BOOL:
            return "'صواب'" if tok.value else "'خطاء'"
        return f"'{tok.value}'"

    def _tok_length(self, tok):
        if tok is None:
            return 1
        if tok.type in (TOKEN_NEWLINE, TOKEN_INDENT, TOKEN_DEDENT):
            return 1
        if tok.type == TOKEN_STRING:
            return len(str(tok.value)) + 2
        if tok.type == TOKEN_NONE:
            return len("nil")
        if tok.type == TOKEN_BOOL:
            return len("true") if tok.value else len("false")
        return max(1, len(str(tok.value)))

    def error(self, message, tok=None, hint=None):
        """يبني خطأً نحوياً مع موضع الرمز (استخدمه مع raise)."""
        if tok is None:
            tok = self.peek()
        if tok is None and self.tokens:
            tok = self.tokens[-1]
        line = tok.line if tok else 0
        column = tok.column if tok else 0
        return CompilerError(
            message, line, column, self.source_code,
            kind=PHASE_SYNTAX, hint=hint, length=self._tok_length(tok),
        )

    def consume(self, expected_type=None, expected_val=None, hint=None, what=None):
        tok = self.peek()
        if expected_val is not None:
            expected_desc = what or f"'{expected_val}'"
        elif expected_type:
            expected_desc = what or TOKEN_TYPE_DESC.get(expected_type, str(expected_type))
        else:
            expected_desc = what or "char"

        if not tok:
            raise self.error(f"انتهى الملف قبل اكتمال الجملة: متوقع {expected_desc}", hint=hint)
        if (expected_type and tok.type != expected_type) or \
           (expected_val is not None and tok.value != expected_val):
            if tok.type == TOKEN_NEWLINE:
                raise self.error(f"انتهى السطر بشكل مفاجئ: متوقع {expected_desc}", tok, hint)
            raise self.error(f"متوقع {expected_desc} لكن وُجد {self.describe(tok)}", tok, hint)
        self.pos += 1
        return tok

    def check_name(self, tok):
        """رمز اسمٍ يعرّفه البرنامج أو يستعمله قيمة: الكلمة المحجوزة لا تكون اسماً."""
        if tok is not None and tok.type == TOKEN_IDENT and tok.value in reserved_words():
            raise self.error(f"'{tok.value}' كلمة محجوزة ولا تكون اسماً", tok,
                             hint=f"سمّه  {tok.value}_  أو اسماً يصف ما فيه.")
        return tok

    def binding(self, tok):
        """
        اسم متغير أو معامل أو ثابت (لا حقل): اسم دالة مدمجة لا تُستدعى إلا بقوسين (اطبع، طول، اضف) لا يكونه (0.14.0)،
        لأن كل ذكر له بلا قوسين يُقرأ استدعاءً ناقصاً. كان يُقبل معاملاً ثم ينكسر أول استعمال له برسالة لا تذكر السبب.
        """
        if tok is not None and tok.type == TOKEN_IDENT and is_keyword_builtin(tok.value):
            raise self.error(f"'{tok.value}' اسم دالة مدمجة ولا يكون اسم متغير أو معامل", tok,
                             hint=f"سمّه اسماً آخر ({tok.value}_ أو اسماً يصف ما فيه)؛ و{tok.value}(...) تبقى الدالة "
                                  f"المدمجة. اسم حقل الهيكل بهذا الاسم يجوز (س.{tok.value}).")
        return tok

    def name(self, what=None, hint=None):
        """يستهلك اسماً يعرّفه البرنامج (متغير، دالة، معامل، حقل، هيكل، تعداد وأعضاؤه، خطأ، اسم مستعار)."""
        return self.check_name(self.consume(TOKEN_IDENT, what=what, hint=hint))

    def extra_comma_error(self, comma_tok, call_name):
        return self.error(
            f"فاصلة زائدة في وسائط '{call_name}': لا توجد قيمة بعدها" if comma_tok is not self.peek()
            else f"فاصلة زائدة في وسائط '{call_name}': لا توجد قيمة قبلها",
            comma_tok,
            hint=f"احذف الفاصلة الزائدة، أو أضف القيمة الناقصة. مثال: {call_name}(قيمة, قيمة)",
        )

    def parse_type(self, what, hint=None):
        """النوع المكتوب، وبعده «؟» للنوع الاختياري (منذ 0.11.0): نص؟   قائمة[عدد]؟   !نص؟"""
        texpr = self._parse_type_base(what, hint)
        if self.is_punct(OPTIONAL_MARK) and not getattr(texpr, "fallible", False):
            mark = self.consume(TOKEN_PUNCT, OPTIONAL_MARK)
            texpr = TypeExpr("؟", [texpr], line=texpr.line, column=texpr.column, optional=True)
            if self.is_punct(OPTIONAL_MARK):
                raise self.error("'؟' مرة واحدة: النوع الاختياري لا يكون اختيارياً مرة أخرى", self.peek(),
                                 hint="اكتب ن؟ مرة واحدة: قيمته من النوع ن أو لاشيء.")
            texpr.mark_column = mark.column
        return texpr

    def parse_tuple_type(self, what):
        """
        نوع الصف (0.14.0، design-types-survey القرار 2): (خارج عدد64, باقي عدد64)، حقلان فأكثر بأسماء وأنواع. يُكتب حيث يُكتب
        نوع: نوع إرجاع، ومتغير، ومعامل، وعنصر قائمة.
        """
        tuple_hint = "الصف يُكتب بأسماء حقوله وأنواعها:  (خارج عدد64, باقي عدد64)"
        open_tok = self.consume(TOKEN_OP, "(")
        names, types = [], []
        while True:
            name_tok = self.name(what="اسم حقل في الصف", hint=tuple_hint)
            if name_tok.value in names:
                raise self.error(f"الحقل '{name_tok.value}' مكرر في الصف", name_tok, hint=tuple_hint)
            names.append(name_tok.value)
            types.append(self.parse_type(f"نوع الحقل '{name_tok.value}' في الصف", tuple_hint))
            if not self.is_punct(","):
                break
            self.consume(TOKEN_PUNCT, ",")
        self.consume(TOKEN_OP, ")", hint=tuple_hint)
        if len(names) < 2:
            raise self.error("الصف حقلان فأكثر", open_tok,
                             hint="لقيمة واحدة اكتب نوعها وحده؛ والصف:  (خارج عدد64, باقي عدد64)")
        return TypeExpr("()", types, line=open_tok.line, column=open_tok.column, fields=names)

    def _parse_type_base(self, what, hint=None):
        """
        نوع مكتوب: اسم (عدد، نقطة) أو حاوية بأنواع عناصرها:
            قائمة[عدد]   قاموس[نص, عدد]   مصفوفة[عدد, 3]   قائمة[قائمة[كسر]]
        """
        if self.is_op("!"):
            # !ن: نوع إرجاع دالة قد تفشل (المحلل الدلالي يقصره على نوع الإرجاع)
            bang = self.consume(TOKEN_OP, "!")
            error_set = None
            if self.is_punct("{"):
                # !{ا, ب} ن: الأخطاء التي قد ترجعها الدالة (0.11.0، docs/design-0.11.md القسم 2.7)
                self.consume(TOKEN_PUNCT, "{")
                set_hint = "الصيغة:  داله ف(...) !{غير_موجود, ممنوع} نص:"
                error_set = []
                if not self.is_punct("}"):
                    while True:
                        error_set.append(self.consume(TOKEN_IDENT, what="اسم خطأ في المجموعة", hint=set_hint).value)
                        if not self.is_punct(","):
                            break
                        self.consume(TOKEN_PUNCT, ",")
                self.consume(TOKEN_PUNCT, "}", hint=set_hint)
            inner = self.parse_type(what, hint)
            return TypeExpr("!", [inner], line=bang.line, column=bang.column, fallible=True, error_set=error_set)
        if self.is_op("("):
            return self.parse_tuple_type(what)
        name_tok = self.consume(TOKEN_IDENT, what=what, hint=hint)
        if name_tok.value == "func" and self.is_op("("):
            # نوع الدالة: داله(نوع, ...) نوع_الإرجاع  (مؤشر دالة)
            fn_hint = "نوع الدالة يُكتب: داله(عدد, نص) كسر   (أنواع المعاملات بلا أسماء، ثم نوع الإرجاع)"
            self.consume(TOKEN_OP, "(")
            params = []
            if not self.is_op(")"):
                while True:
                    params.append(self.parse_type("نوع معامل في نوع الدالة", fn_hint))
                    if self.is_punct(","):
                        self.consume(TOKEN_PUNCT, ",")
                    else:
                        break
            self.consume(TOKEN_OP, ")", hint=fn_hint)
            ret = self.parse_type("نوع إرجاع الدالة بعد ')'", fn_hint)
            return TypeExpr("func", params + [ret], line=name_tok.line, column=name_tok.column, function=True)
        qualifier, start_tok = None, name_tok
        after_dot = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
        if self.is_punct(".") and after_dot is not None and after_dot.type == TOKEN_IDENT:
            # نوع مؤهَّل: وحدة.هيكل، ومعمَّماً كذلك: وحدة.كومة[عدد64] (0.17.3)
            self.consume(TOKEN_PUNCT, ".")
            qualifier = name_tok.value
            name_tok = self.consume(TOKEN_IDENT)
        args = []
        if self.is_punct("["):
            self.consume(TOKEN_PUNCT, "[")
            type_hint = "أمثلة: قائمة[عدد64]   قاموس[نص, عدد64]   مصفوفة[عدد64, 3]"
            while True:
                tok = self.peek()
                if tok is not None and tok.type == TOKEN_NUMBER:
                    args.append(self.consume(TOKEN_NUMBER).value)       # حجم المصفوفة
                else:
                    args.append(self.parse_type(f"نوع داخل '{name_tok.value}[...]'", type_hint))
                if self.is_punct(","):
                    self.consume(TOKEN_PUNCT, ",")
                else:
                    break
            self.consume(TOKEN_PUNCT, "]", hint=f"هل نسيت إغلاق نوع '{name_tok.value}[...]' بـ ']'؟ {type_hint}")
        return TypeExpr(name_tok.value, args, line=start_tok.line, column=name_tok.column, qualifier=qualifier)

    def parse_struct_field(self):
        """حقل هيكل:  الاسم النوع   أو   الاسم النوع = قيمة_افتراضية   (والقديمة: الاسم [= قيمة])."""
        field_hint = "الحقل يُكتب: الاسم النوع   أو   الاسم النوع = قيمة_افتراضية"
        name_tok = self.peek()
        if name_tok.type != TOKEN_IDENT:
            raise self.error("تعريف حقل غير صالح داخل الهيكل", name_tok, hint=field_hint)
        self.name()
        type_expr = None
        if self.peek() and self.peek().type == TOKEN_IDENT:
            type_expr = self.parse_type(f"نوع الحقل '{name_tok.value}'")
        default = None
        if self.is_punct("="):
            self.consume(TOKEN_PUNCT, "=")
            default = self.parse_expression()
        end = self.peek()
        if end is not None and end.type not in (TOKEN_NEWLINE, TOKEN_DEDENT):
            raise self.error("تعريف حقل غير صالح داخل الهيكل", end, hint=field_hint)
        return StructFieldNode(name_tok.value, type_expr, default, line=name_tok.line, column=name_tok.column)

    def try_generic_args(self, node, bracket_tok):
        """
        معاملات نوع صريحة بأكثر من نوع بعد اسم (0.16.0): زوج[نص, عدد64](...). الفاصلة داخل '[' بعد اسم
        ليست فهرسة (الفهرسة فهرس واحد)، فتُقرأ أنواعاً. ترجع العقدة، أو None فتُقرأ فهرسةً كما كانت.
        '[' مستهلكة مسبقاً؛ وعند الفشل يُستعاد الموضع إلى ما بعدها.
        """
        if not isinstance(node, VarNode):
            return None
        save = self.pos
        try:
            texprs = []
            while True:
                texprs.append(self.parse_type("معامل نوع صريح"))
                if self.is_punct(","):
                    self.consume(TOKEN_PUNCT, ",")
                    continue
                break
            if len(texprs) < 2 or not self.is_punct("]"):
                self.pos = save
                return None
            self.consume(TOKEN_PUNCT, "]")
            # يتبعها '(' لبناء هيكل، أو '.' لعضو تعداد معمَّم (اما[نص, عدد64].يسار(...))
            after = self.peek()
            if not (self.is_op("(") or (after is not None and after.type == TOKEN_PUNCT and after.value == ".")):
                self.pos = save
                return None
        except CompilerError:
            self.pos = save
            return None
        return GenericArgsNode(node.name, texprs, line=bracket_tok.line, column=bracket_tok.column)

    def parse_type_params(self, example):
        """
        معاملات النوع بين قوسين مربعين بعد اسم دالة أو هيكل أو تعداد: [ن, م]، ولكل منها قيد اختياري
        [ن يحقق قابل_للمقارنة و قابل_للطباعة] (0.17.0، design-generics 5.4: الفصل بـ«و»).
        يرجع (الأسماء، {الاسم: أسماء السمات}، مواضع الأسماء). والمواضع بترتيب الأسماء، كل منها
        (سطر، عمود)، فتشير رسائل الخطأ إلى المعامل المخطئ نفسه لا إلى أول السطر (0.17.1).
        """
        type_params, constraints, sites = [], {}, []
        if self.is_punct("["):
            self.consume(TOKEN_PUNCT, "[")
            tp_hint = f"معاملات النوع أسماء مفصولة بفواصل: {example}"
            while True:
                tp_tok = self.name(what="اسم معامل النوع", hint=tp_hint)
                type_params.append(tp_tok.value)
                sites.append((tp_tok.line, tp_tok.column))
                traits = self.parse_trait_constraint(tp_tok.value)
                if traits:
                    constraints[tp_tok.value] = traits
                if self.is_punct(","):
                    self.consume(TOKEN_PUNCT, ",")
                elif self.is_punct("]"):
                    break
                else:
                    raise self.error("متوقع ',' أو ']' بعد اسم معامل النوع", self.peek() or tp_tok, hint=tp_hint)
            self.consume(TOKEN_PUNCT, "]", hint="هل نسيت إغلاق معاملات النوع بـ ']'؟")
        return type_params, constraints, sites

    def operator_or_name(self, hint):
        """اسم دالة في سمة: اسم عادي، أو اسم عامل (داله < و داله ==) كما في design-numerics 8.2."""
        tok = self.peek()
        if tok is not None and tok.type == TOKEN_OP and tok.value in OPERATOR_METHODS:
            return self.consume(TOKEN_OP)
        return self.name(what="اسم الدالة في السمة", hint=hint)

    def parse_method_signature(self, name, hint):
        """(المعامل النوع, ...) نوع_الإرجاع — توقيع بلا جسم في سمة."""
        self.consume(TOKEN_OP, "(", hint=hint)
        params = []
        if not self.is_op(")"):
            while True:
                p_tok = self.name(what="اسم المعامل", hint=hint)
                p_type = self.parse_type(f"نوع المعامل '{p_tok.value}'", hint=hint)
                params.append((p_tok.value, p_type))
                if self.is_punct(","):
                    self.consume(TOKEN_PUNCT, ",")
                else:
                    break
        self.consume(TOKEN_OP, ")", hint="هل نسيت إغلاق قوس المعاملات؟")
        ret = self.parse_type(f"نوع إرجاع '{name}' بعد ')'", hint=hint)
        return params, ret

    def parse_trait_constraint(self, owner):
        """«يحقق سمة [و سمة ...]» بعد اسم معامل نوع أو اسم نوع. يرجع أسماء السمات، أو () إن لم تكن."""
        tok = self.peek()
        if tok is None or tok.type != TOKEN_IDENT or tok.value != "impl":
            return ()
        self.consume(TOKEN_IDENT, "impl")
        hint = f"الصيغة: {owner} يحقق قابل_للمقارنة   أو   {owner} يحقق قابل_للمقارنة و قابل_للتجزئة"
        traits = []
        while True:
            traits.append(self.name(what="اسم السمة بعد 'يحقق'", hint=hint).value)
            nxt = self.peek()
            if nxt is not None and nxt.type == TOKEN_IDENT and nxt.value == "and":
                self.consume(TOKEN_IDENT, "and")
                continue
            break
        return tuple(traits)

    def parse_signature(self, sig_hint):
        """الاسم[ن](المعامل النوع, ...) نوع_الإرجاع — يرجع (رمز الاسم، المعاملات، نوع الإرجاع، معاملات_النوع)."""
        # اسم عادي، أو اسم عامل (داله < و داله ==): عوامل أنواع المبرمج (design-numerics 8.2)
        func_name_tok = self.operator_or_name(sig_hint)
        # معاملات النوع الصريحة: داله اكبر[ن](ا ن, ب ن) ن:
        type_params, type_constraints, type_sites = self.parse_type_params("داله اكبر[ن](ا ن, ب ن) ن:")
        self.consume(TOKEN_OP, "(", hint=sig_hint)
        params = []
        if not self.is_op(")"):
            while True:
                param_name_tok = self.binding(self.name(what="اسم المعامل", hint=sig_hint))
                param_type = self.parse_type(
                    f"نوع المعامل '{param_name_tok.value}'",
                    hint="كل معامل يُكتب هكذا: الاسم النوع — مثال: داله جمع(أ عدد64, ب عدد64) عدد64:",
                )
                params.append((param_name_tok.value, param_type))
                if self.is_punct(","):
                    self.consume(TOKEN_PUNCT, ",")
                else:
                    break
        self.consume(TOKEN_OP, ")", hint="هل نسيت إغلاق قوس المعاملات؟")
        ret_type = self.parse_type(
            "نوع الإرجاع بعد ')'",
            hint="اكتب نوع الإرجاع (مثل: عدد64، نص، قائمة[عدد64]، فراغ) ثم ':'.",
        )
        return func_name_tok, params, ret_type, type_params, type_constraints, type_sites

    def is_punct(self, value):
        tok = self.peek()
        return bool(tok and tok.type == TOKEN_PUNCT and tok.value == value)

    def is_op(self, value):
        tok = self.peek()
        return bool(tok and tok.type == TOKEN_OP and tok.value == value)

    def skip_newlines(self):
        while self.peek() and self.peek().type == TOKEN_NEWLINE:
            self.pos += 1

    # ------------------------------------------------------------- البرنامج

    def parse_program(self):
        statements = []
        while self.peek():
            if self.peek().type in (TOKEN_NEWLINE, TOKEN_INDENT, TOKEN_DEDENT):
                self.pos += 1
                continue
            start = self.pos
            try:
                stmt = self.parse_statement()
                if stmt:
                    statements.append(stmt)
            except CompilerError as e:
                self.errors.append(e)
                if len(self.errors) >= MAX_SYNTAX_ERRORS:
                    break
                self.synchronize(start)
        if self.errors:
            raise CompilationFailed(self.errors)
        return statements

    def synchronize(self, start):
        """
        بعد خطأ نحوي: نتجاوز بقية السطر، **وكتلته المضمَّنة إن فتح كتلة**، ونكمل لنجد أخطاء أخرى.
        جسم الكتلة ليس جملاً مستقلة (حقول هيكل، وأعضاء تعداد...)، فقراءته جملاً تُولّد أخطاء
        متتالية لا معنى لها (E0027 بعد E0511 مثلاً). 0.17.1.
        """
        if self.pos <= start:
            self.pos = start + 1
        while self.peek() and self.peek().type != TOKEN_NEWLINE:
            self.pos += 1
        save = self.pos
        while self.peek() and self.peek().type == TOKEN_NEWLINE:
            self.pos += 1
        if not (self.peek() and self.peek().type == TOKEN_INDENT):
            self.pos = save         # لا كتلة بعده: نبقى عند نهاية السطر كما كان
            return
        depth = 0
        while self.peek():
            kind = self.peek().type
            self.pos += 1
            if kind == TOKEN_INDENT:
                depth += 1
            elif kind == TOKEN_DEDENT:
                depth -= 1
                if depth == 0:
                    return

    # --------------------------------------------------------------- الجمل

    def parse_block(self, owner_desc):
        """يقرأ جسم كتلة: إما سطراً مضمّناً أو كتلة بمسافة بادئة."""
        self.block_depth += 1
        try:
            if self.block_depth > MAX_BLOCK_DEPTH:
                raise self.error(
                    f"تداخل الكتل أعمق مما يدعمه المجمّع (أكثر من {MAX_BLOCK_DEPTH} مستوى)",
                    hint="انقل جزءاً من الكود إلى دالة مستقلة.",
                )
            return self._parse_block(owner_desc)
        finally:
            self.block_depth -= 1

    def _parse_block(self, owner_desc):
        self.skip_newlines()
        body = []
        if self.peek() and self.peek().type == TOKEN_INDENT:
            self.consume(TOKEN_INDENT)
            while self.peek() and self.peek().type != TOKEN_DEDENT:
                if self.peek().type == TOKEN_NEWLINE:
                    self.pos += 1
                    continue
                stmt = self.parse_statement()
                if stmt:
                    body.append(stmt)
            if self.peek() and self.peek().type == TOKEN_DEDENT:
                self.consume(TOKEN_DEDENT)
        else:
            nxt = self.peek()
            if nxt is None or nxt.type == TOKEN_DEDENT:
                raise self.error(
                    f"{owner_desc} بحاجة إلى جسم (كتلة) بعد النقطتين",
                    nxt or self.tokens[-1],
                    hint="اكتب الجسم في السطر التالي بمسافة بادئة، أو على نفس السطر بعد ':'.",
                )
            stmt = self.parse_statement()
            if stmt:
                body.append(stmt)
        return body

    def parse_statement(self):
        tok = self.peek()
        if not tok:
            return None
        self.ended_with_block = False
        node = self._parse_statement()
        if node is not None and not isinstance(node, COMPOUND_STATEMENTS) and not self.ended_with_block:
            nxt = self.peek()
            if nxt is not None and nxt.type not in (TOKEN_NEWLINE, TOKEN_DEDENT):
                raise self.error(
                    f"رمز غير متوقع {self.describe(nxt)} بعد نهاية الجملة",
                    nxt,
                    hint="اكتب كل جملة في سطر مستقل، وتأكد من الفواصل ',' بين العناصر ومن توازن الأقواس.",
                )
        return node

    def _starts_global_decl(self):
        nxt = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
        after = self.tokens[self.pos + 2] if self.pos + 2 < len(self.tokens) else None
        if nxt is None or nxt.type != TOKEN_IDENT:
            return False
        return not (after is not None and after.type == TOKEN_PUNCT and after.value == "=")

    def _parse_statement(self):
        tok = self.peek()
        if not tok:
            return None
        nxt = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
        if nxt is not None and nxt.type == TOKEN_PUNCT and (nxt.value == "=" or nxt.value in ASSIGN_OPERATORS):
            # «خاتمه = 3»: كلمة محجوزة اسماً، قبل أن تُقرأ بداية جملتها
            self.check_name(tok)

        # استورد مكتبه   /   استورد "ادوات/نصوص"   /   استورد مكتبه باسم م
        if tok.type == TOKEN_IDENT and tok.value == "import":
            import_hint = 'الصيغة: استورد اسم_الوحدة   أو   استورد "مسار/الملف"   وبعدها اختيارياً: باسم الاسم'
            t_import = self.consume(TOKEN_IDENT, "import")
            target = self.peek()
            if target is not None and target.type == TOKEN_STRING:
                self.consume(TOKEN_STRING)
                quoted = True
            elif target is not None and target.type == TOKEN_IDENT:
                self.consume(TOKEN_IDENT)
                quoted = False
            else:
                raise self.error("متوقع اسم وحدة أو مسار ملف بعد 'استورد'", target or t_import, hint=import_hint)
            alias = None
            if self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "as":
                self.consume(TOKEN_IDENT, "as")
                alias = self.name(what="الاسم بعد 'باسم'", hint=import_hint).value
            return ImportNode(target.value, quoted=quoted, alias=alias, line=t_import.line, column=t_import.column)

        # خاص داله ... / خاص هيكل ... / خاص ثابت ... / خاص تعداد ...  («خاص» محجوزة منذ 0.11.0)
        if tok.type == TOKEN_IDENT and tok.value == "private":
            nxt = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
            if nxt is not None and nxt.type == TOKEN_IDENT and nxt.value in ("func", "struct", "cstruct", "const", "extern", "danger", "enum"):
                self.consume(TOKEN_IDENT, "private")
                node = self._parse_statement()
                node.private = True
                return node

        # خطر:  (كتلة)   أو   خطر داله ...   — المنطقة الخطرة (docs/low-level.md). «خطر» كلمة محجوزة.
        if tok.type == TOKEN_IDENT and tok.value == "danger":
            t_unsafe = self.consume(TOKEN_IDENT, "danger")
            nxt = self.peek()
            if nxt is not None and nxt.type == TOKEN_IDENT and nxt.value == "func":
                node = self._parse_statement()
                node.unsafe = True
                return node
            self.consume(TOKEN_PUNCT, ":", hint="الصيغة:  خطر:  ثم الكتلة في السطور التالية، أو  خطر داله الاسم(...) النوع:")
            body = self.parse_block("المنطقة 'خطر'")
            return UnsafeBlockNode(body, line=t_unsafe.line, column=t_unsafe.column)

        # بلا_فحص حاوية[فهرس] = قيمة  (كلمة سياقية: قبل اسم فقط)
        if tok.type == TOKEN_IDENT and tok.value == "unchecked":
            nxt = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
            if nxt is not None and nxt.type == TOKEN_IDENT:
                t_unchecked = self.consume(TOKEN_IDENT, "unchecked")
                node = self._parse_statement()
                node.unchecked = t_unchecked
                return node

        # تعريف ثابت
        if tok.type == TOKEN_IDENT and tok.value == "const":
            t_const = self.consume(TOKEN_IDENT, "const")
            var_name_tok = self.binding(self.name(
                what="اسم الثابت بعد 'ثابت'",
                hint="الصيغة: ثابت الاسم = القيمة   أو   ثابت الاسم النوع = القيمة",
            ))
            expected_type = None
            if self.peek() and self.peek().type == TOKEN_IDENT:
                expected_type = self.parse_type("نوع الثابت")
            self.consume(
                TOKEN_PUNCT, "=",
                hint="الصيغة: ثابت الاسم = القيمة",
            )
            val_expr = self.parse_expression()
            return ConstAssignNode(var_name_tok.value, val_expr, expected_type=expected_type, line=t_const.line, column=t_const.column)

        # التصريح بمتغيرات عامة داخل دالة: عام س, ص  («عام» محجوزة منذ 0.11.0)
        if tok.type == TOKEN_IDENT and tok.value == "global" and self._starts_global_decl():
            t_global = self.consume(TOKEN_IDENT, "global")
            names = []
            while True:
                name_tok = self.binding(self.name(what="اسم متغير عام", hint="الصيغة: عام الاسم   أو   عام الاسم, الاسم"))
                names.append((name_tok.value, name_tok.column))
                if self.is_punct(","):
                    self.consume(TOKEN_PUNCT, ",")
                else:
                    break
            return GlobalDeclNode(names, line=t_global.line, column=t_global.column)

        # أمر توقف
        if tok.type == TOKEN_IDENT and tok.value == "stop":
            t = self.consume(TOKEN_IDENT, "stop")
            return BreakNode(line=t.line, column=t.column)

        # أمر تجاوز
        if tok.type == TOKEN_IDENT and tok.value == "skip":
            t = self.consume(TOKEN_IDENT, "skip")
            return ContinueNode(line=t.line, column=t.column)

        # خارجي "مكتبة" داله الاسم(المعامل النوع, ...) نوع_الإرجاع باسم "اسم_C"
        if tok.type == TOKEN_IDENT and tok.value == "extern":
            extern_hint = 'الصيغة: خارجي "المكتبة" داله الاسم(المعامل النوع, ...) نوع_الإرجاع باسم "اسم_الدالة_في_C"'
            t_extern = self.consume(TOKEN_IDENT, "extern")
            library = None
            if self.peek() and self.peek().type == TOKEN_STRING:
                library = self.consume(TOKEN_STRING).value
            self.consume(TOKEN_IDENT, "func", hint=extern_hint)
            name_tok, params, ret_type, extern_tparams, _, extern_sites = self.parse_signature(extern_hint)
            if extern_tparams:
                # دالة C نوع واحد بتوقيع ثابت؛ والمعمَّمة بميم تستدعيها بأنواعها الملموسة (design-generics 8)
                raise self.error(f"الدالة الخارجية '{name_tok.value}' لا تكون معمَّمة",
                                 Token(TOKEN_IDENT, extern_tparams[0], *extern_sites[0]),
                                 hint="احذف معاملات النوع؛ ونوع المعامل في C يُكتب ملموساً.")
            c_name = None
            if self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "as":
                self.consume(TOKEN_IDENT, "as")
                c_tok = self.peek()
                if c_tok is None or c_tok.type != TOKEN_STRING:
                    raise self.error("متوقع اسم الدالة في C بين علامتي اقتباس بعد 'باسم'", c_tok or t_extern,
                                     hint=extern_hint)
                c_name = self.consume(TOKEN_STRING).value
            if self.is_punct(":"):
                raise self.error("الدالة الخارجية تصريح بلا جسم: لا ':' بعدها", self.peek(), hint=extern_hint)
            return ExternFuncNode(name_tok.value, params, ret_type, library=library, c_name=c_name,
                                  line=t_extern.line, column=t_extern.column)

        # تعريف دالة
        if tok.type == TOKEN_IDENT and tok.value == "func":
            sig_hint = "الصيغة: داله الاسم(المعامل النوع, ...) نوع_الإرجاع:"
            t_func = self.consume(TOKEN_IDENT, "func")
            if self.enclosing_function is not None:
                raise self.error(
                    f"الدوال المتداخلة غير مدعومة: تعريف دالة داخل الدالة '{self.enclosing_function}'", t_func,
                    hint="عرّف الدالة في المستوى الأعلى من الملف (خارج أي دالة)، ومرّر لها ما تحتاجه معاملات.",
                )
            func_name_tok, params, ret_type, type_params, type_constraints, type_sites = self.parse_signature(sig_hint)
            self.consume(TOKEN_PUNCT, ":", hint="هل نسيت ':' في نهاية سطر تعريف الدالة؟")

            self.enclosing_function = func_name_tok.value
            try:
                body = self.parse_block(f"الدالة '{func_name_tok.value}'")
            finally:
                self.enclosing_function = None
            fn = FuncDefNode(func_name_tok.value, params, ret_type, body,
                             type_params=type_params, line=t_func.line, column=t_func.column)
            fn.type_constraints = type_constraints
            fn.type_param_sites = type_sites
            return fn

        # تعداد الاسم:  ثم عضو في كل سطر («تعداد» محجوزة منذ 0.11.0؛ في غير هذه الصيغة خطأ الكلمة المحجوزة)
        if tok.type == TOKEN_IDENT and tok.value == "enum":
            nxt = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
            colon = self.tokens[self.pos + 2] if self.pos + 2 < len(self.tokens) else None
            # بعد الاسم ':' أو '[' لمعاملات النوع (0.16.0) أو 'impl' لإعلان التحقيق (0.17.0)
            if (nxt is not None and nxt.type == TOKEN_IDENT and colon is not None
                    and ((colon.type == TOKEN_PUNCT and colon.value in (":", "["))
                         or (colon.type == TOKEN_IDENT and colon.value == "impl"))):
                t_enum = self.consume(TOKEN_IDENT, "enum")
                name_tok = self.name()
                enum_type_params, enum_constraints, enum_sites = self.parse_type_params("تعداد نتيجة[ن]:  ثم عضو بحمولة في كل سطر")
                enum_implements = self.parse_trait_constraint(name_tok.value)
                self.consume(TOKEN_PUNCT, ":")
                enum_hint = ("الصيغة:  تعداد الاسم:  أو  تعداد الاسم: طبيعي8  ثم عضو في كل سطر بمسافة بادئة: "
                             "الاسم  أو  الاسم = 5")
                width = None
                if self.peek() is not None and self.peek().type == TOKEN_IDENT:
                    # تعداد لون: طبيعي8 (0.14.0): عرض العضو في الذاكرة وفي C
                    width = self.parse_type(f"عرض التعداد '{name_tok.value}'", hint=enum_hint)
                self.skip_newlines()
                if not (self.peek() and self.peek().type == TOKEN_INDENT):
                    raise self.error(f"التعداد '{name_tok.value}' بحاجة إلى عضو واحد على الأقل في سطر تالٍ", t_enum,
                                     hint=enum_hint)
                self.consume(TOKEN_INDENT)
                members, values, payloads = [], [], []
                while self.peek() and self.peek().type != TOKEN_DEDENT:
                    if self.peek().type == TOKEN_NEWLINE:
                        self.pos += 1
                        continue
                    member = self.name(what="اسم عضو في التعداد", hint=enum_hint)
                    members.append((member.value, member.line, member.column))
                    # حمولة العضو (0.15.0): دائرة(نق كسر64, طول كسر64)
                    payload = []
                    if self.is_op("("):
                        self.consume(TOKEN_OP, "(")
                        payload_hint = f"حمولة عضو التعداد '{member.value}': (اسم_حقل نوع, ...)"
                        while not self.is_op(")"):
                            field_tok = self.name(what="اسم حقل في حمولة التعداد", hint=payload_hint)
                            field_type = self.parse_type(f"نوع الحقل '{field_tok.value}'", hint=payload_hint)
                            payload.append((field_tok.value, field_type))
                            if self.is_punct(","):
                                self.consume(TOKEN_PUNCT, ",")
                            else:
                                break
                        self.consume(TOKEN_OP, ")", hint=payload_hint)
                    payloads.append(payload)
                    value = None
                    if self.is_punct("="):
                        # احمر = 5 (0.14.0): عدد صحيح حرفي، بإشارة سالبة اختيارية (والسداسي 0x...)
                        self.consume(TOKEN_PUNCT, "=")
                        negative = False
                        if self.peek() is not None and self.peek().type == TOKEN_OP and self.peek().value == "-":
                            self.consume(TOKEN_OP, "-")
                            negative = True
                        number = self.peek()
                        if number is None or number.type != TOKEN_NUMBER:
                            raise self.error(f"قيمة عضو التعداد '{member.value}' عدد صحيح حرفي", number or member,
                                             hint="مثل:  احمر = 5   أو   ادنى = -1   أو   علم = 0x10")
                        self.consume(TOKEN_NUMBER)
                        value = -number.value if negative else number.value
                    values.append(value)
                    end = self.peek()
                    if end is not None and end.type not in (TOKEN_NEWLINE, TOKEN_DEDENT):
                        raise self.error("عضو واحد في كل سطر: الاسم أو الاسم(حقل نوع) أو الاسم = قيمة", end,
                                         hint=enum_hint)
                if self.peek() and self.peek().type == TOKEN_DEDENT:
                    self.consume(TOKEN_DEDENT)
                enum_node = EnumDefNode(name_tok.value, members, line=t_enum.line, column=t_enum.column,
                                        values=values, width=width, payloads=payloads,
                                        type_params=enum_type_params)
                enum_node.type_constraints = enum_constraints
                enum_node.type_param_sites = enum_sites
                enum_node.implements = enum_implements
                return enum_node

        # سمة الاسم[ن]:  ثم توقيع دالة بلا جسم في كل سطر (0.17.0، design-generics 5.2)
        if tok.type == TOKEN_IDENT and tok.value == "trait":
            t_trait = self.consume(TOKEN_IDENT, "trait")
            trait_hint = ("الصيغة:  سمة قابل_للمقارنة[ن]:  ثم في كل سطر بمسافة بادئة:  "
                          "داله <(ا ن, ب ن) منطقي")
            trait_name_tok = self.name(what="اسم السمة بعد 'سمة'", hint=trait_hint)
            params, _, _trait_sites = self.parse_type_params("سمة قابل_للمقارنة[ن]:")
            if len(params) != 1:
                raise self.error(
                    f"السمة '{trait_name_tok.value}' لها معامل نوع واحد", t_trait,
                    hint="معامل السمة يقوم مقام النوع نفسه:  سمة قابل_للمقارنة[ن]:")
            # سمة تطلب سمة (س6): سمة قابل_للتجزئة[ن] يحقق قابل_للمساواة:
            requires = self.parse_trait_constraint(trait_name_tok.value)
            self.consume(TOKEN_PUNCT, ":", hint=trait_hint)
            self.skip_newlines()
            if not (self.peek() and self.peek().type == TOKEN_INDENT):
                raise self.error(f"السمة '{trait_name_tok.value}' بحاجة إلى توقيع دالة في سطر تالٍ",
                                 t_trait, hint=trait_hint)
            self.consume(TOKEN_INDENT)
            methods = []
            while self.peek() and self.peek().type != TOKEN_DEDENT:
                if self.peek().type == TOKEN_NEWLINE:
                    self.pos += 1
                    continue
                t_m = self.peek()
                if not (t_m.type == TOKEN_IDENT and t_m.value == "func"):
                    raise self.error("أسطر السمة تواقيع دوال بلا جسم", t_m, hint=trait_hint)
                self.consume(TOKEN_IDENT, "func")
                m_name_tok = self.operator_or_name(trait_hint)
                m_params, m_ret = self.parse_method_signature(m_name_tok.value, trait_hint)
                methods.append((m_name_tok.value, m_params, m_ret, m_name_tok.line, m_name_tok.column))
                end = self.peek()
                if end is not None and end.type not in (TOKEN_NEWLINE, TOKEN_DEDENT):
                    raise self.error("توقيع واحد في كل سطر، بلا ':' ولا جسم", end, hint=trait_hint)
            if self.peek() and self.peek().type == TOKEN_DEDENT:
                self.consume(TOKEN_DEDENT)
            if not methods:
                raise self.error(f"السمة '{trait_name_tok.value}' بلا تواقيع", t_trait, hint=trait_hint)
            return TraitDefNode(trait_name_tok.value, params[0], methods, requires=requires,
                                line=t_trait.line, column=t_trait.column)

        # الاسم يحقق سمة [و سمة]:  إعلان تحقيق لنوع معرَّف في مكان آخر (0.17.0، design-generics 5.3)
        nxt2 = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
        if (tok.type == TOKEN_IDENT and tok.value not in reserved_words()
                and nxt2 is not None and nxt2.type == TOKEN_IDENT and nxt2.value == "impl"):
            name_tok = self.name()
            traits = self.parse_trait_constraint(name_tok.value)
            return ImplementsNode(name_tok.value, traits, line=name_tok.line, column=name_tok.column)

        # اخطاء:  ثم اسم خطأ في كل سطر («اخطاء» محجوزة منذ 0.11.0)
        if tok.type == TOKEN_IDENT and tok.value == "errors":
            nxt = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
            after_colon = self.tokens[self.pos + 2] if self.pos + 2 < len(self.tokens) else None
            if (nxt is not None and nxt.type == TOKEN_PUNCT and nxt.value == ":"
                    and (after_colon is None or after_colon.type == TOKEN_NEWLINE)):
                t_set = self.consume(TOKEN_IDENT, "errors")
                self.consume(TOKEN_PUNCT, ":")
                set_hint = "الصيغة:  اخطاء:  ثم اسم خطأ في كل سطر بمسافة بادئة"
                self.skip_newlines()
                names = []
                if not (self.peek() and self.peek().type == TOKEN_INDENT):
                    raise self.error("'اخطاء:' بحاجة إلى اسم خطأ واحد على الأقل في سطر تالٍ", t_set, hint=set_hint)
                self.consume(TOKEN_INDENT)
                while self.peek() and self.peek().type != TOKEN_DEDENT:
                    if self.peek().type == TOKEN_NEWLINE:
                        self.pos += 1
                        continue
                    name_tok = self.name(what="اسم خطأ", hint=set_hint)
                    names.append((name_tok.value, name_tok.line, name_tok.column))
                    end = self.peek()
                    if end is not None and end.type not in (TOKEN_NEWLINE, TOKEN_DEDENT):
                        raise self.error("اسم خطأ واحد في كل سطر", end, hint=set_hint)
                if self.peek() and self.peek().type == TOKEN_DEDENT:
                    self.consume(TOKEN_DEDENT)
                return ErrorSetNode(names, line=t_set.line, column=t_set.column)

        # بلا_افتراضي وحدها في سطر: ترويسة الوحدة (كلمة سياقية: اسم عادي في غير هذه الصيغة)
        if tok.type == TOKEN_IDENT and tok.value == "no_default":
            nxt = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
            if nxt is None or nxt.type in (TOKEN_NEWLINE, TOKEN_DEDENT):
                t_mode = self.consume(TOKEN_IDENT, "no_default")
                return NoDefaultNode(line=t_mode.line, column=t_mode.column)

        # خاتمه جملة: استدعاء أو إسناد يُؤجَّل إلى الخروج من الكتلة
        if tok.type == TOKEN_IDENT and tok.value in ("closure", "err_closure"):
            t_defer = self.consume(TOKEN_IDENT, tok.value)
            defer_hint = ("الصيغة:  خاتمه حرر(م)   أو   خاتمه س = 0   أو   خاتمه ف() والا خ:  أو   خاتمه ف() والا _   "
                          "أو   خاتمه جرّب ف()")
            nxt = self.peek()
            if nxt is None or nxt.type in (TOKEN_NEWLINE, TOKEN_DEDENT):
                raise self.error("متوقع استدعاء أو إسناد بعد 'خاتمه'", t_defer, hint=defer_hint)
            stmt = self._parse_statement()
            deferrable = isinstance(stmt, DEFERRABLE_STATEMENTS) or isinstance(stmt, CatchNode) or (
                isinstance(stmt, TryNode) and isinstance(stmt.expr, (FuncCallNode, CallExprNode)))
            if not deferrable:
                raise self.error("بعد 'closure' جملة بسيطة واحدة: استدعاء دالة أو إسناد", t_defer, hint=defer_hint)
            return DeferNode(stmt, line=t_defer.line, column=t_defer.column, on_error=t_defer.value == "err_closure")

        # أمر الإرجاع
        if tok.type == TOKEN_IDENT and tok.value == "return":
            t_ret = self.consume(TOKEN_IDENT, "return")
            if self.peek() and self.peek().type not in (TOKEN_NEWLINE, TOKEN_DEDENT):
                expr = self.parse_expression()
            else:
                expr = None
            return ReturnNode(expr, line=t_ret.line, column=t_ret.column)

        # تعريف هيكل
        # هيكل_سي [معبّأ] الاسم: هيكل بتخطيط C (docs/low-level.md)
        # (كلمة سياقية: تبقى اسماً عادياً إلا وبعدها اسم)
        nxt = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
        if tok.type == TOKEN_IDENT and (tok.value == "struct" or (
                tok.value == "cstruct" and nxt is not None and nxt.type == TOKEN_IDENT)):
            t_struct = self.consume(TOKEN_IDENT, tok.value)
            c_layout = tok.value == "cstruct"
            packed = False
            after = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
            if (c_layout and self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "packed"
                    and after is not None and after.type == TOKEN_IDENT):
                self.consume(TOKEN_IDENT, "packed")
                packed = True
            struct_name_tok = self.name(
                what=f"اسم الهيكل بعد '{tok.value}'",
                hint="الصيغة: هيكل_سي الاسم:   أو   هيكل_سي معبّأ الاسم:" if c_layout else "الصيغة: هيكل الاسم:",
            )
            # معاملات النوع [ن, م] للهياكل المعمَّمة (0.16.0): هيكل زوج[ا, ب]:
            type_params, struct_constraints, struct_sites = self.parse_type_params("هيكل زوج[ا, ب]:  ثم حقل بنوعه في كل سطر")
            if type_params and c_layout:
                raise self.error(f"هيكل_سي '{struct_name_tok.value}' لا يكون معمَّماً",
                                 Token(TOKEN_IDENT, type_params[0], *struct_sites[0]),
                                 hint="تخطيط C نوع واحد بحجم ثابت؛ المعمَّم في ميم وحدها.")
            # إعلان التحقيق (0.17.0): هيكل نقطة يحقق قابل_للمقارنة و قابل_للتجزئة:
            struct_implements = self.parse_trait_constraint(struct_name_tok.value)
            if struct_implements and c_layout:
                raise self.error(f"هيكل_سي '{struct_name_tok.value}' لا يحقق سمات", t_struct,
                                 hint="السمات لأنواع ميم؛ وهيكل_سي تخطيط C يُمرَّر إلى خارجي.")
            nxt_tok = self.peek()
            if c_layout and (nxt_tok is None or nxt_tok.type in (TOKEN_NEWLINE, TOKEN_DEDENT)):
                # هيكل_سي ملف_c  (بلا نقطتين ولا حقول، 0.14.0): نوع C مبهم، كـ struct FILE; في C. يُستعمل مؤشراً وحده
                if packed:
                    raise self.error("الهيكل المبهم بلا حقول لا يكون معبّأ", t_struct,
                                     hint=f"احذف 'packed':  هيكل_سي {struct_name_tok.value}")
                struct = StructDefNode(struct_name_tok.value, [], line=t_struct.line, column=t_struct.column)
                struct.c_layout, struct.opaque = True, True
                return struct
            self.consume(TOKEN_PUNCT, ":", hint="هل نسيت ':' في نهاية سطر تعريف الهيكل؟ (وهيكل_سي بلا جسم نوع مبهم)")

            self.skip_newlines()

            fields = []
            if self.peek() and self.peek().type == TOKEN_INDENT:
                self.consume(TOKEN_INDENT)
                while self.peek() and self.peek().type != TOKEN_DEDENT:
                    if self.peek().type == TOKEN_NEWLINE:
                        self.pos += 1
                        continue
                    fields.append(self.parse_struct_field())
                if self.peek() and self.peek().type == TOKEN_DEDENT:
                    self.consume(TOKEN_DEDENT)

            struct = StructDefNode(struct_name_tok.value, fields, line=t_struct.line, column=t_struct.column)
            struct.c_layout, struct.packed = c_layout, packed
            struct.type_params = type_params
            struct.type_constraints = struct_constraints
            struct.type_param_sites = struct_sites
            struct.implements = struct_implements
            return struct

        # if / elif / else  (0.18.0: three single keywords, no compound one)
        if tok.type == TOKEN_IDENT and tok.value in ("if", "elif"):
            t_if = self.consume(TOKEN_IDENT)
            condition = self.parse_expression()
            self.consume(TOKEN_PUNCT, ":", hint="did you forget the ':' at the end of the condition line?")

            body = self.parse_block("the 'if' condition")

            save_pos = self.pos
            self.skip_newlines()

            else_body = []
            tok_next = self.peek()
            if tok_next and tok_next.type == TOKEN_IDENT and tok_next.value == "elif":
                # elif condition:  ≡  a nested 'if' that is the whole else body
                else_body = [self._parse_statement()]
            elif tok_next and tok_next.type == TOKEN_IDENT and tok_next.value == "else":
                self.consume(TOKEN_IDENT)
                self.consume(TOKEN_PUNCT, ":", hint="the form is:  else:   or   elif condition:")
                else_body = self.parse_block("'else'")
            else:
                self.pos = save_pos

            return IfNode(condition, body, else_body, line=t_if.line, column=t_if.column)

        # جملة حالات
        if tok.type == TOKEN_IDENT and tok.value == "match":
            t_switch = self.consume(TOKEN_IDENT, "match")
            expr = self.parse_expression()
            self.consume(TOKEN_PUNCT, ":", hint="الصيغة: حالات التعبير:")

            self.skip_newlines()

            cases = []
            if self.peek() and self.peek().type == TOKEN_INDENT:
                self.consume(TOKEN_INDENT)
                while self.peek() and self.peek().type != TOKEN_DEDENT:
                    if self.peek().type == TOKEN_NEWLINE:
                        self.pos += 1
                        continue

                    if self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "case":
                        t_case = self.consume(TOKEN_IDENT, "case")
                        patterns = []
                        is_default = False

                        if self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "_":
                            self.consume(TOKEN_IDENT, "_")
                            is_default = True
                        else:
                            while True:
                                # نمط تعداد موسوم: اسم_تعداد.اسم_عضو(ربط1, ربط2)
                                if (self.peek() and self.peek().type == TOKEN_IDENT
                                        and self.pos + 1 < len(self.tokens)
                                        and self.tokens[self.pos + 1].type == TOKEN_PUNCT
                                        and self.tokens[self.pos + 1].value == "."
                                        and self.pos + 2 < len(self.tokens)
                                        and self.tokens[self.pos + 2].type == TOKEN_IDENT
                                        and self.pos + 3 < len(self.tokens)
                                        and self.tokens[self.pos + 3].type == TOKEN_OP
                                        and self.tokens[self.pos + 3].value == "("):
                                    t_pat = self.peek()
                                    enum_name = self.consume(TOKEN_IDENT).value
                                    self.consume(TOKEN_PUNCT, ".")
                                    member_name = self.consume(TOKEN_IDENT).value
                                    self.consume(TOKEN_OP, "(")
                                    bindings = []
                                    tu_hint = f"حاله {enum_name}.{member_name}(ربط1, ربط2): أسماء للحقول أو _"
                                    while not self.is_op(")"):
                                        if self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "_":
                                            self.consume(TOKEN_IDENT, "_")
                                            bindings.append("_")
                                        else:
                                            binding_tok = self.name(what="اسم ربط في حمولة حاله", hint=tu_hint)
                                            bindings.append(binding_tok.value)
                                        if self.is_punct(","):
                                            self.consume(TOKEN_PUNCT, ",")
                                        else:
                                            break
                                    self.consume(TOKEN_OP, ")", hint=tu_hint)
                                    patterns.append(TaggedUnionPatternNode(
                                        enum_name, member_name, bindings,
                                        line=t_pat.line, column=t_pat.column))
                                else:
                                    pat_expr = self.parse_logical_and()
                                    patterns.append(pat_expr)
                                if self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "or":
                                    self.consume(TOKEN_IDENT, "or")
                                else:
                                    break

                        self.consume(TOKEN_PUNCT, ":", hint="هل نسيت ':' في نهاية سطر الحالة؟")

                        case_body = self.parse_block("الحالة")

                        cases.append(CaseNode(patterns, case_body, is_default=is_default, line=t_case.line, column=t_case.column))
                    else:
                        raise self.error(
                            f"متوقع 'case' داخل كتلة 'match' لكن وُجد {self.describe(self.peek())}",
                            self.peek(),
                            hint="كل فرع داخل 'match' يبدأ بـ: حاله القيمة:   والفرع الافتراضي: حاله _:",
                        )

                if self.peek() and self.peek().type == TOKEN_DEDENT:
                    self.consume(TOKEN_DEDENT)

            return SwitchNode(expr, cases, line=t_switch.line, column=t_switch.column)

        # حلقة طالما
        if tok.type == TOKEN_IDENT and tok.value == "while":
            t_while = self.consume(TOKEN_IDENT, "while")
            condition = self.parse_expression()
            self.consume(TOKEN_PUNCT, ":", hint="هل نسيت ':' في نهاية سطر الحلقة؟")

            body = self.parse_block("الحلقة 'طالما'")
            return WhileNode(condition, body, line=t_while.line, column=t_while.column)

        # حلقة لكل
        if tok.type == TOKEN_IDENT and tok.value == "for":
            for_hint = "الصيغة: لكل عنصر في المجموعة:"
            t_for = self.consume(TOKEN_IDENT, "for")
            unpack = None
            if self.is_op("("):
                # لكل (س, ص) في مواضع: (0.14.0) العنصر صف يُفكّ في أول الجسم
                self.consume(TOKEN_OP, "(")
                unpack = self.destructure_targets("اسم في تفكيك عنصر الحلقة")
                self.consume(TOKEN_OP, ")", hint="الصيغة:  لكل (س, ص) في القائمة:")
                hidden = f"·عنصر{t_for.line}_{t_for.column}"        # «·» لا تكتبه يد: لا يصطدم باسم في البرنامج
                item_tok = Token(TOKEN_IDENT, hidden, line=t_for.line, column=t_for.column)
            else:
                item_tok = self.binding(self.name(what="اسم المتغير بعد 'لكل'", hint=for_hint))
            self.consume(TOKEN_IDENT, "in", hint=for_hint)
            iterable_expr = self.parse_expression()
            self.consume(TOKEN_PUNCT, ":", hint="هل نسيت ':' في نهاية سطر الحلقة؟")

            body = self.parse_block("الحلقة 'لكل'")
            if unpack is not None:
                body = [DestructureNode(unpack, VarNode(item_tok.value, line=t_for.line, column=t_for.column),
                                        line=t_for.line, column=t_for.column)] + body
            return ForInNode(item_tok.value, iterable_expr, body, line=t_for.line, column=t_for.column)

        # تفكيك صف (0.14.0): خ, ب = قسم(7, 2)
        if self.starts_destructure():
            return self.parse_destructure()
        # متغير بنوع صف (0.14.0): ن (خارج عدد64, باقي عدد64) = (3, 1). «اسم (اسم نوع» لا يكون استدعاءً: الوسيطان بلا فاصلة
        if self.starts_tuple_declaration():
            name_tok = self.binding(self.name())
            declared = self.parse_type(f"نوع المتغير '{name_tok.value}'")
            self.consume(TOKEN_PUNCT, "=", hint=f"الصيغة: {name_tok.value} {declared} = القيمة")
            return AssignNode(name_tok.value, self.parse_expression(), expected_type=declared,
                              line=name_tok.line, column=name_tok.column)

        # التعيينات والتعبير المباشر
        expr = self.parse_expression()

        # تعريف بنوع صريح:  الاسم النوع = القيمة   (النوع قد يكون قائمة[عدد] ونحوه)
        if isinstance(expr, VarNode) and self.is_op("!"):
            # الاسم !ن = قيمة: يُقرأ تعريفاً بنوع كي يقول المحلل الدلالي إن !ن نوع إرجاع فقط
            declared = self.parse_type(f"نوع المتغير '{expr.name}'")
            self.consume(TOKEN_PUNCT, "=", hint=f"الصيغة: {expr.name} {declared} = القيمة")
            val_expr = self.parse_expression()
            return AssignNode(expr.name, val_expr, expected_type=declared, line=expr.line, column=expr.column)
        if isinstance(expr, VarNode) and self.peek() and self.peek().type == TOKEN_IDENT:
            after = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
            fn_type = self.peek().value == "func" and after is not None and after.type == TOKEN_OP and after.value == "("
            if fn_type or (after is not None and after.type == TOKEN_PUNCT and after.value in ("=", "[", ".", OPTIONAL_MARK)):
                declared = self.parse_type(f"نوع المتغير '{expr.name}'")
                self.consume(TOKEN_PUNCT, "=", hint=f"الصيغة: {expr.name} {declared} = القيمة")
                val_expr = self.parse_expression()
                return AssignNode(expr.name, val_expr, expected_type=declared, line=expr.line, column=expr.column)

        if self.peek() and self.peek().type == TOKEN_PUNCT and self.peek().value in ASSIGN_OPERATORS:
            op_tok = self.consume(TOKEN_PUNCT)
            val_expr = self.parse_expression()
            if isinstance(expr, (VarNode, GetFieldNode, IndexNode, FuncCallNode)):
                # الاستدعاء موضعٌ فقط إن كان محتوى(مؤشر)؛ يتحقق منه المحلل الدلالي
                return AugAssignNode(expr, op_tok.value[0], val_expr, line=op_tok.line, column=op_tok.column)
            raise self.error(
                f"الطرف الأيسر من '{op_tok.value}' لا يمكن التعديل عليه",
                op_tok,
                hint="يمكن التعديل على متغير، أو عنصر بالفهرس م[ف]، أو حقل هيكل كائن.حقل، أو محتوى(مؤشر).",
            )

        if self.peek() and self.peek().type == TOKEN_PUNCT and self.peek().value == "=":
            eq_tok = self.consume(TOKEN_PUNCT, "=")
            val_expr = self.parse_expression()

            if isinstance(expr, VarNode):
                return AssignNode(expr.name, val_expr, line=expr.line, column=expr.column)
            elif isinstance(expr, GetFieldNode):
                return SetFieldNode(expr.obj_expr, expr.field_name, val_expr, line=expr.line, column=expr.column)
            elif isinstance(expr, IndexNode):
                node = IndexAssignNode(expr.var_name, expr.index_expr, val_expr, line=expr.line, column=expr.column)
                if isinstance(val_expr, ListNode) and isinstance(expr.var_name, str):
                    # اسم[ف] = [..] تحتمل أيضاً الصيغة القديمة لتعريف مصفوفة (م[3] = [1, 2, 3]).
                    # الفصل بينهما يحتاج معرفة هل الاسم حاوية معرّفة، فنترك القرار للمراحل التالية
                    # (lang_types.index_assign_is_array_form) ونرفق القراءة الأخرى هنا.
                    node.array_form = AssignNode(
                        expr.var_name,
                        ArrayNode(val_expr.elements, capacity=expr.index_expr, line=val_expr.line, column=val_expr.column),
                        line=expr.line, column=expr.column,
                    )
                return node
            elif isinstance(expr, FuncCallNode):
                # محتوى(مؤشر) = قيمة؛ أي استدعاء آخر يرفضه المحلل الدلالي برسالة أوضح
                return DerefAssignNode(expr, val_expr, line=expr.line, column=expr.column)

            raise self.error(
                "الطرف الأيسر من '=' لا يمكن الإسناد إليه",
                eq_tok,
                hint="يمكن الإسناد إلى متغير، أو عنصر بالفهرس م[ف]، أو حقل هيكل كائن.حقل، أو محتوى(مؤشر).",
            )

        return expr

    # ------------------------------------------------------------- التعابير

    def too_complex(self, tok):
        return self.error(
            f"التعبير أعقد مما يدعمه المجمّع (أكثر من {MAX_EXPRESSION_DEPTH} مستوى من الأقواس أو العمليات المتتالية)",
            tok,
            hint="قسّم التعبير على عدة جمل باستخدام متغيرات وسيطة.",
        )

    def binary(self, left, op_tok, right):
        """عقدة عملية ثنائية مع تتبّع عمق الشجرة (سلسلة 1 + 1 + ... تبني شجرة بعمق طولها)."""
        node = BinaryOpNode(left, op_tok.value, right, line=op_tok.line, column=op_tok.column)
        node.depth = 1 + max(getattr(left, "depth", 0), getattr(right, "depth", 0))
        if node.depth > MAX_EXPRESSION_DEPTH:
            raise self.too_complex(op_tok)
        return node

    def parse_expression(self):
        self.expression_depth += 1
        try:
            if self.expression_depth > MAX_EXPRESSION_DEPTH:
                raise self.too_complex(self.peek())
            expr = self.parse_logical_or()
            if self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value in ("from", "with"):
                expr = self.parse_error_context(expr)
            if self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "iferr":
                expr = self.parse_catch(expr)
            return expr
        finally:
            self.expression_depth -= 1

    def parse_error_context(self, expr):
        """قيمة خطأ بسياق (0.11.0):  خطأ.اسم بسبب خ مع قيمة, قيمة  (بسبب أولاً إن اجتمعتا)."""
        start = self.peek()
        cause, values = None, []
        if self.peek().value == "from":
            self.consume(TOKEN_IDENT, "from")
            cause = self.parse_logical_or()
        if self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "with":
            self.consume(TOKEN_IDENT, "with")
            values.append(self.parse_logical_or())
            while self.is_punct(","):
                self.consume(TOKEN_PUNCT, ",")
                values.append(self.parse_logical_or())
        if self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "from":
            raise self.error("'بسبب' قبل 'مع': خطأ.اسم بسبب خ مع القيم", self.peek(),
                             hint="الصيغة:  ارجع خطأ.اسم بسبب خ مع \"تفصيل\", قيمة")
        return ErrorContextNode(expr, cause, values, line=start.line, column=start.column)

    def parse_catch(self, expr):
        """تعبير والا قيمة   أو   تعبير والا اسم:  ثم كتلة (آخر الجملة)."""
        t_else = self.consume(TOKEN_IDENT, "iferr")
        catch_hint = "الصيغة:  تعبير والا قيمة_بديلة   أو   تعبير والا خ:  ثم كتلة فيها الخطأ «خ»"
        nxt = self.peek()
        after = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
        if (nxt is not None and nxt.type == TOKEN_IDENT and after is not None and after.type == TOKEN_PUNCT
                and after.value == ":"):
            name_tok = self.binding(self.name())
            self.consume(TOKEN_PUNCT, ":")
            body = self.parse_block("كتلة 'والا'")
            self.ended_with_block = True
            return CatchNode(expr, name=name_tok.value, body=body, line=t_else.line, column=t_else.column)
        if nxt is not None and nxt.type == TOKEN_PUNCT and nxt.value == ":":
            # «والا:» بلا اسم (منذ 0.11.0): للقيمة الاختيارية (لا خطأ فيها)، أو لخطأ لا يُحتاج إليه
            self.consume(TOKEN_PUNCT, ":")
            body = self.parse_block("كتلة 'والا'")
            self.ended_with_block = True
            return CatchNode(expr, name=None, body=body, line=t_else.line, column=t_else.column)
        if nxt is not None and nxt.type == TOKEN_IDENT and nxt.value == "_" and (
                after is None or after.type in (TOKEN_NEWLINE, TOKEN_DEDENT)):
            # «والا _»: الفشل يُهمَل صراحةً (منذ 0.11.0؛ للتنظيف في خاتمه، وجملة !فراغ وحدها)
            self.consume(TOKEN_IDENT, "_")
            return CatchNode(expr, line=t_else.line, column=t_else.column, ignore=True)
        if nxt is None or nxt.type in (TOKEN_NEWLINE, TOKEN_DEDENT):
            raise self.error("متوقع قيمة بديلة أو «اسم:» بعد 'والا'", t_else, hint=catch_hint)
        fallback = self.parse_logical_or()
        if self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "iferr":
            raise self.error("'والا' لا تتسلسل: عالج الخطأ مرة واحدة", self.peek(), hint=catch_hint)
        return CatchNode(expr, fallback=fallback, line=t_else.line, column=t_else.column)

    def parse_logical_or(self):
        left = self.parse_logical_and()
        while self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "or":
            op_tok = self.consume(TOKEN_IDENT)
            right = self.parse_logical_and()
            left = self.binary(left, op_tok, right)
        return left

    def parse_logical_and(self):
        left = self.parse_comparison()
        while self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "and":
            op_tok = self.consume(TOKEN_IDENT)
            right = self.parse_comparison()
            left = self.binary(left, op_tok, right)
        return left

    def parse_comparison(self):
        left = self.parse_bit_or()
        while self.peek() and self.peek().type == TOKEN_OP and self.peek().value in (">", "<", ">=", "<=", "==", "!="):
            op_tok = self.consume(TOKEN_OP)
            right = self.parse_bit_or()
            left = self.binary(left, op_tok, right)
        return left

    # عمليات البتات بين المقارنة والجمع، بأسبقية بايثون: | ثم ^ ثم & ثم الإزاحة (القرار 6)
    def _binary_level(self, operators, next_level):
        left = next_level()
        while self.peek() and self.peek().type == TOKEN_OP and self.peek().value in operators:
            op_tok = self.consume(TOKEN_OP)
            right = next_level()
            left = self.binary(left, op_tok, right)
        return left

    def parse_bit_or(self):
        return self._binary_level(("|",), self.parse_bit_xor)

    def parse_bit_xor(self):
        return self._binary_level(("^",), self.parse_bit_and)

    def parse_bit_and(self):
        return self._binary_level(("&",), self.parse_shift)

    def parse_shift(self):
        return self._binary_level(("<<", ">>"), self.parse_add_sub)

    def parse_add_sub(self):
        left = self.parse_mul_div()
        while self.peek() and self.peek().type == TOKEN_OP and self.peek().value in ("+", "-"):
            op_tok = self.consume(TOKEN_OP)
            right = self.parse_mul_div()
            left = self.binary(left, op_tok, right)
        return left

    def parse_mul_div(self):
        left = self.parse_unary()
        while self.peek() and self.peek().type == TOKEN_OP and self.peek().value in ("*", "/", "%"):
            op_tok = self.consume(TOKEN_OP)
            right = self.parse_unary()
            left = self.binary(left, op_tok, right)
        return left

    def parse_unary(self):
        tok = self.peek()
        if tok and tok.type == TOKEN_IDENT and tok.value in ("try", "جرب"):
            t_try = self.consume(TOKEN_IDENT)
            nxt = self.peek()
            if nxt is None or nxt.type in (TOKEN_NEWLINE, TOKEN_DEDENT):
                raise self.error(f"متوقع تعبير بعد '{t_try.value}'", t_try,
                                 hint="الصيغة:  جرّب ف(...)   (تعبير نوعه !ن)")
            return TryNode(self.parse_unary(), line=t_try.line, column=t_try.column)
        if tok and tok.type == TOKEN_IDENT and tok.value == "unchecked":
            nxt = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
            if nxt is not None and nxt.type == TOKEN_IDENT:
                t_unchecked = self.consume(TOKEN_IDENT, "unchecked")
                return UncheckedNode(self.parse_unary(), line=t_unchecked.line, column=t_unchecked.column)
        if tok and tok.type == TOKEN_OP and tok.value in ("!", "-", "~"):
            op_tok = self.consume(TOKEN_OP)
            self.expression_depth += 1
            try:
                if self.expression_depth > MAX_EXPRESSION_DEPTH:
                    raise self.too_complex(op_tok)
                right = self.parse_unary()
            finally:
                self.expression_depth -= 1
            node = UnaryOpNode(op_tok.value, right, line=op_tok.line, column=op_tok.column)
            node.depth = 1 + getattr(right, "depth", 0)
            return node
        return self.parse_primary()

    def starts_tuple_declaration(self):
        """اسم ثم «(» ثم اسم حقل (ليس كلمة) يتبعه نوع (اسم أو «(»): تعريف متغير بنوع صف."""
        t = self.tokens[self.pos:self.pos + 6]
        if len(t) < 4 or t[0].type != TOKEN_IDENT or not (t[1].type == TOKEN_OP and t[1].value == "("):
            return False
        if is_keyword_builtin(t[0].value):
            return False
        if t[2].type != TOKEN_IDENT or t[2].value in reserved_words() or t[2].value in ("unchecked", "try", "جرب"):
            return False
        if t[3].type == TOKEN_IDENT:
            return True
        # نوع الحقل صف متداخل: «(» ثم «اسم نوع» مرة أخرى (لا استدعاء ف(غ(...)))
        return (t[3].type == TOKEN_OP and t[3].value == "(" and len(t) >= 6 and t[4].type == TOKEN_IDENT
                and t[5].type == TOKEN_IDENT)

    def starts_destructure(self):
        """اسم (أو _) ثم فاصلة ثم أسماء حتى «=»: تفكيك صف."""
        i = self.pos
        count = 0
        while i < len(self.tokens):
            tok = self.tokens[i]
            if tok.type != TOKEN_IDENT:
                return False
            count += 1
            nxt = self.tokens[i + 1] if i + 1 < len(self.tokens) else None
            if nxt is None or nxt.type != TOKEN_PUNCT:
                return False
            if nxt.value == "=":
                return count >= 2
            if nxt.value != ",":
                return False
            i += 2
        return False

    def destructure_targets(self, what):
        targets = []
        while True:
            tok = self.peek()
            if tok is not None and tok.type == TOKEN_IDENT and tok.value == "_":
                self.consume(TOKEN_IDENT, "_")
                targets.append(("_", tok.line, tok.column))
            else:
                tok = self.binding(self.name(what=what))
                targets.append((tok.value, tok.line, tok.column))
            if not self.is_punct(","):
                return targets
            self.consume(TOKEN_PUNCT, ",")

    def parse_destructure(self):
        first = self.peek()
        targets = self.destructure_targets("اسم في تفكيك الصف")
        self.consume(TOKEN_PUNCT, "=", hint="الصيغة:  خ, ب = قسم(7, 2)")
        value = self.parse_expression()
        return DestructureNode(targets, value, line=first.line, column=first.column)

    def parse_call_argument(self, call_name, position):
        """
        وسيط استدعاء. في موضع نوع لمدمجة تأخذ نوعاً (حجم_النوع، احجز، حوّل...) اسمٌ يتبعه «[» نوع مركّب يُقرأ نوعاً
        (0.14.0): مصفوفة[كسر64, 3] فيها فاصلة لا تقبلها الفهرسة. والاسم المفرد يبقى تعبيراً كما كان.
        """
        builtin = BUILTINS.get(call_name)
        nxt = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
        if (builtin is not None and position in getattr(builtin, "type_args", ()) and self.peek().type == TOKEN_IDENT
                and nxt is not None and nxt.type == TOKEN_PUNCT and nxt.value == "["):
            start = self.peek()
            return TypeArgNode(self.parse_type("نوع الوسيط"), line=start.line, column=start.column)
        return self.parse_expression()

    def parse_call(self, name_tok):
        """وسائط استدعاء بعد اسمه: ( تعبير, تعبير, حقل = تعبير ... )"""
        call_name = name_tok.value
        self.consume(TOKEN_OP, "(")
        args = []
        arg_names = []
        arg_name_positions = []
        if self.is_punct(","):
            raise self.extra_comma_error(self.peek(), call_name)
        if not self.is_op(")"):
            while True:
                # اسم = قيمة: إنشاء هيكل بأسماء حقوله
                after = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
                if (self.peek().type == TOKEN_IDENT and after is not None
                        and after.type == TOKEN_PUNCT and after.value == "="):
                    arg_tok = self.consume(TOKEN_IDENT)
                    arg_names.append(arg_tok.value)
                    arg_name_positions.append((arg_tok.line, arg_tok.column))
                    self.consume(TOKEN_PUNCT, "=")
                else:
                    arg_names.append(None)
                    arg_name_positions.append(None)
                args.append(self.parse_call_argument(call_name, len(args)))
                if self.is_punct(","):
                    comma_tok = self.consume(TOKEN_PUNCT, ",")
                    if self.is_op(")") or self.is_punct(","):
                        raise self.extra_comma_error(comma_tok, call_name)
                else:
                    break
        self.consume(TOKEN_OP, ")", hint=f"هل نسيت إغلاق قوس استدعاء '{call_name}' أو الفاصلة ',' بين الوسائط؟")
        return FuncCallNode(call_name, args, line=name_tok.line, column=name_tok.column,
                                 arg_names=arg_names, arg_name_positions=arg_name_positions)

    def parse_primary(self):
        tok = self.peek()
        if not tok:
            raise self.error("انتهى الملف قبل اكتمال التعبير: متوقع قيمة أو تعبير")

        base_node = None

        after = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
        if tok.type == TOKEN_IDENT and tok.value == "error" and after is not None and after.type == TOKEN_PUNCT \
                and after.value == ".":
            t_err = self.consume(TOKEN_IDENT, "error")
            self.consume(TOKEN_PUNCT, ".")
            name_tok = self.consume(TOKEN_IDENT, what="اسم الخطأ بعد 'خطأ.'", hint="مثال: خطأ.غير_موجود")
            return ErrorValueNode(name_tok.value, line=t_err.line, column=t_err.column)

        if tok.type == TOKEN_PUNCT and tok.value == "[":
            start_tok = self.consume(TOKEN_PUNCT, "[")
            elements = []
            if not self.is_punct("]"):
                while True:
                    elements.append(self.parse_expression())
                    if self.is_punct(","):
                        self.consume(TOKEN_PUNCT, ",")
                        if self.is_punct("]"):
                            break           # فاصلة أخيرة قبل الإغلاق: قائمة على أسطر (منذ 0.11.0)
                    else:
                        break
            self.consume(TOKEN_PUNCT, "]", hint="هل نسيت إغلاق القائمة بـ ']' أو الفاصلة ',' بين العناصر؟")
            base_node = ListNode(elements, line=start_tok.line, column=start_tok.column)

        elif tok.type == TOKEN_PUNCT and tok.value == "{":
            start_tok = self.consume(TOKEN_PUNCT, "{")
            keys = []
            values = []
            if not self.is_punct("}"):
                while True:
                    k_expr = self.parse_expression()
                    self.consume(TOKEN_PUNCT, ":", hint="الصيغة: {مفتاح: قيمة, مفتاح: قيمة}")
                    v_expr = self.parse_expression()
                    keys.append(k_expr)
                    values.append(v_expr)
                    if self.is_punct(","):
                        self.consume(TOKEN_PUNCT, ",")
                        if self.is_punct("}"):
                            break           # فاصلة أخيرة قبل الإغلاق: قاموس على أسطر (منذ 0.11.0)
                    else:
                        break
            self.consume(TOKEN_PUNCT, "}", hint="هل نسيت إغلاق القاموس بـ '}' أو الفاصلة ',' بين العناصر؟")
            base_node = DictNode(keys, values, line=start_tok.line, column=start_tok.column)

        elif tok.type == TOKEN_STRING:
            str_tok = self.consume(TOKEN_STRING)
            base_node = StringNode(str_tok.value, line=str_tok.line, column=str_tok.column)

        elif tok.type == TOKEN_CHAR:
            char_tok = self.consume(TOKEN_CHAR)
            base_node = CharNode(char_tok.value, line=char_tok.line, column=char_tok.column)

        elif tok.type == TOKEN_NUMBER:
            num_tok = self.consume(TOKEN_NUMBER)
            base_node = NumberNode(num_tok.value, line=num_tok.line, column=num_tok.column)

        elif tok.type == TOKEN_FLOAT:
            flt_tok = self.consume(TOKEN_FLOAT)
            base_node = FloatNode(flt_tok.value, line=flt_tok.line, column=flt_tok.column)

        elif tok.type == TOKEN_BOOL:
            bool_tok = self.consume(TOKEN_BOOL)
            base_node = BoolNode(bool_tok.value, line=bool_tok.line, column=bool_tok.column)

        elif tok.type == TOKEN_NONE:
            none_tok = self.consume(TOKEN_NONE)
            base_node = NoneNode(line=none_tok.line, column=none_tok.column)

        elif tok.type == TOKEN_IDENT:
            id_tok = self.check_name(self.consume(TOKEN_IDENT))
            ident_name = id_tok.value
            if is_keyword_builtin(ident_name) and not self.is_op("("):
                nxt = self.peek()
                if nxt is not None and nxt.type == TOKEN_PUNCT and (nxt.value == "=" or nxt.value in ASSIGN_OPERATORS):
                    self.binding(id_tok)          # طول = 3: اسم متغير
                self.consume(TOKEN_OP, "(", hint=f"الصيغة: {BUILTINS[ident_name].usage}")
            if self.is_op("("):
                base_node = self.parse_call(id_tok)
            else:
                base_node = VarNode(ident_name, line=id_tok.line, column=id_tok.column)

        elif tok.type == TOKEN_OP and tok.value == "(":
            open_tok = self.consume(TOKEN_OP, "(")
            expr = self.parse_expression()
            if self.is_punct(","):
                # قيمة صف (0.14.0): (ا / ب, ا % ب)؛ نوعها من السياق
                elements = [expr]
                while self.is_punct(","):
                    self.consume(TOKEN_PUNCT, ",")
                    elements.append(self.parse_expression())
                self.consume(TOKEN_OP, ")", hint="هل نسيت إغلاق قوس الصف؟")
                base_node = TupleNode(elements, line=open_tok.line, column=open_tok.column)
            else:
                self.consume(TOKEN_OP, ")", hint="هل نسيت إغلاق القوس؟")
                base_node = expr

        elif tok.type in (TOKEN_NEWLINE, TOKEN_DEDENT, TOKEN_INDENT):
            raise self.error(
                f"تعبير غير مكتمل: متوقع قيمة لكن وُجد {self.describe(tok)}",
                tok,
                hint="أكمل التعبير بقيمة أو متغير (مثلاً بعد '=' أو '+').",
            )
        else:
            raise self.error(
                f"رمز غير صالح في هذا الموضع: {self.describe(tok)}",
                tok,
                hint="تحقق من ترتيب العمليات ومن توازن الأقواس.",
            )

        node = base_node
        while self.peek():
            if self.peek().type == TOKEN_PUNCT and self.peek().value == ".":
                dot_tok = self.consume(TOKEN_PUNCT, ".")
                field_tok = self.consume(TOKEN_IDENT, what="اسم الحقل بعد '.'")
                if isinstance(node, VarNode) and self.is_op("("):
                    # وحدة.دالة(...): استدعاء مؤهَّل (محمِّل الوحدات يتحقق أن الاسم وحدة مستوردة)
                    call = self.parse_call(field_tok)
                    call.qualifier, call.qualifier_column = node.name, node.column
                    node = call
                    continue
                node = GetFieldNode(node, field_tok.value, line=dot_tok.line, column=dot_tok.column)
            elif self.peek().type == TOKEN_PUNCT and self.peek().value == "[":
                bracket_tok = self.consume(TOKEN_PUNCT, "[")
                generic = self.try_generic_args(node, bracket_tok)
                if generic is not None:
                    node = generic
                    continue
                idx_expr = self.parse_expression()
                self.consume(TOKEN_PUNCT, "]", hint="هل نسيت إغلاق الفهرس بـ ']'؟")
                if isinstance(node, VarNode):
                    node = IndexNode(node.name, idx_expr, line=bracket_tok.line, column=bracket_tok.column)
                else:
                    node = IndexNode(node, idx_expr, line=bracket_tok.line, column=bracket_tok.column)
            elif self.is_op("(") and not isinstance(node, VarNode):
                # استدعاء قيمة من نوع داله(...): ق[0](س)، ع.ف(س)، صانع()(س)
                paren = self.peek()
                call = self.parse_call(Token(TOKEN_IDENT, "الدالة", paren.line, paren.column))
                named = next((p for n, p in zip(call.arg_names, call.arg_name_positions) if n is not None), None)
                if named is not None:
                    raise self.error("القيم المسمّاة (اسم = قيمة) لإنشاء الهياكل فقط، لا لاستدعاء مؤشر دالة",
                                     Token(TOKEN_IDENT, "", named[0], named[1]),
                                     hint="مرّر الوسائط بالترتيب.")
                node = CallExprNode(node, call.args, line=paren.line, column=paren.column)
            else:
                break
        return node

def parse_code(code: str):
    code = code.lstrip("﻿")
    tokens = tokenize(code)
    parser = Parser(tokens, code)
    return parser.parse_program()