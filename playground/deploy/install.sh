#!/usr/bin/env bash
# my_compiler/playground/deploy/install.sh — تثبيت الملعب على خادم دبيان 12 أو أوبونتو 24.04 فارغ (docs/playground-deploy.md).
# يُشغَّل بالجذر من نسخة المستودع: sudo playground/deploy/install.sh play.meemlang.org
# لم يُجرَّب على خادم حقيقي (لا نشر بأمر المالك): اقرأه قبل تشغيله.
set -euo pipefail
DOMAIN="${1:?اسم النطاق، مثل play.meemlang.org}"
REPO="$(cd "$(dirname "$0")/../.." && pwd)"          # مجلد my_compiler
APP=/opt/meem-playground

# 1. الحزم: podman وأداة فضاء المستخدمين، وبايثون، وCaddy، والجدار الناري
apt-get update
apt-get install -y podman uidmap slirp4netns python3 caddy ufw

# 2. المستخدم المخصص، ومعرّفاته الفرعية، وجلسته الدائمة (podman بلا جذر يحتاجها)
id meempg >/dev/null 2>&1 || useradd --system --create-home --home-dir /home/meempg --shell /usr/sbin/nologin meempg
grep -q '^meempg:' /etc/subuid || usermod --add-subuids 200000-265535 --add-subgids 200000-265535 meempg
loginctl enable-linger meempg
UID_PG="$(id -u meempg)"

# 3. الشيفرة (المجمّع بايثون للحزمة، والخدمة)، ومجلد الملفات المؤقتة لكل تشغيل
mkdir -p "$APP" /var/lib/meem-playground/runs
rsync -a --delete --exclude build --exclude dist --exclude .git "$REPO/" "$APP/my_compiler/"
chown -R root:root "$APP"; chown -R meempg:meempg /var/lib/meem-playground

# 4. الحزمة والصورة: تُبنيان على جهاز البناء (scripts/build-bundle-container.sh ثم playground/image/build-image.sh)،
#    وتُنقل الصورة ملفاً:  podman save localhost/meem-playground:latest | gzip > meem-playground.tar.gz
#    وهنا:  sudo -u meempg podman load < meem-playground.tar.gz
sudo -u meempg XDG_RUNTIME_DIR="/run/user/$UID_PG" podman image exists localhost/meem-playground:latest \
    || { echo "حمّل الصورة أولاً (الخطوة 4 أعلاه)"; exit 1; }

# 5. الخدمة
sed "s/@UID@/$UID_PG/g" "$REPO/playground/deploy/meem-playground.service" > /etc/systemd/system/meem-playground.service
install -D -m 644 "$REPO/playground/deploy/journald-meem.conf" /etc/systemd/journald.conf.d/meem-playground.conf
systemctl restart systemd-journald
systemctl daemon-reload
systemctl enable --now meem-playground

# 6. الوسيط العكسي (TLS آلي) والجدار الناري
sed "s/play.meemlang.org/$DOMAIN/" "$REPO/playground/deploy/Caddyfile" > /etc/caddy/Caddyfile
mkdir -p /var/log/caddy && chown caddy:caddy /var/log/caddy
systemctl reload caddy
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

curl -fsS http://127.0.0.1:8080/health && echo "الملعب يعمل"
