# SPDX-License-Identifier: MIT
"""Offline tests: omamobile-health against a fake phone tree, omamobile-user apply/capture in a temp $HOME."""
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile

ROOT = sys.argv[1]
HEALTH = os.path.join(ROOT, "usr/bin/omamobile-health")
USER = os.path.join(ROOT, "usr/bin/omamobile-user")
n = 0


def ok(cond, msg):
    global n
    n += 1
    if not cond:
        print(f"not ok {n} - {msg}")
        sys.exit(1)
    print(f"ok {n} - {msg}")


def w(base, rel, text):
    p = os.path.join(base, rel.lstrip("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(text)


with tempfile.TemporaryDirectory() as fake:
    w(fake, "/proc/uptime", "3600.5 100.0\n")
    w(fake, "/proc/sys/kernel/osrelease", "7.0.0-sm8150\n")
    w(fake, "/proc/sys/kernel/random/boot_id", "abcdef12-3456\n")
    w(fake, "/proc/device-tree/model", "OnePlus 7T\x00")
    w(fake, "/proc/device-tree/compatible", "oneplus,hotdogb\x00qcom,sm8150\x00")
    w(fake, "/proc/cmdline", "console=x androidboot.slot_suffix=_b\n")
    w(fake, "/proc/meminfo", "MemTotal: 7900000 kB\nMemAvailable: 4000000 kB\n")
    w(fake, "/etc/hostname", "op7t-omamobile\n")
    w(fake, "/proc/asound/cards", " 0 [sm8150         ]: sm8150 - OnePlus 7T\n                      OnePlus 7T\n")
    w(fake, "/sys/fs/pstore/console-ramoops-0", "x")
    w(fake, "/etc/os-release", 'ID=omarchy\nPRETTY_NAME="Omarchy"\n')
    w(fake, "/sys/class/power_supply/qcom-battery/type", "Battery\n")
    w(fake, "/sys/class/power_supply/qcom-battery/capacity", "66\n")
    w(fake, "/sys/class/power_supply/qcom-battery/status", "Charging\n")
    w(fake, "/sys/class/power_supply/qcom-battery/temp", "240\n")
    w(fake, "/sys/class/power_supply/usb/type", "USB\n")
    w(fake, "/sys/class/power_supply/usb/online", "1\n")
    w(fake, "/sys/class/thermal/thermal_zone0/temp", "42800\n")
    w(fake, "/sys/class/thermal/thermal_zone0/type", "cpu\n")
    w(fake, "/etc/pacman.d/omamobile-sm8150-mirrorlist",
      "#Server = https://github.com/paranoidsp/omamobile-sm8150-repo/releases/download/stable\n"
      "Server = https://github.com/paranoidsp/omamobile-sm8150-repo/releases/download/testing\n")
    w(fake, "/var/lib/mobile-os/crash/boots.tsv", "# hdr\n1\ta\t-\tfirst-record\n2\tb\ta\tclean\t100\n3\tc\tb\twatchdog\t50\n")
    w(fake, "/var/cache/omamobile-health/updates.json", '{"count": 2, "items": ["a 1 -> 2", "b 1 -> 2"]}')
    w(fake, "/home/karvi/.local/state/omamobile-user/status.json", '{"repo_commit": "abc", "conflicts": []}')
    env = dict(os.environ, OMAMOBILE_HEALTH_ROOT=fake, OMAMOBILE_HEALTH_NOEXEC="1")
    out = subprocess.run([sys.executable, HEALTH, "print"], env=env, capture_output=True, text=True)
    ok(out.returncode == 0, f"health print runs ({out.stderr.strip()[:200]})")
    d = json.loads(out.stdout)
    ok(d["schema"] == 1 and d["system"]["hostname"] == "op7t-omamobile", "schema + hostname")
    ok(d["system"]["compatible"] == ["oneplus,hotdogb", "qcom,sm8150"] and d["system"]["slot"] == "_b", "compatible + slot")
    ok(d["system"]["uptime_s"] == 3600 and d["system"]["boot_id"] == "abcdef12", "uptime + boot id")
    ok(d["battery"]["capacity"] == 66 and d["battery"]["plugged"] is True and d["battery"]["temp_c"] == 24, "battery")
    ok(d["thermal"]["max_c"] == 42.8, "thermal")
    ok(d["boot"]["sound_cards"] == 1 and d["boot"]["pstore_files"] == 1, "boot: sound cards + pstore")
    ok(d["packages"]["channel"] == "testing" and d["packages"]["updates"]["count"] == 2, "channel from mirrorlist + updates cache")
    ok(d["crash"]["prev_end"] == "watchdog" and d["crash"]["unclean_in_last_20_boots"] == 1, "crash boots.tsv")
    ok(d["user_config"]["karvi"]["repo_commit"] == "abc", "user config status")
    ok(not any(isinstance(v, dict) and "error" in v for v in d.values()), "no collector errors")
    out = subprocess.run([sys.executable, HEALTH, "snapshot"], env=env, capture_output=True, text=True)
    ok(out.returncode == 0 and os.path.exists(os.path.join(fake, "run/omamobile-health/health.json")), "snapshot writes /run file")

with tempfile.TemporaryDirectory() as t:
    home, repo = os.path.join(t, "home"), os.path.join(t, "repo")
    env = dict(os.environ, HOME=home, XDG_STATE_HOME=os.path.join(home, ".local/state"), XDG_DATA_HOME=os.path.join(home, ".local/share"))
    w(repo, "common/.config/a.conf", "a1\n")
    w(repo, "common/.config/b.conf", "b1\n")
    w(repo, "common/.config/c.conf", "c-repo\n")
    w(repo, "common/.config/gone.conf", "gone\n")
    w(repo, "phones/phone1/.config/b.conf", "b-phone1\n")
    w(repo, "phones/phone2/.config/b.conf", "b-phone2\n")
    w(home, ".config/c.conf", "c-local\n")

    def apply(*extra, host="phone1-omamobile"):
        r = subprocess.run([sys.executable, USER, "apply", "--repo", repo, "--host", host, *extra], env=env, capture_output=True, text=True)
        return r, json.loads(r.stdout.strip().splitlines()[-1])

    def rd(rel):
        return open(os.path.join(home, rel)).read()

    r, s = apply("--dry-run")
    ok(r.returncode == 0 and s["created"] == 3 and not os.path.exists(os.path.join(home, ".config/a.conf")), "dry run writes nothing")
    r, s = apply()
    ok(rd(".config/a.conf") == "a1\n" and rd(".config/b.conf") == "b-phone1\n", "create + phone overlay (hostname minus -omamobile)")
    ok(s["phone"] == "phone1", "phone picked from hostname")
    ok(rd(".config/c.conf") == "c-local\n" and s["conflicts"] == [".config/c.conf"], "pre-existing local file is a conflict, kept")
    w(repo, "common/.config/a.conf", "a2\n")
    r, s = apply()
    ok(rd(".config/a.conf") == "a2\n" and s["updated"] == 1, "untouched file follows the repo")
    ok(any(f.endswith("a.conf") for _, _, fs in os.walk(os.path.join(home, ".local/state/omamobile-user/backup")) for f in fs), "old copy backed up")
    w(home, ".config/a.conf", "a-edited-on-phone\n")
    w(repo, "common/.config/a.conf", "a3\n")
    r, s = apply()
    ok(rd(".config/a.conf") == "a-edited-on-phone\n" and ".config/a.conf" in s["conflicts"], "phone edit wins, reported")
    r, s = apply("--adopt")
    ok(rd(".config/c.conf") == "c-repo\n", "--adopt takes repo copy of never-applied file")
    ok(rd(".config/a.conf") == "a-edited-on-phone\n", "--adopt still keeps a phone edit of an applied file")

    ok(rd(".config/gone.conf") == "gone\n", "common file applied")
    w(repo, "phones/phone1/.config/gone.conf.omamobile-delete", "")
    r, s = apply()
    ok(not os.path.exists(os.path.join(home, ".config/gone.conf")) and s["removed"] == 1, "whiteout removes an unchanged applied file")
    w(home, ".config/gone.conf", "local again\n")
    r, s = apply()
    ok(rd(".config/gone.conf") == "local again\n" and s["removed"] == 0, "whiteout leaves a file the phone owns")
    r, s = apply("--dry-run", "--phone", "phone2")
    ok(s["phone"] == "phone2" and s["updated"] == 1, "--phone picks another overlay")
    with tempfile.TemporaryDirectory() as legacy:
        w(legacy, "home/.config/l.conf", "L\n")
        w(legacy, "hosts/phone1-omamobile/home/.config/l.conf", "L-host\n")
        r = subprocess.run([sys.executable, USER, "apply", "--dry-run", "--repo", legacy, "--host", "phone1-omamobile"], env=env, capture_output=True, text=True)
        s = json.loads(r.stdout.strip().splitlines()[-1])
        ok(r.returncode == 0 and s["phone"] == "phone1-omamobile", "legacy home/ + hosts/ layout still read")

    # each profile keeps its own home screen
    pins = ".config/omamobile/home.json"
    w(home, pins, "lab pins\n")
    apply("--profile", "lab")
    ok(rd(pins) == "lab pins\n", "the first apply under a profile changes no home screen")
    apply("--profile", "carry")
    ok(rd(pins) == "lab pins\n", "a profile with no home screen of its own keeps the one there is")
    w(home, pins, "carry pins\n")
    r, s = apply("--dry-run", "--profile", "lab")
    ok(rd(pins) == "carry pins\n", "a dry run restores nothing")
    apply("--profile", "lab")
    ok(rd(pins) == "lab pins\n", "switching back brings that profile's pins")
    apply("--profile", "lab")
    w(home, pins, "lab pins, one more\n")
    apply("--profile", "lab")
    ok(rd(pins) == "lab pins, one more\n", "an apply without a switch leaves the pins alone")
    apply("--profile", "carry")
    ok(rd(pins) == "carry pins\n", "and the other profile has its own again")
    apply("--profile", "lab")
    ok(rd(pins) == "lab pins, one more\n", "what was pinned later is what comes back")

    # capture: manifest, exclude, secret filter, size limit, symlinks
    w(home, ".config/app/settings.conf", "theme=dark\n")
    w(home, ".config/app/leak.conf", "api_key = sk-abcdefghijklmnopqrstuvwxyz\n")
    w(home, ".config/app/ok.conf", "org.freedesktop.impl.portal.Secret=gnome-keyring\n--password-store=gnome-libsecret\n")
    w(home, ".config/app/big.conf", "x" * (600 * 1024))
    w(home, ".config/app/skipme.conf", "x\n")
    os.symlink("/usr/share/thing", os.path.join(home, ".config/app/link"))
    w(t, "manifest.txt", ".config/app\n.config/missing\n")
    w(t, "exclude.txt", ".config/app/skipme.conf\n")
    r = subprocess.run([sys.executable, USER, "capture", "--manifest", os.path.join(t, "manifest.txt"), "--exclude", os.path.join(t, "exclude.txt")],
                       env=env, capture_output=True)
    names = tarfile.open(fileobj=io.BytesIO(r.stdout)).getnames()
    ok(r.returncode == 0 and "home/.config/app/settings.conf" in names and "home/.config/app/ok.conf" in names, "capture includes config")
    ok("home/.config/app/leak.conf" not in names and b"looks like a secret" in r.stderr, "capture drops secrets")
    ok("home/.config/app/big.conf" not in names and "home/.config/app/skipme.conf" not in names, "capture drops big + excluded")
    ok("home/.config/app/link" in names, "capture keeps symlinks")
# a network too slow for checkupdates keeps the last count and is not a failure
with tempfile.TemporaryDirectory() as slow:
    code = """
import importlib.machinery as m, importlib.util as u, json, subprocess, sys
l = m.SourceFileLoader("h", sys.argv[1]); h = u.module_from_spec(u.spec_from_loader("h", l)); l.exec_module(h)
h.write_atomic(h.CACHE_DIR + "/updates.json", {"checked_at": "x", "count": 3, "items": []})
def late(*a, **k): raise subprocess.TimeoutExpired("checkupdates", 300)
h.subprocess.run = late
rc = h.updates()
d = json.load(open(h.CACHE_DIR + "/updates.json"))
print(rc, d["count"], "slow" in d["fetch_error"])
"""
    r = subprocess.run([sys.executable, "-c", code, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin", "omamobile-health")],
                       env={**os.environ, "OMAMOBILE_HEALTH_ROOT": slow, "OMAMOBILE_HEALTH_NOEXEC": "0"}, capture_output=True, text=True)
    ok(r.stdout.split() == ["0", "3", "True"], "a slow network keeps the last count and does not fail the unit")
print(f"1..{n}")
