/* docs/experiments/windows/shim.c
 * التجربة (ب): ما يطلبه الملف الكائني الذي تولّده ميم اليوم (PosixTarget) ولا تعطيه mingw-w64: أقل بديل يكفي للربط.
 * ليس تنفيذاً لـ WindowsTarget: حارس المكدس معطَّل هنا (sigaction تفشل)، فالعودية بلا توقف تسقط بلا رسالة.
 */
#include <errno.h>
#include <stdarg.h>
#include <stdio.h>

/* stdout في ويندوز ماكرو (__acrt_iob_func(1))، لا رمز؛ والملف الكائني يقرأ الرمز العام @stdout */
FILE *meem_stdout_symbol __asm__("stdout");
__attribute__((constructor)) static void meem_init_stdout(void) { meem_stdout_symbol = stdout; }

/* رسائل أخطاء التشغيل: dprintf(2, ...) لا توجد في مكتبة C لويندوز */
int dprintf(int fd, const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    int n = vfprintf(fd == 2 ? stderr : stdout, fmt, ap);
    va_end(ap);
    if (fd == 2) fflush(stderr);
    return n;
}

/* errno: لينكس __errno_location، وويندوز _errno */
int *__errno_location(void) { return &errno; }

/* حارس المكدس (إشارات POSIX): لا يوجد؛ يفشل فيبقى البرنامج بلا حارس */
int sigaction(int sig, const void *act, void *old) { (void)sig; (void)act; (void)old; errno = ENOSYS; return -1; }
int sigaltstack(const void *ss, void *old) { (void)ss; (void)old; errno = ENOSYS; return -1; }
int pthread_getattr_np(unsigned long long thread, void *attr) { (void)thread; (void)attr; return ENOSYS; }
