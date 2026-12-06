#!/usr/bin/env python3
# my_compiler/scripts/err2go.py
"""
يحوّل برنامج ميم من معالجة أخطاء 0.18 (`!T` و`try` و`iferr` و`err_closure`) إلى صيغة 0.19.0
(`(T, error?)` والتفكيك والفحص)، حسب `.specs/english-syntax.md` و`docs/design-errors-go.md`.

    scripts/err2go.py FILE.me [-o OUT.me]     ملف (إلى الخرج القياسي بلا -o)
    scripts/err2go.py DIR [--in-place]        كل .me تحت المجلد
    scripts/err2go.py DIR --check             تقرير بلا تغيير

ما يحوّله:

    func f(...) !i64:          ->  func f(...) (i64, error?):
    func f(...) !void:         ->  func f(...) error?:
    func f(...) !(a i64, b i64):  ->  func f(...) (a i64, b i64, error?):
    func f(...) !{A, B} i64:   ->  func f(...) (i64, error?):      (المجموعة المكتوبة سقطت)
    x = try f(...)             ->  x, err = f(...)  +  if err != nil: return err
    a, b = try f(...)          ->  a, b, err = f(...)  +  الفحص نفسه
    try f(...)                 ->  err = f(...)  +  الفحص نفسه        (دالة بلا قيمة)
    return try f(...)          ->  x, err = f(...)  +  الفحص  +  return x, nil
    x = f(...) iferr value     ->  x, err = f(...)  +  if err != nil: x = value
    x = f(...) iferr e:  كتلة  ->  x, e = f(...)  +  if e != nil:  الكتلة
    f(...) iferr _             ->  _, _ = f(...)   (أو _ = f(...) بلا قيمة)
    return value               ->  return value, nil     (في دالة قد تفشل)

    closure try f()            ->  closure _ = f()      (خطأ التنظيف يُهمل صراحةً)
    func(i64) !i64             ->  func(i64) (i64, error?)   (نوع مؤشر دالة في أي موضع)
    x = EXPR iferr value       ->  x = EXPR  +  if x == nil: x = value   (قيمة اختيارية لا خطأ)

و`try`/`iferr` داخل تعبير تُرفع إلى سطور قبله (الأعمق أولاً) بمتغيّر مؤقت.

وتعمل على `.me` وعلى مقاطع ```ميم في صفحات `.md`.

وما لا يحوّله يُترك ويُذكر في التقرير: `err_closure`، و`closure` بكتلة `iferr`، وصيغة لا يعرفها.
ونصوص الأمثلة في تعليقات التوثيق تُحدَّث هي أيضاً.
"""

import argparse
import os
import re
import sys

ZERO_RETURN = "return err"          # الخطأ يمرّ، والقيمة بتات صفرية (design-errors-go القرار 1د)
STRING = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'')
LINE_COMMENT = "//"
DOC_COMMENT = "///"
# توقيع دالة: اسمها ومعاملاتها ثم نوع الإرجاع
SIGNATURE = re.compile(r"^(?P<indent>\s*)(?P<head>(?:private\s+)?(?:danger\s+)?func\s+[^\s(]+\s*(?:\[[^\]]*\])?\()")


def mask_strings(line):
    """السطر وقد صارت النصوص فراغاً: للبحث عن الكلمات في الشيفرة وحدها."""
    return STRING.sub(lambda m: " " * len(m.group(0)), line)


def code_part(line):
    """الشيفرة قبل التعليق (خارج النصوص)، وموضع التعليق."""
    masked = mask_strings(line)
    at = masked.find(LINE_COMMENT)
    return (line, None) if at < 0 else (line[:at], line[at:])


def split_signature(line):
    """(البادئة حتى ')' الأخيرة، نوع الإرجاع، ':') لسطر توقيع، أو None."""
    m = SIGNATURE.match(line)
    if not m:
        return None
    code, _comment = code_part(line)
    if not code.rstrip().endswith(":"):
        return None
    masked = mask_strings(code)
    depth, close = 0, -1
    for i, ch in enumerate(masked):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                close = i
                break
    if close < 0:
        return None
    rest = code[close + 1:].rstrip()
    if not rest.endswith(":"):
        return None
    return code[:close + 1], rest[:-1].strip(), code[close + 1:]


