#!/usr/bin/python -I
"""Initialize or restore an explicitly enrolled Arch password-only datastore."""

import os
from pathlib import Path
import re
import stat
import sys
import tempfile

sys.path.insert(0, "/opt/vyatta/sbin")
sys.path.insert(0, "/usr/lib/nudanos/local-password")
from password_hook import local_account, shadow_change
from vyatta_password_persistence import parse_saved_config, _HASH

STARTUP = Path("/config/config.boot")
RUNNING = Path("/run/vyatta/configd/running.config")
ENROLLED = Path("/etc/nudanos/password-users")
LIMIT = 8 * 1024 * 1024


def require(ok):
    if not ok:
        raise ValueError("Unrecognized or inconsistent password store")


def trusted_directory(path):
    for directory in (path, *path.parents):
        info = directory.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022)


def read_store(path):
    trusted_directory(path.parent)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and info.st_nlink == 1
                and stat.S_IMODE(info.st_mode) in (0o600, 0o400, 0o640, 0o440))
        data = stream.read(LIMIT + 1)
        require(len(data) <= LIMIT)
        return data


def children(nodes, tag):
    require(len(nodes) == 1)
    node = nodes[0]
    require(node.name == tag and node.argument is None and not node.disabled and node.children)
    return node.children


def accounts(data):
    users = children(children(parse_saved_config(data), b"system"), b"login")
    result = {}
    for user in users:
        require(user.name == b"user" and user.argument and not user.disabled and user.children)
        name = user.argument.value.decode("ascii")
        require(re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", name) and name not in result)
        leaves = children(user.children, b"authentication")
        require(len(leaves) == 1)
        leaf = leaves[0]
        require(leaf.name == b"encrypted-password" and not leaf.disabled
                and leaf.children is None and leaf.argument)
        value = leaf.argument.value.decode("ascii")
        require(_HASH.fullmatch(value))
        result[name] = value
    require(result)
    return result


def publish_new(path, data):
    trusted_directory(path.parent)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = stream.name
    try:
        with open(temp, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        # An existing configuration or a concurrent initialization wins.
        os.link(temp, path)
    finally:
        os.unlink(temp)
    fd = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def run(action):
    require(os.geteuid() == 0)
    trusted_directory(ENROLLED)
    names = sorted(p.name for p in ENROLLED.iterdir())
    require(names)
    for name in names:
        local_account(name)
    if action == "init":
        shadow = {}
        for row in Path("/etc/shadow").read_text().splitlines():
            name, value, *_ = row.split(":")
            if name in names:
                require(name not in shadow and _HASH.fullmatch(value))
                shadow[name] = value
        require(set(shadow) == set(names))
        body = ["system {", " login {"]
        for name in names:
            body.extend([f"  user {name} {{", "   authentication {",
                         f'    encrypted-password "{shadow[name]}"', "   }", "  }"])
        body.extend([" }", "}", '/* === vyatta-config-version: "" === */', ""])
        data = "\n".join(body).encode("ascii")
        require(accounts(data) == shadow)
        for name, value in shadow.items():
            shadow_change(name, value)
        STARTUP.parent.mkdir(mode=0o700, exist_ok=True)
        publish_new(STARTUP, data)
    elif action == "restore":
        require(os.path.samefile("/etc/vyatta/yang.conf",
                                 "/usr/share/nudanos/local-password/store/yang.conf"))
        data = read_store(STARTUP)
        saved = accounts(data)
        require(set(saved) == set(names))
        for name, value in saved.items():
            shadow_change(name, value)
        try:
            current = read_store(RUNNING)
        except FileNotFoundError:
            publish_new(RUNNING, data)
        else:
            require(accounts(current) == saved)
    else:
        raise ValueError("Unknown password store operation")


if __name__ == "__main__":
    try:
        run(*sys.argv[1:])
    except Exception:
        sys.exit("Password store refused the operation. Check local enrollment, startup configuration and account state.")
