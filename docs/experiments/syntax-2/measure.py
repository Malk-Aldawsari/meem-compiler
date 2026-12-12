"""
قياس أثر بنود design-syntax-2 على ذخيرة المستودع، بمحلل ميم نفسه (لا grep).

    python docs/experiments/syntax-2/measure.py [--json out.json]

يستنتج جذر الشجرة من موضع هذا الملف، ويغلبه متغير البيئة MEEM_LANG_ROOT.
كل رقم في docs/design-syntax-2.md يخرج من هنا. التحليل نحوي لا دلالي: لا أنواع ولا نطاقات
متداخلة، والعدّ تحفّظي (يميل إلى التقليل) في البندين 3 و7 — وحدود ذلك في القسم 1 من الوثيقة.
"""
import collections, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("MEEM_LANG_ROOT") or os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path.insert(0, ROOT)
from my_compiler.parser import parse_code                      # noqa: E402
from my_compiler.ast_nodes import (                            # noqa: E402
    ASTNode, AssignNode, AugAssignNode, ArrayNode, BoolNode, BinaryOpNode, ConstAssignNode,
    DefaultAllocatorNode, DeferNode, DerefAssignNode, DestructureNode, DictNode, EnumDefNode,
    ErrorSetNode, ExternFuncNode, ForInNode, FuncCallNode, FuncDefNode, GenericArgsNode,
    GlobalDeclNode,
    GetFieldNode, ImplementsNode, ImportNode, IndexAssignNode, IndexNode, ListNode, NoDefaultNode,
    ReturnNode, SetFieldNode, StringNode, StructDefNode, StructInitNode, TraitDefNode, VarNode,
    WhileNode)

BASE = os.path.join(ROOT, "my_compiler")
CORPUS = ("tests/programs", "examples", "bench", "stdlib")
ALLOCATORS = ("new", "alloc", "alloc_raw", "try_alloc")
MUTATORS = ("append", "insert", "remove", "sort", "sort_by", "reverse", "reset", "free")
MAKERS = ("list_of", "copy", "split", "keys", "values", "bytes", "chunk", "str_from_bytes",
          "concat", "join", "substr", "replace", "trim", "upper", "lower", "alloc", "new", "range")
DEFS = (FuncDefNode, StructDefNode, EnumDefNode, TraitDefNode, ImplementsNode, ErrorSetNode,
        ImportNode, ConstAssignNode, ExternFuncNode, NoDefaultNode, DefaultAllocatorNode)


def corpus_files():
    out = []
    for d in CORPUS:
        for dirpath, _, names in os.walk(os.path.join(BASE, d)):
            out += [os.path.join(dirpath, n) for n in sorted(names) if n.endswith((".me", ".meem"))]
    return sorted(out)


def kids(node, into_funcs=True):
    out = []
    for attr, val in vars(node).items():
        if attr.startswith("sem_") or attr in ("instances", "return_types"):
            continue
        if not into_funcs and isinstance(node, FuncDefNode) and attr == "body":
            continue
        if isinstance(val, ASTNode):
            out.append(val)
        elif isinstance(val, (list, tuple)):
            out += [v for v in val if isinstance(v, ASTNode)]
    return out


def walk(node, into_funcs=True):
    yield node
    for k in kids(node, into_funcs):
        yield from walk(k, into_funcs)


def reads_of(node, into_funcs=True):
    """كل اسم يُقرأ: VarNode، والفهرسة (var_name نصّ لا عقدة)، والنوع المعمَّم"""
    for n in walk(node, into_funcs):
        if isinstance(n, VarNode):
            yield n.name
        elif isinstance(n, (IndexNode, IndexAssignNode)) and isinstance(n.var_name, str):
            yield n.var_name
        elif isinstance(n, GenericArgsNode) and isinstance(n.name, str):
            yield n.name
        elif isinstance(n, AugAssignNode) and isinstance(n.target, VarNode):
            yield n.target.name
        elif isinstance(n, SetFieldNode) and isinstance(n.obj_expr, VarNode):
            yield n.obj_expr.name


def param_names(fn):
    out = []
    for p in fn.params:
        nm = p[0] if isinstance(p, (list, tuple)) and p else getattr(p, "name", None)
        if isinstance(nm, str):
            out.append(nm)
    return out


def param_types(fn):
    out = {}
    for p in fn.params:
        if isinstance(p, (list, tuple)) and len(p) > 1 and isinstance(p[0], str):
            out[p[0]] = str(p[1])
    return out


