# نموذج أولي (تجربة لا مجمّع): يصنّف مواضع الحجز الضمني في برنامج ميم بطبقات design-memory-visibility.
# يقرأ الشجرة بعد التحليل الدلالي (الأنواع في sem_type) ولا يغيّر شيئاً في المجمّع.
#   python -I proto.py program.me [--json]
import sys, os, json
sys.path.insert(0, os.environ.get("MEEM_LANG_ROOT") or os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "..")))
from my_compiler.modules import load_program
from my_compiler.semantic_analyzer import SemanticAnalyzer
from my_compiler.ast_nodes import *          # noqa

HEAP = ("list", "dict", "ptr", "slice")
def is_heap(t):
    return t == "str" or (isinstance(t, tuple) and t and t[0] in HEAP)

BUILDERS = {"str", "substr", "replace", "upper", "lower", "join", "concat", "split", "copy", "keys", "values",
            "read_line", "new", "alloc", "c_str"}
STD_FRESH = {"join", "format_float", "format_int", "format_date", "read_file", "read_lines", "list_dir"}
# مستهلكون لا يحتفظون بالوسيط (ينسخون أو يقرؤون): مؤقتهم يُعاد بعدهم
NONRETAIN = {"print", "len", "contains", "find", "starts_with", "ends_with", "parse", "upper", "lower", "replace", "substr",
             "split", "join", "concat", "str", "copy", "has", "free", "error_name", "sort", "reverse", "keys", "values", "remove"}
VIEWS = {"sub", "trim", "extension", "file_name", "dir_name"}     # ترجع عرضاً على وسيطها: الوسيط يصير له اسم آخر
RETAIN_INTO = {"append", "insert"}                                       # تخزّن الوسيط في حاوية
CMP = {"==", "!=", "<", ">", "<=", ">="}
TODAY = {"print", "len", "contains", "find", "starts_with", "ends_with"}     # codegen.TEMP_CONSUMERS (0.8.0)

def base(name):
    return name.split("·")[-1].split("__")[-1].split(".")[-1]

def kids(node):
    for k, v in vars(node).items():
        if k.startswith("sem_") or k in ("expected_type", "return_type", "params", "type_name"):
            continue
        for item in (v if isinstance(v, (list, tuple)) else [v]):
            if isinstance(item, ASTNode) and not isinstance(item, TypeExpr):
                yield item

def concat_parts(e):
    parts, st = [], [e]
    while st:
        x = st.pop()
        if isinstance(x, BinaryOpNode) and x.op == "+" and getattr(x, "sem_type", None) == "str":
            st += [x.left, x.right]
        else:
            parts.append(x)
    return parts

class Fn:
    def __init__(self, name, body, params):
        self.name, self.body, self.params = name, body, set(params)

def fresh(node, user_heap_fns):
    user_heap_fns = user_heap_fns if isinstance(user_heap_fns, dict) else {}
    """هل العقدة موضع حجز ضمني من الافتراضي؟ يرجع وصفه أو None."""
    t = getattr(node, "sem_type", None)
    if isinstance(node, BinaryOpNode) and node.op == "+" and t == "str":
        if all(isinstance(p, StringNode) for p in concat_parts(node)):
            return None
        return "+"
    if isinstance(node, (ListNode, DictNode)) and not (isinstance(t, tuple) and t[0] == "array"):
        return "حرفية " + ("list" if isinstance(node, ListNode) else "map")
    if isinstance(node, FuncCallNode):
        if getattr(node, "sem_allocator_last", False):
            return None                       # مخصص مكتوب: الحجز ظاهر
        b = base(node.name)
        if node.name in BUILDERS:
            if b == "str" and node.args and getattr(node.args[0], "sem_type", None) == "str":
                return None
            return b
        if b in STD_FRESH and node.name != b:
            return "قياسية " + b
        if node.name in user_heap_fns and is_heap(t):
            return "دالة " + node.name if user_heap_fns[node.name] else None
    return None

