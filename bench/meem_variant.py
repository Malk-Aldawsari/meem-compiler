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
  nooverflow بلا فحص تجاوز الحساب وحده (الحدود باقية).
  norcline  بلا كتابة سطر المصدر (@_rc_line) في كل جملة.
  tailcall  بلا 'notail' على النداءات (فيجوز للتحسين تحويل العودية الذيلية حلقة).
  nodepth   بلا عدّاد عمق العودية ولا فحصه.
(أُزيل norc وcountrc: كانا يقيسان العدّ المرجعي، وقد أُزيل من اللغة في 0.7.0 — docs/refcount.md.)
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

if VARIANT & {"norcline", "tailcall"}:
    # تحويلات على نص IR للقياس: حذف كتابة سطر المصدر في كل جملة، وإلغاء notail عن النداءات
    import re as _re
    _previous = binding.parse_assembly

    def parse_transformed(text, *args, **kwargs):
        if "norcline" in VARIANT:
            text = _re.sub(r'^\s*store i32 \d+, i32\* @"_rc_line"\n', "", text, flags=_re.M)
            text = _re.sub(r'^\s*store i8\* [^\n]*, i8\*\* @"_rc_file"\n', "", text, flags=_re.M)
        if "tailcall" in VARIANT:
            text = text.replace("notail call", "call")
        return _previous(text, *args, **kwargs)

    binding.parse_assembly = parse_transformed

if "nobounds" in VARIANT:
    codegen.CodeGenerator.emit_bounds_check = lambda self, idx_val, count_i64, node: None

if "nooverflow" in VARIANT:
    # بلا فحص تجاوز الحساب وحده، والحدود باقية (--fast يطفئ الاثنين معاً فلا يفصل السببين)
    original_codegen_init = codegen.CodeGenerator.__init__

    def init_without_overflow(self, *args, **kwargs):
        original_codegen_init(self, *args, **kwargs)
        self.check_overflow = False         # check_bounds يبقى كما ضبطه __init__

    codegen.CodeGenerator.__init__ = init_without_overflow

sys.argv = ["meem"] + sys.argv[1:]
main.run()
