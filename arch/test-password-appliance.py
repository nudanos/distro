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
CURRENT = rb"(current|old)[^:\r\n]*password[^:\r\n]*:"
NEW = rb"new[^:\r\n]*password[^:\r\n]*:"
RETYPE = rb"(retype|repeat)[^:\r\n]*password[^:\r\n]*:"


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


def shell_identity():
    # The command is split so it cannot match its own terminal echo.
    command = 'printf "NUDANOS-%s=%s\\n" ACCOUNT "$(id -un)"; exit'
    return [(rb"\$\s*$", command), (b"NUDANOS-ACCOUNT=" + USER.encode(), None)]


def console(password):
    terminal(["/usr/bin/login", USER], [(b"password:", password), *shell_identity()])


def reject_console(password):
    terminal(["/usr/bin/login", USER], [(b"password:", password), (b"Login incorrect", None)],
             stop_after_match=True)


def change_prompts(previous, replacement):
    return [(CURRENT, previous), (NEW, replacement), (RETYPE, replacement)]


def expired():
    for line in Path("/etc/shadow").read_text().splitlines():
        name, _, last_change, *_ = line.split(":")
        if name == USER:
            return last_change == "0"
    raise RuntimeError("Fixture account has no local shadow record")


def ssh_identity(args):
    proc = run(*args, "id -un", capture_output=True, text=True, timeout=20)
    if proc.stdout.strip() != USER:
        raise RuntimeError("SSH did not open the enrolled account")


def prepare_fixture_key():
    settings = run("sshd", "-T", "-C", f"user={USER},host=localhost,addr=127.0.0.1",
                   capture_output=True, text=True).stdout.lower().splitlines()
    if not {"usepam yes", "pubkeyauthentication yes", "passwordauthentication no",
            "kbdinteractiveauthentication no"} <= set(settings):
        raise RuntimeError("Expected the reference key-only SSH settings")
    key = STATE / "expiry-key"
    run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key), stdin=subprocess.DEVNULL)
    # Create the fixture's authorized_keys under its own UID; refuse to overwrite existing keys.
    install_key = """
import os, sys
from pathlib import Path
os.umask(0o077)
directory = Path.home() / ".ssh"
directory.mkdir(exist_ok=True)
with (directory / "authorized_keys").open("xb") as output:
    output.write(sys.stdin.buffer.read())
"""
    run("runuser", "-u", USER, "--", "python", "-c", install_key,
        input=key.with_suffix(".pub").read_bytes())
    hosts = STATE / "expiry-known-hosts"
    hostkey = Path("/etc/ssh/ssh_host_ed25519_key.pub").read_text().split()
    hosts.write_text(f"127.0.0.1 {hostkey[0]} {hostkey[1]}\n")


def ssh_command():
    return ["ssh", "-F", "/dev/null", "-i", str(STATE / "expiry-key"), "-o", "BatchMode=yes",
            "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", f"UserKnownHostsFile={STATE / 'expiry-known-hosts'}", "-o", "HostKeyAlgorithms=ssh-ed25519",
            "-o", "PreferredAuthentications=publickey", "-tt", f"{USER}@127.0.0.1"]


def expiry_test(action, previous):
    stamp = STATE / "expiry-console-boot"
    next_console = STATE / "expiry-console-password"
    if action == "expiry-console":
        with next_console.open("x") as stream:
            replacement = secrets.token_urlsafe(27)
            stream.write(replacement)
        console(previous)
        run("chage", "-d", "0", USER)
        if not expired():
            raise RuntimeError("Test account must require renewal")
        terminal(["/usr/bin/login", USER], [(b"password:", previous),
                 *change_prompts(previous, replacement), *shell_identity()])
        if expired():
            raise RuntimeError("Console renewal left the account expired")
        run(STORE, "restore")
        stamp.write_text(BOOT.read_text())
        print("Expired console login renewed before shell access and saved the change.")
        return
    if stamp.read_text() == BOOT.read_text():
        raise RuntimeError("Power off and boot the test disk before this phase")
    current = next_console.read_text()
    run(STORE, "restore")
    ssh_boot = STATE / "expiry-ssh-boot"
    if action == "expiry-ssh-postboot":
        if ssh_boot.read_text() == BOOT.read_text():
            raise RuntimeError("Cold boot is required after SSH renewal")
        ssh_identity(ssh_command())
        reject_console(current)
        console((STATE / "expiry-ssh-password").read_text())
        print("SSH key login and the renewed password survived disk-only boot; the old password failed.")
        return
    reject_console(previous)
    console(current)
    if action == "expiry-postboot":
        print("Cold boot rejected the previous password and accepted the console renewal.")
        return
    prepare_fixture_key()
    args = ssh_command()
    ssh_identity(args)
    run("chage", "-d", "0", USER)
    # Disconnect after verification and before submitting a replacement.
    terminal(args, [(CURRENT, current), (NEW, None)], stop_after_match=True)
    if not expired():
        raise RuntimeError("Interrupted SSH renewal cleared the expiry")
    run(STORE, "restore")
    replacement = secrets.token_urlsafe(27)
    with (STATE / "expiry-ssh-password").open("x") as stream:
        stream.write(replacement)
    terminal(args, change_prompts(current, replacement))
    if expired():
        raise RuntimeError("SSH renewal left the account expired")
    run(STORE, "restore")
    ssh_identity(args)
    reject_console(current)
    console(replacement)
    ssh_boot.write_text(BOOT.read_text())
    print("Key-based SSH renewal recovered from disconnect. Key login and the new password work.")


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
    if action in ("expiry-console", "expiry-postboot", "expiry-ssh", "expiry-ssh-postboot"):
        expiry_test(action, new)
        return
    if action == "renew":
        terminal(["runuser", "-u", USER, "--", "/usr/bin/passwd"],
                 change_prompts(old, new))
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
        reject_console(old)
        console(new)
        print("Disk-only boot rejected the previous password and accepted the renewed password.")
    else:
        raise RuntimeError("Unknown acceptance phase")


if __name__ == "__main__":
    main(*sys.argv[1:])
