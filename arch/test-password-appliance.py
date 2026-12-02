"""Root-only acceptance test for a fresh, expendable Arch password appliance."""

import json
import os
from pathlib import Path
import pty
import pwd
import re
import secrets
import select
import signal
import subprocess
import sys
import time

USER = "nudanos-renewal"
STATE = Path("/root/nudanos-renewal-fixture")
BOOT = Path("/proc/sys/kernel/random/boot_id")
STORE = "/usr/lib/nudanos/local-password/password-store.py"


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def terminal(args, exchanges, *, stop_after_match=False):
    pid, fd = pty.fork()
    if pid == 0:
        os.execvpe(args[0], args, dict(os.environ, LC_ALL="C", TERM="dumb"))
    stage = 0
    try:
        pending = b""
        for pattern, reply in exchanges:
            deadline = time.monotonic() + 60
            while not (match := re.search(pattern, pending, flags=re.I)):
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
                    raise RuntimeError(f"Timeout at conversation step {stage + 1}")
                try:
                    part = os.read(fd, 4096)
                except OSError:
                    part = b""
                if not part:
                    raise RuntimeError(f"Conversation ended at step {stage + 1}")
                pending = (pending + part)[-32768:]
            pending = pending[match.end():]
            if reply is not None:
                os.write(fd, reply.encode() + b"\n")
            stage += 1
        if stop_after_match:
            return
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            done, status = os.waitpid(pid, os.WNOHANG)
            if done:
                pid = 0
                if os.waitstatus_to_exitcode(status):
                    raise RuntimeError("Terminal program reported failure")
                return
            time.sleep(0.1)
        raise RuntimeError("Terminal program did not finish")
    finally:
        os.close(fd)
        if pid:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            os.waitpid(pid, 0)


def console(password):
    # The command is split so it cannot match its own terminal echo.
    command = 'printf "NUDANOS-%s=%s\\n" ACCOUNT "$(id -un)"; exit'
    terminal(["/usr/bin/login", USER], [(b"password:", password),
             (rb"\$\s*$", command), (b"NUDANOS-ACCOUNT=" + USER.encode(), None)])


def prepare():
    for file in (STATE, Path("/config/config.boot"), Path("/etc/vyatta/yang.conf"),
                 Path("/etc/systemd/system/configd.service.d/90-local-password.conf")):
        if os.path.lexists(file):
            raise RuntimeError("Fixture requires a fresh disposable guest")
    try:
        pwd.getpwnam(USER)
    except KeyError:
        pass
    else:
        raise RuntimeError("Fixture username already exists")
    marks = Path("/etc/nudanos/password-users")
    if list(marks.iterdir()):
        raise RuntimeError("Existing account enrollment")
    STATE.mkdir(mode=0o700)
    old, new = (secrets.token_urlsafe(27) for _ in range(2))
    (STATE / "credentials").write_text(json.dumps([old, new]))
    run("useradd", "-m", "-s", "/bin/bash", USER)
    run("chpasswd", input=f"{USER}:{old}\n", text=True)
    console(old)
    run("systemctl", "stop", "configd.socket", "configd-password.socket", "configd.service")
    (marks / USER).write_text(f"{pwd.getpwnam(USER).pw_uid}\n")
    run(STORE, "init")
    root = Path("/usr/share/nudanos/local-password/store")
    Path("/etc/vyatta/yang.conf").symlink_to(root / "yang.conf")
    drop = Path("/etc/systemd/system/configd.service.d")
    drop.mkdir(exist_ok=True)
    (drop / "90-local-password.conf").symlink_to(root / "password-store.conf")
    run("systemctl", "daemon-reload")
    run("systemctl", "start", "configd.service", "provisiond.service")
    run("nudanos-password-policy", "enable")
    print("Fixture enrolled and ordinary login verified.")


def main(action):
    os.umask(0o077)
    if os.geteuid() or os.environ.get("NUDANOS_DISPOSABLE_ARCH") != "yes":
        raise RuntimeError("Use only as root on the disposable Arch acceptance guest")
    if action == "prepare":
        prepare()
        return
    old, new = json.loads((STATE / "credentials").read_text())
    if action == "renew":
        terminal(["runuser", "-u", USER, "--", "/usr/bin/passwd"],
                 [(rb"(current|old)[^:\r\n]*password[^:\r\n]*:", old),
                  (rb"new[^:\r\n]*password[^:\r\n]*:", new),
                  (rb"(retype|repeat)[^:\r\n]*password[^:\r\n]*:", new)])
        console(new)
        run(STORE, "restore")
        (STATE / "boot-id").write_text(BOOT.read_text())
        print("Ordinary passwd, console login and saved store verification passed.")
    elif action == "postboot":
        if (STATE / "boot-id").read_text() == BOOT.read_text():
            raise RuntimeError("Cold boot is required")
        deadline = time.monotonic() + 60
        while subprocess.run(["systemctl", "is-active", "--quiet",
                             "systemd-user-sessions.service"]).returncode:
            if time.monotonic() >= deadline:
                raise RuntimeError("Arch did not open user login sessions")
            time.sleep(0.5)
        run("systemctl", "is-active", "--quiet", "configd.service")
        run(STORE, "restore")
        terminal(["/usr/bin/login", USER], [(b"password:", old), (b"Login incorrect", None)],
                 stop_after_match=True)
        console(new)
        print("Disk-only boot rejected the previous password and accepted the renewed password.")
    else:
        raise RuntimeError("Unknown acceptance phase")


if __name__ == "__main__":
    main(*sys.argv[1:])
