# الوحدة `math`

**مولَّدة** من تعليقات الشرح في `stdlib/math.meem` (`meem --list-module math --json`). تُستورد بـ`import math`
وتُستدعى دوالها `math.دالة(...)`. الشرح الأطول وأمثلته في [../../stdlib.md](../../stdlib.md).

## `sqrt`

**التوقيع:** `sqrt(x f64)` ← `f64`

The square root. A negative number: runtime error.

```ميم
استورد math
print(math.sqrt(16.0))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد math
print(math.sqrt(2))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `pow`

**التوقيع:** `pow(base f64, exponent f64)` ← `f64`

The base raised to the power.

```ميم
استورد math
print(math.pow(2, 10))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد math
print(math.pow(9, 0.5))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `abs`

**التوقيع:** `abs(x f64)` ← `f64`

The absolute value of a fraction.

```ميم
استورد math
print(math.abs(-2.5))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `abs_int`

**التوقيع:** `abs_int(n i64)` ← `i64`

The absolute value of an integer. The smallest integer: runtime error (it has no positive twin).

```ميم
استورد math
print(math.abs_int(-7))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `floor`

**التوقيع:** `floor(x f64)` ← `i64`

The largest integer that does not exceed x. Outside the integer range: runtime error.

```ميم
استورد math
print(math.floor(2.7))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد math
print(math.floor(-2.1))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `ceil`

**التوقيع:** `ceil(x f64)` ← `i64`

The smallest integer not less than x. Outside the integer range: runtime error.

```ميم
استورد math
print(math.ceil(2.1))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد math
print(math.ceil(-2.7))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `round`

**التوقيع:** `round(x f64)` ← `i64`

The nearest integer; a half goes away from zero. Outside the integer range: runtime error.

```ميم
استورد math
print(math.round(2.5))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد math
print(math.round(-2.5))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد math
print(math.round(2.4))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `trunc`

**التوقيع:** `trunc(x f64)` ← `i64`

The integer part of the fraction, dropping what is after the point (towards zero): it was
`عدد(x)` before 0.12.0. Outside the i64 range, or not a number: runtime error.

```ميم
استورد math
print(math.trunc(3.9))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد math
print(math.trunc(-3.9))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `round_to`

**التوقيع:** `round_to(x f64, places i64)` ← `f64`

Rounds to a number of decimal places (0 to 15). Anything else: runtime error.

```ميم
استورد math
print(math.round_to(3.14159, 2))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد math
print(math.round_to(2.5, 0))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `min`

**التوقيع:** `min(a f64, b f64)` ← `f64`

The smaller of two fractions.

```ميم
استورد math
print(math.min(2.5, 1.5))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `max`

**التوقيع:** `max(a f64, b f64)` ← `f64`

The larger of two fractions.

```ميم
استورد math
print(math.max(2.5, 1.5))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `min_int`

**التوقيع:** `min_int(a i64, b i64)` ← `i64`

The smaller of two integers.

```ميم
استورد math
print(math.min_int(3, -4))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `max_int`

**التوقيع:** `max_int(a i64, b i64)` ← `i64`

The larger of two integers.

```ميم
استورد math
print(math.max_int(3, -4))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `sin`

**التوقيع:** `sin(angle f64)` ← `f64`

The sine of the angle (in radians).

```ميم
استورد math
print(math.sin(0))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `cos`

**التوقيع:** `cos(angle f64)` ← `f64`

The cosine of the angle (in radians).

```ميم
استورد math
print(math.cos(0))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `tan`

**التوقيع:** `tan(angle f64)` ← `f64`

The tangent of the angle (in radians).

```ميم
استورد math
print(math.tan(0))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `asin`

**التوقيع:** `asin(x f64)` ← `f64`

The angle whose sine is x (in radians). x outside [-1, 1]: runtime error.

```ميم
استورد math
print(math.asin(1))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `acos`

**التوقيع:** `acos(x f64)` ← `f64`

The angle whose cosine is x (in radians). x outside [-1, 1]: runtime error.

```ميم
استورد math
print(math.acos(1))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `atan`

**التوقيع:** `atan(x f64)` ← `f64`

The angle whose tangent is x (in radians).

```ميم
استورد math
print(math.atan(0))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `atan2`

**التوقيع:** `atan2(y f64, x f64)` ← `f64`

The angle of the point (x, y) from the horizontal axis (in radians, between -pi and pi). The
order is y then x.

```ميم
استورد math
print(math.atan2(1, 1))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `to_radians`

