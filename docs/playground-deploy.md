# نشر الملعب — على الورق

**الحالة: خطوات وملفات جاهزة، لم تُنفَّذ على خادم حقيقي** (لا نشر بأمر المالك). كل ما هنا جُرّب على جهاز المطوّر (لينكس،
podman 5.4 بلا جذر، crun، cgroups v2) عدا ما وُسم «لم يُجرَّب». التصميم ونموذج التهديد في [playground.md](playground.md)،
وعقد الواجهة في `docs/playground-api.md` في مستودع الموقع.

## 1. الأجزاء

| الجزء | الملف | ما يفعله |
|---|---|---|
| الخدمة | `playground/server.py` | منفذ HTTP بمكتبة بايثون القياسية: `POST /run`، `GET /health`، CORS، حد المعدل والتزامن والطابور، سجلّ بلا شيفرة |
| الصندوق | `playground/sandbox.py` | حاوية جديدة لكل تشغيل بكل الحدود، والمشغّل قابل للضبط |
| الصورة | `playground/image/build-image.sh` | `FROM scratch`: الحزمة ومكتباتها وحدها، بلا قشرة |
| seccomp | `playground/image/seccomp.json` (يولّده `make-seccomp.py`) | الافتراضي بلا شبكة ولا ptrace ولا فضاءات أسماء ولا bpf ولا io_uring |
| الخدمة في النظام | `playground/deploy/meem-playground.service` | systemd، مستخدم `meempg`، podman بلا جذر |
| الوسيط العكسي | `playground/deploy/Caddyfile` (أو `nginx.conf`) | TLS آلي، وحد الجسم، وعنوان الزائر في `X-Real-IP` |
| السجلّ | `playground/deploy/journald-meem.conf` | 14 يوماً، 500 م.ب |
| التثبيت | `playground/deploy/install.sh` | الخطوات 2–7 أدناه آلياً (لم يُجرَّب) |
| الاختبارات | `playground/test_abuse.py`، `playground/test_contract.py`، `playground/measure.py` | الإساءة، والعقد، والقياس |

## 2. الخادم

دبيان 12 أو أوبونتو 24.04 (يكفي أي لينكس فيه cgroups v2 وpodman ≥ 4). المواصفات الدنيا في القسم 10.

## 3. بناء الحزمة والصورة (على جهاز البناء، لا على الخادم)

```
scripts/build-bundle-container.sh build/release          # حزمة على glibc 2.35 (أوبونتو 22.04)
playground/image/build-image.sh build/release/meem-linux-x86_64
podman save localhost/meem-playground:latest | gzip > meem-playground.tar.gz
```

الصورة `FROM scratch` تحمل مكتبات C من الجهاز الذي بُنيت عليه الحزمة، فلا تعتمد على توزيعة الخادم. حجمها نحو 200 م.ب
(LLVM وحده 171 م.ب منها). لا قشرة فيها ولا مدير حزم: لا شيء يُعدَّل داخلها، ونظام ملفاتها للقراءة فقط وقت التشغيل.

### الصورة الحالية

| | |
|---|---|
| الوسم | `localhost/meem-playground:0.7.0-e799c3b` (و`latest`) |
| المعرّف | `f8998b0808707286ac1e34d86149e1abdc4d23b60a4e3e02eea0f6837138a31e` |
| الحزمة | `meem 0.7.0+e799c3b` من `scripts/build-bundle-container.sh` (أوبونتو 22.04، glibc 2.35)، نظيفة |
| البوابة | `scripts/gate.sh` على `e799c3b` (2026-10-18): المجموعة 697، والقبول كله، والبذور 500×4 على الجهاز وفي Debian 12 وUbuntu 22.04 |
| الحجم | 200.1 م.ب |
| بعدها | `test_abuse` و`test_contract` بالصورة نفسها: 20 اختباراً خضراء |

`e799c3b` رأس `0.7.0-dev`؛ دمجه في `master` تقديم بلا إيداع دمج (`master` سلفه)، فالصورة من الإيداع الذي يصير الإصدار المدموج
نفسه. لم يُدمج بعد (ينتظر أمر المالك)، ولم تُحفظ الصورة ملفاً للنقل (`podman save`، القسم 3).

## 4. التثبيت

```
sudo playground/deploy/install.sh play.meemlang.org
```

