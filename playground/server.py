# my_compiler/playground/server.py
"""
خدمة الملعب: منفذ HTTP صغير بمكتبة بايثون القياسية وحدها، ينفّذ عقد الواجهة (docs/playground-api.md في مستودع الموقع)
ويشغّل كل طلب في صندوق (sandbox.py). التصميم ونموذج التهديد في docs/playground.md، والنشر في docs/playground-deploy.md.

    POST /run      {"code": "<نص البرنامج>"}  ← 200 {stdout, stderr, exit_code, duration_ms, truncated, status, reason?}
    GET  /health   ← 200 {ok, running, waiting, image}
    OPTIONS /run   ← 204 لأصل مسموح (CORS)

كل خطأ رده JSON موحَّد: {"error": "<رمز ثابت>", "message": "<نص عربي>"} برمز HTTP يناسبه (400 413 403 404 405 429 503).
لا تُخزَّن الشيفرة ولا المخرج؛ والسجلّ (stderr، سطر JSON لكل طلب) فيه: الحالة، والمدة، وعدد البايتات، ورمز الخروج،
وتجزئة مقتطعة للشيفرة، وعنوان IP مجزّأً بملح عشوائي يُدوَّر كل 24 ساعة (فلا يُربط عنوان بعنوان بين يومين).

الضبط بمتغيرات البيئة:
  MEEM_PG_BIND              عنوان الاستماع (الافتراضي 127.0.0.1: خلف وسيط عكسي)
  MEEM_PG_PORT              المنفذ (8080)
  MEEM_PG_ORIGINS           الأصول المسموحة لـ CORS، بفواصل (https://meemlang.org,http://localhost:4321)
  MEEM_PG_TRUSTED_PROXIES   عناوين الوسطاء الموثوقين بفواصل (فارغ: لا ثقة بأي ترويسة، والعنوان عنوان الاتصال)
  MEEM_PG_CLIENT_HEADER     ترويسة عنوان العميل من الوسيط الموثوق (X-Real-IP)
  MEEM_PG_CONCURRENCY       صناديق تعمل معاً (2)
  MEEM_PG_QUEUE             طلبات تنتظر بعدها (8)؛ ما زاد 503
  MEEM_PG_RATE_BURST        طلبات متتالية مسموحة لكل عنوان (5)
  MEEM_PG_RATE_PER_MINUTE   تجدّدها في الدقيقة (20: تشغيل كل 3 ثوانٍ، المدة الدنيا في الصفحة)؛ ما زاد 429
  MEEM_PG_MAX_BODY          أقصى جسم بالبايت (98304: يتسع لشيفرة 64 ك.ب، حد المصدر في العقد، بتشفير JSON)
وضبط الصندوق نفسه (MEEM_PG_ENGINE وMEEM_PG_RUNTIME وMEEM_PG_IMAGE) في sandbox.py.

التشغيل:  python3 -m my_compiler.playground.server
"""

import hashlib
import hmac
import json
import os
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import sandbox


def _env_list(name, default):
    return [x.strip() for x in os.environ.get(name, default).split(",") if x.strip()]


class Settings:
    def __init__(self):
        self.bind = os.environ.get("MEEM_PG_BIND", "127.0.0.1")
        self.port = int(os.environ.get("MEEM_PG_PORT", "8080"))
        self.origins = set(_env_list("MEEM_PG_ORIGINS", "https://meemlang.org,http://localhost:4321"))
        self.trusted_proxies = set(_env_list("MEEM_PG_TRUSTED_PROXIES", ""))
        self.client_header = os.environ.get("MEEM_PG_CLIENT_HEADER", "X-Real-IP")
        self.concurrency = int(os.environ.get("MEEM_PG_CONCURRENCY", "2"))
        self.queue = int(os.environ.get("MEEM_PG_QUEUE", "8"))
        self.burst = float(os.environ.get("MEEM_PG_RATE_BURST", "5"))
        self.per_minute = float(os.environ.get("MEEM_PG_RATE_PER_MINUTE", "20"))
        self.max_body = int(os.environ.get("MEEM_PG_MAX_BODY", str(96 * 1024)))


