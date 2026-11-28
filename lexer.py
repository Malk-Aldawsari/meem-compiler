# my_compiler/lexer.py

from .tokens import (
    Token, TOKEN_STRING, TOKEN_CHAR, TOKEN_NUMBER,
    TOKEN_FLOAT, TOKEN_BOOL, TOKEN_NONE, TOKEN_IDENT, TOKEN_OP,
    TOKEN_PUNCT, TOKEN_INDENT, TOKEN_DEDENT, TOKEN_NEWLINE
)
from .diagnostics import CompilerError, PHASE_LEXICAL

_ESCAPES = {
    'n': '\n',
    'r': '\r',             # منذ 0.8.0
    't': '\t',
    '\\': '\\',
    "'": "'",
    '"': '"',
    '0': '\0',
}

# رموز غير مدعومة في اللغة، مع تلميح مناسب لكل منها
UNSUPPORTED_CHARS = {
    "#": "a comment is written with // for one line, or /* ... */ for several (the '#' comment was "
         "removed in 0.18.1; '#!' is still read on the first line of the file).",
    ";": "no semicolon ';' is needed — write each statement on its own line.",
    "؛": "the Arabic semicolon '؛' is not supported — write each statement on its own line.",
    "،": "use the ASCII comma ',' to separate items.",
    "؟": "the optional type is written with the ASCII '?': str?   i64?",
    "@": "'@' is not supported in code.",
    "$": "'$' is not supported in code.",
    "\\": "the backslash '\\' is only used inside strings.",
}

# جداول الرموز: يعمل بها المحلل اللفظي نفسه، ويقرؤها language.py لوصف اللغة للمحرر
ASSIGN_OPERATORS = ("+=", "-=", "*=", "/=", "%=")
COMPARE_OPERATORS = ("==", "!=", "<=", ">=")
REMOVED_CONCAT_OPERATOR = ".."      # أُلغي في 0.5.0: استعماله خطأ لفظي برسالة ترشد إلى البديل
SINGLE_OPERATORS = ("+", "-", "*", "/", "%", "(", ")", "!", "<", ">")
# عمليات البتات (0.7.0، القرار 6): على عدد بالمتمم الثنائي في 64 بتاً، وتلتف دائماً
BIT_OPERATORS = ("&", "|", "^", "~")
SHIFT_OPERATORS = ("<<", ">>")
OPTIONAL_MARK = "?"                 # the optional type: str? (since 0.11.0; "؟" until 0.17)
PUNCTUATION = ("[", "]", "{", "}", ",", "=", ":", ".", OPTIONAL_MARK)
# التبويب يساوي هذا العدد من المسافات عند حساب المسافة البادئة
TAB_WIDTH = 4

# الأحرف التي تنهي الاسم (المعرّف)
IDENT_STOP = (
    '"', "'", "+", "-", "*", "/", "(", ")", "[", "]", "{", "}",
    ",", "=", ":", "!", "<", ">", "#", ".", "%", OPTIONAL_MARK,
) + BIT_OPERATORS + tuple(UNSUPPORTED_CHARS.keys())


# صيغ رقمية (منذ 0.8.0): \xHH رقمان ست عشريان و \uHHHH أربعة، ونقطة الترميز هي القيمة (U+00HH أو U+HHHH)
NUMERIC_ESCAPES = {'x': 2, 'u': 4}
_HEX = "0123456789abcdefABCDEF"


# التعليقات (0.18.1): «//» حتى آخر السطر، و«/* */» عبر الأسطر ومتداخلة، و«#!» في أول سطر الملف وحده
LINE_COMMENT = "//"
BLOCK_COMMENT_OPEN = "/*"
BLOCK_COMMENT_CLOSE = "*/"
SHEBANG = "#!"


class CommentError(ValueError):
    """تعليق «/*» بلا إغلاق: line وcolumn موضع فتحه، ونصّ الرسالة عند رفع الخطأ في tokenize."""
    def __init__(self, hint, line, column, length):
        super().__init__(hint)
        self.hint, self.line, self.column, self.length = hint, line, column, length


