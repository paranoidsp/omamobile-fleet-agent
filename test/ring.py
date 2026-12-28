#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""omamobile-lost ring against a private PipeWire + WirePlumber with silent outputs: a phone speaker that is muted, and
earphones that are the default output. It must ring from the speaker at the asked volume, end by the lock screen's answer
and by the notification's button, and leave the speaker as it was. Skips when PipeWire isn't installed."""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

LOST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../bin/omamobile-lost")
SPEAKER = "alsa_output.platform-sound.HiFi__Speaker__sink"
if not all(map(shutil.which, ("pipewire", "wireplumber", "pw-play", "pw-dump", "wpctl"))):
    print("skip - PipeWire isn't installed")
    sys.exit(0)
t = tempfile.mkdtemp(prefix="lost-ring.")
os.environ.update(XDG_RUNTIME_DIR=t + "/run", PIPEWIRE_RUNTIME_DIR=t + "/run", XDG_CONFIG_HOME=t + "/conf", XDG_STATE_HOME=t + "/state",
                  DBUS_SESSION_BUS_ADDRESS="disabled:", PATH=t + "/bin:" + os.environ["PATH"])


def w(path, text, mode=0o644):
    os.makedirs(os.path.dirname(t + path), exist_ok=True)
    with open(t + path, "w") as f:
        f.write(text)
    os.chmod(t + path, mode)


SINK = ('{ factory = adapter args = { factory.name = support.null-audio-sink node.name = "%s" media.class = Audio/Sink '
        'audio.position = [ FL FR ] priority.session = %d priority.driver = %d } }')
w("/conf/pipewire/pipewire.conf.d/10.conf", "context.objects = [ %s %s ]" % (SINK % (SPEAKER, 1000, 1000), SINK % ("bluez_output.buds", 2000, 2000)))
w("/conf/wireplumber/wireplumber.conf.d/05.conf", "wireplumber.profiles = { main = { " + ", ".join(k + " = disabled" for k in (
    "monitor.alsa", "monitor.alsa-midi", "monitor.bluez", "monitor.bluez-midi", "monitor.v4l2", "monitor.libcamera", "support.dbus",
    "support.reserve-device", "monitor.bluez.seat-monitoring", "support.portal-permissionstore")) + " } }")
# the phone's volume roles: a stream that follows the default output goes through the Media volume
w("/conf/wireplumber/wireplumber.conf.d/60.conf", """
wireplumber.profiles = { main = { policy.linking.role-based.loopbacks = required } }
wireplumber.settings = { node.stream.default-media-role = "Multimedia" }
wireplumber.components = [
  { type = virtual, provides = policy.linking.role-based.loopbacks, requires = [ role.media ] }
  { name = libpipewire-module-loopback, type = pw-module-client, provides = role.media, requires = [ support.client-context ]
    arguments = {
      node.name = "role.media"
      capture.props = { node.name = "role.media", media.class = Audio/Sink, audio.position = [ FL, FR ], policy.role-based.target = true
        device.intended-roles = [ "Music", "Multimedia" ], policy.role-based.priority = 10
        policy.role-based.action.same-priority = "mix", policy.role-based.action.lower-priority = "mix" }
      playback.props = { node.name = "role.media.out", node.passive = true, media.role = "Loopback" }
    } }
]
""")
w("/bin/omarchy-shell", "#!/bin/sh\necho \"$@\" >>%s/shell\n" % t, 0o755)
w("/bin/sudo", "#!/bin/sh\nexit 1\n", 0o755)
w("/bin/gsettings", "#!/bin/sh\ncat %s/conf/feedbackd-profile\n" % t, 0o755)
w("/conf/feedbackd-profile", "'full'\n")
# the card: stays until it is interrupted, or its button is pressed (the file press)
w("/bin/notify-send", "#!/bin/sh\necho \"$@\" >>%s/cards\ntrap 'exit 0' INT TERM\nwhile [ ! -e %s/press ]; do sleep .1; done\necho stop\n" % (t, t), 0o755)
os.makedirs(t + "/run", 0o700, exist_ok=True)
kids, n, bad = [], 0, 0


def ok(good, what):
    global n, bad
    n += 1
    bad += not good
    print(("ok" if good else "not ok") + f" {n} - {what}", flush=True)


def wait(fn, secs=8):
    end = time.time() + secs
    while time.time() < end:
        if v := fn():
            return v
        time.sleep(.1)
    return None


def out(*a):
    return subprocess.run(a, capture_output=True, text=True).stdout


def nodes():
    try:
        return json.loads(out("pw-dump"))
    except ValueError:
        return []


def number(name):
    return next((str(o["id"]) for o in nodes() if ((o.get("info") or {}).get("props") or {}).get("node.name") == name), None)


def heard_from():
    """the outputs pw-play is linked to"""
    objs = nodes()
    p = {o["id"]: o["info"]["props"] for o in objs if o.get("type") == "PipeWire:Interface:Node"}
    return {p.get(o["info"]["input-node-id"], {}).get("node.name") for o in objs if o.get("type") == "PipeWire:Interface:Link"
            and p.get(o["info"]["output-node-id"], {}).get("application.name") == "pw-play"}


def ring():
    p = subprocess.Popen([sys.executable, LOST, "ring-run", "--seconds", "30", "--volume", "0.4"])
    kids.append(p)
    return p


try:
    for prog in ("pipewire", "wireplumber"):
        kids.append(subprocess.Popen([prog], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        time.sleep(.5)
    s = wait(lambda: number(SPEAKER))
    wait(lambda: "Volume" in out("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"))
    subprocess.run(["wpctl", "set-default", number("bluez_output.buds")])
    subprocess.run(["wpctl", "set-volume", s, "0.05"])
    subprocess.run(["wpctl", "set-mute", s, "1"])
    p = ring()
    ok(wait(lambda: heard_from() == {SPEAKER}), "it rings from the phone's speaker, not from the earphones")
    ok(out("wpctl", "get-volume", s).strip() == "Volume: 0.40", "a muted speaker is switched on, at the asked volume")
    d = json.load(open(t + "/run/omamobile-alarm.json"))
    ok(d["pid"] == p.pid and d["label"] == "Find my phone" and time.time() < d["until"] < time.time() + 13, "the lock screen is told, for a few seconds at a time")
    ok("-a" not in open(t + "/cards").read().split(), "its card passes Do not disturb")
    w("/run/omamobile-alarm-answer.%d" % p.pid, "snooze")
    ok(wait(lambda: p.poll() is not None, 5), "the lock screen's button ends it")
    ok(out("wpctl", "get-volume", s).strip() == "Volume: 0.05 [MUTED]", "the speaker is as it was")
    ok(not [f for f in os.listdir(t + "/run") if f.startswith("omamobile-alarm")], "nothing says any more that it rings")
    p = ring()
    wait(heard_from)
    w("/press", "")
    ok(wait(lambda: p.poll() is not None, 5), "the card's button ends it")
    os.remove(t + "/press")
    subprocess.run(["wpctl", "set-default", s])
    wait(lambda: SPEAKER in out("wpctl", "inspect", "@DEFAULT_AUDIO_SINK@"))
    p = ring()
    wait(heard_from)
    seen = set()
    for _ in range(25):
        seen |= heard_from()
        time.sleep(.1)
    ok(seen == {SPEAKER}, "with the speaker as the default output too it passes the Media volume by (%s)" % ", ".join(sorted(map(str, seen))))
    p.send_signal(signal.SIGTERM)
    p.wait(5)
    alarm = {"pid": os.getpid(), "id": "a", "label": "Work", "at": "07:00", "until": time.time() + 60}
    w("/run/omamobile-alarm.json", json.dumps(alarm))
    p = ring()
    wait(heard_from)
    p.send_signal(signal.SIGTERM)
    ok(wait(lambda: p.poll() is not None, 5) and json.load(open(t + "/run/omamobile-alarm.json")) == alarm, "an alarm that rings too keeps its buttons")
    os.remove(t + "/run/omamobile-alarm.json")
    for label, profile, dnd in (
        ("silent mode", "'silent'\n", False),
        ("vibrate mode", "'quiet'\n", False),
        ("Do not disturb enabled (with silent slider)", "'silent'\n", True),
    ):
        w("/conf/feedbackd-profile", profile)
        dnd_file = t + "/state/omarchy/toggles/do-not-disturb"
        if dnd:
            w("/state/omarchy/toggles/do-not-disturb", "1\n")
        elif os.path.exists(dnd_file):
            os.remove(dnd_file)
        if os.path.exists(t + "/cards"):
            os.remove(t + "/cards")
        subprocess.run(["wpctl", "set-default", number("bluez_output.buds")])
        subprocess.run(["wpctl", "set-volume", s, "0.00"])
        subprocess.run(["wpctl", "set-mute", s, "1"])
        p = ring()
        heard = wait(lambda: heard_from() == {SPEAKER})
        vol_ok = out("wpctl", "get-volume", s).strip() == "Volume: 0.40"
        card_ok = wait(lambda: os.path.exists(t + "/cards"), 5) and (
            "-u critical" in open(t + "/cards").read() and "-a" not in open(t + "/cards").read().split()
        )
        p.send_signal(signal.SIGTERM)
        p.wait(5)
        restored = out("wpctl", "get-volume", s).strip() == "Volume: 0.00 [MUTED]"
        kept = open(t + "/conf/feedbackd-profile").read() == profile and (os.path.exists(dnd_file) == dnd)
        ok(bool(heard and vol_ok and card_ok and restored and kept),
           f"always rings in {label} (speaker, vol=0.40, critical card, state restored)")

    # Regression #118 (1): cmd_lock must omit -a so critical Lost phone bypasses Do not disturb.
    w("/bin/omarchy-shell", "#!/bin/sh\necho \"$@\" >>%s/shell\nif [ \"$1\" = lock ] && [ \"$2\" = isLocked ]; then echo true; fi\n" % t, 0o755)
    w("/bin/notify-send", "#!/bin/sh\nprintf '%%s\\n' \"$@\" >%s/lock-args\nexit 0\n" % t, 0o755)
    for f in ("/cards", "/shell", "/lock-args"):
        if os.path.exists(t + f):
            os.remove(t + f)
    r = subprocess.run([sys.executable, LOST, "lock", "--message", "Call owner"], capture_output=True, text=True)
    lock_args = open(t + "/lock-args").read().splitlines() if os.path.exists(t + "/lock-args") else []
    ok(r.returncode == 0 and lock_args == ["-u", "critical", "-h", "boolean:resident:true", "Lost phone", "Call owner"],
       f"lock message omits -a and sends critical resident notification to bypass DND ({lock_args})")
    # Restore waiting mock notify-send for subsequent ring-run test.
    w("/bin/notify-send", "#!/bin/sh\necho \"$@\" >>%s/cards\ntrap 'exit 0' INT TERM\nwhile [ ! -e %s/press ]; do sleep .1; done\necho stop\n" % (t, t), 0o755)

    # Regression #118 (2): stopping a ring forgets matching live + history keys (4.5), not dismiss.
    for f in ("/cards", "/shell"):
        if os.path.exists(t + f):
            os.remove(t + f)
    w("/state/omarchy/notifications/live.json", json.dumps([
        {"key": "nLiveRing1", "summary": "Find my phone"},
    ]))
    w("/state/omarchy/notifications/history.json", json.dumps([
        {"key": "nOldRing1", "summary": "Find my phone"},
        {"key": "nKeepLost1", "summary": "Lost phone"},
        {"key": "../bad", "summary": "Find my phone"},
    ]))
    p = ring()
    wait(heard_from)
    p.send_signal(signal.SIGTERM)
    p.wait(5)
    shell_log = open(t + "/shell").read().splitlines() if os.path.exists(t + "/shell") else []
    ok("notifications forget nLiveRing1" in shell_log
       and "notifications forget nOldRing1" in shell_log
       and not any("notifications dismiss" in l for l in shell_log)
       and not any("nKeepLost1" in l for l in shell_log)
       and not any("../bad" in l for l in shell_log),
       "ring stop forgets matching 4.5 live+history keys without dismiss or touching other cards")

    # Regression #118 (2b): cmd_stop also forgets stale cards when unit is stopped.
    w("/bin/systemctl", "#!/bin/sh\nexit 0\n", 0o755)
    if os.path.exists(t + "/shell"):
        os.remove(t + "/shell")
    r = subprocess.run([sys.executable, LOST, "stop"], capture_output=True, text=True)
    shell_log = open(t + "/shell").read().splitlines() if os.path.exists(t + "/shell") else []
    ok(r.returncode == 0
       and "notifications forget nLiveRing1" in shell_log
       and "notifications forget nOldRing1" in shell_log
       and not any("nKeepLost1" in l for l in shell_log),
       "stop command also forgets stale 4.5 Find my phone cards")

    # Regression #118 (2c): legacy 4.0.6 per-file notification store forgets matching filename.
    shutil.rmtree(t + "/state/omarchy/notifications", ignore_errors=True)
    w("/state/omarchy/notifications/history/1700-1.json", json.dumps({"summary": "Find my phone"}))
    w("/state/omarchy/notifications/history/1700-2.json", json.dumps({"summary": "Lost phone"}))
    w("/state/omarchy/notifications/history/bad-name.json", json.dumps({"summary": "Find my phone"}))
    if os.path.exists(t + "/shell"):
        os.remove(t + "/shell")
    r = subprocess.run([sys.executable, LOST, "stop"], capture_output=True, text=True)
    shell_log = open(t + "/shell").read().splitlines() if os.path.exists(t + "/shell") else []
    ok(r.returncode == 0
       and shell_log == ["notifications forget 1700-1.json"],
       "stop command forgets matching legacy 4.0.6 notification file only")
finally:
    for k in reversed(kids):
        k.poll() is None and k.terminate()
    for k in kids:
        k.wait(5)
    shutil.rmtree(t, ignore_errors=True)
print(f"1..{n}")
sys.exit(bool(bad))
