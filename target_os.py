# my_compiler/target_os.py
"""
طبقة المنصة: كل ما يعتمد على نظام التشغيل في **الكود المولَّد** يمرّ من هنا، ولا يسمّي المولّد (codegen.py،
runtime_lib.py) دالة نظام بعينها. منصة جديدة = صنف جديد هنا، لا تعديل في المولّد.

ما تغطيه الطبقة:
  * دالة البدء main للملف التنفيذي المستقل: خيط بمكدس كبير، تفريغ stdout عند كل سطر، تصنيف الحروف UTF-8.
  * الكتابة على مجرى الأخطاء بصيغة printf (رسائل أخطاء التشغيل وتقارير الذاكرة).
  * تفريغ مجاري الخرج، وإنهاء العملية برمز.
  * حجم الكتلة المحجوزة الفعلي (سعة النص للإلحاق في المكان).
  * ما تطلبه المكتبة القياسية من النظام: وسائط البرنامج (في دالة البدء)، الساعتان، عشوائية النظام، ونهاية الإدخال.

المنصة المنفَّذة والمُختبَرة واحدة: POSIX (لينكس؛ وماك بالأسماء نفسها إلا حجم الكتلة، غير مُختبَر). ويندوز موصوف
هنا بما يلزمه ولم يُنفَّذ (docs/build.md): اختياره خطأ بناء واضح لا كود خاطئ.

ما ليس هنا، وهو معتمد على النظام أيضاً، لأنه يعمل في المجمّع (بايثون) لا في الكود المولَّد: التشغيل المباشر
(codegen.run_with_big_stack و line_buffer_c_stdout و main.use_utf8_ctype)، وتحميل مكتبات «خارجي» للتشغيل
المباشر (codegen.c_library_candidates، وفيه أسماء المنصات الثلاث)، وسلسلة الربط (build.py).
"""

import sys

from llvmlite import ir

I8P = ir.IntType(8).as_pointer()
I32 = ir.IntType(32)
I64 = ir.IntType(64)
VOID = ir.VoidType()

# حجم مكدس خيط البرنامج: يبلغ حارس عمق العودية حدّه قبل أن يمتلئ (كما في التشغيل المباشر)
PROGRAM_STACK_BYTES = 1 << 30


