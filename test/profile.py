# SPDX-License-Identifier: MIT
"""Offline tests: omamobile-profile against a fake / and $HOME (no sudo, no systemd), omamobile-user's profile
layer, omamobile-lost's NMEA parser and argument handling."""
import base64
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

ROOT = sys.argv[1]
PROFILE = os.path.join(ROOT, "usr/bin/omamobile-profile")
USER = os.path.join(ROOT, "usr/bin/omamobile-user")
LOST = os.path.join(ROOT, "usr/bin/omamobile-lost")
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


def ex(base, rel):
    return os.path.lexists(os.path.join(base, rel.lstrip("/")))


def module(path, name):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


with tempfile.TemporaryDirectory() as t:
    home, fr, repo = os.path.join(t, "home"), os.path.join(t, "root"), os.path.join(t, "repo")
    os.makedirs(home)
    env = dict(os.environ, HOME=home, XDG_STATE_HOME=os.path.join(home, ".local/state"), XDG_DATA_HOME=os.path.join(home, ".local/share"),
               OMAMOBILE_PROFILE_ROOT=fr, OMAMOBILE_PROFILE_NO_SYSTEMD="1")

    def P(*args):
        r = subprocess.run([sys.executable, PROFILE, *args, "--repo", repo, "--phone", "phone1", "--home", home],
                           env=env, capture_output=True, text=True)
        try:
            out = json.loads(r.stdout)
        except ValueError:
            out = r.stdout
        return r.returncode, out, r.stderr

    # the repo: lab turns the test unlock + a debug journal on; carry whites the unlock out and drops push keys
    w(repo, "common/.config/a.conf", "common\n")
    w(repo, "common/@system/etc/omamobile/common-flag", "1\n")
    w(repo, "profiles/lab/@system/etc/omamobile/dev-unlock", "")
    w(repo, "profiles/lab/@system/etc/systemd/journald.conf.d/60-omamobile-profile-debug.conf", "[Journal]\nMaxLevelStore=debug\n")
    w(repo, "profiles/lab/profile.toml", "[credentials]\nrestore = true\n")
    w(repo, "profiles/lab/.local/state/omarchy/indicators/stay-awake", "")
    w(repo, "profiles/carry/@system/etc/omamobile/dev-unlock.omamobile-delete", "")
    w(repo, "profiles/carry/.local/state/omarchy/toggles/omamobile-sleep", "")
    w(repo, "profiles/carry/.local/state/omarchy/indicators/stay-awake.omamobile-delete", "")
    w(repo, "profiles/carry/.config/a.conf", "carry\n")
    w(repo, "profiles/carry/profile.toml", '[credentials]\nabsent = [".ssh/id_*", ".config/gh/hosts.yml", "git/*/.secrets/**"]\n')
    w(repo, "phones/phone1/.config/a.conf.omamobile-delete", "")

    rc, out, _ = P("status")
    ok(rc == 1 and out["profile"] is None, "status: no profile yet -> exit 1")
    r = subprocess.run([sys.executable, PROFILE, "list", "--repo", repo], env=env, capture_output=True, text=True)
    ok(r.stdout.split() == ["carry", "lab"], "profiles listed from the repo")

    # today's lab phone: dev-unlock made by hand, a push key, a repo secret
    w(fr, "etc/omamobile/dev-unlock", "")
    w(home, ".ssh/id_ed25519", "PRIVATE\n")
    w(home, ".ssh/id_ed25519.pub", "ssh-ed25519 AAA\n")
    w(home, ".ssh/authorized_keys", "ssh-ed25519 HOST\n")
    w(home, "git/mobile-os/.secrets/token", "x\n")
    w(home, ".config/gh/hosts.yml", "github.com: {}\n")

    # the per-phone fine-grained token: kept by carry, classic tokens flagged, expiry reported
    w(repo, "profiles/carry/profile.toml", '[credentials]\ntoken = ".config/omamobile/github-credentials"\n'
      'absent = [".ssh/id_*", ".config/gh/hosts.yml", "git/*/.secrets/**", ".config/omamobile/github-*"]\n')
    w(home, ".config/omamobile/github-credentials", "https://alex:github_pat_XXXX@github.com\n")
    os.chmod(os.path.join(home, ".config/omamobile/github-credentials"), 0o600)
    w(home, ".config/omamobile/github-credentials.expires", "2000-01-01\n")

    rc, out, _ = P("plan", "carry")
    acts = {r["path"]: r["action"] for r in out["system"]}
    creds = sorted(c["rel"] for c in out["credentials"])
    ok(acts.get("/etc/omamobile/dev-unlock") == "remove" and acts.get("/etc/omamobile/common-flag") == "create", f"plan carry: whiteout removes a hand-made dev-unlock, common @system created ({acts})")
    ok(creds == [".config/gh/hosts.yml", ".ssh/id_ed25519", "git/mobile-os/.secrets/token"], "plan: credentials found; public and authorized keys kept")
    ok(ex(fr, "/etc/omamobile/dev-unlock"), "plan changes nothing")

    # allowlist
    w(repo, "profiles/evil/@system/etc/shadow", "x\n")
    rc, out, err = P("root-apply", "evil")
    ok(rc == 1 and "not on the @system allowlist: /etc/shadow" in err and not ex(fr, "/etc/shadow"), "root-apply refuses a path off the allowlist")
    w(repo, "profiles/evil2/@system/etc/sudoers.d/90-anything", "x\n")
    rc, out, err = P("root-apply", "evil2")
    ok(rc == 1 and "allowlist" in err, "only omamobile-profile-* sudoers drop-ins")

    # carry, armed
    rc, out, _ = P("root-apply", "carry", "--arm", "180")
    ok(rc == 0 and out["armed"] == 180 and not ex(fr, "/etc/omamobile/dev-unlock") and ex(fr, "/etc/omamobile/common-flag"), "root-apply carry: dev-unlock gone, armed")
    carry_id = out["id"]
    armed = json.load(open(os.path.join(fr, "var/lib/omamobile/profile/armed.json")))
    ok(armed["id"] == carry_id, "auto-revert armed for this apply")
    rc, out, _ = P("check")
    ok(rc == 1 and out["profile"] == "carry" and len(out["credentials_present"]) == 3, "check carry fails while credentials are present")

    # credentials: wrong hash refused, authorized_keys never, then the real list
    bad = base64.b64encode(json.dumps([{"rel": ".ssh/id_ed25519", "sha256": "0" * 64}]).encode()).decode()
    rc, _, err = P("remove-credentials", "carry", "--list-b64", bad)
    ok(rc == 1 and ex(home, ".ssh/id_ed25519"), "remove-credentials refuses a wrong sha256")
    ak = base64.b64encode(json.dumps([{"rel": ".ssh/authorized_keys", "sha256": hashlib.sha256(b"ssh-ed25519 HOST\n").hexdigest()}]).encode()).decode()
    rc, _, err = P("remove-credentials", "carry", "--list-b64", ak)
    ok(rc == 1 and ex(home, ".ssh/authorized_keys"), "remove-credentials never removes an unlisted file (authorized_keys)")
    rc, lst, _ = P("credentials", "carry")
    rc, out, _ = P("remove-credentials", "carry", "--list-b64", base64.b64encode(json.dumps(lst).encode()).decode())
    ok(rc == 0 and len(out["removed"]) == 3 and ex(home, ".ssh/id_ed25519.pub") and ex(home, ".ssh/authorized_keys"), "credentials removed, public keys kept")
    rc, out, _ = P("check")
    ok(out["github_token"]["fine_grained"] and out["github_token"]["days_left"] < 0 and out["github_token"]["mode_ok"]
       and ".config/omamobile/github-credentials" not in out["credentials_present"], "per-phone token kept, expiry reported, mode 0600")
    ok("github_pat_" not in json.dumps(out), "check never prints the token")
    w(home, ".config/omamobile/github-credentials", "https://alex:ghp_classic@github.com\n")
    rc, out, _ = P("check")
    ok(rc == 1 and any("classic" in p for p in out["problems"]), "a classic PAT in the token file fails the check")
    w(home, ".config/omamobile/github-credentials", "https://alex:github_pat_XXXX@github.com\n")
    rc, out, _ = P("disarm")
    ok(out["disarmed"] == carry_id and not ex(fr, "/var/lib/omamobile/profile/armed.json"), "disarm clears the auto-revert")
    rc, out, _ = P("check")
    ok(rc == 0 and out["ok"], "check carry passes")

    # carry must fail if dev-unlock comes back
    w(fr, "etc/omamobile/dev-unlock", "")
    rc, out, _ = P("check")
    ok(rc == 1 and any("dev-unlock" in p for p in out["problems"]), "carry + dev-unlock -> check fails")
    os.unlink(os.path.join(fr, "etc/omamobile/dev-unlock"))

    # lab
    rc, out, _ = P("root-apply", "lab")
    ok(rc == 0 and out["from"] == "carry" and ex(fr, "/etc/omamobile/dev-unlock")
       and ex(fr, "/etc/systemd/journald.conf.d/60-omamobile-profile-debug.conf"), "lab: dev-unlock + debug journal")
    rc, out, _ = P("root-apply", "lab")
    ok(rc == 0 and out["changes"] == [], "root-apply is idempotent")
    # back to carry: files lab applied and carry lacks are removed (unchanged), the whiteout removes dev-unlock
    rc, out, _ = P("root-apply", "carry")
    ok(not ex(fr, "/etc/omamobile/dev-unlock") and not ex(fr, "/etc/systemd/journald.conf.d/60-omamobile-profile-debug.conf"), "switching away removes the old profile's files")
    rc, hist, _ = P("history")
    rc, out, _ = P("undo", hist[0]["id"])
    ok(rc == 0 and out["profile_now"] == "lab" and ex(fr, "/etc/omamobile/dev-unlock"), "undo puts lab back")
    # an auto-revert of an apply that was never disarmed
    rc, out, _ = P("root-apply", "carry", "--arm", "5")
    rc, out2, _ = P("undo", out["id"], "--reason", "auto-revert")
    ok(out2["reason"] == "auto-revert" and out2["profile_now"] == "lab" and not ex(fr, "/var/lib/omamobile/profile/armed.json"),
       "auto-revert (undo of the armed id) restores the previous profile and clears armed")

    # a hand edit of a file the profile applied is not removed when the profile drops it
    w(fr, "etc/systemd/journald.conf.d/60-omamobile-profile-debug.conf", "edited\n")
    rc, out, _ = P("root-apply", "carry")
    ok(ex(fr, "/etc/systemd/journald.conf.d/60-omamobile-profile-debug.conf"), "a hand-edited applied file stays")

    # omamobile-user: common -> profile -> phone, picked from current.json; reserved names skipped
    mod = module(USER, "omamobile_user_t")
    os.environ["OMAMOBILE_PROFILE_ROOT"] = fr
    desired, wo, _, _ = mod.layers(repo, "phone1", None, "carry")
    ok(".config/a.conf" not in desired and ".config/a.conf" in wo, "phone whiteout wins over the profile's file")
    ok(".local/state/omarchy/toggles/omamobile-sleep" in desired and ".local/state/omarchy/indicators/stay-awake" in wo, "profile toggles are plain files and whiteouts")
    ok(not any(k.startswith("@system") or k == "profile.toml" for k in desired), "@system and profile.toml are not $HOME files")
    os.unlink(os.path.join(repo, "phones/phone1/.config/a.conf.omamobile-delete"))
    desired, _, _, _ = mod.layers(repo, "phone1", None, "carry")
    ok(open(desired[".config/a.conf"]).read() == "carry\n", "profile layer wins over common")
    desired, _, _, _ = mod.layers(repo, "phone1", None, "none")
    ok(open(desired[".config/a.conf"]).read() == "common\n", "--profile none: no profile layer")
    w(home, ".local/state/omarchy/indicators/stay-awake", "")
    r = subprocess.run([sys.executable, USER, "apply", "--repo", repo, "--phone", "phone1"], env=env, capture_output=True, text=True)
    s = json.loads(r.stdout.strip().splitlines()[-1])
    ok(s["profile"] == "carry" and ex(home, ".local/state/omarchy/indicators/stay-awake"), "recorded profile used; a plain whiteout leaves a file it did not apply")
    r = subprocess.run([sys.executable, USER, "apply", "--force-whiteouts", "--repo", repo, "--phone", "phone1"], env=env, capture_output=True, text=True)
    ok(r.returncode == 0 and not ex(home, ".local/state/omarchy/indicators/stay-awake")
       and ex(home, ".local/state/omarchy/toggles/omamobile-sleep"), "--force-whiteouts (profile switch) removes it")

    # switch on the phone: the root part goes through the auth wrapper; leaving carry needs pkexec
    log = os.path.join(t, "auth.log")
    w(t, "fakeauth", f"#!/bin/sh\necho \"$@\" >> {log}\nexec \"$@\"\n")
    os.chmod(os.path.join(t, "fakeauth"), 0o755)
    env2 = dict(env, OMAMOBILE_PROFILE_AUTH=os.path.join(t, "fakeauth"), PATH="/usr/bin:/bin")
    r = subprocess.run([sys.executable, PROFILE, "switch", "lab", "--repo", repo, "--phone", "phone1", "--home", home], env=env2, capture_output=True, text=True)
    ok(ex(fr, "/etc/omamobile/dev-unlock") and "root-apply lab" in open(log).read(), "switch runs the root part through the auth wrapper")
    try:
        rep = json.loads(r.stdout)
        one = rep.get("profile") == "lab" and "problems" in rep
    except ValueError:
        one = False
    ok(one, "switch prints exactly one JSON document on stdout, the final report (the Settings app parses it)")
    # a fake omamobile-set whose reapply fails: the report says so and the exit is 1
    bind = os.path.join(t, "bin"); os.makedirs(bind, exist_ok=True)
    w(bind, "omamobile-set", '#!/bin/sh\necho \'{"applied": [], "failed": ["power.auto_sleep"]}\'\n')
    os.chmod(os.path.join(bind, "omamobile-set"), 0o755)
    env3 = dict(env2, PATH=bind + ":/usr/bin:/bin")
    r = subprocess.run([sys.executable, PROFILE, "switch", "lab", "--repo", repo, "--phone", "phone1", "--home", home], env=env3, capture_output=True, text=True)
    try:
        rep = json.loads(r.stdout)
    except ValueError:
        rep = {}
    ok(r.returncode == 1 and any("settings not reapplied" in p for p in rep.get("problems", [])), "a failed settings reapply fails the switch")
    pm = module(PROFILE, "omamobile_profile_rc")
    tail = ["root-apply", "lab", "--user", "u", "--repo", "/r"]
    ok(pm.root_command(True, "/var/lib/x", tail, True) == ["pkexec", "/usr/bin/omamobile-profile"] + tail,
       "with the password: pkexec runs the packaged script itself (polkit action org.omamobile.profile.switch)")
    ok(pm.root_command(True, "/var/lib/x", tail, False)[:2] == ["pkexec", "/usr/bin/python3"],
       "without the package: pkexec python3 (generic prompt), still the password")
    ok(pm.root_command(False, "/var/lib/x", tail, True)[:2] == ["sudo", "-n"], "no password needed: sudo -n")
    src = open(PROFILE).read()
    ok("root_command(needs_password(" in src and 'return current().get("name") == "carry" or "/etc/omamobile/dev-unlock" in' in src,
       "leaving carry or opening the test unlock asks for the owner's password (pkexec)")
    pol = os.path.join(ROOT, "usr/share/polkit-1/actions/org.omamobile.profile.policy")
    import xml.etree.ElementTree as ET
    try:
        act = ET.parse(pol).getroot().find("action")
        good = (act.get("id") == "org.omamobile.profile.switch"
                and act.find("message").text == "Switch this phone to another settings profile"
                and act.find("defaults/allow_active").text == "auth_admin"
                and any(n.get("key") == "org.freedesktop.policykit.exec.path" and n.text == pm.INSTALLED
                        for n in act.findall("annotate"))
                and len(ET.parse(pol).getroot().findall("action")) == 1)
    except (OSError, ET.ParseError, AttributeError):
        good = False
    ok(good, "polkit action installed: one action, exec.path = the packaged omamobile-profile, auth_admin (no _keep)")

    # describe: what a profile does besides settings, changing nothing
    rc, _, _ = P("root-apply", "carry")
    rc, d, _ = P("describe", "lab")
    ok(rc == 0 and d["test_unlock"] and d["asks_password"] and d["credentials_restored"]
       and {"path": "/etc/omamobile/dev-unlock", "on": True} in d["system"] and d["files"] == [".local/state/omarchy/indicators/stay-awake"],
       f"describe lab: test unlock on, asks for the password ({d})")
    rc, d, _ = P("describe", "carry")
    ok(rc == 0 and not d["test_unlock"] and d["asks_password"] and ".ssh/id_*" in d["credentials_unwanted"]
       and {"path": "/etc/omamobile/dev-unlock", "on": False} in d["system"] and d["files"] == [".config/a.conf", ".local/state/omarchy/toggles/omamobile-sleep"],
       f"describe carry: what it takes away is off, whiteouts are no files ({d})")
    ok(not ex(fr, "/etc/omamobile/dev-unlock") and json.load(open(os.path.join(fr, "var/lib/omamobile/profile/current.json")))["name"] == "carry",
       "describe changes nothing")
    rc, _, err = P("describe", "nope")
    ok(rc == 2 and "no profile" in err, "describe: an unknown profile is an error")

    # omamobile-lost
    lost = module(LOST, "omamobile_lost_t")
    fix = lost.nmea_fix("$GPGSV,1\n$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47\n")
    ok(fix and abs(fix["lat"] - 48.1173) < 1e-4 and abs(fix["lon"] - 11.516667) < 1e-4 and fix["satellites"] == 8, "NMEA GGA -> lat/lon")
    ok(lost.nmea_fix("$GPGGA,123519,,,,,0,00,,,M,,M,,*47") is None, "no fix -> None")
    s_ = lost.nmea_fix("$GNGGA,010203,3352.000,S,15112.000,W,1,05,1.2,10,M,0,M,,*00")
    ok(s_["lat"] < 0 and s_["lon"] < 0, "south/west are negative")
    # lock -> require the password next time, only when omamobile-pattern exists
    fake = os.path.join(t, "fakebin")
    os.makedirs(fake)
    plog = os.path.join(t, "pattern.log")
    old_path = os.environ["PATH"]
    os.environ["PATH"] = fake
    ok(lost.require_password() == "not-installed", "lock: no omamobile-pattern -> no-op")
    for name, body in (("omamobile-pattern", f'echo "$@" >> {plog}\n'), ("sudo", 'shift; exec "$@"\n')):
        w(fake, name, "#!/bin/sh\n" + body)
        os.chmod(os.path.join(fake, name), 0o755)
    os.environ["PATH"] = fake + ":" + old_path
    ok(lost.require_password() == "set" and open(plog).read().strip() == "require-password remote",
       "lock: sudo omamobile-pattern require-password remote")
    os.environ["PATH"] = old_path
    wf = lost.parse_wifi("*:Home:AA\\:BB\\:CC\\:DD\\:EE\\:01:70:36\n:Cafe\\: two:AA\\:BB\\:CC\\:DD\\:EE\\:02:40:6\n")
    ok(wf["visible"] == 2 and wf["aps"][0]["bssid"] == "AA:BB:CC:DD:EE:01" and wf["aps"][0]["connected"]
       and wf["aps"][1]["ssid"] == "Cafe: two", "nmcli terse Wi-Fi list parsed (escaped colons)")
    r = subprocess.run([sys.executable, LOST, "wipe"], env=env, capture_output=True, text=True)
    ok(r.returncode == 2, "there is no wipe command")
    r = subprocess.run([sys.executable, "-", "ring"], input=open(LOST).read(), env=env, capture_output=True, text=True)
    ok(r.returncode == 2 and "needs the script on disk" in r.stderr, "ring from stdin refuses (needs a file for the user unit)")
print(f"1..{n}")
