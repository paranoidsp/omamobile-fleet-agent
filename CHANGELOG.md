# Changelog: phone health and user settings sync

What changes for someone using the phone, newest first. A version is what `pacman -Q` shows (without the
final `-1`). Features raise the middle number, fixes the last.

## 0.4.15 (unreleased)

- `omamobile-profile describe NAME` says what a profile does besides settings (test unlock, system files, files in your
  home, whether switching asks for your password). It changes nothing. Settings shows it on a profile's page.

## 0.4.14 (unreleased)

- Examples in the programs' help name a made-up phone.

## 0.4.12 (unreleased)

- On a newly set up phone the health snapshots are off until you switch them on. A phone that already had them keeps them.

## 0.4.10 (2026-12-29)

- Find my phone rings until Stop is pressed (a day at most), and the phone stays awake while it rings. Before, it stopped by itself after 30 seconds.

## 0.4.9 (unreleased)

- Each settings profile keeps its own home screen: pinned apps and pages are put away when a profile is left and come back with it.

## 0.4.8 (2026-12-28)

- On a slow connection the check for updates no longer shows up as a failed service; the last count is kept.

## 0.4.7 (2026-12-28)

- A lost-phone lock message now shows on the lock screen even with Do not disturb turned on.
- Stopping Find my phone removes its card from the lock screen instead of leaving old ones behind.

## 0.4.6 (2026-12-24)

- Ringing a lost phone is loud whatever the alert slider, Do not disturb and the volumes say, and it comes from the
  phone's own speaker even with earphones connected. The buttons on the lock screen, a Stop button on the notification
  and the volume keys end it.

## 0.4.5 (2026-12-21)

- The health report covers calls, texts and how long mobile data took to come up.

## 0.4.4 (2026-12-21)

- Checking for updates while offline no longer counts as an error.

## 0.4.3 (2026-12-20)

- Switching profiles asks for the password with a clear question.

## 0.4.2 (2026-12-20)

- Settings is told when a profile switch did not fully apply.

## 0.4.1 (2026-12-20)

- Settings can switch profiles. A lost phone can show a message sent to it.

## 0.4.0 (2026-12-20)

- Profiles: one set of settings for the lab and one for carrying the phone. A lost phone can be located, rung and locked.

## 0.3.0 (2026-12-19)

- The health report covers how long the phone takes to start and whether sound came up.

## 0.2.0 (2026-12-19)

- Personal settings can differ per phone.

## 0.1.0 (2026-12-19)

- Reports the phone's health to the computer that looks after it, and keeps personal settings in sync.