ما يفعله، بالترتيب (اقرأه قبل تشغيله):

1. `apt-get install podman uidmap slirp4netns python3 caddy ufw`.
2. مستخدم نظام `meempg` بلا قشرة دخول، ومعرّفات فرعية (`/etc/subuid`)، و`loginctl enable-linger meempg` (podman بلا جذر
   يحتاج جلسة دائمة لـ `XDG_RUNTIME_DIR`).
3. الشيفرة في `/opt/meem-playground/my_compiler` (ملك الجذر، للقراءة)، ومجلد التشغيل `/var/lib/meem-playground/runs`
   (ملك `meempg`).
4. تحميل الصورة: `sudo -u meempg podman load < meem-playground.tar.gz`.
5. وحدة systemd (بمعرّف `meempg` بدل `@UID@`)، وإعداد journald، و`systemctl enable --now meem-playground`.
6. Caddy بالنطاق: شهادة Let's Encrypt آلية عند أول طلب (يلزم أن يشير سجل DNS إلى الخادم، وأن يكون 80 و443 مفتوحين).
7. الجدار الناري: `ufw` يمنع الوارد كله إلا SSH و80 و443. الخدمة تستمع على `127.0.0.1:8080` وحده، والصناديق بلا شبكة.

## 5. الضبط

متغيرات البيئة في وحدة systemd (`playground/server.py` و`sandbox.py`):

| المتغير | القيمة في الوحدة | المعنى |
|---|---|---|
| `MEEM_PG_ORIGINS` | `https://meemlang.org` | الأصول المسموحة (أضف `http://localhost:4321` على خادم تطوير فقط) |
| `MEEM_PG_TRUSTED_PROXIES` | `127.0.0.1` | من يُصدَّق في `X-Real-IP` (Caddy على الجهاز نفسه). فارغ: العنوان عنوان الاتصال |
| `MEEM_PG_CONCURRENCY` / `MEEM_PG_QUEUE` | 4 / 16 | صناديق تعمل معاً، وطلبات تنتظر؛ ما زاد 503 |
| `MEEM_PG_RATE_BURST` / `MEEM_PG_RATE_PER_MINUTE` | 5 / 20 (الافتراضي، قرار المالك) | لكل عنوان؛ ما زاد 429 مع `Retry-After`. الطلب بلا `Origin` (غير متصفح) مسموح وعليه الحد نفسه (قرار المالك) |
| `MEEM_PG_IMAGE` | `localhost/meem-playground:latest` | الصورة |
| `MEEM_PG_RUNTIME` | فارغ | `runsc` لـ gVisor (القسم 9) |

## 6. التحديث

```
podman load < meem-playground-<الإصدار>.tar.gz          # بوسمها وبـ latest
sudo systemctl restart meem-playground                    # ليس لازماً: كل تشغيل يبدأ صورة latest من جديد
podman image prune -f                                     # القديمة
```

التشغيلات الجارية تكمل بالصورة القديمة. للتراجع: `podman tag localhost/meem-playground:<السابق> localhost/meem-playground:latest`.
وتحديث شيفرة الخدمة: نسخ `my_compiler/` جديد ثم إعادة التشغيل (الطلبات الجارية تنقطع: ثوانٍ).

## 7. المراقبة والسجلّ

- `GET /health` (من الوسيط أو من مراقب خارجي كل دقيقة): `{"ok": true, "running": ..., "waiting": ...}`. `waiting` قريب من
  `MEEM_PG_QUEUE` طويلاً يعني أن الخادم صغير على الطلب.
- السجلّ `journalctl -u meem-playground`: سطر JSON لكل طلب (الحالة، المدة، البايتات، رمز الخروج، تجزئة الشيفرة 12 حرفاً،
  عنوان مجزّأ بملح يُدوَّر يومياً). لا شيفرة ولا مخرج. ما يُراقب: نسبة 5xx، وعدد `timeout`، و429 من عنوان مجزّأ واحد.
- بقايا: `podman ps -a --filter name=meem-pg-` يجب أن يكون فارغاً خارج التشغيل؛ مهمة systemd يومية تكفي للتنبيه.

## 8. النسخ الاحتياطي

