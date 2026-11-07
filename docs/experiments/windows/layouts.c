/* docs/experiments/windows/layouts.c: مواضع الحقول التي تثبّتها المكتبة القياسية لميم على لينكس، في mingw-w64 */
#include <dirent.h>
#include <stddef.h>
#include <time.h>
#include <sys/stat.h>
const int dirent_d_name = offsetof(struct dirent, d_name);
const int size_tm = sizeof(struct tm);
const int size_timespec = sizeof(struct timespec);
const int size_long = sizeof(long);
const int size_wchar = sizeof(wchar_t);
const int size_wint = sizeof(wint_t);
const int size_long_double = sizeof(long double);