**التوقيع:** `to_radians(degrees f64)` ← `f64`

Turns degrees into radians.

```ميم
استورد math
print(math.to_radians(180))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `to_degrees`

**التوقيع:** `to_degrees(radians f64)` ← `f64`

Turns radians into degrees.

```ميم
استورد math
print(math.to_degrees(pi))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `log`

**التوقيع:** `log(x f64)` ← `f64`

The natural logarithm. A non-positive number: runtime error.

```ميم
استورد math
print(math.log(1))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `log10`

**التوقيع:** `log10(x f64)` ← `f64`

The logarithm to base 10. A non-positive number: runtime error.

```ميم
استورد math
print(math.log10(100))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `log2`

**التوقيع:** `log2(x f64)` ← `f64`

The logarithm to base 2. A non-positive number: runtime error.

```ميم
استورد math
print(math.log2(8))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `exp`

**التوقيع:** `exp(x f64)` ← `f64`

Euler's number raised to x.

```ميم
استورد math
print(math.exp(0))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `gcd`

**التوقيع:** `gcd(a i64, b i64)` ← `i64`

The greatest common divisor of two integers (the sign is dropped; zero with n gives n).

```ميم
استورد math
print(math.gcd(-12, 18))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد math
print(math.gcd(0, 5))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `lcm`

**التوقيع:** `lcm(a i64, b i64)` ← `i64`

The least common multiple of two integers (zero if either is zero).

```ميم
استورد math
print(math.lcm(4, 6))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `is_nan`

**التوقيع:** `is_nan(x f64)` ← `bool`

Is the value "not a number" (the result of an undefined operation such as 0.0 / 0.0)?

```ميم
استورد math
print(math.is_nan(1.5))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `is_inf`

**التوقيع:** `is_inf(x f64)` ← `bool`

Is the value infinite (positive or negative)?

```ميم
استورد math
print(math.is_inf(1.5))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد math
print(math.is_inf(1.0 / 0.0))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `format_float`

**التوقيع:** `format_float(x f64, places i64, a allocator)` ← `str`

The fraction as text with a fixed number of places after the point (0 to 100), rounded to the
nearest value; places outside that range: runtime error.
The rounding is of the value actually stored (binary), and on an exact tie to the even digit:
format_float(0.125, 2) gives 0.12, and format_float(2.675, 2) gives 2.67 because 2.675 is stored
slightly below it. The result fills the places with zeros: format_float(2, 3) gives 2.000.
The text comes from the allocator `a` if passed, otherwise from the default.

المخصص الأخير اختياري: إن تُرك فالافتراضي.

```ميم
استورد math
print(math.format_float(3.14159, 2))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد math
print(math.format_float(2, 3))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد math
print(math.format_float(-1234.5678, 1))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد math
print(math.format_float(0.125, 2))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد math
print(math.format_float(2.5, 0))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `format_int`

**التوقيع:** `format_int(n i64, width i64, zeros bool, a allocator)` ← `str`

The integer as text in a width of at least `width` characters (0 to 100): padded on the left with
spaces, or with zeros after the sign when `zeros` is true. A number longer than the width is left
as it is; a width outside the range is a runtime error (since 0.8.0).
The text comes from the allocator `a` if passed, otherwise from the default.

المخصص الأخير اختياري: إن تُرك فالافتراضي.

```ميم
استورد math
print(math.format_int(42, 5, true))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد math
print(math.format_int(-7, 4, true))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد math
print(math.format_int(123456, 3, true))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد math
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
import math
for z in [7, 42, 1234]:
    print("[", math.format_int(z, 4, false), "] ", math.format_int(z, 4, true))
```

```الناتج
[   7] 0007
[  42] 0042
[1234] 1234
```

## `pi` (const)

النوع: `f64`. The ratio of a circle's circumference to its diameter. example: pi  ←  3.141592653589793

```ميم
import math
print(math.format_float(math.pi, 5), " ", math.format_float(2 * math.pi * 3.0, 2))
```

```الناتج
3.14159 18.85
```

## `e` (const)

النوع: `f64`. The base of the natural logarithm (Euler's number). example: e  ←  2.718281828459045

```ميم
import math
print(math.format_float(math.e, 5), " ", math.format_float(math.log(math.e), 1))
```

```الناتج
2.71828 1.0
```