class PosixTarget:
    """لينكس وما يشبهه: مكتبة C فيها dprintf و pthread، و stdout رمز عام من نوع FILE*."""

    name = "posix"
    usable_size_name = "malloc_usable_size"
    # دوال مكتبة C التي تستدعيها دالة البدء (تُستثنى من فحص رموز «خارجي»: يأتي بها الرابط)
    startup_c_names = ("setlocale", "isatty", "setvbuf", "pthread_attr_init", "pthread_attr_setstacksize",
                       "pthread_create", "pthread_join")

    # ------------------------------------------------------------ التصريحات
    def declare(self, cg):
        """يصرّح في الوحدة بدوال النظام التي تستعملها الطبقة. يُستدعى مرة عند إنشاء المولّد."""
        self.error_printf_fn = ir.Function(cg.module, ir.FunctionType(I32, [I32, I8P], var_arg=True), name="dprintf")
        self.flush_fn = ir.Function(cg.module, ir.FunctionType(I32, [I8P]), name="fflush")
        self.exit_fn = ir.Function(cg.module, ir.FunctionType(VOID, [I32]), name="exit")

    # ------------------------------------------------------------ ما يستدعيه المولّد
    def error_printf(self, cg, b, args):
        """يكتب على مجرى الأخطاء: args = [صيغة printf، القيم...]. بلا تخزين مؤقت (واصف الملف 2 مباشرة)."""
        return b.call(self.error_printf_fn, [I32(2)] + list(args))

    def flush_output(self, cg, b):
        """يفرّغ كل مجاري الخرج المخزَّنة (ما طبعه البرنامج يسبق رسالة الخطأ)."""
        return b.call(self.flush_fn, [ir.Constant(I8P, None)])

    def exit_process(self, cg, b, code):
        """ينهي العملية بالرمز code (ثابت i32 أو عدد)."""
        return b.call(self.exit_fn, [code if isinstance(code, ir.Value) else I32(code)])

    def usable_size(self, cg):
        """دالة مكتبة C التي تعطي الحجم الفعلي لكتلة محجوزة."""
        return cg.extern(self.usable_size_name, ir.FunctionType(I64, [I8P]))

    # ------------------------------------------------------------ دالة البدء
    def emit_startup(self, cg, program, line_buffered=True):
        """
        دالة main حول دالة البرنامج، تفعل ما يفعله المجمّع (بايثون) قبل التشغيل المباشر:
          * تصنيف الحروف UTF-8 إن كانت البيئة بلا لغة (main.use_utf8_ctype).
          * stdout يُفرَّغ عند كل سطر حين لا يكون طرفية (codegen.line_buffer_c_stdout).
          * البرنامج في خيط بمكدس كبير (codegen.run_with_big_stack).
        رمز خروج العملية ما ترجعه دالة البرنامج؛ وخطأ التشغيل يخرج بنفسه (exit_process).
        """
        void_p = I8P
        thunk = ir.Function(cg.module, ir.FunctionType(void_p, [void_p]), name="_meem_thread")
        thunk.linkage = "internal"
        b = ir.IRBuilder(thunk.append_basic_block("entry"))
        b.ret(b.inttoptr(b.zext(b.call(program, []), I64), void_p))

        main = ir.Function(cg.module, ir.FunctionType(I32, [I32, I8P.as_pointer()]), name="main")
        b = ir.IRBuilder(main.append_basic_block("entry"))
        if cg.uses_program_args():
            # وسائط البرنامج (نظام.وسائط): ما بعد اسم البرنامج
            argc, argv = cg.program_args_globals()
            b.store(b.sub(main.args[0], I32(1)), argc)
            b.store(b.gep(main.args[1], [I32(1)]), argv)
        text = lambda t: cg.string_pool.get_global_string_ptr(b, t)
        null = ir.Constant(I8P, None)
        setlocale = cg.extern("setlocale", ir.FunctionType(I8P, [I32, I8P]))
        LC_CTYPE = I32(0)
        current = b.call(setlocale, [LC_CTYPE, text("")])
        with b.if_else(b.icmp_unsigned("==", current, null)) as (missing, named):
            with missing:
                b.call(setlocale, [LC_CTYPE, text("C.UTF-8")])
            with named:
                plain = b.or_(b.icmp_signed("==", b.call(cg.strcmp, [current, text("C")]), I32(0)),
                              b.icmp_signed("==", b.call(cg.strcmp, [current, text("POSIX")]), I32(0)))
                with b.if_then(plain):
                    b.call(setlocale, [LC_CTYPE, text("C.UTF-8")])
        if line_buffered:
            stdout = cg.extern_global("stdout", I8P)
            isatty = cg.extern("isatty", ir.FunctionType(I32, [I32]))
            setvbuf = cg.extern("setvbuf", ir.FunctionType(I32, [I8P, I8P, I32, I64]))
            with b.if_then(b.icmp_signed("==", b.call(isatty, [I32(1)]), I32(0))):
                b.call(setvbuf, [b.load(stdout), null, I32(1), I64(0)])     # _IOLBF
        attr = b.alloca(ir.ArrayType(I64, 16))          # pthread_attr_t (أكبر من حاجتها على glibc و musl)
        thread = b.alloca(I64)
        result = b.alloca(void_p)
        attr_p = b.bitcast(attr, I8P)
        b.call(cg.extern("pthread_attr_init", ir.FunctionType(I32, [I8P])), [attr_p])
        b.call(cg.extern("pthread_attr_setstacksize", ir.FunctionType(I32, [I8P, I64])),
               [attr_p, I64(PROGRAM_STACK_BYTES)])
        create = cg.extern("pthread_create", ir.FunctionType(
            I32, [I64.as_pointer(), I8P, thunk.type, I8P]))
        started = b.call(create, [thread, attr_p, thunk, null])
        with b.if_then(b.icmp_signed("!=", started, I32(0))):
            b.ret(b.call(program, []))                  # تعذّر حجز المكدس: في الخيط الحالي كما كان
        b.call(cg.extern("pthread_join", ir.FunctionType(I32, [I64, void_p.as_pointer()])),
               [b.load(thread), result])
        b.ret(b.trunc(b.ptrtoint(b.load(result), I64), I32))


    # ------------------------------------------------------------ ما تطلبه المكتبة القياسية
    CLOCK_REALTIME, CLOCK_MONOTONIC = 0, 1          # لينكس

    def build_clock(self, cg):
        """double(i1 رتيبة): الثواني بالكسر. خطاء: الوقت منذ 1970 (ساعة الحائط). صواب: ساعة رتيبة لقياس المدد."""
        from .runtime_lib import FnBuilder
        f = FnBuilder(cg, "_meem_clock", ir.DoubleType(), [ir.IntType(1)])
        b = f.b
        spec = b.alloca(ir.ArrayType(I64, 2))           # struct timespec: ثوانٍ ثم نانوثوانٍ (64 بت لكلٍّ)
        clock_gettime = cg.extern("clock_gettime", ir.FunctionType(I32, [I32, I8P]))
        which = b.select(f.args[0], I32(self.CLOCK_MONOTONIC), I32(self.CLOCK_REALTIME))
        b.call(clock_gettime, [which, b.bitcast(spec, I8P)])
        seconds = b.sitofp(b.load(b.gep(spec, [I32(0), I32(0)])), ir.DoubleType())
        nanos = b.sitofp(b.load(b.gep(spec, [I32(0), I32(1)])), ir.DoubleType())
        b.ret(b.fadd(seconds, b.fdiv(nanos, ir.Constant(ir.DoubleType(), 1e9))))
        return f.fn

    def build_entropy(self, cg):
        """i64(): ثمانية بايتات من مصدر عشوائية النظام (getentropy)؛ إن تعذّر فمن الساعتين."""
        from .runtime_lib import FnBuilder
        f = FnBuilder(cg, "_meem_entropy", I64, [])
        b = f.b
        slot = f.var(I64, I64(0))
        getentropy = cg.extern("getentropy", ir.FunctionType(I32, [I8P, I64]))
        failed = b.icmp_signed("!=", b.call(getentropy, [b.bitcast(slot, I8P), I64(8)]), I32(0))

        def from_clocks():
            clock = self._shared_clock(cg)
            wall = b.fptosi(b.fmul(b.call(clock, [ir.IntType(1)(0)]), ir.Constant(ir.DoubleType(), 1e6)), I64)
            mono = b.fptosi(b.fmul(b.call(clock, [ir.IntType(1)(1)]), ir.Constant(ir.DoubleType(), 1e9)), I64)
            b.store(b.xor(wall, b.shl(mono, I64(20))), slot)

        f.if_(failed, from_clocks)
        b.ret(b.load(slot))
        return f.fn

    def _shared_clock(self, cg):
        cache = cg.__dict__.setdefault("_std_shared", {})
        if "clock" not in cache:
            cache["clock"] = self.build_clock(cg)
        return cache["clock"]

    def build_input_ended(self, cg):
        """i1(): هل انتهى الإدخال القياسي؟ يقرأ بايتاً ويعيده إن وُجد (ungetc)، بعد تفريغ ما طُبع."""
        from .runtime_lib import FnBuilder
        f = FnBuilder(cg, "_meem_input_ended", ir.IntType(1), [])
        b = f.b
        stdin = cg.extern_global("stdin", I8P)
        self.flush_output(cg, b)
        got = b.call(cg.extern("getchar", ir.FunctionType(I32, [])), [])
        f.if_(b.icmp_signed("==", got, I32(-1)), lambda: b.ret(ir.IntType(1)(1)))
        b.call(cg.extern("ungetc", ir.FunctionType(I32, [I32, I8P])), [got, b.load(stdin)])
        b.ret(ir.IntType(1)(0))
        return f.fn


