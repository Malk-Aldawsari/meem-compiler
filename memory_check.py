# my_compiler/memory_check.py
"""
تحليلة الهروب الواحدة وتحذيرات الذاكرة (0.13.0، docs/design-memory-visibility.md الأقسام 4 و5.1 و8.1، بقرارات المالك
2026-11-07). تعمل على الشجرة المنوَّعة بعد التحليل الدلالي، ولا تغيّر معنى البرنامج.

1. **ملخص لكل دالة** (summaries): هل ترجع حجزاً جديداً دائماً (returns_fresh)، وأي معاملاتها قد تحتفظ بها (retains):
   تُرجعها، أو تخزّنها في حاوية أو حقل أو عام، أو تمررها إلى ما يحتفظ (دالة كذلك، أو خارجي، أو مؤشر دالة). المولّد يستعمله
   في تحرير المؤقتات (codegen.temp_kind): ناتج دالة ترجع جديداً، ووسيط دالة لا تحتفظ بمعاملها.
2. **E0472 التسريب المؤكد** (الدرجة 1): حجز ضمني يُسند إلى محلي في دالة، والمحلي لا يهرب، ولا يُذكر في أي حرر.
3. **E0471 ما لا يُثبت تحريره**: محلي يُحرَّر في بعض المسارات (حرر داخل فرع، أو بعد خروج مبكر)، أو يُعاد إسناده في حلقة ولا
   يُحرَّر السابق (المستوى الأعلى، أو حرر بعد الحلقة)، أو قائمة من تقسيم يحررها حرر وتبقى أجزاؤها.

الهروب (القسم 4): يُرجَع، أو يُسند إلى اسم آخر أو عام، أو يُخزَّن في حاوية أو حقل أو هيكل، أو يُمرَّر إلى دالة قد تحتفظ
بمعاملها أو إلى خارجي (قرار المالك 6: تسليم دائم) أو مؤشر دالة، أو يُصنع منه عرض (جزء، قص_الفراغات، نص(نص)...). وكل
ما لا يُعرف حكمه هروب: التحليلة تسكت حين تشك.
"""
from .ast_nodes import (
    ASTNode, TypeExpr, VarNode, StringNode, BinaryOpNode, ListNode, DictNode, FuncCallNode, AssignNode, ReturnNode,
    IndexAssignNode, AugAssignNode, SetFieldNode, StructInitNode, GetFieldNode, IndexNode, ForInNode, WhileNode, IfNode,
    SwitchNode, CaseNode, DeferNode, FuncDefNode, BreakNode, ContinueNode, TryNode, GlobalDeclNode, BoolNode, NoneNode,
    UnaryOpNode, CallExprNode, CatchNode, UnsafeBlockNode,
)
from .builtin_funcs import BUILTINS
from . import memory_policy, message_ids

# مدمجات تبني نصاً أو حاوية جديدة من الافتراضي (نص لغير النص؛ نسخ للقائمة والقاموس والنص)
FRESH_BUILDERS = frozenset({"str", "substr", "replace", "upper", "lower", "join", "concat", "split", "keys",
                            "values", "copy"})
# مدمجات تقرأ وسيطها أو تنسخه، فلا يهرب إليها (الحاوية الأولى في اضف وادرج واحذف تُعدَّل في مكانها ولا تهرب)
READERS = frozenset({"print", "len", "contains", "find", "starts_with", "ends_with", "parse", "has", "substr", "replace",
                     "upper", "lower", "split", "join", "concat", "copy", "keys", "values", "list_of", "sort",
                     "reverse", "error_name", "message", "cause", "errno"})
CONTAINER_FIRST = frozenset({"append", "insert", "remove", "sort_by"})
HEAP_KINDS = ("list", "dict")
NOUNS = {"str": "the str", "list": "the list", "dict": "the map"}


def heap_kind(t):
    if t == "str":
        return "str"
    if isinstance(t, tuple) and t and t[0] in HEAP_KINDS:
        return t[0]
    return None


