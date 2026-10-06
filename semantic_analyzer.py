# my_compiler/semantic_analyzer.py

from .diagnostics import CompilerError
from .symbol_table import SymbolTable, Symbol
from .ast_nodes import (
    NumberNode, FloatNode, StringNode, CharNode, BoolNode, NoneNode,
    VarNode, IndexNode, BinaryOpNode, UnaryOpNode, ConcatNode, ArrayNode,
    ListNode, LengthNode, PrintNode, AssignNode, ConstAssignNode, IndexAssignNode,
    ListAppendNode, BreakNode, ContinueNode, ForInNode, WhileNode, IfNode,
    CaseNode, SwitchNode, StructDefNode, StructInitNode, GetFieldNode, SetFieldNode,
    FuncDefNode, ReturnNode, FuncCallNode
)

ARABIC_TYPES = {
    "نص": "str",
    "رمز": "char",
    "عدد": "int",
    "كسر": "float",
    "منطقي": "bool",
    "فراغ": "void",
    "لاشيء": "none"
}

INTERNAL_TO_ARABIC = {v: k for k, v in ARABIC_TYPES.items()}

def type_to_arabic(t):
    if isinstance(t, str):
        return INTERNAL_TO_ARABIC.get(t, t)
    if isinstance(t, tuple):
        if t[0] == "struct":
            return f"هيكل {t[1]}"
        if t[0] == "array":
            return f"مصفوفة[{type_to_arabic(t[1])}]"
        if t[0] == "list":
            return f"قائمة[{type_to_arabic(t[1])}]"
    return str(t)

