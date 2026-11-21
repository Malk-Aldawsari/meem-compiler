# docs/experiments/types-survey/llvm_probes.py
"""
تجارب على LLVM مباشرة (llvmlite، LLVM 22) لما لا تملكه ميم من الأنواع: هل يولّده LLVM، وبأي كلفة، وما الذي يتعثّر.
كل تجربة IR مكتوب يدوياً بالشكل الذي سيولّده المجمّع، يُحسَّن بـ O2 ويُشغَّل بـ MCJIT في هذه العملية، ويُطبع ناتجه
وعدد تعليمات الآلة للدالة المهمة. لا يمسّ المجمّع.

    ulimit -S -v 2500000; .env/bin/python my_compiler/docs/experiments/types-survey/llvm_probes.py > llvm_results.txt
"""

import ctypes
import re
import sys

import llvmlite.binding as llvm

llvm.initialize_native_target()
llvm.initialize_native_asmprinter()
TARGET = llvm.Target.from_default_triple()
TM = TARGET.create_target_machine(opt=2, codemodel="small")          # للشيفرة المعدودة (كما meem build)
TM_JIT = TARGET.create_target_machine(opt=2)                          # للتشغيل (كما التشغيل المباشر: النموذج الافتراضي)


def compile_ir(ir_text):
    mod = llvm.parse_assembly(ir_text)
    mod.triple = llvm.get_process_triple()
    mod.data_layout = str(TM.target_data)
    mod.verify()
    pb = llvm.create_pass_builder(TM, llvm.create_pipeline_tuning_options(speed_level=2))
    pb.getModulePassManager().run(mod, pb)
    return mod


def asm_of(mod, name):
    """تعليمات الدالة name في الشيفرة المولَّدة (بلا التسميات والتوجيهات)."""
    text = TM.emit_assembly(mod)
    body = text.split(f"{name}:", 1)[1].split(".Lfunc_end", 1)[0]
    lines = [ln.strip() for ln in body.splitlines()]
    return [ln for ln in lines if ln and not ln.startswith((".", "#")) and not re.match(r"^[\w.$]+:", ln)]


ENGINES = []      # تبقى حية حتى الخروج: تحرير محرك وحدته في عملية فيها محركات أخرى أسقط السكربت (SIGSEGV)


def jit(mod):
    engine = llvm.create_mcjit_compiler(mod, TM_JIT)
    ENGINES.append((engine, mod))
    engine.finalize_object()
    engine.run_static_constructors()
    return engine


def section(title):
    print(f"\n=== {title}")


def show_asm(mod, name):
    ins = asm_of(mod, name)
    print(f"  {name}: {len(ins)} talyma: " + " ; ".join(ins[:14]) + (" ..." if len(ins) > 14 else ""))