def convert_return_type(ret):
    """نوع إرجاع 0.18 إلى 0.19، و(النوع الجديد، هل تفشل؟، نوع القيمة)."""
    if not ret.startswith("!"):
        return ret, False, ret
    inner = ret[1:].strip()
    if inner.startswith("{"):                       # !{A, B} ن: المجموعة المكتوبة سقطت
        inner = inner[inner.index("}") + 1:].strip()
    if inner in ("void", ""):
        return "error?", True, "void"
    if inner.startswith("(") and inner.endswith(")"):
        return f"{inner[:-1]}, error?)", True, inner
    return f"({inner}, error?)", True, inner


def indent_of(line):
    return len(line) - len(line.lstrip())


OPTIONAL_CALLS = ("read_line", "from_c_str", "env")         # مدمجات ناتجها ت؟ لا (ت، خطأ؟): «والا» عليها فحص لاشيء


def stdlib_optional_names():
    """أسماء دوال المكتبة القياسية التي ناتجها «ت؟»: لتُعرف «والا» عليها فحص لاشيء."""
    names = set()
    folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stdlib")
    pattern = re.compile(r"^\s*func\s+([\w·]+)\s*(?:\[[^\]]*\])?\s*\(.*\)\s*([^\s:]+)\s*:\s*$")
    try:
        files = sorted(os.listdir(folder))
    except OSError:
        return names
    for name in files:
        if not name.endswith(".me"):
            continue
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                for line in f:
                    m = pattern.match(line)
                    if m and m.group(2).endswith("?") and m.group(2) != "error?":
                        names.add(m.group(1))
        except (OSError, UnicodeDecodeError):
            continue
    return names


STDLIB_OPTIONAL = stdlib_optional_names()


FUNC_TYPE_FALLIBLE = re.compile(r"(func\s*\([^()]*\)\s*)!([\w·]+(?:\[[^\[\]]*\])?)")


def convert_func_types(text):
    """نوع مؤشر دالة: «func(i64) !i64» → «func(i64) (i64, error?)»، و«!void» → «error?»."""
    def one(m):
        inner = m.group(2)
        return m.group(1) + ("error?" if inner == "void" else f"({inner}, error?)")
    return FUNC_TYPE_FALLIBLE.sub(one, text)


def whole_call(text):
    """هل التعبير نداءٌ واحد كله؟ («f(x)» نعم، و«f(x) + 1» لا، فالرفع أصحّ منه)."""
    text = text.strip()
    m = re.match(r"^[\w·\.]+\s*\(", text)
    if not m:
        return False
    depth = 0
    for i, ch in enumerate(text):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth == 0:
                return not text[i + 1:].strip()
    return False


def call_name(expr):
    """اسم النداء في أول التعبير، آخر مقطع بعد النقطة («collections.top(...)» → «top»)."""
    m = re.match(r"^\s*([\w·\.]+)((?:\[[^\[\]]*\])*)\s*\(", expr)
    if m is None:
        return None
    if m.group(2):                          # مفهرس: «table["ا"](7)» نداء لا اسم معروف
        return ""
    return m.group(1).split(".")[-1]


def optional_expr(expr, more=()):
    """
    «تعبير iferr بديل» في 0.18 كانت للقيم الاختيارية كذلك. والقيمة الاختيارية هنا: تعبير بلا نداء
    (حقل أو فهرس أو متغير)، أو نداء ناتجه اختياري (مدمج معروف أو دالة في الملف). وهذه تصير فحص
    «== nil» لا فحص خطأ.
    """
    expr = expr.strip()
    name = call_name(expr)
    if name is None:
        return "(" not in expr              # لا نداء فيه: حقل أو فهرس أو متغير، وهذه اختيارية
    return bool(name) and (name in OPTIONAL_CALLS or name in more or name in STDLIB_OPTIONAL)


def split_fallback(text):
    """
    قيمة «iferr» وما بعدها: تنتهي عند «,» أو «)» في المستوى صفر (فـ«iferr point(0, 0)» قيمة
    واحدة)، أو عند آخر السطر.
    """
    depth = 0
    for i, ch in enumerate(text):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                return text[:i], text[i:]
            depth -= 1
        elif ch == "," and depth == 0:
            return text[:i], text[i:]
    return text, ""


