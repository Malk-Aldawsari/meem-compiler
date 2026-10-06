# my_compiler/parser.py

from .lexer import tokenize
from .tokens import (
    TOKEN_STRING, TOKEN_CHAR, TOKEN_NUMBER, TOKEN_FLOAT,
    TOKEN_BOOL, TOKEN_NONE, TOKEN_IDENT, TOKEN_OP, TOKEN_PUNCT, TOKEN_CONCAT,
    TOKEN_INDENT, TOKEN_DEDENT, TOKEN_NEWLINE
)
from .ast_nodes import (
    NumberNode, FloatNode, StringNode, CharNode, BoolNode, NoneNode,
    VarNode, IndexNode, BinaryOpNode, UnaryOpNode, ConcatNode, ArrayNode,
    ListNode, LengthNode, PrintNode, AssignNode, ConstAssignNode, IndexAssignNode,
    ListAppendNode, BreakNode, ContinueNode, ForInNode, WhileNode, IfNode,
    CaseNode, SwitchNode, StructDefNode, StructInitNode, GetFieldNode, SetFieldNode,
    FuncDefNode, ReturnNode, FuncCallNode
)

class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def consume(self, expected_type=None, expected_val=None):
        tok = self.peek()
        if not tok:
            raise SyntaxError("تعبير غير مكتمل")
        if expected_type and tok.type != expected_type:
            raise SyntaxError(f"خطأ صيغة في السطر {tok.line}:{tok.column}: متوقع {expected_type} ووجد {tok.type}")
        if expected_val and tok.value != expected_val:
            raise SyntaxError(f"خطأ صيغة في السطر {tok.line}:{tok.column}: متوقع '{expected_val}' ووجد '{tok.value}'")
        self.pos += 1
        return tok

    def parse_program(self):
        statements = []
        while self.peek():
            if self.peek().type in (TOKEN_NEWLINE, TOKEN_INDENT, TOKEN_DEDENT):
                self.pos += 1
                continue
            stmt = self.parse_statement()
            if stmt:
                statements.append(stmt)
        return statements

    def parse_statement(self):
        tok = self.peek()
        if not tok:
            return None

        # تعريف ثابت
        if tok.type == TOKEN_IDENT and tok.value == "ثابت":
            t_const = self.consume(TOKEN_IDENT, "ثابت")
            var_name_tok = self.consume(TOKEN_IDENT)
            expected_type = None
            if self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value != "=":
                type_tok = self.consume(TOKEN_IDENT)
                expected_type = type_tok.value
            self.consume(TOKEN_PUNCT, "=")
            val_expr = self.parse_expression()
            return ConstAssignNode(var_name_tok.value, val_expr, expected_type=expected_type, line=t_const.line, column=t_const.column)

        # أمر توقف
        if tok.type == TOKEN_IDENT and tok.value == "توقف":
            t = self.consume(TOKEN_IDENT, "توقف")
            return BreakNode(line=t.line, column=t.column)

        # أمر تجاوز
        if tok.type == TOKEN_IDENT and tok.value == "تجاوز":
            t = self.consume(TOKEN_IDENT, "تجاوز")
            return ContinueNode(line=t.line, column=t.column)

        # تعريف دالة
        if tok.type == TOKEN_IDENT and tok.value == "داله":
            t_func = self.consume(TOKEN_IDENT, "داله")
            func_name_tok = self.consume(TOKEN_IDENT)
            self.consume(TOKEN_OP, "(")
            params = []
            if not (self.peek() and self.peek().type == TOKEN_OP and self.peek().value == ")"):
                while True:
                    param_name_tok = self.consume(TOKEN_IDENT)
                    param_type_tok = self.consume(TOKEN_IDENT)
                    params.append((param_name_tok.value, param_type_tok.value))
                    if self.peek() and self.peek().type == TOKEN_PUNCT and self.peek().value == ",":
                        self.consume(TOKEN_PUNCT, ",")
                    else:
                        break
            self.consume(TOKEN_OP, ")")
            
            ret_type_tok = self.consume(TOKEN_IDENT)
            self.consume(TOKEN_PUNCT, ":")

            while self.peek() and self.peek().type == TOKEN_NEWLINE:
                self.pos += 1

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
                stmt = self.parse_statement()
                if stmt:
                    body.append(stmt)

            return FuncDefNode(func_name_tok.value, params, ret_type_tok.value, body, line=t_func.line, column=t_func.column)

        # أمر الإرجاع
        if tok.type == TOKEN_IDENT and tok.value == "ارجع":
            t_ret = self.consume(TOKEN_IDENT, "ارجع")
            if self.peek() and self.peek().type not in (TOKEN_NEWLINE, TOKEN_DEDENT):
                expr = self.parse_expression()
            else:
                expr = None
            return ReturnNode(expr, line=t_ret.line, column=t_ret.column)

        # تعريف هيكل
        if tok.type == TOKEN_IDENT and tok.value == "هيكل":
            t_struct = self.consume(TOKEN_IDENT, "هيكل")
            struct_name_tok = self.consume(TOKEN_IDENT)
            self.consume(TOKEN_PUNCT, ":")

            while self.peek() and self.peek().type == TOKEN_NEWLINE:
                self.pos += 1

            fields = []
            if self.peek() and self.peek().type == TOKEN_INDENT:
                self.consume(TOKEN_INDENT)
                while self.peek() and self.peek().type != TOKEN_DEDENT:
                    if self.peek().type == TOKEN_NEWLINE:
                        self.pos += 1
                        continue
                    f_stmt = self.parse_statement()
                    if isinstance(f_stmt, AssignNode):
                        fields.append((f_stmt.var_name, f_stmt.value_expr))
                    elif isinstance(f_stmt, VarNode):
                        fields.append((f_stmt.name, None))
                if self.peek() and self.peek().type == TOKEN_DEDENT:
                    self.consume(TOKEN_DEDENT)

            return StructDefNode(struct_name_tok.value, fields, line=t_struct.line, column=t_struct.column)

        # شرط اذا / غير ذلك
        if tok.type == TOKEN_IDENT and tok.value in ("اذا", "إذا"):
            t_if = self.consume(TOKEN_IDENT)
            condition = self.parse_expression()
            self.consume(TOKEN_PUNCT, ":")

            while self.peek() and self.peek().type == TOKEN_NEWLINE:
                self.pos += 1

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
                stmt = self.parse_statement()
                if stmt:
                    body.append(stmt)

            save_pos = self.pos
            while self.peek() and self.peek().type == TOKEN_NEWLINE:
                self.pos += 1

            else_body = []
            tok_next = self.peek()
            if tok_next and tok_next.type == TOKEN_IDENT and tok_next.value == "غير ذلك":
                self.consume(TOKEN_IDENT)
                self.consume(TOKEN_PUNCT, ":")
                while self.peek() and self.peek().type == TOKEN_NEWLINE:
                    self.pos += 1

                if self.peek() and self.peek().type == TOKEN_INDENT:
                    self.consume(TOKEN_INDENT)
                    while self.peek() and self.peek().type != TOKEN_DEDENT:
                        if self.peek().type == TOKEN_NEWLINE:
                            self.pos += 1
                            continue
                        stmt = self.parse_statement()
                        if stmt:
                            else_body.append(stmt)
                    if self.peek() and self.peek().type == TOKEN_DEDENT:
                        self.consume(TOKEN_DEDENT)
                else:
                    stmt = self.parse_statement()
                    if stmt:
                        else_body.append(stmt)
            else:
                self.pos = save_pos

            return IfNode(condition, body, else_body, line=t_if.line, column=t_if.column)

        # جملة حالات
        if tok.type == TOKEN_IDENT and tok.value == "حالات":
            t_switch = self.consume(TOKEN_IDENT, "حالات")
            expr = self.parse_expression()
            self.consume(TOKEN_PUNCT, ":")

            while self.peek() and self.peek().type == TOKEN_NEWLINE:
                self.pos += 1

            cases = []
            if self.peek() and self.peek().type == TOKEN_INDENT:
                self.consume(TOKEN_INDENT)
                while self.peek() and self.peek().type != TOKEN_DEDENT:
                    if self.peek().type == TOKEN_NEWLINE:
                        self.pos += 1
                        continue

                    if self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "حاله":
                        t_case = self.consume(TOKEN_IDENT, "حاله")
                        patterns = []
                        is_default = False

                        if self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "_":
                            self.consume(TOKEN_IDENT, "_")
                            is_default = True
                        else:
                            while True:
                                pat_expr = self.parse_logical_and()
                                patterns.append(pat_expr)
                                if self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "او":
                                    self.consume(TOKEN_IDENT, "او")
                                else:
                                    break

                        self.consume(TOKEN_PUNCT, ":")

                        while self.peek() and self.peek().type == TOKEN_NEWLINE:
                            self.pos += 1

                        case_body = []
                        if self.peek() and self.peek().type == TOKEN_INDENT:
                            self.consume(TOKEN_INDENT)
                            while self.peek() and self.peek().type != TOKEN_DEDENT:
                                if self.peek().type == TOKEN_NEWLINE:
                                    self.pos += 1
                                    continue
                                stmt = self.parse_statement()
                                if stmt:
                                    case_body.append(stmt)
                            if self.peek() and self.peek().type == TOKEN_DEDENT:
                                self.consume(TOKEN_DEDENT)
                        else:
                            stmt = self.parse_statement()
                            if stmt:
                                case_body.append(stmt)

                        cases.append(CaseNode(patterns, case_body, is_default=is_default, line=t_case.line, column=t_case.column))
                    else:
                        raise SyntaxError(f"متوقع 'حاله' داخل كتلة 'حالات' في السطر {self.peek().line}:{self.peek().column}")

                if self.peek() and self.peek().type == TOKEN_DEDENT:
                    self.consume(TOKEN_DEDENT)

            return SwitchNode(expr, cases, line=t_switch.line, column=t_switch.column)

        # حلقة طالما
        if tok.type == TOKEN_IDENT and tok.value == "طالما":
            t_while = self.consume(TOKEN_IDENT, "طالما")
            condition = self.parse_expression()
            self.consume(TOKEN_PUNCT, ":")

            while self.peek() and self.peek().type == TOKEN_NEWLINE:
                self.pos += 1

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
                stmt = self.parse_statement()
                if stmt:
                    body.append(stmt)

            return WhileNode(condition, body, line=t_while.line, column=t_while.column)

        # حلقة لكل
        if tok.type == TOKEN_IDENT and tok.value == "لكل":
            t_for = self.consume(TOKEN_IDENT, "لكل")
            item_tok = self.consume(TOKEN_IDENT)
            self.consume(TOKEN_IDENT, "في")
            iterable_expr = self.parse_expression()
            self.consume(TOKEN_PUNCT, ":")

            while self.peek() and self.peek().type == TOKEN_NEWLINE:
                self.pos += 1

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
                stmt = self.parse_statement()
                if stmt:
                    body.append(stmt)

            return ForInNode(item_tok.value, iterable_expr, body, line=t_for.line, column=t_for.column)

        # أمر الطباعة
        if tok.type == TOKEN_IDENT and tok.value == "اطبع":
            t_print = self.consume(TOKEN_IDENT, "اطبع")
            self.consume(TOKEN_OP, "(")
            expr = self.parse_expression()
            self.consume(TOKEN_OP, ")")
            return PrintNode(expr, line=t_print.line, column=t_print.column)

        # أمر الإضافة
        if tok.type == TOKEN_IDENT and tok.value == "اضف":
            t_add = self.consume(TOKEN_IDENT)
            self.consume(TOKEN_OP, "(")
            list_tok = self.consume(TOKEN_IDENT)
            self.consume(TOKEN_PUNCT, ",")
            val_expr = self.parse_expression()
            self.consume(TOKEN_OP, ")")
            return ListAppendNode(list_tok.value, val_expr, line=t_add.line, column=t_add.column)

        # التعيينات والتعبير المباشر
        expr = self.parse_expression()

        if isinstance(expr, VarNode) and self.peek() and self.peek().type == TOKEN_IDENT:
            if self.pos + 1 < len(self.tokens) and self.tokens[self.pos + 1].type == TOKEN_PUNCT and self.tokens[self.pos + 1].value == "=":
                type_tok = self.consume(TOKEN_IDENT)
                self.consume(TOKEN_PUNCT, "=")
                val_expr = self.parse_expression()
                return AssignNode(expr.name, val_expr, expected_type=type_tok.value, line=expr.line, column=expr.column)

        if self.peek() and self.peek().type == TOKEN_PUNCT and self.peek().value == "=":
            self.consume(TOKEN_PUNCT, "=")
            val_expr = self.parse_expression()

            if isinstance(expr, VarNode):
                return AssignNode(expr.name, val_expr, line=expr.line, column=expr.column)
            elif isinstance(expr, GetFieldNode):
                return SetFieldNode(expr.obj_expr, expr.field_name, val_expr, line=expr.line, column=expr.column)
            elif isinstance(expr, IndexNode):
                if isinstance(val_expr, ListNode) and isinstance(expr.var_name, str):
                    return AssignNode(expr.var_name, ArrayNode(val_expr.elements, capacity=expr.index_expr, line=val_expr.line, column=val_expr.column), line=expr.line, column=expr.column)
                return IndexAssignNode(expr.var_name, expr.index_expr, val_expr, line=expr.line, column=expr.column)

        return expr

    def parse_expression(self):
        return self.parse_logical_or()

    def parse_logical_or(self):
        left = self.parse_logical_and()
        while self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "او":
            op_tok = self.consume(TOKEN_IDENT)
            right = self.parse_logical_and()
            left = BinaryOpNode(left, op_tok.value, right, line=op_tok.line, column=op_tok.column)
        return left

    def parse_logical_and(self):
        left = self.parse_comparison()
        while self.peek() and self.peek().type == TOKEN_IDENT and self.peek().value == "و":
            op_tok = self.consume(TOKEN_IDENT)
            right = self.parse_comparison()
            left = BinaryOpNode(left, op_tok.value, right, line=op_tok.line, column=op_tok.column)
        return left

    def parse_comparison(self):
        left = self.parse_concat()
        while self.peek() and self.peek().type == TOKEN_OP and self.peek().value in (">", "<", ">=", "<=", "==", "!="):
            op_tok = self.consume(TOKEN_OP)
            right = self.parse_concat()
            left = BinaryOpNode(left, op_tok.value, right, line=op_tok.line, column=op_tok.column)
        return left

    def parse_concat(self):
        left = self.parse_add_sub()
        parts = [left]
        line, col = left.line, left.column
        while self.peek() and self.peek().type == TOKEN_CONCAT:
            self.consume(TOKEN_CONCAT)
            parts.append(self.parse_add_sub())

        if len(parts) == 1:
            return parts[0]
        return ConcatNode(parts, line=line, column=col)

    def parse_add_sub(self):
        left = self.parse_mul_div()
        while self.peek() and self.peek().type == TOKEN_OP and self.peek().value in ("+", "-"):
            op_tok = self.consume(TOKEN_OP)
            right = self.parse_mul_div()
            left = BinaryOpNode(left, op_tok.value, right, line=op_tok.line, column=op_tok.column)
        return left

    def parse_mul_div(self):
        left = self.parse_unary()
        while self.peek() and self.peek().type == TOKEN_OP and self.peek().value in ("*", "/"):
            op_tok = self.consume(TOKEN_OP)
            right = self.parse_unary()
            left = BinaryOpNode(left, op_tok.value, right, line=op_tok.line, column=op_tok.column)
        return left

    def parse_unary(self):
        tok = self.peek()
        if tok and tok.type == TOKEN_OP and tok.value in ("!", "-"):
            op_tok = self.consume(TOKEN_OP)
            right = self.parse_unary()
            return UnaryOpNode(op_tok.value, right, line=op_tok.line, column=op_tok.column)
        return self.parse_primary()

    def parse_primary(self):
        tok = self.peek()
        if not tok:
            raise SyntaxError("متوقع قيمة أو تعبير")

        base_node = None

        if tok.type == TOKEN_PUNCT and tok.value == "[":
            start_tok = self.consume(TOKEN_PUNCT, "[")
            elements = []
            if not (self.peek() and self.peek().type == TOKEN_PUNCT and self.peek().value == "]"):
                while True:
                    elements.append(self.parse_expression())
                    if self.peek() and self.peek().type == TOKEN_PUNCT and self.peek().value == ",":
                        self.consume(TOKEN_PUNCT, ",")
                    else:
                        break
            self.consume(TOKEN_PUNCT, "]")
            base_node = ListNode(elements, line=start_tok.line, column=start_tok.column)

        elif tok.type == TOKEN_IDENT and tok.value == "طول":
            len_tok = self.consume(TOKEN_IDENT, "طول")
            self.consume(TOKEN_OP, "(")
            arg_expr = self.parse_expression()
            self.consume(TOKEN_OP, ")")
            base_node = LengthNode(arg_expr, line=len_tok.line, column=len_tok.column)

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
            id_tok = self.consume(TOKEN_IDENT)
            ident_name = id_tok.value
            if self.peek() and self.peek().type == TOKEN_OP and self.peek().value == "(":
                self.consume(TOKEN_OP, "(")
                args = []
                if not (self.peek() and self.peek().type == TOKEN_OP and self.peek().value == ")"):
                    while True:
                        args.append(self.parse_expression())
                        if self.peek() and self.peek().type == TOKEN_PUNCT and self.peek().value == ",":
                            self.consume(TOKEN_PUNCT, ",")
                        else:
                            break
                self.consume(TOKEN_OP, ")")
                base_node = FuncCallNode(ident_name, args, line=id_tok.line, column=id_tok.column)
            else:
                base_node = VarNode(ident_name, line=id_tok.line, column=id_tok.column)

        elif tok.type == TOKEN_OP and tok.value == "(":
            self.consume(TOKEN_OP, "(")
            expr = self.parse_expression()
            self.consume(TOKEN_OP, ")")
            base_node = expr
        else:
            raise SyntaxError(f"تعبير غير صالح عند '{tok.value}' في السطر {tok.line}:{tok.column}")

        node = base_node
        while self.peek():
            if self.peek().type == TOKEN_PUNCT and self.peek().value == ".":
                dot_tok = self.consume(TOKEN_PUNCT, ".")
                field_tok = self.consume(TOKEN_IDENT)
                node = GetFieldNode(node, field_tok.value, line=dot_tok.line, column=dot_tok.column)
            elif self.peek().type == TOKEN_PUNCT and self.peek().value == "[":
                bracket_tok = self.consume(TOKEN_PUNCT, "[")
                idx_expr = self.parse_expression()
                self.consume(TOKEN_PUNCT, "]")
                if isinstance(node, VarNode):
                    node = IndexNode(node.name, idx_expr, line=bracket_tok.line, column=bracket_tok.column)
                else:
                    node = IndexNode(node, idx_expr, line=bracket_tok.line, column=bracket_tok.column)
            else:
                break
        return node

def parse_code(code: str):
    tokens = tokenize(code)
    parser = Parser(tokens)
    return parser.parse_program()