# ---------------------------------------------------------------- 1. عدد128 وطبيعي128
def exp_int128():
    section("1. i128: الجمع والضرب والقسمة، والطباعة عبر نصفين")
    ir = r"""
define void @mul128(i64 %a, i64 %b, ptr %out) {
  %x = zext i64 %a to i128
  %y = zext i64 %b to i128
  %p = mul i128 %x, %y
  %lo = trunc i128 %p to i64
  %hi.s = lshr i128 %p, 64
  %hi = trunc i128 %hi.s to i64
  store i64 %lo, ptr %out
  %o1 = getelementptr i64, ptr %out, i64 1
  store i64 %hi, ptr %o1
  ret void
}
define i64 @div128(i64 %hi, i64 %lo, i64 %d) {
  %h = zext i64 %hi to i128
  %h2 = shl i128 %h, 64
  %l = zext i64 %lo to i128
  %n = or i128 %h2, %l
  %dd = zext i64 %d to i128
  %q = udiv i128 %n, %dd
  %r = trunc i128 %q to i64
  ret i64 %r
}
define i1 @add_overflows(i64 %ahi, i64 %alo, i64 %bhi, i64 %blo) {
  %a1 = zext i64 %ahi to i128
  %a2 = shl i128 %a1, 64
  %a3 = zext i64 %alo to i128
  %a = or i128 %a2, %a3
  %b1 = zext i64 %bhi to i128
  %b2 = shl i128 %b1, 64
  %b3 = zext i64 %blo to i128
  %b = or i128 %b2, %b3
  %r = call {i128, i1} @llvm.sadd.with.overflow.i128(i128 %a, i128 %b)
  %o = extractvalue {i128, i1} %r, 1
  ret i1 %o
}
declare {i128, i1} @llvm.sadd.with.overflow.i128(i128, i128)
"""
    mod = compile_ir(ir)
    show_asm(mod, "mul128")
    show_asm(mod, "div128")
    show_asm(mod, "add_overflows")
    calls = [ln for ln in asm_of(mod, "div128") if "call" in ln]
    print(f"  div tstday: {calls or 'لا شيء (مضمَّنة)'}")
    try:
        eng = jit(mod)
    except Exception as e:                       # noqa: BLE001
        print(f"  JIT: tadhr alrbt: {e}")
        return
    out = (ctypes.c_uint64 * 2)()
    mul = ctypes.CFUNCTYPE(None, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_void_p)(eng.get_function_address("mul128"))
    mul(2**64 - 1, 2**64 - 1, ctypes.addressof(out))
    print(f"  (2^64-1)^2: عال {out[1]} دان {out[0]}  (المتوقع {((2**64 - 1) ** 2) >> 64} and{((2**64 - 1) ** 2) & (2**64 - 1)})")
    found = llvm.address_of_symbol("__udivti3")
    print(f"  __udivti3 in op JIT before althmyl: {'AlreadyExists' if found else 'not AlreadyExists'}")
    if not found:
        # بلا الرمز تقفز القسمة إلى العنوان 0 (سقوط SIGSEGV في التشغيل الأول لهذا السكربت)؛ يُحمَّل من libgcc_s
        try:
            gcc = ctypes.CDLL("libgcc_s.so.1")
            llvm.add_symbol("__udivti3", ctypes.cast(gcc.__udivti3, ctypes.c_void_p).value)
            print("  حُمّل __udivti3 من libgcc_s.so.1، وأُعيدت الترجمة")
        except OSError as e:
            print(f"  tadhr thmyl libgcc_s: {e}؛ لا تُشغَّل القسمة")
            return
        mod = compile_ir(ir)
        eng = jit(mod)
    div = ctypes.CFUNCTYPE(ctypes.c_uint64, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_uint64)(
        eng.get_function_address("div128"))
    print(f"  (2^64 * 10 + 5) / 3 = {div(10, 5, 3)}  (المتوقع {(10 * 2**64 + 5) // 3 % 2**64})")
    ovf = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_uint64)(
        eng.get_function_address("add_overflows"))
    print(f"  skip i128 (MAX + 1): {ovf(2**63 - 1, 2**64 - 1, 0, 1)}, and(1 + 1): {ovf(0, 1, 0, 1)}")


# ---------------------------------------------------------------- 2. الصف والإرجاع المتعدد
def exp_tuples():
    section("2. الصف: إرجاع هيكل مجهول بالقيمة {i64, i64} و{i64, i1} و{i64 x 4}")
    ir = r"""
define {i64, i64} @divmod(i64 %a, i64 %b) {
  %q = sdiv i64 %a, %b
  %r = srem i64 %a, %b
  %t0 = insertvalue {i64, i64} undef, i64 %q, 0
  %t1 = insertvalue {i64, i64} %t0, i64 %r, 1
  ret {i64, i64} %t1
}
define {i64, i1} @find(ptr %xs, i64 %n, i64 %want) {
entry:
  br label %loop
loop:
  %i = phi i64 [0, %entry], [%i1, %next]
  %done = icmp eq i64 %i, %n
  br i1 %done, label %miss, label %body
body:
  %p = getelementptr i64, ptr %xs, i64 %i
  %v = load i64, ptr %p
  %hit = icmp eq i64 %v, %want
  br i1 %hit, label %found, label %next
next:
  %i1 = add i64 %i, 1
  br label %loop
found:
  %f = insertvalue {i64, i1} {i64 0, i1 true}, i64 %i, 0
  ret {i64, i1} %f
miss:
  ret {i64, i1} {i64 0, i1 false}
}
define {i64, i64, i64, i64} @four(i64 %a) {
  %b = add i64 %a, 1
  %c = add i64 %a, 2
  %d = add i64 %a, 3
  %t0 = insertvalue {i64, i64, i64, i64} undef, i64 %a, 0
  %t1 = insertvalue {i64, i64, i64, i64} %t0, i64 %b, 1
  %t2 = insertvalue {i64, i64, i64, i64} %t1, i64 %c, 2
  %t3 = insertvalue {i64, i64, i64, i64} %t2, i64 %d, 3
  ret {i64, i64, i64, i64} %t3
}
define i64 @use_divmod(i64 %a, i64 %b) {
  %t = call {i64, i64} @divmod(i64 %a, i64 %b)
  %q = extractvalue {i64, i64} %t, 0
  %r = extractvalue {i64, i64} %t, 1
  %s = mul i64 %q, 1000
  %x = add i64 %s, %r
  ret i64 %x
}
define i64 @use_four(i64 %a) {
  %t = call {i64, i64, i64, i64} @four(i64 %a)
  %d = extractvalue {i64, i64, i64, i64} %t, 3
  ret i64 %d
}
"""
    mod = compile_ir(ir)
    for name in ("divmod", "find", "four", "use_divmod"):
        show_asm(mod, name)
    eng = jit(mod)
    use = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_int64, ctypes.c_int64)(eng.get_function_address("use_divmod"))
    print(f"  use_divmod(7, 2) = {use(7, 2)}  (المتوقع 3001)")
    four = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_int64)(eng.get_function_address("use_four"))
    print(f"  use_four(10) = {four(10)}  (المتوقع 13)")

    class DM(ctypes.Structure):
        _fields_ = [("q", ctypes.c_int64), ("r", ctypes.c_int64)]
    dm = ctypes.CFUNCTYPE(DM, ctypes.c_int64, ctypes.c_int64)(eng.get_function_address("divmod"))
    got = dm(-7, 2)
    print(f"  divmod(-7, 2) مستدعاةً من C (ctypes، struct{{int64,int64}}): {got.q} {got.r}  (المتوقع -3 -1)")