def analyze(path):
    code = open(path, encoding="utf-8").read()
    prog = load_program(path, code)
    an = SemanticAnalyzer(code)
    errs, _w = an.analyze_program(prog)
    if errs:
        raise SystemExit("akhtaa: " + str(errs[0])[:200])
    nodes = prog.main.nodes
    fns = [Fn("<المستوى الأعلى>", [n for n in nodes if not isinstance(n, FuncDefNode)], [])]
    def collect_fns(ns):
        for n in ns:
            if isinstance(n, FuncDefNode):
                inst = list(n.instances.values())
                body = inst[0] if inst else n.body       # النسخة المنوَّعة (sem_type عليها)؛ دالة لم تُستدعَ: جسمها
                if not isinstance(body, list):
                    body = getattr(body, "body", n.body)
                fns.append(Fn(n.name, body, [p[0] if isinstance(p, (list, tuple)) else getattr(p, "name", "") for p in n.params]))
                collect_fns(n.body)
    collect_fns(nodes)
    # ملخص كل دالة: هل ترجع حجزاً جديداً دائماً؟ (كل ارجع: موضع حجز، أو محلي لم يُسند إليه إلا حجز)؛ وإلا قد ترجع
    # وسيطها أو عاماً (مرر(س) = س)، فناتجها لا يُعد حجزاً جديداً ولا يُحرَّر عن المستدعي
    user_heap = {f.name: True for f in fns[1:]}
    for _ in range(3):
        for f in fns[1:]:
            rets, assigns, stored = [], {}, set()
            def walk(n):
                if isinstance(n, FuncCallNode) and n.name in RETAIN_INTO | {"new"}:
                    stored.update(a.name for a in n.args if isinstance(a, VarNode))
                if isinstance(n, (IndexAssignNode, SetFieldNode)) and isinstance(n.value_expr, VarNode):
                    stored.add(n.value_expr.name)
                if isinstance(n, (StructInitNode, ListNode, DictNode)):
                    stored.update(a.name for a in (getattr(n, "args", None) or getattr(n, "elements", None) or getattr(n, "values", None) or []) if isinstance(a, VarNode))
                if isinstance(n, ReturnNode) and n.value_expr is not None:
                    rets.append(n.value_expr)
                if isinstance(n, AssignNode):
                    assigns.setdefault(n.var_name, []).append(n.value_expr)
                for k in kids(n):
                    if not isinstance(k, FuncDefNode):
                        walk(k)
            for s in f.body:
                walk(s)
            def is_fresh(e):
                if fresh(e, user_heap) is not None:
                    return True
                if isinstance(e, VarNode) and e.name not in f.params and e.name in assigns and e.name not in stored:
                    return all(fresh(v, user_heap) is not None for v in assigns[e.name])
                return False
            user_heap[f.name] = bool(rets) and all(is_fresh(e) for e in rets)
    top_vars = {n.var_name for n in nodes if isinstance(n, AssignNode)}
    used_in_fns = set()
    for f in fns[1:]:
        local = set(f.params)
        def find_locals(n):
            if isinstance(n, AssignNode):
                local.add(n.var_name)
            if isinstance(n, ForInNode):
                local.add(n.item_name)
            for k in kids(n):
                if not isinstance(k, FuncDefNode):
                    find_locals(k)
        def scan(n):
            if isinstance(n, VarNode) and n.name not in local:
                used_in_fns.add(n.name)
            if isinstance(n, (IndexNode, IndexAssignNode)) and isinstance(getattr(n, "var_name", None), str) and n.var_name not in local:
                used_in_fns.add(n.var_name)
            for k in kids(n):
                if not isinstance(k, FuncDefNode):
                    scan(k)
        for s in f.body:
            find_locals(s)
        for s in f.body:
            scan(s)
    sites = []
    for f in fns:
        sites += analyze_fn(f, user_heap, top_vars & used_in_fns if f.name.startswith("<") else set())
    return sites

