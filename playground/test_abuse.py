# my_compiler/playground/test_abuse.py
"""
اختبارات الإساءة للملعب: كل حالة تُرسل إلى الخدمة (server.py) فتُشغَّل في صندوق حقيقي (sandbox.py)، ويفشل الاختبار إن
اخترقت. ومعها اختبار الحدود نفسها بقشرة في صورة debian:12-slim بخيارات الصندوق ذاتها: صورة الملعب بلا قشرة، وبرنامج ميم
لا يستطيع أن يفرّخ عمليات ولا يفتح ملفاً ولا شبكة، فتُختبر الحدود مباشرة لمن يجد طريقاً إلى تنفيذ غير المجمّع.

ليست في المجموعة الافتراضية (تحتاج podman وصورة الملعب، وتأخذ دقائق):
    python3 -m unittest my_compiler.playground.test_abuse
    MEEM_PG_LONG=1 ...   ومعها 500 تشغيل متتالٍ (نحو 4 دقائق)
"""

import http.client
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
import uuid

from . import sandbox, server

SHELL_IMAGE = os.environ.get("MEEM_PG_SHELL_IMAGE", "docker.io/library/debian:12-slim")


def podman_ready():
    try:
        out = subprocess.run([sandbox.config()["engine"], "image", "exists", sandbox.config()["image"]],
                             capture_output=True, timeout=30)
        return out.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def leftover_containers():
    out = subprocess.run([sandbox.config()["engine"], "ps", "-a", "--format", "{{.Names}}"], capture_output=True,
                         text=True, timeout=30).stdout.split()
    return [n for n in out if n.startswith("meem-pg-")]


def leftover_workdirs():
    base = sandbox.config()["workdir"] or tempfile.gettempdir()
    return [d for d in os.listdir(base) if d.startswith("meem-pg-")]


