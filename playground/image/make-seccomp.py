# my_compiler/playground/image/make-seccomp.py
"""
يولّد playground/image/seccomp.json: ملف seccomp الافتراضي لـ podman (قائمة سماح: ما لم يُسمح به يرجع EPERM) بعد أن
تُحذف منه نداءات لا يحتاجها برنامج ميم ولا المجمّع: الشبكة كلها (ولو أعيدت --network)، وتتبع العمليات وقراءة ذاكرتها،
وفضاءات الأسماء والتركيب، وbpf وأحداث الأداء والمفاتيح، وio_uring. ما يُحذف يرجع خطأً (لا يقتل) فيظهر للمجمّع فشلاً عادياً.

    python3 playground/image/make-seccomp.py [/usr/share/containers/seccomp.json]
"""
import json
import os
import sys

DENY = {
    # الشبكة
    "socket", "socketpair", "connect", "bind", "listen", "accept", "accept4", "sendto", "sendmsg", "sendmmsg",
    "recvfrom", "recvmsg", "recvmmsg", "getsockopt", "setsockopt", "getsockname", "getpeername", "shutdown",
    # تتبع العمليات الأخرى وذاكرتها
    "ptrace", "process_vm_readv", "process_vm_writev", "kcmp", "pidfd_getfd",
    # فضاءات الأسماء والتركيب وتغيير الجذر
    "unshare", "setns", "mount", "umount", "umount2", "pivot_root", "chroot", "open_tree", "move_mount", "fsopen",
    "fsconfig", "fsmount", "fspick", "mount_setattr",
    # النواة: bpf والأداء والمفاتيح والوحدات
    "bpf", "perf_event_open", "keyctl", "add_key", "request_key", "init_module", "finit_module", "delete_module",
    "kexec_load", "kexec_file_load", "open_by_handle_at", "name_to_handle_at", "userfaultfd",
    "io_uring_setup", "io_uring_enter", "io_uring_register", "personality", "acct", "quotactl", "swapon", "swapoff",
    "reboot", "syslog", "fanotify_init",
}

source = sys.argv[1] if len(sys.argv) > 1 else "/usr/share/containers/seccomp.json"
profile = json.load(open(source))
kept = []
for rule in profile["syscalls"]:
    if rule["action"] == "SCMP_ACT_ALLOW":
        rule = dict(rule, names=[n for n in rule["names"] if n not in DENY])
        if not rule["names"]:
            continue
    kept.append(rule)
profile["syscalls"] = kept
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seccomp.json")
with open(out, "w") as f:
    json.dump(profile, f, indent=1, sort_keys=False)
    f.write("\n")
allowed = sorted({n for r in kept if r["action"] == "SCMP_ACT_ALLOW" for n in r["names"]})
print(f"{out}: مسموح {len(allowed)} نداءً، ومحذوف {len(DENY)}")