لا بيانات للمستخدمين (لا شيفرة تُحفظ). يُحفظ: وحدة systemd وCaddyfile وملف journald (أو إعادة توليدها من المستودع)،
وأرشيف الصورة المنشورة (`meem-playground-<الإصدار>.tar.gz`) للتراجع. شهادات Caddy تُعاد آلياً.

## 9. gVisor (runsc)

**لم يُجرَّب:** `runsc` غير مثبت على جهاز المطوّر، وتثبيته يحتاج الشبكة (ممنوعة في هذه المهمة). ما يلزم على الخادم:

1. التثبيت من مستودع gVisor الرسمي (`apt install runsc` بعد إضافة مستودعه) أو ملف `runsc` الثنائي في `/usr/local/bin`.
2. تعريفه لـ podman: في `~meempg/.config/containers/containers.conf`:
   ```
   [engine.runtimes]
   runsc = ["/usr/local/bin/runsc"]
   ```
3. `MEEM_PG_RUNTIME=runsc` في الوحدة. لا تغيير في الشيفرة: `sandbox.py` يمرّر `--runtime=runsc`.

**ما يتغير:** نواة gVisor في المستخدم بين البرنامج ونواة لينكس (Sentry)، فثغرة في نواة لينكس لا يبلغها الصندوق مباشرة.
الكلفة المعروفة عنه (من وثائقه، لم تُقس هنا): بدء أبطأ بعشرات إلى مئات المللي ثانية، ونداءات نظام أبطأ، وذاكرة أكثر لكل
صندوق. **تحفّظات يجب اختبارها قبل الاعتماد:** podman بلا جذر مع runsc يتطلب وضعه بلا جذر (`--rootless`) وقد يتجاهل
cgroups (`--ignore-cgroups`)، أي أن حدود الذاكرة والعمليات قد لا تُفرض من cgroups بل من gVisor نفسه. الأسلم على الخادم:
docker أو podman بالجذر مع runsc (`MEEM_PG_ENGINE=docker`)، ثم إعادة `playground/test_abuse.py` كاملاً به قبل الفتح.

## 10. القياس والمواصفات

القياس على جهاز المطوّر والمواصفات الدنيا لخمسة طلبات متزامنة في [playground.md](playground.md)، قسم «القياس»:
**4 معالجات، و4 غ.ب ذاكرة، و20 غ.ب قرصاً** حداً أدنى (6–8 معالجات و8 غ.ب مريحاً)، مع `MEEM_PG_CONCURRENCY=4`
و`MEEM_PG_QUEUE=16`. يُعاد القياس على الخادم نفسه بعد التثبيت (`python3 -m my_compiler.playground.measure`): الأرقام هنا من
جهاز مكتب يعمل عليه غيره.

## 11. قائمة التحقق قبل الفتح للعموم

- [ ] الصورة من إصدار مدموج في `master` (لا من فرع تطوير)، وهويتها في `/health` وفي سجلّ النشر.
- [ ] `python3 -m unittest my_compiler.playground.test_abuse` (و`MEEM_PG_LONG=1`) أخضر **على الخادم نفسه** بمشغّله النهائي.
- [ ] `python3 -m unittest my_compiler.playground.test_contract` أخضر ضد العنوان العام (عبر Caddy).
- [ ] `MEEM_PG_ORIGINS` فيه `https://meemlang.org` وحده؛ و`MEEM_PG_TRUSTED_PROXIES` عنوان الوسيط وحده.
- [ ] `ufw status`: الوارد 22 و80 و443 وحدها؛ `ss -ltn` لا يُظهر 8080 إلا على 127.0.0.1.
- [ ] الخدمة بمستخدم `meempg` (لا جذر)، و`podman info` يقول rootless وcgroups v2.
- [ ] **gVisor مفعّل ومختبَر (القسم 9): شرط قبل الإعلان العام** (قرار المالك). التجربة الخاصة (عناوين معروفة، أو
      `MEEM_PG_ORIGINS` لأصل تجريبي) تجوز بدونه.
- [ ] مراقب خارجي على `/health`، وتنبيه على 5xx والطابور.
- [ ] السجلّ بلا شيفرة (عيّنة من `journalctl`)، والاحتفاظ 14 يوماً.
- [ ] الصفحة: `PUBLIC_PLAYGROUND_API=https://play.meemlang.org/run`، والمحرر لا يُعلَم إلا بأمر المالك.
