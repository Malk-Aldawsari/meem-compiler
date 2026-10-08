# my_compiler/main.py

import json
import os
import sys
import traceback
from .parser import parse_code
from .semantic_analyzer import SemanticAnalyzer
from .codegen import CodeGenerator
from .diagnostics import (
    CompilerError, CompilationFailed, format_warnings, dedupe_diagnostics, PHASE_INTERNAL,
    SEVERITY_ERROR,
)
from .language import describe_language, format_language_text

# رموز الخروج (يعتمد عليها المحرر للتمييز بين الحالات دون تحليل النص)
EXIT_OK = 0
EXIT_INTERNAL_ERROR = 1     # خطأ داخلي في المجمّع، أو استخدام خاطئ لسطر الأوامر (ملف غير موجود)
EXIT_COMPILE_ERROR = 2      # أخطاء لفظية/نحوية/دلالية: لم يُنفَّذ شيء من البرنامج
EXIT_RUNTIME_ERROR = 3      # خطأ تشغيل من الكود المولَّد (يخرج به البرنامج نفسه)

RECURSION_LIMIT = 40000


def use_utf8_streams():
    """المخرجات UTF-8 دائماً، لا بحسب إعدادات النظام (مهم على ويندوز وعند التوجيه إلى أنبوب)."""
    for stream in (sys.stdout, sys.stderr, sys.stdin):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


USAGE = """خطأ: يرجى تحديد الملف المصدر. مثال:
  python -m my_compiler الرئيسي.م

خيارات اختيارية:
  --debug      عرض التفاصيل الكاملة (Traceback) عند حدوث خطأ داخلي
  --emit-ir    حفظ كود LLVM IR الوسيط في ملف بجانب المصدر (امتداده .ll)
  --full-buffered  عدم تفريغ المخرجات عند كل سطر حين تُوجَّه إلى ملف أو أنبوب (أسرع قليلاً للمخرجات الضخمة)
  --wrap-overflow   التفاف ناتج + و - و * عند تجاوز حدود 64 بت، بدل إيقاف البرنامج بخطأ تشغيل (الافتراضي)
  --debug-mem       كشف أخطاء المؤشرات وقت التشغيل: التحرير المزدوج، الاستعمال بعد التحرير، وتقرير بما لم يُحرَّر
  --strict     معاملة كل تحذير كخطأ يمنع التنفيذ
  --fix        كتابة نسخة من الملف بالصيغ الجديدة بدل القديمة في ملف مجاور (اسم_مصحح.م)؛ الأصل لا يُمسّ
  --check      فحص الملف (لفظياً ونحوياً ودلالياً) دون تنفيذه؛ رمز الخروج 0 إن خلا من الأخطاء و2 إن وُجدت
  --stdin      مع --check: قراءة الكود من الإدخال القياسي (اسم الملف يُستخدم للعرض فقط)
  --json       مع --check أو --list-keywords: خرج منظّم JSON بدل النص

أو بلا ملف:
  python -m my_compiler --list-keywords [--json]
               عرض كلمات اللغة وأنواعها وقيمها الثابتة ودوالها المدمجة ومعاملاتها"""


def as_errors(warnings):
    """--strict: كل تحذير يصير خطأً يمنع التنفيذ (بالرسالة والموضع نفسيهما)."""
    return [
        CompilerError(
            w.message, w.line, w.column, w.source_code, kind=w.kind, hint=w.hint, length=w.length,
            severity=SEVERITY_ERROR, notes=list(w.notes) + ["تحذير يُعامل كخطأ بسبب الخيار --strict"],
        )
        for w in warnings
    ]


