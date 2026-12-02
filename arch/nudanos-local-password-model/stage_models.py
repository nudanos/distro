"""Stage the opt-in Arch renewal schemas from pinned NuDanOS sources."""

from pathlib import Path
import re
import shutil
import sys


HOOK = "/usr/lib/nudanos/local-password/password_hook.py"
ACTION = re.compile(r'configd:(syntax|subst|validate|update|delete|end|allowed|get-state|call-rpc)\s+"([^"]*)";')


def login_action(match):
    tag, command = match.groups()
    if tag == "call-rpc" and command in ("vyatta-password-rpc verify-password",
                                        "vyatta-password-rpc change-password"):
        command = HOOK + " " + command.split()[1]
    elif tag == "end" and command == "/opt/vyatta/sbin/vyatta_update_login.pl --system":
        command = HOOK + " apply"
    elif tag == "validate" and command == "/opt/vyatta/sbin/vyatta_update_login.pl --system --validate":
        command = HOOK + " validate"
    elif tag == "subst" and command.endswith("/authentication/plaintext-password/configd_subst1.cli"):
        command = HOOK + " substitute"
    elif tag == "update" and command == "/opt/vyatta/share/tmplscripts/system/login/session-timeout/configd_update.sh":
        # Configd schedules the implicit zero on the first login commit. The
        # commit validator permits only zero, which needs no Arch side effect.
        return ""
    elif tag == "syntax" and command in (
        "/opt/vyatta/share/tmplscripts/system/login/user/configd_syntax1.cli",
        "/opt/vyatta/share/tmplscripts/system/login/user/authentication/plaintext-password/configd_syntax.cli",
        "/opt/vyatta/share/tmplscripts/system/login/user/authentication/encrypted-password/configd_syntax1.cli",
    ):
        # The native substitution and commit validator check these values as data.
        return ""
    else:
        command = "/usr/bin/false"
    return f'configd:{tag} "{command}";'


def stage(configd, cfg, login, target):
    target.mkdir()
    for name in ("ietf-inet-types", "ietf-yang-types"):
        shutil.copyfile(configd / f"{name}.yang", target / f"{name}.yang")
    shutil.copyfile(cfg / "vyatta-types-v1.yang", target / "vyatta-types-v1.yang")
    system = (cfg / "vyatta-system-v1.yang").read_text()
    system = ACTION.sub(lambda m: f'configd:{m[1]} "/usr/bin/false";', system)
    system = system.replace("container system {", 'container system {\n'
                            f'        configd:validate "{HOOK} validate";\n'
                            '        configd:delete "/usr/bin/false";')
    (target / "vyatta-system-v1.yang").write_text(system)
    name = "vyatta-system-password-requirements-v1.yang"
    requirements = ACTION.sub(lambda m: f'configd:{m[1]} "/usr/bin/false";', (login / name).read_text())
    (target / name).write_text(requirements)
    name = "vyatta-system-login-v1.yang"
    model = ACTION.sub(login_action, (login / name).read_text())
    for action in ("validate", "apply", "substitute", "verify-password", "change-password"):
        if model.count(HOOK + " " + action + '"') != 1:
            raise ValueError(f"Missing or ambiguous hook: {action}")
    (target / name).write_text(model)


if __name__ == "__main__":
    stage(*(Path(arg) for arg in sys.argv[1:]))