# ---------------------------------------------------------------- 3. حقول البتات
def exp_bitfields():
    section("3. حقول البتات: struct { uint8_t kind:3; uint8_t len:5; } قراءةً وكتابةً")
    ir = r"""
define i8 @get_len(i8 %b) {
  %s = lshr i8 %b, 3
  ret i8 %s
}
define i8 @set_len(i8 %b, i8 %v) {
  %keep = and i8 %b, 7
  %m = and i8 %v, 31
  %sh = shl i8 %m, 3
  %r = or i8 %keep, %sh
  ret i8 %r
}
define i1 @set_len_checked(i8 %b, i8 %v, ptr %out) {
  %big = icmp ugt i8 %v, 31
  br i1 %big, label %bad, label %ok
ok:
  %r = call i8 @set_len(i8 %b, i8 %v)
  store i8 %r, ptr %out
  ret i1 true
bad:
  ret i1 false
}
"""
    mod = compile_ir(ir)
    for name in ("get_len", "set_len", "set_len_checked"):
        show_asm(mod, name)
    eng = jit(mod)
    st = ctypes.CFUNCTYPE(ctypes.c_uint8, ctypes.c_uint8, ctypes.c_uint8)(eng.get_function_address("set_len"))
    gt = ctypes.CFUNCTYPE(ctypes.c_uint8, ctypes.c_uint8)(eng.get_function_address("get_len"))

    class BF(ctypes.Structure):
        _fields_ = [("kind", ctypes.c_uint8, 3), ("len", ctypes.c_uint8, 5)]
    c_side = BF(5, 17)
    raw = ctypes.cast(ctypes.pointer(c_side), ctypes.POINTER(ctypes.c_uint8))[0]
    mine = st(5, 17)
    print(f"  tkhtyt C (ctypes) llqyma kind=5 len=17: {raw}, wIR almqtrh: {mine}، ويقرأ len={gt(raw)}"
          f"  ({'يطابق' if raw == mine else 'لا يطابق'} ABI لينكس x86-64)")


# ---------------------------------------------------------------- 4. الاتحاد
def exp_union():
    section("4. الاتحاد: [8 x i8] بمحاذاة 8 يُقرأ i64 أو double، والموسوم {i32, [8 x i8]}")
    ir = r"""
%Val = type { i32, [8 x i8] }
define i64 @bits_of(double %d) {
  %u = alloca i64, align 8
  store double %d, ptr %u, align 8
  %b = load i64, ptr %u, align 8
  ret i64 %b
}
define double @area(ptr %v) {
  %tagp = getelementptr %Val, ptr %v, i32 0, i32 0
  %tag = load i32, ptr %tagp
  %pay = getelementptr %Val, ptr %v, i32 0, i32 1
  switch i32 %tag, label %other [ i32 0, label %int  i32 1, label %flt ]
int:
  %i = load i64, ptr %pay, align 8
  %f = sitofp i64 %i to double
  ret double %f
flt:
  %d = load double, ptr %pay, align 8
  ret double %d
other:
  ret double 0.0
}
"""
    mod = compile_ir(ir)
    show_asm(mod, "bits_of")
    show_asm(mod, "area")
    td = TM.target_data
    val = llvm.parse_assembly(ir).get_struct_type("Val")
    print(f"  حجم الموسوم {{i32, [8 x i8]}}: {td.get_abi_size(val)} byte (tag 4 + hshw 4 + alhmwla 8)")
    eng = jit(mod)
    bits = ctypes.CFUNCTYPE(ctypes.c_uint64, ctypes.c_double)(eng.get_function_address("bits_of"))
    print(f"  bits_of(1.0) = {bits(1.0)} (المتوقع 4607182418800017408، وهو ما أعطاه بديل ميم ب05)")