def clean_target(target):
    """
    هدف الإسناد في التفكيك: اسم (أو أسماء بفواصل). و«x T = try f()» نوعه مكتوب، والتفكيك
    يستنتجه، فيُحذف المكتوب (0.19.0).
    """
    target = target.strip()
    if not target or "," in target:
        return target
    first = target.split()[0]
    return first


class Converter:
    """يحوّل ملفاً سطراً سطراً، ويتذكّر نوع إرجاع الدالة الجاري تحويلها."""

    def __init__(self, path):
        self.temps = 0                          # عدّاد المؤقتات على الملف كله
        self.path = path
        self.notes = []              # ما يلزمه إنسان
        self.changes = 0

    def note(self, line_no, text):
        self.notes.append((line_no, text))

    # ---------------------------------------------------------------- الأسطر
    OPTIONAL_SIGNATURE = re.compile(
        r"^\s*func\s+(?P<name>[\w·]+)\s*(?:\[[^\]]*\])?\s*\(.*\)\s*(?P<ret>[^\s:]+)\s*:\s*$")

    def collect_optional_funcs(self, source):
        """دوال الملف التي ناتجها «ت؟»: «والا» عليها فحص لاشيء لا فحص خطأ."""
        names = set()
        for line in source.split("\n"):
            m = self.OPTIONAL_SIGNATURE.match(line)
            if m and m.group("ret").endswith("?") and m.group("ret") != "error?":
                names.add(m.group("name"))
        return names

    def collect_fallible_funcs(self, source):
        """{اسم الدالة: هل ترجع قيمة مع الخطأ؟} لدوال الملف التي قد تفشل."""
        found = {}
        for line in source.split("\n"):
            parts = split_signature(line)
            if parts is None:
                continue
            head, ret, _tail = parts
            name = re.search(r"func\s+([\w·]+)", head)
            _new_ret, fails, value_t = convert_return_type(ret)
            if name and fails:
                found[name.group(1)] = value_t != "void"
        return found

    def convert(self, source):
        self.lines = source.split("\n")
        self.optional_funcs = self.collect_optional_funcs(source)
        self.fallible_funcs = self.collect_fallible_funcs(source)
        out = []
        # [(مسافة التوقيع، هل تفشل؟، نوع القيمة)] لكل دالة مفتوحة
        self.funcs = []
        index = 0
        while index < len(self.lines):
            line = self.lines[index]
            stripped = line.strip()
            if stripped:
                while self.funcs and indent_of(line) <= self.funcs[-1][0] and not stripped.startswith(")"):
                    if not SIGNATURE.match(line) or indent_of(line) <= self.funcs[-1][0]:
                        self.funcs.pop()
                        continue
                    break
            produced, index = self.convert_line(index, out)
            out.extend(produced)
        return "\n".join(out)

    def fails(self):
        return bool(self.funcs) and self.funcs[-1][1]

    def value_type(self):
        return self.funcs[-1][2] if self.funcs else "void"

    def propagate(self, indent):
        """سطرا تمرير الخطأ داخل دالة قد تفشل، أو ملاحظة إن كانت لا تفشل."""
        return [f"{indent}if err != nil:", f"{indent}    {ZERO_RETURN}"]

    def convert_line(self, index, out):
        line = self.lines[index]
        code, comment = code_part(line)
        masked = mask_strings(code)
        indent = " " * indent_of(line)

        # 0b) نوع مؤشر دالة قد تفشل في أي موضع
        if "!" in masked and FUNC_TYPE_FALLIBLE.search(code):
            converted = convert_func_types(code)
            if converted != code:
                self.changes += 1
                line = line.replace(code, converted)
                code, masked = converted, mask_strings(converted)

        # 1) التوقيع
        parts = split_signature(line)
        if parts is not None:
            head, ret, _tail = parts
            new_ret, fails, value_t = convert_return_type(ret)
            if fails:
                self.changes += 1
            text = f"{head} {new_ret}:" if new_ret else f"{head}:"
            if comment:
                text += " " + comment.strip()
            self.funcs.append((indent_of(line), fails, value_t))
            return [text], index + 1

        # 2) تعليق (أو تعليق توثيق) فيه مثال بالصيغة القديمة
        if line.strip().startswith(LINE_COMMENT) and ("try " in line or " iferr " in line):
            return [self.convert_doc(line)], index + 1

        # 3) err_closure: بيد إنسان
        if re.search(r"\berr_closure\b", masked):
            self.note(index + 1, "err_closure: write it inside  if err != nil:")
            return [line], index + 1

        # 3b) خاتمة قد تفشل: «closure try f()» و«closure f() iferr _» تصيران «closure _ = f()»
        closure_fail = re.match(r"^(?P<indent>\s*)closure\s+(?:try\s+(?P<call1>.+?)|(?P<call2>.+?)\s+iferr\s+_)\s*$",
                                code)
        if closure_fail and ("try " in masked or " iferr " in masked):
            call = (closure_fail.group("call1") or closure_fail.group("call2")).strip()
            self.changes += 1
            self.note(index + 1, "the cleanup's error is now dropped on purpose (closure _ = ...): "
                                 "0.18 made it the function's error")
            return [f"{closure_fail.group('indent')}closure _ = {call}"], index + 1

        if re.match(r"^\s*closure\s+.+\s+iferr\s+\w+:\s*$", code):
            self.note(index + 1, "a 'closure' with an 'iferr' block: move the cleanup into a function "
                                 "that checks the error, then  closure that_function(...)")
            return [line], index + 1

        # 4) iferr بكتلة:  x = f(...) iferr e:
        block = re.match(r"^(?P<indent>\s*)(?:(?P<target>[\w·, ]+?)\s*=\s*)?(?P<call>.+?)\s+iferr\s+(?P<name>\w+):\s*$",
                         code)
        if block and " iferr " in masked:
            self.changes += 1
            call_text = block.group("call").strip()
            if call_text.startswith("return "):   # «return نداء(...) iferr خ:»: قيمة عند النجاح
                name = block.group("name")
                call_text = call_text[len("return "):].strip()
                value_t = self.value_type()
                target = "value" if value_t != "void" else ""
                names = f"{target}, {name}" if target else name
                body, after = self.take_block(index, indent_of(line))
                tail = [f"{indent}return {target}, nil"] if target else [f"{indent}return nil"]
                return ([f"{indent}{names} = {call_text}", f"{indent}if {name} != nil:"]
                        + body + tail), after
            written = block.group("target")
            target = clean_target(written) if written else ""
            name = block.group("name")
            call = block.group("call").strip()
            if target:                          # «س = نداء(...) والا خ:» قيمة وخطأ
                head = [f"{indent}{target}, {name} = {call}", f"{indent}if {name} != nil:"]
            else:                               # جملة وحدها: الخطأ وحده (وإن كان للنداء قيمة فسمّها)
                self.note(index + 1, f"written as  {name} = ...  : if the call also gives a value, "
                                     f"write  value, {name} = ...")
                head = [f"{indent}{name} = {call}", f"{indent}if {name} != nil:"]
            body, after = self.take_block(index, indent_of(line))
            return head + self.block_with_fallback(body, target, index + 1), after

        # 5) iferr بكتلة بلا اسم:  f(...) iferr:
        block2 = re.match(r"^(?P<indent>\s*)(?:(?P<target>[\w·, ]+?)\s*=\s*)?(?P<call>.+?)\s+iferr:\s*$", code)
        if block2 and " iferr:" in masked:
            self.changes += 1
            target = clean_target(block2.group("target") or "_")
            call = block2.group("call").strip()
            return [f"{indent}{target}, err = {call}", f"{indent}if err != nil:"], index + 1

        # 6) iferr _ : الفشل يُهمل
        ignore = re.match(r"^(?P<indent>\s*)(?:(?P<target>[\w·, ]+?)\s*=\s*)?(?P<call>.+?)\s+iferr\s+_\s*$", code)
        if ignore and " iferr " in masked:
            self.changes += 1
            written = ignore.group("target")
            call = ignore.group("call").strip()
            names = f"{clean_target(written)}, _" if written else "_"
            return [f"{indent}{names} = {call}" + (" " + comment.strip() if comment else "")], index + 1

        # 7) iferr بقيمة بديلة
        fallback = re.match(r"^(?P<indent>\s*)(?P<target>[\w·\.\[\]]+)\s*=\s*(?P<call>.+?)\s+iferr\s+(?P<value>.+)$",
                            code)
        if fallback and " iferr " in masked and not re.search(r"\btry\b", masked) \
                and (whole_call(fallback.group("call")) or "(" not in fallback.group("call")):
            self.changes += 1
            target, call, value = (fallback.group(x).strip() for x in ("target", "call", "value"))
            target = clean_target(target)
            value, tail = split_fallback(value)
            value = (value + tail).strip() if tail.strip() else value.strip()
            if optional_expr(call, self.optional_funcs):             # قيمة اختيارية لا خطأ: فحص «== nil»
                return [f"{indent}{target} = {call}", f"{indent}if {target} == nil:",
                        f"{indent}    {target} = {value}"], index + 1
            return [f"{indent}{target}, err = {call}",
                    f"{indent}if err != nil:",
                    f"{indent}    {target} = {value}"], index + 1

        # 8) return try f(...)
        ret_try = re.match(r"^(\s*)return\s+try\s+(.+)$", code)
        if ret_try and whole_call(ret_try.group(2)):
            self.changes += 1
            call = ret_try.group(2).strip()
            if self.value_type() == "void":
                return [f"{indent}err = {call}"] + self.propagate(indent) + [f"{indent}return nil"], index + 1
            return ([f"{indent}value, err = {call}"] + self.propagate(indent)
                    + [f"{indent}return value, nil"]), index + 1

        # 9) x = try f(...)   /   a, b = try f(...)   /   try f(...)
        assign_try = re.match(r"^(\s*)(?:(?P<target>[\w·, \.\[\]]+?)\s*=\s*)?try\s+(?P<call>.+)$", code)
        if assign_try and re.search(r"\btry\b", masked) and whole_call(assign_try.group("call")):
            self.changes += 1
            target = clean_target(assign_try.group("target") or "")
            call = assign_try.group("call").strip()
            if target:
                names = f"{target}, err"
            else:                               # جملة وحدها: قيمة الدالة تُهمل صراحةً إن كانت لها قيمة
                names = "_, err" if self.fallible_funcs.get(call_name(call) or "", False) else "err"
            lines = [f"{indent}{names} = {call}" + (" " + comment.strip() if comment else "")]
            return lines + self.propagate(indent), index + 1

        # 10) try/iferr داخل تعبير: تُرفع إلى سطور قبله (الأعمق أولاً)
        if re.search(r"\btry\b", masked) or re.search(r"\biferr\b", masked):
            hoisted = self.hoist(code, indent, index + 1)
            if hoisted is not None:
                prelude, rest = hoisted
                self.changes += 1
                ret_left = re.match(r"^(\s*)return\s+(.+)$", rest)
                if ret_left and self.fails() and self.value_type() != "void" \
                        and not re.search(r",\s*nil\s*$", ret_left.group(2)):
                    rest = f"{ret_left.group(1)}return {ret_left.group(2).strip()}, nil"
                return prelude + [rest + (" " + comment.strip() if comment else "")], index + 1

        # 11) return قيمة في دالة قد تفشل
        if self.fails():
            ret_plain = re.match(r"^(\s*)return\s*(.*)$", code)
            if ret_plain:
                value = ret_plain.group(2).strip()
                if value.startswith("error.") or value in ("err", "nil") \
                        or re.search(r"\blast_error\s*\(|\bwith\b|\bfrom\b", value):
                    return [line], index + 1          # خطأ يُرجع كما هو
                if not value:
                    self.changes += 1
                    return [f"{indent}return nil" + (" " + comment.strip() if comment else "")], index + 1
                if self.value_type() == "void":
                    return [line], index + 1
                self.changes += 1
                return [f"{indent}return {value}, nil" + (" " + comment.strip() if comment else "")], index + 1
        return [line], index + 1

    # «نداء(...)» بأقواس متداخلة إلى مستويين: والأعمق (الأيمن) يُرفع أولاً
    INNER_CALL = (r"[\w\.·]+(?:\[[^\[\]]*\])*"              # اسم، وقد يُفهرس: table["ا"](7)
                  r"\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)")

    def hoist(self, code, indent, line_no):
        """
        يرفع كل «try نداء» و«نداء iferr بديل» داخل التعبير إلى سطور قبله، ويرجع (السطور، السطر
        الباقي) أو None إن لم يعرف الصيغة.
        """
        prelude, text = [], code
        while True:
            m = None                            # الأعمق أولاً: آخر «iferr»
            for candidate in re.finditer(
                    rf"(?P<call>{self.INNER_CALL}|[\w·]+(?:\.[\w·]+|\[[^\[\]]*\])+)\s+iferr\s+", text):
                m = candidate
            if m is not None:
                self.temps += 1
                name = f"value{self.temps}" if self.temps > 1 else "value"
                fallback, tail = split_fallback(text[m.end():])
                if optional_expr(m.group("call"), self.optional_funcs):
                    prelude += [f"{indent}{name} = {m.group('call')}", f"{indent}if {name} == nil:",
                                f"{indent}    {name} = {fallback.strip()}"]
                else:
                    prelude.append(f"{indent}{name}, err = {m.group('call')}")
                    prelude += [f"{indent}if err != nil:", f"{indent}    {name} = {fallback.strip()}"]
                text = text[:m.start()] + name + tail
                continue
            m = None                            # الأعمق أولاً: آخر «try» ينطبق عليه نداء بلا أقواس متداخلة
            for candidate in re.finditer(rf"\btry\s+(?P<call>{self.INNER_CALL})", text):
                m = candidate
            if m is not None:
                self.temps += 1
                name = f"value{self.temps}" if self.temps > 1 else "value"
                prelude.append(f"{indent}{name}, err = {m.group('call')}")
                if self.fails():
                    prelude += self.propagate(indent)
                else:
                    prelude += [f"{indent}if err != nil:",
                                f"{indent}    panic(\"unhandled error: \" + error_name(err))"]
                text = text[:m.start()] + name + text[m.end():]
                continue
            break
        if not prelude:
            return None
        if re.search(r"\btry\b|\biferr\b", mask_strings(text)):
            self.note(line_no, "a 'try'/'iferr' shape that was not recognised: left as it is")
            return None
        return prelude, text.rstrip()

    def take_block(self, index, base_indent):
        """أسطر الكتلة التي تلي السطر index (أعمق مسافةً)، و(الأسطر، أول سطر بعدها)."""
        body, j = [], index + 1
        while j < len(self.lines):
            line = self.lines[j]
            if line.strip() and indent_of(line) <= base_indent:
                break
            body.append(line)
            j += 1
        while body and not body[-1].strip():        # الأسطر الفارغة في آخرها ليست منها
            body.pop()
            j -= 1
        return body, j

    STATEMENT_START = ("print", "return", "stop", "skip", "if", "for", "while", "match", "case",
                       "closure", "free", "append", "remove", "insert", "panic", "err", "_")

    def block_with_fallback(self, body, target, line_no):
        """
        كتلة «iferr اسم:» في 0.18 آخرُ تعبيرٍ فيها هو القيمة البديلة. في 0.19 تصير إسناداً صريحاً
        إلى الهدف، وما ليس تعبيراً يبقى كما هو.
        """
        if not body or target == "_":
            return body
        last = body[-1]
        text = last.strip()
        masked = mask_strings(text)
        looks_statement = (text.endswith(":") or "=" in masked.split("(")[0]
                           or any(text.startswith(word + " ") or text.startswith(word + "(")
                                  for word in self.STATEMENT_START))
        if looks_statement:
            return body
        self.changes += 1
        indent = " " * indent_of(last)
        self.note(line_no, f"the block's last expression became  {target} = ...  (the 0.18 fallback value)")
        return body[:-1] + [f"{indent}{target} = {text}"]

    def scan_leftovers(self, text):
        """ما بقي من الصيغة القديمة بعد التحويل: يُذكر ليُصلحه إنسان."""
        for number, line in enumerate(text.split("\n"), 1):
            if line.strip().startswith(LINE_COMMENT):
                continue
            masked = mask_strings(line)
            for word, what in (("try", "'try' inside an expression"),
                               ("iferr", "'iferr' inside an expression"),
                               ("err_closure", "err_closure")):
                if re.search(rf"\b{word}\b", masked):
                    self.note(number, f"{what}: left as it is")
            if re.search(r"\)\s*!(?!=)", masked) or re.search(r"\s!\{", masked):
                self.note(number, "a '!T' return type that was not recognised")

    def convert_doc(self, line):
        """مثال في تعليق: الصيغة القديمة تصير الجديدة، وصيغة «لكل ... في جرّب» تصير خطوتين."""
        text = line
        # for x in try f(...):  ->  items, err = f(...)   then   for x in items:
        text = re.sub(r"for\s+(\w+)\s+in\s+try\s+([\w\.]+\([^)]*\)):?",
                      r"items, err = \2   then   for \1 in items:", text)
        text = re.sub(r"(\w[\w\.]*)(?:\s+\w[\w\[\], ]*?)?\s*=\s*try\s+([\w\.]+\([^)]*\))",
                      r"\1, err = \2", text)
        text = re.sub(r"\btry\s+([\w\.]+\([^)]*\))", r"err = \1", text)
        text = re.sub(r"([\w\.]+\([^)]*\))\s+iferr\s+(\S+)",
                      r"\1   (and  if err != nil:  then use \2)", text)
        self.changes += 1
        return text


