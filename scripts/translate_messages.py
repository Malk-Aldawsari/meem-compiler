"""
يجرد رسائل المجمّع العربية من الشيفرة بالـAST (بما فيها المتصلة أسطراً والـf-strings)،
ويستبدل تعبير الرسالة كله بنص إنجليزي واحد، ويحدّث نص السجلّ لنفس المعرّف.

    python msg2.py list FILE...        يطبع: المعرّف | القالب | الملف:السطر
    python msg2.py apply map.json      {"قالب عربي": "English template"} يطبّق على الشيفرة والسجلّ
"""
import ast, glob, json, os, re, sys
# جذر الشجرة من موضع هذا الملف (<الجذر>/my_compiler/scripts/)، أو MEEM_LANG_ROOT
LANG = os.environ.get("MEEM_LANG_ROOT") or os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, LANG)
os.chdir(os.path.join(LANG, "my_compiler"))
from my_compiler.message_ids import MESSAGES

ARABIC = re.compile(r"[؀-ۿ]")


def norm(text):
    return " ".join(text.split())


def node_template(node):
    """قالب تعبير نصي: الثوابت كما هي، وكل {تعبير} أو %s يصير «…»؛ أو None إن لم يكن نصاً."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        out = []
        for part in node.values:
            if isinstance(part, ast.Constant) and isinstance(part.value, str):
                out.append(part.value)
            else:
                out.append("…")
        return "".join(out)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = node_template(node.left), node_template(node.right)
        return None if left is None or right is None else left + right
    return None


def sites_text(path, source):
    """مواضع الرسائل في نص مصدر معطى (لا من الملف)."""
    out = []
    tree = ast.parse(source)
    for parent in ast.walk(tree):
        for field, value in ast.iter_fields(parent):
            items = value if isinstance(value, list) else [value]
            for item in items:
                if not isinstance(item, ast.AST):
                    continue
                t = node_template(item)
                if t and ARABIC.search(t) and getattr(item, "lineno", None):
                    out.append((path, item, norm(t)))
    return out


def sites(paths):
    """[(الملف، العقدة، القالب)] لكل تعبير نصي فيه عربية، أكبر تعبير لا جزءاً منه."""
    out = []
    for path in paths:
        tree = ast.parse(open(path, encoding="utf-8").read())
        for parent in ast.walk(tree):
            for field, value in ast.iter_fields(parent):
                items = value if isinstance(value, list) else [value]
                for item in items:
                    if not isinstance(item, ast.AST):
                        continue
                    t = node_template(item)
                    if t and ARABIC.search(t) and getattr(item, "lineno", None):
                        out.append((path, item, norm(t)))
    return out


def diagnostic_strings(paths):
    """قوالب النصوص التي تصل المستخدم: وسيط أول لدالة خطأ/تبليغ، أو قيمة hint= أو what=."""
    out = set()
    CALLS = ("raise_error", "report", "error", "warn", "warn_advisory", "lex_error", "no_default_error",
             "removed_form", "raise", "require_unsafe", "panic")
    for path in paths:
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if name in CALLS and node.args:
                t = node_template(node.args[0])
                if t and ARABIC.search(t):
                    out.add(norm(t))
            for kw in node.keywords:
                if kw.arg in ("hint", "what", "message", "description", "summary", "usage"):
                    t = node_template(kw.value)
                    if t and ARABIC.search(t):
                        out.add(norm(t))
    return out


def main():
    mode = sys.argv[1]
    if mode == "list":
        registry = {norm(t): i for i, p, t in MESSAGES}
        paths = sys.argv[2:] or sorted(glob.glob("*.py"))
        wanted = diagnostic_strings(paths)
        seen = set()
        for path, node, t in sites(paths):
            if t in seen or (t not in registry and t not in wanted):
                continue
            seen.add(t)
            print(f"{registry.get(t, '—')}\t{path}:{node.lineno}\t{t}")
        return
    mapping = json.load(open(sys.argv[2], encoding="utf-8"))
    mapping = {norm(k): v for k, v in mapping.items()}
    # 1) الشيفرة: استبدال مدى التعبير بنص واحد
    applied, files = 0, 0
    for path in sorted(glob.glob("*.py")):
        source = open(path, encoding="utf-8").read()
        original = source
        # تعديل واحد في كل مرة ثم إعادة التحليل: فالمواضع تبقى صحيحة ولو تغيّر عدد الأسطر
        while True:
            try:
                found = [(n, t) for _p, n, t in sites_text(path, source) if t in mapping]
            except SyntaxError as e:
                raise SystemExit(f"{path}: صار المصدر غير سليم ({e})")
            if not found:
                break
            node, t = found[0]
            english = mapping[t]
            # تُحفظ تعابير الإقحام الأصلية بترتيبها: كل {} في النص الإنجليزي يأخذ تعبيره
            holders = []
            for inner in ast.walk(node):
                if isinstance(inner, ast.FormattedValue):
                    spec = ""
                    if inner.format_spec is not None:
                        spec = ":" + "".join(
                            part.value for part in inner.format_spec.values
                            if isinstance(part, ast.Constant))
                    conv = "!r" if inner.conversion == 114 else ""
                    holders.append("{" + ast.unparse(inner.value) + conv + spec + "}")
            body = english
            for holder in holders:
                body = body.replace("{}", holder, 1)
            prefix = "f" if holders else ""
            escaped = body.replace("\\", "\\\\").replace('"', '\\"')
            replacement = f'{prefix}"{escaped}"'
            # col_offset في AST إزاحة بايتات UTF-8 لا أحرفاً: القطع يكون على البايتات
            lines = source.split("\n")
            first = lines[node.lineno - 1].encode("utf-8")
            last = lines[node.end_lineno - 1].encode("utf-8")
            if node.lineno == node.end_lineno:
                lines[node.lineno - 1] = (first[:node.col_offset].decode("utf-8") + replacement
                                          + first[node.end_col_offset:].decode("utf-8"))
            else:
                head = first[:node.col_offset].decode("utf-8") + replacement
                tail = last[node.end_col_offset:].decode("utf-8")
                lines[node.lineno - 1:node.end_lineno] = [head + tail]
            source = "\n".join(lines)
            applied += 1
        if source != original:
            ast.parse(source)
            open(path, "w", encoding="utf-8").write(source)
            files += 1
    # 2) السجلّ
    text = open("message_ids.py", encoding="utf-8").read()
    for arabic, english in mapping.items():
        en_template = norm(re.sub(r"\{[^{}]*\}", "…", english))
        for quote in ('"', "'"):
            if f"{quote}{arabic}{quote}" in text:
                text = text.replace(f"{quote}{arabic}{quote}", f'"{en_template}"')
    # السجلّ يكتب «…» لا {} لموضع الجزء المتغير (أسطر السجلّ وحدها)
    rows = []
    for line in text.split("\n"):
        if re.match(r"\s*\('E0\d{3}',", line) and "{}" in line:
            line = line.replace("{}", "…")
        rows.append(line)
    text = "\n".join(rows)
    ast.parse(text)
    open("message_ids.py", "w", encoding="utf-8").write(text)
    print(f"طُبّقت على {applied} موضعاً في {files} ملفاً، وحُدّث السجلّ.")


def _has_fstring(node):
    return any(isinstance(n, ast.JoinedStr) for n in ast.walk(node))


main()
