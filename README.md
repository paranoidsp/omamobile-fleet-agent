# omamobile-fleet-agent

Makes an omamobile phone (Arch Linux ARM + Omarchy) a well-behaved fleet node: the host can see how it is doing
and keep its owner's config in sync, from anywhere on the tailnet, with nothing listening on the phone.

- **`omamobile-health`**: a JSON health snapshot, written to `/run/omamobile-health/health.json` every 5 minutes
  by `omamobile-health.timer` (RAM only, ~0.5 s of CPU). Kernel, boot, uptime, slot, failed units, GPU faults
  and hangs this boot, last boot's end (from omamobile-crash-forensics' `boots.tsv`), battery, hottest thermal
  zone, memory/disk, IPv4 per interface, Tailscale state and MagicDNS name, Wi-Fi/LTE link, our package
  versions, repository channel, pending updates (`omamobile-health-updates.timer`, `checkupdates` every 6 h,
  never installs), newest snapshot, and the user-config sync status. `omamobile-health print` collects on demand.
- **`omamobile-user`**: applies a person's private config repo to `$HOME`: `common/` for every phone plus
  `phones/<phone>/`, an overlay that wins over `common/` (picked by `--phone`, else the hostname, else the hostname
  without `-omamobile`); an empty `<path>.omamobile-delete` in an overlay removes `common/<path>` for that phone.
  It never overwrites a file edited on the phone: an edited file is kept and reported as a conflict; an untouched
  one follows the repo (old copy backed up). `capture` produces a tar of the files listed in the repo's
  `manifest.txt`, minus `exclude.txt`, anything that looks like a secret, binaries, and files over 512 KiB.

Design and host tool (`tools/fleet status|run|collect|update|rollback|apply-config|capture-config`):
[mobile-os docs/decisions/2026-12-19-fleet-management.md](https://github.com/paranoidsp/mobile-os) (private).

No listening port and no cloud service: the host pulls over SSH. Stdlib Python only. Tests: `test/all` (offline,
any architecture; run by `check()`).

License: MIT.

## Profiles (0.4.0): omamobile-profile

A profile (`lab`, `carry`, ...) is a layer in the private config repo: `common/` -> `profiles/<p>/` ->
`phones/<id>/`, a later layer winning, `<path>.omamobile-delete` whiteouts in every layer. `$HOME` files are
applied by `omamobile-user`; a layer's `@system/` subtree (root files, on a short allowlist: `/etc/omamobile/**`,
`omamobile-profile-*` sudoers drop-ins, `50-omamobile-profile*` sshd drop-ins, `60-omamobile-*` journald and
logind drop-ins) by `omamobile-profile root-apply`, which records an undo first and can arm a timer that reverts
by itself unless the caller disarms it (so an sshd or sudoers change cannot lock the fleet host out).
`profiles/<p>/profile.toml` lists credentials the profile wants off the phone; the fleet host copies them off and
verifies them before the phone removes exactly those files. `omamobile-profile switch <p>` on the phone asks for
the owner's password (pkexec, polkit action `org.omamobile.profile.switch`: "Switch this phone to another settings profile") when it leaves `carry` or turns the test unlock on. Values from `omamobile-set`
live in the repo's `settings/` tree, which neither tool touches; a switch runs `omamobile-set reapply`.

## omamobile-lost

`locate` (GNSS fix, serving cell, visible Wi-Fi, battery; no online lookup), `ring` (loud + vibration even
when muted, as a transient user unit, volume restored), `stop`, `lock [--message]` (critical notification on
the lock's glance view), `status`. There is no wipe.
