# my_compiler/tokens.py

TOKEN_STRING = "STRING"
TOKEN_CHAR = "CHAR"
TOKEN_NUMBER = "NUMBER"
TOKEN_FLOAT = "FLOAT"
TOKEN_BOOL = "BOOL"
TOKEN_NONE = "NONE"
TOKEN_IDENT = "IDENT"
TOKEN_OP = "OP"
TOKEN_PUNCT = "PUNCT"
TOKEN_CONCAT = "CONCAT"
TOKEN_INDENT = "INDENT"
TOKEN_DEDENT = "DEDENT"
TOKEN_NEWLINE = "NEWLINE"

class Token:
    def __init__(self, type_, value, line=1, column=1):
        self.type = type_
        self.value = value
        self.line = line
        self.column = column
        self.end = None         # العمود بعد آخر حرف من الرمز في سطره (يضبطه المحلل اللفظي)

    def __repr__(self):
        return f"Token({self.type}, {repr(self.value)}, L{self.line}:C{self.column})"