def kids(node):
    for key, value in vars(node).items():
        if key.startswith("sem_") or key in ("instances", "return_types", "expected_type", "return_type", "params"):
            continue
        for item in (value if isinstance(value, (list, tuple)) else [value]):
            if isinstance(item, ASTNode) and not isinstance(item, TypeExpr):
                yield item


BLOCK_ATTRS = {ForInNode: ("body",), WhileNode: ("body",), IfNode: ("body", "else_body"), SwitchNode: ("cases",),
               UnsafeBlockNode: ("body",)}


def inner(node):
    """أبناء العقدة بلا كتل الجمل التي يزورها walk_blocks بمسارها (جسم الحلقة والفرع وحالات)."""
    skip = BLOCK_ATTRS.get(type(node), ())
    for key, value in vars(node).items():
        if key in skip or key.startswith("sem_") or key in ("instances", "return_types", "expected_type", "return_type",
                                                             "params"):
            continue
        for item in (value if isinstance(value, (list, tuple)) else [value]):
            if isinstance(item, ASTNode) and not isinstance(item, TypeExpr):
                yield item


def concat_parts(node):
    parts, stack = [], [node]
    while stack:
        e = stack.pop()
        if isinstance(e, BinaryOpNode) and e.op == "+" and getattr(e, "sem_type", None) == "str":
            stack += [e.left, e.right]
        else:
            parts.append(e)
    return parts


class Summary:
    def __init__(self, info):
        self.info = info
        self.node = info["node"]
        self.returns_fresh = False
        params = getattr(self.node, "params", None) or []
        self.params = [p[0] for p in params]
        self.retains = [False] * len(self.params)
        self.extern = bool(info.get("extern"))
        if self.extern:
            self.retains = [True] * len(self.params)        # خارجي: تسليم دائم (قرار المالك 6)

    def body(self):
        inst = list(getattr(self.node, "instances", {}).values())
        return inst[0] if inst and isinstance(inst[0], list) else None


