#!/usr/bin/env bash
# Run as root after starting the packaged services on a disposable Arch system.
set -euo pipefail
dir=/run/vyatta/configd
test "$(stat -c '%U:%G:%a' "$dir")" = root:vyattacfg:750
test -S "$dir/main.sock"
test "$(stat -c '%U:%G:%a' "$dir/main.sock")" = root:vyattacfg:660
runuser -u configd -- test -w "$dir/main.sock"
runuser -u nobody -- test ! -x "$dir"

bus=(busctl --address=unix:path=/run/vci/vci_bus_socket)
system_names=$(busctl --system list --activatable --no-legend)
if grep -Eq '^net\.vyatta\.vci\.(config\.(yangd|provisiond)|notifyd|ephemera)(\.v1)?[[:space:]]' <<< "$system_names"; then
    echo 'A private VCI activation name is registered on the system bus' >&2
    exit 1
fi
"${bus[@]}" --timeout=30s call org.freedesktop.DBus /org/freedesktop/DBus \
    org.freedesktop.DBus StartServiceByName su net.vyatta.vci.config.provisiond.v1 0
for unit in vyatta-vci-bus.socket vyatta-vci-bus.service configd.socket configd.service \
            provisiond.service notifyd.service ephemerad.service; do
    systemctl is-active --quiet "$unit"
done
check_owner() {
    local name=$1 service=$2 pid
    pid=$(systemctl show "$service" --property=MainPID --value)
    test "$pid" -gt 0
    test "$("${bus[@]}" call org.freedesktop.DBus /org/freedesktop/DBus \
        org.freedesktop.DBus GetConnectionUnixProcessID s "$name")" = "u $pid"
}
check_owner net.vyatta.configd configd.service
check_owner net.vyatta.vci.config.yangd.v1 configd.service
check_owner net.vyatta.vci.config.provisiond.v1 provisiond.service
check_owner net.vyatta.vci.notifyd.v1 notifyd.service
check_owner net.vyatta.vci.ephemera.v1 ephemerad.service

python - <<'PY'
from uuid import uuid4
from vyatta import configd

client = configd.Client()
client.session_setup("arch_" + uuid4().hex)
try:
    assert client.session_exists()
finally:
    client.session_teardown()
PY
printf '%s\n' 'Arch socket permissions, provider ownership and administrator session passed.'
