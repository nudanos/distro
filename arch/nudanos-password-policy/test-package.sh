#!/bin/bash
# Run after installation inside an expendable Arch build container.
set -euo pipefail
[[ $EUID == 0 && -f /.dockerenv ]]
archive=${1:?Pass the policy package archive for the reinstall check}
pacman -Q nudanos-password-policy >/dev/null
original=$(sha256sum /etc/pam.d/system-auth)
work=$(mktemp -d)
cp /etc/pam.d/system-auth "$work/original"
test ! -e /run/nudanos/password.sock
install -dm755 /run/nudanos /run/lock
# The fixture supplies socket metadata only. Native RPC is tested on the VM.
python - <<'PY'
import os
import socket

os.umask(0o111)
with socket.socket(socket.AF_UNIX) as s:
    s.bind("/run/nudanos/password.sock")
os.chmod("/run/nudanos/password.sock", 0o666)
PY
trap 'rm -f /run/nudanos/password.sock' EXIT

nudanos-password-policy enable
nudanos-password-policy enable
test "$(grep -Fc 'pam_vyatta_passwd.so appliance' /etc/pam.d/system-auth)" = 1
if pacman -R --noconfirm nudanos-password-policy >"$work/removal.log" 2>&1; then
    echo 'Pacman removed the active password policy' >&2
    exit 1
fi
grep -Fq 'references the NuDanOS PAM module' "$work/removal.log"
pacman -Q nudanos-password-policy >/dev/null
nudanos-password-policy disable
test "$original" = "$(sha256sum /etc/pam.d/system-auth)"

nudanos-password-policy enable
printf '\n# site policy comment\n' >> /etc/pam.d/system-auth
nudanos-password-policy disable
grep -Fxq '# site policy comment' /etc/pam.d/system-auth
edited=$(sha256sum /etc/pam.d/system-auth)
if nudanos-password-policy enable >"$work/enable.log" 2>&1; then
    echo 'Enabled an unrecognized site stack' >&2
    exit 1
fi
grep -Fq 'unrecognized Arch PAM configuration' "$work/enable.log"
test "$edited" = "$(sha256sum /etc/pam.d/system-auth)"
cp "$work/original" /etc/pam.d/system-auth

site=/etc/pam.d/nudanos-site-reference-test
test ! -e "$site"
printf 'password required pam_vyatta_passwd.so\n' > "$site"
if nudanos-password-policy guard-removal >"$work/guard.log" 2>&1; then
    echo 'Missed an administrator-managed module reference' >&2
    exit 1
fi
grep -Fq "$site references" "$work/guard.log"
rm "$site"
nudanos-password-policy guard-removal
pacman -R --noconfirm nudanos-password-policy
pacman -U --noconfirm "$archive"
test "$original" = "$(sha256sum /etc/pam.d/system-auth)"
echo 'Arch password policy activation, deactivation, site edit and pacman transaction checks passed.'
