# my_compiler/lexer.py

from .tokens import (
    Token, TOKEN_STRING, TOKEN_CHAR, TOKEN_NUMBER,
    TOKEN_FLOAT, TOKEN_BOOL, TOKEN_NONE, TOKEN_IDENT, TOKEN_OP,
    TOKEN_PUNCT, TOKEN_INDENT, TOKEN_DEDENT, TOKEN_NEWLINE
)
from .diagnostics import CompilerError, PHASE_LEXICAL

_ESCAPES = {
    'n': '\n',
    't': '\t',
    '\\': '\\',
    "'": "'",
    '"': '"',
    '0': '\0',
}

# رموز غير مدعومة في اللغة، مع تلميح مناسب لكل منها
UNSUPPORTED_CHARS = {
    ";": "لا حاجة للفاصلة المنقوطة ';' — اكتب كل جملة في سطر مستقل.",
    "؛": "الفاصلة المنقوطة العربية غير مدعومة — اكتب كل جملة في سطر مستقل.",
    "،": "استخدم الفاصلة اللاتينية ',' للفصل بين العناصر.",
    "؟": "علامة الاستفهام العربية غير مدعومة في الكود.",
    "?": "علامة '?' غير مدعومة في الكود.",
    "@": "الرمز '@' غير مدعوم في الكود.",
    "$": "الرمز '$' غير مدعوم في الكود.",
    "\\": "الشرطة المائلة العكسية '\\' لا تُستخدم إلا داخل النصوص.",
}

# جداول الرموز: يعمل بها المحلل اللفظي نفسه، ويقرؤها language.py لوصف اللغة للمحرر
ASSIGN_OPERATORS = ("+=", "-=", "*=", "/=", "%=")
COMPARE_OPERATORS = ("==", "!=", "<=", ">=")
REMOVED_CONCAT_OPERATOR = ".."      # أُلغي في 0.5.0: استعماله خطأ لفظي برسالة ترشد إلى البديل
SINGLE_OPERATORS = ("+", "-", "*", "/", "%", "(", ")", "!", "<", ">")
# عمليات البتات (0.7.0، القرار 6): على عدد بالمتمم الثنائي في 64 بتاً، وتلتف دائماً
BIT_OPERATORS = ("&", "|", "^", "~")
SHIFT_OPERATORS = ("<<", ">>")
PUNCTUATION = ("[", "]", "{", "}", ",", "=", ":", ".")
# التبويب يساوي هذا العدد من المسافات عند حساب المسافة البادئة
TAB_WIDTH = 4

# الأحرف التي تنهي الاسم (المعرّف)
IDENT_STOP = (
    '"', "'", "+", "-", "*", "/", "(", ")", "[", "]", "{", "}",
    ",", "=", ":", "!", "<", ">", "#", ".", "%",
) + BIT_OPERATORS + tuple(UNSUPPORTED_CHARS.keys())