def scan_scope(stmts, into_funcs):
    """إسنادات، قراءات، حجوزات، محرَّرات، مُرجَعة، مخزَّنة، ممرَّرة"""
    A, R, AL, F, RET, ST, PASSED = {}, collections.Counter(), {}, set(), set(), set(), set()
    for st in stmts:
        for n in walk(st, into_funcs):
            if isinstance(n, AssignNode) and isinstance(n.var_name, str):
                A.setdefault(n.var_name, n.line)
                v = n.value_expr
                if isinstance(v, FuncCallNode) and v.name in ALLOCATORS:
                    need = 2 if v.name == "new" else 3
                    AL[n.var_name] = (n.line, len(v.args or []) >= need)
            elif isinstance(n, DestructureNode):
                for nm in getattr(n, "names", []) or []:
                    if isinstance(nm, str):
                        A.setdefault(nm, n.line)
            elif isinstance(n, IndexAssignNode) and isinstance(n.var_name, str):
                ST.add(n.var_name)
            elif isinstance(n, SetFieldNode) and isinstance(n.obj_expr, VarNode):
                ST.add(n.obj_expr.name)
            elif isinstance(n, ReturnNode):
                RET |= set(reads_of(n, into_funcs))
            elif isinstance(n, DeferNode):
                for inner in walk(n, into_funcs):
                    if isinstance(inner, FuncCallNode) and inner.name == "free":
                        a = inner.args or []
                        if a and isinstance(a[0], VarNode):
                            F.add(a[0].name)
            elif isinstance(n, FuncCallNode):
                a = n.args or []
                if n.name == "free" and a and isinstance(a[0], VarNode):
                    F.add(a[0].name)
                PASSED |= {x.name for x in a if isinstance(x, VarNode)}
        for nm in reads_of(st, into_funcs):
            R[nm] += 1
    return A, R, AL, F, RET, ST, PASSED


