# my_compiler/bench/meem_variant.py
"""
مجمّع ميم بتعديل تجريبي واحد أو أكثر، للقياس فقط (docs/performance.md). لا شيء من هذا في المجمّع نفسه:
التعديلات تُطبَّق هنا على دواله وقت التشغيل، ثم يُستدعى كما هو.

    MEEM_VARIANT=o2ir,native python bench/meem_variant.py build برنامج.م -o ناتج

  o2ir      تحسينات LLVM على مستوى IR (مسار O2 الكامل) قبل توليد الكود. المجمّع اليوم لا يشغّلها.
  o1ir      المسار O1.   o3ir  المسار O3.
  mem2reg   SROA وحدها (ترقية المتغيرات من الذاكرة إلى مسجِّلات) ثم تبسيط.
  native    توليد الكود لمعالج هذا الجهاز وميزاته (المجمّع اليوم يولّد لـ x86-64 العام).
  nobounds  بلا فحص حدود الفهرسة.
  nodepth   بلا عدّاد عمق العودية ولا فحصه.
  norc      بلا عدّ مرجعي: لا زيادة ولا نقصان (فلا تحرير: كل قيمة مُدارة تتسرّب). «نسخة افتراضية بلا عدّ».
  countrc   يعدّ عمليات الزيادة والنقصان المنفَّذة فعلاً ويطبعها على stderr عند نهاية الملف المبني.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from llvmlite import ir, binding                                    # noqa: E402
from my_compiler import codegen, runtime_lib, target_os, main      # noqa: E402

VARIANT = set(filter(None, os.environ.get("MEEM_VARIANT", "").split(",")))
I64 = ir.IntType(64)
I32 = ir.IntType(32)

if VARIANT & {"o3ir", "o2ir", "o1ir", "mem2reg", "native"}:
    original_parse = binding.parse_assembly
    original_machine = binding.Target.create_target_machine

    def create_target_machine(self, *args, **kwargs):
        if "native" in VARIANT:
            kwargs.setdefault("cpu", binding.get_host_cpu_name())
            kwargs.setdefault("features", binding.get_host_cpu_features().flatten())
        machine = original_machine(self, *args, **kwargs)
        create_target_machine.last = machine
        return machine

    def parse_assembly(text, *args, **kwargs):
        module = original_parse(text, *args, **kwargs)
        machine = create_target_machine.last
        if "mem2reg" in VARIANT:
            passes = binding.create_new_module_pass_manager()
            passes.add_sroa_pass()
            passes.add_instruction_combine_pass()
            passes.add_simplify_cfg_pass()
            passes.run(module, binding.create_pass_builder(machine, binding.create_pipeline_tuning_options(speed_level=1)))
        level = 3 if "o3ir" in VARIANT else 2 if "o2ir" in VARIANT else 1 if "o1ir" in VARIANT else None
        if level:
            builder = binding.create_pass_builder(machine, binding.create_pipeline_tuning_options(speed_level=level))
            builder.getModulePassManager().run(module, builder)
        return module

    binding.Target.create_target_machine = create_target_machine
    binding.parse_assembly = parse_assembly

if "nodepth" in VARIANT:
    # بلا عدّاد عمق العودية: تُحذف كتاباته من IR النصي ويصير ثابتاً صفراً، فتُطوى قراءاته وفحصه
    import re
    previous_parse = binding.parse_assembly

    def parse_without_depth(text, *args, **kwargs):
        text = re.sub(r'^\s*store i64 [^\n]*, i64\* @"_call_depth"\n', "", text, flags=re.M)
        text = text.replace('@"_call_depth" = internal global i64 0', '@"_call_depth" = internal constant i64 0')
        return previous_parse(text, *args, **kwargs)

    binding.parse_assembly = parse_without_depth

if "nobounds" in VARIANT:
    codegen.CodeGenerator.emit_bounds_check = lambda self, idx_val, count_i64, node: None

if "norc" in VARIANT:
    for name in ("emit_str_retain", "emit_str_release", "emit_box_retain"):
        setattr(runtime_lib, name, lambda cg, b, value: None)
        if hasattr(codegen, name):
            setattr(codegen, name, lambda cg, b, value: None)
    runtime_lib.emit_box_release = lambda cg, b, box, free_fn: None
    if hasattr(codegen, "emit_box_release"):
        codegen.emit_box_release = lambda cg, b, box, free_fn: None

if "countrc" in VARIANT:
    def counter(cg, name):
        cache = cg.__dict__.setdefault("_bench_counters", {})
        if name not in cache:
            cache[name] = ir.GlobalVariable(cg.module, I64, name=f"_bench_{name}")
            cache[name].linkage = "internal"
            cache[name].initializer = I64(0)
        return cache[name]

    def counted(original, name):
        def emit(cg, b, value, *rest):
            slot = counter(cg, name)
            # نص حرفي (خالد) أو لاشيء يُعدّ أيضاً: العملية تُنفَّذ عليه كغيره
            b.store(b.add(b.load(slot), I64(1)), slot)
            return original(cg, b, value, *rest)
        return emit

    for name, kind in (("emit_str_retain", "inc"), ("emit_box_retain", "inc"),
                       ("emit_str_release", "dec"), ("emit_box_release", "dec")):
        wrapped = counted(getattr(runtime_lib, name), kind)
        setattr(runtime_lib, name, wrapped)
        if hasattr(codegen, name):
            setattr(codegen, name, wrapped)

    original_startup = target_os.PosixTarget.emit_startup

    def emit_startup(self, cg, program, line_buffered=True):
        wrapper = ir.Function(cg.module, program.function_type, name="_bench_program")
        b = ir.IRBuilder(wrapper.append_basic_block("entry"))
        result = b.call(program, [])
        text = cg.string_pool.get_global_string_ptr(b, "[عدّ] زيادة %lld، نقصان %lld\n")
        self.flush_output(cg, b)
        self.error_printf(cg, b, [text, b.load(counter(cg, "inc")), b.load(counter(cg, "dec"))])
        b.ret(result)
        return original_startup(self, cg, wrapper, line_buffered)

    target_os.PosixTarget.emit_startup = emit_startup

sys.argv = ["meem"] + sys.argv[1:]
main.run()