FENCE = re.compile(r"(```(?:ميم|ميم-مقترح)\n)(.*?)(```)", re.S)


def convert_markdown(path, source):
    """كل مقطع شيفرة ميم في صفحة Markdown يُحوَّل وحده (الكتاب والوثائق)."""
    conv = Converter(path)

    def one(match):
        inner = Converter(path)
        text = inner.convert(match.group(2))
        inner.scan_leftovers(text)
        conv.changes += inner.changes
        conv.notes += inner.notes
        return match.group(1) + text + match.group(3)

    return FENCE.sub(one, source), conv


SOURCE_SUFFIXES = (".me", ".md")


def convert_file(path, destination, check=False, quiet=False):
    if not path.endswith(SOURCE_SUFFIXES):
        print(f"{path}: not a .me or .md file — left alone")
        return 0, []
    with open(path, encoding="utf-8") as f:
        source = f.read()
    if path.endswith(".md"):
        text, conv = convert_markdown(path, source)
    else:
        conv = Converter(path)
        text = conv.convert(source)
        conv.scan_leftovers(text)
    if check:
        if (conv.changes or conv.notes) and not quiet:
            print(f"{path}: {conv.changes} change(s)" + (f", {len(conv.notes)} need a human" if conv.notes else ""))
            for line_no, note in conv.notes:
                print(f"    line {line_no}: {note}")
        return conv
    if destination is None:
        sys.stdout.write(text)
    else:
        with open(destination, "w", encoding="utf-8") as f:
            f.write(text)
        if not quiet and (conv.changes or conv.notes):
            print(f"{path} -> {destination}: {conv.changes} change(s)"
                  + (f", {len(conv.notes)} need a human" if conv.notes else ""))
            for line_no, note in conv.notes:
                print(f"    line {line_no}: {note}")
    return conv


def main():
    parser = argparse.ArgumentParser(description="Convert Meem error handling from 0.18 to 0.19.")
    parser.add_argument("source", help="a .me file, or a directory to walk")
    parser.add_argument("-o", "--out", help="output file")
    parser.add_argument("--in-place", action="store_true", help="rewrite the files in place")
    parser.add_argument("--check", action="store_true", help="report only; change nothing")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    files = []
    if os.path.isdir(args.source):
        for base, dirs, names in os.walk(args.source):
            dirs.sort()
            files += [os.path.join(base, n) for n in sorted(names) if n.endswith((".me", ".md"))]
    else:
        files = [args.source]

    total, needing = 0, []
    for path in files:
        destination = None if args.check else (args.out if args.out else (path if args.in_place else None))
        try:
            conv = convert_file(path, destination, args.check, args.quiet)
        except UnicodeDecodeError:
            print(f"{path}: not UTF-8 — left alone")
            continue
        total += conv.changes
        if conv.notes:
            needing.append(path)
    if not args.quiet:
        print(f"\n{len(files)} file(s), {total} change(s)"
              + (f"; {len(needing)} file(s) need a human: " + ", ".join(needing) if needing else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