class RateLimiter:
    """دلو رموز لكل عنوان (مجزّأ): burst ثم per_minute في الدقيقة. الدلاء الممتلئة تُنسى فلا ينمو الجدول بلا حد."""

    def __init__(self, burst, per_minute):
        self.burst, self.rate = burst, per_minute / 60.0
        self.buckets = {}
        self.lock = threading.Lock()

    def allow(self, key):
        """(مسموح؟، ثوانٍ حتى الرمز التالي)."""
        now = time.monotonic()
        with self.lock:
            tokens, last = self.buckets.get(key, (self.burst, now))
            tokens = min(self.burst, tokens + (now - last) * self.rate)
            if tokens >= 1:
                self.buckets[key] = (tokens - 1, now)
                ok, wait = True, 0
            else:
                self.buckets[key] = (tokens, now)
                ok, wait = False, int((1 - tokens) / self.rate) + 1
            if len(self.buckets) > 10000:
                cutoff = now - self.burst / self.rate
                self.buckets = {k: v for k, v in self.buckets.items() if v[1] > cutoff}
        return ok, wait


class Admission:
    """حد التزامن وطابور بحد أقصى: running ≤ concurrency، والمنتظر ≤ queue، وما زاد يُرفض فوراً (لا ينتظر بلا حد)."""

    def __init__(self, concurrency, queue):
        self.slots = threading.Semaphore(concurrency)
        self.capacity = concurrency + queue
        self.lock = threading.Lock()
        self.inside = 0
        self.running = 0

    def enter(self):
        with self.lock:
            if self.inside >= self.capacity:
                return False
            self.inside += 1
        return True

    def stats(self):
        with self.lock:
            return {"running": self.running, "waiting": self.inside - self.running}

    def run(self, fn):
        self.slots.acquire()
        with self.lock:
            self.running += 1
        try:
            return fn()
        finally:
            with self.lock:
                self.running -= 1
                self.inside -= 1
            self.slots.release()


class Salt:
    """ملح تجزئة العناوين في السجلّ: عشوائي، يُدوَّر كل 24 ساعة، ولا يُكتب في أي مكان."""

    def __init__(self):
        self.lock = threading.Lock()
        self._rotate()

    def _rotate(self):
        self.value, self.born = secrets.token_bytes(32), time.monotonic()

    def digest(self, text):
        with self.lock:
            if time.monotonic() - self.born > 86400:
                self._rotate()
            key = self.value
        return hmac.new(key, text.encode("utf-8"), hashlib.sha256).hexdigest()[:12]


ERRORS = {
    "bad_json": (400, "الطلب ليس JSON صالحاً: الصيغة {\"code\": \"...\"}"),
    "bad_encoding": (400, "الطلب ليس بترميز UTF-8"),
    "bad_field": (400, "الحقل code نص، ولا حقل غيره"),
    "too_large": (413, "الطلب أكبر من الحد"),
    "length_required": (411, "الطلب بلا Content-Length"),
    "forbidden_origin": (403, "هذا الأصل غير مسموح له باستعمال الملعب"),
    "not_found": (404, "لا شيء هنا: POST /run أو GET /health"),
    "method": (405, "الطريقة غير مدعومة هنا"),
    "rate_limited": (429, "طلبات كثيرة من عنوانك: انتظر قليلاً ثم أعد المحاولة"),
    "busy": (503, "الملعب مشغول الآن: أعد المحاولة بعد قليل"),
    "internal": (500, "خطأ في الخدمة"),
}


