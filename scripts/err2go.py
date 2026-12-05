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

وما لا يحوّله يُترك ويُذكر في التقرير: `err_closure`، و`iferr` في تعبير داخل تعبير، وسطر فيه
`try` مرتين. ونصوص الأمثلة في تعليقات التوثيق تُحدَّث هي أيضاً.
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
        self.path = path
        self.notes = []              # ما يلزمه إنسان
        self.changes = 0

    def note(self, line_no, text):
        self.notes.append((line_no, text))

    # ---------------------------------------------------------------- الأسطر
    def convert(self, source):
        self.lines = source.split("\n")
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

        # 4) iferr بكتلة:  x = f(...) iferr e:
        block = re.match(r"^(?P<indent>\s*)(?:(?P<target>[\w·, ]+?)\s*=\s*)?(?P<call>.+?)\s+iferr\s+(?P<name>\w+):\s*$",
                         code)
        if block and " iferr " in masked:
            self.changes += 1
            target = clean_target(block.group("target") or "_")
            name = block.group("name")
            call = block.group("call").strip()
            return [f"{indent}{target}, {name} = {call}", f"{indent}if {name} != nil:"], index + 1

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
            target = clean_target(ignore.group("target") or "_")
            call = ignore.group("call").strip()
            return [f"{indent}{target}, _ = {call}" + (" " + comment.strip() if comment else "")], index + 1

        # 7) iferr بقيمة بديلة
        fallback = re.match(r"^(?P<indent>\s*)(?P<target>[\w·\.\[\]]+)\s*=\s*(?P<call>.+?)\s+iferr\s+(?P<value>.+)$",
                            code)
        if fallback and " iferr " in masked:
            self.changes += 1
            target, call, value = (fallback.group(x).strip() for x in ("target", "call", "value"))
            target = clean_target(target)
            return [f"{indent}{target}, err = {call}",
                    f"{indent}if err != nil:",
                    f"{indent}    {target} = {value}"], index + 1

        # 8) return try f(...)
        ret_try = re.match(r"^(\s*)return\s+try\s+(.+)$", code)
        if ret_try:
            self.changes += 1
            call = ret_try.group(2).strip()
            if self.value_type() == "void":
                return [f"{indent}err = {call}"] + self.propagate(indent) + [f"{indent}return nil"], index + 1
            return ([f"{indent}value, err = {call}"] + self.propagate(indent)
                    + [f"{indent}return value, nil"]), index + 1

        # 9) x = try f(...)   /   a, b = try f(...)   /   try f(...)
        assign_try = re.match(r"^(\s*)(?:(?P<target>[\w·, \.\[\]]+?)\s*=\s*)?try\s+(?P<call>.+)$", code)
        if assign_try and re.search(r"\btry\b", masked):
            self.changes += 1
            target = clean_target(assign_try.group("target") or "")
            call = assign_try.group("call").strip()
            names = f"{target}, err" if target else "err"
            lines = [f"{indent}{names} = {call}" + (" " + comment.strip() if comment else "")]
            return lines + self.propagate(indent), index + 1

        # 10) try/iferr داخل تعبير: تُرفع إلى سطور قبله (الأعمق أولاً)
        if re.search(r"\btry\b", masked) or re.search(r"\biferr\b", masked):
            hoisted = self.hoist(code, indent, index + 1)
            if hoisted is not None:
                prelude, rest = hoisted
                self.changes += 1
                return prelude + [rest + (" " + comment.strip() if comment else "")], index + 1

        # 11) return قيمة في دالة قد تفشل
        if self.fails():
            ret_plain = re.match(r"^(\s*)return\s*(.*)$", code)
            if ret_plain:
                value = ret_plain.group(2).strip()
                if value.startswith("error.") or value in ("err", "nil") or value.startswith("_os_last_error("):
                    return [line], index + 1          # خطأ يُرجع كما هو
                if not value:
                    self.changes += 1
                    return [f"{indent}return nil" + (" " + comment.strip() if comment else "")], index + 1
                if self.value_type() == "void":
                    return [line], index + 1
                self.changes += 1
                return [f"{indent}return {value}, nil" + (" " + comment.strip() if comment else "")], index + 1
        return [line], index + 1

    # «نداء(...)» بلا أقواس متداخلة: الأعمق في التعبير
    INNER_CALL = r"[\w\.]+\([^()]*\)"

    def hoist(self, code, indent, line_no):
        """
        يرفع كل «try نداء» و«نداء iferr بديل» داخل التعبير إلى سطور قبله، ويرجع (السطور، السطر
        الباقي) أو None إن لم يعرف الصيغة.
        """
        prelude, text, count = [], code, 0
        while True:
            m = re.search(rf"\(?\s*try\s+(?P<call>{self.INNER_CALL})\s*\)?", text)
            if m is not None:
                count += 1
                name = f"value{count}" if count > 1 else "value"
                prelude.append(f"{indent}{name}, err = {m.group('call')}")
                if self.fails():
                    prelude += self.propagate(indent)
                else:
                    prelude += [f"{indent}if err != nil:",
                                f"{indent}    panic(\"unhandled error: \", error_name(err))"]
                text = text[:m.start()] + name + text[m.end():]
                continue
            m = re.search(rf"(?P<call>{self.INNER_CALL})\s+iferr\s+(?P<fb>[^,)]+?)(?P<tail>[,)]|$)", text)
            if m is not None:
                count += 1
                name = f"value{count}" if count > 1 else "value"
                prelude.append(f"{indent}{name}, err = {m.group('call')}")
                prelude += [f"{indent}if err != nil:", f"{indent}    {name} = {m.group('fb').strip()}"]
                text = text[:m.start()] + name + m.group("tail") + text[m.end():]
                continue
            break
        if not prelude:
            return None
        if re.search(r"\btry\b|\biferr\b", mask_strings(text)):
            self.note(line_no, "a 'try'/'iferr' shape that was not recognised: left as it is")
            return None
        return prelude, text.rstrip()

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


def convert_file(path, destination, check=False, quiet=False):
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