def strip_comments(code):
    """
    يُبيّض التعليقات ويُبقي كل حرف آخر في موضعه نفسه (السطر والعمود)، فتشير الرسائل إلى الموضع الصحيح.
    النصوص وحرفيات الأحرف لا تُمسّ: «//» و«/*» داخل التنصيص نصٌّ لا تعليق. و«/*» المتداخلة تُعدّ،
    فلا يُغلق التعليق إلا بعدد «*/» يساوي عدد «/*». و«/*» بلا إغلاق خطأ لفظي يشير إلى موضع فتحه.
    """
    out = []
    i, n = 0, len(code)
    line, column = 1, 1
    opens = []                          # مواضع «/*» المفتوحة: (سطر، عمود)

    if code.startswith(SHEBANG):        # سطر التنفيذ للنظام: ليس شيفرة، ويُقبل في أول سطر الملف وحده
        while i < n and code[i] != "\n":
            out.append(" ")
            i += 1
            column += 1

    while i < n:
        ch = code[i]
        if ch == "\n":
            out.append(ch)
            i += 1
            line, column = line + 1, 1
            continue
        if opens:                       # داخل تعليق كتلة: كل شيء فراغ، ويُعدّ الفتح والإغلاق
            if code.startswith(BLOCK_COMMENT_OPEN, i):
                opens.append((line, column))
            elif code.startswith(BLOCK_COMMENT_CLOSE, i):
                opens.pop()
            else:
                out.append(" ")
                i += 1
                column += 1
                continue
            out.append("  ")
            i += 2
            column += 2
            continue
        if ch in ('"', "'"):            # نص أو حرف: يُنقل كما هو حتى علامته المقابلة أو آخر السطر
            out.append(ch)
            i += 1
            column += 1
            while i < n and code[i] not in (ch, "\n"):
                step = 2 if (code[i] == "\\" and i + 1 < n and code[i + 1] != "\n") else 1
                out.append(code[i:i + step])
                i += step
                column += step
            if i < n and code[i] == ch:
                out.append(ch)
                i += 1
                column += 1
            continue
        if code.startswith(LINE_COMMENT, i):
            while i < n and code[i] != "\n":
                out.append(" ")
                i += 1
                column += 1
            continue
        if code.startswith(BLOCK_COMMENT_OPEN, i):
            opens.append((line, column))
            out.append("  ")
            i += 2
            column += 2
            continue
        out.append(ch)
        i += 1
        column += 1

    if opens:
        first_line, first_column = opens[0]
        deep = f" {len(opens)} comments are open here, so it needs {len(opens)} of them." if len(opens) > 1 else ""
        raise CommentError(
            "every /* needs a */ after it, and a /* inside a comment opens a nested comment that needs "
            "its own */ as well." + deep,
            first_line, first_column, 2,
        )
    return "".join(out)


class EscapeError(ValueError):
    """صيغة هروب رقمية غير صحيحة: offset موضعها في النص، وlength طولها."""
    def __init__(self, message, hint, offset, length):
        super().__init__(message)
        self.hint, self.offset, self.length = hint, offset, length


def unescape(text):
    """معالجة تسلسلات الهروب في مرور واحد (حتى لا يتداخل \\\\n مع \\n). صيغة غير معروفة تبقى كما كُتبت."""
    out = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == '\\' and i + 1 < n and text[i + 1] in _ESCAPES:
            out.append(_ESCAPES[text[i + 1]])
            i += 2
            continue
        if ch == '\\' and i + 1 < n and text[i + 1] in NUMERIC_ESCAPES:
            kind, width = text[i + 1], NUMERIC_ESCAPES[text[i + 1]]
            digits = text[i + 2:i + 2 + width]
            form = "\\x41" if kind == "x" else "\\u00e9"
            if len(digits) != width or any(d not in _HEX for d in digits):
                written = next((k for k, d in enumerate(digits) if d not in _HEX), len(digits))
                raise EscapeError(
                    f"the form '\\{kind}' needs {width} hex digits after it",
                    f"like {form}; and for a backslash in the text write \\\\.", i, 2 + written)
            code = int(digits, 16)
            if 0xD800 <= code <= 0xDFFF:
                raise EscapeError(f"'\\u{digits}' is half a surrogate pair, not a character",
                                  "write the character itself in the text, or a code point outside D800 to DFFF.", i, 2 + width)
            out.append(chr(code))
            i += 2 + width
            continue
        out.append(ch)
        i += 1
    return "".join(out)


