# SPDX-License-Identifier: MIT
# Fleet node agent for omamobile phones: a JSON health snapshot the fleet host pulls over SSH (no listening
# port, no cloud service), a pending-updates count, and omamobile-user, which applies a person's private
# config repo to $HOME without clobbering edits made on the phone. Device-agnostic.
pkgname=omamobile-fleet-agent
pkgver=$(cat "${startdir:-.}/version")
pkgrel=1
pkgdesc="Omamobile fleet agent: health snapshot timer for remote status over SSH/Tailscale, and private user-config sync"
arch=(any)
url="https://github.com/paranoidsp/omamobile-fleet-agent"
license=(MIT)
depends=(python systemd)
optdepends=('pacman-contrib: pending update count (checkupdates)'
            'tailscale: tailnet state in the snapshot'
            'networkmanager: link state in the snapshot'
            'btrfs-progs: default subvolume in the snapshot'
            'git: user-config repo mirror')
install=omamobile-fleet-agent.install

check() {
  "$startdir/test/all"
}

package() {
  "$startdir/install" "$pkgdir"
}