# ---------------------------------------------------------------- 5. المؤشر المبهم
def exp_opaque():
    section("5. المؤشر المبهم: نوعان مسمّيان لـ FILE* ومقبض آخر، والفرق عند الترجمة وحدها")
    ir = r"""
declare ptr @fopen(ptr, ptr)
declare i32 @fclose(ptr)
@path = private constant [14 x i8] c"/etc/hostname\00"
@mode = private constant [2 x i8] c"r\00"
define i32 @open_close() {
  %f = call ptr @fopen(ptr @path, ptr @mode)
  %null = icmp eq ptr %f, null
  br i1 %null, label %fail, label %ok
ok:
  %r = call i32 @fclose(ptr %f)
  ret i32 %r
fail:
  ret i32 -1
}
"""
    mod = compile_ir(ir)
    show_asm(mod, "open_close")
    eng = jit(mod)
    oc = ctypes.CFUNCTYPE(ctypes.c_int32)(eng.get_function_address("open_close"))
    print(f"  open_close() = {oc()} (0: فُتح وأُغلق)")
    print("  in LLVM 22 ptrs klha «ptr» no kind: ptr opaque almsma check in almjma whdh, wla athr in IR wla in alshyfra")


# ---------------------------------------------------------------- 6. قيم أعضاء التعداد
def exp_enum_values():
    section("6. قيم أعضاء التعداد: switch على قيم متفرقة (200، 404، 500) مقابل المتتالية (0، 1، 2)")
    ir = r"""
define i32 @sparse(i32 %c) {
  switch i32 %c, label %d [ i32 200, label %a  i32 404, label %b  i32 500, label %e ]
a:
  ret i32 1
b:
  ret i32 2
e:
  ret i32 3
d:
  ret i32 0
}
define i32 @dense(i32 %c) {
  switch i32 %c, label %d [ i32 0, label %a  i32 1, label %b  i32 2, label %e ]
a:
  ret i32 1
b:
  ret i32 2
e:
  ret i32 3
d:
  ret i32 0
}
define i1 @valid_sparse(i32 %c) {
  switch i32 %c, label %no [ i32 200, label %yes  i32 404, label %yes  i32 500, label %yes ]
yes:
  ret i1 true
no:
  ret i1 false
}
"""
    mod = compile_ir(ir)
    for name in ("sparse", "dense", "valid_sparse"):
        show_asm(mod, name)


# ---------------------------------------------------------------- 7. النوع الجديد القوي
def exp_newtype():
    section("7. النوع الجديد: double مقابل {double} (غلاف هيكل) معاملاً وإرجاعاً")
    ir = r"""
define double @speed_raw(double %m, double %s) {
  %r = fdiv double %m, %s
  ret double %r
}
define {double} @speed_wrapped({double} %m, {double} %s) {
  %a = extractvalue {double} %m, 0
  %b = extractvalue {double} %s, 0
  %r = fdiv double %a, %b
  %w = insertvalue {double} undef, double %r, 0
  ret {double} %w
}
"""
    mod = compile_ir(ir)
    raw, wrapped = asm_of(mod, "speed_raw"), asm_of(mod, "speed_wrapped")
    print(f"  speed_raw: {raw}\n  speed_wrapped: {wrapped}\n  mttabqtan: {raw == wrapped}")