def fix_file(source_file, code_text):
    """--fix: يكتب نسخة بالصيغ الجديدة في ملف مجاور (اسم_مصحح.م) ولا يمسّ الأصل."""
    from .fixer import fix_source, remaining_warnings
    try:
        fixed, applied, skipped = fix_source(code_text)
    except CompilationFailed as e:
        print(e)
        print("\nلم يُكتب شيء: --fix يعمل على برنامج بلا أخطاء؛ أصلح الأخطاء أعلاه أولاً.")
        return EXIT_COMPILE_ERROR
    except CompilerError as e:
        print(e.attach_source(code_text))
        print("\nلم يُكتب شيء: --fix يعمل على برنامج بلا أخطاء؛ أصلح الخطأ أعلاه أولاً.")
        return EXIT_COMPILE_ERROR

    name = os.path.basename(source_file)
    if not applied and not skipped:
        print(f"{name}: لا صيغ قديمة فيه، لا حاجة لإصلاح.")
        return EXIT_OK
    for item in applied:
        print(f"  أُصلح  {item}")
    for item in skipped:
        print(f"  تُرك   {item}")
    if not applied:
        print(f"{name}: لم يُكتب ملف (لا إصلاح آلي ممكن).")
        return EXIT_OK

    stem, ext = os.path.splitext(source_file)
    target = f"{stem}_مصحح{ext}"
    with open(target, "w", encoding="utf-8") as f:
        f.write(fixed)
    left = remaining_warnings(fixed)
    status = "تعذّر فحص الملف الناتج" if left is None else (
        "بلا تحذيرات" if not left else f"بقي فيه {len(left)} تحذير(ات)")
    print(f"{name}: {len(applied)} إصلاح(ات) كُتبت في {os.path.basename(target)} ({status}). الأصل لم يُمسّ.")
    return EXIT_OK


def too_deep_error(code_text):
    """شبكة أمان: برنامج تجاوز عمق ما تتحمله مراحل المجمّع العودية دون أن يلتقطه حدّ المحلل النحوي."""
    return CompilerError(
        "البرنامج أعقد مما يدعمه المجمّع (تداخل عميق جداً في التعابير أو الكتل)",
        source_code=code_text, kind="نحوي",
        hint="قسّم التعابير الطويلة على عدة جمل، وانقل الكتل المتداخلة إلى دوال.",
    )


def read_source(source_file):
    """يقرأ الملف المصدر؛ ملف ليس بترميز UTF-8 رسالة عربية واضحة لا تتبّع بايثون."""
    with open(source_file, "rb") as f:
        raw = f.read()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as e:
        line = raw.count(b"\n", 0, e.start) + 1
        print(f"\n[خطأ في الملف] سطر {line} - الملف {os.path.basename(source_file)} ليس بترميز UTF-8 "
              f"(بايت غير صالح 0x{raw[e.start]:02x} عند الموضع {e.start})")
        print("  تلميح: احفظ الملف بترميز UTF-8 من المحرر (الملفات المحفوظة بترميز ويندوز العربي "
              "Windows-1256 تحتاج تحويلاً).")
        sys.exit(EXIT_COMPILE_ERROR)


def check_source(code_text, file_name, as_json, strict=False):
    """--check: يحلل الكود دون توليد كود أو تنفيذ، ويرجع رمز الخروج."""
    errors, warnings = [], []
    try:
        ast_nodes = parse_code(code_text)
        errors, warnings = SemanticAnalyzer(code_text).analyze_program(ast_nodes)
    except CompilationFailed as e:
        errors, warnings = e.errors, e.warnings
    except CompilerError as e:
        errors = [e.attach_source(code_text)]
    except RecursionError:
        errors = [too_deep_error(code_text)]
    except Exception as e:          # خطأ داخلي في المجمّع نفسه: يُبلَّغ كتشخيص لا كانهيار
        errors = [CompilerError(
            f"خطأ داخلي في المجمّع أثناء الفحص ({type(e).__name__}): {e}",
            source_code=code_text, kind=PHASE_INTERNAL,
        )]
    errors = dedupe_diagnostics(errors)
    warnings = dedupe_diagnostics(warnings)
    if strict:
        errors, warnings = dedupe_diagnostics(errors + as_errors(warnings)), []

    if as_json:
        diagnostics = sorted(errors + warnings, key=lambda d: (d.line, d.column))
        print(json.dumps({
            "version": 1,
            "ok": not errors,
            "file": os.path.basename(file_name),
            "summary": {"errors": len(errors), "warnings": len(warnings)},
            "diagnostics": [d.to_dict() for d in diagnostics],
        }, ensure_ascii=False))
    elif errors:
        print(CompilationFailed(errors, warnings))
    else:
        if warnings:
            print(format_warnings(warnings), file=sys.stderr)
        print(f"لا توجد أخطاء في {os.path.basename(file_name)}.")
    return EXIT_COMPILE_ERROR if errors else EXIT_OK


