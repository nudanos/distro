#!/usr/bin/python -I
"""Configd hooks for the opt-in local password model on Arch."""

import ctypes
from contextlib import contextmanager
import fcntl
import hmac
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import unquote

from crypt_r import METHOD_SHA512, crypt, mksalt
from vyatta import configd


def require(condition):
    if not condition:
        raise ValueError("Local password provider rejected this operation")


@contextmanager
def enrollment(name, serialize=False):
    require(isinstance(name, str) and re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]*", name))
    directory = Path("/etc/nudanos/password-users")
    for path in (directory.parent.parent, directory.parent, directory):
        info = path.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == info.st_gid == 0
                and not info.st_mode & 0o022)
    fd = os.open(directory / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as marker:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600
                and info.st_uid == info.st_gid == 0 and info.st_nlink == 1)
        entry = pwd.getpwnam(name)
        require(entry.pw_name == name and 1000 <= entry.pw_uid < 60000)
        require(marker.read(32) == f"{entry.pw_uid}\n".encode())
        if serialize:
            fcntl.flock(fd, fcntl.LOCK_EX)
            require(os.path.samestat(info, (directory / name).lstat()))
        entries = [line.split(":") for line in Path("/etc/passwd").read_text().splitlines()]
        matches = [row for row in entries if row[0] == name or int(row[2]) == entry.pw_uid]
        require(len(matches) == 1 and matches[0][0] == name and matches[0][1] == "x"
                and int(matches[0][2]) == entry.pw_uid)
        yield


def local_account(name):
    with enrollment(name):
        pass


def allowed_tree(tree):
    system = tree["system"]
    require("requirements" not in system.get("password", {}))
    login = system["login"]
    require(set(login) <= {"user", "session-timeout"} and login.get("session-timeout", 0) == 0)
    users = {}
    for row in login["user"]:
        require(set(row) <= {"tagnode", "level", "authentication"}
                and set(row["authentication"]) == {"encrypted-password"})
        name = row["tagnode"]
        require(name not in users)
        users[name] = row["authentication"]
    return users


def changed_password(old, new):
    old_users, new_users = allowed_tree(old), allowed_tree(new)
    require(old_users.keys() == new_users.keys())
    change = None
    for name, item in new_users.items():
        before = old_users[name]["encrypted-password"]
        after = item["encrypted-password"]
        if before != after:
            require(change is None and isinstance(before, str) and before.startswith("$"))
            require(isinstance(after, str) and re.fullmatch(
                r"\$6\$rounds=100000\$[./A-Za-z0-9]{1,16}\$[./A-Za-z0-9]{86}", after))
            change = (name, before, after)
            item["encrypted-password"] = before
    require(old == new)
    return change


def shadow_change(name, before, after=None):
    # shadow-utils uses the libc password lock. Check the current hash and
    # publish its replacement under that same lock, preserving other accounts.
    libc = ctypes.CDLL(None)
    require(libc.lckpwdf() == 0)
    try:
        local_account(name)
        fd = os.open("/etc/shadow", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as shadow:
            info = os.fstat(fd)
            require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and info.st_nlink == 1
                    and stat.S_IMODE(info.st_mode) in (0, 0o400, 0o440, 0o600, 0o640))
            contents = shadow.readlines()
            prefix = name.encode() + b":"
            matches = [i for i, line in enumerate(contents) if line.startswith(prefix)]
            require(len(matches) == 1)
            index = matches[0]
            fields = contents[index].rstrip(b"\n").split(b":")
            require(len(fields) == 9 and fields[1].startswith(b"$")
                    and hmac.compare_digest(fields[1], before.encode("ascii")))
            today = int(time.time()) // 86400
            last = int(fields[2] or -1)
            minimum, maximum, inactive, expiry = (int(fields[i] or -1) for i in (3, 4, 6, 7))
            require(expiry < 0 or today < expiry)
            require(last <= 0 or maximum < 0 or inactive < 0 or today < last + maximum + inactive)
            if after is None:
                return
            require(last <= 0 or minimum <= 0 or today >= last + minimum)
            fields[1], fields[2] = after.encode("ascii"), str(today).encode()
            contents[index] = b":".join(fields) + b"\n"
            with tempfile.NamedTemporaryFile(dir="/etc", prefix=".nudanos-shadow-",
                                             delete=False) as output:
                temp = output.name
                try:
                    output.writelines(contents)
                    output.flush()
                    os.fchown(output.fileno(), info.st_uid, info.st_gid)
                    os.fchmod(output.fileno(), stat.S_IMODE(info.st_mode))
                    attributes = set(os.listxattr(fd))
                    for key in set(os.listxattr(output.fileno())) - attributes:
                        os.removexattr(output.fileno(), key)
                    for key in attributes:
                        os.setxattr(output.fileno(), key, os.getxattr(fd, key))
                    os.fsync(output.fileno())
                    latest = os.lstat("/etc/shadow")
                    require(os.path.samestat(info, latest) and info.st_ctime_ns == latest.st_ctime_ns)
                    os.replace(temp, "/etc/shadow")
                    parent = os.open("/etc", os.O_RDONLY | os.O_DIRECTORY)
                    try:
                        os.fsync(parent)
                    finally:
                        os.close(parent)
                finally:
                    if os.path.exists(temp):
                        os.unlink(temp)
    finally:
        libc.ulckpwdf()


def hook(action):
    require(os.geteuid() == 0)
    client = configd.Client()
    if action in ("verify-password", "change-password"):
        name = json.loads(os.environ["VCI_RPC_METADATA"])["User"]
        path = ["system", "login", "user", name, "authentication", "encrypted-password"]
        request = sys.stdin.buffer.read(65537)
        require(len(request) <= 65536)
        values = json.loads(request)
        require(isinstance(values, dict))
        with enrollment(name, serialize=True):
            current = client.tree_get_dict(path, client.RUNNING)["encrypted-password"]
            shadow_change(name, current)
            subprocess.run(["/opt/vyatta/sbin/vyatta-password-rpc", action], input=request, check=True)
            if action == "change-password":
                current = client.tree_get_dict(path, client.RUNNING)["encrypted-password"]
                require(hmac.compare_digest(crypt(values["new-password"], current), current))
                shadow_change(name, current)
        return

    require(os.environ.get("VYATTA_CONFIG_SID"))
    if action == "substitute":
        parts = [unquote(p, errors="strict") for p in os.environ["CONFIGD_PATH"].split("/")]
        require(len(parts) == 8 and parts[:4] == ["", "system", "login", "user"]
                and parts[5:7] == ["authentication", "plaintext-password"])
        name, password = parts[4], parts[7]
        local_account(name)
        require(0 < len(password.encode()) <= 511 and not any(c in password for c in "\0\r\n"))
        require(not client.node_exists(client.CANDIDATE, ["system", "password", "requirements"]))
        new = crypt(password, mksalt(METHOD_SHA512, rounds=100000))
        require(new and new.startswith("$6$rounds=100000$"))
        client.set(["system", "login", "user", name, "authentication", "encrypted-password", new])
        return

    require(action in ("validate", "apply"))
    change = changed_password(client.tree_get_dict([], client.RUNNING),
                              client.tree_get_dict([], client.CANDIDATE))
    if change:
        name, before, after = change
        shadow_change(name, before, after if action == "apply" else None)


if __name__ == "__main__":
    try:
        hook(sys.argv[1])
    except Exception:
        # Configd or Python exception strings can include path components.
        sys.exit("Local password operation failed; check enrollment, account state and supported policy.")