class SemanticAnalyzer:
    def __init__(self, source_code: str):
        self.current_scope = SymbolTable()
        self.source_code = source_code
        self.in_loop = False
        self.current_func_ret_type = None

    def raise_error(self, message: str, node):
        line = getattr(node, 'line', 0)
        column = getattr(node, 'column', 0)
        raise CompilerError(message, line, column, self.source_code)

    def analyze(self, node):
        if node is None:
            return None
        if isinstance(node, list):
            res = None
            for stmt in node:
                res = self.analyze(stmt)
            return res
        method_name = f"visit_{type(node).__name__}"
        visitor = getattr(self, method_name, self.generic_visit)
        return visitor(node)

    def generic_visit(self, node):
        return None

    def visit_NumberNode(self, node):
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
        symbol = self.current_scope.lookup(node.name)
        if not symbol:
            self.raise_error(f"المتغير '{node.name}' غير معرف في هذا النطاق", node)
        node.inferred_type = symbol.type
        return symbol.type

    def visit_BinaryOpNode(self, node):
        left_type = self.analyze(node.left)
        right_type = self.analyze(node.right)

        if node.op in ("و", "او"):
            if left_type != "bool" or right_type != "bool":
                self.raise_error(f"المعامل المنطقي '{node.op}' يتطلب قيماً منطقية", node)
            node.inferred_type = "bool"
            return "bool"

        if node.op in (">", "<", ">=", "<=", "==", "!="):
            if left_type not in ("int", "float") or right_type not in ("int", "float"):
                if left_type != right_type:
                    self.raise_error(f"لا يمكن مقارنة أنواع مختلفة '{type_to_arabic(left_type)}' و '{type_to_arabic(right_type)}'", node)
            node.inferred_type = "bool"
            return "bool"

        if left_type not in ("int", "float") or right_type not in ("int", "float"):
            self.raise_error(f"العملية '{node.op}' غير مدعومة للأنواع '{type_to_arabic(left_type)}' و '{type_to_arabic(right_type)}'", node)

        res_type = "float" if (left_type == "float" or right_type == "float") else "int"
        node.inferred_type = res_type
        return res_type

    def visit_UnaryOpNode(self, node):
        expr_type = self.analyze(node.expr)
        if node.op == "!":
            if expr_type != "bool":
                self.raise_error("معامل النفي '!' يتطلب قيمة منطقية", node)
            node.inferred_type = "bool"
            return "bool"
        elif node.op == "-":
            if expr_type not in ("int", "float"):
                self.raise_error("معامل السالب '-' ينطبق فقط على الأعداد", node)
            node.inferred_type = expr_type
            return expr_type
        node.inferred_type = expr_type
        return expr_type

    def visit_ConcatNode(self, node):
        for part in node.parts:
            p_type = self.analyze(part)
            if isinstance(p_type, tuple):
                self.raise_error("لا يمكن دمج مصفوفات أو قوائم أو هياكل مباشرة", part)
        node.inferred_type = "str"
        return "str"

    def visit_ArrayNode(self, node):
        if not node.elements:
            self.raise_error("المصفوفات تتطلب عنصراً واحداً على الأقل", node)
        elem_types = [self.analyze(e) for e in node.elements]
        first_t = elem_types[0]
        for t in elem_types[1:]:
            if t != first_t:
                self.raise_error(f"جميع عناصر المصفوفة يجب أن تكون من نفس النوع (متوقع '{type_to_arabic(first_t)}' ووجد '{type_to_arabic(t)}')", node)
        arr_type = ("array", first_t, len(node.elements))
        node.inferred_type = arr_type
        return arr_type

    def visit_ListNode(self, node):
        if not node.elements:
            list_type = ("list", "int")
        else:
            elem_types = [self.analyze(e) for e in node.elements]
            first_t = elem_types[0]
            for t in elem_types[1:]:
                if t != first_t:
                    self.raise_error("جميع عناصر القائمة يجب أن تكون من نفس النوع", node)
            list_type = ("list", first_t)
        node.inferred_type = list_type
        return list_type

    def visit_LengthNode(self, node):
        expr_type = self.analyze(node.expr)
        if not (isinstance(expr_type, tuple) and expr_type[0] in ("array", "list")) and expr_type != "str":
            self.raise_error("دالة 'طول' تعمل فقط مع القوائم والمصفوفات والنصوص", node)
        node.inferred_type = "int"
        return "int"

    def visit_ConstAssignNode(self, node):
        val_type = self.analyze(node.value_expr)

        if node.expected_type:
            expected_internal = ARABIC_TYPES.get(node.expected_type, node.expected_type)
            if val_type != expected_internal:
                self.raise_error(f"نوع القيمة المسندة '{type_to_arabic(val_type)}' لا يطابق النوع المتوقع '{type_to_arabic(expected_internal)}'", node)
            var_type = expected_internal
        else:
            var_type = val_type

        if self.current_scope.contains_locally(node.var_name):
            self.raise_error(f"المتغير أو الثابت '{node.var_name}' معرف بالفعل في هذا النطاق", node)

        self.current_scope.define(node.var_name, Symbol(node.var_name, var_type, is_const=True))

    def visit_AssignNode(self, node):
        val_type = self.analyze(node.value_expr)
        symbol = self.current_scope.lookup(node.var_name)

        if symbol:
            if symbol.is_const:
                self.raise_error(f"لا يمكن تعديل قيمة الثابت '{node.var_name}'", node)
            if node.expected_type:
                expected_internal = ARABIC_TYPES.get(node.expected_type, node.expected_type)
                if val_type != expected_internal:
                    self.raise_error(f"نوع القيمة المسندة '{type_to_arabic(val_type)}' لا يطابق النوع المحدد '{type_to_arabic(expected_internal)}'", node)
            else:
                if symbol.type != val_type:
                    if not (symbol.type in ("int", "float") and val_type in ("int", "float")):
                        self.raise_error(f"لا يمكن تعيين قيمة من النوع '{type_to_arabic(val_type)}' للمتغير '{node.var_name}' من النوع '{type_to_arabic(symbol.type)}'", node)
        else:
            if node.expected_type:
                expected_internal = ARABIC_TYPES.get(node.expected_type, node.expected_type)
                if val_type != expected_internal:
                    self.raise_error(f"نوع القيمة المسندة '{type_to_arabic(val_type)}' لا يطابق النوع المتوقع '{type_to_arabic(expected_internal)}'", node)
                var_type = expected_internal
            else:
                var_type = val_type
            self.current_scope.define(node.var_name, Symbol(node.var_name, var_type, is_const=False))

    def visit_IndexNode(self, node):
        if isinstance(node.var_name, str):
            symbol = self.current_scope.lookup(node.var_name)
            if not symbol:
                self.raise_error(f"المتغير '{node.var_name}' غير معرف في هذا النطاق", node)
            container_type = symbol.type
        else:
            container_type = self.analyze(node.var_name)

        idx_type = self.analyze(node.index_expr)
        if idx_type != "int":
            self.raise_error("فهرس الوصول يجب أن يكون عدداً صحيحاً", node)

        if not (isinstance(container_type, tuple) and container_type[0] in ("array", "list")) and container_type != "str":
            self.raise_error("عملية الوصول بالفهرس تنطبق فقط على المصفوفات والقوائم والنصوص", node)

        if container_type == "str":
            res_type = "char"
        else:
            res_type = container_type[1]

        node.inferred_type = res_type
        return res_type

    def visit_IndexAssignNode(self, node):
        if isinstance(node.var_name, str):
            symbol = self.current_scope.lookup(node.var_name)
            if not symbol:
                self.raise_error(f"المتغير '{node.var_name}' غير معرف في هذا النطاق", node)
            if symbol.is_const:
                self.raise_error(f"لا يمكن التعديل على عناصر الثابت '{node.var_name}'", node)
            container_type = symbol.type
        else:
            container_type = self.analyze(node.var_name)

        idx_type = self.analyze(node.index_expr)
        if idx_type != "int":
            self.raise_error("فهرس الوصول يجب أن يكون عدداً صحيحاً", node)

        val_type = self.analyze(node.value_expr)

        if not (isinstance(container_type, tuple) and container_type[0] in ("array", "list")):
            self.raise_error("لا يمكن التعيين بالفهرس إلا للمصفوفات والقوائم", node)

        elem_type = container_type[1]
        if val_type != elem_type:
            self.raise_error(f"نوع القيمة '{type_to_arabic(val_type)}' لا يطابق نوع عناصر الحاوية '{type_to_arabic(elem_type)}'", node)

    def visit_ListAppendNode(self, node):
        symbol = self.current_scope.lookup(node.list_name)
        if not symbol:
            self.raise_error(f"القائمة '{node.list_name}' غير معرفة", node)
        if symbol.is_const:
            self.raise_error(f"لا يمكن الإضافة إلى الثابت '{node.list_name}'", node)
        if not (isinstance(symbol.type, tuple) and symbol.type[0] == "list"):
            self.raise_error(f"الأمر 'اضف' يعمل فقط مع القوائم (المتغير '{node.list_name}' من النوع '{type_to_arabic(symbol.type)}')", node)

        val_type = self.analyze(node.value_expr)
        elem_type = symbol.type[1]
        if val_type != elem_type:
            self.raise_error(f"لا يمكن إضافة عنصر من النوع '{type_to_arabic(val_type)}' إلى قائمة من النوع '{type_to_arabic(elem_type)}'", node)

    def visit_BreakNode(self, node):
        if not self.in_loop:
            self.raise_error("الأمر 'توقف' يمكن استخدامه فقط داخل الحلقات", node)

    def visit_ContinueNode(self, node):
        if not self.in_loop:
            self.raise_error("الأمر 'تجاوز' يمكن استخدامه فقط داخل الحلقات", node)

    def visit_WhileNode(self, node):
        cond_type = self.analyze(node.condition)
        if cond_type != "bool":
            self.raise_error("شرط حلقة 'طالما' يجب أن يكون تعبيراً منطقياً", node)
        prev_loop = self.in_loop
        self.in_loop = True
        for stmt in node.body:
            self.analyze(stmt)
        self.in_loop = prev_loop

    def visit_ForInNode(self, node):
        iter_type = self.analyze(node.iterable_expr)
        if not (isinstance(iter_type, tuple) and iter_type[0] in ("array", "list")):
            self.raise_error("حلقة 'لكل' تتطلب مصفوفة أو قائمة للتكرار عليها", node)
        elem_type = iter_type[1]

        prev_scope = self.current_scope
        self.current_scope = SymbolTable(parent=prev_scope)
        self.current_scope.define(node.item_name, Symbol(node.item_name, elem_type, is_const=False))

        prev_loop = self.in_loop
        self.in_loop = True
        for stmt in node.body:
            self.analyze(stmt)
        self.in_loop = prev_loop
        self.current_scope = prev_scope

    def visit_IfNode(self, node):
        cond_type = self.analyze(node.condition)
        if cond_type != "bool":
            self.raise_error("شرط 'اذا' يجب أن يكون تعبيراً منطقياً", node)

        prev_scope = self.current_scope
        self.current_scope = SymbolTable(parent=prev_scope)
        for stmt in node.body:
            self.analyze(stmt)
        self.current_scope = prev_scope

        if node.else_body:
            self.current_scope = SymbolTable(parent=prev_scope)
            for stmt in node.else_body:
                self.analyze(stmt)
            self.current_scope = prev_scope

    def visit_SwitchNode(self, node):
        target_type = self.analyze(node.expr)
        prev_scope = self.current_scope

        for case in node.cases:
            if not case.is_default:
                for pattern in case.patterns:
                    pat_type = self.analyze(pattern)
                    if pat_type != target_type and not (target_type in ("int", "float") and pat_type in ("int", "float")):
                        self.raise_error(f"نوع النمط '{type_to_arabic(pat_type)}' لا يطابق نوع التعبير الموجه '{type_to_arabic(target_type)}'", case)

            self.current_scope = SymbolTable(parent=prev_scope)
            for stmt in case.body:
                self.analyze(stmt)
            self.current_scope = prev_scope

    def visit_StructDefNode(self, node):
        if self.current_scope.contains_locally(node.struct_name):
            self.raise_error(f"الهيكل '{node.struct_name}' معرف بالفعل في هذا النطاق", node)

        field_names = []
        field_types_dict = {}
        for f_name, f_expr in node.fields:
            field_names.append(f_name)
            if f_expr is not None:
                f_type = self.analyze(f_expr)
            else:
                f_type = "int"
            field_types_dict[f_name] = f_type

        struct_type = ("struct", node.struct_name, field_names, field_types_dict, None)
        self.current_scope.define_struct(node.struct_name, struct_type)

    def visit_StructInitNode(self, node):
        struct_info = self.current_scope.lookup_struct(node.struct_name)
        if not struct_info:
            self.raise_error(f"الهيكل '{node.struct_name}' غير معرف", node)

        _, struct_name, field_names, field_types_dict, _ = struct_info
        if len(node.args) > len(field_names):
            self.raise_error(f"عدد الوسائط التمريرية لتنفيذ الهيكل '{struct_name}' أكثر من عدد الحقول المعرفة", node)

        for idx, arg in enumerate(node.args):
            arg_type = self.analyze(arg)
            f_name = field_names[idx]
            expected_type = field_types_dict[f_name]
            if arg_type != expected_type:
                self.raise_error(f"وسيط الحقل '{f_name}' من النوع '{type_to_arabic(arg_type)}' لا يطابق النوع المتوقع '{type_to_arabic(expected_type)}'", node)

        struct_type = ("struct", struct_name, field_names, field_types_dict, None)
        node.inferred_type = struct_type
        return struct_type

    def visit_GetFieldNode(self, node):
        obj_type = self.analyze(node.obj_expr)
        if not (isinstance(obj_type, tuple) and obj_type[0] == "struct"):
            self.raise_error("الوصول للحقول ينطبق فقط على الهياكل", node)

        _, struct_name, field_names, field_types_dict, _ = obj_type
        if node.field_name not in field_names:
            self.raise_error(f"الحقل '{node.field_name}' غير موجود في الهيكل '{struct_name}'", node)

        field_type = field_types_dict[node.field_name]
        node.inferred_type = field_type
        return field_type

    def visit_SetFieldNode(self, node):
        obj_type = self.analyze(node.obj_expr)
        if not (isinstance(obj_type, tuple) and obj_type[0] == "struct"):
            self.raise_error("تعديل الحقول ينطبق فقط على الهياكل", node)

        _, struct_name, field_names, field_types_dict, _ = obj_type
        if node.field_name not in field_names:
            self.raise_error(f"الحقل '{node.field_name}' غير موجود في الهيكل '{struct_name}'", node)

        val_type = self.analyze(node.value_expr)
        expected_type = field_types_dict[node.field_name]
        if val_type != expected_type:
            self.raise_error(f"القيمة من النوع '{type_to_arabic(val_type)}' لا تطابق نوع الحقل '{type_to_arabic(expected_type)}'", node)

    def visit_FuncDefNode(self, node):
        if self.current_scope.contains_locally(node.name):
            self.raise_error(f"الدالة '{node.name}' معرفة بالفعل في هذا النطاق", node)

        ret_type_internal = ARABIC_TYPES.get(node.return_type, node.return_type)

        param_info = []
        for p_name, p_type_str in node.params:
            p_type = ARABIC_TYPES.get(p_type_str, p_type_str)
            param_info.append((p_name, p_type))

        func_info = {
            "name": node.name,
            "params": param_info,
            "return_type": ret_type_internal,
            "node": node
        }
        self.current_scope.define_function(node.name, func_info)

        prev_scope = self.current_scope
        func_scope = SymbolTable(parent=prev_scope)

        for p_name, p_type in param_info:
            func_scope.define(p_name, Symbol(p_name, p_type, is_const=False))

        self.current_scope = func_scope
        prev_ret_type = self.current_func_ret_type
        self.current_func_ret_type = ret_type_internal

        for stmt in node.body:
            self.analyze(stmt)

        self.current_func_ret_type = prev_ret_type
        self.current_scope = prev_scope

    def visit_FuncCallNode(self, node):
        if self.current_scope.contains_struct(node.name):
            init_node = StructInitNode(node.name, node.args, line=node.line, column=node.column)
            return self.visit_StructInitNode(init_node)

        func_info = self.current_scope.lookup_function(node.name)
        if not func_info:
            self.raise_error(f"الدالة أو الهيكل '{node.name}' غير معرف", node)

        params = func_info["params"]
        if len(node.args) != len(params):
            self.raise_error(f"الدالة '{node.name}' تتوقع {len(params)} وسائط ووصل {len(node.args)} وسائط", node)

        for idx, arg in enumerate(node.args):
            arg_type = self.analyze(arg)
            p_name, p_expected_type = params[idx]
            if arg_type != p_expected_type and not (p_expected_type == "float" and arg_type == "int"):
                self.raise_error(f"الوسيط رقم {idx+1} ('{p_name}') يتوقع نوع '{type_to_arabic(p_expected_type)}' ووجد '{type_to_arabic(arg_type)}'", node)

        ret_type = func_info["return_type"]
        node.inferred_type = ret_type
        return ret_type

    def visit_ReturnNode(self, node):
        if self.current_func_ret_type is None:
            self.raise_error("الأمر 'ارجع' يمكن استخدامه فقط داخل الدوال", node)

        if node.value_expr is not None:
            val_type = self.analyze(node.value_expr)
            if val_type != self.current_func_ret_type and not (self.current_func_ret_type == "float" and val_type == "int"):
                self.raise_error(f"نوع قيمة الإرجاع '{type_to_arabic(val_type)}' لا يطابق نوع إرجاع الدالة '{type_to_arabic(self.current_func_ret_type)}'", node)
        else:
            if self.current_func_ret_type != "void":
                self.raise_error(f"الدالة تتوقع إرجاع قيمة من النوع '{type_to_arabic(self.current_func_ret_type)}'", node)

    def visit_PrintNode(self, node):
        self.analyze(node.expr)