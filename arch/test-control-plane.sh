#!/usr/bin/env bash
set -euo pipefail
pacman -Syu --needed --noconfirm go audit run-parts
useradd --create-home builder
dir=/home/builder/nudanos-configd-binaries
install -d -o builder -g builder "$dir"
cp -R /recipes/nudanos-configd-binaries/. "$dir/"
runuser -u builder -- bash -c 'cd "$1" && makepkg --noconfirm' _ "$dir"
pacman -U --noconfirm "$dir"/nudanos-configd-binaries-[0-9]*-x86_64.pkg.tar.zst
pacman -Qkk nudanos-configd-binaries
pacman -Qo /usr/bin/configd /usr/bin/provisiond /usr/lib/vci/notify/bin/notifyd /usr/lib/vci/ephemera/bin/ephemerad