def make_handler(settings, limiter, admission, salt, log=sys.stderr):
    class Handler(BaseHTTPRequestHandler):
        server_version = "meem-playground"

        def version_string(self):
            return self.server_version
        protocol_version = "HTTP/1.1"
        timeout = 15                    # قارئ بطيء (slowloris) لا يمسك خيطاً أكثر من هذا

        # ------------------------------------------------------------ أدوات
        def log_message(self, fmt, *args):     # سجلّ http.server الافتراضي فيه المسار والعنوان صريحاً: يُسكت
            pass

        def client_address_key(self):
            peer = self.client_address[0]
            if peer in settings.trusted_proxies:
                forwarded = self.headers.get(settings.client_header, "")
                candidate = forwarded.split(",")[0].strip()
                if candidate:
                    return candidate
            return peer

        def cors_origin(self):
            """(مسموح؟، الأصل لترويسة CORS أو None). طلب بلا Origin (ليس من متصفح) مسموح بلا ترويسة CORS."""
            origin = self.headers.get("Origin")
            if origin is None:
                return True, None
            return origin in settings.origins, (origin if origin in settings.origins else None)

        def send_json(self, status, body, origin=None, extra=None):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def fail(self, code, origin=None, extra=None):
            status, message = ERRORS[code]
            self.send_json(status, {"error": code, "message": message}, origin, extra)
            return status

        def record(self, **fields):
            entry = {"t": round(time.time(), 3), "ip": salt.digest(self.client_address_key())}
            entry.update(fields)
            print(json.dumps(entry, ensure_ascii=False), file=log, flush=True)

        # ------------------------------------------------------------ النقاط
        def do_OPTIONS(self):
            allowed, origin = self.cors_origin()
            if self.path != "/run":
                self.fail("not_found")
                return
            if not allowed or origin is None:
                self.fail("forbidden_origin")
                return
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "POST")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Max-Age", "600")
            self.send_header("Vary", "Origin")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            if self.path != "/health":
                self.fail("not_found")
                return
            _, origin = self.cors_origin()
            self.send_json(200, dict({"ok": True, "image": sandbox.config()["image"]}, **admission.stats()), origin)

        def do_POST(self):
            started = time.monotonic()
            if self.path != "/run":
                self.fail("not_found")
                return
            allowed, origin = self.cors_origin()
            if not allowed:
                self.record(status=self.fail("forbidden_origin"))
                return
            length = self.headers.get("Content-Length")
            if self.headers.get("Transfer-Encoding") or length is None or not (length.isascii() and length.isdigit()):
                self.close_connection = True
                self.record(status=self.fail("length_required", origin))
                return
            length = int(length)
            if length > settings.max_body:
                self.close_connection = True        # لا يُقرأ الجسم الكبير
                self.record(status=self.fail("too_large", origin), bytes=length)
                return
            ok, wait = limiter.allow(self.client_address_key())
            if not ok:
                self.record(status=self.fail("rate_limited", origin, {"Retry-After": str(wait)}))
                self.rfile.read(length)
                return
            raw = self.rfile.read(length)
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                self.record(status=self.fail("bad_encoding", origin), bytes=length)
                return
            try:
                body = json.loads(text)
            except ValueError:
                self.record(status=self.fail("bad_json", origin), bytes=length)
                return
            if not isinstance(body, dict) or set(body) != {"code"} or not isinstance(body["code"], str):
                self.record(status=self.fail("bad_field", origin), bytes=length)
                return
            code = body["code"]
            if not admission.enter():
                self.record(status=self.fail("busy", origin, {"Retry-After": "5"}), bytes=length)
                return
            try:
                result = admission.run(lambda: sandbox.run(code))
            except Exception as e:      # الصندوق نفسه فشل: لا يُكشف السبب للزائر
                self.record(status=self.fail("internal", origin), error=type(e).__name__)
                return
            self.send_json(200, result.as_dict(), origin)
            self.record(status=200, result=result.status, exit=result.exit_code, bytes=len(code.encode("utf-8")),
                        ms=int((time.monotonic() - started) * 1000), run_ms=result.duration_ms,
                        code=hashlib.sha256(code.encode("utf-8")).hexdigest()[:12])

    return Handler


class Server(ThreadingHTTPServer):
    request_queue_size = 128            # اتصالات تنتظر القبول (الافتراضي 5 يرفض الدفعة قبل أن يردّ الطابور بـ 503)


def make_server(settings=None, log=sys.stderr):
    settings = settings or Settings()
    handler = make_handler(settings, RateLimiter(settings.burst, settings.per_minute),
                           Admission(settings.concurrency, settings.queue), Salt(), log)
    server = Server((settings.bind, settings.port), handler)
    server.daemon_threads = True
    return server


def main():
    server = make_server()
    print(json.dumps({"listening": f"{server.server_address[0]}:{server.server_address[1]}",
                      "image": sandbox.config()["image"]}), file=sys.stderr, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