# ---------------------------------------------------------------- 8. هيكل C بالقيمة (ABI)
def exp_c_struct_by_value():
    section("8. هيكل C بالقيمة: div() ترجع div_t {int, int}، بتوقيع IR الساذج وبتوقيع ABI لينكس x86-64")
    ir = r"""
declare {i32, i32} @div_naive(i32, i32)
declare i64 @div(i32, i32)
define i32 @rem_via_abi(i32 %a, i32 %b) {
  %packed = call i64 @div(i32 %a, i32 %b)
  %hi = lshr i64 %packed, 32
  %r = trunc i64 %hi to i32
  ret i32 %r
}
define i32 @rem_via_naive(i32 %a, i32 %b) {
  %t = call {i32, i32} @div_naive(i32 %a, i32 %b)
  %r = extractvalue {i32, i32} %t, 1
  ret i32 %r
}
"""
    libc = ctypes.CDLL(None)
    llvm.add_symbol("div_naive", ctypes.cast(libc.div, ctypes.c_void_p).value)
    mod = compile_ir(ir)
    eng = jit(mod)
    abi = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_int32, ctypes.c_int32)(eng.get_function_address("rem_via_abi"))
    naive = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_int32, ctypes.c_int32)(eng.get_function_address("rem_via_naive"))
    print(f"  rest 17/5 btwqya ABI (i64 mjma): {abi(17, 5)}، وبالتوقيع الساذج {{i32, i32}}: {naive(17, 5)}  (المتوقع 2)")
    print("  (الساذج يقرأ الباقي من EDX، وC تضعه في النصف الأعلى من RAX: الهيكل بالقيمة يحتاج خفض ABI يكتبه المجمّع)")


# ---------------------------------------------------------------- 9. المتجه (SIMD)
def exp_vector():
    section("9. المتجه: <4 x float> جمعاً وضرباً نقطياً، مقابل أربعة حقول float")
    ir = r"""
define <4 x float> @vadd(<4 x float> %a, <4 x float> %b) {
  %r = fadd <4 x float> %a, %b
  ret <4 x float> %r
}
define float @vdot(<4 x float> %a, <4 x float> %b) {
  %m = fmul <4 x float> %a, %b
  %r = call float @llvm.vector.reduce.fadd.v4f32(float 0.0, <4 x float> %m)
  ret float %r
}
define void @add4_scalar(ptr %a, ptr %b, ptr %out) {
  %a0p = getelementptr float, ptr %a, i64 0
  %a1p = getelementptr float, ptr %a, i64 1
  %a2p = getelementptr float, ptr %a, i64 2
  %a3p = getelementptr float, ptr %a, i64 3
  %b0p = getelementptr float, ptr %b, i64 0
  %b1p = getelementptr float, ptr %b, i64 1
  %b2p = getelementptr float, ptr %b, i64 2
  %b3p = getelementptr float, ptr %b, i64 3
  %a0 = load float, ptr %a0p
  %a1 = load float, ptr %a1p
  %a2 = load float, ptr %a2p
  %a3 = load float, ptr %a3p
  %b0 = load float, ptr %b0p
  %b1 = load float, ptr %b1p
  %b2 = load float, ptr %b2p
  %b3 = load float, ptr %b3p
  %c0 = fadd float %a0, %b0
  %c1 = fadd float %a1, %b1
  %c2 = fadd float %a2, %b2
  %c3 = fadd float %a3, %b3
  %o0 = getelementptr float, ptr %out, i64 0
  %o1 = getelementptr float, ptr %out, i64 1
  %o2 = getelementptr float, ptr %out, i64 2
  %o3 = getelementptr float, ptr %out, i64 3
  store float %c0, ptr %o0
  store float %c1, ptr %o1
  store float %c2, ptr %o2
  store float %c3, ptr %o3
  ret void
}
declare float @llvm.vector.reduce.fadd.v4f32(float, <4 x float>)
"""
    mod = compile_ir(ir)
    for name in ("vadd", "vdot", "add4_scalar"):
        show_asm(mod, name)
    print("  (vdot بلا «reassoc» يجمع بالترتيب كما يكتبه C: أربع جمعات متتالية، لا تقليص متوازٍ)")


if __name__ == "__main__":
    print(f"# llvmlite، LLVM {'.'.join(map(str, llvm.llvm_version_info))}، {llvm.get_process_triple()}، "
          f"المعالج {llvm.get_host_cpu_name()}، O2")
    for exp in (exp_int128, exp_tuples, exp_bitfields, exp_union, exp_opaque, exp_enum_values, exp_newtype,
                exp_c_struct_by_value, exp_vector):
        try:
            exp()
        except Exception as e:                       # noqa: BLE001
            print(f"  fshlt altjrba: {type(e).__name__}: {e}")
    sys.stdout.flush()