# القوس المفتوح ← قوس إغلاقه
CLOSING = {"(": ")", "[": "]", "{": "}"}
OPENING = {v: k for k, v in CLOSING.items()}


def tokenize(code):
    code = code.lstrip("﻿")
    try:
        code = strip_comments(code)
    except CommentError as e:
        raise CompilerError("an unclosed '/*' comment", e.line, e.column, code,
                            kind=PHASE_LEXICAL, hint=e.hint, length=e.length) from None
    tokens = []
    lines = code.splitlines()
    indent_stack = [0]
    # الأقواس المفتوحة عبر الأسطر (منذ 0.11.0): ما دام قوس مفتوحاً فنهاية السطر لا تُنهي الجملة، ولا تُعدّ المسافة
    # البادئة في السطر التالي (الضمّ الضمني، 4ب في docs/design-0.11.md). العنصر: (القوس، سطره، عموده)
    open_brackets = []
    pending_newline = []                # نهاية سطر أُجّلت لأن قوساً مفتوح: تُعاد إن لم يكن السطر التالي تكملة
    current_line_indent = [0]           # مسافة السطر الجاري
    bracket_indent = [0]                # مسافة السطر الذي فُتح فيه أول قوس مفتوح

    def lex_error(message, line_num, column, hint=None, length=1):
        return CompilerError(
            message, line_num, column, code,
            kind=PHASE_LEXICAL, hint=hint, length=length,
        )

    def track_bracket(ch, line_num, col_num):
        if ch in CLOSING:
            if not open_brackets:
                bracket_indent[0] = current_line_indent[0]
            open_brackets.append((ch, line_num, col_num))
        elif ch in OPENING and open_brackets:
            if CLOSING[open_brackets[-1][0]] == ch:
                open_brackets.pop()
            else:
                open_brackets.clear()   # لا يطابق: لا ضمّ بعده، ورسالة المحلل النحوي «متوقع ']' لكن وُجد ')'» في سطره
        # قوس إغلاق بلا قوس مفتوح: يُترك للمحلل النحوي ورسالته

    def decode(text, first_column):
        try:
            return unescape(text)
        except EscapeError as e:
            raise lex_error(str(e), line_num, first_column + e.offset, hint=e.hint, length=e.length) from None

    for line_num, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped:                # سطر فارغ، أو سطر صار فراغاً لأنه تعليق: لا رموز ولا مسافة بادئة
            continue

        indent = 0
        for ch in line:
            if ch == ' ':
                indent += 1
            elif ch == '\t':
                indent += TAB_WIDTH
            else:
                break

        current_line_indent[0] = indent
        if open_brackets and not (indent > bracket_indent[0] or stripped[0] in OPENING):
            # قوس مفتوح والسطر ليس تكملة (لا أعمق من سطر القوس ولا يبدأ بقوس إغلاق): القوس منسيّ في الغالب،
            # فالسطر السابق جملة تامة، ويبلّغ المحلل النحوي عن القوس الناقص فيه ويكمل بعده كما قبل 0.11.0
            open_brackets.clear()
            tokens.extend(pending_newline)
        pending_newline.clear()
        current_indent = indent_stack[-1]
        if open_brackets:
            pass                        # سطر يكمل تعبيراً بين قوسين: مسافته البادئة لا معنى لها
        elif indent > current_indent:
            indent_stack.append(indent)
            tokens.append(Token(TOKEN_INDENT, indent, line=line_num, column=1))
        elif indent < current_indent:
            open_levels = list(indent_stack)
            while indent_stack and indent < indent_stack[-1]:
                indent_stack.pop()
                tokens.append(Token(TOKEN_DEDENT, indent_stack[-1], line=line_num, column=1))
            if not indent_stack or indent != indent_stack[-1]:
                known = " or ".join(str(x) for x in reversed(open_levels))
                raise lex_error(
                    f"the indentation ({indent}) does not match any earlier level",
                    line_num, 1,
                    hint=f"to come back to an earlier block use exactly the same number of spaces it has (the levels open now: {known}).",
                    length=max(1, indent),
                )

        i = 0
        n = len(line)

        while i < n and line[i] in (' ', '\t'):
            i += 1

        start_tokens_count = len(tokens)
        ended = len(tokens)             # ما ضُبطت نهايته من رموز هذا السطر

        while i < n:
            if len(tokens) > ended:
                tokens[-1].end = i + 1  # الرمز الذي أُضيف في الدورة السابقة ينتهي حيث وقف المسح
                ended = len(tokens)
            ch = line[i]

            if ch in (' ', '\t'):
                i += 1
                continue

            col_num = i + 1

            if ch == '"':
                start = i
                i += 1
                while i < n and line[i] != '"':
                    if line[i] == "\\" and i + 1 < n:
                        i += 2
                    else:
                        i += 1
                if i >= n:
                    raise lex_error(
                        "an unclosed double quote",
                        line_num, col_num,
                        hint="add a \" at the end of the text.",
                        length=n - start,
                    )
                i += 1
                tokens.append(Token(TOKEN_STRING, decode(line[start + 1 : i - 1], col_num + 1), line=line_num,
                                    column=col_num))
                continue

            if ch == "'":
                start = i
                i += 1
                while i < n and line[i] != "'":
                    if line[i] == "\\" and i + 1 < n:
                        i += 2
                    else:
                        i += 1
                if i >= n:
                    raise lex_error(
                        "an unclosed single quote",
                        line_num, col_num,
                        hint="add a ' at the end of the character.",
                        length=n - start,
                    )
                i += 1
                raw_content = decode(line[start + 1 : i - 1], col_num + 1)
                if len(raw_content) != 1:
                    raise lex_error(
                        "a single-quoted character must hold exactly one character",
                        line_num, col_num,
                        hint="for text longer than one character use double quotes \"...\" instead of '...'.",
                        length=i - start,
                    )
                tokens.append(Token(TOKEN_CHAR, raw_content, line=line_num, column=col_num))
                continue

            if line[i:i + 3] == "...":
                raise lex_error(
                    "'...' (a variable number of arguments) is not supported: Meem has no variadic functions, and neither does an \"extern\" declaration",
                    line_num, col_num,
                    hint="to print many values: print(a, \" \", b); and for a variadic C function (printf): write a wrapper in C with a fixed number of parameters and declare that",
                    length=3,
                )

            if i + 1 < n and line[i:i + 2] == REMOVED_CONCAT_OPERATOR:
                raise lex_error(
                    "the '..' operator was removed from the language: use \"+\" between two strings, or a comma inside print",
                    line_num, col_num,
                    hint="\"the number \" + str(5) or print(\"the number \", 5)",
                    length=2,
                )

            if i + 1 < n and line[i:i + 2] in SHIFT_OPERATORS + COMPARE_OPERATORS:
                tokens.append(Token(TOKEN_OP, line[i:i + 2], line=line_num, column=col_num))
                i += 2
                continue

            if i + 1 < n and line[i:i + 2] in ASSIGN_OPERATORS:
                tokens.append(Token(TOKEN_PUNCT, line[i:i + 2], line=line_num, column=col_num))
                i += 2
                continue

            if ch in SINGLE_OPERATORS or ch in BIT_OPERATORS:
                tokens.append(Token(TOKEN_OP, ch, line=line_num, column=col_num))
                track_bracket(ch, line_num, col_num)
                i += 1
                continue

            if ch in PUNCTUATION:
                tokens.append(Token(TOKEN_PUNCT, ch, line=line_num, column=col_num))
                track_bracket(ch, line_num, col_num)
                i += 1
                continue

            if ch in UNSUPPORTED_CHARS:
                raise lex_error(
                    f"the character '{ch}' is not supported",
                    line_num, col_num,
                    hint=UNSUPPORTED_CHARS[ch],
                )

            if ch == "0" and i + 1 < n and line[i + 1] in "xXbB":
                # الحرفية السداسية 0xFF والثنائية 0b1010 (0.14.0، design-types-survey القرار 5): عدد صحيح كالعشرية،
                # يأخذ النوع المطلوب ويُفحص مداه. الأرقام لاتينية: a-f وA-F للسداسية، و0 و1 للثنائية
                start = i
                base, digits = (16, "0123456789abcdefABCDEF") if line[i + 1] in "xX" else (2, "01")
                i += 2
                while i < n and line[i] in digits:
                    i += 1
                if i == start + 2 or (i < n and (line[i].isalnum() or line[i] == "_")):
                    end = i
                    while end < n and (line[end].isalnum() or line[end] == "_"):
                        end += 1
                    kind = "hexadecimal" if base == 16 else "binary"
                    allowed = "0-9 and a-f" if base == 16 else "0 and 1"
                    raise lex_error(
                        f"the {kind} literal '{line[start:end]}' is incomplete or holds something that is not one of its digits",
                        line_num, col_num,
                        hint=f"the literal's digits {kind} {allowed} after {line[start:start + 2]}, like "
                             + ("0xFF8800." if base == 16 else "0b1010."),
                    )
                tokens.append(Token(TOKEN_NUMBER, int(line[start + 2:i], base), line=line_num, column=col_num))
                continue

            if ch.isdecimal():
                start = i
                while i < n and line[i].isdecimal():
                    i += 1
                is_float = False
                if i < n and line[i] == "." and (i + 1 >= n or line[i + 1] != "."):
                    is_float = True
                    i += 1
                    while i < n and line[i].isdecimal():
                        i += 1
                # الأُسّ (0.12.0): 1.5e10، 6.674e-11، 2E3؛ والحرفية بأُسّ كسر دائماً
                exponent = i
                if exponent < n and line[exponent] in "eE":
                    exponent += 1
                    if exponent < n and line[exponent] in "+-":
                        exponent += 1
                    if exponent < n and line[exponent].isdecimal():
                        while exponent < n and line[exponent].isdecimal():
                            exponent += 1
                        i, is_float = exponent, True
                if is_float:
                    tokens.append(Token(TOKEN_FLOAT, float(line[start:i]), line=line_num, column=col_num))
                else:
                    tokens.append(Token(TOKEN_NUMBER, int(line[start:i]), line=line_num, column=col_num))
                continue

            start = i
            while (
                i < n
                and not line[i].isspace()
                and line[i] not in IDENT_STOP
            ):
                i += 1
            ident = line[start:i]
            if ident and not ident.isascii():
                bad = next(c for c in ident if not c.isascii())
                raise lex_error(
                    f"the character '{bad}' is not supported in a name",
                    line_num, col_num + ident.index(bad),
                    hint="names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps "
                         "every letter of every language).",
                    length=len(ident),
                )
            if ident:
                if ident == "true":
                    tokens.append(Token(TOKEN_BOOL, True, line=line_num, column=col_num))
                elif ident == "false":
                    tokens.append(Token(TOKEN_BOOL, False, line=line_num, column=col_num))
                elif ident == "nil":
                    tokens.append(Token(TOKEN_NONE, None, line=line_num, column=col_num))
                else:
                    tokens.append(Token(TOKEN_IDENT, ident, line=line_num, column=col_num))
            else:
                i += 1

        if len(tokens) > ended:
            tokens[-1].end = i + 1
        if len(tokens) > start_tokens_count:
            newline = Token(TOKEN_NEWLINE, "\n", line=line_num, column=len(line) + 1)
            if open_brackets and tokens[-1].type == TOKEN_PUNCT and tokens[-1].value == ":":
                # سطر ينتهي بـ ':' وقوس مفتوح: رأس كتلة نسي قوسه (داله ف( عدد:)، لا تكملة
                open_brackets.clear()
            if open_brackets:
                pending_newline.append(newline)
            else:
                tokens.append(newline)

    if open_brackets:
        bracket, line_num, col_num = open_brackets[0]
        raise lex_error(
            f"the bracket '{bracket}' was opened on line {line_num} and never closed", line_num, col_num,
            hint=f"close it with '{CLOSING[bracket]}'; an expression in brackets runs across lines until it is closed, so everything after it is read inside it.",
        )

    while len(indent_stack) > 1:
        indent_stack.pop()
        tokens.append(Token(TOKEN_DEDENT, indent_stack[-1], line=len(lines), column=1))

    return tokens