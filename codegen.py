# my_compiler/codegen.py
"""
مولّد كود LLVM IR والمنفّذ (JIT).

ملاحظات التصميم:
  * "عدد" = i64، "كسر" = double، "منطقي" = i1، "رمز" = i32 (نقطة ترميز Unicode)،
    "نص" = i8*.
  * المصفوفة والهيكل قيم "بالعنوان": تُمثَّل أثناء التوليد بمؤشر إلى
    الكتلة المركّبة، وتُنسخ عند الإسناد.
  * القائمة والقاموس قيم "مرجعية": الرأس على الكومة والمتغير يحمل مؤشراً إليه؛
    لذلك الإسناد والتمرير للدوال يشاركان نفس البيانات كما في بايثون، و نسخ() تعطي
    نسخة مستقلة.
  * كل الـ alloca تُجمع في كتلة ابتدائية خاصة بكل دالة، فلا ينمو المكدس داخل الحلقات.
  * أخطاء وقت التشغيل (قسمة على صفر، فهرس خارج الحدود، مفتاح غير موجود) تُطبع
    برسالة عربية مع رقم السطر ثم ينتهي البرنامج بالرمز 1.
  * أي استثناء غير متوقع أثناء التوليد يُحوَّل إلى CompilerError يحمل موضع الجملة.
"""

import ctypes
import os
import sys
import threading
from llvmlite import ir, binding
from .ast_nodes import (
    ASTNode, NumberNode, FloatNode, StringNode, CharNode, BoolNode, NoneNode,
    VarNode, IndexNode, BinaryOpNode, UnaryOpNode, ArrayNode,
    ListNode, DictNode, AssignNode, ConstAssignNode, IndexAssignNode, AugAssignNode, DerefAssignNode,
    GlobalDeclNode, BreakNode, ContinueNode, ForInNode, WhileNode, IfNode,
    CaseNode, SwitchNode, StructDefNode, StructInitNode, GetFieldNode, SetFieldNode,
    FuncDefNode, ReturnNode, FuncCallNode, ExternFuncNode, ImportNode, StructFieldNode, DeferNode,
    DefaultAllocatorNode, UnsafeBlockNode, UncheckedNode,
)
from .diagnostics import (
    CompilerError, PHASE_CODEGEN, PHASE_INTERNAL, MAX_SNIPPET_WIDTH, did_you_mean, display_names,
)
from .values import get_llvm_type, StringPool, create_utf8_encode_func, dict_header_type, STRUCT_LLVM_TYPES, STR_TYPE
from .symbol_table import SymbolTable
from . import target_os
from . import lowlevel              # noqa: F401  (يسجّل مدمجات الطبقة المنخفضة)
from . import dict_impl
from . import std_intrinsics       # noqa: F401  (يسجّل الدوال الداخلية للمكتبة القياسية)
from . import allocators
from .lang_types import DICT_KEY_TYPES, type_to_arabic, is_pointer, struct_display, SIZED_TYPES, is_sized, value_type, is_slice
from .builtin_funcs import resolve_builtin, is_range_call, BUILTINS
from .runtime_lib import (
    RUNTIME_BUILDERS, FLOAT_TEXT_SIZE, PARSE_INVALID, PARSE_OVERFLOW, build_copy_fn, emit_new_list,
    RC_IMMORTAL, RC_HEAD_STR, RC_HEAD_BOX, RC_KIND_STR, RC_KIND_LIST, RC_KIND_DICT, RC_KIND_NAMES,
    RC_DEBUG, RC_DEBUG_BYTES, RC_MAGIC_LIVE, RC_MAGIC_DEAD, rc_alloc, rc_slot, str_len_slot, str_byte_len,
    rc_debug_header, FnBuilder, compile_fast, build_box_free, box_free_key, emit_str_retain, emit_str_release, emit_box_retain,
    emit_box_release,
    needs_deep_copy, make_str, fresh_str, STR_BUF_HEAD, _rc_internal_error, box_allocator,
)

# أقصى عمق تداخل يتبعه نسخ() قبل خطأ «بنية دائرية» (عمق العودية نفسه يحرسه حارس المكدس)
MAX_CALL_DEPTH = 100000
# حجم مكدس الخيط الذي يُنفَّذ فيه البرنامج (target_os)
PROGRAM_STACK_BYTES = target_os.PROGRAM_STACK_BYTES
INT64_MIN = -(2 ** 63)
# فوق هذا العدد من الكتل الأساسية في البرنامج يُترجم بمستوى التحسين 0 (انظر compile_and_run)
FAST_COMPILE_BLOCK_THRESHOLD = 5000


# الشجرة المنوَّعة: المحلل الدلالي يعلّق على الشجرة كل نوع يُقرَّر (sem_type للتعبير، sem_var_type
# للمتغير بعد الإسناد، sem_item_type لمتغير الحلقة، sem_instance لنسخة الدالة المستدعاة،
# sem_ret_type عند 'ارجع')، والمولّد يقرؤها ولا يقرر نوعاً بنفسه. ما يرجعه المولّد مع كل قيمة
# هو نوع المعاملات الذي اختار به التعليمة.
# وضع الظل: إن ضُبط هذا المتغير بمسار ملف، يقارن المولّد نوع كل قيمة ولّدها بتعليق المحلل على
# عقدتها ويكتب الاختلافات في الملف، دون أي تغيير في الكود المولَّد. تضبطه الاختبارات.
SHADOW_REPORT_ENV = "MY_COMPILER_SHADOW"
_MISSING = object()


# أسماء مكتبة C ومكتبة الرياضيات: محمّلتان مع العملية على كل المنصات، فلا يُعدّ تعذّر تحميلهما بالاسم خطأ
C_RUNTIME_NAMES = ("c", "m")


def c_library_candidates(name, platform, find_library):
    """
    ما يُجرَّب تحميله لاسم مكتبة في تصريح «خارجي»، بالترتيب. الاسم يُكتب بلا بادئة ولا امتداد ("m"، "sqlite3")
    فيصلح على كل المنصات؛ أو مساراً أو اسم ملف كاملاً فيُستعمل كما هو.
      * ما يجده النظام بهذا الاسم (ctypes.util.find_library) أولاً.
      * ثم أسماء الملفات المعتادة على المنصة: lib<اسم>.so (لينكس)، lib<اسم>.dylib (ماك)، <اسم>.dll (ويندوز).
      * "m" و "c": على ويندوز لا مكتبة رياضيات مستقلة (الدوال في ucrtbase.dll ثم msvcrt.dll)، وعلى ماك
        كلتاهما في libSystem.
    """
    if "/" in name or "\\" in name or name.endswith((".so", ".dll", ".dylib")) or ".so." in name:
        return [name]
    candidates = []
    found = find_library(name)
    if found:
        candidates.append(found)
    if platform.startswith("win"):
        if name in C_RUNTIME_NAMES:
            candidates += ["ucrtbase.dll", "msvcrt.dll"]
        candidates += [f"{name}.dll", f"lib{name}.dll"]
    elif platform == "darwin":
        if name in C_RUNTIME_NAMES:
            candidates.append("/usr/lib/libSystem.B.dylib")
        candidates.append(f"lib{name}.dylib")
    else:
        candidates.append(f"lib{name}.so")
    return list(dict.fromkeys(candidates))


def global_declared_names(node, found=None):
    """أسماء المتغيرات العامة التي تصرّح دالةٌ ما بأنها تسند إليها (عام س): كل ما عداها لا يتغير أثناء استدعاء."""
    found = set() if found is None else found
    if isinstance(node, GlobalDeclNode):
        found.update(name for name, _column in node.names)
    elif isinstance(node, (list, tuple)):
        for item in node:
            global_declared_names(item, found)
    elif isinstance(node, ASTNode):
        for value in vars(node).values():
            if isinstance(value, (ASTNode, list, tuple)):
                global_declared_names(value, found)
    return found


def place_root(node):
    """اسم المتغير الذي يبدأ منه موضع (س، س.حقل، س[ف]...)، أو None."""
    while True:
        if isinstance(node, VarNode):
            return node.name
        if isinstance(node, str):
            return node
        if isinstance(node, GetFieldNode):
            node = node.obj_expr
        elif isinstance(node, IndexNode):
            node = node.var_name
        else:
            return None


def assigned_names(node, found=None):
    """
    أسماء المتغيرات التي تسند إليها جمل دالة أو تعدّل موضعاً يبدأ منها (س = ..، س.حقل = ..، س[ف] = ..،
    س += ..، لكل س في ..). الدوال المعرَّفة داخلها لها نطاقها ولا تُحسب.
    """
    found = set() if found is None else found
    if isinstance(node, (list, tuple)):
        for item in node:
            assigned_names(item, found)
        return found
    if not isinstance(node, ASTNode) or isinstance(node, FuncDefNode):
        return found
    if isinstance(node, (AssignNode, ConstAssignNode)):
        found.add(node.var_name)
    elif isinstance(node, IndexAssignNode):
        found.add(place_root(node.var_name))
    elif isinstance(node, SetFieldNode):
        found.add(place_root(node.obj_expr))
    elif isinstance(node, AugAssignNode):
        found.add(place_root(node.target))
    elif isinstance(node, ForInNode):
        found.add(node.item_name)
    for value in vars(node).values():
        if isinstance(value, (ASTNode, list, tuple)):
            assigned_names(value, found)
    return found


def contains_call(node):
    """هل في التعبير استدعاء (قد يغيّر حاويات، مثل دالة تضيف إلى قائمة عامة)؟"""
    if isinstance(node, FuncCallNode):
        return True
    if isinstance(node, (list, tuple)):
        return any(contains_call(item) for item in node)
    if isinstance(node, ASTNode):
        return any(contains_call(value) for key, value in vars(node).items()
                   if isinstance(value, (ASTNode, list, tuple)))
    return False


# ===================================================================
#  ملكية القيم المُدارة (docs/refcount.md، الباب 5): صفة ما يحسبه كل نوع من عقد التعابير.
#    value   لا قيمة مُدارة فيه (عدد، منطقي، مقارنة...)
#    static  نص حرفيّ خالد
#    place   قراءة من موضع (متغير، حقل، عنصر): مستعارة، يملكها موضعها
#    fresh   قيمة جديدة مملوكة (+1): تُسجَّل في مؤقتات الجملة ويُتخلى عنها عند نهايتها
#    view    هيكل أو مصفوفة مؤقتة تجمع قيماً مستعارة: لا تملك شيئاً
#    literal حرفيّ بين قوسين: قائمة أو قاموس جديد (fresh)، أو مصفوفة مؤقتة (view) بحسب النوع الذي علّقه المحلل
#    operator عملية ثنائية: لا قيمة مُدارة فيها إلا '+' على نصين، وناتجها نص جديد (fresh)
#    call    بحسب المستدعى: دالة مستخدم أو خارجية fresh، والمدمجة بصفتها (Builtin.fresh)
#  كل نوع عقدة في ast_nodes يجب أن يظهر هنا أو في STATEMENT_NODES (اختبار يفشل إن غاب نوع).
# ===================================================================
OWNERSHIP = {
    NumberNode: "value", FloatNode: "value", CharNode: "value", BoolNode: "value", NoneNode: "value",
    DefaultAllocatorNode: "value",
    UnaryOpNode: "value", BinaryOpNode: "operator",
    StringNode: "static",
    VarNode: "place", IndexNode: "place", GetFieldNode: "place", UncheckedNode: "place",
    StructInitNode: "view",
    ArrayNode: "literal", ListNode: "literal", DictNode: "literal",
    FuncCallNode: "call",
}
STATEMENT_NODES = (
    AssignNode, ConstAssignNode, IndexAssignNode, AugAssignNode, DerefAssignNode, SetFieldNode,
    GlobalDeclNode, BreakNode, ContinueNode, ForInNode, WhileNode, IfNode, CaseNode, SwitchNode,
    StructDefNode, StructFieldNode, FuncDefNode, ReturnNode, ExternFuncNode, ImportNode, DeferNode, UnsafeBlockNode,
)
# أصناف القيم التي يُعدّ لها
# لا عدّ مراجع منذ 0.7.0 (الخطوة 4): النص شريحة لا تملك، والقائمة والقاموس يعرفان مخصصهما ويُعادان بـ حرر.
# آلية العدّ باقية في الكود حتى خطوة حذفها (docs/migration-log.md) ولا يصل إليها شيء.
MANAGED_KINDS = ()


class Frame:
    """حالة الملكية لدالة واحدة قيد التوليد (أو للبرنامج الرئيسي)."""

    def __init__(self):
        self.temp_pool = {}         # نوع LLVM -> مواضع المؤقتات المملوكة (مصفَّرة عند الدخول وبعد كل تخلٍّ)
        self.temp_used = {}         # نوع LLVM -> عدد المواضع المشغولة في الجمل الجارية
        self.temp_frames = []       # لكل جملة جارية: [(موضع، نوع)] مؤقتاتها المملوكة
        self.scratch = {}           # نوع LLVM -> موضع عمل للإسناد (القيمة القديمة لهيكل)
        self.locals = {}            # id(موضع) -> [موضع، نوع]: متغيرات الدالة التي يُتخلى عنها عند الخروج
        self.danger = False         # في الجملة الجارية استدعاء قد يزيل قيمة من موضعها
        self.endangered = {}        # id(عقدة) -> هل في فرع آخر من تعبيرها استدعاء كذلك (انظر mark_endangered)
        self.last_temp = None       # آخر مؤقت مملوك سُجّل: (القيمة، تعليمة حفظه، قائمته، مفتاح موضعه)
        self.conditional = 0        # عمق التقييم المشروط داخل تعبير (الطرف الأيمن لـ و/او، أنماط حالات)
        self.loop_depths = {}       # كتلة الخروج من الحلقة -> عدد إطارات المؤقتات عند دخول جسمها
        self.defer_depths = {}      # كتلة الخروج من الحلقة -> عدد إطارات خاتمه عند دخول جسمها
        self.exit_bb = None
        self.ret_slot = None


# رمز خروج البرنامج عند خطأ تشغيل (قسمة على صفر، فهرس خارج الحدود، ...)؛ يطابق main.EXIT_RUNTIME_ERROR
RUNTIME_ERROR_EXIT_CODE = 3

I1 = ir.IntType(1)
I8 = ir.IntType(8)
I32 = ir.IntType(32)
I64 = ir.IntType(64)
I8P = I8.as_pointer()
DOUBLE = ir.DoubleType()
VOID = ir.VoidType()


def line_buffer_c_stdout():
    """يجعل stdout الخاص بمكتبة C يُفرَّغ عند كل سطر حين لا يكون طرفية.

    مخرجات البرنامج تُطبع بـ printf من الكود المولَّد؛ وعند التوجيه إلى أنبوب (محرر، برنامج آخر)
    تحجزها مكتبة C حتى يمتلئ المخزن أو ينتهي البرنامج، فلا يرى المستخدم شيئاً أثناء التشغيل.
    يرجع False إن تعذّر الوصول إلى stdout (منصة لا تصدّره كرمز)؛ عندها يبقى السلوك الافتراضي.
    """
    try:
        libc = ctypes.CDLL(None)
        c_stdout = ctypes.c_void_p.in_dll(libc, "stdout")
        libc.setvbuf.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_size_t]
        _IOLBF = 1
        return libc.setvbuf(c_stdout, None, _IOLBF, 0) == 0
    except (OSError, ValueError, AttributeError):
        return False


def run_with_big_stack(cfunc):
    """
    ينفّذ البرنامج في خيط بمكدس كبير (عودية عميقة؛ وامتلاؤه يلتقطه حارس المكدس) قبل أن
    يمتلئ المكدس. إن رفض النظام هذا الحجم يُنفَّذ في الخيط الحالي كما كان.
    """
    try:
        threading.stack_size(PROGRAM_STACK_BYTES)
    except (ValueError, RuntimeError):
        return cfunc()
    result = []
    thread = threading.Thread(target=lambda: result.append(cfunc()), daemon=True)
    try:
        thread.start()
    except RuntimeError:            # تعذّر حجز المكدس
        threading.stack_size(0)
        return cfunc()
    try:
        while thread.is_alive():
            thread.join(0.2)
    except KeyboardInterrupt:
        os._exit(130)
    finally:
        threading.stack_size(0)
    return result[0] if result else 1