def main():
    files = corpus_files()
    c = collections.Counter()
    found = collections.defaultdict(list)
    c["files"] = len(files)

    for path in files:
        rel = os.path.relpath(path, BASE)
        try:
            tree = parse_code(open(path, encoding="utf-8").read())
        except Exception:                 # برامج غرضها خطأ لفظي أو نحوي مقصود
            c["unparsed"] += 1
            continue
        c["parsed"] += 1
        body = tree if isinstance(tree, list) else getattr(tree, "body", [])
        funcs = [s for s in body if isinstance(s, FuncDefNode)]
        structs = {s.struct_name: [getattr(f, "name", None) for f in s.fields]
                   for s in body if isinstance(s, StructDefNode) and hasattr(s, "fields")}
        topvars = {s.var_name for s in body if isinstance(s, AssignNode) and isinstance(s.var_name, str)}
        consts = {s.var_name for s in body if isinstance(s, ConstAssignNode)}

        # ---------- البند 1
        if any(isinstance(s, FuncDefNode) and s.name == "main" for s in body):
            c["1_has_main"] += 1
        top_exec = [s for s in body if not isinstance(s, DEFS)]
        if top_exec:
            c["1_files_top_code"] += 1
            c["1_top_statements"] += len(top_exec)
        if topvars:
            c["1_files_top_vars"] += 1
            c["1_top_assignments"] += len([s for s in body if isinstance(s, (AssignNode, DestructureNode))])
        file_reads = collections.Counter()
        for s in body:
            for nm in reads_of(s):
                file_reads[nm] += 1
        hard = False
        for fn in funcs:
            used = set(reads_of(fn)) & (topvars - consts)
            if used:
                c["1_funcs_read_globals"] += 1
                hard = True
                found["1_funcs_read_globals"].append([rel, fn.name, sorted(used)[:6]])
        if hard:
            c["1_files_funcs_read_globals"] += 1

        # ---------- مرور عام: البنود 2 و4 و6 و8
        for st in body:
            for n in walk(st):
                if isinstance(n, ForInNode):
                    it = n.iterable_expr
                    c["2_for_range" if isinstance(it, FuncCallNode) and it.name == "range"
                      else "2_for_items"] += 1
                elif isinstance(n, WhileNode):
                    c["2_while_true" if isinstance(n.condition, BoolNode) else "2_while_cond"] += 1
                elif isinstance(n, StructInitNode):
                    c["8_struct_init_nodes"] += 1
                elif isinstance(n, TraitDefNode):
                    c["4_trait_defs"] += 1
                elif isinstance(n, ImplementsNode):
                    c["4_impl_decls"] += 1
                elif isinstance(n, GlobalDeclNode):
                    c["1_global_decls"] += 1
                elif isinstance(n, FuncCallNode):
                    if n.name in ("has", "contains", "concat", "list_of", "substr", "sub", "deref",
                                  "free") or n.name in ALLOCATORS:
                        c["call_" + n.name] += 1
                    if [x for x in (getattr(n, "arg_names", None) or []) if x]:
                        c["8_named_args"] += 1
                    if n.name in ("arena", "tracker", "fixed_buffer", "reset"):
                        c["7_" + n.name] += 1
                elif isinstance(n, GetFieldNode) and isinstance(n.obj_expr, FuncCallNode) \
                        and n.obj_expr.name == "deref":
                    c["6_deref_field"] += 1
        for fn in funcs:
            if getattr(fn, "type_constraints", None):
                c["4_constraints"] += len(fn.type_constraints)
        for s in body:
            if isinstance(s, StructDefNode) and getattr(s, "type_constraints", None):
                c["4_constraints"] += len(s.type_constraints)

        # ---------- البند 4: مرشحات x.f() والتصادم
        cand_names = set()
        for fn in funcs:
            t0 = param_types(fn).get(param_names(fn)[0]) if fn.params and param_names(fn) else None
            for sname, fields in structs.items():
                if t0 in (sname, "pointer[%s]" % sname):
                    c["4_method_candidates"] += 1
                    cand_names.add(fn.name)
                    if fn.name in [f for f in fields if f]:
                        c["4_method_collisions"] += 1
        if cand_names:
            for st in body:
                for n in walk(st):
                    if isinstance(n, FuncCallNode) and n.name in cand_names:
                        c["4_method_candidate_calls"] += 1

        # ---------- البنود 3 و7: المستوى الأعلى
        A, R, AL, F, RET, ST, PASSED = scan_scope([s for s in body if not isinstance(s, FuncDefNode)],
                                                  into_funcs=False)
        for nm, line in A.items():
            if nm != "_" and file_reads[nm] == 0 and nm not in PASSED:
                c["3_unread_top"] += 1
                found["3_unread"].append([rel, "<top>", nm, line])
        for nm, (line, with_alloc) in AL.items():
            if nm in F:
                c["7_freed_here"] += 1
            elif nm in RET:
                c["7_returned"] += 1
            elif nm in ST or nm in PASSED:
                c["7_stored_or_passed"] += 1
            else:
                c["7_unfreed_with_allocator" if with_alloc else "7_unfreed_default"] += 1
                found["7_unfreed"].append([rel, "<top>", nm, line, "allocator" if with_alloc else "default"])

        # ---------- البنود 3 و5 و7: كل دالة
        for fn in funcs:
            A, R, AL, F, RET, ST, PASSED = scan_scope(fn.body, into_funcs=True)
            pnames = set(param_names(fn))
            ptypes = param_types(fn)
            for nm, line in A.items():
                if nm != "_" and R[nm] == 0 and nm not in PASSED and nm not in RET and nm not in ST:
                    c["3_unread_in_funcs"] += 1
                    found["3_unread"].append([rel, fn.name, nm, line])
            for nm, (line, with_alloc) in AL.items():
                if nm in F:
                    c["7_freed_here"] += 1
                elif nm in RET:
                    c["7_returned"] += 1
                elif nm in ST or nm in PASSED:
                    c["7_stored_or_passed"] += 1
                else:
                    c["7_unfreed_with_allocator" if with_alloc else "7_unfreed_default"] += 1
                    found["7_unfreed"].append([rel, fn.name, nm, line,
                                               "allocator" if with_alloc else "default"])
            # البند 5: معاملات تُعدَّل
            mutated = set()
            for st in fn.body:
                for n in walk(st):
                    nm = None
                    if isinstance(n, AssignNode):
                        nm = n.var_name
                    elif isinstance(n, AugAssignNode):
                        t = n.target
                        if isinstance(t, VarNode):
                            nm = t.name
                        elif isinstance(t, GetFieldNode) and isinstance(t.obj_expr, VarNode):
                            nm = t.obj_expr.name
                        elif isinstance(t, IndexNode) and isinstance(t.var_name, str):
                            nm = t.var_name
                    elif isinstance(n, IndexAssignNode):
                        nm = n.var_name
                    elif isinstance(n, SetFieldNode) and isinstance(n.obj_expr, VarNode):
                        nm = n.obj_expr.name
                    elif isinstance(n, DerefAssignNode):
                        for inner in walk(n.target):
                            if isinstance(inner, VarNode):
                                nm = inner.name
                                break
                    elif isinstance(n, FuncCallNode) and n.name in MUTATORS:
                        a = n.args or []
                        if a and isinstance(a[0], VarNode):
                            nm = a[0].name
                    if nm in pnames:
                        mutated.add(nm)
            if mutated:
                c["5_funcs"] += 1
                for nm in sorted(mutated):
                    ty = ptypes.get(nm, "?")
                    head = ty.split("[")[0]
                    kind = ("pointer" if head == "pointer" else
                            "container" if head in ("list", "map", "array", "slice") else
                            "str" if ty == "str" else
                            "scalar" if ty in ("i64", "i32", "i16", "i8", "u64", "u32", "u16", "u8",
                                               "f64", "f32", "bool", "char", "byte") else "struct_or_other")
                    c["5_param_" + kind] += 1
                    c["5_params"] += 1
                    found["5_mutated_params"].append([rel, fn.name, nm, ty, kind])
            # البند 7: تخزين محلي في مكان أطول عمراً، وهروب غير مباشر
            local_made = {}
            for st in fn.body:
                for n in walk(st):
                    if isinstance(n, AssignNode) and isinstance(n.var_name, str):
                        v = n.value_expr
                        if isinstance(v, (ListNode, DictNode, ArrayNode, StringNode, BinaryOpNode)) or \
                           (isinstance(v, FuncCallNode) and v.name in MAKERS):
                            local_made[n.var_name] = n.line
            for st in fn.body:
                for n in walk(st):
                    tgt, val = None, None
                    if isinstance(n, SetFieldNode) and isinstance(n.obj_expr, VarNode):
                        if n.obj_expr.name in pnames or n.obj_expr.name in topvars:
                            tgt, val = n.obj_expr.name, n.value_expr
                    elif isinstance(n, IndexAssignNode) and (n.var_name in pnames or n.var_name in topvars):
                        tgt, val = n.var_name, n.value_expr
                    elif isinstance(n, AssignNode) and n.var_name in topvars and n.var_name not in local_made:
                        tgt, val = n.var_name, n.value_expr
                    elif isinstance(n, FuncCallNode) and n.name in ("append", "insert"):
                        a = n.args or []
                        if a and isinstance(a[0], VarNode) and (a[0].name in pnames or a[0].name in topvars):
                            tgt, val = a[0].name, a[-1] if len(a) > 1 else None
                    if tgt and isinstance(val, VarNode) and val.name in local_made:
                        c["7_escape_store_needs_copy"] += 1
                        found["7_escape_store"].append([rel, fn.name, val.name, tgt, getattr(n, "line", 0)])
                    if isinstance(n, ReturnNode):
                        for inner in walk(n):
                            if isinstance(inner, FuncCallNode) and inner.name != "copy":
                                if any(isinstance(a, VarNode) and a.name in local_made
                                       for a in (inner.args or [])):
                                    c["7_indirect_escape"] += 1
                                    found["7_indirect_escape"].append([rel, fn.name, n.line])
                                    break

    # ---------- كتل الوثائق (البند 1)
    for dirpath, _, names in os.walk(os.path.join(BASE, "docs")):
        for n in names:
            if not n.endswith(".md"):
                continue
            text = open(os.path.join(dirpath, n), encoding="utf-8").read()
            for m in re.finditer(r"```ميم\n(.*?)```", text, re.S):
                c["docs_blocks"] += 1
                lines = [l for l in m.group(1).splitlines() if l.strip()
                         and not l.strip().startswith("//")]
                if any(l.startswith(("func ", "danger func ", "private func ")) for l in lines):
                    c["docs_blocks_with_funcs"] += 1
                if any(l and not l[0].isspace() and not l.startswith((
                        "func ", "struct ", "cstruct ", "enum ", "trait ", "errors:", "import ",
                        "const ", "extern ", "private ", "danger ", "no_default", "impl "))
                       for l in lines):
                    c["docs_blocks_with_top_code"] += 1

    for k in sorted(c):
        print("%-34s %6d" % (k, c[k]))
    if "--json" in sys.argv:
        out = sys.argv[sys.argv.index("--json") + 1]
        json.dump({"counts": dict(c), "found": dict(found)}, open(out, "w"),
                  ensure_ascii=False, indent=1)
        print("\nالتفاصيل في", out)


if __name__ == "__main__":
    main()
