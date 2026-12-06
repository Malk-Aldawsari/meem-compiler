# العبارات

**القاعدة.** عبارة في كل سطر. الكتلة تبدأ بعد `:` بمسافة بادئة. **النطاق نطاق دالة**: `if` و`while` و`for` لا تنشئ
نطاقاً ([../../semantics.md](../../semantics.md)).

| العبارة | الصيغة |
|---|---|
| إسناد | `x = value`، وبنوع `x i64 = value`، ومركّب `+=` `-=` `*=` `/=` `%=` |
| ثابت | `const limit = 10` (لا يُسند إليه بعد) |
| شرط | `if ...:` ثم `elif ...:` ثم `else:` |
| حلقة شرطية | `while ...:` |
| حلقة على عناصر | `for z in range(from, to)` أو قائمة أو مصفوفة أو نص (رموزه) أو قاموس (مفاتيحه) أو شريحة |
| الخروج والتخطي | `stop`، `skip` |
| مطابقة | `match value:` ثم `case a:` أو `case a or b:` أو `case _:` |
| تأجيل | `closure sentence`: تُنفَّذ عند الخروج من الكتلة، بعكس الترتيب |
| متغير عام في دالة | `global x` قبل الإسناد إليه |

```ميم
total = 0
for z in range(1, 6):
    if z == 3:
        skip
    total += z
match total:
    case 0:
        print("صفر")
    case 12 or 13:
        print("مج = ", total)
    case _:
        print("غير ذلك")
for key in {"ب": 2, "ا": 1}:
    print(key)
func count() void:
    closure print("ثانياً")
    print("أولاً")
count()
```

```الناتج
مج = 12
ب
ا
أولاً
ثانياً
```


**القيود المعروفة.** `range(end)` و`range(start, end)` و`range(start, end, step)` لا تشمل النهاية، وهي
لـ`for` وحدها. لا `for` بفهرس وعنصر معاً.

**أخطاء محتملة.**

```ميم
if true
    print(1)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error E0019] line 1:8 - the line ended abruptly: expected ':'
   1 | if true
     |        ^
  hint: did you forget the ':' at the end of the condition line?
```

