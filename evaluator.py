# my_compiler/evaluator.py

import ctypes
from llvmlite import ir, binding
from .ast_nodes import (
    NumberNode, FloatNode, StringNode, CharNode, BoolNode, NoneNode,
    VarNode, IndexNode, BinaryOpNode, UnaryOpNode, ConcatNode, ArrayNode,
    ListNode, LengthNode, PrintNode, AssignNode, ConstAssignNode, IndexAssignNode,
    ListAppendNode, BreakNode, ContinueNode, ForInNode, WhileNode, IfNode,
    CaseNode, SwitchNode, StructDefNode, StructInitNode, GetFieldNode, SetFieldNode,
    FuncDefNode, ReturnNode, FuncCallNode
)
from .values import get_llvm_type, get_type_size, StringPool, create_utf8_encode_func
from .symbol_table import SymbolTable

ARABIC_TYPES = {"نص": "str", "رمز": "char", "عدد": "int", "كسر": "float", "منطقي": "bool", "فراغ": "void", "لاشيء": "none"}

def get_llvm_type_safe(t):
    if t == "none":
        return ir.IntType(8).as_pointer()
    return get_llvm_type(t)

class Evaluator:
    def __init__(self):
        self.module = ir.Module(name="arabic_language_module")
        self.module.triple = binding.get_default_triple()
        self.string_pool = StringPool(self.module)
        self.symbol_table = SymbolTable()
        self.str_counter = 0
        self.loop_stack = []

        self.printf = ir.Function(self.module, ir.FunctionType(ir.IntType(32), [ir.IntType(8).as_pointer()], var_arg=True), name="printf")
        self.sprintf = ir.Function(self.module, ir.FunctionType(ir.IntType(32), [ir.IntType(8).as_pointer(), ir.IntType(8).as_pointer()], var_arg=True), name="sprintf")
        self.strcmp = ir.Function(self.module, ir.FunctionType(ir.IntType(32), [ir.IntType(8).as_pointer(), ir.IntType(8).as_pointer()]), name="strcmp")
        self.malloc_fn = ir.Function(self.module, ir.FunctionType(ir.IntType(8).as_pointer(), [ir.IntType(64)]), name="malloc")
        self.realloc_fn = ir.Function(self.module, ir.FunctionType(ir.IntType(8).as_pointer(), [ir.IntType(8).as_pointer(), ir.IntType(64)]), name="realloc")

        self.utf8_encode_fn = create_utf8_encode_func(self.module)

        main_ty = ir.FunctionType(ir.IntType(32), [])
        self.main_func = ir.Function(self.module, main_ty, name="main")
        block = self.main_func.append_basic_block(name="entry")
        self.builder = ir.IRBuilder(block)
        self.current_func = self.main_func

    def get_bool_str_ptr(self, bool_val):
        t_ptr = self.string_pool.get_global_string_ptr(self.builder, "صواب")
        f_ptr = self.string_pool.get_global_string_ptr(self.builder, "خطاء")
        return self.builder.select(bool_val, t_ptr, f_ptr)

    def get_char_str_ptr(self, char_code_point):
        self.str_counter += 1
        buf_type = ir.ArrayType(ir.IntType(8), 8)
        buf_var = self.builder.alloca(buf_type, name=f"char_buf_{self.str_counter}")
        buf_ptr = self.builder.gep(buf_var, [ir.IntType(32)(0), ir.IntType(32)(0)])
        self.builder.call(self.utf8_encode_fn, [char_code_point, buf_ptr])
        return buf_ptr

    def apply_bin_op(self, left_val, left_type, right_val, right_type, op):
        if op in ("و", "او"):
            if op == "و": return self.builder.and_(left_val, right_val, name="and_tmp"), "bool"
            elif op == "او": return self.builder.or_(left_val, right_val, name="or_tmp"), "bool"

        if left_type == "none" or right_type == "none":
            if op == "==":
                is_eq = self.builder.icmp_unsigned("==", left_val, right_val, name="none_eq_tmp")
                return is_eq, "bool"
            elif op == "!=":
                is_neq = self.builder.icmp_unsigned("!=", left_val, right_val, name="none_neq_tmp")
                return is_neq, "bool"

        if left_type == "str" and right_type == "str":
            if op == "==":
                cmp_res = self.builder.call(self.strcmp, [left_val, right_val])
                is_eq = self.builder.icmp_signed("==", cmp_res, ir.IntType(32)(0), name="streq_tmp")
                return is_eq, "bool"
            elif op == "!=":
                cmp_res = self.builder.call(self.strcmp, [left_val, right_val])
                is_neq = self.builder.icmp_signed("!=", cmp_res, ir.IntType(32)(0), name="strneq_tmp")
                return is_neq, "bool"

        if left_type == "int" and right_type == "int":
            if op == "+": return self.builder.add(left_val, right_val, name="add_tmp"), "int"
            elif op == "-": return self.builder.sub(left_val, right_val, name="sub_tmp"), "int"
            elif op == "*": return self.builder.mul(left_val, right_val, name="mul_tmp"), "int"
            elif op == "/": return self.builder.sdiv(left_val, right_val, name="div_tmp"), "int"
            elif op == ">": return self.builder.icmp_signed(">", left_val, right_val, name="gt_tmp"), "bool"
            elif op == "<": return self.builder.icmp_signed("<", left_val, right_val, name="lt_tmp"), "bool"
            elif op == ">=": return self.builder.icmp_signed(">=", left_val, right_val, name="gte_tmp"), "bool"
            elif op == "<=": return self.builder.icmp_signed("<=", left_val, right_val, name="lte_tmp"), "bool"
            elif op == "==": return self.builder.icmp_signed("==", left_val, right_val, name="eq_tmp"), "bool"
            elif op == "!=": return self.builder.icmp_signed("!=", left_val, right_val, name="neq_tmp"), "bool"

        if left_type == "int": left_val = self.builder.sitofp(left_val, ir.DoubleType())
        if right_type == "int": right_val = self.builder.sitofp(right_val, ir.DoubleType())

        if op == "+": return self.builder.fadd(left_val, right_val, name="fadd_tmp"), "float"
        elif op == "-": return self.builder.fsub(left_val, right_val, name="fsub_tmp"), "float"
        elif op == "*": return self.builder.fmul(left_val, right_val, name="fmul_tmp"), "float"
        elif op == "/": return self.builder.fdiv(left_val, right_val, name="fdiv_tmp"), "float"
        elif op == ">": return self.builder.fcmp_ordered(">", left_val, right_val, name="fgt_tmp"), "bool"
        elif op == "<": return self.builder.fcmp_ordered("<", left_val, right_val, name="flt_tmp"), "bool"
        elif op == ">=": return self.builder.fcmp_ordered(">=", left_val, right_val, name="fgte_tmp"), "bool"
        elif op == "<=": return self.builder.fcmp_ordered("<=", left_val, right_val, name="flte_tmp"), "bool"
        elif op == "==": return self.builder.fcmp_ordered("==", left_val, right_val, name="feq_tmp"), "bool"
        elif op == "!=": return self.builder.fcmp_ordered("!=", left_val, right_val, name="fneq_tmp"), "bool"

        return left_val, left_type

    def compile_and_call_function(self, func_name, arg_vals, arg_types):
        func_data = self.symbol_table.get_function(func_name)
        func_def_node = func_data["node"]
        version_key = arg_types

        if version_key not in func_data["compiled_versions"]:
            llvm_param_types = []
            for t in arg_types:
                if isinstance(t, tuple):
                    llvm_param_types.append(get_llvm_type_safe(t).as_pointer())
                else:
                    llvm_param_types.append(get_llvm_type_safe(t))

            ret_type_info = ARABIC_TYPES.get(func_def_node.return_type, func_def_node.return_type)

            if ret_type_info == "void" or ret_type_info is None:
                llvm_ret_type = ir.VoidType()
            elif isinstance(ret_type_info, tuple):
                llvm_ret_type = get_llvm_type_safe(ret_type_info).as_pointer()
            else:
                llvm_ret_type = get_llvm_type_safe(ret_type_info)

            func_type = ir.FunctionType(llvm_ret_type, llvm_param_types)
            self.str_counter += 1
            unique_func_name = f"fn_{func_name}_{self.str_counter}"

            llvm_func = ir.Function(self.module, func_type, name=unique_func_name)

            func_data["compiled_versions"][version_key] = {
                "llvm_func": llvm_func,
                "ret_type": ret_type_info
            }

            prev_builder = self.builder
            prev_func = self.current_func
            prev_symbol_table = self.symbol_table
            prev_loop_stack = self.loop_stack

            entry_bb = llvm_func.append_basic_block("entry")
            self.builder = ir.IRBuilder(entry_bb)
            self.current_func = llvm_func

            self.symbol_table = SymbolTable(parent=prev_symbol_table)
            self.loop_stack = []

            for idx, (param_name, _) in enumerate(func_def_node.params):
                p_val = llvm_func.args[idx]
                p_type = arg_types[idx]

                if isinstance(p_type, tuple):
                    alloc_ptr = self.builder.alloca(get_llvm_type_safe(p_type), name=param_name)
                    loaded_val = self.builder.load(p_val)
                    self.builder.store(loaded_val, alloc_ptr)
                    self.symbol_table.set(param_name, alloc_ptr, p_type)
                else:
                    alloc_ptr = self.builder.alloca(get_llvm_type_safe(p_type), name=param_name)
                    self.builder.store(p_val, alloc_ptr)
                    self.symbol_table.set(param_name, alloc_ptr, p_type)

            for stmt in func_def_node.body:
                r = self.execute_statement(stmt)
                if r == "RETURN":
                    break

            if not self.builder.block.is_terminated:
                if isinstance(llvm_ret_type, ir.VoidType):
                    self.builder.ret_void()
                else:
                    self.builder.ret(ir.Constant(llvm_ret_type, None))

            self.builder = prev_builder
            self.current_func = prev_func
            self.symbol_table = prev_symbol_table
            self.loop_stack = prev_loop_stack

        compiled_info = func_data["compiled_versions"][version_key]
        llvm_func = compiled_info["llvm_func"]
        ret_type = compiled_info["ret_type"]

        call_res = self.builder.call(llvm_func, arg_vals)
        return call_res, ret_type

    def eval_expr(self, node):
        if isinstance(node, NumberNode):
            return ir.IntType(32)(node.value), "int"
        elif isinstance(node, FloatNode):
            return ir.DoubleType()(node.value), "float"
        elif isinstance(node, StringNode):
            return self.string_pool.get_global_string_ptr(self.builder, node.value), "str"
        elif isinstance(node, CharNode):
            return ir.IntType(32)(ord(node.value)), "char"
        elif isinstance(node, BoolNode):
            return ir.IntType(1)(1 if node.value else 0), "bool"
        elif isinstance(node, NoneNode):
            return ir.Constant(ir.IntType(8).as_pointer(), None), "none"
        elif isinstance(node, VarNode):
            info = self.symbol_table.get(node.name)
            if isinstance(info["type"], tuple):
                return info["ptr"], info["type"]
            return self.builder.load(info["ptr"], name=f"load_{node.name}"), info["type"]

        elif isinstance(node, (FuncCallNode, StructInitNode)):
            name = node.name if isinstance(node, FuncCallNode) else node.struct_name

            if self.symbol_table.contains_struct(name):
                struct_fields = self.symbol_table.get_struct(name)
                evaluated_args = [self.eval_expr(a) for a in node.args]

                field_names = []
                field_types_dict = {}
                llvm_types = []
                vals = []

                for i, (f_name, default_type, default_expr) in enumerate(struct_fields):
                    field_names.append(f_name)
                    if i < len(evaluated_args):
                        v_val, v_type = evaluated_args[i]
                    elif default_expr is not None:
                        v_val, v_type = self.eval_expr(default_expr)
                    else:
                        v_val, v_type = ir.IntType(32)(0), "int"

                    vals.append((v_val, v_type))
                    field_types_dict[f_name] = v_type
                    llvm_types.append(get_llvm_type_safe(v_type))

                struct_llvm_type = ir.LiteralStructType(llvm_types)
                struct_ptr = self.builder.alloca(struct_llvm_type, name=f"struct_{name}")

                for idx, (f_val, f_type) in enumerate(vals):
                    f_ptr = self.builder.gep(struct_ptr, [ir.IntType(32)(0), ir.IntType(32)(idx)])
                    if isinstance(f_type, tuple):
                        loaded_val = self.builder.load(f_val)
                        self.builder.store(loaded_val, f_ptr)
                    else:
                        self.builder.store(f_val, f_ptr)

                struct_type_info = ("struct", name, field_names, field_types_dict, struct_llvm_type)
                return struct_ptr, struct_type_info

            elif self.symbol_table.contains_function(name):
                evaluated_args = [self.eval_expr(a) for a in node.args]
                arg_vals = [a[0] for a in evaluated_args]
                arg_types = tuple(a[1] for a in evaluated_args)
                return self.compile_and_call_function(name, arg_vals, arg_types)

        elif isinstance(node, GetFieldNode):
            obj_ptr, obj_type = self.eval_expr(node.obj_expr)
            _, struct_name, field_names, field_types_dict, _ = obj_type
            field_idx = field_names.index(node.field_name)
            field_type = field_types_dict[node.field_name]

            f_ptr = self.builder.gep(obj_ptr, [ir.IntType(32)(0), ir.IntType(32)(field_idx)])
            if isinstance(field_type, tuple):
                return f_ptr, field_type
            loaded_val = self.builder.load(f_ptr, name=f"field_{node.field_name}")
            return loaded_val, field_type

        elif isinstance(node, IndexNode):
            if isinstance(node.var_name, str):
                info = self.symbol_table.get(node.var_name)
                container_ptr = info["ptr"]
                container_type = info["type"]
            else:
                container_ptr, container_type = self.eval_expr(node.var_name)

            idx_val, _ = self.eval_expr(node.index_expr)

            kind, elem_type = container_type[0], container_type[1]
            if kind == "array":
                elem_ptr = self.builder.gep(container_ptr, [ir.IntType(32)(0), idx_val])
            elif kind == "list":
                p_data = self.builder.gep(container_ptr, [ir.IntType(32)(0), ir.IntType(32)(0)])
                data_ptr = self.builder.load(p_data)
                elem_ptr = self.builder.gep(data_ptr, [idx_val])

            if isinstance(elem_type, tuple):
                return elem_ptr, elem_type
            return self.builder.load(elem_ptr), elem_type

        elif isinstance(node, UnaryOpNode):
            val, vtype = self.eval_expr(node.expr)
            if node.op == "!":
                res = self.builder.not_(val, name="not_tmp")
                return res, "bool"
            elif node.op == "-":
                if vtype == "int":
                    return self.builder.neg(val, name="neg_tmp"), "int"
                elif vtype == "float":
                    return self.builder.fneg(val, name="fneg_tmp"), "float"

        elif isinstance(node, BinaryOpNode):
            l_val, l_type = self.eval_expr(node.left)
            r_val, r_type = self.eval_expr(node.right)
            return self.apply_bin_op(l_val, l_type, r_val, r_type, node.op)

        elif isinstance(node, ConcatNode):
            parts = [self.eval_expr(p) for p in node.parts]
            fmt_str = ""
            args = []
            for val, vtype in parts:
                if vtype == "str": fmt_str += "%s"; args.append(val)
                elif vtype == "int": fmt_str += "%d"; args.append(val)
                elif vtype == "float": fmt_str += "%.6g"; args.append(val)
                elif vtype == "bool": fmt_str += "%s"; args.append(self.get_bool_str_ptr(val))
                elif vtype == "char": fmt_str += "%s"; args.append(self.get_char_str_ptr(val))
                elif vtype == "none": fmt_str += "%s"; args.append(self.string_pool.get_global_string_ptr(self.builder, "لاشيء"))

            fmt_ptr = self.string_pool.get_global_string_ptr(self.builder, fmt_str)
            self.str_counter += 1
            buf_type = ir.ArrayType(ir.IntType(8), 1024)
            buf_var = self.builder.alloca(buf_type, name=f"concat_buf_{self.str_counter}")
            buf_ptr = self.builder.gep(buf_var, [ir.IntType(32)(0), ir.IntType(32)(0)])
            self.builder.call(self.sprintf, [buf_ptr, fmt_ptr] + args)
            return buf_ptr, "str"

        elif isinstance(node, ArrayNode):
            elements = [self.eval_expr(e) for e in node.elements]
            base_type = elements[0][1]
            count = len(elements)
            elem_llvm_ty = get_llvm_type_safe(base_type)
            arr_llvm_ty = ir.ArrayType(elem_llvm_ty, count)
            arr_ptr = self.builder.alloca(arr_llvm_ty, name="static_arr")
            for idx, (e_val, e_type) in enumerate(elements):
                e_ptr = self.builder.gep(arr_ptr, [ir.IntType(32)(0), ir.IntType(32)(idx)])
                if isinstance(e_type, tuple):
                    loaded_val = self.builder.load(e_val)
                    self.builder.store(loaded_val, e_ptr)
                else:
                    self.builder.store(e_val, e_ptr)
            return arr_ptr, ("array", base_type, count)

        elif isinstance(node, ListNode):
            elements = [self.eval_expr(e) for e in node.elements]
            base_type = elements[0][1] if elements else "int"
            count = len(elements)
            cap = max(4, count)
            elem_llvm_ty = get_llvm_type_safe(base_type)
            elem_size = get_type_size(base_type)

            struct_ty = ir.LiteralStructType([elem_llvm_ty.as_pointer(), ir.IntType(32), ir.IntType(32)])
            list_ptr = self.builder.alloca(struct_ty, name="dynamic_list")
            raw_mem = self.builder.call(self.malloc_fn, [ir.IntType(64)(cap * elem_size)])
            typed_mem = self.builder.bitcast(raw_mem, elem_llvm_ty.as_pointer())

            for idx, (e_val, e_type) in enumerate(elements):
                e_ptr = self.builder.gep(typed_mem, [ir.IntType(32)(idx)])
                if isinstance(e_type, tuple):
                    loaded_val = self.builder.load(e_val)
                    self.builder.store(loaded_val, e_ptr)
                else:
                    self.builder.store(e_val, e_ptr)

            p_data = self.builder.gep(list_ptr, [ir.IntType(32)(0), ir.IntType(32)(0)])
            p_count = self.builder.gep(list_ptr, [ir.IntType(32)(0), ir.IntType(32)(1)])
            p_cap = self.builder.gep(list_ptr, [ir.IntType(32)(0), ir.IntType(32)(2)])

            self.builder.store(typed_mem, p_data)
            self.builder.store(ir.IntType(32)(count), p_count)
            self.builder.store(ir.IntType(32)(cap), p_cap)
            return list_ptr, ("list", base_type)

        elif isinstance(node, LengthNode):
            arg_val, arg_type = self.eval_expr(node.expr)
            if isinstance(arg_type, tuple):
                kind = arg_type[0]
                if kind == "array": return ir.IntType(32)(arg_type[2]), "int"
                elif kind == "list":
                    p_count = self.builder.gep(arg_val, [ir.IntType(32)(0), ir.IntType(32)(1)])
                    return self.builder.load(p_count, name="list_len"), "int"

    def emit_print_single_inline(self, val, vtype):
        if vtype == "int":
            self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, "%d"), val])
        elif vtype == "float":
            self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, "%.6g"), val])
        elif vtype == "bool":
            self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, "%s"), self.get_bool_str_ptr(val)])
        elif vtype == "char":
            self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, "%s"), self.get_char_str_ptr(val)])
        elif vtype == "str":
            self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, "%s"), val])
        elif vtype == "none":
            self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, "لاشيء")])
        elif isinstance(vtype, tuple):
            self.emit_print_value(val, vtype, newline=False)

    def emit_print_value(self, val, val_type, newline=True):
        nl = "\n" if newline else ""
        if val_type == "str":
            self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, f"%s{nl}"), val])
        elif val_type == "int":
            self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, f"%d{nl}"), val])
        elif val_type == "float":
            self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, f"%.6g{nl}"), val])
        elif val_type == "bool":
            self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, f"%s{nl}"), self.get_bool_str_ptr(val)])
        elif val_type == "char":
            self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, f"%s{nl}"), self.get_char_str_ptr(val)])
        elif val_type == "none":
            self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, f"لاشيء{nl}")])
        elif isinstance(val_type, tuple):
            if val_type[0] == "struct":
                _, struct_name, field_names, field_types_dict, _ = val_type
                prefix = f"{struct_name} {{ "
                self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, prefix)])

                for idx, f_name in enumerate(field_names):
                    f_type = field_types_dict[f_name]
                    f_label = f"{f_name}: "
                    self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, f_label)])

                    f_ptr = self.builder.gep(val, [ir.IntType(32)(0), ir.IntType(32)(idx)])
                    if isinstance(f_type, tuple):
                        self.emit_print_single_inline(f_ptr, f_type)
                    else:
                        f_val = self.builder.load(f_ptr)
                        self.emit_print_single_inline(f_val, f_type)

                    if idx < len(field_names) - 1:
                        self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, ", ")])

                suffix = f" }}{nl}"
                self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, suffix)])
                return

            kind, elem_type = val_type[0], val_type[1]
            self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, "[")])

            if kind == "array":
                count = val_type[2]
                for i in range(count):
                    elem_ptr = self.builder.gep(val, [ir.IntType(32)(0), ir.IntType(32)(i)])
                    if isinstance(elem_type, tuple):
                        self.emit_print_single_inline(elem_ptr, elem_type)
                    else:
                        elem_val = self.builder.load(elem_ptr)
                        self.emit_print_single_inline(elem_val, elem_type)
                    if i < count - 1:
                        self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, ", ")])

            elif kind == "list":
                p_data = self.builder.gep(val, [ir.IntType(32)(0), ir.IntType(32)(0)])
                p_count = self.builder.gep(val, [ir.IntType(32)(0), ir.IntType(32)(1)])
                data_ptr = self.builder.load(p_data)
                count_val = self.builder.load(p_count)

                loop_bb = self.current_func.append_basic_block("list_print_loop")
                after_bb = self.current_func.append_basic_block("list_print_after")

                i_var = self.builder.alloca(ir.IntType(32), name="p_idx")
                self.builder.store(ir.IntType(32)(0), i_var)
                self.builder.branch(loop_bb)

                self.builder.position_at_end(loop_bb)
                curr_i = self.builder.load(i_var)
                is_done = self.builder.icmp_unsigned(">=", curr_i, count_val)

                body_bb = self.current_func.append_basic_block("loop_body")
                self.builder.cbranch(is_done, after_bb, body_bb)

                self.builder.position_at_end(body_bb)
                elem_ptr = self.builder.gep(data_ptr, [curr_i])
                if isinstance(elem_type, tuple):
                    self.emit_print_single_inline(elem_ptr, elem_type)
                else:
                    elem_val = self.builder.load(elem_ptr)
                    self.emit_print_single_inline(elem_val, elem_type)

                is_last = self.builder.icmp_unsigned("==", self.builder.add(curr_i, ir.IntType(32)(1)), count_val)
                comma_bb = self.current_func.append_basic_block("print_comma")
                next_i_bb = self.current_func.append_basic_block("next_i")

                self.builder.cbranch(is_last, next_i_bb, comma_bb)
                self.builder.position_at_end(comma_bb)
                self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, ", ")])
                self.builder.branch(next_i_bb)

                self.builder.position_at_end(next_i_bb)
                self.builder.store(self.builder.add(curr_i, ir.IntType(32)(1)), i_var)
                self.builder.branch(loop_bb)

                self.builder.position_at_end(after_bb)

            suffix = f"]{nl}"
            self.builder.call(self.printf, [self.string_pool.get_global_string_ptr(self.builder, suffix)])

    def execute_statement(self, node):
        if isinstance(node, BreakNode):
            continue_bb, break_bb = self.loop_stack[-1]
            self.builder.branch(break_bb)
            return "BREAK"

        elif isinstance(node, ContinueNode):
            continue_bb, break_bb = self.loop_stack[-1]
            self.builder.branch(continue_bb)
            return "CONTINUE"

        elif isinstance(node, FuncDefNode):
            self.symbol_table.define_function(node.name, {
                "node": node,
                "compiled_versions": {}
            })

        elif isinstance(node, ReturnNode):
            if node.value_expr is not None:
                val, vtype = self.eval_expr(node.value_expr)
                self.builder.ret(val)
            else:
                self.builder.ret_void()
            return "RETURN"

        elif isinstance(node, (FuncCallNode, StructInitNode)):
            self.eval_expr(node)

        elif isinstance(node, StructDefNode):
            field_info = [(f_name, None, f_expr) for f_name, f_expr in node.fields]
            self.symbol_table.define_struct(node.struct_name, field_info)

        elif isinstance(node, SetFieldNode):
            obj_ptr, obj_type = self.eval_expr(node.obj_expr)
            _, struct_name, field_names, field_types_dict, _ = obj_type
            field_idx = field_names.index(node.field_name)
            val, val_type = self.eval_expr(node.value_expr)

            f_ptr = self.builder.gep(obj_ptr, [ir.IntType(32)(0), ir.IntType(32)(field_idx)])
            if isinstance(val_type, tuple):
                loaded_val = self.builder.load(val)
                self.builder.store(loaded_val, f_ptr)
            else:
                self.builder.store(val, f_ptr)
            field_types_dict[node.field_name] = val_type

        elif isinstance(node, PrintNode):
            val, vtype = self.eval_expr(node.expr)
            self.emit_print_value(val, vtype)

        elif isinstance(node, IfNode):
            cond_val, _ = self.eval_expr(node.condition)

            then_bb = self.current_func.append_basic_block("if_then")
            else_bb = self.current_func.append_basic_block("if_else") if node.else_body else None
            merge_bb = self.current_func.append_basic_block("if_after")

            if else_bb:
                self.builder.cbranch(cond_val, then_bb, else_bb)
            else:
                self.builder.cbranch(cond_val, then_bb, merge_bb)

            self.builder.position_at_end(then_bb)
            then_ret = False
            for stmt in node.body:
                r = self.execute_statement(stmt)
                if r in ("RETURN", "BREAK", "CONTINUE"):
                    if r == "RETURN":
                        then_ret = True
                    break
            if not self.builder.block.is_terminated:
                self.builder.branch(merge_bb)

            else_ret = False
            if else_bb:
                self.builder.position_at_end(else_bb)
                for stmt in node.else_body:
                    r = self.execute_statement(stmt)
                    if r in ("RETURN", "BREAK", "CONTINUE"):
                        if r == "RETURN":
                            else_ret = True
                        break
                if not self.builder.block.is_terminated:
                    self.builder.branch(merge_bb)

            self.builder.position_at_end(merge_bb)
            if then_ret and (else_ret or not node.else_body):
                return "RETURN"

        elif isinstance(node, SwitchNode):
            target_val, target_type = self.eval_expr(node.expr)

            end_bb = self.current_func.append_basic_block("switch_end")

            case_bodies = []
            test_bbs = []
            default_body_bb = None

            for idx, case in enumerate(node.cases):
                body_bb = self.current_func.append_basic_block(f"switch_body_{idx}")
                case_bodies.append(body_bb)
                if case.is_default:
                    default_body_bb = body_bb
                    test_bbs.append(None)
                else:
                    test_bb = self.current_func.append_basic_block(f"switch_test_{idx}")
                    test_bbs.append(test_bb)

            if default_body_bb is None:
                default_body_bb = end_bb

            first_test = next((tb for tb in test_bbs if tb is not None), default_body_bb)
            self.builder.branch(first_test)

            non_default_indices = [i for i, c in enumerate(node.cases) if not c.is_default]

            for k, idx in enumerate(non_default_indices):
                case = node.cases[idx]
                curr_test_bb = test_bbs[idx]
                body_bb = case_bodies[idx]

                if k + 1 < len(non_default_indices):
                    next_failure_bb = test_bbs[non_default_indices[k + 1]]
                else:
                    next_failure_bb = default_body_bb

                self.builder.position_at_end(curr_test_bb)

                for p_idx, pattern in enumerate(case.patterns):
                    pat_val, pat_type = self.eval_expr(pattern)
                    match_cond, _ = self.apply_bin_op(target_val, target_type, pat_val, pat_type, "==")

                    if p_idx == len(case.patterns) - 1:
                        self.builder.cbranch(match_cond, body_bb, next_failure_bb)
                    else:
                        next_pat_bb = self.current_func.append_basic_block(f"switch_test_{idx}_pat_{p_idx+1}")
                        self.builder.cbranch(match_cond, body_bb, next_pat_bb)
                        self.builder.position_at_end(next_pat_bb)

            for idx, case in enumerate(node.cases):
                body_bb = case_bodies[idx]
                self.builder.position_at_end(body_bb)

                for stmt in case.body:
                    r = self.execute_statement(stmt)
                    if r in ("RETURN", "BREAK", "CONTINUE"):
                        break

                if not self.builder.block.is_terminated:
                    self.builder.branch(end_bb)

            self.builder.position_at_end(end_bb)

        elif isinstance(node, ConstAssignNode):
            val, val_type = self.eval_expr(node.value_expr)
            if self.symbol_table.contains(node.var_name):
                info = self.symbol_table.get(node.var_name)
                if info.get("is_const", False):
                    raise SyntaxError(f"لا يمكن إعادة تعريف الثابت '{node.var_name}'!")
                else:
                    raise SyntaxError(f"المتغير '{node.var_name}' معرف بالفعل ولا يمكن إعادة تعريفه كـ ثابت!")

            llvm_ty = get_llvm_type_safe(val_type)
            alloc_ptr = self.builder.alloca(llvm_ty, name=node.var_name)
            if isinstance(val_type, tuple):
                loaded_val = self.builder.load(val)
                self.builder.store(loaded_val, alloc_ptr)
            else:
                self.builder.store(val, alloc_ptr)
            self.symbol_table.set(node.var_name, alloc_ptr, val_type, is_const=True)

        elif isinstance(node, AssignNode):
            val, val_type = self.eval_expr(node.value_expr)

            if self.symbol_table.contains(node.var_name):
                info = self.symbol_table.get(node.var_name)
                if info.get("is_const", False):
                    raise SyntaxError(f"خطأ: لا يمكن تعديل قيمة الثابت '{node.var_name}'!")
                if info["type"] == "none" and val_type != "none":
                    info["type"] = val_type
                if isinstance(val_type, tuple):
                    loaded_val = self.builder.load(val)
                    self.builder.store(loaded_val, info["ptr"])
                else:
                    self.builder.store(val, info["ptr"])
            else:
                llvm_ty = get_llvm_type_safe(val_type)
                alloc_ptr = self.builder.alloca(llvm_ty, name=node.var_name)
                if isinstance(val_type, tuple):
                    loaded_val = self.builder.load(val)
                    self.builder.store(loaded_val, alloc_ptr)
                else:
                    self.builder.store(val, alloc_ptr)
                self.symbol_table.set(node.var_name, alloc_ptr, val_type)

        elif isinstance(node, IndexAssignNode):
            if isinstance(node.var_name, str):
                info = self.symbol_table.get(node.var_name)
                container_ptr = info["ptr"]
                container_type = info["type"]
            else:
                container_ptr, container_type = self.eval_expr(node.var_name)

            idx_val, _ = self.eval_expr(node.index_expr)
            val, val_type = self.eval_expr(node.value_expr)

            kind, elem_type = container_type[0], container_type[1]
            if kind == "array":
                elem_ptr = self.builder.gep(container_ptr, [ir.IntType(32)(0), idx_val])
            elif kind == "list":
                p_data_ptr = self.builder.gep(container_ptr, [ir.IntType(32)(0), ir.IntType(32)(0)])
                data_ptr = self.builder.load(p_data_ptr)
                elem_ptr = self.builder.gep(data_ptr, [idx_val])

            if isinstance(val_type, tuple):
                loaded_val = self.builder.load(val)
                self.builder.store(loaded_val, elem_ptr)
            else:
                self.builder.store(val, elem_ptr)

        elif isinstance(node, ListAppendNode):
            info = self.symbol_table.get(node.list_name)
            elem_type = info["type"][1]
            v_val, v_type = self.eval_expr(node.value_expr)

            list_struct_ptr = info["ptr"]
            p_data = self.builder.gep(list_struct_ptr, [ir.IntType(32)(0), ir.IntType(32)(0)])
            p_count = self.builder.gep(list_struct_ptr, [ir.IntType(32)(0), ir.IntType(32)(1)])
            p_cap = self.builder.gep(list_struct_ptr, [ir.IntType(32)(0), ir.IntType(32)(2)])

            data_ptr = self.builder.load(p_data)
            count_val = self.builder.load(p_count)
            cap_val = self.builder.load(p_cap)

            is_full = self.builder.icmp_unsigned(">=", count_val, cap_val)
            realloc_bb = self.current_func.append_basic_block("realloc_block")
            append_bb = self.current_func.append_basic_block("append_block")

            self.builder.cbranch(is_full, realloc_bb, append_bb)

            self.builder.position_at_end(realloc_bb)
            new_cap = self.builder.mul(cap_val, ir.IntType(32)(2))
            elem_size = get_type_size(elem_type)
            mem_bytes = self.builder.zext(self.builder.mul(new_cap, ir.IntType(32)(elem_size)), ir.IntType(64))

            raw_data = self.builder.bitcast(data_ptr, ir.IntType(8).as_pointer())
            new_raw_mem = self.builder.call(self.realloc_fn, [raw_data, mem_bytes])
            typed_new_mem = self.builder.bitcast(new_raw_mem, get_llvm_type_safe(elem_type).as_pointer())

            self.builder.store(typed_new_mem, p_data)
            self.builder.store(new_cap, p_cap)
            self.builder.branch(append_bb)

            self.builder.position_at_end(append_bb)
            curr_data_ptr = self.builder.load(p_data)
            curr_count = self.builder.load(p_count)

            target_elem_ptr = self.builder.gep(curr_data_ptr, [curr_count])
            if isinstance(v_type, tuple):
                loaded_v_val = self.builder.load(v_val)
                self.builder.store(loaded_v_val, target_elem_ptr)
            else:
                self.builder.store(v_val, target_elem_ptr)

            updated_count = self.builder.add(curr_count, ir.IntType(32)(1))
            self.builder.store(updated_count, p_count)

        elif isinstance(node, WhileNode):
            loop_cond_bb = self.current_func.append_basic_block("while_cond")
            loop_body_bb = self.current_func.append_basic_block("while_body")
            loop_after_bb = self.current_func.append_basic_block("while_after")

            self.builder.branch(loop_cond_bb)

            self.builder.position_at_end(loop_cond_bb)
            cond_val, _ = self.eval_expr(node.condition)
            self.builder.cbranch(cond_val, loop_body_bb, loop_after_bb)

            self.builder.position_at_end(loop_body_bb)
            self.loop_stack.append((loop_cond_bb, loop_after_bb))

            for stmt in node.body:
                r = self.execute_statement(stmt)
                if r in ("RETURN", "BREAK", "CONTINUE"):
                    break

            self.loop_stack.pop()

            if not self.builder.block.is_terminated:
                self.builder.branch(loop_cond_bb)

            self.builder.position_at_end(loop_after_bb)

        elif isinstance(node, ForInNode):
            iter_val, iter_type = self.eval_expr(node.iterable_expr)
            kind, elem_type = iter_type[0], iter_type[1]
            elem_llvm_ty = get_llvm_type_safe(elem_type)

            if kind == "array":
                count_val = ir.Constant(ir.IntType(32), iter_type[2])
                data_ptr = iter_val
            else:
                p_data = self.builder.gep(iter_val, [ir.IntType(32)(0), ir.IntType(32)(0)])
                p_count = self.builder.gep(iter_val, [ir.IntType(32)(0), ir.IntType(32)(1)])
                data_ptr = self.builder.load(p_data)
                count_val = self.builder.load(p_count)

            idx_var = self.builder.alloca(ir.IntType(32), name="for_idx")
            self.builder.store(ir.IntType(32)(0), idx_var)

            item_alloc = self.builder.alloca(elem_llvm_ty, name=node.item_name)
            self.symbol_table.set(node.item_name, item_alloc, elem_type)

            loop_cond_bb = self.current_func.append_basic_block("for_cond")
            loop_body_bb = self.current_func.append_basic_block("for_body")
            loop_step_bb = self.current_func.append_basic_block("for_step")
            loop_after_bb = self.current_func.append_basic_block("for_after")

            self.builder.branch(loop_cond_bb)

            self.builder.position_at_end(loop_cond_bb)
            curr_idx = self.builder.load(idx_var)
            cond = self.builder.icmp_unsigned("<", curr_idx, count_val)
            self.builder.cbranch(cond, loop_body_bb, loop_after_bb)

            self.builder.position_at_end(loop_body_bb)
            curr_idx = self.builder.load(idx_var)

            if kind == "array":
                elem_ptr = self.builder.gep(data_ptr, [ir.IntType(32)(0), curr_idx])
            else:
                elem_ptr = self.builder.gep(data_ptr, [curr_idx])

            curr_elem_val = self.builder.load(elem_ptr)
            self.builder.store(curr_elem_val, item_alloc)

            self.loop_stack.append((loop_step_bb, loop_after_bb))

            for stmt in node.body:
                r = self.execute_statement(stmt)
                if r in ("RETURN", "BREAK", "CONTINUE"):
                    break

            self.loop_stack.pop()

            if not self.builder.block.is_terminated:
                self.builder.branch(loop_step_bb)

            self.builder.position_at_end(loop_step_bb)
            curr_idx_step = self.builder.load(idx_var)
            next_idx = self.builder.add(curr_idx_step, ir.IntType(32)(1))
            self.builder.store(next_idx, idx_var)
            self.builder.branch(loop_cond_bb)

            self.builder.position_at_end(loop_after_bb)

    def compile_and_run(self, ast_nodes):
        for node in ast_nodes:
            self.execute_statement(node)

        if not self.builder.block.is_terminated:
            self.builder.ret(ir.IntType(32)(0))

        binding.initialize_native_target()
        binding.initialize_native_asmprinter()

        target = binding.Target.from_default_triple()
        target_machine = target.create_target_machine()
        backing_mod = binding.parse_assembly(str(self.module))
        backing_mod.verify()

        engine = binding.create_mcjit_compiler(backing_mod, target_machine)
        engine.finalize_object()
        engine.run_static_constructors()

        func_ptr = engine.get_function_address("main")
        cfunc = ctypes.CFUNCTYPE(ctypes.c_int32)(func_ptr)
        return cfunc()