def unescape(text):
    """معالجة تسلسلات الهروب في مرور واحد (حتى لا يتداخل \\\\n مع \\n)."""
    out = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == '\\' and i + 1 < n and text[i + 1] in _ESCAPES:
            out.append(_ESCAPES[text[i + 1]])
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def tokenize(code):
    code = code.lstrip("﻿")
    tokens = []
    lines = code.splitlines()
    indent_stack = [0]

    def lex_error(message, line_num, column, hint=None, length=1):
        return CompilerError(
            message, line_num, column, code,
            kind=PHASE_LEXICAL, hint=hint, length=length,
        )

    for line_num, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        indent = 0
        for ch in line:
            if ch == ' ':
                indent += 1
            elif ch == '\t':
                indent += TAB_WIDTH
            else:
                break

        current_indent = indent_stack[-1]
        if indent > current_indent:
            indent_stack.append(indent)
            tokens.append(Token(TOKEN_INDENT, indent, line=line_num, column=1))
        elif indent < current_indent:
            open_levels = list(indent_stack)
            while indent_stack and indent < indent_stack[-1]:
                indent_stack.pop()
                tokens.append(Token(TOKEN_DEDENT, indent_stack[-1], line=line_num, column=1))
            if not indent_stack or indent != indent_stack[-1]:
                known = " أو ".join(str(x) for x in reversed(open_levels))
                raise lex_error(
                    f"المسافة البادئة ({indent}) لا تطابق أي مستوى سابق",
                    line_num, 1,
                    hint=f"للعودة إلى كتلة سابقة استخدم نفس عدد مسافاتها تماماً (المستويات المفتوحة الآن: {known}).",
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

            if ch == '#':
                break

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
                        "علامة تنصيص مزدوجة غير مغلقة",
                        line_num, col_num,
                        hint='أضف " في نهاية النص.',
                        length=n - start,
                    )
                i += 1
                tokens.append(Token(TOKEN_STRING, unescape(line[start + 1 : i - 1]), line=line_num, column=col_num))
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
                        "علامة تنصيص مفردة غير مغلقة",
                        line_num, col_num,
                        hint="أضف ' في نهاية الرمز.",
                        length=n - start,
                    )
                i += 1
                raw_content = unescape(line[start + 1 : i - 1])
                if len(raw_content) != 1:
                    raise lex_error(
                        "الرمز المفرد يجب أن يحتوي على حرف واحد فقط",
                        line_num, col_num,
                        hint='للنصوص الأطول من حرف استخدم علامات التنصيص المزدوجة "..." بدلاً من \'...\'.',
                        length=i - start,
                    )
                tokens.append(Token(TOKEN_CHAR, raw_content, line=line_num, column=col_num))
                continue

            if i + 1 < n and line[i:i + 2] == REMOVED_CONCAT_OPERATOR:
                raise lex_error(
                    "العامل '..' أُلغي من اللغة: استخدم \"+\" بين نصين، أو الفاصلة داخل اطبع",
                    line_num, col_num,
                    hint='"العدد " + نص(5)   أو   اطبع("العدد ", 5)',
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
                i += 1
                continue

            if ch in PUNCTUATION:
                tokens.append(Token(TOKEN_PUNCT, ch, line=line_num, column=col_num))
                i += 1
                continue

            if ch in UNSUPPORTED_CHARS:
                raise lex_error(
                    f"الرمز '{ch}' غير مدعوم",
                    line_num, col_num,
                    hint=UNSUPPORTED_CHARS[ch],
                )

            if ch.isdigit():
                start = i
                while i < n and line[i].isdigit():
                    i += 1
                if i < n and line[i] == "." and (i + 1 >= n or line[i + 1] != "."):
                    i += 1
                    while i < n and line[i].isdigit():
                        i += 1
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
            if ident:
                if ident == "صواب":
                    tokens.append(Token(TOKEN_BOOL, True, line=line_num, column=col_num))
                elif ident == "خطاء":
                    tokens.append(Token(TOKEN_BOOL, False, line=line_num, column=col_num))
                elif ident == "لاشيء":
                    tokens.append(Token(TOKEN_NONE, None, line=line_num, column=col_num))
                elif ident == "غير":
                    saved_i = i
                    while i < n and line[i] in (' ', '\t'):
                        i += 1
                    next_start = i
                    while (i < n and not line[i].isspace() and line[i] not in IDENT_STOP):
                        i += 1
                    if line[next_start:i] == "ذلك":
                        tokens.append(Token(TOKEN_IDENT, "غير ذلك", line=line_num, column=col_num))
                    else:
                        i = saved_i
                        tokens.append(Token(TOKEN_IDENT, "غير", line=line_num, column=col_num))
                elif ident in ("إذا", "اذا"):
                    tokens.append(Token(TOKEN_IDENT, "اذا", line=line_num, column=col_num))
                else:
                    tokens.append(Token(TOKEN_IDENT, ident, line=line_num, column=col_num))
            else:
                i += 1

        if len(tokens) > ended:
            tokens[-1].end = i + 1
        if len(tokens) > start_tokens_count:
            tokens.append(Token(TOKEN_NEWLINE, "\n", line=line_num, column=len(line) + 1))

    while len(indent_stack) > 1:
        indent_stack.pop()
        tokens.append(Token(TOKEN_DEDENT, indent_stack[-1], line=len(lines), column=1))

    return tokens