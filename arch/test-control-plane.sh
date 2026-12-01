#!/usr/bin/env bash
set -euo pipefail
pacman -Syu --needed --noconfirm go audit run-parts dbus systemd
dir=/home/builder/nudanos-configd-binaries
install -d -o builder -g builder "$dir"
cp -R /recipes/nudanos-configd-binaries/. "$dir/"
runuser -u builder -- bash -c 'cd "$1" && makepkg --noconfirm' _ "$dir"
pacman -U --noconfirm "$dir"/nudanos-configd-binaries-[0-9]*-x86_64.pkg.tar.zst \
    "$dir"/nudanos-configd-service-[0-9]*-x86_64.pkg.tar.zst
pacman -Qkk nudanos-configd-binaries nudanos-configd-service
pacman -Qo /usr/lib/systemd/system/configd.socket
test -x /usr/lib/dbus-daemon-launch-helper
grep -Fq '<servicehelper>/usr/lib/dbus-daemon-launch-helper</servicehelper>' /usr/share/dbus-1/vyatta-vci-bus.conf
systemd-tmpfiles --create /usr/lib/tmpfiles.d/nudanos-configd.conf
test "$(stat -c '%a:%U:%G' /run/vyatta/configd)" = 750:root:vyattacfg
id -nG configd | tr ' ' '\n' | grep -Fx vyattacfg
pacman -Qo /usr/bin/configd /usr/bin/provisiond /usr/lib/vci/notify/bin/notifyd /usr/lib/vci/ephemera/bin/ephemerad
test "$(readlink /usr/lib/systemd/system/net.vyatta.vci.config.yangd.service)" = configd.service
test "$(readlink /usr/lib/systemd/system/net.vyatta.vci.config.provisiond.v1.service)" = provisiond.service
install -d /run/vci
bus_pid=$(dbus-daemon --config-file=/usr/share/dbus-1/vyatta-vci-bus.conf --fork --nopidfile --print-pid)
trap 'kill "$bus_pid"' EXIT
busctl --address=unix:path=/run/vci/vci_bus_socket list --no-pager
