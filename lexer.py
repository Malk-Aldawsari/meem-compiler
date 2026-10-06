# my_compiler/lexer.py

from .tokens import (
    Token, TOKEN_STRING, TOKEN_CHAR, TOKEN_NUMBER,
    TOKEN_FLOAT, TOKEN_BOOL, TOKEN_NONE, TOKEN_IDENT, TOKEN_OP,
    TOKEN_PUNCT, TOKEN_CONCAT, TOKEN_INDENT, TOKEN_DEDENT, TOKEN_NEWLINE
)

def unescape(text):
    escapes = {
        '\\n': '\n',
        '\\t': '\t',
        '\\\\': '\\',
        "\\'": "'",
        '\\"': '"',
        '\\0': '\0',
    }
    for k, v in escapes.items():
        text = text.replace(k, v)
    return text

def tokenize(code):
    tokens = []
    lines = code.splitlines()
    indent_stack = [0]

    for line_num, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        indent = 0
        for ch in line:
            if ch == ' ':
                indent += 1
            elif ch == '\t':
                indent += 4
            else:
                break

        current_indent = indent_stack[-1]
        if indent > current_indent:
            indent_stack.append(indent)
            tokens.append(Token(TOKEN_INDENT, indent, line=line_num, column=1))
        elif indent < current_indent:
            while indent_stack and indent < indent_stack[-1]:
                indent_stack.pop()
                tokens.append(Token(TOKEN_DEDENT, indent_stack[-1], line=line_num, column=1))
            if not indent_stack or indent != indent_stack[-1]:
                raise SyntaxError(f"خطأ في المسافات البادئة في السطر {line_num}")

        i = 0
        n = len(line)

        while i < n and line[i] in (' ', '\t'):
            i += 1

        start_tokens_count = len(tokens)

        while i < n:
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
                    raise SyntaxError(f"علامة تنصيص مزدوجة غير مغلقة في السطر {line_num}")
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
                    raise SyntaxError(f"علامة تنصيص مفردة غير مغلقة في السطر {line_num}")
                i += 1
                raw_content = unescape(line[start + 1 : i - 1])
                if len(raw_content) != 1:
                    raise SyntaxError(f"الرمز المفرد يجب أن يحتوي على حرف واحد فقط! السطر {line_num}")
                tokens.append(Token(TOKEN_CHAR, raw_content, line=line_num, column=col_num))
                continue

            if i + 1 < n and line[i:i + 2] == "..":
                tokens.append(Token(TOKEN_CONCAT, "..", line=line_num, column=col_num))
                i += 2
                continue

            if i + 1 < n and line[i:i + 2] in ("==", "!=", "<=", ">="):
                tokens.append(Token(TOKEN_OP, line[i:i + 2], line=line_num, column=col_num))
                i += 2
                continue

            if ch in ("+", "-", "*", "/", "(", ")", "!", "<", ">"):
                tokens.append(Token(TOKEN_OP, ch, line=line_num, column=col_num))
                i += 1
                continue

            if ch in ("[", "]", ",", "=", ":", "."):
                tokens.append(Token(TOKEN_PUNCT, ch, line=line_num, column=col_num))
                i += 1
                continue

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
                and line[i] not in ('"', "'", "+", "-", "*", "/", "(", ")", "[", "]", ",", "=", ":", "!", "<", ">", "#", ".")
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
                    while (i < n and not line[i].isspace() and line[i] not in ('"', "'", "+", "-", "*", "/", "(", ")", "[", "]", ",", "=", ":", "!", "<", ">", "#", ".")):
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

        if len(tokens) > start_tokens_count:
            tokens.append(Token(TOKEN_NEWLINE, "\n", line=line_num, column=len(line) + 1))

    while len(indent_stack) > 1:
        indent_stack.pop()
        tokens.append(Token(TOKEN_DEDENT, indent_stack[-1], line=len(lines), column=1))

    return tokens