class CodeGenerator:
    def __init__(self, source_code: str = "", check_overflow: bool = True, debug_mem: bool = False,
                 entry_name: str = "main"):
        # entry_name: اسم دالة البرنامج في الوحدة المولَّدة. التشغيل المباشر يستدعيها هي (main)؛ والبناء إلى ملف
        # تنفيذي يسمّيها باسم آخر ويولّد main حولها (emit_startup).
        # --debug-mem: كل خانة جديد() تحمل رأساً مخفياً (حالتها وموضع إنشائها وتحريرها) ولا تُعاد ذاكرتها
        # عند حرر، فيُكشف التحرير المزدوج والاستعمال بعد التحرير بأي اسم، ويُطبع تقرير التسريب في النهاية
        self.debug_mem = debug_mem
        self._mem_sites = {}            # (سطر جديد، نوع المؤشر) -> عدّاد الخانات الحية من هذا الموضع
        self._mem_total = None
        self._allocators = None         # allocators.AllocatorRuntime عند أول استعمال لمخصص
        self._rc_debug = None
        # --debug-mem يبلّغ عند النهاية عمّا بقي حياً من القيم المُدارة (نص، قائمة، قاموس) بموضع إنشائه، ولا
        # يطبع شيئاً إن حُرّرت كلها. MEEM_RC_REPORT يطبع سطر «حُرّرت كلها» أيضاً (للاختبارات).
        self.rc_report = debug_mem
        self.rc_report_all = bool(os.environ.get("MEEM_RC_REPORT"))
        # + و - و * والسالب تُفحص وتُنهي البرنامج بخطأ تشغيل عند تجاوز 64 بت؛
        # --wrap-overflow يطفئ الفحص فتلتف القيمة كما في حساب المتمم الثنائي
        self.check_overflow = check_overflow
        self.source_code = source_code
        self.source_lines = source_code.splitlines() if source_code else []

        # سياق خاص بكل ترجمة: أنواع الهياكل المسمّاة تُسجَّل فيه باسمها
        self.module = ir.Module(name="arabic_language_module", context=ir.Context())
        self.structs = {}               # اسم الهيكل -> (أسماء الحقول، أنواعها)
        STRUCT_LLVM_TYPES.clear()
        STRUCT_LLVM_TYPES.context = self.module.context
        self.module.triple = binding.get_default_triple()
        self.string_pool = StringPool(self.module)

        # الجذر يحمل سجلات الدوال والهياكل فقط (للمتغيرات نطاقات منفصلة لكل دالة)
        self.root_table = SymbolTable()
        self.symbol_table = SymbolTable(parent=self.root_table)
        self.main_table = self.symbol_table     # النطاق العام للملف الجاري: تراه دوال ذلك الملف
        # برنامج متعدد الملفات (modules.Program): لكل وحدة نطاقها الأعلى ونصها واسم ملفها
        self.program = None
        self.module_key = None
        self.module_tables = {}
        self.file_label = None
        # الرموز الخارجية المستدعاة: (اسم C، المكتبة) -> (عقدة التصريح، نص ملفها، اسم ملفها). تُفحص قبل التنفيذ
        self.extern_uses = {}
        self._user_site = None
        self.frame = Frame()            # ملكية القيم المُدارة في البرنامج الرئيسي
        self.global_slots = {}          # id(موضع) -> [موضع، نوع]: المتغيرات العامة (تُحرَّر عند النهاية في وضع الكشف)
        self._rc_fns = {}
        self._managed = {}
        self._passthrough = False
        self.global_decl_names = set()  # عامّات تسند إليها دالةٌ ما (عام س)
        self.needs_inliner = False      # في الكود نداءات معلَّمة للتضمين (hot_call)
        self._user_site_fn = None
        self._user_site_records = {}
        self._str_literals = {}

        self.str_counter = 0
        self.loop_stack = []
        # خاتمه: لكل كتلة جارية في الدالة قيد التوليد (أو المستوى الأعلى) قائمة جملها المؤجَّلة
        self.defer_frames = []
        self.current_ret_type = None
        self.current_node = None
        self.dict_helpers = {}
        self._unchecked = False         # داخل بلا_فحص: فهرسة الشريحة بلا فحص حدود
        self._program_args = None       # (عدد الوسائط، مصفوفتها) إن استعملها البرنامج
        self._read_line_fn = None
        self._externs = {}
        self._runtime_fns = {}
        self._copy_fns = {}
        self._runtime_fail_fn = None
        self._struct_print_fns = {}
        self._cyclic_types = {}
        self._print_stack = None        # رأس مكدس الحاويات الجاري طباعتها (لكشف البنية الدائرية)
        self._print_seen_fn = None
        self._copy_globals = None
        self.max_copy_depth = MAX_CALL_DEPTH
        # آخر عبور إلى مخزن قائمة/قاموس في مسار الموضع الذي حسبته eval_slot: (رأس الحاوية، نوعها)،
        # أو None إن كان الموضع في متغير أو قيمة مؤقتة (انظر الإسناد المركّب)
        self._crossing = None
        self.shadow_path = os.environ.get(SHADOW_REPORT_ENV)
        self.shadow_findings = {}       # (السطر، العمود، نوع العقدة، الصنف) -> وصف
        self.shadow_checked = 0

        # ---- دوال C الخارجية
        self.printf = ir.Function(self.module, ir.FunctionType(I32, [I8P], var_arg=True), name="printf")
        self.snprintf = ir.Function(self.module, ir.FunctionType(I32, [I8P, I64, I8P], var_arg=True), name="snprintf")
        # ما يعتمد على نظام التشغيل (الكتابة على مجرى الأخطاء، التفريغ، الخروج، دالة البدء) في طبقة المنصة
        self.target = target_os.for_platform()
        self.target.declare(self)
        self.strcmp = ir.Function(self.module, ir.FunctionType(I32, [I8P, I8P]), name="strcmp")
        self.malloc_fn = ir.Function(self.module, ir.FunctionType(I8P, [I64]), name="malloc")
        self.realloc_fn = ir.Function(self.module, ir.FunctionType(I8P, [I8P, I64]), name="realloc")

        self.utf8_encode_fn = create_utf8_encode_func(self.module)

        main_ty = ir.FunctionType(I32, [])
        self.main_func = ir.Function(self.module, main_ty, name=entry_name)
        self.main_alloca_bb = self.main_func.append_basic_block(name="allocas")
        self.main_body_bb = self.main_func.append_basic_block(name="entry")
        self.alloca_builder = ir.IRBuilder(self.main_alloca_bb)
        self.builder = ir.IRBuilder(self.main_body_bb)
        self.current_func = self.main_func

    # ===================================================================
    #  أدوات الأخطاء
    # ===================================================================

    def error(self, message, node=None, hint=None, kind=PHASE_CODEGEN, length=1):
        node = node if node is not None else self.current_node
        return CompilerError(
            message,
            getattr(node, "line", 0), getattr(node, "column", 0),
            self.source_code, kind=kind, hint=hint, length=length,
        )

    def wrap_internal_error(self, exc, node):
        """يحوّل استثناء بايثون غير متوقع إلى خطأ مفهوم يحمل موضع الجملة."""
        detail = str(exc).strip() or type(exc).__name__
        if isinstance(exc, SyntaxError):
            return self.error(detail, node)
        return self.error(
            f"تعذّر توليد الكود لهذه الجملة ({type(exc).__name__}): {detail}",
            node,
            hint="إن كان الكود صحيحاً فالمشكلة في ميزة غير مدعومة بعد أو في المجمّع نفسه؛ "
                 "شغّل الأمر مع --debug لعرض التفاصيل الكاملة.",
            kind=PHASE_INTERNAL,
        )

    def emit_runtime_error_if(self, cond, node, message, args=()):
        """
        يولّد فحصاً وقت التشغيل: إذا تحقق الشرط تُطبع رسالة خطأ عربية
        (مع رقم السطر ونص السطر) على stderr وينتهي البرنامج بالرمز 3.
        args قد تكون دالة ترجع القائمة: تُستدعى داخل فرع الفشل فقط، كي لا تُدفع كلفة
        تجهيز وسائط الرسالة في المسار السليم.
        """
        node = node if node is not None else self.current_node
        line = getattr(node, "line", 0)
        col = getattr(node, "column", 0)
        message = display_names(message)        # دالة وحدة مستوردة تُذكر باسمها كما كتبه المستخدم

        fail_bb = self.current_func.append_basic_block("rt_fail")
        ok_bb = self.current_func.append_basic_block("rt_ok")
        self.builder.cbranch(cond, fail_bb, ok_bb)

        self.builder.position_at_end(fail_bb)
        pool = self.string_pool
        source_line = None
        if 1 <= line <= len(self.source_lines):
            source_line = self.source_lines[line - 1]
            if len(source_line) > MAX_SNIPPET_WIDTH:
                source_line = source_line[:MAX_SNIPPET_WIDTH] + "…"
        if callable(args):
            args = args()
        if args:
            # الرسالة نفسها صيغة printf لوسائطها (قيمة الفهرس، المفتاح...)
            self.target.flush_output(self, self.builder)
            where = f"{self.file_label.replace('%', '%%')}:{line}:{col}" if self.file_label else f"سطر {line}:{col}"
            text = f"[خطأ تشغيل] {where} - {message}\n"
            if source_line is not None:
                text += "  " + source_line.replace("%", "%%") + "\n"
            self.target.error_printf(self, self.builder, [pool.get_global_string_ptr(self.builder, text)] + list(args))
        else:
            # رسالة بلا وسائط (أغلب الفحوص، ومنها كشف التجاوز عند كل عملية حسابية): صيغة واحدة
            # مشتركة، ونص الرسالة وسطر الكود ثوابت مشتركة بين كل المواضع التي تستعملها، فلا
            # يتضخم الكود المولَّد بنص كامل لكل موضع
            source_ptr = (pool.get_global_string_ptr(self.builder, source_line)
                          if source_line is not None else ir.Constant(I8P, None))
            self.builder.call(self.get_runtime_fail_fn(), [
                I32(line), I32(col), pool.get_global_string_ptr(self.builder, message), source_ptr,
                self.file_ptr(), I1(1 if self.in_imported_code() else 0),
            ])
            self.builder.unreachable()
            self.builder.position_at_end(ok_bb)
            return
        if self.in_imported_code():
            self.builder.call(self.get_user_site_fn(), [])
        self.target.exit_process(self, self.builder, I32(RUNTIME_ERROR_EXIT_CODE))
        self.builder.unreachable()

        self.builder.position_at_end(ok_bb)

    def get_runtime_fail_fn(self):
        """
        دالة مشتركة تطبع خطأ التشغيل (الموضع - الرسالة، ثم سطر الكود) وتنهي البرنامج بالرمز 3.
        كل فحص يستدعيها باستدعاء واحد، فلا يتكرر كود الطباعة والخروج عند كل عملية مفحوصة.
        الموضع «سطر س:ع»، ومع اسم الملف «ملف:س:ع» في برنامج متعدد الملفات (وسيط الملف غير فارغ).
        """
        if self._runtime_fail_fn is not None:
            return self._runtime_fail_fn
        fn = ir.Function(self.module, ir.FunctionType(VOID, [I32, I32, I8P, I8P, I8P, I1]), name="_rt_fail")
        fn.linkage = "internal"
        fn.attributes.add("noreturn")
        fn.attributes.add("noinline")
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        line, col, message, source, file_name, in_imported = fn.args
        text = lambda t: self.string_pool.get_global_string_ptr(b, t)
        null = ir.Constant(I8P, None)
        self.target.flush_output(self, b)
        with_file, without_file, after_head = (fn.append_basic_block(n) for n in ("with_file", "no_file", "head_done"))
        b.cbranch(b.icmp_unsigned("!=", file_name, null), with_file, without_file)
        b.position_at_end(with_file)
        self.target.error_printf(self, b, [text("[خطأ تشغيل] %s:%d:%d - %s\n"), file_name, line, col, message])
        b.branch(after_head)
        b.position_at_end(without_file)
        self.target.error_printf(self, b, [text("[خطأ تشغيل] سطر %d:%d - %s\n"), line, col, message])
        b.branch(after_head)
        b.position_at_end(after_head)
        with_source, done = fn.append_basic_block("with_source"), fn.append_basic_block("done")
        b.cbranch(b.icmp_unsigned("!=", source, null), with_source, done)
        b.position_at_end(with_source)
        self.target.error_printf(self, b, [text("  %s\n"), source])
        b.branch(done)
        b.position_at_end(done)
        if self.program is not None and self.program.multi_file:
            note_bb, exit_bb = fn.append_basic_block("user_site"), fn.append_basic_block("exit")
            b.cbranch(in_imported, note_bb, exit_bb)
            b.position_at_end(note_bb)
            b.call(self.get_user_site_fn(), [])
            b.branch(exit_bb)
            b.position_at_end(exit_bb)
        self.target.exit_process(self, b, I32(RUNTIME_ERROR_EXIT_CODE))
        b.unreachable()
        self._runtime_fail_fn = fn
        return fn

    # ---- موضع استدعاء المستخدم لخطأ تشغيل يقع داخل ملف مستورَد
    # كل استدعاء من الملف الرئيسي لدالة في ملف آخر يسجّل موضعه في متغيرات عامة (أربع كتابات). الملفات
    # المستوردة لا تستدعي الملف الرئيسي، فآخر موضع مسجَّل هو الاستدعاء الجاري حين يقع الخطأ داخلها.

    def in_imported_code(self):
        return (self.program is not None and self.program.multi_file
                and self.module_key != self.program.main.key)

    USER_SITE = ir.LiteralStructType([I32, I32, I8P, I8P])      # { السطر، العمود، الملف، نص السطر }

    def user_site_global(self):
        """مؤشر إلى سجل موضع آخر استدعاء من الملف الرئيسي لدالة في ملف آخر (فارغ قبل أول استدعاء)."""
        if self._user_site is None:
            self._user_site = ir.GlobalVariable(self.module, self.USER_SITE.as_pointer(), name="_user_site")
            self._user_site.linkage = "internal"
            self._user_site.initializer = ir.Constant(self.USER_SITE.as_pointer(), None)
        return self._user_site

    def record_user_site(self, node, callee_module):
        """
        قبل استدعاء من الملف الرئيسي لدالة في ملف آخر: يسجّل موضع الاستدعاء. السجل ثابت لكل موضع في
        المصدر، فالتسجيل كتابة مؤشر واحد.
        """
        if (self.program is None or not self.program.multi_file or node is None
                or self.module_key != self.program.main.key or callee_module in (None, self.module_key)):
            return
        line, column = getattr(node, "line", 0), getattr(node, "column", 0)
        record = self._user_site_records.get((line, column))
        if record is None:
            source = self.source_lines[line - 1] if 1 <= line <= len(self.source_lines) else None
            if source is not None and len(source) > MAX_SNIPPET_WIDTH:
                source = source[:MAX_SNIPPET_WIDTH] + "…"
            pool = self.string_pool
            record = ir.GlobalVariable(self.module, self.USER_SITE, name=self.module.get_unique_name("_site"))
            record.linkage = "internal"
            record.global_constant = True
            record.initializer = ir.Constant(self.USER_SITE, [
                I32(line), I32(column), self.file_ptr(),
                pool.get_global_string_ptr(self.builder, source) if source is not None else ir.Constant(I8P, None),
            ])
            self._user_site_records[(line, column)] = record
        self.builder.store(record, self.user_site_global())

    def get_user_site_fn(self):
        """يطبع «موضع الاستدعاء في برنامجك» بعد رسالة خطأ وقع داخل ملف مستورَد (إن سُجّل موضع)."""
        if self._user_site_fn is not None:
            return self._user_site_fn
        site_global = self.user_site_global()
        fn = ir.Function(self.module, ir.FunctionType(VOID, []), name="_rt_user_site")
        fn.linkage = "internal"
        fn.attributes.add("noinline")
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        text = lambda t: self.string_pool.get_global_string_ptr(b, t)
        show, source_bb, done = (fn.append_basic_block(n) for n in ("show", "source", "done"))
        site = b.load(site_global)
        b.cbranch(b.icmp_unsigned("!=", site, ir.Constant(site.type, None)), show, done)
        b.position_at_end(show)
        field = lambda index: b.load(b.gep(site, [I32(0), I32(index)]))
        self.target.error_printf(self, b, [text("  موضع الاستدعاء في برنامجك: %s:%d:%d\n"),
                                 field(2), field(0), field(1)])
        source = field(3)
        b.cbranch(b.icmp_unsigned("!=", source, ir.Constant(I8P, None)), source_bb, done)
        b.position_at_end(source_bb)
        self.target.error_printf(self, b, [text("  %s\n"), source])
        b.branch(done)
        b.position_at_end(done)
        b.ret_void()
        self._user_site_fn = fn
        return fn

    def file_ptr(self, builder=None):
        """اسم الملف الجاري لرسائل التشغيل (فارغ في برنامج من ملف واحد)."""
        if self.file_label is None:
            return ir.Constant(I8P, None)
        return self.string_pool.get_global_string_ptr(builder or self.builder, self.file_label)

    def enter_module(self, key):
        """ينتقل إلى سياق وحدة (نصها ونطاقها الأعلى واسم ملفها) ويرجع مفتاح السياق السابق."""
        previous = self.module_key
        if key is None or key == previous or key not in self.module_tables:
            return previous
        module = self.program.by_key[key]
        self.module_key = key
        self.main_table = self.module_tables[key]
        self.source_code = module.code
        self.source_lines = module.code.splitlines()
        self.file_label = module.display if self.program.multi_file else None
        return previous

    def emit_runtime_error(self, node, message, args=()):
        """خطأ تشغيل غير مشروط (ما بعده في الكتلة لا يُنفَّذ)."""
        self.emit_runtime_error_if(I1(1), node, message, args)

    def require_str(self, val, node):
        """
        النص لاشيء لا يصلح لدوال النصوص والمقارنة: خطأ تشغيل بدل الانهيار. يرجع نص C منتهياً بصفر (i8*) لدوال
        وقت التشغيل التي تعمل على نصوص C (str_cstr: بايتات النص نفسها في الغالب، أو نسخة).
        """
        is_null = self.builder.icmp_unsigned("==", self.builder.extract_value(val, 0), ir.Constant(I8P, None))
        self.emit_runtime_error_if(
            is_null, node, "لا يمكن استخدام نص قيمته لاشيء هنا (تحقق منه أولاً: س != لاشيء)",
        )
        return self.str_cstr(val)

    # ---------------------------------------------------------------- قيمة النص (0.7.0)
    STR_NULL = ir.Constant(STR_TYPE, None)          # النص لاشيء: { لاشيء، 0، لاشيء }

    def str_cstr(self, val, b=None):
        """نص C لقيمة نص (لاشيء يبقى مؤشراً فارغاً)."""
        b = b or self.builder
        return b.call(self.runtime("str_cstr"), [b.extract_value(val, 0), b.extract_value(val, 1)])

    def fresh_str(self, text, b=None):
        """قيمة النص لبايتات مخزن جديد رجعت من _str_alloc (أو دالة تبني عليها)؛ المؤشر الفارغ يصير لاشيء."""
        b = b or self.builder
        null = ir.Constant(I8P, None)
        # الفرع الفارغ لا يُقرأ رأسه: نص لاشيء من مؤشر فارغ، وإلا القيمة من رأس المخزن
        start_bb = b.block
        fn = start_bb.function
        known_bb, done_bb = fn.append_basic_block("str_fresh"), fn.append_basic_block("str_fresh_done")
        b.cbranch(b.icmp_unsigned("==", text, null), done_bb, known_bb)
        b.position_at_end(known_bb)
        value = fresh_str(b, text)
        after_bb = b.block
        b.branch(done_bb)
        b.position_at_end(done_bb)
        phi = b.phi(STR_TYPE, name="text")
        phi.add_incoming(self.STR_NULL, start_bb)
        phi.add_incoming(value, after_bb)
        return phi

    def string_allocator_global(self):
        """«مخصص النص الجاري»: لاشيء (الافتراضي)، أو مخصص صريح يضبطه مدمج نصوص قبل نداء وقت التشغيل ويعيده."""
        if getattr(self, "_str_allocator", None) is None:
            g = ir.GlobalVariable(self.module, I8P, name="_meem_str_allocator")
            g.linkage = "internal"
            g.initializer = ir.Constant(I8P, None)
            self._str_allocator = g
            # وسطر المدمجة وملفها: موضع الكتلة في تقرير الكاشف
            self._str_allocator_line = ir.GlobalVariable(self.module, I32, name="_meem_str_line")
            self._str_allocator_line.linkage = "internal"
            self._str_allocator_line.initializer = I32(0)
            self._str_allocator_file = ir.GlobalVariable(self.module, I8P, name="_meem_str_file")
            self._str_allocator_file.linkage = "internal"
            self._str_allocator_file.initializer = ir.Constant(I8P, None)
        return self._str_allocator

    def allocator_arg(self, node):
        """وسيط المخصص الأخير لمدمجة نصوص إن وُجد (المحلل علّمه)، أو None (الافتراضي)."""
        if getattr(node, "sem_allocator_last", False):
            arg = node.args[-1]
            return None if allocators.is_default_allocator(arg) else arg
        return None

    def value_args(self, node):
        """وسائط المدمجة بلا وسيط المخصص الأخير."""
        return node.args[:-1] if getattr(node, "sem_allocator_last", False) else node.args

    def with_string_allocator(self, node, emit):
        """
        يولّد emit() (نداء يبني نصاً) والنصوص الجديدة من مخصص المدمجة الصريح إن مُرّر. الوسائط تُقيَّم قبلها،
        فما تبنيه هي يبقى من الافتراضي.
        """
        arg = self.allocator_arg(node)
        if arg is None:
            return emit()
        allocator, _ = self.eval_expr(arg)
        self.allocators().require_live(allocator, node, "حجز نص")
        g = self.string_allocator_global()
        # يُستعاد ما كان بعدها: مدمج بمخصص داخل وسيط مدمج آخر بمخصص (قائمة_من([دمج_نصوص(..., م)], م))
        previous = [self.builder.load(var) for var in (g, self._str_allocator_line, self._str_allocator_file)]
        self.builder.store(allocator, g)
        self.builder.store(I32(getattr(node, "line", 0)), self._str_allocator_line)
        self.builder.store(self.file_ptr(), self._str_allocator_file)
        result = emit()
        for var, value in zip((g, self._str_allocator_line, self._str_allocator_file), previous):
            self.builder.store(value, var)
        return result

    def str_free_buffer(self, b, val, allocator=None):
        """
        يعيد مخزن نص إلى مخصصه إن كان له مخزن: allocator (مخصص القاموس لنسخ مفاتيحه)، أو الافتراضي (حرر(نص)).
        """
        owner = b.extract_value(val, 2)
        fn = b.block.function
        free_bb, done_bb = fn.append_basic_block("str_free"), fn.append_basic_block("str_free_done")
        b.cbranch(b.icmp_unsigned("==", owner, ir.Constant(I8P, None)), done_bb, free_bb)
        b.position_at_end(free_bb)
        if allocator is not None:
            b.call(self.runtime("mem_free"), [allocator, owner])
            b.branch(done_bb)
        elif self.debug_mem:
            # مخزن داخلي (نسخة مفتاح القاموس) يُحرَّر مرتين: خطأ في المجمّع نفسه، يكشفه وضع الكشف
            runtime = self.allocators()
            status = b.call(runtime.function("free"), [runtime.default_value(), owner, I32(0), ir.Constant(I8P, None)])
            bad_bb = fn.append_basic_block("str_free_bad")
            b.cbranch(b.icmp_unsigned("!=", status, I32(0)), bad_bb, done_bb)
            b.position_at_end(bad_bb)
            _rc_internal_error(self, b, "مخزن نص داخلي يُحرَّر مرتين أو بمخصص آخر")
        else:
            b.call(self.extern("free", ir.FunctionType(VOID, [I8P])), [owner])
            b.branch(done_bb)
        b.position_at_end(done_bb)

    # ===================================================================
    #  أدوات الأنواع والتخزين
    # ===================================================================

    @staticmethod
    def is_aggregate(t):
        return isinstance(t, tuple) and t[0] in ("array", "struct", "slice")

    # ---------------------------------------------------------------- الطبقة المنخفضة: عناصر الذاكرة الخام
    def load_element(self, slot, storage_t):
        """قيمة عنصر من موضعه في كتلة أو شريحة: (القيمة، نوعها في اللغة). عنصر بحجم ثابت يُمدَّد إلى عدد أو كسر."""
        b = self.builder
        if is_sized(storage_t):
            base, bits, signed = SIZED_TYPES[storage_t[1]]
            raw = b.load(slot)
            if base == "float":
                return b.fpext(raw, DOUBLE), "float"
            if bits == 64:
                if not signed and not self._unchecked:
                    self.emit_runtime_error_if(
                        b.icmp_signed("<", raw, I64(0)), None,
                        f"القيمة في '{storage_t[1]}' أكبر من أن تتسع في عدد (أكبر من 9223372036854775807)")
                return raw, "int"
            return (b.sext(raw, I64) if signed else b.zext(raw, I64)), "int"
        return self.value_from_slot(slot, storage_t), storage_t

    def store_element(self, val, vtype, slot, storage_t, node, unchecked=False):
        """يكتب قيمة في عنصر كتلة أو شريحة. عنصر بحجم ثابت: يُفحص المدى (إلا مع بلا_فحص: يُقطع) ثم يُضيَّق."""
        b = self.builder
        if is_sized(storage_t):
            base, bits, signed = SIZED_TYPES[storage_t[1]]
            if base == "float":
                b.store(b.fptrunc(self.coerce(val, vtype, "float", node), ir.FloatType()), slot)
                return
            if bits == 64:
                if not signed and not unchecked:
                    self.emit_runtime_error_if(b.icmp_signed("<", val, I64(0)), node,
                                               f"القيمة %lld سالبة: لا تُكتب في '{storage_t[1]}'", [val])
                self.builder.store(val, slot)
                return
            if not unchecked:
                low, high = (-(1 << (bits - 1)), (1 << (bits - 1)) - 1) if signed else (0, (1 << bits) - 1)
                outside = b.or_(b.icmp_signed("<", val, I64(low)), b.icmp_signed(">", val, I64(high)))
                self.emit_runtime_error_if(
                    outside, node, f"القيمة %lld خارج مدى '{storage_t[1]}' (من {low} إلى {high})", [val])
                b = self.builder
            b.store(b.trunc(val, ir.IntType(bits)), slot)
            return
        # لا قيم مُدارة في الذاكرة الخام: كتابة بلا عدّ
        self.store_typed(self.coerce(val, vtype, storage_t, node), storage_t, slot)

    def execute_slice_loop(self, node, slice_ptr, slice_type):
        """لكل ع في شريحة: يمرّ على عناصرها بترتيبها. الطول يُقرأ مرة عند البدء (الشريحة قيمة لا تتغير)."""
        b = self.builder
        fixed = self.materialize(slice_ptr, slice_type)
        if self.debug_mem:
            self.check_slice_owner(fixed, node)
            b = self.builder
        data = b.load(b.gep(fixed, [I32(0), I32(0)]))
        length = b.load(b.gep(fixed, [I32(0), I32(1)]))
        elem_type = self.sem(node, "sem_item_type")
        idx_var = self.alloca(I64, name="slice_idx")
        b.store(I64(0), idx_var)
        item_alloc = self.new_var_slot(get_llvm_type(elem_type), node.item_name)
        self.register_slot(item_alloc, elem_type)
        self.symbol_table.set(node.item_name, item_alloc, elem_type)
        cond_bb = self.current_func.append_basic_block("slice_cond")
        body_bb = self.current_func.append_basic_block("slice_body")
        step_bb = self.current_func.append_basic_block("slice_step")
        after_bb = self.current_func.append_basic_block("slice_after")
        b.branch(cond_bb)
        b.position_at_end(cond_bb)
        b.cbranch(b.icmp_signed("<", b.load(idx_var), length), body_bb, after_bb)
        b.position_at_end(body_bb)
        value, value_t = self.load_element(b.gep(data, [b.load(idx_var)]), slice_type[1])
        self.assign(self.coerce(value, value_t, elem_type, node), elem_type, item_alloc)
        self.push_loop(step_bb, after_bb)
        for stmt in node.body:
            r = self.execute_statement(stmt)
            if r in ("RETURN", "BREAK", "CONTINUE"):
                break
        self.loop_stack.pop()
        if not self.builder.block.is_terminated:
            self.builder.branch(step_bb)
        b = self.builder
        b.position_at_end(step_bb)
        b.store(b.add(b.load(idx_var), I64(1)), idx_var)
        b.branch(cond_bb)
        b.position_at_end(after_bb)
        return None

    def block_bytes(self, ptr):
        """وضع الكشف: حجم الكتلة (بايتات) المسجَّل في رأسها."""
        b = self.builder
        return b.load(b.gep(self.mem_header(ptr), [I32(0), I32(6)]))

    def low_level_slot(self, container_val, container_type, idx_val, node):
        """موضع العنصر رقم idx في كتلة (مؤشر) أو شريحة، ونوع تخزينه."""
        b = self.builder
        unchecked = self._unchecked
        elem_t = container_type[1]
        elem_ty = get_llvm_type(elem_t)
        self._crossing = None
        if container_type[0] == "ptr":
            self.require_pointer(container_val, node)
            b = self.builder
            if self.debug_mem:
                # الكتلة مسجَّل حجمها: الفهرس خارجها خطأ تشغيل في وضع الكشف (ولا فحص في الوضع العادي)
                count = b.sdiv(self.block_bytes(container_val), self.sizeof(b, elem_ty))
                bad = b.or_(b.icmp_signed("<", idx_val, I64(0)), b.icmp_signed(">=", idx_val, count))
                self.emit_runtime_error_if(bad, node, "الفهرس %lld خارج الكتلة (عدد عناصرها %lld)", [idx_val, count])
                b = self.builder
            return b.gep(container_val, [idx_val]), elem_t
        data = b.load(b.gep(container_val, [I32(0), I32(0)]))
        length = b.load(b.gep(container_val, [I32(0), I32(1)]))
        if self.debug_mem:
            self.check_slice_owner(container_val, node)
            b = self.builder
        if not unchecked:
            bad = b.or_(b.icmp_signed("<", idx_val, I64(0)), b.icmp_signed(">=", idx_val, length))
            self.emit_runtime_error_if(bad, node, "الفهرس %lld خارج حدود الشريحة (طولها %lld)", [idx_val, length])
            b = self.builder
        return b.gep(data, [idx_val]), elem_t

    def check_slice_owner(self, slice_ptr, node):
        """وضع الكشف: شريحة أُخذت من كتلة حُرّرت (أو ساحة أُعيدت) لا تُستعمل."""
        b = self.builder
        owner = b.load(b.gep(slice_ptr, [I32(0), I32(2)]))
        check_bb = self.current_func.append_basic_block("slice_owner")
        after_bb = self.current_func.append_basic_block("slice_ok")
        b.cbranch(b.icmp_unsigned("!=", owner, ir.Constant(I8P, None)), check_bb, after_bb)
        b.position_at_end(check_bb)
        header = self.mem_header(owner)
        self.emit_runtime_error_if(
            self.mem_is_freed(header), node,
            "استعمال شريحة بعد تحرير كتلتها: " + self.mem_history_text().replace("الخانة", "الكتلة"),
            lambda: self.mem_lines(header),
        )
        self.builder.branch(after_bb)
        self.builder.position_at_end(after_bb)

    def coerce(self, val, from_t, to_t, node=None):
        if from_t == to_t:
            return val
        if from_t == "int" and to_t == "float":
            return self.builder.sitofp(val, DOUBLE)
        if from_t == "none" and to_t == "str":
            return self.STR_NULL
        if from_t == "none" and to_t == "rawptr":
            return val
        if from_t == "none" and is_pointer(to_t):
            return ir.Constant(get_llvm_type(to_t), None)      # لاشيء: المؤشر الفارغ بنوع المؤشر
        if from_t == "str" and to_t == "none":
            return self.builder.extract_value(val, 0)
        raise self.error(
            f"لا يمكن تحويل النوع '{type_to_arabic(from_t)}' إلى '{type_to_arabic(to_t)}'", node,
        )

    def alloca(self, ty, name=""):
        return self.alloca_builder.alloca(ty, name=name)

    def sizeof(self, b, ty):
        ptr = b.gep(ir.Constant(ty.as_pointer(), None), [I32(1)])
        return b.ptrtoint(ptr, I64)

    def store_typed(self, val, vtype, ptr):
        """كتابة خام بلا مساس بالعدّادات: لهيكل أو مصفوفة مؤقتة (view) لا تملك ما فيها."""
        if self.is_aggregate(vtype):
            val = self.builder.load(val)
        self.builder.store(val, ptr)

    # ---------------------------------------------------------------- ملكية القيم المُدارة
    def has_managed(self, t):
        """هل في قيمة من هذا النوع قيمة مُدارة بالقيمة (النص نفسه، أو داخل هيكل أو مصفوفة)؟"""
        known = self._managed.get(t)
        if known is None:
            if t in MANAGED_KINDS or (isinstance(t, tuple) and t[0] in MANAGED_KINDS):
                known = True
            elif isinstance(t, tuple) and t[0] == "array":
                known = self.has_managed(t[1])
            elif isinstance(t, tuple) and t[0] == "struct":
                self._managed[t] = False        # هيكل يحوي نفسه يمرّ بقائمة أو مؤشر، لا بالقيمة
                known = any(self.has_managed(ft) for ft in self.struct_layout(t)[1])
            else:
                known = False
            self._managed[t] = known
        return known

    # دوال وقت التشغيل التي تخص العدّ المرجعي وحده (runtime_lib)؛ لا يطلبها شيء منذ الخطوة 4 من ترحيل 0.7.0
    RC_RUNTIME = frozenset({"rc_alloc", "rc_report_sites", "str_retain", "str_release", "str_free", "box_retain",
                            "str_assign", "str_drop", "str_grow", "str_move", "box_dead", "box_release", "str_check"})

    def forbid_rc(self, what):
        """
        MEEM_FORBID_RC=1: كل مدخل إلى آلية العدّ خطأ داخلي. الإثبات الآلي قبل حذفها (docs/migration-log.md): المجموعة
        كلها تُشغَّل به، فبرنامج أو دالة تعتمد على العدّ تُفشلها.
        """
        if os.environ.get("MEEM_FORBID_RC") == "1":
            raise CompilerError(f"آلية العدّ المرجعي استُعملت ({what}) وهي ممنوعة بـ MEEM_FORBID_RC",
                                kind=PHASE_INTERNAL)

    def rc_fn(self, action, t):
        self.forbid_rc(f"rc_fn {action}")
        """دالة الزيادة (retain) أو التخلي (release) لهيكل أو مصفوفة: تمرّ على ما فيهما من قيم مُدارة."""
        key = (action, t)
        if key not in self._rc_fns:
            f = FnBuilder(self, f"_{action}_{len(self._rc_fns)}", VOID, [get_llvm_type(t).as_pointer()])
            self._rc_fns[key] = f.fn
            b, ptr = f.b, f.args[0]
            emit = lambda slot, slot_t: self._emit_rc(action, b, slot, slot_t, inline=True)
            if t[0] == "struct":
                for idx, field_t in enumerate(self.struct_layout(t)[1]):
                    emit(b.gep(ptr, [I32(0), I32(idx)]), field_t)
            else:
                f.count_loop(I64(t[2]), lambda i: emit(b.gep(ptr, [I32(0), i]), t[1]))
            b.ret_void()
        return self._rc_fns[key]

    def box_free_fn(self, t):
        """دالة إعادة قائمة أو قاموس من هذا النوع (انظر runtime_lib.build_box_free)."""
        key = ("free", box_free_key(self, t))
        if key not in self._rc_fns:
            build_box_free(self, key[1], f"_free_{len(self._rc_fns)}")
        return self._rc_fns[key]

    def _emit_rc_value(self, action, b, val, t, inline=False):
        self.forbid_rc(f"{action} {t}")
        """
        زيادة أو تخلٍّ عن قيمة مُدارة مفردة (نص، قائمة، قاموس). inline: المسار السريع مضمَّناً حيث يقف b
        (داخل الدوال المولَّدة لكل نوع، فيكون التخلي عن هيكل أو عناصر قائمة نداء واحداً لا نداء لكل حقل)؛
        وفي كود البرنامج نفسه نداء لدالة مشتركة (كود مولَّد أصغر).
        """
        if inline:
            if t == "str" or t == "none":
                (emit_str_retain if action == "retain" else emit_str_release)(self, b, val)
            elif action == "retain":
                emit_box_retain(self, b, b.bitcast(val, I8P))
            else:
                emit_box_release(self, b, b.bitcast(val, I8P), self.box_free_fn(t))
            return
        if t == "str" or t == "none":
            b.call(self.runtime(f"str_{action}"), [val])
        elif action == "retain":
            b.call(self.runtime("box_retain"), [b.bitcast(val, I8P)])
        else:
            b.call(self.runtime("box_release"), [b.bitcast(val, I8P), self.box_free_fn(t)])

    def _emit_rc(self, action, b, ptr, t, inline=False):
        if not self.has_managed(t):
            return
        if self.is_aggregate(t):
            b.call(self.rc_fn(action, t), [ptr])
        else:
            self._emit_rc_value(action, b, b.load(ptr), t, inline)

    def emit_retain_slot(self, b, ptr, t):
        """مرجع جديد لكل قيمة مُدارة في الموضع (بعد نسخ محتواه إليه)."""
        self._emit_rc("retain", b, ptr, t)

    def emit_release_slot(self, b, ptr, t):
        """التخلي عن كل قيمة مُدارة في موضع تنتهي حياته أو يُستبدل محتواه."""
        self._emit_rc("release", b, ptr, t)

    def emit_retain(self, val, t):
        """مرجع جديد لقيمة (المركّبة تُمثَّل بمؤشر إلى موضعها)."""
        if self.has_managed(t):
            if self.is_aggregate(t):
                self.builder.call(self.rc_fn("retain", t), [val])
            else:
                self._emit_rc_value("retain", self.builder, val, t)

    def assign(self, val, vtype, ptr):
        """
        دالة التخزين الواحدة في موضع قائم (متغير، حقل، عنصر، خانة): الموضع يملك مرجعاً لما فيه،
        فيُزاد الجديد ثم يُتخلى عن القديم (بهذا الترتيب، فيصح إسناد الموضع إلى نفسه).
        """
        if not self.has_managed(vtype):
            return self.store_typed(val, vtype, ptr)
        b = self.builder
        if self.is_aggregate(vtype):
            new = b.load(val)
            old = self.scratch_slot(vtype)
            b.store(b.load(ptr), old)
            b.store(new, ptr)
            self.emit_retain_slot(b, ptr, vtype)
            self.emit_release_slot(b, old, vtype)
        elif vtype == "str":
            self.hot_call(self.runtime("str_move" if self.take_temp(val) else "str_assign"), [ptr, val])
        else:
            if not self.take_temp(val):
                self.emit_retain(val, vtype)
            old = b.load(ptr)
            b.store(val, ptr)
            self._emit_rc_value("release", b, old, vtype)

    def hot_call(self, fn, args):
        """
        نداء دالة تشغيل مشتركة صغيرة. داخل حلقة يُضمَّن جسمها في موضع النداء (LLVM، بسمة على النداء نفسه):
        الحلقات حيث يُصرف الزمن؛ وخارجها يبقى نداءً فيبقى الكود المولَّد صغيراً وزمن ترجمته قصيراً.
        """
        if self.loop_stack:
            self.needs_inliner = True
            return self.builder.call(fn, args, attrs=("alwaysinline",))
        return self.builder.call(fn, args)

    def init_slot(self, val, vtype, ptr):
        """التخزين في موضع جديد لا قيمة سابقة فيه (عنصر أُلحق بقائمة، خانة جديد()): مرجع جديد بلا تخلٍّ."""
        self.store_typed(val, vtype, ptr)
        if self.is_aggregate(vtype) or not self.take_temp(val):
            self.emit_retain_slot(self.builder, ptr, vtype)

    def scratch_slot(self, vtype):
        llvm_ty = get_llvm_type(vtype)
        key = str(llvm_ty)
        if key not in self.frame.scratch:
            self.frame.scratch[key] = self.alloca(llvm_ty, name="assign_old")
        return self.frame.scratch[key]

    def own_temp(self, val, vtype):
        """
        يسجّل قيمة مملوكة (+1) في مؤقتات الجملة الجارية: يُتخلى عنها عند نهايتها. موضعها مصفَّر عند
        دخول الدالة وبعد كل تخلٍّ، فمسار لم يُنشئها لا يتخلى عن شيء. يرجع القيمة (للمركّبة: موضعها).
        """
        if not self.has_managed(vtype):
            return val                  # لا عدّ لهذا النوع (النص منذ 0.7.0): لا مؤقت يُتخلى عنه
        frame = self.frame
        if not frame.temp_frames:
            frame.temp_frames.append([])
        if frame.conditional == 0 and not self.is_aggregate(vtype):
            # قيمة تُحسب في مسار الجملة المستقيم: موضع حسابها يسبق نهاية الجملة في كل مسار، فيُتخلى عنها
            # هناك مباشرة بلا موضع وسيط. (ما يُحسب في فرع مشروط من التعبير يحتاج الموضع المصفَّر.)
            frame.temp_frames[-1].append((None, vtype, val))
            frame.last_temp = (val, None, frame.temp_frames[-1], None)
            return val
        llvm_ty = get_llvm_type(vtype)
        key = str(llvm_ty)
        pool = frame.temp_pool.setdefault(key, [])
        used = frame.temp_used.get(key, 0)
        if used == len(pool):
            slot = self.alloca(llvm_ty, name="owned_tmp")
            self.alloca_builder.store(ir.Constant(llvm_ty, None), slot)
            pool.append(slot)
        slot = pool[used]
        frame.temp_used[key] = used + 1
        aggregate = self.is_aggregate(vtype)
        saved = self.builder.store(self.builder.load(val) if aggregate else val, slot)
        frame.temp_frames[-1].append((slot, vtype, None))
        frame.last_temp = None if aggregate else (val, saved, frame.temp_frames[-1], key)
        return slot if aggregate else val

    def take_temp(self, val):
        """
        النقل: القيمة المخزَّنة الآن هي آخر مؤقت مملوك سُجّل (ناتج تعبير الطرف الأيمن نفسه)، فيأخذ الموضع
        مرجعها بدل أن يُزاد ثم يُنقص عند نهاية الجملة. المؤقت يُسحب من قائمته وتُحذف تعليمة حفظه.
        يرجع صواب إن نُقلت (فعلى المستدعي ألا يزيد العدّاد).
        """
        frame = self.frame
        last = frame.last_temp
        if last is None or last[0] is not val or not last[2] or frame.temp_frames[-1] is not last[2]:
            return False
        _value, saved, temps, key = last
        if saved is None:
            if temps[-1][2] is not val:
                return False
        else:
            if temps[-1][0] is not saved.operands[1]:
                return False
            saved.parent.instructions.remove(saved)
            frame.temp_used[key] -= 1
        temps.pop()
        frame.last_temp = None
        return True

    def hold(self, val, vtype):
        """يُبقي قيمة مستعارة حية حتى نهاية الجملة (مرجع إضافي في مؤقتاتها)."""
        self.emit_retain(val, vtype)
        return self.own_temp(val, vtype)

    def flush_temps(self, temps, clear=True):
        """التخلي عن مؤقتات مملوكة وتصفير مواضعها."""
        b = self.builder
        if not b.block.is_terminated:
            for slot, vtype, direct in reversed(temps):
                if slot is None:
                    self._emit_rc_value("release", b, direct, vtype)
                    continue
                if vtype == "str":
                    b.call(self.runtime("str_drop"), [slot])
                    continue
                self.emit_release_slot(b, slot, vtype)
                b.store(ir.Constant(slot.type.pointee, None), slot)
        if clear:
            del temps[:]

    def flush_frames(self, start=0):
        """عند قفزة تتجاوز نهايات الجمل (ارجع، توقف، تجاوز): التخلي عن مؤقتات الجمل المتروكة."""
        for temps in reversed(self.frame.temp_frames[start:]):
            self.flush_temps(temps, clear=False)

    def register_slot(self, slot, vtype):
        """متغير مسمّى قد يحمل قيمة مُدارة: يُتخلى عنه عند خروج دالته (والعام عند النهاية في وضع الكشف)."""
        if self.has_managed(vtype) or vtype == "none":
            owner = self.frame.locals if isinstance(slot, ir.AllocaInstr) else self.global_slots
            owner[id(slot)] = [slot, vtype]

    def has_dangerous_call(self, node):
        """
        هل في التعبير استدعاء قد يزيل قيمة من موضعها أثناء الجملة (دالة مستخدم أو خارجية، أو مدمجة
        تحذف أو تحرر)؟ عندها تُمسك القيم المقروءة من مواضع غير محلية حتى نهاية الجملة.
        """
        if isinstance(node, (list, tuple)):
            return any(self.has_dangerous_call(item) for item in node)
        if not isinstance(node, ASTNode):
            return False
        # الجواب يُحفظ على العقدة: الاسم يُحل في نطاق موضعها، وهو ثابت لها
        known = node.__dict__.get("rc_dangerous")
        if known is not None:
            return known
        dangerous = False
        if isinstance(node, FuncCallNode):
            builtin = resolve_builtin(node.name, self.symbol_table)
            if builtin is None:
                dangerous = not self.symbol_table.contains_struct(node.name)
            else:
                dangerous = builtin.releases
        if not dangerous:
            dangerous = any(self.has_dangerous_call(value) for key, value in node.__dict__.items()
                            if key != "read_for" and isinstance(value, (ASTNode, list, tuple)))
        node.rc_dangerous = dangerous
        return dangerous

    def mark_endangered(self, root):
        """
        لكل عقدة في تعابير الجملة: هل يُنفَّذ استدعاء خطر بين قراءتها والفراغ منها؟ أي هل في أحد أسلافها ابن
        غير الذي تقع فيه يحوي استدعاء خطراً، أو هل تقع بين وسائط دالة مستخدم (معاملاتها مستعارة، وجسمها قد
        يزيل القيمة من موضعها). المدمجة والدالة الخارجية اللتان تقع العقدة بين وسائطهما لا تُحسبان: تفرغان
        من الوسيط قبل أن تعودا. ترتيب تقييم الإخوة لا يُفترض (القيمة تُقيَّم أحياناً قبل الموضع).
        """
        marks = {}
        dangerous = {}

        def is_dangerous(node):
            key = id(node)
            if key not in dangerous:
                dangerous[key] = self.has_dangerous_call(node)
            return dangerous[key]

        def children(node):
            if isinstance(node, (list, tuple)):
                return [item for item in node if isinstance(item, (ASTNode, list, tuple))]
            return [value for value in vars(node).values() if isinstance(value, (ASTNode, list, tuple))]

        def walk(node, outside):
            if isinstance(node, ASTNode):
                marks[id(node)] = outside
                if isinstance(node, FuncCallNode) and self.is_user_function(node.name):
                    outside = True      # المعاملات مستعارة: على المستدعي أن يُبقي وسائطه حية طوال الاستدعاء
            kids = children(node)
            if isinstance(getattr(node, "var_name", None), str):
                # اسم[فهرس] والحاوية اسم: قراءتها يهددها ما في الفهرس (والقيمة المسندة) أيضاً
                marks[("container", id(node))] = outside or any(is_dangerous(kid) for kid in kids)
            for kid in kids:
                walk(kid, outside or any(is_dangerous(other) for other in kids if other is not kid))

        if root is not None:
            walk(root, False)
        return marks

    def is_user_function(self, name):
        """دالة معرَّفة بلغة ميم (لا مدمجة، ولا منشئ هيكل، ولا دالة C خارجية)."""
        if resolve_builtin(name, self.symbol_table) is not None or not self.symbol_table.contains_function(name):
            return False
        return not self.symbol_table.get_function(name).get("extern")

    @staticmethod
    def statement_header(node):
        """تعابير الجملة نفسها دون أجسام الجمل المتداخلة فيها (لكلٍّ منها جملته)."""
        if isinstance(node, (IfNode, WhileNode)):
            return node.condition
        if isinstance(node, ForInNode):
            return node.iterable_expr
        if isinstance(node, SwitchNode):
            return [node.expr] + [case.patterns for case in node.cases]
        if isinstance(node, (FuncDefNode, StructDefNode, ExternFuncNode)):
            return None
        return node

    def value_from_slot(self, ptr, vtype, name=""):
        if self.is_aggregate(vtype):
            return ptr
        if name:
            return self.builder.load(ptr, name=name)
        return self.builder.load(ptr)

    def load_for_call(self, val, vtype):
        """قيمة جاهزة للتمرير بالقيمة إلى دالة مساعدة."""
        if self.is_aggregate(vtype):
            return self.builder.load(val)
        return val

    @property
    def in_function(self):
        return self.current_func is not self.main_func

    def new_var_slot(self, llvm_ty, name):
        """موضع تخزين لمتغير مسمّى: متغير LLVM عام في البرنامج الرئيسي (كي تراه الدوال)،
        و alloca محلية داخل الدوال."""
        if self.in_function:
            slot = self.alloca(llvm_ty, name=name)
            # تهيئة صفرية عند دخول الدالة: متغير لم يُسند له بعد لا يكشف محتوى المكدس
            self.alloca_builder.store(ir.Constant(llvm_ty, None), slot)
            return slot
        gvar = ir.GlobalVariable(self.module, llvm_ty, name=self.module.get_unique_name(f"g_{name}"))
        gvar.linkage = "internal"
        gvar.initializer = ir.Constant(llvm_ty, None)
        return gvar

    def has_assign_target(self, name):
        """هل الإسناد إلى هذا الاسم يعدّل متغيراً موجوداً؟ (داخل الدوال: المحلي أو المصرّح بـ 'عام' فقط)"""
        if self.in_function:
            return self.symbol_table.contains_locally(name)
        return self.symbol_table.contains(name)

    def register_struct(self, node):
        """
        يسجّل هيكلاً من تعليق المحلل على تعريفه (أسماء الحقول وأنواعها) ويعلن نوع LLVM المسمّى له.
        تعريف بلا تعليق: هيكل بحقول بلا أنواع لم يُنشأ قط، فلا قيمة منه في البرنامج.
        """
        # مع الهيكل تُسجَّل كل هياكل البرنامج المعروفة: حقل قد يذكر هيكلاً معرَّفاً بعد هذا
        for name, layout in getattr(node, "sem_struct_table", {}).items():
            if name not in self.structs:
                self.structs[name] = layout
        for name in list(self.structs):
            llvm_ty = STRUCT_LLVM_TYPES[name]
            if llvm_ty.is_opaque:
                llvm_ty.set_body(*[get_llvm_type(t) for t in self.structs[name][1]])

    def struct_layout(self, struct_type):
        """(أسماء الحقول، أنواعها) لنوع هيكل، من سجل الهياكل."""
        return self.structs[struct_type[1]]

    def sem(self, node, attr="sem_type"):
        """نوع علّقه المحلل الدلالي على العقدة."""
        t = getattr(node, attr, _MISSING)
        if t is _MISSING:
            raise self.error(
                f"عقدة '{type(node).__name__}' بلا نوع من المحلل الدلالي ({attr})", node, kind=PHASE_INTERNAL,
            )
        return t

    def materialize(self, val, vtype):
        """ينسخ قيمة مركّبة (هيكل/مصفوفة) إلى موضع مؤقت مستقل عن الحاوية التي أُخذت منها."""
        if not self.is_aggregate(vtype):
            return val
        if self.has_managed(vtype):
            # النسخة تملك مراجعها: ما في الأصل قد يُتخلى عنه قبل أن تُستعمل النسخة
            tmp = self.own_temp(val, vtype)
            self.emit_retain_slot(self.builder, tmp, vtype)
            return tmp
        tmp = self.alloca(get_llvm_type(vtype), name="arg_copy")
        self.builder.store(self.builder.load(val), tmp)
        return tmp

    def needs_own_copy(self, node, vtype):
        """
        هيكل أو مصفوفة مقروءة من موضع غير خاص وفيها قيم مُدارة، وفي الجملة استدعاء قد يزيلها من ذلك الموضع
        قبل الفراغ منها (ومنه دالة المستخدم التي تُمرَّر إليها: معاملها مستعار): تُنسخ بمراجعها.
        """
        return (OWNERSHIP.get(type(node)) in ("place", "call") and self.has_managed(vtype)
                and self.is_endangered(node) and not self.is_private_local(node))

    def eval_all(self, nodes):
        """
        يقيّم عدة تعابير بالترتيب (وسائط، عناصر قائمة...). القيمة المركّبة تُمثَّل بمؤشر إلى موضعها،
        وقد يكون داخل مخزن قائمة أو قاموس؛ فإن كان في التعابير التالية استدعاء (قد يكبّر الحاوية
        فيتحرك مخزنها) ننسخها الآن، كي لا نقرأ لاحقاً من ذاكرة محرَّرة.
        """
        results = []
        for i, node in enumerate(nodes):
            val, vtype = self.eval_expr(node)
            if self.is_aggregate(vtype) and (contains_call(nodes[i + 1:]) or self.needs_own_copy(node, vtype)):
                val = self.materialize(val, vtype)
            results.append((val, vtype))
        return results

    # ===================================================================
    #  القوائم والقواميس والمصفوفات الحرفية: نوعها (ومنه نوع عناصرها) هو ما علّقه المحلل الدلالي
    #  ([] و {} بلا عناصر، أعداد حيث يُنتظر كسر، قائمة حرفية حيث تُنتظر مصفوفة)
    # ===================================================================

    def build_literal(self, node):
        literal_type = self.sem(node)
        if literal_type[0] == "array":
            return self.build_array(node, literal_type)
        if literal_type[0] == "list":
            return self.build_list(node, literal_type)
        return self.build_dict(node, literal_type)

    def build_array(self, node, array_type):
        base_type = array_type[1]
        elements = self.eval_all(node.elements)
        arr_llvm_ty = ir.ArrayType(get_llvm_type(base_type), len(elements))
        arr_ptr = self.alloca(arr_llvm_ty, name="static_arr")
        for idx, (e_val, e_type) in enumerate(elements):
            e_val = self.coerce(e_val, e_type, base_type, node)
            e_ptr = self.builder.gep(arr_ptr, [I32(0), I32(idx)])
            self.store_typed(e_val, base_type, e_ptr)
        return arr_ptr, array_type

    def build_list(self, node, list_type):
        base_type = list_type[1]
        elements = self.eval_all(node.elements)
        count = len(elements)
        elem_llvm_ty = get_llvm_type(base_type)
        b = self.builder

        # الرأس على الكومة: القائمة قيمة مرجعية تبقى صالحة بعد انتهاء الدالة التي أنشأتها
        list_ptr, typed_mem = emit_new_list(self, b, elem_llvm_ty, I32(max(4, count)))
        for idx, (e_val, e_type) in enumerate(elements):
            e_val = self.coerce(e_val, e_type, base_type, node)
            e_ptr = self.builder.gep(typed_mem, [I32(idx)])
            self.init_slot(e_val, base_type, e_ptr)
        self.builder.store(I32(count), self.builder.gep(list_ptr, [I32(0), I32(1)]))
        return list_ptr, list_type

    def build_dict(self, node, dict_type):
        flat_nodes = [e for pair in zip(node.keys, node.values) for e in pair]
        flat = self.eval_all(flat_nodes)
        rt = self.dict_runtime(dict_type[1], dict_type[2], node)
        hdr = self.builder.call(rt["new"], [])
        for (k_val, k_type), (v_val, v_type) in zip(flat[0::2], flat[1::2]):
            self.dict_set(hdr, dict_type, k_val, k_type, v_val, v_type, node)
        return hdr, dict_type

    def declare_var(self, name, val, vtype, is_const=False):
        slot = self.new_var_slot(get_llvm_type(vtype), name)
        self.register_slot(slot, vtype)
        self.assign(val, vtype, slot)       # الجملة قد تتكرر (حلقة): في الموضع قيمة الدورة السابقة
        self.symbol_table.set(name, slot, vtype, is_const=is_const)
        return slot

    def lookup_var(self, name, node):
        home = getattr(node, "sem_module", None)
        if home is not None:            # ثابت من وحدة مستوردة: يعيش في نطاقها الأعلى (علّقه المحلل)
            return self.module_tables[home].get(name)
        if not self.symbol_table.contains(name):
            names = []
            scope = self.symbol_table
            while scope is not None:
                names.extend(scope.symbols.keys())
                scope = scope.parent
            raise self.error(
                f"المتغير '{name}' غير معرف", node,
                hint=did_you_mean(name, names), length=len(name),
            )
        return self.symbol_table.get(name)

    def param_llvm_type(self, t):
        if self.is_aggregate(t):
            return get_llvm_type(t).as_pointer()
        return get_llvm_type(t)

    # ===================================================================
    #  نصوص مساعدة (منطقي / رمز / طول)
    # ===================================================================

    def get_bool_str_ptr(self, bool_val):
        t_ptr = self.string_pool.get_global_string_ptr(self.builder, "صواب")
        f_ptr = self.string_pool.get_global_string_ptr(self.builder, "خطاء")
        return self.builder.select(bool_val, t_ptr, f_ptr)

    def str_literal(self, text):
        """
        قيمة نص حرفيّة: في الصورة برأس نص خالد { الطول، عدّاد لا يبلغ الصفر } قبل البايتات.
        (string_pool لنصوص C الداخلية: صيغ الطباعة والرسائل؛ ليست قيماً في اللغة.)
        """
        literal = self._str_literals.get(text)
        if literal is None:
            # بايتات ثابتة منتهية بصفر، والقيمة { البايتات، طولها، لاشيء }: النص الحرفيّ لا يُلحق به ولا يُحرَّر
            encoded = text.encode("utf-8")
            body_ty = ir.ArrayType(I8, len(encoded) + 1)
            body = ir.GlobalVariable(self.module, body_ty, name=f"str_lit_{len(self._str_literals)}")
            body.linkage = "internal"
            body.global_constant = True
            body.initializer = ir.Constant(body_ty, bytearray(encoded + b"\0"))
            literal = self._str_literals[text] = ir.Constant(STR_TYPE, [
                body.gep([I32(0), I32(0)]), I64(len(encoded)), ir.Constant(I8P, None)])
        return literal

    def rc_debug_globals(self):
        """
        حالة كاشف القيم المُدارة (--debug-mem): رأس قائمة الحيّ منها (مزدوجة الربط عبر رؤوس الكشف)،
        عدد ما أُنشئ وما بقي حياً، وسطر الجملة الجارية وملفها (موضع الإنشاء المسجَّل في كل قيمة).
        """
        if self._rc_debug is None:
            def gvar(name, ty):
                g = ir.GlobalVariable(self.module, ty, name=name)
                g.linkage = "internal"
                g.initializer = ir.Constant(ty, None)
                return g
            counters = ir.ArrayType(I64, 4)
            self._rc_debug = {
                "head": gvar("_rc_live_head", RC_DEBUG.as_pointer()), "line": gvar("_rc_line", I32),
                "file": gvar("_rc_file", I8P), "live": gvar("_rc_live", counters), "total": gvar("_rc_total", counters),
            }
        return self._rc_debug

    def rc_debug_register(self, b, header, kind):
        self.forbid_rc("rc_debug_register")
        """وضع الكشف: يملأ رأس الكشف لقيمة مُدارة أُنشئت للتو ويضمّها إلى قائمة الحيّ (من دالة الإنشاء الواحدة)."""
        g = self.rc_debug_globals()
        field = lambda index: b.gep(header, [I32(0), I32(index)])
        as_raw = lambda h: b.bitcast(h, I8P)
        head = b.load(g["head"])
        b.store(I64(RC_MAGIC_LIVE), field(0))
        b.store(ir.Constant(I8P, None), field(1))
        b.store(as_raw(head), field(2))
        b.store(b.load(g["file"]), field(3))
        b.store(b.load(g["line"]), field(4))
        b.store(kind, field(5))
        with b.if_then(b.icmp_unsigned("!=", head, ir.Constant(head.type, None))):
            b.store(as_raw(header), b.gep(head, [I32(0), I32(1)]))
        b.store(header, g["head"])
        for name in ("live", "total"):
            counter = b.gep(g[name], [I32(0), kind])
            b.store(b.add(b.load(counter), I64(1)), counter)

    def rc_debug_relink(self, b, header):
        """وضع الكشف: قيمة مُدارة نقلها realloc (إلحاق في المكان): جاراها في قائمة الحيّ يشيران إلى موضعها الجديد."""
        g = self.rc_debug_globals()
        field = lambda index: b.gep(header, [I32(0), I32(index)])
        typed = lambda raw: b.bitcast(raw, RC_DEBUG.as_pointer())
        as_raw = b.bitcast(header, I8P)
        prev, nxt = b.load(field(1)), b.load(field(2))
        null = ir.Constant(I8P, None)
        with b.if_else(b.icmp_unsigned("!=", prev, null)) as (has_prev, is_head):
            with has_prev:
                b.store(as_raw, b.gep(typed(prev), [I32(0), I32(2)]))
            with is_head:
                b.store(header, g["head"])
        with b.if_then(b.icmp_unsigned("!=", nxt, null)):
            b.store(as_raw, b.gep(typed(nxt), [I32(0), I32(1)]))

    def rc_debug_retire(self, b, header, kind):
        """وضع الكشف: قيمة مُدارة حُرّرت؛ تخرج من قائمة الحيّ ويُعلَّم رأسها، وذاكرتها تبقى محجورة."""
        g = self.rc_debug_globals()
        field = lambda index: b.gep(header, [I32(0), I32(index)])
        typed = lambda raw: b.bitcast(raw, RC_DEBUG.as_pointer())
        prev, nxt = b.load(field(1)), b.load(field(2))
        null = ir.Constant(I8P, None)
        with b.if_else(b.icmp_unsigned("!=", prev, null)) as (has_prev, is_head):
            with has_prev:
                b.store(nxt, b.gep(typed(prev), [I32(0), I32(2)]))
            with is_head:
                b.store(typed(nxt), g["head"])
        with b.if_then(b.icmp_unsigned("!=", nxt, null)):
            b.store(prev, b.gep(typed(nxt), [I32(0), I32(1)]))
        b.store(I64(RC_MAGIC_DEAD), field(0))
        counter = b.gep(g["live"], [I32(0), kind])
        b.store(b.sub(b.load(counter), I64(1)), counter)

    def emit_rc_report(self):
        """
        تقرير القيم المُدارة عند النهاية الطبيعية (على stderr): ما بقي حياً منها بموضع إنشائه.
        الشرط المطلوب «صفر باقٍ» (docs/refcount.md، الباب 7).
        """
        b = self.builder
        g = self.rc_debug_globals()
        text = lambda t: self.string_pool.get_global_string_ptr(b, t)
        count = lambda name, kind: b.load(b.gep(g[name], [I32(0), I32(kind)]))
        kinds = (RC_KIND_STR, RC_KIND_LIST, RC_KIND_DICT)
        live = [count("live", k) for k in kinds]
        total = [count("total", k) for k in kinds]
        all_live = b.add(b.add(live[0], live[1]), live[2])
        all_total = b.add(b.add(total[0], total[1]), total[2])
        self.target.flush_output(self, b)
        with b.if_then(b.icmp_signed(">", all_total, I64(0))):
            with b.if_else(b.icmp_signed("==", all_live, I64(0))) as (clean, leaked):
                with clean:
                    if self.rc_report_all:
                        self.target.error_printf(self, b, [text("[ذاكرة] كل القيم المُدارة حُرّرت (عددها %lld).\n"),
                                                 all_total])
                with leaked:
                    self.target.error_printf(self, b, [text(
                        "[ذاكرة] قيم مُدارة لم تُحرَّر: %lld من %lld (نصوص %lld، قوائم %lld، قواميس %lld)\n"),
                        all_live, all_total, *live])
                    b.call(self.runtime("rc_report_sites"), [b.load(g["head"]), all_live])

    def get_char_str_ptr(self, char_code_point):
        self.str_counter += 1
        buf_type = ir.ArrayType(I8, 8)
        buf_var = self.alloca(buf_type, name=f"char_buf_{self.str_counter}")
        buf_ptr = self.builder.gep(buf_var, [I32(0), I32(0)])
        self.builder.call(self.utf8_encode_fn, [char_code_point, buf_ptr])
        return buf_ptr

    def get_utf8_len_fn(self):
        """طول النص بعدد الأحرف (وليس البايتات) — مهم للنصوص العربية."""
        return self.runtime("utf8_len")

    def float_text(self, val):
        """نص الكسر بأقصر تمثيل يعود للقيمة نفسها (انظر runtime_lib._fmt_double)."""
        buf = self.alloca(ir.ArrayType(I8, FLOAT_TEXT_SIZE), name="float_text")
        ptr = self.builder.gep(buf, [I32(0), I32(0)])
        self.builder.call(self.runtime("fmt_double"), [val, ptr])
        return ptr

    def printable_str(self, val):
        """
        (بايتات النص، طولها) للطباعة والدمج: النص لاشيء يُعرض «لاشيء» (بدل ما تطبعه مكتبة C لمؤشر فارغ).
        """
        b = self.builder
        none_text = self.string_pool.get_global_string_ptr(b, "لاشيء")
        data = b.extract_value(val, 0)
        missing = b.icmp_unsigned("==", data, ir.Constant(I8P, None))
        return (b.select(missing, none_text, data),
                b.select(missing, I64(len("لاشيء".encode("utf-8"))), b.extract_value(val, 1)))

    def text_pieces(self, parts, node):
        """
        قطع نص مدموج من قيم مفردة: قائمة (مؤشر البايتات، طولها i64) بترتيبها، ومجموع الأطوال. القطع تُنسخ
        بـ memcpy (لا snprintf: آلة printf تكلّف أضعاف النسخ، وهي في musl أبطأ بمراتب؛ docs/performance.md).
        النص طوله من رأسه، والعدد الصحيح يُكتب في مخزن على المكدس، والباقي نصوص قصيرة تُقاس بـ strlen.
        """
        b = self.builder
        strlen = self.extern("strlen", ir.FunctionType(I64, [I8P]))
        pieces = []
        for val, vtype in parts:
            if vtype == "str":
                pieces.append(self.printable_str(val))
            elif vtype == "int":
                buf = b.bitcast(self.alloca(ir.ArrayType(I8, 24), name="int_text"), I8P)
                pieces.append((buf, b.call(self.runtime("int_text"), [val, buf])))
            elif vtype in ("float", "bool", "char", "none"):
                text = (self.float_text(val) if vtype == "float" else self.get_bool_str_ptr(val) if vtype == "bool"
                        else self.get_char_str_ptr(val) if vtype == "char"
                        else self.string_pool.get_global_string_ptr(b, "لاشيء"))
                pieces.append((text, b.call(strlen, [text])))
            else:
                raise self.error(f"لا يمكن دمج النوع '{type_to_arabic(vtype)}' مع النصوص", node)
        total = I64(0)
        for _text, length in pieces:
            total = b.add(total, length)
        return pieces, total

    def write_pieces(self, target, pieces):
        """ينسخ القطع متتابعة ابتداءً من target ويكتب الصفر المنهي بعدها."""
        b = self.builder
        memcpy = self.extern("memcpy", ir.FunctionType(I8P, [I8P, I8P, I64]))
        at = target
        for text, length in pieces:
            b.call(memcpy, [at, text, length])
            at = b.gep(at, [length])
        b.store(I8(0), at)

    def emit_to_string(self, parts, node):
        """يدمج قيماً مفردة (قيمة، نوع) في نص جديد على الكومة."""
        pieces, total = self.text_pieces(parts, node)
        buf_ptr = self.builder.call(self.runtime("str_alloc"), [total])
        self.write_pieces(buf_ptr, pieces)
        return make_str(self.builder, buf_ptr, total, self.builder.gep(buf_ptr, [I64(-STR_BUF_HEAD)]))

    # ===================================================================
    #  الإدخال وتحويل النصوص إلى أعداد
    # ===================================================================

    def extern(self, name, fn_type):
        """يصرّح عن دالة C خارجية عند أول حاجة إليها."""
        if name not in self._externs:
            self._externs[name] = ir.Function(self.module, fn_type, name=name)
        return self._externs[name]

    def extern_global(self, name, ty):
        """متغير عام من مكتبة C (stdout، stdin) يُصرَّح به عند أول حاجة."""
        key = ("global", name)
        if key not in self._externs:
            self._externs[key] = ir.GlobalVariable(self.module, ty, name=name)
        return self._externs[key]

    def uses_program_args(self):
        return self._program_args is not None

    def program_args_globals(self):
        """
        (عدد وسائط البرنامج i32، مصفوفتها i8**) لـ نظام.وسائط(). الملف المبني يملؤهما في دالة البدء من argv؛
        والتشغيل المباشر يكتبهما المجمّع قبل التنفيذ (compile_and_run). يُنشآن عند أول طلب.
        """
        if self._program_args is None:
            argc = ir.GlobalVariable(self.module, I32, name="_meem_argc")
            argc.initializer = I32(0)
            argv = ir.GlobalVariable(self.module, I8P.as_pointer(), name="_meem_argv")
            argv.initializer = ir.Constant(I8P.as_pointer(), None)
            self._program_args = (argc, argv)
        return self._program_args

    def allocators(self):
        """وقت تشغيل المخصصات (allocators.py): حالات النظام والافتراضي ودوال الحجز والتحرير، عند أول حاجة."""
        if self._allocators is None:
            self._allocators = allocators.AllocatorRuntime(self)
        return self._allocators

    def runtime(self, name):
        """دالة مساعدة من runtime_lib تُولَّد عند أول طلب."""
        if name in self.RC_RUNTIME:
            self.forbid_rc(name)
        if name not in self._runtime_fns:
            self._runtime_fns[name] = RUNTIME_BUILDERS[name](self)
        return self._runtime_fns[name]

    def copy_fn(self, t):
        """دالة النسخ العميق لنوع (انظر runtime_lib.build_copy_fn)."""
        if t not in self._copy_fns:
            build_copy_fn(self, t, f"_copy_{len(self._copy_fns)}")
        return self._copy_fns[t]

    def copy_depth_var(self):
        """عدّاد عمق النسخ الجاري، ومعه موضع استدعاء نسخ() لرسالة الخطأ."""
        if self._copy_globals is None:
            def gvar(name, ty):
                g = ir.GlobalVariable(self.module, ty, name=name)
                g.linkage = "internal"
                g.initializer = ir.Constant(ty, None)
                return g
            self._copy_globals = {
                "depth": gvar("_copy_depth", I64), "line": gvar("_copy_line", I32),
                "col": gvar("_copy_col", I32), "src": gvar("_copy_src", I8P), "file": gvar("_copy_file", I8P),
            }
        return self._copy_globals["depth"]

    def emit_copy_cycle_error(self, b):
        g = self._copy_globals
        message = self.string_pool.get_global_string_ptr(
            b, f"بنية دائرية لا تُنسخ (حاوية تحوي نفسها، أو تداخل أعمق من {self.max_copy_depth} مستوى)")
        b.call(self.get_runtime_fail_fn(),
               [b.load(g["line"]), b.load(g["col"]), message, b.load(g["src"]), b.load(g["file"]), I1(0)])
        b.unreachable()

    def emit_deep_copy(self, val, t, node):
        """نسخ(قيمة): نسخة عميقة مستقلة. يسجّل موضع الاستدعاء لرسالة البنية الدائرية."""
        b = self.builder
        self.copy_depth_var()
        g = self._copy_globals
        line = getattr(node, "line", 0)
        b.store(I32(line), g["line"])
        b.store(self.file_ptr(b), g["file"])
        b.store(I32(getattr(node, "column", 0)), g["col"])
        source = None
        if 1 <= line <= len(self.source_lines):
            source = self.source_lines[line - 1]
            if len(source) > MAX_SNIPPET_WIDTH:
                source = source[:MAX_SNIPPET_WIDTH] + "…"
        b.store(self.string_pool.get_global_string_ptr(b, source) if source is not None
                else ir.Constant(I8P, None), g["src"])
        b.store(I64(0), g["depth"])
        if self.is_aggregate(t):
            tmp = self.alloca(get_llvm_type(t), name="copy_tmp")
            if needs_deep_copy(self, t):
                b.call(self.copy_fn(t), [val, tmp])
            else:
                b.store(b.load(val), tmp)
                self.emit_retain_slot(b, tmp, t)
            return tmp
        return b.call(self.copy_fn(t), [val])

    def concat_part(self, part):
        """
        قيمة جزء في دمج نصوص: نص(قيمة مفردة) يُكتب في الدمج مباشرة (عدد، كسر، منطقي، رمز، لاشيء)، بلا مخزن
        مؤقت لا يُحرَّر (منذ 0.7.0 لا عدّ يعيده).
        """
        if (isinstance(part, FuncCallNode) and len(part.args) == 1 and part.qualifier is None
                and resolve_builtin(part.name, self.symbol_table) is BUILTINS.get("نص")
                and getattr(part.args[0], "sem_type", None) in ("int", "float", "bool", "char", "none")):
            return self.eval_expr(part.args[0])
        return self.eval_expr(part)

    def concat_parts(self, node):
        """
        أجزاء تعبير دمج نصوص بترتيب تقييمها، أو None إن لم يكن التعبير دمجاً: '+' على نصين (BinaryOpNode علّق
        المحلل نوعه نصاً). سلسلة ا + ب + ج تُبسط إلى أجزائها الثلاثة، فتُبنى في نص واحد.
        """
        if isinstance(node, BinaryOpNode) and node.op == "+" and getattr(node, "sem_type", None) == "str":
            parts = []
            for side in (node.left, node.right):
                inner = self.concat_parts(side) if isinstance(side, BinaryOpNode) else None
                parts.extend(inner if inner is not None else [side])
            return parts
        return None

    def append_in_place(self, node):
        """
        ن = ن + ذيل  لمتغير نصي قائم: الذيل يُكتب في نهاية نص المتغير نفسه إن لم يحمله غيره (انظر
        runtime_lib._build_str_grow)، فحلقة تبني نصاً بالإلحاق خطّية لا تربيعية. الناتج هو نفسه في كل حال.
        لا يُطبَّق إن ذُكر المتغير في الذيل، أو إن كان في الذيل استدعاء قد يسند إلى المتغير (فالقيمة التي
        يُلحق بها هي قيمته قبل تقييم الذيل). يرجع صواب إن وُلّدت الجملة.
        """
        parts = self.concat_parts(node.value_expr)
        if parts is None or len(parts) < 2:
            return False
        first, rest = parts[0], parts[1:]
        name = node.var_name
        if not (isinstance(first, VarNode) and first.name == name and self.sem(node, "sem_var_type") == "str"):
            return False
        return self.emit_append(first, rest, node)

    def emit_append(self, first, rest, node):
        """
        يلحق الأجزاء rest بنص المتغير first في مكانه (للإسناد ن = ن + ذيل وللمركّب ن += ذيل). يرجع خطاء دون
        توليد شيء إن لم تتحقق شروط append_in_place، وعلى المستدعي عندها المسار العام.
        """
        name = first.name
        if getattr(first, "sem_module", None) is not None or not self.has_assign_target(name):
            return False
        info = self.symbol_table.get(name)
        if info["type"] != "str" or info.get("is_const", False):
            return False

        def mentions(tree):
            if isinstance(tree, VarNode):
                return tree.name == name
            if isinstance(tree, (list, tuple)):
                return any(mentions(item) for item in tree)
            if isinstance(tree, ASTNode):
                return any(mentions(value) for value in vars(tree).values()
                           if isinstance(value, (ASTNode, list, tuple)))
            return False

        if mentions(rest) or (self.has_dangerous_call(rest) and not self.is_private_local(first)):
            return False
        parts = [self.concat_part(part) for part in rest]
        pieces, tail = self.text_pieces(parts, node)
        b = self.builder
        current = b.load(info["ptr"])
        current = b.select(b.icmp_unsigned("==", b.extract_value(current, 0), ir.Constant(I8P, None)),
                           self.str_literal(""), current)      # لاشيء يُلحق به كنص فارغ (كما في +)
        start = b.extract_value(current, 1)
        longer = b.call(self.runtime("str_append"), [current, tail])
        data = b.extract_value(longer, 0)
        self.write_pieces(b.gep(data, [start]), pieces)
        b.store(longer, info["ptr"])
        return True

    def non_null_str(self, val):
        """نص آمن للتمرير لدوال C: المؤشر الفارغ (لاشيء) يُعامل كنص فارغ."""
        b = self.builder
        empty = self.string_pool.get_global_string_ptr(b, "")
        return b.select(b.icmp_unsigned("==", val, ir.Constant(I8P, None)), empty, val)

    def get_read_line_fn(self):
        """يقرأ سطراً من الإدخال القياسي (دون محرف نهاية السطر) في نص جديد على الكومة."""
        if self._read_line_fn is not None:
            return self._read_line_fn
        getchar = self.extern("getchar", ir.FunctionType(I32, []))
        fn = ir.Function(self.module, ir.FunctionType(I8P, []), name="_read_line")
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        buf_slot = b.alloca(I8P)
        cap_slot = b.alloca(I64)
        len_slot = b.alloca(I64)
        b.store(b.call(self.malloc_fn, [I64(64)]), buf_slot)
        b.store(I64(64), cap_slot)
        b.store(I64(0), len_slot)
        loop_bb = fn.append_basic_block("loop")
        keep_bb = fn.append_basic_block("keep")
        grow_bb = fn.append_basic_block("grow")
        put_bb = fn.append_basic_block("put")
        done_bb = fn.append_basic_block("done")
        b.branch(loop_bb)

        b.position_at_end(loop_bb)
        ch = b.call(getchar, [])
        at_end = b.or_(b.icmp_signed("==", ch, I32(-1)), b.icmp_signed("==", ch, I32(10)))
        b.cbranch(at_end, done_bb, keep_bb)

        # نتجاهل \r كي تعمل ملفات الإدخال بنهايات أسطر ويندوز
        b.position_at_end(keep_bb)
        length = b.load(len_slot)
        need_grow = b.icmp_signed(">=", b.add(length, I64(1)), b.load(cap_slot))
        after_cr_bb = fn.append_basic_block("not_cr")
        b.cbranch(b.icmp_signed("==", ch, I32(13)), loop_bb, after_cr_bb)
        b.position_at_end(after_cr_bb)
        b.cbranch(need_grow, grow_bb, put_bb)

        b.position_at_end(grow_bb)
        new_cap = b.mul(b.load(cap_slot), I64(2))
        b.store(b.call(self.realloc_fn, [b.load(buf_slot), new_cap]), buf_slot)
        b.store(new_cap, cap_slot)
        b.branch(put_bb)

        b.position_at_end(put_bb)
        b.store(b.trunc(ch, I8), b.gep(b.load(buf_slot), [length]))
        b.store(b.add(length, I64(1)), len_slot)
        b.branch(loop_bb)

        b.position_at_end(done_bb)
        # المخزن المؤقت يُنسخ إلى نص للغة (برأسه) ثم يُعاد
        buf = b.load(buf_slot)
        length = b.load(len_slot)
        text = b.call(self.runtime("str_alloc"), [length])
        b.call(self.extern("memcpy", ir.FunctionType(I8P, [I8P, I8P, I64])), [text, buf, length])
        b.call(self.extern("free", ir.FunctionType(VOID, [I8P])), [buf])
        b.ret(text)
        self._read_line_fn = fn
        return fn

    def emit_parse_number(self, str_val, target, node):
        """يحوّل نصاً إلى عدد/كسر وقت التشغيل، مع خطأ تشغيل عربي إن لم يكن النص رقماً أو تجاوز المدى."""
        text = self.require_str(str_val, node)
        b = self.builder
        # الأرقام الهندية (٠–٩) تُقبل كالغربية؛ رسائل الخطأ تعرض النص كما كتبه صاحبه
        digits = b.call(self.runtime("latin_digits"), [text])

        def free_digits():
            # النسخة ذات الأرقام الغربية مخزن داخلي (ليست قيمة في اللغة): تُعاد فور قراءتها
            with b.if_then(b.icmp_unsigned("!=", digits, text)):
                b.call(self.extern("free", ir.FunctionType(VOID, [I8P])), [digits])

        if target == "int":
            out_slot = self.alloca(I64, name="parsed_int")
            status = b.call(self.runtime("parse_int"), [digits, out_slot])
            free_digits()
            self.emit_runtime_error_if(
                b.icmp_signed("==", status, I32(PARSE_INVALID)), node,
                "لا يمكن تحويل النص '%s' إلى عدد", [text],
            )
            self.emit_runtime_error_if(
                self.builder.icmp_signed("==", status, I32(PARSE_OVERFLOW)), node,
                "العدد في النص '%s' خارج مدى الأعداد الصحيحة (64 بت)", [text],
            )
            return self.builder.load(out_slot)

        # المقبول: الصيغة العشرية والأسّية (مع فراغات حولها)، و"inf" و"nan" بحروفهما (وإشارة قبل inf).
        # sscanf تقبل أكثر (الست عشري، "infinity"، "nan(...)")، فتُحصر الحروف أولاً.
        pool = self.string_pool
        sscanf = self.extern("sscanf", ir.FunctionType(I32, [I8P, I8P], var_arg=True))
        strspn = self.extern("strspn", ir.FunctionType(I64, [I8P, I8P]))
        strlen = self.extern("strlen", ir.FunctionType(I64, [I8P]))
        out_slot = self.alloca(DOUBLE, name="parsed_float")
        junk_slot = self.alloca(I8, name="parse_junk")
        numeric = b.icmp_unsigned("==", b.call(strspn, [digits, pool.get_global_string_ptr(b, "0123456789.+-eE \t\r\n")]),
                                  b.call(strlen, [digits]))
        named = I1(0)
        for word in ("inf", "+inf", "-inf", "nan"):
            same = b.icmp_signed("==", b.call(self.strcmp, [digits, pool.get_global_string_ptr(b, word)]), I32(0))
            named = b.or_(named, same)
        # "%c" بعد الرقم يلتقط أي حرف زائد: النص صالح فقط إذا طابق الرقم وحده (مع فراغات حوله)
        fmt = pool.get_global_string_ptr(b, "%lf %c")
        matched = b.call(sscanf, [digits, fmt, out_slot, junk_slot])
        free_digits()
        valid = b.and_(b.icmp_signed("==", matched, I32(1)), b.or_(numeric, named))
        self.emit_runtime_error_if(b.not_(valid), node, "لا يمكن تحويل النص '%s' إلى كسر", [text])
        value = self.builder.load(out_slot)
        b = self.builder
        # عدد مكتوب بأرقام وقيمته لا نهاية: تجاوز مدى الكسر ("1e400")
        infinite = b.fcmp_ordered("==", b.call(self.extern("fabs", ir.FunctionType(DOUBLE, [DOUBLE])), [value]),
                                  ir.Constant(DOUBLE, float("inf")))
        self.emit_runtime_error_if(b.and_(numeric, infinite), node, "الكسر في النص '%s' خارج مدى الكسور", [text])
        return value

    # ===================================================================
    #  القواميس: دوال وقت التشغيل المولَّدة لكل زوج (نوع_المفتاح، نوع_القيمة)
    # ===================================================================

    def dict_runtime(self, key_t, val_t, node=None):
        if key_t not in DICT_KEY_TYPES:
            raise self.error(
                f"نوع المفتاح '{type_to_arabic(key_t)}' غير مدعوم في القواميس", node,
                hint="المفاتيح المدعومة: نص، عدد، رمز، منطقي.",
            )
        if val_t == "void":
            raise self.error("لا يمكن تخزين قيمة من النوع 'فراغ' في قاموس", node)

        cache_key = (key_t, val_t)
        if cache_key in self.dict_helpers:
            return self.dict_helpers[cache_key]

        helpers = dict_impl.build_helpers(self, key_t, val_t, len(self.dict_helpers))
        self.dict_helpers[cache_key] = helpers
        return helpers

    def dict_set(self, hdr, dict_type, key, key_type, val, val_type, node):
        _, key_t, val_t = dict_type
        rt = self.dict_runtime(key_t, val_t, node)
        key = self.dict_key(key, key_type, key_t, node)
        val = self.coerce(val, val_type, val_t, node)
        self.builder.call(rt["set"], [hdr, key, self.load_for_call(val, val_t)])

    def dict_key(self, key, key_type, key_t, node):
        """مفتاح جاهز لدوال القاموس: محوَّل إلى نوع المفاتيح، ومفحوص أنه ليس نصاً لاشيء."""
        key = self.coerce(key, key_type, key_t, node)
        if key_t == "str":
            self.require_str(key, node)         # فحص لاشيء؛ القاموس يأخذ قيمة النص نفسها
        return key

    def dict_lookup_slot(self, hdr, dict_type, key, key_type, node):
        """يرجع (مؤشر إلى القيمة، نوعها) مع فحص وجود المفتاح وقت التشغيل."""
        _, key_t, val_t = dict_type
        rt = self.dict_runtime(key_t, val_t, node)
        key = self.dict_key(key, key_type, key_t, node)
        slot = self.builder.call(rt["lookup"], [hdr, key])
        missing = self.builder.icmp_unsigned("==", slot, ir.Constant(slot.type, None))
        self.emit_missing_key_error(missing, key, key_t, node)
        return slot, val_t

    def emit_missing_key_error(self, missing, key, key_t, node):
        if key_t == "str":
            self.emit_runtime_error_if(missing, node, "المفتاح '%s' غير موجود في القاموس", lambda: [self.str_cstr(key)])
        elif key_t == "int":
            self.emit_runtime_error_if(missing, node, "المفتاح %lld غير موجود في القاموس", [key])
        elif key_t == "char":
            self.emit_runtime_error_if(missing, node, "المفتاح '%s' غير موجود في القاموس", [self.get_char_str_ptr(key)])
        else:
            self.emit_runtime_error_if(missing, node, "المفتاح '%s' غير موجود في القاموس", [self.get_bool_str_ptr(key)])

    # ===================================================================
    #  العمليات الثنائية
    # ===================================================================

    def none_compare(self, lv, lt, rv, rt, op):
        def as_i8p(v, t):
            if t == "str":
                return self.builder.extract_value(v, 0)
            if t == "none":
                return v
            if t == "rawptr":
                return v
            if isinstance(t, tuple) and t[0] in ("dict", "ptr", "list"):
                return self.builder.bitcast(v, I8P)
            if isinstance(t, tuple) and t[0] == "slice":
                # شريحة فارغة بلا بيانات (حاول_احجز فشلت، أو حُرّرت) تساوي لاشيء
                return self.builder.bitcast(self.builder.load(self.builder.gep(v, [I32(0), I32(0)])), I8P)
            return None

        lp, rp = as_i8p(lv, lt), as_i8p(rv, rt)
        if lp is not None and rp is not None:
            return self.builder.icmp_unsigned(op, lp, rp, name="none_cmp_tmp"), "bool"
        # قيمة غير مؤشرية لا تساوي لاشيء أبداً
        return I1(1 if op == "!=" else 0), "bool"

    def int_arith(self, op, left_val, right_val, node):
        """+ و - و * للأعداد الصحيحة: خطأ تشغيل عند التجاوز، أو التفاف مع --wrap-overflow."""
        b = self.builder
        if not self.check_overflow:
            plain = {"+": b.add, "-": b.sub, "*": b.mul}[op]
            return plain(left_val, right_val, name="arith_tmp")
        checked = {"+": b.sadd_with_overflow, "-": b.ssub_with_overflow, "*": b.smul_with_overflow}[op]
        result = checked(left_val, right_val)
        self.emit_runtime_error_if(
            b.extract_value(result, 1), node,
            f"تجاوز العدد الصحيح حدود 64 بت في العملية '{op}'"
            " (للالتفاف بدل الخطأ شغّل مع --wrap-overflow)",
        )
        return self.builder.extract_value(result, 0)

    def apply_bin_op(self, left_val, left_type, right_val, right_type, op, node=None):
        b = self.builder
        if (left_type == "none" or right_type == "none") and op in ("==", "!="):
            return self.none_compare(left_val, left_type, right_val, right_type, op)

        if (is_pointer(left_type) or left_type == "rawptr") and left_type == right_type and op in ("==", "!="):
            # مقارنة بالهوية: هل هما الخانة نفسها؟
            return b.icmp_unsigned(op, left_val, right_val, name="ptr_cmp_tmp"), "bool"

        if left_type == "str" and right_type == "str" and op in ("==", "!=", "<", ">", "<=", ">="):
            # الترتيب بترتيب بايتات UTF-8، وهو ترتيب نقاط الترميز نفسه (لا ترتيب معجمي عربي)
            left_text = self.require_str(left_val, node)
            right_text = self.require_str(right_val, node)
            b = self.builder
            cmp_res = b.call(self.strcmp, [left_text, right_text])
            return b.icmp_signed(op, cmp_res, I32(0), name="strcmp_tmp"), "bool"

        if left_type == right_type and left_type in ("char", "bool") and op in (">", "<", ">=", "<=", "==", "!="):
            return b.icmp_unsigned(op, left_val, right_val, name="cmp_tmp"), "bool"

        if left_type == "int" and right_type == "int":
            if op in ("+", "-", "*"):
                return self.int_arith(op, left_val, right_val, node), "int"
            if op in ("&", "|", "^"):
                # عمليات البتات تلتف دائماً (القرار 10): لا فحص تجاوز
                return {"&": b.and_, "|": b.or_, "^": b.xor}[op](left_val, right_val, name="bit_tmp"), "int"
            if op in ("<<", ">>"):
                outside = b.icmp_unsigned(">", right_val, I64(63))     # السالب كبير بلا إشارة
                self.emit_runtime_error_if(outside, node, "مقدار الإزاحة %lld خارج المدى من 0 إلى 63", [right_val])
                b = self.builder
                # << يُسقط ما خرج من البتات، و >> حسابي يحفظ الإشارة (كما في بايثون)
                return (b.shl(left_val, right_val, name="shl_tmp") if op == "<<"
                        else b.ashr(left_val, right_val, name="shr_tmp")), "int"
            elif op in ("/", "%"):
                is_zero = b.icmp_signed("==", right_val, I64(0))
                self.emit_runtime_error_if(
                    is_zero, node, "القسمة على صفر" if op == "/" else "باقي القسمة على صفر",
                )
                # أصغر عدد صحيح على -1 لا يتسع ناتجه في 64 بت (والمعالج يوقف البرنامج عنده)
                b = self.builder
                overflows = b.and_(b.icmp_signed("==", left_val, I64(INT64_MIN)),
                                   b.icmp_signed("==", right_val, I64(-1)))
                self.emit_runtime_error_if(
                    overflows, node,
                    f"ناتج '{op}' خارج مدى الأعداد الصحيحة: أصغر عدد صحيح مع المقسوم عليه -1",
                )
                if op == "/":
                    return self.builder.sdiv(left_val, right_val, name="div_tmp"), "int"
                return self.builder.srem(left_val, right_val, name="rem_tmp"), "int"
            elif op in (">", "<", ">=", "<=", "==", "!="):
                return b.icmp_signed(op, left_val, right_val, name="cmp_tmp"), "bool"

        if left_type in ("int", "float") and right_type in ("int", "float"):
            if left_type == "int":
                left_val = b.sitofp(left_val, DOUBLE)
            if right_type == "int":
                right_val = b.sitofp(right_val, DOUBLE)

            if op == "+": return b.fadd(left_val, right_val, name="fadd_tmp"), "float"
            elif op == "-": return b.fsub(left_val, right_val, name="fsub_tmp"), "float"
            elif op == "*": return b.fmul(left_val, right_val, name="fmul_tmp"), "float"
            elif op == "/": return b.fdiv(left_val, right_val, name="fdiv_tmp"), "float"
            elif op == "%": return b.frem(left_val, right_val, name="frem_tmp"), "float"
            elif op in (">", "<", ">=", "<=", "==", "!="):
                # «ليس عدداً» (NaN) لا يساوي شيئاً ولا نفسه: != صواب معه، وبقية المقارنات خطاء (IEEE 754)
                compare = b.fcmp_unordered if op == "!=" else b.fcmp_ordered
                return compare(op, left_val, right_val, name="fcmp_tmp"), "bool"

        raise self.error(
            f"العملية '{op}' غير مدعومة للأنواع '{type_to_arabic(left_type)}' و '{type_to_arabic(right_type)}'",
            node,
        )

    # ===================================================================
    #  الدوال
    # ===================================================================

    def call_function(self, node):
        name = node.name
        func_data = self.symbol_table.get_function(name)
        fnode = func_data["node"]
        if func_data.get("extern"):
            return self.call_extern(node, fnode)
        if len(node.args) != len(fnode.params):
            raise self.error(
                f"الدالة '{name}' تتطلب {len(fnode.params)} وسيطاً لكن مُرّر {len(node.args)}",
                node, length=len(name),
            )
        # نسخة الدالة (أنواع معاملاتها) ونوع ما تُرجعه: من تعليق المحلل على موضع الاستدعاء
        if not hasattr(node, "sem_instance"):
            raise self.error(f"استدعاء '{name}' بلا نسخة دالة من المحلل الدلالي", node, kind=PHASE_INTERNAL)
        arg_types = tuple(node.sem_instance)
        arg_vals = [self.coerce(v, t, target, node)
                    for (v, t), target in zip(self.eval_all(node.args), arg_types)]
        return self.compile_and_call_function(name, arg_vals, arg_types, self.sem(node), node)

    # ------------------------------------------------------------ الدوال الخارجية (FFI)

    C_INT = {8: I8, 16: ir.IntType(16), 32: I32, 64: I64}

    def c_llvm_type(self, spec):
        kind = spec["c"]
        if kind == "int":
            return self.C_INT[spec["bits"]]
        return {"double": DOUBLE, "float": ir.FloatType(), "bool": I8, "char32": I32,
                "str": I8P, "rawptr": I8P, "void": VOID}[kind]

    def call_extern(self, node, fnode):
        """
        استدعاء دالة من مكتبة C: القيم تُحوَّل إلى أنواع C في توقيعها (مع فحص المدى للأعداد الأصغر من 64 بت)،
        والناتج يُحوَّل إلى نوع اللغة (والنص المرتجع يُنسخ).
        """
        signature = fnode.sem_extern
        shown = display_names(f"'{node.name}'").strip("'")
        b = self.builder
        args = []
        evaluated = self.eval_all(node.args)
        for (val, vtype), spec, lang_type in zip(evaluated, signature["params"], signature["param_types"]):
            val = self.coerce(val, vtype, lang_type, node)
            kind = spec["c"]
            b = self.builder
            if kind == "int" and (spec["bits"] < 64 or not spec["signed"]):
                if spec["signed"]:
                    low, high = -(1 << (spec["bits"] - 1)), (1 << (spec["bits"] - 1)) - 1
                else:
                    low, high = 0, min((1 << spec["bits"]) - 1, (1 << 63) - 1)
                out_of_range = b.or_(b.icmp_signed("<", val, I64(low)), b.icmp_signed(">", val, I64(high)))
                self.emit_runtime_error_if(
                    out_of_range, node,
                    f"القيمة %lld خارج مدى النوع '{spec['written']}' للمعامل '{spec['name']}' "
                    f"في الدالة الخارجية '{shown}'", [val],
                )
                b = self.builder
                if spec["bits"] < 64:
                    val = b.trunc(val, self.C_INT[spec["bits"]])
            elif kind == "float":
                val = b.fptrunc(val, ir.FloatType())
            elif kind == "bool":
                val = b.zext(val, I8)
            if kind == "str":
                # C قد تحتفظ بعنوان البايتات: مخزن النص لا يُلحق به في مكانه بعد اليوم
                self.builder.call(self.runtime("str_foreign"), [val])
            if kind == "str" and not spec.get("nullable"):
                val = self.require_str(val, node)
            elif kind == "str":
                val = self.str_cstr(val)            # لاشيء يُمرَّر مؤشراً فارغاً
            args.append(val)

        ret = signature["ret"]
        fn_type = ir.FunctionType(self.c_llvm_type(ret), [self.c_llvm_type(spec) for spec in signature["params"]])
        declared = self._externs.get(fnode.c_name) or next(
            (f for f in self.module.functions if f.name == fnode.c_name), None)
        if declared is None:
            declared = self.extern(fnode.c_name, fn_type)
        b = self.builder
        callee = declared
        if declared.function_type != fn_type:
            # الرمز مصرَّح به بتوقيع آخر (دوال C التي يستعملها المجمّع نفسه): يُستدعى بتوقيع المستخدم
            callee = b.bitcast(declared, fn_type.as_pointer())
        self.extern_uses.setdefault((fnode.c_name, fnode.library), (fnode, self.source_code, self.file_label))
        result = b.call(callee, args)

        kind = ret["c"]
        ret_type = signature["ret_type"]
        if kind == "void":
            return None, "void"
        if kind == "int" and ret["bits"] < 64:
            result = b.sext(result, I64) if ret["signed"] else b.zext(result, I64)
        elif kind == "float":
            result = b.fpext(result, DOUBLE)
        elif kind == "bool":
            result = b.icmp_unsigned("!=", result, I8(0))
        elif kind == "str":
            # نص C يُنسخ فوراً إلى نص للغة (NULL يصير لاشيء)؛ والمملوك يُحرَّر أصله بعد النسخ
            is_null = b.icmp_unsigned("==", result, ir.Constant(I8P, None))
            copy_bb = self.current_func.append_basic_block("ffi_copy")
            done_bb = self.current_func.append_basic_block("ffi_str")
            start_bb = b.block
            b.cbranch(is_null, done_bb, copy_bb)
            b.position_at_end(copy_bb)
            copied = b.call(self.runtime("str_dup"), [result])
            if ret.get("owned"):
                b.call(self.extern("free", ir.FunctionType(VOID, [I8P])), [result])
            b.branch(done_bb)
            b.position_at_end(done_bb)
            phi = b.phi(I8P, name="ffi_text")
            phi.add_incoming(ir.Constant(I8P, None), start_bb)
            phi.add_incoming(copied, copy_bb)
            result = self.fresh_str(phi)
        return result, ret_type

    def check_extern_symbols(self):
        """
        قبل التنفيذ: كل رمز خارجي مستدعى يجب أن يوجد فعلاً، وإلا أسقط الاستدعاء العملية كلها. المكتبة
        المسمّاة تُحمَّل أولاً. الخطأ خطأ ترجمة عند سطر التصريح.
        """
        if not self.extern_uses:
            return
        import ctypes.util
        binding.load_library_permanently("")        # رموز العملية نفسها (مكتبة C وما حُمّل معها)
        loaded = {}
        for (c_name, library), (fnode, source, file_label) in self.extern_uses.items():
            def fail(message, hint):
                return CompilerError(
                    message, fnode.line, fnode.column, source, kind=PHASE_CODEGEN, hint=hint,
                    length=len("خارجي"), file=file_label,
                )
            if library and library not in loaded:
                last_error = "لم يجدها النظام بهذا الاسم"
                for candidate in c_library_candidates(library, sys.platform, ctypes.util.find_library):
                    try:
                        binding.load_library_permanently(candidate)
                        loaded[library] = candidate
                        break
                    except RuntimeError as e:
                        last_error = str(e).strip()
                if library not in loaded and library in C_RUNTIME_NAMES:
                    loaded[library] = None      # مكتبة C والرياضيات محمّلتان مع العملية؛ فحص الرمز يحسم
                try:
                    if library not in loaded:
                        raise RuntimeError(last_error)
                except RuntimeError as e:
                    raise fail(
                        f"المكتبة '{library}' المذكورة في تصريح الدالة الخارجية '{fnode.name}' غير موجودة "
                        f"أو تعذّر تحميلها ({str(e).strip()})",
                        "اكتب اسم المكتبة بلا البادئة lib ولا الامتداد (مثل \"m\")، أو مسار ملفها كاملاً.",
                    ) from e
            if not binding.address_of_symbol(c_name):
                where = f"المكتبة '{library}' ولا في مكتبة C" if library else "مكتبة C"
                raise fail(
                    f"الرمز '{c_name}' غير موجود في {where} (تصريح الدالة الخارجية '{fnode.name}')",
                    "تأكد من اسم الدالة في C بعد 'باسم'، ومن اسم المكتبة بعد 'خارجي'.",
                )

    def compile_and_call_function(self, func_name, arg_vals, arg_types, ret_type_info, node=None):
        func_data = self.symbol_table.get_function(func_name)
        func_def_node = func_data["node"]
        version_key = tuple(arg_types)

        if version_key not in func_data["compiled_versions"]:
            llvm_param_types = [self.param_llvm_type(t) for t in arg_types]

            # الحاويات والهياكل تُرجَع بالقيمة (لا بمؤشر إلى مكدس الدالة المنتهية)
            llvm_ret_type = get_llvm_type(ret_type_info)

            func_type = ir.FunctionType(llvm_ret_type, llvm_param_types)
            self.str_counter += 1
            unique_func_name = f"fn_{func_name}_{self.str_counter}"

            llvm_func = ir.Function(self.module, func_type, name=unique_func_name)

            func_data["compiled_versions"][version_key] = {
                "llvm_func": llvm_func,
                "ret_type": ret_type_info
            }

            saved = (self.builder, self.alloca_builder, self.current_func,
                     self.symbol_table, self.loop_stack, self.current_ret_type, self.frame, self.defer_frames)

            alloca_bb = llvm_func.append_basic_block("allocas")
            body_bb = llvm_func.append_basic_block("entry")
            self.alloca_builder = ir.IRBuilder(alloca_bb)
            self.builder = ir.IRBuilder(body_bb)
            self.current_func = llvm_func
            # جسم الدالة يُولَّد في سياق ملفها: نطاقه الأعلى، ونصه واسمه لرسائل التشغيل
            caller_module = self.enter_module(func_data.get("module"))
            self.symbol_table = SymbolTable(parent=self.main_table)
            self.loop_stack = []
            self.defer_frames = []
            self.current_ret_type = ret_type_info
            frame = self.frame = Frame()
            frame.exit_bb = llvm_func.append_basic_block("exit")
            if not isinstance(llvm_ret_type, ir.VoidType):
                frame.ret_slot = self.alloca(llvm_ret_type, name="ret_value")

            # الجسم المولَّد هو النسخة التي حلّلها المحلل الدلالي لهذه الأنواع بالذات
            body = func_def_node.instances.get(version_key)
            # معامل لا تسند إليه الدالة مستعار: المستدعي يُبقي قيمته حية، فلا زيادة عند الدخول ولا تخلٍّ عند
            # الخروج. ومعامل تسند إليه (أو تعدّل حقلاً أو عنصراً فيه) يملك مرجعه كأي متغير محلي.
            written = assigned_names(body) if body is not None else set()
            for idx, (param_name, _) in enumerate(func_def_node.params):
                if param_name in written or not self.has_managed(arg_types[idx]):
                    self.declare_var(param_name, llvm_func.args[idx], arg_types[idx])
                else:
                    slot = self.new_var_slot(get_llvm_type(arg_types[idx]), param_name)
                    self.store_typed(llvm_func.args[idx], arg_types[idx], slot)
                    self.symbol_table.set(param_name, slot, arg_types[idx])

            if body is None:
                raise self.error(
                    f"لا نسخة محلَّلة للدالة '{func_name}' بالأنواع "
                    f"({'، '.join(type_to_arabic(t) for t in arg_types)})", node, kind=PHASE_INTERNAL,
                )
            self.execute_block(body)

            if not self.builder.block.is_terminated:
                if isinstance(llvm_ret_type, ir.VoidType):
                    self.builder.branch(frame.exit_bb)
                else:
                    # مسار وصل نهاية الدالة دون 'ارجع': خطأ تشغيل بدل إرجاع قيمة صفرية/مؤشر فارغ
                    self.emit_runtime_error(
                        func_def_node,
                        f"انتهت الدالة '{func_name}' دون إرجاع قيمة من النوع "
                        f"'{type_to_arabic(ret_type_info)}' (أضف 'ارجع' في كل المسارات)",
                    )
                    self.builder.ret(ir.Constant(llvm_ret_type, None))

            # كتلة الخروج الواحدة: التخلي عن متغيرات الدالة (ومنها معاملاتها) ثم الإرجاع
            exit_builder = self.builder = ir.IRBuilder(frame.exit_bb)
            for slot, vtype in frame.locals.values():
                self.emit_release_slot(exit_builder, slot, vtype)
            if frame.ret_slot is None:
                exit_builder.ret_void()
            else:
                exit_builder.ret(exit_builder.load(frame.ret_slot))
            self.alloca_builder.branch(body_bb)

            (self.builder, self.alloca_builder, self.current_func,
             self.symbol_table, self.loop_stack, self.current_ret_type, self.frame, self.defer_frames) = saved
            self.enter_module(caller_module)

        compiled_info = func_data["compiled_versions"][version_key]
        llvm_func = compiled_info["llvm_func"]
        ret_type = compiled_info["ret_type"]

        # لا عدّاد لعمق العودية: امتلاء المكدس يلتقطه حارس المكدس (target_os.build_stack_guard). والنداء
        # «notail»: التحسين لا يحوّل العودية الذيلية حلقة، فالعودية بلا توقف خطأ تشغيل في كل وضع، لا حلقة لا تنتهي
        self.record_user_site(node, func_data.get("module"))
        call_res = self.builder.call(llvm_func, arg_vals, tail="notail")
        if self.is_aggregate(ret_type):
            tmp = self.alloca(get_llvm_type(ret_type), name="ret_tmp")
            self.builder.store(call_res, tmp)
            return tmp, ret_type
        return call_res, ret_type

    # ===================================================================
    #  التعابير
    # ===================================================================

    def eval_container(self, var_name, node):
        if isinstance(var_name, str):
            var = VarNode(var_name, line=node.line, column=node.column)
            var.synthetic = True
            var.read_for = node
            if getattr(node, "sem_module", None) is not None:
                var.sem_module = node.sem_module       # حاوية هي ثابت من وحدة مستوردة
            var.maybe_unassigned = getattr(node, "maybe_unassigned", False)
            return self.eval_expr(var)
        return self.eval_expr(var_name)

    def eval_container_and_index(self, node, for_read=False):
        """
        يقيّم الحاوية ثم الفهرس لـ حاوية[فهرس]، من اليسار كما في كل اللغة. إن كان في الفهرس استدعاء قد يغيّر
        ما قُرئت منه الحاوية:
          * حاوية بمقبض (نص، قائمة، قاموس) قُرئت من موضع: تُمسك حتى نهاية الجملة، فلا تُحرَّر إن أزالها الاستدعاء.
          * مصفوفة داخل عنصر قائمة أو قيمة قاموس (مؤشر إلى مخزن يتحرك إن كبر، ومدخلاته تُرصّ أو تُزاح):
            للقراءة (for_read) تُنسخ المصفوفة قبل تقييم الفهرس، فالمقروء ما كان فيها قبله دائماً؛ وللكتابة يُصحَّح
            المؤشر بمقدار تحرّك المخزن (إن أزاح الاستدعاء المدخل نفسه فالموضع غير محدد: docs/semantics.md).
        """
        container_val, container_type = self.eval_container(node.var_name, node)
        crossing = self._crossing
        guarded = contains_call(node.index_expr) and not isinstance(node.var_name, str)
        old_base = None
        if guarded:
            if container_type == "str" or (isinstance(container_type, tuple) and container_type[0] in ("list", "dict")):
                if self.has_dangerous_call(node.index_expr):
                    container_val = self.hold(container_val, container_type)
            elif crossing is not None and for_read:
                container_val = self.materialize(container_val, container_type)
                crossing = None
            elif crossing is not None:
                old_base = self.storage_base(crossing)
        idx_val, idx_type = self.eval_expr(node.index_expr)
        if old_base is not None:
            b = self.builder
            moved = b.sub(self.storage_base(crossing), old_base)
            container_val = b.inttoptr(b.add(b.ptrtoint(container_val, I64), moved), container_val.type)
        self._crossing = crossing       # عبور مسار الحاوية، لا ما تركه تقييم الفهرس
        return container_val, container_type, idx_val, idx_type

    def emit_bounds_check(self, idx_val, count_i64, node):
        if self._unchecked:
            return                      # بلا_فحص (داخل منطقة خطر): الفهرس على عاتق كاتبه
        b = self.builder
        bad = b.or_(b.icmp_signed("<", idx_val, I64(0)), b.icmp_signed(">=", idx_val, count_i64))
        self.emit_runtime_error_if(bad, node, "الفهرس %lld خارج الحدود (الحجم %lld)", [idx_val, count_i64])

    def eval_slot(self, node):
        """يرجع (مؤشر موضع التخزين، النوع) لمتغير أو حقل هيكل أو عنصر بالفهرس."""
        b = self.builder

        if isinstance(node, VarNode):
            info = self.lookup_var(node.name, node)
            self._crossing = None
            return info["ptr"], info["type"]

        if isinstance(node, FuncCallNode):
            builtin = resolve_builtin(node.name, self.symbol_table)
            if builtin is None or builtin.special != "deref":
                raise self.error("نتيجة هذا الاستدعاء ليست موضعاً يمكن التعديل عليه", node)
            return self.deref_slot(node)

        if isinstance(node, GetFieldNode):
            obj_ptr, obj_type = self.eval_expr(node.obj_expr)
            obj_ptr, obj_type = self.struct_base(obj_ptr, obj_type, node)
            if not (isinstance(obj_type, tuple) and obj_type[0] == "struct"):
                raise self.error(f"النوع '{type_to_arabic(obj_type)}' لا يملك حقولاً", node)
            struct_name = obj_type[1]
            field_names, field_types = self.struct_layout(obj_type)
            if node.field_name not in field_names:
                raise self.error(
                    f"الهيكل '{struct_name}' لا يملك حقلاً باسم '{node.field_name}'", node,
                    hint=did_you_mean(node.field_name, field_names),
                )
            field_idx = field_names.index(node.field_name)
            return b.gep(obj_ptr, [I32(0), I32(field_idx)]), field_types[field_idx]

        if isinstance(node, IndexNode):
            return self.index_slot(*self.eval_container_and_index(node), node)

        raise self.error("هذا التعبير ليس موضعاً يمكن التعديل عليه", node)

    def struct_base(self, obj_val, obj_type, node):
        """
        الهيكل الذي يُقرأ حقله: الكائن نفسه، أو (الفك التلقائي الذي علّقه المحلل على العقدة) الخانة
        التي يشير إليها مؤشر إلى هيكل، بعد فحص أنه ليس فارغاً. الخانة لا تتحرك.
        """
        if getattr(node, "sem_deref", False):
            self.require_pointer(obj_val, node)
            self._crossing = None
            return obj_val, obj_type[1]
        return obj_val, obj_type

    def require_pointer(self, ptr, node):
        """فك مؤشر فارغ خطأ تشغيل (بدل الانهيار)."""
        is_null = self.builder.icmp_unsigned("==", ptr, ir.Constant(ptr.type, None))
        self.emit_runtime_error_if(
            is_null, node, "فك مؤشر قيمته لاشيء (تحقق منه أولاً: المؤشر != لاشيء)",
        )
        if self.debug_mem:
            header = self.mem_header(ptr)
            self.emit_runtime_error_if(
                self.mem_is_freed(header), node,
                "استعمال مؤشر بعد تحريره: " + self.mem_history_text(),
                lambda: self.mem_lines(header),
            )
        return ptr

    # ---------------------------------------------------------------- --debug-mem
    # رأس الخانة في وضع الكشف، قبل ما يراه البرنامج مباشرة (64 بايتاً، فيبقى المحتوى مُحاذى):
    #   { الحالة i64، عدّاد موضع الإنشاء i64*، سطر الإنشاء i32، سطر التحرير i32، ملف الإنشاء i8*،
    #     ملف التحرير i8* (لبرنامج متعدد الملفات)، حجم ما يراه البرنامج i64، المخصص المالك i8*، التالي i8* }
    # المالك والتالي لكتل المخصصات (allocators.py): خانة جديد() بلا مخصص مالكها لاشيء. والعدّاد لكتلة مخصص
    # يشير إلى عدد كتله الحية، وتليه بايتاتها.
    MEM_HEADER = ir.LiteralStructType([I64, I64.as_pointer(), I32, I32, I8P, I8P, I64, I8P, I8P])
    MEM_HEADER_BYTES = 64
    MEM_LIVE = 0x4C495645           # خانة حية
    MEM_FREED = 0x46524545          # خانة محرَّرة (ذاكرتها محجورة لا تُعاد، فيبقى رأسها مقروءاً)

    def mem_header(self, ptr):
        b = self.builder
        raw = b.gep(b.bitcast(ptr, I8P), [I64(-self.MEM_HEADER_BYTES)])
        return b.bitcast(raw, self.MEM_HEADER.as_pointer())

    def mem_is_freed(self, header):
        b = self.builder
        return b.icmp_unsigned("==", b.load(b.gep(header, [I32(0), I32(0)])), I64(self.MEM_FREED))

    def mem_history_text(self):
        """صيغة «أين أُنشئت الخانة وأين حُرّرت» لرسائل الكشف؛ مع اسم الملف في برنامج متعدد الملفات."""
        if self.file_label is not None:
            return "أُنشئت الخانة في %s:%d وحُرّرت في %s:%d"
        return "أُنشئت الخانة في السطر %d وحُرّرت في السطر %d"

    def mem_lines(self, header):
        b = self.builder
        field = lambda index: b.load(b.gep(header, [I32(0), I32(index)]))
        if self.file_label is not None:
            return [field(4), field(2), field(5), field(3)]
        return [field(2), field(3)]

    def mem_site(self, node, pointer_type, cell_ty):
        """عدّاد الخانات الحية لموضع جديد() هذا (سطره ونوعه)، مشترك بين نسخ الدالة التي فيها الموضع."""
        key = (self.file_label or "", getattr(node, "line", 0), type_to_arabic(pointer_type))
        site = self._mem_sites.get(key)
        if site is None:
            # زوج: عدد الحيّ من هذا الموضع، ثم بايتاته (الكتل تختلف أحجامها فلا تُحسب البايتات من العدد)
            pair_ty = ir.ArrayType(I64, 2)
            pair = ir.GlobalVariable(self.module, pair_ty, name=self.module.get_unique_name("_mem_site"))
            pair.linkage = "internal"
            pair.initializer = ir.Constant(pair_ty, [0, 0])
            site = self._mem_sites[key] = {"counter": pair.gep([I32(0), I32(0)]), "bytes": pair.gep([I32(0), I32(1)]),
                                           "cell_ty": cell_ty}
        return site

    def mem_register(self, raw, size, node, pointer_type, cell_ty):
        """
        وضع الكشف: يملأ رأس خانة أو كتلة حُجزت للتو (raw: بدايتها مع الرأس؛ size: بايتات ما يراه البرنامج) ويعدّها
        في موضع إنشائها. يرجع عنوان ما يراه البرنامج (i8*). الحجم في الرأس: به تُفحص حدود م[ف] وطول الشريحة.
        """
        b = self.builder
        site = self.mem_site(node, pointer_type, cell_ty)
        header = b.bitcast(raw, self.MEM_HEADER.as_pointer())
        b.store(I64(self.MEM_LIVE), b.gep(header, [I32(0), I32(0)]))
        b.store(site["counter"], b.gep(header, [I32(0), I32(1)]))
        b.store(I32(getattr(node, "line", 0)), b.gep(header, [I32(0), I32(2)]))
        b.store(I32(0), b.gep(header, [I32(0), I32(3)]))
        b.store(self.file_ptr(), b.gep(header, [I32(0), I32(4)]))
        b.store(size, b.gep(header, [I32(0), I32(6)]))
        b.store(ir.Constant(I8P, None), b.gep(header, [I32(0), I32(7)]))     # بلا مخصص مالك
        b.store(ir.Constant(I8P, None), b.gep(header, [I32(0), I32(8)]))
        b.store(b.add(b.load(site["counter"]), I64(1)), site["counter"])
        b.store(b.add(b.load(site["bytes"]), size), site["bytes"])
        b.store(b.add(b.load(self.mem_total()), I64(1)), self.mem_total())
        return b.gep(raw, [I64(self.MEM_HEADER_BYTES)])

    def mem_total(self):
        if self._mem_total is None:
            self._mem_total = ir.GlobalVariable(self.module, I64, name="_mem_total")
            self._mem_total.linkage = "internal"
            self._mem_total.initializer = I64(0)
        return self._mem_total

    def emit_mem_report(self):
        """تقرير الذاكرة عند النهاية الطبيعية للبرنامج (على stderr): ما لم يُحرَّر من الخانات، بموضع إنشائها."""
        b = self.builder
        text = lambda t: self.string_pool.get_global_string_ptr(b, t)
        self.target.flush_output(self, b)
        sites = sorted(self._mem_sites.items())
        if not sites:
            return                      # برنامج بلا جديد(): لا تقرير
        live = [(key, site, b.load(site["counter"])) for key, site in sites]
        total_live, total_bytes = I64(0), I64(0)
        for _key, site, count in live:
            total_live = b.add(total_live, count)
            total_bytes = b.add(total_bytes, b.load(site["bytes"]))
        clean_bb = self.current_func.append_basic_block("mem_clean")
        leak_bb = self.current_func.append_basic_block("mem_leak")
        done_bb = self.current_func.append_basic_block("mem_done")
        some_bb = self.current_func.append_basic_block("mem_some")
        # لم تُحجز أي خانة في هذا التشغيل: لا تقرير
        b.cbranch(b.icmp_signed("==", b.load(self.mem_total()), I64(0)), done_bb, some_bb)
        b.position_at_end(some_bb)
        b.cbranch(b.icmp_signed("==", total_live, I64(0)), clean_bb, leak_bb)

        b.position_at_end(clean_bb)
        self.target.error_printf(self, b, [text("[ذاكرة] كل الخانات حُرّرت (عددها %lld).\n"), b.load(self.mem_total())])
        b.branch(done_bb)

        b.position_at_end(leak_bb)
        self.target.error_printf(self, b, [text("[ذاكرة] خانات لم تُحرَّر: %lld من %lld (%lld بايت)\n"),
                                 total_live, b.load(self.mem_total()), total_bytes])
        for (file_name, line, type_text), _site, count in live:
            print_bb = self.current_func.append_basic_block("mem_site")
            next_bb = self.current_func.append_basic_block("mem_next")
            b.cbranch(b.icmp_signed(">", count, I64(0)), print_bb, next_bb)
            b.position_at_end(print_bb)
            where = f"{file_name}، سطر {line}" if file_name else f"سطر {line}"
            self.target.error_printf(self, b, [text(f"  {where}: {type_text}".replace("%", "%%") + " × %lld\n"), count])
            b.branch(next_bb)
            b.position_at_end(next_bb)
        b.branch(done_bb)
        b.position_at_end(done_bb)

    def deref_slot(self, call):
        """محتوى(مؤشر) كموضع: (عنوان الخانة، نوع ما فيها)، بعد فحص الفراغ."""
        ptr, ptr_type = self.eval_expr(call.args[0])
        if not is_pointer(ptr_type):
            raise self.error(f"'محتوى' تتطلب مؤشراً لكن وُجد النوع '{type_to_arabic(ptr_type)}'", call)
        self.require_pointer(ptr, call)
        self._crossing = None
        return ptr, ptr_type[1]

    def emit_new(self, node):
        """جديد(قيمة): خانة على الكومة تُنسخ إليها القيمة بقاعدة الإسناد العادية."""
        pointer_type = self.sem(node)
        pointee = pointer_type[1]
        val, val_type = self.eval_expr(node.args[0])
        val = self.coerce(val, val_type, pointee, node)
        b = self.builder
        cell_ty = get_llvm_type(pointee)
        size = self.sizeof(b, cell_ty)
        if len(node.args) > 1 and not allocators.is_default_allocator(node.args[1]):
            # جديد(قيمة, م) بمخصص صريح: الخانة منه (المحلل منع القيم المُدارة فيها)
            allocator, _ = self.eval_expr(node.args[1])
            raw = self.allocators().allocate(allocator, size, node)
            cell = self.builder.bitcast(raw, cell_ty.as_pointer(), name="cell")
            self.init_slot(val, pointee, cell)
            return cell, pointer_type
        if self.debug_mem:
            raw = b.call(self.malloc_fn, [b.add(size, I64(self.MEM_HEADER_BYTES))])
            cell = b.bitcast(self.mem_register(raw, size, node, pointer_type, cell_ty), cell_ty.as_pointer(), name="cell")
        else:
            cell = b.bitcast(b.call(self.malloc_fn, [size]), cell_ty.as_pointer(), name="cell")
        self.init_slot(val, pointee, cell)          # الخانة تملك ما فيها (docs/pointers.md، القسم 9)
        return cell, pointer_type

    def emit_drop(self, cell, pointee):
        """
        التخلي عن القيم المُدارة داخل خانة تنتهي حياتها (قوائم وقواميس ونصوص، ومنها ما في حقول
        هيكلها): ينقص عدّاد كلٍّ منها.
        """
        self.emit_release_slot(self.builder, cell, pointee)

    def emit_free(self, node):
        """حرر(مؤشر): ينهي حياة الخانة ويعيد ذاكرتها، ويجعل الوسيط لاشيء إن كان موضعاً."""
        target = node.args[0]
        b = self.builder
        slot = None
        piece = None
        if self.sem(target) == "str":
            self.emit_free_str(node)
            return
        if isinstance(self.sem(target), tuple) and self.sem(target)[0] in ("list", "dict"):
            self.emit_free_container(node)
            return
        if is_slice(self.sem(target)):
            # شريحة من احجز: تُحرَّر كتلتها (مالكها)، والشريحة تُفرَّغ في موضعها
            piece, piece_type = self.eval_expr(target)
            b = self.builder
            owner = b.load(b.gep(piece, [I32(0), I32(2)]))
            data = b.bitcast(b.load(b.gep(piece, [I32(0), I32(0)])), I8P)
            self.emit_runtime_error_if(b.icmp_unsigned("==", owner, ir.Constant(I8P, None)), node,
                                       "تحرير شريحة لا تملك كتلة (فارغة، أو حُرّرت من قبل، أو من شريحة_خام)")
            b = self.builder
            self.emit_runtime_error_if(b.icmp_unsigned("!=", data, owner), node,
                                       "تحرير جزء من كتلة: حرّر الشريحة التي أرجعها احجز كاملة")
            b = self.builder
            ptr_type = ("ptr", piece_type[1])
            ptr = b.bitcast(owner, get_llvm_type(ptr_type))
        elif getattr(node, "sem_free_nulls", False):
            slot, ptr_type = self.eval_slot(target)
            ptr = self.builder.load(slot)
        else:
            ptr, ptr_type = self.eval_expr(target)
        if not is_pointer(ptr_type):
            raise self.error(f"'حرر' تتطلب مؤشراً لكن وُجد النوع '{type_to_arabic(ptr_type)}'", node)
        b = self.builder
        is_null = b.icmp_unsigned("==", ptr, ir.Constant(ptr.type, None))
        self.emit_runtime_error_if(is_null, node, "تحرير مؤشر قيمته لاشيء (هل حُرّر من قبل؟)")
        b = self.builder
        if len(node.args) > 1 and not allocators.is_default_allocator(node.args[1]):
            # حرر(ص, م) بمخصص صريح (المحلل منع القيم المُدارة في خانته: لا شيء يُتخلى عنه)
            allocator, _ = self.eval_expr(node.args[1])
            self.allocators().free(allocator, ptr, node)
            if slot is not None:
                self.builder.store(ir.Constant(ptr.type, None), slot)
            if piece is not None:
                self.empty_slice(piece)
            return
        if self.debug_mem:
            header = self.mem_header(ptr)
            self.emit_runtime_error_if(
                self.mem_is_freed(header), node,
                "تحرير مزدوج: " + self.mem_history_text(),
                lambda: self.mem_lines(header),
            )
            b = self.builder
            owner = b.load(b.gep(header, [I32(0), I32(7)]))
            if self._allocators is not None:
                # كتلة من مخصص صريح لا تُحرَّر بالافتراضي
                foreign = b.and_(b.icmp_unsigned("!=", owner, ir.Constant(I8P, None)),
                                 b.icmp_unsigned("!=", owner, self._allocators.default_value()))
                self.emit_runtime_error_if(
                    foreign, node, "تحرير بالمخصص الافتراضي لخانة حُجزت من مخصص آخر: حرّرها به، حرر(المؤشر, المخصص)")
                b = self.builder
            self.emit_drop(ptr, ptr_type[1])
            # الذاكرة لا تُعاد (حجر): العنوان لا يُعطى لخانة أخرى، ورأسها يبقى شاهداً على تحريرها
            b.store(I64(self.MEM_FREED), b.gep(header, [I32(0), I32(0)]))
            b.store(I32(getattr(node, "line", 0)), b.gep(header, [I32(0), I32(3)]))
            b.store(self.file_ptr(), b.gep(header, [I32(0), I32(5)]))
            counter = b.load(b.gep(header, [I32(0), I32(1)]))
            b.store(b.sub(b.load(counter), I64(1)), counter)
            held = b.gep(counter, [I64(1)])                 # بايتات الموضع تلي عدده (mem_site)
            b.store(b.sub(b.load(held), b.load(b.gep(header, [I32(0), I32(6)]))), held)
        else:
            self.emit_drop(ptr, ptr_type[1])
            b.call(self.extern("free", ir.FunctionType(VOID, [I8P])), [b.bitcast(ptr, I8P)])
        if slot is not None:
            b.store(ir.Constant(ptr.type, None), slot)
        if piece is not None:
            self.empty_slice(piece)

    def emit_free_container(self, node):
        """
        حرر(ق[, م]): يعيد بيانات القائمة أو القاموس ورأسه إلى مخصصه، والمتغير يصير لاشيء. لا يتبع ما في الحاوية
        (قائمة قوائم تبقى قوائمها). مخصص صريح غير الذي حجزها خطأ تشغيل.
        """
        target = node.args[0]
        if getattr(node, "sem_free_nulls", False):
            slot, ctype = self.eval_slot(target)
            box = self.builder.load(slot)
        else:
            slot = None
            box, ctype = self.eval_expr(target)
        b = self.builder
        self.emit_runtime_error_if(b.icmp_unsigned("==", box, ir.Constant(box.type, None)), node,
                                   "تحرير حاوية قيمتها لاشيء (هل حُرّرت من قبل؟)")
        b = self.builder
        if len(node.args) > 1 and not allocators.is_default_allocator(node.args[1]):
            allocator, _ = self.eval_expr(node.args[1])
            self.emit_runtime_error_if(b.icmp_unsigned("!=", box_allocator(self.builder, box), allocator), node,
                                       "تحرير حاوية بمخصص غير الذي حجزها")
        if self.debug_mem:
            # رأس الحاوية حُجز متتبَّعاً: حاوية حُرّرت عبر اسم آخر تحريرٌ مزدوج من المستخدم (لا خطأ داخلي)
            raw = self.builder.gep(self.builder.bitcast(box, I8P), [I64(-8)])
            self.emit_runtime_error_if(self.mem_is_freed(self.mem_header(raw)), node,
                                       "تحرير مزدوج: الحاوية حُرّرت من قبل (عبر اسم آخر يحملها)")
        self.builder.call(self.box_free_fn(ctype), [self.builder.bitcast(box, I8P)])
        if slot is not None:
            self.builder.store(ir.Constant(box.type, None), slot)

    def emit_free_str(self, node):
        """
        حرر(نص[, م]): يعيد مخزن النص إلى مخصصه، والنص يصير لاشيء. نص لا مخزن له (حرفيّ، أو جزء لا يبدأ عند أول مخزنه)
        خطأ تشغيل. نصوص أخرى في المخزن نفسه (ما أُلحق به في مكانه) تصير على ذاكرة محرَّرة: على كاتبها.
        """
        target = node.args[0]
        b = self.builder
        if getattr(node, "sem_free_nulls", False):
            slot, _ = self.eval_slot(target)
            text = self.builder.load(slot)
        else:
            slot = None
            text, _ = self.eval_expr(target)
        b = self.builder
        owner = b.extract_value(text, 2)
        self.emit_runtime_error_if(b.icmp_unsigned("==", owner, ir.Constant(I8P, None)), node,
                                   "تحرير نص لا يملك مخزناً (نص حرفيّ، أو لاشيء، أو حُرّر من قبل)")
        b = self.builder
        start = b.gep(owner, [I64(STR_BUF_HEAD)])
        used = b.load(b.bitcast(b.gep(owner, [I64(8)]), I64.as_pointer()))
        whole = b.and_(b.icmp_unsigned("==", b.extract_value(text, 0), start),
                       b.icmp_unsigned("==", b.extract_value(text, 1), used))
        self.emit_runtime_error_if(b.not_(whole), node,
                                   "تحرير جزء من نص: حرّر النص الذي يملأ مخزنه (لا جزءاً منه ولا نصاً أُلحق بعده)")
        b = self.builder
        if len(node.args) > 1 and not allocators.is_default_allocator(node.args[1]):
            allocator, _ = self.eval_expr(node.args[1])
            self.allocators().free(allocator, owner, node)
        elif self.debug_mem:
            # وضع الكشف: التحرير المزدوج (نص آخر في المخزن نفسه حُرّر) خطأ تشغيل
            runtime = self.allocators()
            runtime.free(runtime.default_value(), owner, node)
        else:
            self.str_free_buffer(self.builder, text)
        if slot is not None:
            self.builder.store(self.STR_NULL, slot)

    def empty_slice(self, piece):
        """الشريحة بعد تحرير كتلتها: فارغة بلا مالك (تساوي لاشيء)."""
        b = self.builder
        for index in range(3):
            field = b.gep(piece, [I32(0), I32(index)])
            b.store(ir.Constant(field.type.pointee, None), field)

    def index_slot(self, container_val, container_type, idx_val, idx_type, node):
        """موضع حاوية[فهرس] بعد تقييم الطرفين، مع فحص الحدود أو وجود المفتاح وقت التشغيل."""
        if container_type == "str":
            self._crossing = None
            return self.eval_string_index(container_val, idx_val, idx_type, node)

        if not isinstance(container_type, tuple):
            raise self.error(f"النوع '{type_to_arabic(container_type)}' لا يدعم الفهرسة", node)
        kind = container_type[0]

        if kind in ("ptr", "slice"):
            return self.low_level_slot(container_val, container_type, idx_val, node)
        if kind == "dict":
            self._crossing = (container_val, "dict")
            return self.dict_lookup_slot(container_val, container_type, idx_val, idx_type, node)

        if idx_type != "int":
            raise self.error(f"فهرس القائمة أو المصفوفة يجب أن يكون عدداً صحيحاً لا '{type_to_arabic(idx_type)}'", node)
        elem_type = container_type[1]
        if kind == "array":
            # المصفوفة جزء من موضع حاويتها: العبور هو ما تركه تقييم الحاوية
            self.emit_bounds_check(idx_val, I64(container_type[2]), node)
            elem_ptr = self.builder.gep(container_val, [I32(0), idx_val])
        elif kind == "list":
            self._crossing = (container_val, "list")
            p_data = self.builder.gep(container_val, [I32(0), I32(0)])
            p_count = self.builder.gep(container_val, [I32(0), I32(1)])
            count = self.builder.zext(self.builder.load(p_count), I64)
            self.emit_bounds_check(idx_val, count, node)
            data_ptr = self.builder.load(p_data)
            elem_ptr = self.builder.gep(data_ptr, [idx_val])
        else:
            raise self.error(f"النوع '{type_to_arabic(container_type)}' لا يدعم الفهرسة", node)
        return elem_ptr, elem_type

    def storage_base(self, crossing):
        """عنوان مخزن عناصر القائمة أو قيم القاموس الآن (يتغير إن كبرت الحاوية)."""
        header, kind = crossing
        field = 0 if kind == "list" else 1
        return self.builder.ptrtoint(self.builder.load(self.builder.gep(header, [I32(0), I32(field)])), I64)

    def eval_string_index(self, str_val, idx_val, idx_type, node):
        """نص[ف]: الحرف رقم ف (بعدد الأحرف لا البايتات) كقيمة 'رمز' في موضع مؤقت."""
        if idx_type != "int":
            raise self.error(f"فهرس النص يجب أن يكون عدداً صحيحاً لا '{type_to_arabic(idx_type)}'", node)
        text = self.require_str(str_val, node)
        b = self.builder
        length = b.call(self.get_utf8_len_fn(), [text])
        bad = b.or_(b.icmp_signed("<", idx_val, I64(0)), b.icmp_signed(">=", idx_val, length))
        self.emit_runtime_error_if(bad, node, "الفهرس %lld خارج حدود النص (الطول %lld)", [idx_val, length])
        slot = self.alloca(I32, name="str_char")
        self.builder.store(self.builder.call(self.runtime("str_char_at"), [text, idx_val]), slot)
        return slot, "char"

    def eval_logical(self, node):
        """'و' / 'او' بتقييم مختصر: الطرف الأيمن لا يُقيَّم إن حسم الأيسر النتيجة."""
        is_and = node.op == "و"

        def operand(expr):
            val, vtype = self.eval_expr(expr)
            if vtype != "bool":
                raise self.error(
                    f"المعامل المنطقي '{node.op}' يتطلب قيماً منطقية لكن وُجد النوع '{type_to_arabic(vtype)}'",
                    node,
                )
            return val

        left = operand(node.left)
        left_bb = self.builder.block
        rhs_bb = self.current_func.append_basic_block("logic_rhs")
        end_bb = self.current_func.append_basic_block("logic_end")
        if is_and:
            self.builder.cbranch(left, rhs_bb, end_bb)
        else:
            self.builder.cbranch(left, end_bb, rhs_bb)

        self.builder.position_at_end(rhs_bb)
        self.frame.conditional += 1       # ما يُحسب هنا لا يُحسب في كل مسار: مؤقتاته في مواضع مصفَّرة
        try:
            right = operand(node.right)
        finally:
            self.frame.conditional -= 1
        right_bb = self.builder.block     # قد يكون الطرف الأيمن أنشأ كتلاً جديدة
        self.builder.branch(end_bb)

        self.builder.position_at_end(end_bb)
        result = self.builder.phi(I1, name="and_tmp" if is_and else "or_tmp")
        result.add_incoming(I1(0 if is_and else 1), left_bb)
        result.add_incoming(right, right_bb)
        return result, "bool"

    def shadow_check(self, node, gen_type):
        """وضع الظل: هل النوع الذي استنتجه المولّد هو ما علّقه المحلل الدلالي على العقدة؟"""
        if getattr(node, "synthetic", False):
            return                      # عقدة أنشأها المولّد نفسه، لم يرها المحلل
        self.shadow_checked += 1
        sem_type = getattr(node, "sem_type", _MISSING)
        where = (getattr(node, "line", 0), getattr(node, "column", 0), type(node).__name__)
        if sem_type is _MISSING:
            self.shadow_findings.setdefault(where + ("unannotated",), f"المولّد: {type_to_arabic(gen_type)}")
        elif sem_type != gen_type:
            self.shadow_findings.setdefault(
                where + ("mismatch",),
                f"المحلل: {type_to_arabic(sem_type)} | المولّد: {type_to_arabic(gen_type)}",
            )

    def shadow_compare(self, node, attr, gen_type, kind):
        """وضع الظل لأنواع المتغيرات: نوع علّقه المحلل على الجملة (attr) مقابل ما سجّله المولّد."""
        sem_type = getattr(node, attr, _MISSING)
        where = (getattr(node, "line", 0), getattr(node, "column", 0), type(node).__name__)
        self.shadow_checked += 1
        if sem_type is _MISSING:
            self.shadow_findings.setdefault(where + ("unannotated",), f"({kind}) المولّد: {type_to_arabic(gen_type)}")
        elif sem_type != gen_type:
            self.shadow_findings.setdefault(
                where + (kind,),
                f"المحلل: {type_to_arabic(sem_type)} | المولّد: {type_to_arabic(gen_type)}",
            )

    def shadow_write(self):
        import json
        with open(self.shadow_path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"checked": self.shadow_checked}, ensure_ascii=False) + "\n")
            for (line, column, node, kind), detail in sorted(self.shadow_findings.items()):
                f.write(json.dumps(
                    {"kind": kind, "line": line, "column": column, "node": node, "detail": detail},
                    ensure_ascii=False) + "\n")

    def eval_expr(self, node):
        prev = self.current_node
        self.current_node = node
        try:
            res = self._eval_expr(node)
            if not isinstance(node, (GetFieldNode, IndexNode)):
                self._crossing = None       # قيمة ليست موضعاً داخل حاوية
            if self.shadow_path:
                self.shadow_check(node, res[1])
            res = self.settle_ownership(node, res)
        except CompilerError:
            raise
        except Exception as e:
            raise self.wrap_internal_error(e, node) from e
        finally:
            self.current_node = prev
        return res

    def settle_ownership(self, node, res):
        """
        بعد حساب تعبير: القيمة الجديدة المملوكة تدخل مؤقتات الجملة، والمقروءة من موضع غير محلي
        تُمسك حتى نهاية الجملة إن كان فيها استدعاء قد يزيلها من موضعها. ما يراه مستهلك التعبير
        بعد ذلك قيمة مستعارة دائماً: من يخزّنها في موضع يأخذ مرجعه بنفسه (assign / init_slot).
        """
        passthrough, self._passthrough = self._passthrough, False
        val, vtype = res
        kind = OWNERSHIP.get(type(node))
        if kind is None:
            raise self.error(f"نوع العقدة '{type(node).__name__}' بلا تصنيف ملكية (OWNERSHIP)", node,
                             kind=PHASE_INTERNAL)
        if not self.has_managed(vtype):
            return res
        if kind == "call":
            builtin = resolve_builtin(node.name, self.symbol_table)
            if builtin is not None:
                kind = "fresh" if builtin.fresh and not passthrough else "place"
            else:
                kind = "view" if self.symbol_table.contains_struct(node.name) else "fresh"
        if kind == "literal":
            kind = "view" if vtype[0] == "array" else "fresh"
        elif kind == "operator":
            kind = "fresh"              # العملية الوحيدة التي تنتج قيمة مُدارة: دمج نصين
        if kind == "fresh":
            return self.own_temp(val, vtype), vtype
        if (kind == "place" and not self.is_aggregate(vtype) and self.is_endangered(node)
                and not self.is_private_local(node)):
            return self.hold(val, vtype), vtype
        return res

    def is_endangered(self, node):
        """هل قد يزيل استدعاءٌ في الجملة هذه القيمة من موضعها قبل أن يُفرغ منها؟ (انظر mark_endangered)"""
        frame = self.frame
        if not frame.danger:
            return False
        origin = getattr(node, "read_for", None)        # متغير مصطنع لحاوية اسم[فهرس]
        key = id(node) if origin is None else ("container", id(origin))
        # عقدة من خارج تعابير الجملة (قيمة افتراضية لحقل...): الحكم المتحفظ على مستوى الجملة
        return frame.endangered.get(key, True)

    def is_private_local(self, node):
        """
        موضع لا يغيّره استدعاءٌ أثناء الجملة: متغير محلي في دالته، أو ثابت مستورد، أو متغير عام لا تصرّح أي
        دالة بأنها تسند إليه (عام س)؛ وحقل هيكل أو عنصر مصفوفة بالقيمة داخل موضع كذلك. ما يُبلغ عبر قائمة أو
        قاموس أو مؤشر ليس خاصاً: الحاوية قد يراها غير هذه الجملة.
        """
        if isinstance(node, VarNode):
            if getattr(node, "sem_module", None) is not None:
                return True
            if isinstance(self.symbol_table.get(node.name)["ptr"], ir.AllocaInstr):
                return True
            return node.name not in self.global_decl_names
        if isinstance(node, GetFieldNode):
            base_type = getattr(node.obj_expr, "sem_type", None)
            return (isinstance(base_type, tuple) and base_type[0] == "struct"
                    and self.is_private_local(node.obj_expr))
        if isinstance(node, IndexNode) and not isinstance(node.var_name, str):
            base_type = getattr(node.var_name, "sem_type", None)
            return (isinstance(base_type, tuple) and base_type[0] == "array"
                    and self.is_private_local(node.var_name))
        return False

    def _eval_expr(self, node):
        b = self.builder

        if isinstance(node, NumberNode):
            return I64(node.value), "int"
        elif isinstance(node, FloatNode):
            return DOUBLE(node.value), "float"
        elif isinstance(node, StringNode):
            return self.str_literal(node.value), "str"
        elif isinstance(node, CharNode):
            return I32(ord(node.value)), "char"
        elif isinstance(node, BoolNode):
            return I1(1 if node.value else 0), "bool"
        elif isinstance(node, NoneNode):
            return ir.Constant(I8P, None), "none"

        elif isinstance(node, DefaultAllocatorNode):
            return self.allocators().default_value(), "allocator"

        elif isinstance(node, VarNode):
            constant = getattr(node, "sem_allocator_const", None)
            if constant is not None:
                runtime = self.allocators()
                return (runtime.default_value() if constant == "الافتراضي" else runtime.system_value()), "allocator"
            info = self.lookup_var(node.name, node)
            if self.is_aggregate(info["type"]):
                return info["ptr"], info["type"]
            val = b.load(info["ptr"], name=f"load_{node.name}")
            vtype = info["type"]
            # المحلل الدلالي علّم هذا الموضع «قد يُستخدم قبل إسناده»: القائمة/القاموس غير المسند
            # مؤشر فارغ، فنوقف البرنامج برسالة بدل الانهيار عند استعماله
            if getattr(node, "maybe_unassigned", False) and isinstance(vtype, tuple) and vtype[0] in ("list", "dict"):
                is_null = b.icmp_unsigned("==", val, ir.Constant(val.type, None))
                self.emit_runtime_error_if(
                    is_null, node, f"المتغير '{node.name}' استُخدم قبل إسناد قيمة له",
                )
            return val, vtype

        elif isinstance(node, (FuncCallNode, StructInitNode)):
            name = node.name if isinstance(node, FuncCallNode) else node.struct_name

            builtin = resolve_builtin(name, self.symbol_table) if isinstance(node, FuncCallNode) else None
            if builtin is not None:
                return builtin.emit(self, node)

            if self.symbol_table.contains_struct(name):
                struct_fields, defining_table = self.symbol_table.get_struct(name)
                evaluated_args = self.eval_all(node.args)
                if len(evaluated_args) > len(struct_fields):
                    raise self.error(
                        f"الهيكل '{name}' يملك {len(struct_fields)} حقول فقط لكن مُرّر {len(evaluated_args)} قيمة",
                        node, length=len(name),
                    )

                # نوع الهيكل (ومنه أنواع حقوله) هو ما علّقه المحلل على موضع الإنشاء
                struct_type_info = self.sem(node)
                field_types = self.struct_layout(struct_type_info)[1]
                struct_ptr = self.alloca(get_llvm_type(struct_type_info), name=f"struct_{name}")
                # لكل حقل: الوسيط الذي يملؤه (بالترتيب أو بالاسم، كما ربطها المحلل) أو قيمته الافتراضية
                field_args = node.sem_field_args
                for idx, field in enumerate(struct_fields):
                    if field_args[idx] is not None:
                        f_val, f_type = evaluated_args[field_args[idx]]
                    elif field.default is not None:
                        # (هيكل معرّف داخل دالة: نطاق تعريفه هو نطاق نسخة الدالة الجارية)
                        here = self.symbol_table
                        if defining_table.parent is self.root_table:
                            self.symbol_table = defining_table
                        try:
                            f_val, f_type = self.eval_expr(field.default)
                        finally:
                            self.symbol_table = here
                    else:
                        f_val, f_type = I64(0), "int"       # الصيغة القديمة: حقل عددي بلا قيمة
                    if is_sized(field_types[idx]):
                        self.store_element(f_val, f_type, b.gep(struct_ptr, [I32(0), I32(idx)]), field_types[idx], node)
                        b = self.builder
                        continue
                    f_val = self.coerce(f_val, f_type, field_types[idx], node)
                    self.store_typed(f_val, field_types[idx], b.gep(struct_ptr, [I32(0), I32(idx)]))
                return struct_ptr, struct_type_info

            elif self.symbol_table.contains_function(name):
                return self.call_function(node)

            candidates = list(self.symbol_table.functions.keys()) + list(self.symbol_table.structs.keys())
            raise self.error(
                f"الدالة أو الهيكل '{name}' غير معرّف", node,
                hint=did_you_mean(name, candidates), length=len(name),
            )

        elif isinstance(node, IndexNode):
            located = self.eval_container_and_index(node, for_read=True)
            slot, slot_type = self.index_slot(*located, node)
            if isinstance(located[1], tuple) and located[1][0] in ("ptr", "slice"):
                return self.load_element(slot, slot_type)
            return self.value_from_slot(slot, slot_type), slot_type

        elif isinstance(node, UncheckedNode):
            saved, self._unchecked = self._unchecked, True
            try:
                return self.eval_expr(node.expr)
            finally:
                self._unchecked = saved

        elif isinstance(node, GetFieldNode):
            slot, slot_type = self.eval_slot(node)
            if is_sized(slot_type):
                return self.load_element(slot, slot_type)       # حقل بحجم ثابت: يُمدَّد إلى عدد أو كسر
            return self.value_from_slot(slot, slot_type), slot_type

        elif isinstance(node, UnaryOpNode):
            val, vtype = self.eval_expr(node.expr)
            if node.op == "!" and vtype == "bool":
                return b.not_(val, name="not_tmp"), "bool"
            elif node.op == "~" and vtype == "int":
                return b.not_(val, name="bitnot_tmp"), "int"
            elif node.op == "-":
                if vtype == "int":
                    return self.int_arith("-", I64(0), val, node), "int"
                elif vtype == "float":
                    return b.fsub(DOUBLE(0.0), val, name="fneg_tmp"), "float"
            raise self.error(
                f"العملية '{node.op}' غير مدعومة للنوع '{type_to_arabic(vtype)}'", node,
            )

        elif isinstance(node, BinaryOpNode):
            if node.op in ("و", "او"):
                return self.eval_logical(node)
            parts = self.concat_parts(node)
            if parts is not None and all(isinstance(p, StringNode) for p in parts):
                # ثوابت فقط: تُطوى وقت الترجمة نصاً حرفياً (القرار 2)، بلا حجز
                return self.str_literal("".join(p.value for p in parts)), "str"
            if parts is not None:
                # '+' على نصين: مسار الدمج نفسه الذي يسلكه '..'
                return self.emit_to_string([self.concat_part(p) for p in parts], node), "str"
            l_val, l_type = self.eval_expr(node.left)
            r_val, r_type = self.eval_expr(node.right)
            return self.apply_bin_op(l_val, l_type, r_val, r_type, node.op, node)

        elif isinstance(node, (ArrayNode, ListNode, DictNode)):
            return self.build_literal(node)

        raise self.error(
            f"نوع التعبير '{type(node).__name__}' غير مدعوم في توليد الكود", node,
            kind=PHASE_INTERNAL,
        )

    # ===================================================================
    #  الطباعة
    # ===================================================================

    def struct_print_fn(self, struct_type):
        """دالة تطبع هيكلاً من هذا النوع (بلا سطر جديد): الاسم { حقل: قيمة, ... }"""
        name = struct_type[1]
        fn = self._struct_print_fns.get(name)
        if fn is not None:
            return fn
        llvm_ty = get_llvm_type(struct_type)
        fn = ir.Function(self.module, ir.FunctionType(VOID, [llvm_ty.as_pointer()]),
                         name=self.module.get_unique_name(f"_print_struct_{name}"))
        fn.linkage = "internal"
        self._struct_print_fns[name] = fn       # يُحجز قبل بناء جسمه: حقل قد يطبع الهيكل نفسه

        saved = (self.builder, self.alloca_builder, self.current_func)
        alloca_bb = fn.append_basic_block("allocas")
        body_bb = fn.append_basic_block("entry")
        self.alloca_builder = ir.IRBuilder(alloca_bb)
        self.builder = ir.IRBuilder(body_bb)
        self.current_func = fn
        try:
            pool = self.string_pool
            val = fn.args[0]

            def pfmt(text):
                self.builder.call(self.printf, [pool.get_global_string_ptr(self.builder, text)])

            field_names, field_types = self.struct_layout(struct_type)
            pfmt(f"{struct_display(name)} {{ ")
            for idx, f_name in enumerate(field_names):
                f_type = field_types[idx]
                pfmt(f"{f_name}: ")
                f_ptr = self.builder.gep(val, [I32(0), I32(idx)])
                if is_sized(f_type):
                    self.emit_print_single_inline(*self.load_element(f_ptr, f_type))
                else:
                    self.emit_print_single_inline(self.value_from_slot(f_ptr, f_type), f_type)
                if idx < len(field_names) - 1:
                    pfmt(", ")
            pfmt(" }")
            self.builder.ret_void()
            self.alloca_builder.branch(body_bb)
        finally:
            self.builder, self.alloca_builder, self.current_func = saved
        return fn

    def emit_print_single_inline(self, val, vtype):
        self.emit_print_value(val, vtype, newline=False)

    def type_can_cycle(self, t):
        """
        هل يمكن أن تحوي قيمة من هذا النوع نفسها؟ (قائمة فيها هيكل حقله قائمة من النوع نفسه).
        الطباعة لا تتبع المؤشرات، فلا تُعدّ هنا.
        """
        known = self._cyclic_types.get(t)
        if known is not None:
            return known

        def children(x):
            if x[0] == "struct":
                return self.struct_layout(x)[1]
            if x[0] in ("list", "array"):
                return (x[1],)
            if x[0] == "dict":
                return (x[2],)
            return ()

        seen, pending, found = set(), list(children(t)), False
        while pending and not found:
            x = pending.pop()
            if x == t:
                found = True
            elif isinstance(x, tuple) and x not in seen:
                seen.add(x)
                pending.extend(children(x))
        self._cyclic_types[t] = found
        return found

    def print_seen_fn(self):
        """هل هذه الحاوية قيد الطباعة الآن؟ يمشي مكدس الحاويات الجاري طباعتها (عقد على مكدس التنفيذ)."""
        if self._print_seen_fn is not None:
            return self._print_seen_fn
        node_ty = ir.LiteralStructType([I8P, I8P])       # { عنوان الحاوية، العقدة السابقة }
        self._print_stack = ir.GlobalVariable(self.module, I8P, name="_print_stack")
        self._print_stack.linkage = "internal"
        self._print_stack.initializer = ir.Constant(I8P, None)
        fn = ir.Function(self.module, ir.FunctionType(I1, [I8P]), name="_print_seen")
        fn.linkage = "internal"
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        cur = b.alloca(I8P)
        b.store(b.load(self._print_stack), cur)
        cond_bb, body_bb, next_bb = (fn.append_basic_block(n) for n in ("cond", "body", "next"))
        yes_bb, no_bb = fn.append_basic_block("yes"), fn.append_basic_block("no")
        b.branch(cond_bb)
        b.position_at_end(cond_bb)
        b.cbranch(b.icmp_unsigned("==", b.load(cur), ir.Constant(I8P, None)), no_bb, body_bb)
        b.position_at_end(body_bb)
        node = b.bitcast(b.load(cur), node_ty.as_pointer())
        same = b.icmp_unsigned("==", b.load(b.gep(node, [I32(0), I32(0)])), fn.args[0])
        b.cbranch(same, yes_bb, next_bb)
        b.position_at_end(next_bb)
        b.store(b.load(b.gep(node, [I32(0), I32(1)])), cur)
        b.branch(cond_bb)
        b.position_at_end(yes_bb)
        b.ret(I1(1))
        b.position_at_end(no_bb)
        b.ret(I1(0))
        self._print_seen_fn = fn
        return fn

    def emit_print_value(self, val, val_type, newline=True):
        """
        يطبع قيمة. القائمة أو القاموس من نوع قد يحوي نفسه تُتتبَّع: إن كانت الحاوية نفسها قيد الطباعة
        الآن (بنية دائرية) يُطبع [...] أو {...} مكانها كما يفعل بايثون. ما سواها يُطبع كاملاً،
        ومنه الفرع المشترك غير الدائري والبنية العميقة.
        """
        if not (isinstance(val_type, tuple) and val_type[0] in ("list", "dict")
                and self.type_can_cycle(val_type)):
            return self.emit_print_plain(val, val_type, newline)

        b = self.builder
        seen_fn = self.print_seen_fn()
        addr = b.bitcast(val, I8P)
        seen_bb = self.current_func.append_basic_block("print_cycle")
        fresh_bb = self.current_func.append_basic_block("print_fresh")
        done_bb = self.current_func.append_basic_block("print_done")
        b.cbranch(b.call(seen_fn, [addr]), seen_bb, fresh_bb)

        b.position_at_end(seen_bb)
        mark = "[...]" if val_type[0] == "list" else "{...}"
        b.call(self.printf, [self.string_pool.get_global_string_ptr(b, mark)])
        b.branch(done_bb)

        b.position_at_end(fresh_bb)
        node = self.alloca(ir.LiteralStructType([I8P, I8P]), name="print_node")
        b.store(addr, b.gep(node, [I32(0), I32(0)]))
        b.store(b.load(self._print_stack), b.gep(node, [I32(0), I32(1)]))
        b.store(b.bitcast(node, I8P), self._print_stack)
        self.emit_print_plain(val, val_type, False)
        b = self.builder
        b.store(b.load(b.gep(node, [I32(0), I32(1)])), self._print_stack)
        b.branch(done_bb)

        b.position_at_end(done_bb)
        if newline:
            b.call(self.printf, [self.string_pool.get_global_string_ptr(b, "\n")])

    def emit_print_plain(self, val, val_type, newline=True):
        nl = "\n" if newline else ""
        pool = self.string_pool
        b = self.builder

        def pfmt(fmt, *args):
            b.call(self.printf, [pool.get_global_string_ptr(b, fmt)] + list(args))

        if val_type == "str":
            text, length = self.printable_str(val)
            pfmt(f"%.*s{nl}", b.trunc(length, I32), text)
        elif val_type == "int":
            pfmt(f"%lld{nl}", val)
        elif val_type == "float":
            pfmt(f"%s{nl}", self.float_text(val))
        elif val_type == "bool":
            pfmt(f"%s{nl}", self.get_bool_str_ptr(val))
        elif val_type == "char":
            pfmt(f"%s{nl}", self.get_char_str_ptr(val))
        elif val_type == "none":
            pfmt(f"لاشيء{nl}")
        elif val_type == "void":
            raise self.error("لا يمكن طباعة قيمة من النوع 'فراغ'", hint="الدالة المستدعاة لا تُرجع قيمة.")
        elif val_type == "allocator":
            pfmt(f"<مخصص>{nl}")
        elif is_pointer(val_type) or val_type == "rawptr":
            # العنوان لا يُطبع (غير حتمي) والطباعة لا تتبع المؤشر: نص ثابت
            is_null = b.icmp_unsigned("==", val, ir.Constant(val.type, None))
            text = b.select(is_null, pool.get_global_string_ptr(b, "لاشيء"),
                            pool.get_global_string_ptr(b, "<مؤشر خام>" if val_type == "rawptr" else "<مؤشر>"))
            pfmt(f"%s{nl}", text)
        elif isinstance(val_type, tuple):
            kind = val_type[0]

            if kind == "struct":
                # دالة واحدة لكل نوع هيكل (لا توليد في كل موضع): تصلح لهيكل يذكر نوعه في حقوله
                b.call(self.struct_print_fn(val_type), [val])
                if newline:
                    pfmt("\n")
                return

            if kind == "dict":
                _, key_t, val_t = val_type
                keys = b.load(b.gep(val, [I32(0), I32(0)]))
                vals = b.load(b.gep(val, [I32(0), I32(1)]))
                count_val = dict_impl.used_count(b, val)

                pfmt("{")
                i_var = self.alloca(I32, name="d_idx")
                b.store(I32(0), i_var)
                first_var = self.alloca(I1, name="d_first")
                b.store(I1(1), first_var)
                step_bb = self.current_func.append_basic_block("dict_print_step")
                loop_bb = self.current_func.append_basic_block("dict_print_loop")
                body_bb = self.current_func.append_basic_block("dict_print_body")
                sep_bb = self.current_func.append_basic_block("dict_print_sep")
                item_bb = self.current_func.append_basic_block("dict_print_item")
                after_bb = self.current_func.append_basic_block("dict_print_after")
                b.branch(loop_bb)

                b.position_at_end(loop_bb)
                curr_i = b.load(i_var)
                b.cbranch(b.icmp_unsigned(">=", curr_i, count_val), after_bb, body_bb)

                b.position_at_end(body_bb)
                shown_bb = self.current_func.append_basic_block("dict_print_live")
                b.cbranch(dict_impl.entry_is_live(b, val, b.zext(curr_i, I64)), shown_bb, step_bb)   # المحذوف يُتخطى
                b.position_at_end(shown_bb)
                b.cbranch(b.load(first_var), item_bb, sep_bb)

                b.position_at_end(sep_bb)
                pfmt(", ")
                b.branch(item_bb)

                b.position_at_end(item_bb)
                k_ptr = b.gep(keys, [curr_i])
                v_ptr = b.gep(vals, [curr_i])
                self.emit_print_single_inline(self.value_from_slot(k_ptr, key_t), key_t)
                pfmt(": ")
                self.emit_print_single_inline(self.value_from_slot(v_ptr, val_t), val_t)
                b.store(I1(0), first_var)
                b.branch(step_bb)

                b.position_at_end(step_bb)
                b.store(b.add(b.load(i_var), I32(1)), i_var)
                b.branch(loop_bb)

                b.position_at_end(after_bb)
                pfmt(f"}}{nl}")
                return

            elem_type = val_type[1]
            pfmt("[")

            if kind == "array":
                count = val_type[2]
                for i in range(count):
                    elem_ptr = b.gep(val, [I32(0), I32(i)])
                    self.emit_print_single_inline(self.value_from_slot(elem_ptr, elem_type), elem_type)
                    if i < count - 1:
                        pfmt(", ")

            elif kind == "list":
                p_data = b.gep(val, [I32(0), I32(0)])
                p_count = b.gep(val, [I32(0), I32(1)])
                data_ptr = b.load(p_data)
                count_val = b.load(p_count)

                i_var = self.alloca(I32, name="p_idx")
                b.store(I32(0), i_var)
                loop_bb = self.current_func.append_basic_block("list_print_loop")
                body_bb = self.current_func.append_basic_block("list_print_body")
                sep_bb = self.current_func.append_basic_block("list_print_sep")
                item_bb = self.current_func.append_basic_block("list_print_item")
                after_bb = self.current_func.append_basic_block("list_print_after")
                b.branch(loop_bb)

                b.position_at_end(loop_bb)
                curr_i = b.load(i_var)
                b.cbranch(b.icmp_unsigned(">=", curr_i, count_val), after_bb, body_bb)

                b.position_at_end(body_bb)
                b.cbranch(b.icmp_unsigned("==", curr_i, I32(0)), item_bb, sep_bb)

                b.position_at_end(sep_bb)
                pfmt(", ")
                b.branch(item_bb)

                b.position_at_end(item_bb)
                elem_ptr = b.gep(data_ptr, [curr_i])
                self.emit_print_single_inline(self.value_from_slot(elem_ptr, elem_type), elem_type)
                b.store(b.add(curr_i, I32(1)), i_var)
                b.branch(loop_bb)

                b.position_at_end(after_bb)

            pfmt(f"]{nl}")

    # ===================================================================
    #  الجمل
    # ===================================================================

    def execute_statement(self, node):
        prev = self.current_node
        self.current_node = node
        try:
            if self.debug_mem and getattr(node, "line", 0):
                # موضع الجملة الجارية: يُسجَّل في رأس كل قيمة مُدارة تُنشأ أثناءها
                g = self.rc_debug_globals()
                self.builder.store(I32(node.line), g["line"])
                if self.file_label is not None:
                    self.builder.store(self.file_ptr(), g["file"])
            frame = self.frame
            used, danger, endangered = dict(frame.temp_used), frame.danger, frame.endangered
            temps = []
            frame.temp_frames.append(temps)
            header = self.statement_header(node)
            frame.danger = self.has_dangerous_call(header)
            frame.endangered = self.mark_endangered(header) if frame.danger else {}
            try:
                result = self._execute_statement(node)
                self.flush_temps(temps)         # نهاية الجملة: التخلي عن مؤقتاتها المملوكة
                return result
            finally:
                frame.temp_frames.pop()
                frame.temp_used, frame.danger, frame.endangered = used, danger, endangered
        except CompilerError:
            raise
        except Exception as e:
            raise self.wrap_internal_error(e, node) from e
        finally:
            self.current_node = prev

    def push_loop(self, continue_bb, break_bb):
        self.loop_stack.append((continue_bb, break_bb))
        self.frame.loop_depths[break_bb] = len(self.frame.temp_frames)
        self.frame.defer_depths[break_bb] = len(self.defer_frames)

    # ---------------------------------------------------------------- خاتمه
    def execute_block(self, stmts):
        """
        جمل كتلة (جسم دالة أو حلقة أو فرع) حتى أول جملة تنهيها. ما أُجِّل فيها بـ«خاتمه» يُولَّد عند نهايتها بعكس
        ترتيبه؛ ومخارجها الأخرى (ارجع، توقف، تجاوز) تولّده بنفسها قبل القفز (emit_defers).
        """
        self.defer_frames.append([])
        try:
            result = None
            for stmt in stmts:
                result = self.execute_statement(stmt)
                if result in ("RETURN", "BREAK", "CONTINUE"):
                    break
            if result not in ("RETURN", "BREAK", "CONTINUE") and not self.builder.block.is_terminated:
                self.emit_defers(len(self.defer_frames) - 1)
            return result
        finally:
            self.defer_frames.pop()

    def emit_defers(self, down_to):
        """يولّد المؤجَّل في الكتل الجارية من الأعمق حتى الكتلة رقم down_to (شاملة)، كلٌّ بعكس ترتيبه."""
        for pending in reversed(self.defer_frames[down_to:]):
            for stmt in reversed(pending):
                self.execute_statement(stmt)

    def eval_condition(self, expr, what):
        cond_val, cond_type = self.eval_expr(expr)
        if cond_type != "bool":
            raise self.error(
                f"{what} يجب أن يكون قيمة منطقية لكنه من النوع '{type_to_arabic(cond_type)}'", expr,
                hint="استخدم مقارنة مثل: س != 0",
            )
        # الشرط قد يُعاد تقييمه (حلقة): مؤقتاته يُتخلى عنها الآن لا عند نهاية الجملة
        self.flush_temps(self.frame.temp_frames[-1])
        return cond_val

    def _execute_statement(self, node):
        if isinstance(node, BreakNode):
            if not self.loop_stack:
                raise self.error("'توقف' خارج حلقة", node)
            continue_bb, break_bb = self.loop_stack[-1]
            self.emit_defers(self.frame.defer_depths[break_bb])
            self.flush_frames(self.frame.loop_depths[break_bb])
            self.builder.branch(break_bb)
            return "BREAK"

        elif isinstance(node, ContinueNode):
            if not self.loop_stack:
                raise self.error("'تجاوز' خارج حلقة", node)
            continue_bb, break_bb = self.loop_stack[-1]
            self.emit_defers(self.frame.defer_depths[break_bb])
            self.flush_frames(self.frame.loop_depths[break_bb])
            self.builder.branch(continue_bb)
            return "CONTINUE"

        elif isinstance(node, GlobalDeclNode):
            for name, _column in node.names:
                entry = self.main_table.symbols.get(name)
                if entry is None or not self.in_function:
                    raise self.error(f"لا يوجد متغير عام باسم '{name}' يمكن التصريح به هنا", node)
                self.symbol_table.symbols[name] = entry    # الاسم المحلي يشير إلى المتغير العام نفسه

        elif isinstance(node, ExternFuncNode):
            self.symbol_table.define_function(node.name, {"node": node, "extern": True, "module": self.module_key})

        elif isinstance(node, FuncDefNode):
            self.symbol_table.define_function(node.name, {
                "node": node,
                "module": self.module_key,
                "compiled_versions": {}
            })

        elif isinstance(node, ReturnNode):
            if self.current_ret_type is None:
                raise self.error("'ارجع' خارج دالة", node)
            if self.shadow_path:
                # نوع إرجاع النسخة كما رآه المحلل عند هذه الجملة مقابل ما أخذه المولّد من موضع الاستدعاء
                self.shadow_compare(node, "sem_ret_type", self.current_ret_type, "ret_mismatch")
            if node.value_expr is not None:
                if self.current_ret_type == "void":
                    raise self.error("الدالة من نوع 'فراغ' ولا يمكنها إرجاع قيمة", node)
                val, vtype = self.eval_expr(node.value_expr)
                val = self.coerce(val, vtype, self.current_ret_type, node)
                # القيمة المرجَعة مملوكة للمستدعي (+1)، ثم يُتخلى عن مؤقتات الجمل الجارية ومتغيرات الدالة
                self.store_typed(val, self.current_ret_type, self.frame.ret_slot)
                if self.is_aggregate(self.current_ret_type) or not self.take_temp(val):
                    self.emit_retain_slot(self.builder, self.frame.ret_slot, self.current_ret_type)
            elif self.current_ret_type != "void":
                raise self.error(
                    f"يجب أن تُرجع الدالة قيمة من النوع '{type_to_arabic(self.current_ret_type)}'", node,
                )
            # القيمة حُسبت وحُفظت أولاً، ثم خاتمات الكتل كلها حتى جسم الدالة
            self.emit_defers(0)
            self.flush_frames()
            self.builder.branch(self.frame.exit_bb)
            return "RETURN"

        elif isinstance(node, (FuncCallNode, StructInitNode)):
            self.eval_expr(node)

        elif isinstance(node, DeferNode):
            self.defer_frames[-1].append(node.stmt)

        elif isinstance(node, StructDefNode):
            # مع الحقول نطاق التعريف: القيم الافتراضية تُقيَّم فيه لا في نطاق موضع الإنشاء
            self.symbol_table.define_struct(node.struct_name, (node.fields, self.symbol_table))
            self.register_struct(node)

        elif isinstance(node, SetFieldNode):
            # القيمة أولاً ثم موضع الحقل: تقييمها قد يكبّر الحاوية التي فيها الهيكل فيتحرك موضعه
            val, val_type = self.eval_expr(node.value_expr)
            val = self.materialize(val, val_type) if contains_call(node.obj_expr) else val
            obj_ptr, obj_type = self.eval_expr(node.obj_expr)
            obj_ptr, obj_type = self.struct_base(obj_ptr, obj_type, node)
            if not (isinstance(obj_type, tuple) and obj_type[0] == "struct"):
                raise self.error(f"النوع '{type_to_arabic(obj_type)}' لا يملك حقولاً", node)
            struct_name = obj_type[1]
            field_names, field_types = self.struct_layout(obj_type)
            if node.field_name not in field_names:
                raise self.error(
                    f"الهيكل '{struct_name}' لا يملك حقلاً باسم '{node.field_name}'", node,
                    hint=did_you_mean(node.field_name, field_names),
                )
            field_idx = field_names.index(node.field_name)
            field_type = field_types[field_idx]
            f_ptr = self.builder.gep(obj_ptr, [I32(0), I32(field_idx)])
            if is_sized(field_type):
                # حقل بحجم ثابت: الكتابة تفحص المدى
                self.store_element(val, val_type, f_ptr, field_type, node)
                return None
            val = self.coerce(val, val_type, field_type, node)
            self.assign(val, field_type, f_ptr)

        elif isinstance(node, IfNode):
            cond_val = self.eval_condition(node.condition, "شرط 'اذا'")

            then_bb = self.current_func.append_basic_block("if_then")
            else_bb = self.current_func.append_basic_block("if_else") if node.else_body else None
            merge_bb = self.current_func.append_basic_block("if_after")

            if else_bb:
                self.builder.cbranch(cond_val, then_bb, else_bb)
            else:
                self.builder.cbranch(cond_val, then_bb, merge_bb)

            self.builder.position_at_end(then_bb)
            then_ret = self.execute_block(node.body) == "RETURN"
            if not self.builder.block.is_terminated:
                self.builder.branch(merge_bb)

            else_ret = False
            if else_bb:
                self.builder.position_at_end(else_bb)
                else_ret = self.execute_block(node.else_body) == "RETURN"
                if not self.builder.block.is_terminated:
                    self.builder.branch(merge_bb)

            self.builder.position_at_end(merge_bb)
            # الجملة تُنهي الدالة فقط إذا أرجع الفرعان معاً (يلزم وجود 'غير ذلك')
            if node.else_body and then_ret and else_ret:
                return "RETURN"

        elif isinstance(node, SwitchNode):
            target_val, target_type = self.eval_expr(node.expr)

            end_bb = self.current_func.append_basic_block("switch_end")

            case_bodies = []
            test_bbs = []
            default_body_bb = None

            for idx, case in enumerate(node.cases):
                body_bb = self.current_func.append_basic_block(f"switch_body_{idx}")
                case_bodies.append(body_bb)
                if case.is_default:
                    default_body_bb = body_bb
                    test_bbs.append(None)
                else:
                    test_bb = self.current_func.append_basic_block(f"switch_test_{idx}")
                    test_bbs.append(test_bb)

            if default_body_bb is None:
                default_body_bb = end_bb

            first_test = next((tb for tb in test_bbs if tb is not None), default_body_bb)
            self.builder.branch(first_test)

            non_default_indices = [i for i, c in enumerate(node.cases) if not c.is_default]

            for k, idx in enumerate(non_default_indices):
                case = node.cases[idx]
                curr_test_bb = test_bbs[idx]
                body_bb = case_bodies[idx]

                if k + 1 < len(non_default_indices):
                    next_failure_bb = test_bbs[non_default_indices[k + 1]]
                else:
                    next_failure_bb = default_body_bb

                self.builder.position_at_end(curr_test_bb)

                for p_idx, pattern in enumerate(case.patterns):
                    self.frame.conditional += 1     # النمط يُقيَّم فقط إن لم يطابق ما قبله
                    try:
                        pat_val, pat_type = self.eval_expr(pattern)
                    finally:
                        self.frame.conditional -= 1
                    match_cond, _ = self.apply_bin_op(target_val, target_type, pat_val, pat_type, "==", pattern)

                    if p_idx == len(case.patterns) - 1:
                        self.builder.cbranch(match_cond, body_bb, next_failure_bb)
                    else:
                        next_pat_bb = self.current_func.append_basic_block(f"switch_test_{idx}_pat_{p_idx+1}")
                        self.builder.cbranch(match_cond, body_bb, next_pat_bb)
                        self.builder.position_at_end(next_pat_bb)

            for idx, case in enumerate(node.cases):
                body_bb = case_bodies[idx]
                self.builder.position_at_end(body_bb)

                self.execute_block(case.body)

                if not self.builder.block.is_terminated:
                    self.builder.branch(end_bb)

            self.builder.position_at_end(end_bb)

        elif isinstance(node, ConstAssignNode):
            val, val_type = self.eval_expr(node.value_expr)
            if self.has_assign_target(node.var_name):
                info = self.symbol_table.get(node.var_name)
                if info.get("is_const", False):
                    raise self.error(f"لا يمكن إعادة تعريف الثابت '{node.var_name}'", node)
                raise self.error(f"المتغير '{node.var_name}' معرف بالفعل ولا يمكن إعادة تعريفه كـ ثابت", node)

            var_type = self.sem(node, "sem_var_type")
            self.declare_var(node.var_name, self.coerce(val, val_type, var_type, node), var_type, is_const=True)

        elif isinstance(node, AssignNode):
            if self.append_in_place(node):
                return None
            # نوع المتغير بعد الإسناد من تعليق المحلل: النوع المصرّح به عند التعريف، ونوع المتغير
            # القائم عند إعادة الإسناد (ومتغير بدأ بـ لاشيء يصير نصاً عند أول نص يُسند إليه)
            val, val_type = self.eval_expr(node.value_expr)
            var_type = self.sem(node, "sem_var_type")
            val = self.coerce(val, val_type, var_type, node)
            if self.has_assign_target(node.var_name):
                info = self.symbol_table.get(node.var_name)
                if info.get("is_const", False):
                    raise self.error(f"لا يمكن تعديل قيمة الثابت '{node.var_name}'", node, length=len(node.var_name))
                info["type"] = var_type
                self.register_slot(info["ptr"], var_type)      # النوع قد يتغير (لاشيء صار نصاً)
                self.assign(val, var_type, info["ptr"])
            else:
                self.declare_var(node.var_name, val, var_type)

        elif isinstance(node, DerefAssignNode):
            # القيمة أولاً ثم الخانة، كسائر صور الإسناد
            val, val_type = self.eval_expr(node.value_expr)
            if contains_call(node.target):
                val = self.materialize(val, val_type)
            slot, slot_type = self.deref_slot(node.target)
            if is_sized(slot_type):
                self.store_element(val, val_type, slot, slot_type, node)
            else:
                self.assign(self.coerce(val, val_type, slot_type, node), slot_type, slot)

        elif isinstance(node, IndexAssignNode):
            # اسم[حجم] = [عناصر]: الصيغة القديمة لتعريف مصفوفة إن لم يكن الاسم حاوية يُسند إلى عنصرها
            # (القرار علّقه المحلل الدلالي على الجملة)
            if getattr(node, "sem_array_form", False):
                return self.execute_statement(node.array_form)

            # القيمة أولاً (كما في الإسناد المركّب وإسناد الحقل) ثم الحاوية والفهرس
            val, val_type = self.eval_expr(node.value_expr)
            if contains_call(node.index_expr) or contains_call(node.var_name):
                val = self.materialize(val, val_type)
            container_val, container_type, idx_val, idx_type = self.eval_container_and_index(node)

            if not isinstance(container_type, tuple):
                raise self.error(f"النوع '{type_to_arabic(container_type)}' لا يدعم تعيين الفهرس", node)
            kind = container_type[0]

            if kind in ("ptr", "slice"):
                unchecked = getattr(node, "unchecked", None) is not None
                saved, self._unchecked = self._unchecked, unchecked
                try:
                    slot, storage_t = self.low_level_slot(container_val, container_type, idx_val, node)
                finally:
                    self._unchecked = saved
                self.store_element(val, val_type, slot, storage_t, node, unchecked=unchecked)
            elif kind == "dict":
                self.dict_set(container_val, container_type, idx_val, idx_type, val, val_type, node)
            else:
                if idx_type != "int":
                    raise self.error(f"فهرس القائمة أو المصفوفة يجب أن يكون عدداً صحيحاً لا '{type_to_arabic(idx_type)}'", node)
                elem_type = container_type[1]
                val = self.coerce(val, val_type, elem_type, node)
                # بلا_فحص قبل الجملة (في خطر): لا فحص حدود لهذا الإسناد
                saved_unchecked, self._unchecked = self._unchecked, getattr(node, "unchecked", None) is not None
                if kind == "array":
                    self.emit_bounds_check(idx_val, I64(container_type[2]), node)
                    elem_ptr = self.builder.gep(container_val, [I32(0), idx_val])
                elif kind == "list":
                    p_data_ptr = self.builder.gep(container_val, [I32(0), I32(0)])
                    p_count = self.builder.gep(container_val, [I32(0), I32(1)])
                    count = self.builder.zext(self.builder.load(p_count), I64)
                    self.emit_bounds_check(idx_val, count, node)
                    data_ptr = self.builder.load(p_data_ptr)
                    elem_ptr = self.builder.gep(data_ptr, [idx_val])
                else:
                    raise self.error(f"النوع '{type_to_arabic(container_type)}' لا يدعم تعيين الفهرس", node)
                self._unchecked = saved_unchecked
                self.assign(val, elem_type, elem_ptr)

        elif isinstance(node, AugAssignNode):
            # الترتيب كما في بايثون: يُحدَّد الموضع (المتغير، أو الحاوية والفهرس مع فحص الحدود أو
            # وجود المفتاح) وتُقرأ قيمته الحالية، ثم يُقيَّم الطرف الأيمن، ثم تُكتب النتيجة. فإن عدّل
            # الطرف الأيمن الموضع نفسه (دالة تغيّر المتغير العام أو العنصر) استُبدل تعديله بالنتيجة.
            target = node.target
            if isinstance(target, VarNode) and self.lookup_var(target.name, target).get("is_const", False):
                raise self.error(
                    f"لا يمكن تعديل قيمة الثابت '{target.name}'", target, length=len(target.name),
                )
            if (node.op == "+" and isinstance(target, VarNode) and self.lookup_var(target.name, target)["type"] == "str"
                    and self.emit_append(target, [node.value_expr], node)):
                return None             # نص += ذيل: الإلحاق في المكان، كما في ن = ن + ذيل
            dict_target = None
            if isinstance(target, FuncCallNode) and is_sized(self.sem(target.args[0])[1] if is_pointer(getattr(target.args[0], "sem_type", None)) else None):
                # محتوى(م) += قيمة  لمؤشر إلى عنصر بحجم ثابت
                slot, storage_t = self.deref_slot(target)
                current, current_type = self.load_element(slot, storage_t)
                val, val_type = self.eval_expr(node.value_expr)
                res, res_type = self.apply_bin_op(current, current_type, val, val_type, node.op, node)
                self.store_element(res, res_type, slot, storage_t, node)
                return None
            if isinstance(target, IndexNode):
                located = self.eval_container_and_index(target)
                if isinstance(located[1], tuple) and located[1][0] in ("ptr", "slice"):
                    # عنصر كتلة أو شريحة: الذاكرة الخام لا تتحرك، والعنصر قد يكون بحجم ثابت
                    unchecked = getattr(node, "unchecked", None) is not None
                    saved, self._unchecked = self._unchecked, unchecked
                    try:
                        slot, storage_t = self.index_slot(*located, target)
                    finally:
                        self._unchecked = saved
                    current, current_type = self.load_element(slot, storage_t)
                    val, val_type = self.eval_expr(node.value_expr)
                    res, res_type = self.apply_bin_op(current, current_type, val, val_type, node.op, node)
                    self.store_element(res, res_type, slot, storage_t, node, unchecked=unchecked)
                    return None
                slot, slot_type = self.index_slot(*located, target)
                if isinstance(located[1], tuple) and located[1][0] == "dict":
                    dict_target = located
            else:
                slot, slot_type = self.eval_slot(target)
            if is_sized(slot_type):
                # حقل بحجم ثابت (ه.حقل += قيمة): يُقرأ عدداً، والكتابة تفحص المدى (والهيكل لا يتحرك أثناء الجملة)
                current, current_type = self.load_element(slot, slot_type)
                val, val_type = self.eval_expr(node.value_expr)
                res, res_type = self.apply_bin_op(current, current_type, val, val_type, node.op, node)
                self.store_element(res, res_type, slot, slot_type, node)
                return None
            crossing = self._crossing
            current = self.builder.load(slot)
            # الطرف الأيمن إن كان فيه استدعاء قد يكبّر الحاوية التي فيها الموضع فيتحرك مخزنها
            may_move = crossing is not None and contains_call(node.value_expr)
            old_base = self.storage_base(crossing) if may_move and dict_target is None else None
            if slot_type == "str":
                # نص += نص (حيث لا يصلح الإلحاق في المكان): دمج في نص جديد يأخذه الموضع، كما في س = س + ذيل
                val, val_type = self.eval_expr(node.value_expr)
                res = self.emit_to_string([(current, "str"), (val, val_type)], node)
            else:
                val, val_type = self.eval_expr(node.value_expr)
                res, res_type = self.apply_bin_op(current, slot_type, val, val_type, node.op, node)
                res = self.coerce(res, res_type, slot_type, node)
            if may_move and dict_target is not None:
                # الكتابة بالمفتاح كما في بايثون: إن حذفه الطرف الأيمن أُعيد إدراجه
                container_val, container_type, key_val, key_type = dict_target
                self.dict_set(container_val, container_type, key_val, key_type, res, slot_type, node)
            else:
                if may_move:
                    b = self.builder
                    moved = b.sub(self.storage_base(crossing), old_base)
                    slot = b.inttoptr(b.add(b.ptrtoint(slot, I64), moved), slot.type)
                self.assign(res, slot_type, slot)

        elif isinstance(node, UnsafeBlockNode):
            # خطر: لا نطاق للمتغيرات ولا كود خاص (المنطقة قيد يفحصه المحلل الدلالي)؛ وهي كتلة لـ خاتمه كغيرها
            return self.execute_block(node.body)

        elif isinstance(node, WhileNode):
            loop_cond_bb = self.current_func.append_basic_block("while_cond")
            loop_body_bb = self.current_func.append_basic_block("while_body")
            loop_after_bb = self.current_func.append_basic_block("while_after")

            self.builder.branch(loop_cond_bb)

            self.builder.position_at_end(loop_cond_bb)
            cond_val = self.eval_condition(node.condition, "شرط 'طالما'")
            self.builder.cbranch(cond_val, loop_body_bb, loop_after_bb)

            self.builder.position_at_end(loop_body_bb)
            self.push_loop(loop_cond_bb, loop_after_bb)

            self.execute_block(node.body)

            self.loop_stack.pop()

            if not self.builder.block.is_terminated:
                self.builder.branch(loop_cond_bb)

            self.builder.position_at_end(loop_after_bb)

        elif isinstance(node, ForInNode):
            if is_range_call(node.iterable_expr, self.symbol_table):
                return self.execute_range_loop(node)

            iter_val, iter_type = self.eval_expr(node.iterable_expr)
            if iter_type == "str":
                # النص يبقى حياً طوال الحلقة ولو أسند جسمها إلى المتغير الذي جاء منه
                return self.execute_string_loop(node, self.hold(iter_val, iter_type))
            if isinstance(iter_type, tuple) and iter_type[0] == "slice":
                return self.execute_slice_loop(node, iter_val, iter_type)
            if not (isinstance(iter_type, tuple) and iter_type[0] in ("array", "list", "dict")):
                raise self.error(
                    f"لا يمكن التكرار على النوع '{type_to_arabic(iter_type)}'", node.iterable_expr,
                    hint="التكرار متاح للمصفوفات والقوائم والقواميس.",
                )
            if iter_type[0] in ("list", "dict"):
                # الحاوية تبقى حية طوال الحلقة ولو أسند جسمها إلى المتغير الذي جاءت منه
                iter_val = self.hold(iter_val, iter_type)
            if self.is_aggregate(iter_type) and contains_call(node.body):
                # مصفوفة مأخوذة من داخل حاوية قد يكبّرها جسم الحلقة: نمرّ على نسخة ثابتة منها
                iter_val = self.materialize(iter_val, iter_type)
            kind, elem_type = iter_type[0], iter_type[1]   # للقاموس: العنصر هو المفتاح
            elem_llvm_ty = get_llvm_type(elem_type)

            if kind == "array":
                count_val = I32(iter_type[2])
            elif kind == "list":
                count_val = self.builder.load(self.builder.gep(iter_val, [I32(0), I32(1)]))
            else:
                # القاموس: المرور على مدخلاته بترتيب الإدراج (ومنها المحذوفة، وتُتخطى)
                count_val = dict_impl.used_count(self.builder, iter_val)

            idx_var = self.alloca(I32, name="for_idx")
            self.builder.store(I32(0), idx_var)

            if self.shadow_path:
                self.shadow_compare(node, "sem_item_type", elem_type, "var_mismatch")
            elem_type = self.sem(node, "sem_item_type")
            item_alloc = self.new_var_slot(elem_llvm_ty, node.item_name)
            self.register_slot(item_alloc, elem_type)
            self.symbol_table.set(node.item_name, item_alloc, elem_type)

            loop_cond_bb = self.current_func.append_basic_block("for_cond")
            loop_body_bb = self.current_func.append_basic_block("for_body")
            loop_step_bb = self.current_func.append_basic_block("for_step")
            loop_after_bb = self.current_func.append_basic_block("for_after")

            self.builder.branch(loop_cond_bb)

            self.builder.position_at_end(loop_cond_bb)
            curr_idx = self.builder.load(idx_var)
            cond = self.builder.icmp_unsigned("<", curr_idx, count_val)
            if kind == "dict":
                # قد يُحذف من القاموس (أو تُرصّ مدخلاته) داخل الحلقة: لا نتجاوز عدد مدخلاته الحالي
                used_now = dict_impl.used_count(self.builder, iter_val)
                cond = self.builder.and_(cond, self.builder.icmp_unsigned("<", curr_idx, used_now))
            self.builder.cbranch(cond, loop_body_bb, loop_after_bb)

            self.builder.position_at_end(loop_body_bb)
            curr_idx = self.builder.load(idx_var)
            if kind == "dict":
                # مدخل محذوف (شاهد): يُتخطى إلى التالي
                live_bb = self.current_func.append_basic_block("for_live")
                is_live = dict_impl.entry_is_live(self.builder, iter_val, self.builder.zext(curr_idx, I64))
                self.builder.cbranch(is_live, live_bb, loop_step_bb)
                self.builder.position_at_end(live_bb)

            # مؤشر العنصر يُحسب داخل الجسم من الرأس مباشرة كي يبقى صالحاً حتى لو أُعيد تخصيص الذاكرة
            if kind == "array":
                elem_ptr = self.builder.gep(iter_val, [I32(0), curr_idx])
            else:
                data_ptr = self.builder.load(self.builder.gep(iter_val, [I32(0), I32(0)]))
                elem_ptr = self.builder.gep(data_ptr, [curr_idx])

            self.assign(self.value_from_slot(elem_ptr, elem_type), elem_type, item_alloc)

            self.push_loop(loop_step_bb, loop_after_bb)

            self.execute_block(node.body)

            self.loop_stack.pop()

            if not self.builder.block.is_terminated:
                self.builder.branch(loop_step_bb)

            self.builder.position_at_end(loop_step_bb)
            curr_idx_step = self.builder.load(idx_var)
            next_idx = self.builder.add(curr_idx_step, I32(1))
            self.builder.store(next_idx, idx_var)
            self.builder.branch(loop_cond_bb)

            self.builder.position_at_end(loop_after_bb)

    def execute_string_loop(self, node, str_val):
        """لكل ح في نص: يمر على حروف النص (نقاط ترميز) مرة واحدة، بموضع بايت يتقدم حرفاً حرفاً."""
        text = self.require_str(str_val, node.iterable_expr)
        b = self.builder
        pos = self.alloca(I64, name="str_pos")
        b.store(I64(0), pos)
        if self.shadow_path:
            self.shadow_compare(node, "sem_item_type", "char", "var_mismatch")
        item_alloc = self.new_var_slot(I32, node.item_name)
        self.symbol_table.set(node.item_name, item_alloc, "char")

        cond_bb = self.current_func.append_basic_block("str_cond")
        body_bb = self.current_func.append_basic_block("str_body")
        step_bb = self.current_func.append_basic_block("str_step")
        after_bb = self.current_func.append_basic_block("str_after")
        b.branch(cond_bb)

        b.position_at_end(cond_bb)
        at = b.gep(text, [b.load(pos)])
        b.cbranch(b.icmp_unsigned("==", b.load(at), I8(0)), after_bb, body_bb)

        b.position_at_end(body_bb)
        b.store(b.call(self.runtime("utf8_decode"), [at]), item_alloc)
        self.push_loop(step_bb, after_bb)
        self.execute_block(node.body)
        self.loop_stack.pop()
        if not self.builder.block.is_terminated:
            self.builder.branch(step_bb)

        # الحرف التالي: طول الحرف الحالي بالبايتات (1 لبايت غير صالح، فلا يُتجاوز الصفر المنهي)
        b = self.builder
        b.position_at_end(step_bb)
        here = b.load(pos)
        b.store(b.add(here, b.call(self.runtime("utf8_char_len"), [b.gep(text, [here])])), pos)
        b.branch(cond_bb)

        b.position_at_end(after_bb)

    def execute_range_loop(self, node):
        """لكل ع في مدى(البداية, النهاية[, الخطوة]): عدّاد صحيح من البداية إلى ما قبل النهاية."""
        call = node.iterable_expr
        bounds = []
        for arg in call.args:
            val, vtype = self.eval_expr(arg)
            if vtype != "int":
                raise self.error(
                    f"حدود 'مدى' يجب أن تكون أعداداً صحيحة لكن وُجد النوع '{type_to_arabic(vtype)}'", arg,
                )
            bounds.append(val)
        step_val = None
        if len(bounds) == 1:
            start_val, end_val = I64(0), bounds[0]
        elif len(bounds) == 2:
            start_val, end_val = bounds
        elif len(bounds) == 3:
            start_val, end_val, step_val = bounds
            self.emit_runtime_error_if(
                self.builder.icmp_signed("==", step_val, I64(0)), call.args[2],
                "خطوة 'مدى' لا يمكن أن تكون صفراً",
            )
        else:
            raise self.error("'مدى' تتطلب من وسيط واحد إلى ثلاثة وسطاء", call, length=len(call.name))

        # العدّاد الداخلي مستقل عن متغير الحلقة: تعديل المتغير داخل الجسم لا يغيّر عدد الدورات
        counter = self.alloca(I64, name="range_idx")
        self.builder.store(start_val, counter)
        if self.shadow_path:
            self.shadow_compare(node, "sem_item_type", "int", "var_mismatch")
        item_alloc = self.new_var_slot(I64, node.item_name)
        self.symbol_table.set(node.item_name, item_alloc, "int")

        loop_cond_bb = self.current_func.append_basic_block("range_cond")
        loop_body_bb = self.current_func.append_basic_block("range_body")
        loop_step_bb = self.current_func.append_basic_block("range_step")
        loop_after_bb = self.current_func.append_basic_block("range_after")
        self.builder.branch(loop_cond_bb)

        self.builder.position_at_end(loop_cond_bb)
        current = self.builder.load(counter)
        keep_going = self.builder.icmp_signed("<", current, end_val)
        if step_val is not None:
            # خطوة سالبة: العدّ تنازلي ويستمر ما دام العدّاد أكبر من النهاية
            keep_going = self.builder.select(
                self.builder.icmp_signed(">", step_val, I64(0)),
                keep_going, self.builder.icmp_signed(">", current, end_val),
            )
        self.builder.cbranch(keep_going, loop_body_bb, loop_after_bb)

        self.builder.position_at_end(loop_body_bb)
        self.builder.store(current, item_alloc)
        self.push_loop(loop_step_bb, loop_after_bb)
        self.execute_block(node.body)
        self.loop_stack.pop()
        if not self.builder.block.is_terminated:
            self.builder.branch(loop_step_bb)

        self.builder.position_at_end(loop_step_bb)
        step = step_val if step_val is not None else I64(1)
        self.builder.store(self.builder.add(self.builder.load(counter), step), counter)
        self.builder.branch(loop_cond_bb)

        self.builder.position_at_end(loop_after_bb)

    # ===================================================================
    #  التجميع والتنفيذ
    # ===================================================================

    def execute_program(self, program):
        """يولّد جمل المستوى الأعلى لكل وحدة بترتيب التبعيات (تهيئة المكتبات ثم البرنامج الرئيسي)."""
        self.program = program
        for module in program.modules:
            self.module_tables[module.key] = SymbolTable(parent=self.root_table)
        for module in program.modules:
            self.enter_module(module.key)
            self.symbol_table = self.main_table
            self.execute_top_level(module.nodes)

    def execute_top_level(self, nodes):
        """جمل المستوى الأعلى لملف: كتلة كغيرها، فخاتماتها تُنفَّذ عند نهاية جمله (نهاية البرنامج للملف الرئيسي)."""
        self.defer_frames = [[]]
        for node in nodes:
            self.execute_statement(node)
        if not self.builder.block.is_terminated:
            self.emit_defers(0)
        self.defer_frames = []

    def generate(self, ast_nodes):
        """يولّد IR البرنامج كله في self.module. ast_nodes: جمل برنامج من ملف واحد، أو modules.Program."""
        self.global_decl_names = global_declared_names(
            [module.nodes for module in ast_nodes.modules] if hasattr(ast_nodes, "modules") else ast_nodes)
        if self.debug_mem:
            # حرر بالافتراضي يفحص مالك الكتلة في وضع الكشف: حالات المخصصات تلزم قبل أول حرر (لا تطبع شيئاً
            # لبرنامج لا يستعمل المخصصات)
            self.allocators()
        try:
            if hasattr(ast_nodes, "modules"):
                self.execute_program(ast_nodes)
            else:
                self.execute_top_level(ast_nodes)
        finally:
            if self.shadow_path:
                self.shadow_write()     # يُكتب التقرير ولو أوقف خطأٌ التوليد (الاختلاف قد يكون سببه)

        if not self.builder.block.is_terminated:
            if self.debug_mem:
                self.emit_mem_report()
            if self.rc_report and MANAGED_KINDS:
                # (نموذج العدّ، حتى 0.6.0) العامّات تُحرَّر عند النهاية هنا ليكون «صفر باقٍ» شرطاً يُفحص، ثم تقرير
                # القيم المُدارة. منذ 0.7.0 لا قيم مُدارة: لا تقرير ولا شيء من آلية العدّ يُولَّد
                for slot, vtype in self.global_slots.values():
                    self.emit_release_slot(self.builder, slot, vtype)
                self.emit_rc_report()
            if self._allocators is not None:
                # بعد إعادة العامّات (MEEM_RC_REPORT): ما تعيده معها (نسخ مفاتيح القاموس) لا يُعدّ باقياً
                self.target.flush_output(self, self.builder)
                self.builder.call(self._allocators.function("report"), [])
            self.builder.ret(I32(0))
        # أول ما تفعله دالة البرنامج، في خيطها: حارس المكدس
        self.alloca_builder.call(self.target.build_stack_guard(self), [])
        self.alloca_builder.branch(self.main_body_bb)

    def optimize_module(self, backing_mod, target_machine, level):
        """
        تحسينات LLVM على مستوى IR قبل توليد الكود (القياس في docs/performance.md):
          * دائماً (المستوى 0، التشغيل المباشر والبناء): تضمين النداءات المعلَّمة، ثم SROA (المتغيرات من الذاكرة
            إلى مسجِّلات) وتبسيط خفيف. يسرّع الكود المولَّد **ويقصّر** زمن الترجمة (مولّد الكود يستلم تعليمات أقل).
          * المستوى 2 (meem build، الافتراضي منذ 0.6.0): مسار O2 الكامل، وفيه تضمين الدوال. أسرع تنفيذاً وأطول ترجمةً.
            و meem build -O0 يعود إلى المستوى 0.
        برنامج ضخم جداً (يُولَّد كوده بالمستوى 0) لا يُحسَّن: زمن ترجمته هو الأولى.
        """
        if level >= 1:
            builder = binding.create_pass_builder(target_machine,
                                                  binding.create_pipeline_tuning_options(speed_level=level))
            builder.getModulePassManager().run(backing_mod, builder)
            return
        passes = binding.create_new_module_pass_manager()
        if self.needs_inliner:
            passes.add_always_inliner_pass()
        if level == 0:
            passes.add_sroa_pass()
            passes.add_instruction_combine_pass()
            passes.add_simplify_cfg_pass()
        tuning = binding.create_pipeline_tuning_options(speed_level=1)
        passes.run(backing_mod, binding.create_pass_builder(target_machine, tuning))

    def finish_module(self, emit_ir_path=None, triple=None, reloc="default", module_asm=None, optimize=0,
                      native_cpu=False):
        """
        يتحقق من IR المولَّد ويجهّزه للترجمة: يرجع (وحدة LLVM، آلة الهدف). triple: هدف غير هذا الجهاز
        (للبناء المتقاطع)؛ reloc: نموذج إعادة التموضع ("pic" لملف كائني يُربط في ملف تنفيذي).
        """
        if triple:
            self.module.triple = triple
        ir_text = str(self.module)
        if module_asm:
            # تجميع على مستوى الوحدة (نقطة البدء _start للربط بلا ملفات بدء من النظام)
            quoted = lambda line: line.replace("\\", "\\5C").replace('"', "\\22")
            lines = "".join(f'module asm "{quoted(line)}"\n' for line in module_asm.strip().splitlines())
            # بعد سطرَي الهدف: محلل LLVM يقرأ تعريفات الهدف في أول الوحدة فقط
            header_end = ir_text.index("\n", ir_text.index("target datalayout")) + 1
            ir_text = ir_text[:header_end] + lines + ir_text[header_end:]
        if emit_ir_path:
            with open(emit_ir_path, "w", encoding="utf-8") as f:
                f.write(ir_text)

        if triple:
            binding.initialize_all_targets()
            binding.initialize_all_asmprinters()
        else:
            binding.initialize_native_target()
            binding.initialize_native_asmprinter()
        if module_asm:
            binding.initialize_native_asmparser()

        target = binding.Target.from_triple(triple) if triple else binding.Target.from_default_triple()
        # زمن ترجمة LLVM يتزايد بأسرع من الخطي مع عدد الكتل في الدالة الواحدة (وكل عملية حسابية
        # مفحوصة تضيف كتلتين). البرنامج الضخم جداً يُترجم بالمستوى 0 (أسرع ترجمةً بمراتب، وأبطأ
        # تنفيذاً بنحو النصف)، فلا ينتظر صاحبه ثواني طويلة قبل أن يبدأ برنامجه.
        block_count = sum(len(fn.blocks) for fn in self.module.functions)
        opt_level = 0 if block_count > FAST_COMPILE_BLOCK_THRESHOLD else 2
        # -1: بلا تحسين IR (التضمين المعلَّم وحده)، للبرنامج الضخم
        ir_optimization = -1 if opt_level == 0 else optimize
        if native_cpu:
            # --cpu=native: تعليمات معالج هذا الجهاز (الملف قد لا يعمل على معالج أقدم)
            target_machine = target.create_target_machine(
                opt=opt_level, reloc=reloc, cpu=binding.get_host_cpu_name(),
                features=binding.get_host_cpu_features().flatten())
        else:
            target_machine = target.create_target_machine(opt=opt_level, reloc=reloc)
        try:
            backing_mod = binding.parse_assembly(ir_text)
            backing_mod.verify()
            self.optimize_module(backing_mod, target_machine, ir_optimization)
        except RuntimeError as e:
            first = str(e).strip().splitlines()
            summary = " | ".join(line.strip() for line in first[:3] if line.strip())
            raise CompilerError(
                f"فشل التحقق من كود LLVM الناتج: {summary}",
                kind=PHASE_INTERNAL,
                hint="هذه مشكلة داخلية في المجمّع. شغّل الأمر مع --emit-ir لحفظ الكود الوسيط وفحصه.",
            ) from e

        return backing_mod, target_machine

    def build_object(self, ast_nodes, object_path, decide, emit_ir_path=None, line_buffered=True, optimize=2,
                     native_cpu=False):
        """
        يترجم البرنامج إلى ملف كائني يُربط في ملف تنفيذي مستقل (meem build). decide(مكتبات C التي تطلبها
        تصريحات «خارجي» المستدعاة) يرجع قرار الربط (build.plan): هدف غير هذا الجهاز، وهل يحمل الملف الكائني
        نقطة البدء _start نفسها. يرجع (المكتبات، القرار).
        """
        self.generate(ast_nodes)
        libraries = []
        for (_c_name, library) in self.extern_uses:
            if library and library not in libraries:
                libraries.append(library)
        chosen = decide(libraries)
        self.target.emit_startup(self, self.main_func, line_buffered)
        self.check_extern_symbols()             # الرمز المفقود خطأ ترجمة بموضعه في المصدر، لا خطأ ربط
        backing_mod, target_machine = self.finish_module(
            emit_ir_path, triple=chosen.get("triple"), reloc="pic", module_asm=chosen.get("module_asm"),
            optimize=optimize, native_cpu=native_cpu)
        with open(object_path, "wb") as f:
            f.write(target_machine.emit_object(backing_mod))
        return libraries, chosen

    def compile_and_run(self, ast_nodes, emit_ir_path=None, line_buffered=True, program_args=()):
        """يولّد البرنامج ويترجمه في الذاكرة وينفّذه (التشغيل المباشر). program_args: ما تعطيه نظام.وسائط()."""
        self.generate(ast_nodes)
        self.check_extern_symbols()
        backing_mod, target_machine = self.finish_module(emit_ir_path)
        engine = binding.create_mcjit_compiler(backing_mod, target_machine)
        engine.finalize_object()
        engine.run_static_constructors()

        if line_buffered and not os.isatty(1):
            line_buffer_c_stdout()

        if self.uses_program_args():
            # ما يفعله main في الملف المبني: الوسائط نصوص C تبقى حية طوال التنفيذ
            encoded = [arg.encode("utf-8", "surrogateescape") for arg in program_args]
            argv = (ctypes.c_char_p * (len(encoded) + 1))(*encoded, None)
            ctypes.c_int32.from_address(engine.get_global_value_address("_meem_argc")).value = len(encoded)
            ctypes.c_void_p.from_address(engine.get_global_value_address("_meem_argv")).value = ctypes.addressof(argv)

        func_ptr = engine.get_function_address("main")
        cfunc = ctypes.CFUNCTYPE(ctypes.c_int32)(func_ptr)
        return run_with_big_stack(cfunc)