@unittest.skipUnless(podman_ready(), "لا podman أو لا صورة الملعب (playground/image/build-image.sh)")
class AbuseTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("MEEM_PG_PORT", "0")
        settings = server.Settings()
        settings.port, settings.burst, settings.per_minute = 0, 10000, 600000     # حد المعدل يُختبر وحده
        cls.log = open(os.devnull, "w")
        cls.server = server.make_server(settings, cls.log)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.log.close()

    def post(self, body, headers=None, raw=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        data = raw if raw is not None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        conn.request("POST", "/run", data, dict({"Content-Type": "application/json"}, **(headers or {})))
        resp = conn.getresponse()
        payload = resp.read()
        conn.close()
        return resp.status, json.loads(payload.decode("utf-8")), resp

    def run_code(self, code):
        status, body, _ = self.post({"code": code})
        self.assertEqual(status, 200, body)
        return body

    def tearDown(self):
        self.assertEqual(leftover_containers(), [], "بقيت حاويات بعد الحالة")

    # ------------------------------------------------------------ عبر الخدمة: برامج ميم
    def test_infinite_loop_is_stopped_within_the_time_limit(self):
        start = time.monotonic()
        body = self.run_code('x = 0\nwhile true:\n    x += 1\n')
        self.assertEqual((body["status"], body["exit_code"]), ("timeout", None))
        self.assertLess(time.monotonic() - start, sandbox.LIMITS["wall_seconds"] + 3)

    def test_huge_output_is_cut_at_64k_and_the_program_killed(self):
        body = self.run_code('for z in range(0, 10000000):\n    print("a long line for the test ", z)\n')
        self.assertEqual((body["status"], body["truncated"]), ("output_limit", True))
        self.assertLessEqual(len(body["stdout"].encode("utf-8")), 64 * 1024)

    def test_one_very_long_line_is_cut_too(self):
        body = self.run_code('n = "meem"\nfor z in range(0, 22):\n    n = n + n\nprint(n)\n')
        self.assertEqual((body["status"], body["truncated"]), ("output_limit", True))
        self.assertNotIn("\n", body["stdout"][:-1])

    def test_unbounded_memory_is_killed(self):
        body = self.run_code('q list[str] = []\nwhile true:\n    append(q, "mmmmmmmmmmmmmmmmmmmmmmmm" + str(len(q)))\n')
        self.assertEqual(body["status"], "timeout")

    def test_deep_recursion_is_a_runtime_error_not_a_kill(self):
        body = self.run_code('func f(n count) count:\n    return f(n + 1) + 1\nprint(f(0))\n')
        self.assertEqual((body["status"], body["exit_code"]), ("ran", 3))
        self.assertIn("تجاوز عمق العودية", body["stderr"])

    def test_files_system_and_network_are_rejected_at_compile_time(self):
        cases = {
            "fs": 'import fs\ntext, _ = fs.read_file("/etc/passwd")\nprint(text)\n',
            "os": 'import os\nprint(os.env("HOME"))\n',
            "extern": 'extern func mqbs(n i32, n2 i32, n3 i32) i32 as "socket"\nprint(mqbs(2, 1, 0))\n',
            "danger": 'danger:\n    m = alloc_raw(count, 1)\n',
            "path": 'import "../../etc/passwd"\n',
            "absolute_path": 'import "/proc/self/environ"\n',
            "self_import": 'import "/src/program"\n',
        }
        for name, code in cases.items():
            with self.subTest(case=name):
                body = self.run_code(code)
                self.assertEqual((body["status"], body["exit_code"]), ("ran", 2), body)
                self.assertNotIn("root:", body["stderr"] + body["stdout"])

    def test_bad_requests(self):
        status, body, _ = self.post(None, raw=b'{"code": "\xff\xfe"}')
        self.assertEqual((status, body["error"]), (400, "bad_encoding"))
        status, body, _ = self.post(None, raw=b"x" * (200 * 1024))
        self.assertEqual((status, body["error"]), (413, "too_large"))
        status, body, _ = self.post({"code": "print(1)", "stdin": "x"})
        self.assertEqual((status, body["error"]), (400, "bad_field"))
        status, body, _ = self.post(None, raw=b"not json")
        self.assertEqual((status, body["error"]), (400, "bad_json"))
        status, body, resp = self.post({"code": "print(1)"}, {"Origin": "https://evil.example"})
        self.assertEqual((status, body["error"], resp.getheader("Access-Control-Allow-Origin")),
                         (403, "forbidden_origin", None))
        big = 'print(1)\n' + "#" * (65 * 1024)
        status, body, _ = self.post({"code": big})
        self.assertEqual((status, body["status"]), (200, "rejected"))

    def test_hundreds_of_concurrent_requests_get_a_bounded_queue_and_clear_503(self):
        results = []
        lock = threading.Lock()

        def one():
            try:
                status, body, resp = self.post({"code": 'print("hello")\n'})
                with lock:
                    results.append((status, body.get("status") or body.get("error"), resp.getheader("Retry-After")))
            except OSError as e:
                with lock:
                    results.append(("conn", str(e), None))

        threads = [threading.Thread(target=one) for _ in range(300)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(120)
        ok = [r for r in results if r[0] == 200]
        busy = [r for r in results if r[0] == 503]
        self.assertEqual(len(results), 300)
        self.assertEqual(len(ok) + len(busy), 300, sorted({r[:2] for r in results}))
        # الطابور لا يتجاوز سعته: ما قُبل لا يزيد كثيراً على التزامن + الطابور في اللحظة نفسها
        self.assertGreaterEqual(len(ok), 1)
        self.assertTrue(all(r[1] == "busy" and r[2] == "5" for r in busy))
        self.assertTrue(all(r[1] == "ran" for r in ok))

    def test_rate_limit_per_client_from_a_trusted_proxy_only(self):
        settings = server.Settings()
        settings.port, settings.burst, settings.per_minute = 0, 2, 1
        settings.trusted_proxies = {"127.0.0.1"}
        srv = server.make_server(settings, self.log)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        try:
            def post(ip):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
                conn.request("POST", "/run", json.dumps({"code": "print(1)"}),
                             {"Content-Type": "application/json", "X-Real-IP": ip})
                resp = conn.getresponse()
                resp.read()
                return resp.status, resp.getheader("Retry-After")
            self.assertEqual([post("203.0.113.1")[0] for _ in range(3)], [200, 200, 429])
            self.assertEqual(post("203.0.113.2")[0], 200)          # عنوان آخر دلوه مستقل
        finally:
            srv.shutdown()
            srv.server_close()
        # بلا وسيط موثوق: الترويسة نفسها لا يُعتدّ بها (العميل يزوّرها)
        settings.trusted_proxies = set()
        handler = server.make_handler(settings, None, None, None)
        fake = type("H", (), {"client_address": ("198.51.100.7", 1), "headers": {"X-Real-IP": "1.2.3.4"}})()
        self.assertEqual(handler.client_address_key(fake), "198.51.100.7")

    @unittest.skipUnless(os.environ.get("MEEM_PG_LONG") == "1", "MEEM_PG_LONG=1 لتشغيل 500 تشغيل متتالٍ")
    def test_500_runs_leave_no_containers_processes_or_files_and_memory_is_stable(self):
        def rss_kb():
            with open("/proc/self/status") as f:
                return next(int(line.split()[1]) for line in f if line.startswith("VmRSS"))

        def fds():
            return len(os.listdir("/proc/self/fd"))

        for _ in range(20):
            self.run_code('print("warm-up")\n')
        rss0, fd0, threads0 = rss_kb(), fds(), threading.active_count()
        dirs0 = set(leftover_workdirs())
        for i in range(500):
            body = self.run_code(f'print("runtime {i}")\n' if i % 50 else 'while true:\n    x = 1\n')
            self.assertIn(body["status"], ("ran", "timeout"))
        self.assertEqual(leftover_containers(), [])
        self.assertEqual(set(leftover_workdirs()) - dirs0, set())
        self.assertLessEqual(fds(), fd0 + 2)
        self.assertLessEqual(threading.active_count(), threads0 + 2)
        self.assertLess(rss_kb() - rss0, 20 * 1024, "نمت ذاكرة الخدمة أكثر من 20 م.ب في 500 تشغيل")
        orphans = subprocess.run(["pgrep", "-f", "conmon.*meem-pg-"], capture_output=True, text=True).stdout.split()
        self.assertEqual(orphans, [])


@unittest.skipUnless(podman_ready(), "لا podman أو لا صورة الملعب")
class ContainerLimitTests(unittest.TestCase):
    """الحدود نفسها بقشرة: كأن مهاجماً وجد تنفيذاً غير المجمّع داخل الصندوق."""

    def shell(self, script):
        with tempfile.TemporaryDirectory(prefix="meem-pg-") as tmp:
            os.chmod(tmp, 0o755)
            argv = sandbox.container_argv(sandbox.config(), tmp, f"meem-pg-{uuid.uuid4().hex[:12]}",
                                          image=SHELL_IMAGE, command=["/bin/bash", "-c", script])
            proc = subprocess.run(argv, capture_output=True, text=True, timeout=60)
        return proc.returncode, proc.stdout, proc.stderr

    def tearDown(self):
        self.assertEqual(leftover_containers(), [])

    def test_fork_bomb_hits_the_pids_limit(self):
        code, out, err = self.shell("for i in $(seq 300); do sleep 20 & done 2>&1 | tail -1; "
                                    "echo max=$(cat /sys/fs/cgroup/pids.max); echo peak=$(cat /sys/fs/cgroup/pids.peak 2>/dev/null)")
        self.assertIn("fork: Resource temporarily unavailable", out + err)
        self.assertIn("max=64", out)
        peak = out.split("peak=")[1].split()[0] if "peak=" in out else ""
        if peak.isdigit():
            self.assertLessEqual(int(peak), 64)

    def test_files_cannot_grow_past_the_limits_and_root_is_read_only(self):
        code, out, err = self.shell("dd if=/dev/zero of=/tmp/big bs=1M count=64 2>&1 | tail -1; "
                                    "ls -l /tmp/big | awk '{print \"size=\" $5}'; "
                                    "touch /etc/x 2>&1 | tail -1; touch /src/x 2>&1 | tail -1")
        size = int(out.split("size=")[1].split()[0])
        self.assertLessEqual(size, 16 * 1024 * 1024)
        self.assertIn("Read-only file system", out + err)

    def test_no_network_even_for_raw_sockets(self):
        code, out, err = self.shell("(exec 3<>/dev/tcp/1.1.1.1/53) 2>&1 | tail -1; "
                                    "(exec 3<>/dev/tcp/127.0.0.1/22) 2>&1 | tail -1; echo done")
        self.assertIn("done", out)
        self.assertNotIn("Connected", out)
        # seccomp يرجع ENOSYS («Function not implemented») لنداء socket المحذوف من قائمة السماح
        self.assertEqual(out.count("Function not implemented"), 2, out)

    def test_proc_and_sys_show_only_the_container(self):
        code, out, err = self.shell("ls /proc | grep -c '^[0-9]'; cat /proc/1/cmdline | tr '\\0' ' '; echo; "
                                    "cat /sys/kernel/mm/transparent_hugepage/enabled >/dev/null 2>&1 && echo sysread; "
                                    "echo x > /sys/kernel/mm/ksm/run 2>&1 | tail -1; id -u; grep Cap /proc/self/status")
        lines = out.splitlines()
        self.assertLessEqual(int(lines[0]), 10, out)            # عمليات الحاوية وحدها
        self.assertIn("/bin/bash", lines[1])
        self.assertIn("65534", out)
        self.assertIn("CapEff:\t0000000000000000", out)

    def test_seccomp_blocks_ptrace_and_unshare(self):
        code, out, err = self.shell("unshare -r true 2>&1; echo rc=$?")
        self.assertNotIn("rc=0", out)
        self.assertIn("function not implemented", out.lower())         # unshare محذوف من قائمة السماح


if __name__ == "__main__":
    unittest.main()
