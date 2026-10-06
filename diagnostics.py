# my_compiler/diagnostics.py

class CompilerError(Exception):
    def __init__(self, message: str, line: int = 0, column: int = 0, source_code: str = ""):
        self.message = message
        self.line = line
        self.column = column
        self.source_code = source_code
        super().__init__(self.format_error())

    def format_error(self) -> str:
        lines = self.source_code.splitlines() if self.source_code else []
        if 1 <= self.line <= len(lines):
            line_str = lines[self.line - 1]
            col_pos = max(0, self.column - 1)
            pointer = " " * col_pos + "^"
            return f"\n[خطأ دلالي] سطر {self.line}:{self.column} - {self.message}\n  {line_str}\n  {pointer}"
        return f"\n[خطأ دلالي] سطر {self.line}:{self.column} - {self.message}"