class MemoryCheck:
    def __init__(self, analyzer):
        self.an = analyzer
        self.summaries = {}         # اسم الدالة (الداخلي) -> Summary
        self.blocks = {}            # هوية قائمة الجمل -> القائمة (walk_blocks)

    # ------------------------------------------------------------------ ما يحجز
    def fresh_kind(self, expr):
        """نوع الحجز الجديد ("str"/"list"/"dict") إن كان التعبير حجزاً ضمنياً من الافتراضي، وإلا None."""
        t = getattr(expr, "sem_type", None)
        kind = heap_kind(t)
        if kind is None:
            return None
        if isinstance(expr, BinaryOpNode):
            if expr.op != "+" or kind != "str" or all(isinstance(p, StringNode) for p in concat_parts(expr)):
                return None
            return "str"
        if isinstance(expr, (ListNode, DictNode)):
            return kind
        if isinstance(expr, FuncCallNode) and not getattr(expr, "sem_allocator_last", False):
            if expr.name in self.summaries:
                return kind if self.summaries[expr.name].returns_fresh else None
            if expr.name in FRESH_BUILDERS and BUILTINS.get(expr.name) is not None:
                if expr.name == "str" and expr.args and getattr(expr.args[0], "sem_type", None) == "str":
                    return None
                return kind
        return None

    # ------------------------------------------------------------------ الهروب
    def escapes_through(self, var, parent, slot):
        """هل ظهور المتغير var هنا يجعله يهرب؟ (القسم 4). ما لا يُعرف: نعم."""
        if parent is None:
            return False                    # جملة وحدها: قيمة لا تُستعمل
        if isinstance(parent, ReturnNode):
            return True
        if isinstance(parent, AssignNode):
            return slot is parent.value_expr and parent.var_name != var
        if isinstance(parent, AugAssignNode):
            return False                    # += ينسخ في مخزن الأيسر
        if isinstance(parent, FuncCallNode):
            name = parent.name
            if name == "free":
                return False
            index = next((i for i, a in enumerate(parent.args) if a is slot), None)
            if name in self.summaries:
                s = self.summaries[name]
                return index is None or index >= len(s.retains) or s.retains[index]
            if BUILTINS.get(name) is None:
                return True                 # مؤشر دالة أو اسم لا يُعرف
            if name in CONTAINER_FIRST:
                return index != 0           # الحاوية تُعدَّل في مكانها؛ ما يُضاف إليها يهرب
            return name not in READERS
        if isinstance(parent, IndexAssignNode):
            return slot is parent.value_expr
        if isinstance(parent, SetFieldNode):
            return slot is parent.value_expr
        if isinstance(parent, (StructInitNode, ListNode, DictNode, CallExprNode)):
            return True
        if isinstance(parent, (BinaryOpNode, UnaryOpNode, GetFieldNode, IndexNode, ForInNode, WhileNode, IfNode,
                               SwitchNode, DeferNode, CaseNode)):
            return False
        return True

    def uses(self, body, var):
        """(يهرب؟، مواضع حرر(var)) في جسم، بلا الدوال المعرَّفة داخله."""
        escaped, frees = [False], []

        def walk(node, parent, path):
            if isinstance(node, FuncDefNode):
                return
            if isinstance(node, VarNode) and node.name == var:
                if self.escapes_through(var, parent, node):
                    escaped[0] = True
            if (isinstance(node, FuncCallNode) and node.name == "free" and node.args
                    and isinstance(node.args[0], VarNode) and node.args[0].name == var):
                frees.append(path)
            for child in inner(node):
                walk(child, node, path)
        self.walk_blocks(body, walk)
        return escaped[0], frees

    def walk_blocks(self, body, visit, path=()):
        """يزور كل عقدة ومعها مسار الكتلة: سلسلة (هوية القائمة، الموضع، النوع) حيث النوع loop/cond/defer/plain."""
        self.blocks[id(body)] = body
        for index, statement in enumerate(body):
            here = path + ((id(body), index, "plain"),)
            if isinstance(statement, DeferNode):
                # خاتمه_عند_خطأ تُنفَّذ على مسار الخطأ وحده: ليست تحريراً على كل مسار
                here = path + ((id(body), index, "defer_err" if statement.on_error else "defer"),)
            visit(statement, None, here)
            for kind, block in self.child_blocks(statement):
                self.walk_blocks(block, visit, here + ((id(block), -1, kind),))

    @staticmethod
    def child_blocks(statement):
        if isinstance(statement, (ForInNode, WhileNode)):
            return [("loop", statement.body)]
        if isinstance(statement, IfNode):
            blocks = [("cond", statement.body)]
            if statement.else_body:
                blocks.append(("cond", statement.else_body if isinstance(statement.else_body, list)
                               else [statement.else_body]))
            return blocks
        if isinstance(statement, SwitchNode):
            return [("cond", case.body) for case in statement.cases]
        if isinstance(statement, UnsafeBlockNode):
            return [("plain", statement.body)]
        return []

    # ------------------------------------------------------------------ الملخصات
    def build_summaries(self):
        infos = [i for i in self.an.function_infos if i.get("extern") or i["instances"]]
        for info in infos:
            self.summaries[info["node"].name] = Summary(info)
        for _ in range(4):                  # نقطة ثابتة: يرجع جديداً (من خطأ إلى صواب)، ويحتفظ (من خطأ إلى صواب)
            changed = False
            for s in self.summaries.values():
                body = s.body()
                if s.extern or body is None:
                    continue
                for i, p in enumerate(s.params):
                    if not s.retains[i]:
                        escaped, _ = self.uses(body, p)
                        if escaped:
                            s.retains[i] = changed = True
                fresh = self.returns_fresh(body, s)
                if fresh and not s.returns_fresh:
                    s.returns_fresh = changed = True
            if not changed:
                break

    def returns_fresh(self, body, summary):
        rets, assigns = [], {}

        def walk(node, parent, path):
            if isinstance(node, FuncDefNode):
                return
            if isinstance(node, ReturnNode) and node.value_expr is not None:
                rets.append(node.value_expr)
            if isinstance(node, AssignNode):
                assigns.setdefault(node.var_name, []).append(node.value_expr)
            for child in inner(node):
                walk(child, node, path)
        self.walk_blocks(body, walk)
        if not rets:
            return False
        for e in rets:
            if self.fresh_kind(e) is not None:
                continue
            if (isinstance(e, VarNode) and e.name not in summary.params and e.name in assigns
                    and all(self.fresh_kind(v) is not None for v in assigns[e.name])):
                escaped = self.escapes_other_than_return(body, e.name)
                if not escaped:
                    continue
            return False
        return True

    def escapes_other_than_return(self, body, var):
        escaped = [False]

        def walk(node, parent, path):
            if isinstance(node, FuncDefNode):
                return
            if isinstance(node, VarNode) and node.name == var and not isinstance(parent, ReturnNode):
                if self.escapes_through(var, parent, node):
                    escaped[0] = True
            for child in inner(node):
                walk(child, node, path)
        self.walk_blocks(body, walk)
        return escaped[0]

    # ------------------------------------------------------------------ التحذيرات
    def run(self, program, nodes):
        self.build_summaries()
        self.annotate()
        for s in self.summaries.values():
            body = s.body()
            module = s.info.get("module")
            if s.extern or body is None or self.is_std(module):
                continue
            self.an.enter_module(module)
            self.check_body(body, s.node.name, s.params, in_function=True)
        modules = program.modules if program is not None else [None]
        for module in modules:
            if module is not None and module.is_std:
                continue
            self.an.enter_module(module.key if module is not None else None)
            top = module.nodes if module is not None else nodes
            self.check_body(top, None, [], in_function=False)

    def is_std(self, module_key):
        context = self.an.contexts.get(module_key) if module_key is not None else None
        return context is not None and context["module"].is_std

    def annotate(self):
        """للمولّد: كل نداء دالة ترجع حجزاً جديداً، والوسائط التي لا تحتفظ بها دالتها (تحرير المؤقتات، القسم 5.2)."""
        def walk(node):
            if isinstance(node, FuncCallNode) and node.name in self.summaries:
                s = self.summaries[node.name]
                if s.returns_fresh:
                    node.sem_returns_fresh = True
                node.sem_temp_args = tuple(i for i, kept in enumerate(s.retains) if not kept and i < len(node.args))
            for child in kids(node):
                walk(child)
        for s in self.summaries.values():
            body = s.body()
            for inst in getattr(s.node, "instances", {}).values():
                if isinstance(inst, list):
                    for statement in inst:
                        walk(statement)
        for context in self.an.contexts.values():
            for statement in context["module"].nodes:
                walk(statement)
        if not self.an.contexts:
            for statement in getattr(self.an, "_plain_nodes", []):
                walk(statement)

    def check_body(self, body, fname, params, in_function):
        """التحذيران E0471 وE0472 لكل محلي يُسند إليه حجز ضمني في جسم دالة (أو حلقة في المستوى الأعلى)."""
        assigned = {}               # المتغير -> [(العقدة، المسار، نوع الحجز)]
        other = set()               # متغيرات أُسند إليها ما ليس حجزاً جديداً
        declared_global = set()
        dead = set()

        def visit(node, parent, path):
            if isinstance(node, FuncDefNode):
                return
            if isinstance(node, GlobalDeclNode):
                declared_global.update(n[0] if isinstance(n, (list, tuple)) else n for n in node.names)
            if isinstance(node, IfNode) and isinstance(node.condition, BoolNode) and not node.condition.value:
                dead.add(id(node.body))
            if isinstance(node, AssignNode):
                kind = self.fresh_kind(node.value_expr)
                self_append = (kind == "str" and isinstance(node.value_expr, BinaryOpNode) and any(
                    isinstance(p, VarNode) and p.name == node.var_name for p in concat_parts(node.value_expr)))
                if kind is not None and not self_append:
                    assigned.setdefault(node.var_name, []).append((node, path, kind))
                elif not isinstance(node.value_expr, NoneNode) and not self_append:
                    other.add(node.var_name)
            for child in inner(node):
                if not isinstance(child, FuncDefNode):
                    visit(child, node, path)
        self.walk_blocks(body, visit)
        global_reads = self.global_reads() if not in_function else set()
        for var, sites in assigned.items():
            if var in other or var in params or var in declared_global or var in global_reads:
                continue
            if any(seg[0] in dead for _n, path, _k in sites for seg in path):
                continue
            escaped, frees = self.uses(body, var)
            if escaped:
                continue
            node, path, kind = sites[0]
            in_loop = any(seg[2] == "loop" for seg in path)
            if not in_function and not in_loop:
                continue                    # المستوى الأعلى خارج الحلقات: يبقى مرئياً حتى الخروج، ليس تسريباً
            noun = NOUNS[kind]
            if not frees:
                if in_function:
                    where, rest = self.confirmed_parts(fname, in_loop)
                    self.warn(f"{noun} '{var}' is allocated on every {where} and never freed: {rest}", node,
                              self.confirmed_hint(var, in_loop), len(var))
                else:
                    reason = "it is allocated on every round, and the previous one is lost on the next round without being freed"
                    self.warn(f"no evidence that the {noun} '{var}' is freed: {reason}", node,
                              f"write after it  closure free({var}), so it is returned at the end of every round, or make it once before the loop.",
                              len(var))
                continue
            problem = self.free_problem(body, path, frees, in_loop)
            if problem:
                self.warn(f"no evidence that the {noun} '{var}' is freed: " + problem, node,
                          f"right after the allocation write  closure free({var}), so it is freed on every exit from the block.", len(var))
                continue
            if isinstance(node.value_expr, FuncCallNode) and node.value_expr.name == "split" \
                    and not self.parts_freed(body, var):
                self.warn(f"'free({var})' returns the list alone: the parts from 'split' inside it are left with no owner", node,
                          f"build it in an arena:  a = arena(default)  and  split(..., a)  and  closure reset(a); "
                          f"and copy what you need after it:  copy({var}[0])", len(var))

    @staticmethod
    def confirmed_parts(fname, in_loop):
        """E0472: «في كل نداء لـ'ف' … يبقى حتى خروج البرنامج»، أو في حلقة: «في كل دورة في 'ف' … يبقى كله …»."""
        if in_loop:
            return f"a cycle in '{fname}'", "all of it stays until the program exits"
        return f"a call to '{fname}'", "it stays until the program exits"

    @staticmethod
    def confirmed_hint(var, in_loop):
        if in_loop:
            return f"write after it  closure free({var}), so it is returned at the end of every round, or free the previous one before the assignment."
        return f"write after it  closure free({var}), so it is returned when the function is left, or return {var}  if you want the caller to own it."

    def free_problem(self, body, path, frees, in_loop):
        """None إن ثبت التحرير على كل مسار، وإلا وصف المسار الذي يضيع فيه (القسم 8.5)."""
        block_path, index = path[:-1], path[-1][1]
        for free in frees:
            if free[-1][2] == "defer":
                # خاتمه حرر(س) في كتلة الحجز أو كتلة تحويها، بلا حلقة بينهما: تُنفَّذ على كل خروج
                container = free[:-1]
                if path[:len(container)] == container and not any(seg[2] == "loop" for seg in path[len(container):]):
                    return None
                continue
            if free[:-1] == block_path and free[-1][1] > index:
                between = self.exits_between(path[-1][0], index, free[-1][1])
                if between:
                    return "it is not freed if the block is left before the free line (" + between + ")"
                return None
        outer = [f for f in frees if len(f) - 1 < len(block_path) and block_path[:len(f) - 1] == f[:-1]]
        if outer and in_loop and any(seg[2] == "loop" for seg in path[len(outer[0]) - 1:]):
            return "it is allocated on every round and freed after the loop, so every earlier value is lost on the next round"
        return "it is freed on some paths and not on others"

    def exits_between(self, block_id, start, end):
        """خروج مبكر (ارجع، جرّب) بين الحجز وحرر في الكتلة نفسها: مسار لا يصل إلى حرر."""
        block = self.blocks.get(block_id)
        if block is None:
            return None
        found = []

        def walk(node):
            if isinstance(node, FuncDefNode):
                return
            if isinstance(node, ReturnNode):
                found.append("return")
            elif isinstance(node, TryNode):
                found.append("try")
            for child in kids(node):
                walk(child)
        for statement in block[start + 1:end]:
            walk(statement)
        return ", ".join(dict.fromkeys(found)) or None

    def parts_freed(self, body, var):
        """هل تُحرَّر أجزاء القائمة (لكل ج في var: حرر(ج))؟"""
        freed = [False]

        def walk(node, parent, path):
            if isinstance(node, ForInNode) and isinstance(node.iterable_expr, VarNode) and node.iterable_expr.name == var:
                escaped, frees = self.uses(node.body, node.item_name)
                if frees:
                    freed[0] = True
            for child in inner(node):
                if not isinstance(child, FuncDefNode):
                    walk(child, node, path)
        self.walk_blocks(body, walk)
        return freed[0]

    def global_reads(self):
        """متغيرات المستوى الأعلى التي تقرؤها دالة أو تكتبها (تهرب إلى نطاق البرنامج: لا يُحذَّر منها في حلقاته)."""
        names = set()
        for s in self.summaries.values():
            body = s.body()
            if body is None:
                continue
            local = set(s.params)

            def collect(node):
                if isinstance(node, AssignNode):
                    local.add(node.var_name)
                if isinstance(node, ForInNode):
                    local.add(node.item_name)
                for child in kids(node):
                    if not isinstance(child, FuncDefNode):
                        collect(child)

            def scan(node):
                if isinstance(node, VarNode) and node.name not in local:
                    names.add(node.name)
                for attr in ("var_name",):
                    value = getattr(node, attr, None)
                    if isinstance(value, str) and isinstance(node, (IndexNode, IndexAssignNode)) and value not in local:
                        names.add(value)
                if isinstance(node, GlobalDeclNode):
                    names.update(n[0] if isinstance(n, (list, tuple)) else n for n in node.names)
                for child in kids(node):
                    if not isinstance(child, FuncDefNode):
                        scan(child)
            for statement in body:
                collect(statement)
            for statement in body:
                scan(statement)
        return names

    def warn(self, message, node, hint, length):
        """تحذير الذاكرة، أو خطأ إن جعلت memory_policy شدّة درجته خطأ (المعرّف من نص الرسالة)."""
        message_id = message_ids.message_id("warning", message, fallback=("semantic",))
        # --strict-memory (0.17.0): «لا دليل على التحرير» خطأ. افتراضي للمكتبة القياسية وحدها
        in_std = self.an.module is not None and getattr(self.an.module, "is_std", False)
        if (self.an.strict_memory or in_std) and memory_policy.strict_memory_promotes(message_id):
            self.an.report(message, node, hint=hint, length=length)
            return
        if memory_policy.severity(message_id) == "error":
            self.an.report(message, node, hint=hint, length=length)
            return
        # warn يرجع False إن أسقطته سياسة التحذيرات (غير مثبت، بلا --warn-unproven)
        if self.an.warn(message, node, hint=hint, length=length) \
                and not memory_policy.strict_promotes(message_id):
            self.an.warnings[-1].advisory = True