def analyze_fn(f, user_heap, globals_used):
    sites = []          # (السطر، النوع، السياق، الطبقة، السبب)
    assigned = {}       # المتغير -> [مواضع الحجز المسندة إليه]
    escapes, freed, in_loop_assign = {}, set(), set()
    def visit(node, parent, slot, loop):
        if isinstance(node, FuncDefNode) and parent is not None:
            return
        kind = fresh(node, user_heap)
        fused = (isinstance(parent, BinaryOpNode) and parent.op == "+" and getattr(parent, "sem_type", None) == "str"
                 and (kind == "+" or kind == "str"))
        if kind is not None and fused:
            kind = None                     # جزء من سلسلة '+': يُكتب في نص الناتج نفسه بلا حجز (مقيس)
        if kind == "+" and isinstance(parent, AssignNode) and slot is parent.value_expr and any(
                isinstance(p, VarNode) and p.name == parent.var_name for p in concat_parts(node)):
            sites.append({"line": node.line, "kind": "إلحاق بالنفس", "ctx": "متغير " + parent.var_name, "layer": "ج*",
                          "why": "يكتب في مخزنه؛ النمو يترك القديم", "loop": loop})
            kind = None
        if kind is not None:
            ctx, layer, why = context(node, parent, slot)
            if ctx == "متغير":
                assigned.setdefault(parent.var_name, []).append((node, kind, loop))
            else:
                today = (kind == "+" and layer == "ب" and isinstance(parent, (FuncCallNode, BinaryOpNode)) and (
                    (isinstance(parent, FuncCallNode) and parent.name in TODAY) or (isinstance(parent, BinaryOpNode) and parent.op in CMP)))
                sites.append({"line": node.line, "kind": kind, "ctx": ctx, "layer": "ب0" if today else layer, "why": why, "loop": loop})
        if isinstance(node, VarNode):
            use(node, parent, slot)
        if isinstance(node, FuncCallNode) and node.name == "free" and node.args and isinstance(node.args[0], VarNode):
            freed.add(node.args[0].name)
        if isinstance(node, FuncCallNode) and node.name == "free" and node.args and isinstance(node.args[0], GetFieldNode):
            pass
        inner_loop = loop or isinstance(node, (ForInNode, WhileNode))
        for k in kids(node):
            visit(k, node, k, inner_loop)
    def context(node, parent, slot):
        if parent is None:
            return "جملة", "ب", "ناتج غير مستعمل"
        if isinstance(parent, AssignNode) and slot is parent.value_expr:
            return "متغير", None, None
        if isinstance(parent, ReturnNode):
            return "إرجاع", "د", "يهرب إلى المستدعي"
        if isinstance(parent, BinaryOpNode) and (parent.op in CMP or (parent.op == "+" and getattr(parent, "sem_type", None) == "str")):
            return "monotonic", "ب", "وسيط " + parent.op
        if isinstance(parent, FuncCallNode):
            b = base(parent.name)
            if parent.name in NONRETAIN:
                return "monotonic", "ب", "وسيط " + parent.name
            if b in VIEWS:
                return "monotonic", "د", "width alyh: " + b
            if parent.name in RETAIN_INTO:
                if parent.args and slot is parent.args[0]:
                    return "monotonic", "ب", "حاوية تكبر"
                return "يُخزَّن", "د", parent.name
            if getattr(parent, "sem_extern", False):
                return "extern", "د", "extern"
            return "يُمرَّر", "د", "دالة " + parent.name
        if isinstance(parent, IndexAssignNode):
            if slot is parent.index_expr:
                return "monotonic", "ب", "مفتاح يُنسخ"
            return "يُخزَّن", "د", "عنصر"
        if isinstance(parent, AugAssignNode) and slot is parent.value_expr:
            return "monotonic", "ب", "+= ينسخ"
        if isinstance(parent, (SetFieldNode, StructInitNode, ListNode, DictNode)):
            return "يُخزَّن", "د", type(parent).__name__
        if isinstance(parent, IndexNode):
            return "monotonic", "ب", "فهرسة"
        if isinstance(parent, IfNode) or isinstance(parent, WhileNode):
            return "monotonic", "ب", "شرط"
        if isinstance(parent, ForInNode) and slot is parent.iterable_expr:
            return "monotonic", "ب", "ما يُكرَّر عليه"
        if isinstance(parent, (SwitchNode, CaseNode)):
            return "monotonic", "ب", "value match"
        if isinstance(parent, StructFieldNode):
            return "افتراضي حقل", "د", "yhjz with all inshaa"
        return "آخر", "د", type(parent).__name__
    def use(v, parent, slot):
        n = v.name
        why = None
        if isinstance(parent, ReturnNode):
            why = "يُرجَع"
        elif isinstance(parent, AssignNode) and slot is parent.value_expr:
            why = "name aakhr: " + parent.var_name
        elif isinstance(parent, FuncCallNode):
            b = base(parent.name)
            if parent.name in NONRETAIN or parent.name == "free":
                return
            if b in VIEWS:
                why = "width: " + b
            elif parent.name in RETAIN_INTO:
                if parent.args and slot is parent.args[0]:
                    return                     # الحاوية نفسها: تكبر ولا تهرب
                why = "ykhzn: " + parent.name
            elif getattr(parent, "sem_extern", False):
                why = "extern"
            else:
                why = "يُمرَّر إلى " + parent.name
        elif isinstance(parent, IndexAssignNode) and slot is parent.value_expr:
            why = "يُخزَّن عنصراً"
        elif isinstance(parent, (SetFieldNode, StructInitNode, ListNode, DictNode)):
            why = "ykhzn in " + type(parent).__name__
        elif isinstance(parent, DeferNode):
            return
        if why:
            escapes.setdefault(n, why)
    declared_global = set()
    def gl(n):
        if isinstance(n, GlobalDeclNode):
            declared_global.update(x[0] if isinstance(x, (list, tuple)) else x for x in n.names)
        for k in kids(n):
            if not isinstance(k, FuncDefNode):
                gl(k)
    for s in f.body:
        gl(s)
    globals_used = set(globals_used) | declared_global
    for s in f.body:
        visit(s, None, None, False)
    for name, lst in assigned.items():
        for node, kind, loop in lst:
            if name in freed:
                layer, why = "د", "yhrrh almbrmj (free/closure)"
            elif name in f.params:
                layer, why = "د", "معامل يُعاد إسناده"
            elif name in globals_used:
                layer, why = "د", "variable global trah fn"
            elif name in escapes:
                layer, why = "د", escapes[name]
            else:
                layer, why = "ج", "لا يهرب"
            sites.append({"line": node.line, "kind": kind, "ctx": "متغير " + name, "layer": layer, "why": why,
                          "loop": loop, "fn": f.name})
    for s in sites:
        s.setdefault("fn", f.name)
    return sites

if __name__ == "__main__":
    sites = analyze(sys.argv[1])
    sites.sort(key=lambda s: s["line"])
    if "--json" in sys.argv:
        print(json.dumps(sites, ensure_ascii=False))
    else:
        for s in sites:
            print(f"{s['line']:4} {s['layer'] or '-'} {'حلقة' if s['loop'] else '    '} {s['fn'][:14]:14} {s['kind']:14} {s['ctx']:14} {s['why']}")
