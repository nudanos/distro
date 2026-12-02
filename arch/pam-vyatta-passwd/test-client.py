"""Run as root in a disposable Arch container before starting configd."""

import json
import os
from pathlib import Path
import pwd
import socket
import struct
import subprocess
import sys
import tempfile


SOCKET = Path("/run/nudanos/password.sock")
PAM_AUTHTOK_ERR = 20
PAM_SERVICE_ERR = 3


def read_request(connection):
    # libvyatta-config streams a JSON object with no delimiter or half-close.
    data = bytearray()
    while len(data) < 8192:
        chunk = connection.recv(4096)
        if not chunk:
            break
        data.extend(chunk)
        try:
            return json.loads(data)
        except json.JSONDecodeError:
            continue
    raise ValueError("Expected one complete C client request")


def exercise(work, listener, account, operations, status, prompts, *,
             fail_rpc=None, options="", run_as_user=False, service="renew", after_verify=None,
             supply_user=True):
    config = work / service
    if options == "appliance":
        config.write_text("password [success=done ignore=ignore default=die] pam_vyatta_passwd.so appliance\n"
                          "password required pam_permit.so\n")
    else:
        config.write_text(f"password requisite pam_vyatta_passwd.so {options}\n")
    config.chmod(0o644)
    env = dict(os.environ, VYATTA_CONFIG_SOCKET="/dev/null", LC_ALL="C")
    identity = {}
    if run_as_user:
        identity = dict(user=account.pw_uid, group=account.pw_gid, extra_groups=[])
    process = subprocess.Popen(
        [work / "conversation", work, account.pw_name if supply_user else "", service],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, **identity,
    )
    try:
        for operation in operations:
            connection, _ = listener.accept()
            with connection:
                connection.settimeout(5)
                credentials = connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
                pid, uid, gid = struct.unpack("3i", credentials)
                assert (uid, gid) == (account.pw_uid, account.pw_gid)
                fields = Path(f"/proc/{pid}/status").read_text().splitlines()
                for key, expected in (("Uid:", uid), ("Gid:", gid)):
                    line = next(row for row in fields if row.startswith(key))
                    assert list(map(int, line.split()[1:])) == [expected] * 4
                assert next(row for row in fields if row.startswith("Groups:")).split() == ["Groups:"]
                request = read_request(connection)
                module, name, body, encoding = request["params"]
                assert (request["method"], module, name, encoding) == (
                    "CallRpc", "vyatta-system-login-v1", operation, "json",
                )
                expected = {"current-password": "fixture-current"}
                if operation == "change-password":
                    expected["new-password"] = "fixture-new"
                assert json.loads(body) == expected
                result = {"id": request["id"]}
                if operation == fail_rpc:
                    result["error"] = "synthetic provider detail"
                else:
                    result["result"] = "{}"
                if operation == "verify-password" and after_verify:
                    after_verify()
                connection.sendall(json.dumps(result).encode() + b"\n")
        out, err = process.communicate(timeout=8)
        assert process.returncode == status, (process.returncode, err)
        assert int(out) == prompts
        assert b"synthetic provider detail" not in err
        if fail_rpc == "change-password":
            assert b"could not confirm the saved password change" in err
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def test_appliance_policy(work, listener, account):
    base = Path("/etc/nudanos")
    directory = base / "password-users"
    marker = directory / account.pw_name
    owned = []
    if not directory.exists():
        exercise(work, listener, account, [], PAM_SERVICE_ERR, 0, service="passwd", options="appliance")
    for path in (base, directory):
        if not path.exists():
            path.mkdir(mode=0o755)
            owned.append(path)
    # The fixture owns only this new marker and the directories it created.
    marker.touch(mode=0o600, exist_ok=False)
    try:
        marker.write_text(f"{account.pw_uid}\n")
        verify = "verify-password"
        change = "change-password"
        for service in ("login", "sshd", "passwd"):
            exercise(work, listener, account, [verify, change], 0, 3, service=service, options="appliance")
        exercise(work, listener, account, [], 0, 0, service="su", options="appliance", supply_user=False)
        marker.write_text("invalid\n")
        exercise(work, listener, account, [], PAM_SERVICE_ERR, 0, service="passwd", options="appliance")
        marker.write_text(f"{account.pw_uid + 1}\n")
        exercise(work, listener, account, [], PAM_SERVICE_ERR, 0, service="passwd", options="appliance")
        marker.write_text(f"{account.pw_uid}\n")
        marker.chmod(0o644)
        exercise(work, listener, account, [], PAM_SERVICE_ERR, 0, service="passwd", options="appliance")
        marker.chmod(0o600)
        exercise(work, listener, account, [verify], PAM_SERVICE_ERR, 1, service="passwd",
                 options="appliance", after_verify=marker.unlink)
        exercise(work, listener, account, [], 0, 0, service="passwd", options="appliance")
    finally:
        marker.unlink(missing_ok=True)
        for path in reversed(owned):
            path.rmdir()


def main(username):
    account = pwd.getpwnam(username)
    assert os.geteuid() == 0 and account.pw_uid != 0
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        work.chmod(0o755)
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-o", work / "conversation",
                        Path(__file__).with_name("test-conversation.c"), "-lpam"], check=True)
        (work / "conversation").chmod(0o755)
        # Require a clean /run. An active appliance socket must never be replaced.
        SOCKET.parent.mkdir(mode=0o755)
        try:
            SOCKET.parent.chmod(0o755)
            with socket.socket(socket.AF_UNIX) as listener:
                listener.bind(str(SOCKET))
                SOCKET.chmod(0o666)
                listener.listen()
                listener.settimeout(8)
                verify = "verify-password"
                change = "change-password"
                exercise(work, listener, account, [verify, change], 0, 3)
                exercise(work, listener, account, [verify, change], 0, 3, run_as_user=True)
                exercise(work, listener, account, [verify], PAM_AUTHTOK_ERR, 1, fail_rpc=verify)
                exercise(work, listener, account, [verify, change], PAM_AUTHTOK_ERR, 3,
                         fail_rpc=change)
                exercise(work, listener, account, [verify], PAM_AUTHTOK_ERR, 1,
                         options="use_authtok")
                test_appliance_policy(work, listener, account)
            # The socket file now has no listening server. PAM must fail.
            exercise(work, None, account, [], PAM_AUTHTOK_ERR, 1)
        finally:
            SOCKET.unlink(missing_ok=True)
            SOCKET.parent.rmdir()
    print("Arch PAM used the password-only socket as the target account and propagated errors.")


if __name__ == "__main__":
    main(sys.argv[1])