def run():
    use_utf8_streams()
    # مراحل المجمّع عودية؛ الحد الافتراضي (1000) يضيق عن تعابير وكتل مقبولة ضمن حدود المحلل النحوي
    sys.setrecursionlimit(RECURSION_LIMIT)
    args = sys.argv[1:]
    debug = "--debug" in args
    emit_ir = "--emit-ir" in args
    line_buffered = "--full-buffered" not in args
    # كشف تجاوز الأعداد مفعّل افتراضياً (--check-overflow مقبول للتوافق ولا أثر له)
    check_overflow = "--wrap-overflow" not in args
    debug_mem = "--debug-mem" in args
    as_json = "--json" in args
    strict = "--strict" in args
    positional = [a for a in args if not a.startswith("--")]

    if "--list-keywords" in args:
        info = describe_language()
        print(json.dumps(info, ensure_ascii=False, indent=2) if as_json else format_language_text(info))
        sys.exit(EXIT_OK)

    if "--check" in args and "--stdin" in args:
        name = positional[0] if positional else "<stdin>"
        sys.exit(check_source(sys.stdin.read(), name, as_json, strict))

    if not positional:
        print(USAGE)
        sys.exit(1)

    source_file = positional[0]

    if not os.path.exists(source_file):
        print(f"خطأ: الملف {source_file} غير موجود!")
        sys.exit(1)

    code_text = read_source(source_file)

    if "--fix" in args:
        sys.exit(fix_file(source_file, code_text))

    if "--check" in args:
        sys.exit(check_source(code_text, source_file, as_json, strict))

    try:
        # 1 + 2. التحليل اللفظي والنحوي (يجمع عدة أخطاء نحوية إن وُجدت)
        ast_nodes = parse_code(code_text)

        # 3. التحليل الدلالي وفحص الأنواع (يجمع كل الأخطاء ثم يعرضها معاً)
        analyzer = SemanticAnalyzer(code_text)
        errors, warnings = analyzer.analyze_program(ast_nodes)
        warnings = dedupe_diagnostics(warnings)
        if strict:
            errors, warnings = errors + as_errors(warnings), []
        if errors:
            raise CompilationFailed(errors, warnings)
        if warnings:
            print(format_warnings(warnings), file=sys.stderr)
            sys.stderr.flush()

        # 4. توليد كود LLVM IR وتنفيذه
        codegen = CodeGenerator(code_text, check_overflow=check_overflow, debug_mem=debug_mem)
        ir_path = os.path.splitext(source_file)[0] + ".ll" if emit_ir else None
        result_code = codegen.compile_and_run(ast_nodes, emit_ir_path=ir_path, line_buffered=line_buffered)
        sys.exit(result_code)

    except CompilationFailed as e:
        print(e)
        sys.exit(EXIT_COMPILE_ERROR)
    except CompilerError as e:
        e.attach_source(code_text)
        print(e)
        if debug and e.__cause__ is not None:
            print("\n--- التفاصيل الكاملة للخطأ الأصلي ---")
            traceback.print_exception(type(e.__cause__), e.__cause__, e.__cause__.__traceback__)
        sys.exit(EXIT_INTERNAL_ERROR if e.kind == PHASE_INTERNAL else EXIT_COMPILE_ERROR)
    except RecursionError:
        print(too_deep_error(code_text))
        sys.exit(EXIT_COMPILE_ERROR)
    except SyntaxError as e:
        print(f"\n[خطأ صيغة] {e}")
        if debug:
            traceback.print_exc()
        sys.exit(EXIT_COMPILE_ERROR)
    except Exception as e:
        print(f"\n[خطأ داخلي في المجمّع] {type(e).__name__}: {e}")
        print("  تلميح: هذا خطأ غير متوقع في المجمّع نفسه؛ شغّل الأمر مع --debug لعرض التفاصيل الكاملة.")
        if debug:
            traceback.print_exc()
        sys.exit(EXIT_INTERNAL_ERROR)

if __name__ == "__main__":
    run()