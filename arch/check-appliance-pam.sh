#!/usr/bin/env bash
# Runs inside the temporary chroot created by test-appliance-pam.sh.
set -euo pipefail
umask 077
for path in /etc/passwd /etc/shadow /etc/pam.d /etc/security /run; do
    [[ $(findmnt -n -o FSTYPE -T "$path") == overlay ]]
done
grep -qx ID=arch /etc/os-release
work=$(mktemp -d)
probe=${1:?Pass the vyatta-login source directory}/tests/pam-auth.c
grep -Fq 'pam_start("nudanos-lockout-test",' "$probe"
for service in login sshd passwd; do
    test -r "/etc/pam.d/$service"
    sed "s/\"nudanos-lockout-test\"/\"$service\"/" "$probe" > "$work/$service.c"
    cc -Wall -Wextra -Werror -o "$work/$service" "$work/$service.c" -lpam
done

name=nudanos-pam-fixture
uid=24680
if getent passwd "$name" >/dev/null || getent passwd "$uid" >/dev/null; then
    echo 'Fixture account or UID already exists' >&2
    exit 1
fi
password=$(openssl rand -hex 24)
hash=$(openssl passwd -6 -stdin <<< "$password")
gid=$(getent group users | cut -d: -f3)
printf '%s:x:%s:%s::/nonexistent:/bin/bash\n' "$name" "$uid" "$gid" >> /etc/passwd
printf '%s:%s:%s:0:99999:7:::\n' "$name" "$hash" "$(( $(date +%s) / 86400 ))" >> /etc/shadow
mkdir "$work/tallies"
printf 'dir = %s\ndeny = 2\nunlock_time = 600\nsilent\nnodelay\nlocal_users_only\n' \
    "$work/tallies" > /etc/security/faillock.conf

denied() {
    local status=0
    "$work/$1" "$name" "$2" > "$work/result" || status=$?
    # The pinned probe prints the PAM result. PAM_AUTH_ERR is 7.
    [[ $status == 1 && $(cat "$work/result") == 7 ]]
}
for service in login sshd passwd; do
    "$work/$service" "$name" "$password"
done
denied login invalid
denied sshd invalid
denied login "$password"
denied sshd "$password"
faillock --user "$name" --reset
"$work/login" "$name" "$password"
"$work/sshd" "$name" "$password"

chage -d 0 "$name"
for service in login sshd passwd; do
    "$work/$service" "$name" "$password" expect-expired
done
echo 'Shared console/SSH lockout, reset and password-expiry checks passed.'