class DarwinTarget(PosixTarget):
    """ماك: POSIX نفسه إلا اسم دالة حجم الكتلة وامتداد المكتبات. غير مُختبَر."""

    name = "darwin"
    usable_size_name = "malloc_size"
    CLOCK_MONOTONIC = 6         # ماك


class WindowsTarget(PosixTarget):
    """
    ويندوز: **غير منفَّذ**. ما يختلف عن POSIX، وهو كل ما على منفّذه أن يكتبه هنا (لا في المولّد):
      * emit_startup: لا pthread؛ خيط بمكدس كبير عبر CreateThread (dwStackSize مع STACK_SIZE_PARAM_IS_A_RESERVATION)
        و WaitForSingleObject و GetExitCodeThread. و stdout ليس رمزاً عاماً: ‎__acrt_iob_func(1)‎. وتصنيف الحروف:
        setlocale(LC_CTYPE, ".UTF-8")، ومعه SetConsoleOutputCP(65001) لطرفية تعرض العربية.
      * error_printf: لا dprintf؛ fprintf على ‎__acrt_iob_func(2)‎ (مجرى الأخطاء غير مخزَّن أصلاً).
      * usable_size: ‎_msize‎.
      * build_clock: لا clock_gettime في UCRT؛ GetSystemTimePreciseAsFileTime و QueryPerformanceCounter.
      * build_entropy: لا getentropy؛ BCryptGenRandom أو rand_s. و build_input_ended: ‎__acrt_iob_func(0)‎.
    والباقي (printf، malloc، exit، fflush) بأسمائه في مكتبة C لويندوز (UCRT).
    """

    name = "windows"
    usable_size_name = "_msize"

    def emit_startup(self, cg, program, line_buffered=True):
        raise NotImplementedError("دالة البدء لويندوز غير منفَّذة (انظر target_os.WindowsTarget و docs/build.md)")


def for_platform(platform=None):
    """طبقة المنصة لاسم منصة بايثون (sys.platform)؛ الافتراضي هذا الجهاز."""
    platform = platform or sys.platform
    if platform == "darwin":
        return DarwinTarget()
    if platform in ("win32", "cygwin"):
        return WindowsTarget()
    return PosixTarget()
