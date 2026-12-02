#!/usr/bin/env bash
# Build after test-packages.sh and test-control-plane.sh in the same disposable Arch root.
set -euo pipefail
for name in nudanos-local-password-model nudanos-password-store; do
    dir="/home/builder/$name"
    install -d -o builder -g builder "$dir"
    cp -R "/recipes/$name/." "$dir/"
    runuser -u builder -- bash -c 'cd "$1" && makepkg --noconfirm' _ "$dir"
    pacman -U --noconfirm "$dir/$name"-[0-9]*-any.pkg.tar.zst
    pacman -Qkk "$name"
done
test -x /usr/lib/nudanos/local-password/password-store.py
test -x /usr/lib/nudanos/local-password/password_hook.py
/opt/vyatta/sbin/vyatta_current_conf_ver.pl | grep -Fq '=== vyatta-config-version:'
