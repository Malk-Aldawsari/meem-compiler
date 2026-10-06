# my_compiler/main.py

import os
import sys
from .parser import parse_code
from .semantic_analyzer import SemanticAnalyzer
from .evaluator import Evaluator
from .diagnostics import CompilerError

def run():
    if len(sys.argv) < 2:
        print("خطأ: يرجى تحديد الملف المصدر. مثال:")
        print("  python -m my_compiler.main الرئيسي.م")
        sys.exit(1)

    source_file = sys.argv[1]

    if not os.path.exists(source_file):
        print(f"خطأ: الملف {source_file} غير موجود!")
        sys.exit(1)

    with open(source_file, "r", encoding="utf-8") as f:
        code_text = f.read()

    try:
        # 1 + 2. التحليل اللفظي والنحوي
        ast_nodes = parse_code(code_text)

        # 3. التحليل الدلالي وفحص الأنواع
        analyzer = SemanticAnalyzer(code_text)
        for node in ast_nodes:
            analyzer.analyze(node)

        # 4. توليد كود LLVM IR وتنفيذه
        evaluator = Evaluator()
        result_code = evaluator.compile_and_run(ast_nodes)
        sys.exit(result_code)

    except CompilerError as e:
        print(e)
        sys.exit(1)
    except SyntaxError as e:
        print(f"\n[خطأ صيغة] {e}")
        sys.exit(1)

if __name__ == "__main__":
    run()