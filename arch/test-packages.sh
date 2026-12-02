#!/usr/bin/env bash
# Run inside a disposable Arch base-devel container with the recipes at /recipes.
set -euo pipefail
pacman -Syu --needed --noconfirm uriparser jansson perl perl-json python python-crypt_r chrpath swig cmake
useradd --create-home builder
for name in vyatta-util vyatta-cfgclient pam-vyatta-passwd nudanos-login-rpc lu; do
    dir="/home/builder/$name"
    install -d -o builder -g builder "$dir"
    cp -R "/recipes/$name/." "$dir/"
    runuser -u builder -- bash -c 'cd "$1" && MAKEFLAGS=-j2 makepkg --noconfirm' _ "$dir"
    packages=("$dir/$name"-[0-9]*-x86_64.pkg.tar.zst)
    if [[ $name == nudanos-login-rpc ]]; then
        packages=("$dir/$name"-[0-9]*-any.pkg.tar.zst)
    fi
    if [[ $name == vyatta-cfgclient ]]; then
        packages+=("$dir/vyatta-cstore"-[0-9]*-x86_64.pkg.tar.zst)
    fi
    pacman -U --noconfirm "${packages[@]}"
    pacman -Qkk "$name"
done
/opt/vyatta/sbin/vyatta-validate-type -q ipv4 192.0.2.1
if /opt/vyatta/sbin/vyatta-validate-type -q ipv4 999.0.2.1; then
    exit 1
fi
python -c 'from vyatta import configd; assert configd.Client'
perl -MVyatta::Configd -e 'die unless Vyatta::Configd::Client->can("new")'
pacman -Qkk vyatta-cstore
perl -MCstore -e 1
test "$(cli-shell-api getPreCommitHookDir)" = /etc/commit/pre-hooks.d
test "$(stat -c '%u:%g:%a' /opt/vyatta/sbin/lu)" = 0:0:755
python -c 'import ctypes; m = ctypes.CDLL("/usr/lib/security/pam_vyatta_passwd.so"); assert m.pam_sm_chauthtok'
python /recipes/pam-vyatta-passwd/test-client.py builder
test -x /opt/vyatta/sbin/vyatta-password-rpc
