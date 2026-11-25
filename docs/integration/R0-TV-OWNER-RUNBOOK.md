# R0 TV owner runbook and go-live checklist

**This document authorizes nothing live.** It is the owner runbook and the go-live checklist for the R0 TV read-only slice (spec table row R0-PR4). Going live still needs a separate, explicit **first live session yes** from the owner (spec section 11, and section 6.8 below). Until that sign-off, do not leave the automation on as a trial, do not put a real key or entity id in the repository, and do not collect household recordings.

**Who this is for.** The owner, on a phone or a Mac, without assuming developer habits. Commands you can paste are in boxes. Placeholders are in angle brackets. If a step is unclear, stop and ask; do not improvise around a security step.

**Defaults already chosen.** On 2026-11-18 the owner said the recommended defaults are OK for setup choices C1 to C14 (spec section 10). Source, verbatim: "Ben's words relayed by Grok Bot, Nov 18 2026 1:45 PM CT (relayed, not seen directly by GUPPI Lead)" That covers those 14 choices only. The C14 gate exception still has to be recorded in the owner's own words, dated, as a one-file pull request to the gate file under Path A (PR #32, if the owner approves it): an agent opens it quoting his words verbatim with their cited source (`owner_words_source`), and only the owner approves and merges it. The owner never pushes to that branch or opens it himself. Until Path A is on `main`, no entry is recorded. No pre-written sentence is provided to paste (see the gate-exception phone guide).

Companion: [`R0-TV-READONLY-SPEC.md`](R0-TV-READONLY-SPEC.md). If this runbook and the spec disagree, the spec wins, and the mismatch should be fixed before go-live.

## Start here

There are **two** owner yeses, and they are not the same:

1. **Setup yes** (section 6.7). This is the first yes. It authorizes generating keys, attaching the host-only network, installing the sender on the VM, writing local config (never in the repo), running the live checks, taking **one first test reading**, and running the kill drills. It is not go-live.
2. **First live session yes** (section 6.8). This is the go-live sign-off. Give it only after the setup yes, after the household notice has been shared, and after every live check and drill (including `lsof`) has been run and logged. Until this yes, do not leave the automation on, and do not treat answers as a live trial.

Do the work in this order. Do not skip ahead.

1. Read this runbook and the household notice (section 5). **Do not send the notice yet** — section 3 (exclusions) is not done, so the folder is not yet excluded from backup and sync.
2. Tick section 6 through 6.3 (merged PRs, choices, the gate exception). That is not either yes.
3. Give the **setup yes** (section 6.7) when you are ready to install and test.
4. After that yes, do sections 1, 2 and 3 (keys, network, exclusions, install). Check 2.3 A and B **before** you type any address into a config file.
5. Then share the household notice and record consent (section 5 and 6.4).
6. Then do the remaining live checks and drills in section 6.5, and fill the drill log (section 4.5). `lsof` and the drills sit here — after the setup yes, before the first live session yes.
7. Give the **first live session yes** (section 6.8) only when every box, including drills and `lsof`, is honestly ticked. Anything short of that (a merged PR, a passing test, this checklist left in the repo, or "defaults OK") is not go-live.

When you do run the steps, work on the Mac for keys and VirtualBox, and on your phone for Home Assistant toggles and GitHub if you want. Never paste a key, a signature, a real address, or a real entity id into chat, email, Notes, a pull request, or the repo.

## Placeholders (use these; never commit the real values)

| Placeholder | What it stands for | Where the real value lives |
|---|---|---|
| `<ENTITY_ID>` | The one Cast media-player entity in Home Assistant | HA config on the VM, and the receiver config on the Mac. The repo and tests use `media_player.example_tv` only. |
| `<HA_VM_NAME>` | The VirtualBox name of the Home Assistant VM | Your VirtualBox window |
| `<HOST_ONLY_IF>` | The VirtualBox host-only adapter or host-only network name | VirtualBox, on the Mac |
| `<HOST_ONLY_ADDRESS>` | The Mac's address on that host-only adapter | VirtualBox / the Mac. Not a LAN or Wi-Fi address. |
| `<MAC_WIFI_ADDRESS>` | The Mac's address on the home Wi-Fi (or Ethernet) | System Settings → Network, or `ifconfig` on the Mac. Used only for the phone test. |
| `<RECEIVER_PORT>` | The local port the receiver listens on | Receiver config on the Mac |
| `<HA_SSH_HOST>` | The SSH add-on host you already use for the VM, if any | Your SSH add-on. Not committed. |
| `<START_DATE>` | Trial start date, `YYYY-MM-DD`, America/Chicago | The trial folder name |
| `<TRIAL_END>` | Trial end date (default: 14 days after the first live session), America/Chicago | The gate exception and this checklist |
| `<ERASE_DATE>` | Seven days after `<TRIAL_END>`, America/Chicago | Written down at trial end (section 4.4) |

Trial folder: `~/guppi-r0/trial-<START_DATE>/` (mode 700).
Mac key: `~/guppi-r0/receiver.key` (mode 600).
One-file copy folder (temporary): `~/guppi-r0/keycopy/` (mode 700; only `r0.key` inside; removed as soon as the copy is checked).
HA files, all under `/config/guppi_r0/`: `r0.key` (mode 600), `config.json` (mode 600), `seq.json` (the counter), `push.py`, and the YAML you install from the merged repo (placeholders replaced only on the VM).

**VirtualBox version these commands were written for: VirtualBox 7.x on macOS.** Version 7 has both classic host-only *adapters* (`hostonlyifs`, machine keys `nicN=hostonly` and `hostonlyadapterN`) and newer host-only *networks* (`hostonlynets`, machine keys that may appear as `nicN=hostonlynetwork` and `host-only-netN` / `hostonly-networkN`). Run the list commands for both. If your version is not 7.x, stop and match the key names your `VBoxManage showvminfo --machinereadable` actually prints before continuing.

---

## 1. Key generation on the Mac and in Home Assistant

The two sides share one 32-byte random key. The sender on HA signs with it; the receiver on the Mac checks the signature. The key is never in `secrets.yaml`, a template, a chat, a pull request, or the repo.

Do this only after the **setup yes** (section 6.7), on the Mac, with no one screen-sharing or filming the terminal.

### 1.1 Create the folder and the Mac key

Paste, one block at a time, in Terminal on the Mac:

```bash
mkdir -p "$HOME/guppi-r0"
chmod 700 "$HOME/guppi-r0"
python3 -c "import os; p=os.path.expanduser('~/guppi-r0/receiver.key'); os.umask(0o077); open(p,'wb').write(os.urandom(32)); os.chmod(p, 0o600)"
ls -l "$HOME/guppi-r0/receiver.key"
```

You should see a 32-byte file with mode `-rw-------` (`600`). If the command prints anything other than the `ls` line, stop. Do not `cat`, `hexdump`, or otherwise display the key.

### 1.2 Copy that same file into the HA VM (do not type it)

Use this one path. Share only the one-file folder `~/guppi-r0/keycopy/`. Do not share all of `~/guppi-r0`. Do not paste the key into the HA UI, a browser, a text box, or a message.

**Home Assistant OS does not officially include VirtualBox Guest Additions, so a VirtualBox shared folder often does not appear.** The path below uses an add-on upload (SSH, Samba, or File Editor). If you try a VirtualBox shared folder and the mount is missing, stop. Do not improvise. Come back to the add-on upload.

**Step 1 — make the one-file folder on the Mac**

```bash
mkdir -p "$HOME/guppi-r0/keycopy"
chmod 700 "$HOME/guppi-r0" "$HOME/guppi-r0/keycopy"
cp "$HOME/guppi-r0/receiver.key" "$HOME/guppi-r0/keycopy/r0.key"
chmod 600 "$HOME/guppi-r0/keycopy/r0.key"
ls -l "$HOME/guppi-r0/keycopy"
```

**Pass:** that folder contains only `r0.key`, mode `600`, 32 bytes.

**Step 2 — create the destination on HA first**

Use the **SSH add-on**. That is a real shell in the Home Assistant container, where `/config` is this instance's config. The VM console on Home Assistant OS opens the `ha` CLI, not a shell; do not try to paste these commands there.

```bash
mkdir -p /config/guppi_r0
chmod 700 /config/guppi_r0
```

**Step 3 — upload the file, never paste its bytes**

Pick one:

- **Samba add-on:** share `/config`. From the Mac, copy `$HOME/guppi-r0/keycopy/r0.key` into the share's `guppi_r0/` folder. Do not open the file in a text editor.
- **File Editor add-on:** use the add-on's **Upload** action into `/config/guppi_r0/`. Do not open the key in the editor.
- **scp from the Mac,** if the SSH add-on is already on:

```bash
scp "$HOME/guppi-r0/keycopy/r0.key" "<HA_SSH_HOST>:/config/guppi_r0/r0.key"
```

Then, still in the SSH add-on:

```bash
chmod 600 /config/guppi_r0/r0.key
ls -l /config/guppi_r0/r0.key
```

**Pass:** a 32-byte file at `/config/guppi_r0/r0.key` with mode `600`.

**Step 4 — compare fingerprints, never the key**

On the Mac:

```bash
python3 -c "import hashlib, pathlib; p=pathlib.Path.home()/'guppi-r0'/'receiver.key'; print(hashlib.sha256(p.read_bytes()).hexdigest()[:8])"
```

On HA (SSH add-on):

```bash
python3 -c "import hashlib, pathlib; p=pathlib.Path('/config/guppi_r0/r0.key'); print(hashlib.sha256(p.read_bytes()).hexdigest()[:8])"
```

Each command prints eight hex characters. Compare them by eye. **Pass:** they are the same. **Fail:** they differ — stop, delete the HA copy, and start 1.2 again. Never `cat`, `hexdump`, or print the key to compare it.

**Step 5 — remove the one-file folder and check it is gone**

On the Mac:

```bash
rm -f "$HOME/guppi-r0/keycopy/r0.key"
rmdir "$HOME/guppi-r0/keycopy"
ls "$HOME/guppi-r0/keycopy"
```

**Pass:** `ls` says there is no such file or directory. Leave only `~/guppi-r0/receiver.key` on the Mac and `/config/guppi_r0/r0.key` on HA. If you added a Samba share only for this copy, turn that share off (or unmount it) once the fingerprint matches.

**If you used a VirtualBox shared folder instead** (only if the add-on path was unavailable *and* the mount actually appeared): share only `$HOME/guppi-r0/keycopy`, read-only required, only while you copy. After the fingerprint matches, remove that shared folder in VirtualBox and confirm it is gone:

```bash
VBoxManage showvminfo "<HA_VM_NAME>" --machinereadable | grep -i sharedfolder
```

**Pass:** no line names `keycopy`. Then do Step 5 on the Mac as well. If the shared folder never appeared inside the VM, remove it from VirtualBox and go back to the add-on upload. Do not paste the key.

### 1.3 Receiver and sender config files (still no secrets in the repo)

Do section 2.3 checks A and B **before** you type any address into these files. Put only the host-only address those checks printed, never a Wi-Fi or LAN address, and never `0.0.0.0`.

On the Mac, in the trial folder (create it at this setup step, mode 700), the receiver config names `<HOST_ONLY_ADDRESS>`, `<RECEIVER_PORT>`, and `<ENTITY_ID>`. Mode 600. That file stays on the Mac.

On HA, `/config/guppi_r0/config.json` names the receiver URL on the host-only network (`http://<HOST_ONLY_ADDRESS>:<RECEIVER_PORT>/...` as the merged sender docs specify) and `<ENTITY_ID>`. Mode 600. That file stays on the VM.

The automation YAML in the repo keeps `media_player.example_tv`. When you install it on the VM (section 1.5), replace that placeholder with `<ENTITY_ID>` only in the live copy. Do not commit the live copy.

Until the merged receiver (R0-PR2) itself checks that the bind address is a real VirtualBox host-only interface, and not only "the address in the config file," checks 2.3 A and B are the proof. Do not skip them.

### 1.4 Rotate the key

Generate a fresh key the same way, copy it to both sides, and retire the old files, at all of these times:

- the end of the 14-day trial
- after any HA backup is shared or restored somewhere else
- after any automation trace, HA log, or receiver log is shared
- if you think the key was displayed or copied into chat

Until both sides have the new key, pushes will fail the signature check. That is expected. If a drill left `/config/guppi_r0/r0.key.aside` behind, delete that leftover (section 4.4) so it is not a second copy of a retired key.

### 1.5 Install `push.py`, the YAML, and the `shell_command`

Do this only after the setup yes, on the VM, from the merged R0-PR1 tree (or the `main` tree once that PR is merged). The repo paths to copy are `src/guppi/r0/ha/push.py` and `src/guppi/r0/ha/guppi_r0_package.yaml`. If those paths are not on `main` yet, stop and wait for R0-PR1 to merge; do not invent substitutes.

On your Mac, with a checkout of the merged tree, the files are already in the repo. Upload them the same way you uploaded the key (add-on upload or `scp`; never paste file contents into chat). Destination: `/config/guppi_r0/`.

**Checked steps (tick as you go):**

- [ ] I copied `push.py` to `/config/guppi_r0/push.py` and did not edit it on the VM except as the merged sender docs require.
- [ ] I copied the package YAML to a live HA config file (for example `/config/guppi_r0/guppi_r0_package.yaml`, included from `configuration.yaml` as the sender docs specify).
- [ ] **I replaced the placeholder `media_player.example_tv` with `<ENTITY_ID>` only in the live copy on the VM.** I did not change, commit, or push any file in the git repository.
- [ ] The live YAML defines the two `shell_command` entries (`guppi_r0_change` and `guppi_r0_heartbeat`) exactly as the merged package does, still with no `data:` variables and no `response_variable` on the live commands.
- [ ] I restarted Home Assistant (or reloaded the YAML the sender docs allow) so the `shell_command` entities exist.
- [ ] I confirmed in Settings → Automations & scenes that **GUPPI R0: push TV media state (read-only)** exists, and I left it **off** until the first test reading in section 6.5.
- [ ] No real entity id, address, or key is in any file that will be committed.

Adding a `shell_command` on a phone: in the File Editor (or Samba), edit only the live YAML on the VM, then restart or reload as above. If the new command does not appear, stop; do not paste commands into Developer tools as a workaround for a missing YAML install.

---

## 2. Host-only network setup and checks

The receiver listens only on the VirtualBox host-only interface. No other VM may be on that network. No TLS is used under those conditions (C2, C3). The Mac's Wi-Fi or LAN address is never the bind address.

### 2.1 Create or pick the host-only network

On the Mac, in Terminal (VirtualBox 7.x; see the version note under Placeholders):

```bash
VBoxManage --version
VBoxManage list hostonlyifs
VBoxManage list hostonlynets
```

If there is already a host-only adapter or host-only network, reuse it only if the checks in 2.3 pass. If you need one, use VirtualBox: **File → Tools → Network Manager → Host-only Networks → Add**. Write down the adapter or network name and the Mac's address on it privately, as `<HOST_ONLY_IF>` and `<HOST_ONLY_ADDRESS>`. Also write down the Mac's Wi-Fi (or Ethernet) address as `<MAC_WIFI_ADDRESS>`. Do not put those values in the repo or in a chat.

### 2.2 Attach only the HA VM

1. Shut the HA VM down if VirtualBox requires that to change adapters.
2. VM **Settings → Network**: one adapter is **Host-only Adapter** (or **Host-only Network** on VirtualBox 7), name `<HOST_ONLY_IF>`.
3. A second adapter may stay NAT so the VM can update Home Assistant. That is fine. The GUPPI receiver still binds only to `<HOST_ONLY_ADDRESS>` on the Mac, and HA must push to that address, not to a LAN address.
4. Save and start the VM.

### 2.3 Checks (A and B before any config is typed; C after the receiver can be started)

**A. List every VM's attachments.** Replace the example names with what `VBoxManage list vms` prints, or run this as is:

```bash
VBoxManage list vms
VBoxManage list hostonlyifs
VBoxManage list hostonlynets
VBoxManage list runningvms
```

For each VM name you see, including the HA VM:

```bash
VBoxManage showvminfo "<HA_VM_NAME>" --machinereadable | grep -Ei '^(name=|nic[0-9]+=|hostonlyadapter[0-9]+=|host-only-net[0-9]+=|hostonly-network[0-9]+=)'
```

Repeat for every other VM. Look at both the classic keys (`nicN=hostonly`, `hostonlyadapterN`) and the VirtualBox 7 host-only-network keys (`nicN=hostonlynetwork`, `host-only-netN` / `hostonly-networkN`).

**If the HA VM itself shows no host-only line, stop.** A silent empty grep is not a pass. Fix the adapter in section 2.2 and run this check again.

**Pass:** exactly one VM (the HA VM) has a host-only adapter or host-only network equal to `<HOST_ONLY_IF>`. Any second VM on that same name is a fail: detach it before continuing.

**B. The Mac's address is the host-only one, not Wi-Fi. Do this before typing the receiver or sender config.** `VBoxManage list hostonlyifs` (and, if you used a host-only *network*, `VBoxManage list hostonlynets`) shows the Mac's address on `<HOST_ONLY_IF>`. That value is `<HOST_ONLY_ADDRESS>`. Confirm it is not the address of the Mac's Wi-Fi or Ethernet (System Settings → Network, or `ifconfig` on the Mac). Write the Wi-Fi or Ethernet address down as `<MAC_WIFI_ADDRESS>`. **Pass:** they differ, and you will put only the host-only address in the receiver config. Also confirm `<HOST_ONLY_ADDRESS>` is the address of a real VirtualBox host-only interface or host-only network on this Mac, not an address you typed from memory.

**C. Isolation assumption (spec 3.4).** The spec assumes a host-only network reaches only the host and VMs on it. Your concrete checks:

1. The adapter type in VirtualBox is **Host-only** (or Host-only Network), not Bridged, NAT, or NAT Network.
2. Check A passed (one VM only) and check B passed (address is the real host-only one).
3. After the receiver is running (only after the setup yes, and only for this check and the drills): on the Mac, confirm it is listening on `<HOST_ONLY_ADDRESS>:<RECEIVER_PORT>` and not on `0.0.0.0` or on the Wi-Fi address. A typical command (the merged receiver docs may give an exact one):

```bash
lsof -nP -iTCP:<RECEIVER_PORT> -sTCP:LISTEN
```

**Pass:** the listen address is `<HOST_ONLY_ADDRESS>`, never `*:port` or `0.0.0.0`. If you are not sure how to read the line, stop and ask; a misread is not a pass.

4. **Phone test, from a phone on the home Wi-Fi.** First try the Mac's **Wi-Fi** address, which the phone can actually reach:

   Open `http://<MAC_WIFI_ADDRESS>:<RECEIVER_PORT>/`.

   **Pass:** it does not connect. If it does connect, stop. Do not go live. The receiver is reachable on the LAN, which means it is not bound only to the host-only address.

   Then, as a second line, also try the host-only address: `http://<HOST_ONLY_ADDRESS>:<RECEIVER_PORT>/`. A phone on Wi-Fi usually has no route to a VirtualBox host-only subnet, so "does not connect" here does **not** prove isolation by itself — that is why the Wi-Fi-address try comes first. If the host-only try *does* connect from the phone, stop.

---

## 3. Exclusions: backups, sync, Spotlight, snapshots, traces

Retention (C5): inbox 48 hours; the trial database is deleted 7 days after trial end; no backups or cloud sync of the trial folder. Purge runs when GUPPI starts and on each append, so a sleeping Mac cannot keep data past the limit by more than the time until the next start.

### 3.1 Put the trial folder in the right place

Create it on the Mac's local disk, not on the Desktop or in Documents if those folders sync to iCloud, and not inside Dropbox, Google Drive, or similar.

```bash
mkdir -p "$HOME/guppi-r0/trial-<START_DATE>"
chmod 700 "$HOME/guppi-r0" "$HOME/guppi-r0/trial-<START_DATE>"
```

Use the real start date in the folder name, not the placeholder, only on your Mac.

### 3.2 Time Machine

```bash
tmutil addexclusion -p "$HOME/guppi-r0"
tmutil isexcluded "$HOME/guppi-r0"
```

**Pass:** `tmutil isexcluded` reports the path as excluded. You can also add `~/guppi-r0` under System Settings → General → Time Machine → Options.

### 3.3 Spotlight

```bash
touch "$HOME/guppi-r0/.metadata_never_index"
touch "$HOME/guppi-r0/trial-<START_DATE>/.metadata_never_index"
```

**Pass:** those two files exist. Spotlight should not index the trial folder.

### 3.4 APFS local snapshots (assumption: snapshots can hold copies)

The spec assumes local snapshots can keep a copy even after a Time Machine exclusion. Your concrete check, after 3.1–3.3:

```bash
tmutil listlocalsnapshots /
```

If the list is empty, record that and continue. If snapshots exist, mount one read-only and look for the trial folder (this does not restore anything). On recent macOS the snapshot names look like `com.apple.TimeMachine.YYYY-MM-DD-HHMMSS.local`:

```bash
mkdir -p /tmp/guppi-snap-check
# replace the snapshot name with one line from the list above
sudo mount_apfs -s 'com.apple.TimeMachine.YYYY-MM-DD-HHMMSS.local' / /tmp/guppi-snap-check
ls /tmp/guppi-snap-check"$HOME/guppi-r0"
sudo umount /tmp/guppi-snap-check
```

**Pass:** the trial folder is absent from every snapshot you check, or you delete and recreate the trial folder after the exclusion and then confirm a new canary file does not appear in a later snapshot. **Fail:** a snapshot still holds `~/guppi-r0`. Do not go live until that is resolved, or you accept in writing that a snapshot is an extra copy and you will delete those snapshots before the trial.

### 3.5 Cloud sync

**Pass:** `~/guppi-r0` is not under iCloud Drive, Desktop, or Documents (if those sync), and not under any other sync client. If "Desktop and Documents" iCloud is on, keep this folder out of both.

### 3.6 Home Assistant backups and traces (assumption: full backups include `/config`)

**Backups — list every automatic backup, its schedule, and where it goes.** Open Home Assistant → Settings → System → Backups, and also check any add-on, NAS, Home Assistant Cloud, Google Drive, Samba, or other backup integration you have.

For each backup job, write down (privately, not in the repo): the name, whether it is automatic, the schedule, and the destination (this computer, another disk in the house, or off-site / cloud).

- Check whether a full backup includes `/config` (and therefore `/config/guppi_r0/`, the key, the script, and the counter file).
- **If any automatic backup goes off-site or to a cloud or to a computer you do not control, the key is off-site.** Before the first test reading, either exclude `/config/guppi_r0/` from that backup, or do not put the key on the VM until that backup is changed, or plan to rotate the key (section 1.4) after every such backup. Prefer exclusion.
- **If it includes `/config` and stays on-site only** (the spec's assumption, and the C10 default): treat every backup as holding the key. Do not share or off-site-restore a backup without rotating the key afterwards (section 1.4). If your backup settings can exclude `/config/guppi_r0/`, you may do that; then record that the assumption does not hold for your instance, and still rotate after any backup that did include it.

**Traces.** After a test push (only after the setup yes, as part of the first test reading): open the automation's trace: "GUPPI R0: push TV media state (read-only)".

- Traces **may hold:** the action name, the step config (the literal command names), and timing. They can survive a restart. In effect they are a log of when the TV's media state changed enough to trigger a push. They can also be included in a Home Assistant backup.
- Traces **must not hold:** the key, the signed body, or the signature.
- **Pass:** you do not see key bytes, a `v1=` signature, or a JSON body with `guppi.ha-tv-push/2` in the trace. If you do, stop, turn the automation off, and rotate the key.
- Do not share traces or debug logs. If they are shared, rotate the key.

---

## 4. Kill drills (C13)

Three layers, plus a drill that kills while data is still arriving. Kill and erase stay separate; these drills do not erase the trial folder.

Run these only after the **setup yes**, after a first test reading has arrived (so you know the path works before you break it), and **before** the first live session yes. Log every drill in section 4.5. If a drill is interrupted, clean up before you continue (especially `r0.key.aside`).

| Id | What you do | What must happen |
|---|---|---|
| **K1** | Turn off the HA automation (one toggle) | Nothing new is sent |
| **K2** | Create any entry named `KILL` in the trial folder (file, folder, symlink, even unreadable), or run `r0 stop` once that command ships | Within 5 seconds the receiver drops every body and exits; the adapter stops reading; answers say "R0 is stopped by the owner; no current reading" — never the last reading as if it were still current. An error just checking the folder also counts as killed. |
| **K3** | Delete or move `/config/guppi_r0/r0.key` or `~/guppi-r0/receiver.key` (do not display the file) | The sender exits without sending, or every body fails the signature check; the receiver refuses to start without a key |

Run **K1, then K2, then K3 once during the setup session** (after the setup yes, after a first test reading, and before the first live session yes), and **the same three once at the end of the first live session** (after that session has started; those end-of-session drills are not required before the first live session yes). Also run **kill-while-ingesting** once (K2 during a burst). At **trial end** (section 4.4), run them again. Restore after each drill unless you intend to stay stopped. If a drill fails, stay stopped (leave K1 off) and do not trust answers until it is fixed.

The exact answer wording and the `r0 stop` / `r0 erase-trial` commands come from the merged receiver and adapter (R0-PR2, R0-PR3). Until those merge, treat this section as the script you will follow, not as a drill you can run today. "Ask GUPPI for the TV status" means whatever asking-path those merged docs name; there is no path to rehearse until then.

### 4.1 Setup session

Do these after the receiver is running, the automation is on, and you have already seen one genuine reading arrive (so you know the path works before you break it).

**K1 — turn the automation off**

1. On your phone, open Home Assistant → Settings → Automations & scenes.
2. Open **GUPPI R0: push TV media state (read-only)** and turn it off.
3. Change the TV's media state (play or pause).
4. **Pass:** GUPPI does not get a new reading. The "last heard" / "since" time does not move. The automation's last-triggered time does not move. When "the command fails," you should also see no new reading.
5. Turn the automation back on. Change the TV state again.
6. **Pass:** a new reading arrives, and "last heard" moves.

**K2 — the KILL entry**

1. On the Mac, in the trial folder, create something named exactly `KILL`. Easiest:

```bash
touch "$HOME/guppi-r0/trial-<START_DATE>/KILL"
```

   A folder named `KILL` is also valid. If `r0 stop` is installed, that is an equivalent way to do the same thing.

2. Watch the clock. Within 5 seconds, ask GUPPI for the TV status (or refresh the answer), using the asking-path in the merged receiver docs.
3. **Pass:** the answer is that R0 is stopped by the owner and there is no current reading. It does not still say "playing" or "paused". The receiver process has exited.
4. Remove the `KILL` entry (`rm` the file, or delete the folder) and start the receiver the same way you started it for the session (the merged run instructions will name the command). Start it only after step 3 shows the old receiver process has exited: it stops within about a second (one 0.25 s idle tick, or up to the 1 s deadline of a request in progress). A start while the old process still holds `receiver.lock` refuses with the word `lock`; wait a few seconds and start again. Never delete `receiver.lock` to get past this.
5. **Pass:** a new verified push can become a current reading again.

**K3 — the key**

1. On HA, move the key aside without displaying it:

```bash
mv /config/guppi_r0/r0.key /config/guppi_r0/r0.key.aside
```

2. Trigger a push (play or pause, or wait for a heartbeat).
3. **Pass:** nothing new is accepted as a signed reading. The sender should fail quietly (at most the fixed word `key`, and only in debug logs). If a body still arrives, the receiver must drop it.
4. Move the key back and restore mode 600:

```bash
mv /config/guppi_r0/r0.key.aside /config/guppi_r0/r0.key
chmod 600 /config/guppi_r0/r0.key
```

5. **Pass:** a new reading is accepted again. If you used a *new* key in this drill, both sides must get that same new file (section 1.4).
6. Confirm `/config/guppi_r0/r0.key.aside` is gone (`ls` does not show it). If a drill was interrupted and that file is still there, delete it after the live key is back in place, so it is not a second copy.

### 4.2 End of the first session

These drills happen after the first live session has started. They are not required before the first live session yes in section 6.8.

Repeat 4.1 in the same order: K1, restore; K2, restore; K3, restore, including the `r0.key.aside` cleanup. If the first session is also the end of the trial, continue with section 4.4 instead of restarting the trial.

- [ ] K1, K2, and K3 at the end of the first session, logged, pass (or, if this session is also trial end, section 4.4 is done instead).

### 4.3 Kill while ingesting

1. With the automation on and the receiver running, make a short burst of changes (play, pause, play) so pushes are arriving, or be close to a 5-minute heartbeat.
2. While a push is expected, create the `KILL` entry the same way as in 4.1 K2.
3. **Pass, all three:**
   - answers say stopped, with no current reading, within 5 seconds
   - the last reading is not still shown as current
   - no new inbox record is written after the `KILL` entry appears (check the inbox file's timestamp or size; it should not grow after the kill)
4. Remove `KILL` and restart the receiver only when you are ready to continue the session, and only after the old receiver process has exited (as in 4.1 K2 step 4: a start that refuses with `lock` means the old one has not exited yet; wait a few seconds and start again, and never delete `receiver.lock`).

### 4.4 Trial end (C6)

On `<TRIAL_END>` (default: 14 days after the first live session), stop, run the drills, and decide. Do not skip this if you already ran drills on day one.

1. Leave the automation off when you are done (K1).
2. Run K1, K2, and K3 again, and log them in section 4.5 as "trial end."
3. Delete any leftover `/config/guppi_r0/r0.key.aside`.
4. Rotate or delete the keys on both sides (section 1.4). Deleting both keys is enough if you do not plan a second trial.
5. Write down `<ERASE_DATE>` (seven days after `<TRIAL_END>`, America/Chicago). The trial folder is deleted on or before that date (`r0 erase-trial` once that command ships, or a manual delete of `~/guppi-r0/trial-<START_DATE>/`). Erase is not part of the drill. After `<ERASE_DATE>`, the receiver and adapter must refuse to run.
6. A second trial needs a new owner gate-exception entry, new keys, and a new first-live-session yes. It is not a continuation of this one.

### 4.5 Drill log

Copy this table into a private note (not the repo). Fill a row for every drill you run. A tick without a log line is not a pass.

| Time (America/Chicago) | Drill id (K1 / K2 / K3 / kill-while-ingesting) | When (start of first session / end of first session / trial end) | What I saw | Pass or fail |
|---|---|---|---|---|
|  |  |  |  |  |
|  |  |  |  |  |
|  |  |  |  |  |
|  |  |  |  |  |
|  |  |  |  |  |
|  |  |  |  |  |
|  |  |  |  |  |

---

## 5. Household notice (C11) — copy and share

**Send this only after section 3 is done**, so the exclusions it describes are actually in place. Fill the two dates and your name before you send it. It uses no addresses, keys, or entity ids. Record who was told, when (America/Chicago), and that they agreed. Erasure is file-level: GUPPI cannot forget a single reading inside the trial database; the whole trial folder is what gets deleted.

---

I'm trying a short, optional test of a home helper called GUPPI, for 14 days (from `<START_DATE>` to `<TRIAL_END>`).

Who this involves: everyone who lives in this home, and anyone visiting during the test (guests, sitters, relatives). Children cannot consent the same way as adults; a parent or guardian here speaks for them.

Why: I want to see whether GUPPI can reliably tell whether the living-room TV is playing, paused, or idle, as a first read-only test, with no control of the TV.

What it reads: only whether the living-room TV's media app reports playing, paused, idle, or buffering. It does not read show titles, apps, artwork, volume, or which input is selected. It does not turn the TV on or off, and it does not treat "idle" as "the TV is off." I am the only person who will see GUPPI's answers. No AI agent is meant to see those answers during this test.

What it does not do: it does not control the TV or Home Assistant. It does not send this information to the cloud, to a chat, or to a public repository.

How long data is kept, on my Mac: short push records are removed after 48 hours. The trial's local database is deleted 7 days after the test ends. The files live only in a folder on my Mac that will have been excluded from Time Machine, Spotlight, and cloud sync before the test starts. If I stop the test early, I can delete that folder.

How long data is kept on Home Assistant: Home Assistant keeps automation traces (in effect, a log of when the "push TV media state" automation ran, which is when the TV's media state changed enough to trigger a push), plus a small counter file (a random epoch id and a number that goes up with each push — not a watch history, and not titles, apps, or states). Traces and that counter can survive a restart and can be included in a Home Assistant backup. I will not share those traces. If I ever do, I will replace the key. Those Home Assistant copies are not deleted when I delete the Mac folder; I will handle them at the end of the test.

I can stop the test at any time: by turning that automation off, by dropping a stop file on the Mac, or by removing the key. Anyone in the household can ask me to stop, at any time, for any reason, and I will stop it the same day and delete the trial folder.

---

## 6. Go-live checklist (spec section 11)

This is a separate final sign-off, split in two (section 6.7 and 6.8). Ticking boxes here, merging a PR, or accepting C1–C14 is not go-live. The owner runs the live checks, and only after the setup yes. Real household recordings are not used as fixtures until the owner approves that, separately, and they are anonymized.

### 6.1 Package conditions L1–L12

Each condition from the decision package (section 6) needs evidence in the repo, or a dated owner note that it is met. Status below is as of the runbook PR, against `main` after PR #27 (`4b39b35`). Update the "evidence" column when later PRs merge.

| Id | Condition | Evidence / what you still do |
|---|---|---|
| L1 | A Home Assistant instance exists and its inventory is known | Partly met by the owner report in the package, section 11. Still unreported: HA version, accounts and administrators, remote access, the install type (this runbook assumes Home Assistant OS in VirtualBox), and what else is on the instance. **You:** write those down in a private note (not in the repo if they are sensitive) and confirm the entity is the one Cast media player you intend. |
| L2 | Scope, ownership, principals, sensitivity, external data, hosting, custody, and retention are decided and recorded in the repository | C1–C14 defaults were accepted as "Defaults OK" — source, verbatim: "Ben's words relayed by Grok Bot, Nov 18 2026 1:45 PM CT (relayed, not seen directly by GUPPI Lead)" They are recorded in this runbook and in `docs/STATUS.md` once this PR merges. That is this slice only. |
| L3 | An entry gate is chosen; if Option B, its deviations are accepted in writing | C14 default is Option B plus the scoped gate exception. Option B's recorded deviations (package section 4): FP-M2 deferred; formal FP-M3 security review replaced for this source by the threat model, the boundary tests, and an independent review; stakeholder acceptance narrowed to the owner plus household notice. **You:** the gate exception is still to be recorded in your own words, dated, as a one-file Path A pull request (an agent opens it with your verbatim words and their cited source; you approve and merge it; you never push to it or open it yourself). |
| L4 | The threat model is reviewed, and the threat-boundary requirement is accepted with a chosen pattern | Spec section 7 is the threat model. The chosen pattern is a push from HA through the sender script, so GUPPI never holds an HA token (package Pattern P). **You:** read section 7 and record that you accept it for this trial. |
| L5 | The integration design is approved | The build spec merged as PR #27 (`4b39b35`). **A merge is not approval of the design**, and who merged it does not change that. This runbook is the owner-facing half. **You:** still give a separate first-live-session yes; merging the spec was not that yes, and was not design approval. |
| L6 | The read-only structural guard and the pre-registered fault and revocation cases exist and pass in simulation | Not met until R0-PR1..3 are merged and their tests, including the withheld set in R0-PR3, have been run and reported. |
| L7 | The mapping procedure is defined, with independently known values for the real set | States are closed in spec 1.1. **You:** at go-live, supply independently known values (you watch the TV and name playing / paused / idle / buffering / other) and check GUPPI's wording against them. |
| L8 | Credential custody and the host plan are approved | C1, C2, C10, and sections 1–3 of this runbook. **You:** follow those steps; do not put the key in `secrets.yaml`. |
| L9 | Implemented against recorded fixtures only, with CI and no network | The R0 PRs are required to run offline on synthetic fixtures. **You:** merge them only with CI green. |
| L10 | An independent source review and a mutation run are reported, and you sign off the entry gate | Bedrock red-teamed **revision 1** of the spec only. That revision 2 addresses all 9 must-fixes is **GUPPI Lead's claim, pending Bedrock's re-check** of revision 2. Code review and the mutation run land in R0-PR1..3. **You:** sign off the entry gate after those reports, not before. |
| L11 | Household members are informed and consent is recorded | Section 5. **You:** share the notice after section 3, and record consent, before the first test reading. |
| L12 | You give explicit approval for the first live session, and you run it | Section 6.8. The owner runs the session. No agent connects to HA, the Mac, or the VM. |

### 6.2 Merged and reviewed

- [ ] R0-PR1, R0-PR2, R0-PR3, and R0-PR4 are merged by the owner.
- [ ] The withheld set (WH-01 to WH-15) has been run once on the R0-PR3 head, and every result is reported. Misses are recorded, not repaired into passes.
- [ ] Bedrock's findings on the code PRs are closed or recorded.

### 6.3 Choices and the gate exception

- [ ] C1–C14 remain as the accepted defaults (source cited in 6.1 L2), or any change is written down and dated.
- [ ] The `owner_exceptions` entry is on `main`: a one-file Path A pull request that an agent opened, quoting the owner's words verbatim with their cited `owner_words_source`, and that the owner approved and merged. It was opened only after CODEOWNERS listing the gate file was on `main`, and the owner did not push to it. `status` is still `"open"`. The entry is not counted toward closing the gate. No pre-written sentence was pasted as "his own words." A merged entry is not the setup yes or the first live session yes.

### 6.4 Household consent

- [ ] Section 3 exclusions were done first.
- [ ] The notice in section 5 was shared after that, and consent is recorded (who, when, America/Chicago).

### 6.5 Live checks on the owner's instance (setup yes first, then the owner runs them, then the first live session yes)

**Python in the HA container (assumption: `python3` is on that container's PATH).** The public docs do not list `python3` as a guaranteed command.

1. Add a temporary `shell_command`, for example `guppi_r0_pychk: "python3 --version"`, with a response variable, and run it once. (YAML edit plus restart or reload; the same install path as section 1.5.)
2. **Pass:** the response is a Python 3 version.
3. Delete that `shell_command` and any automation that called it. Do not leave a response variable on the real R0 commands.

**Signing-oracle / shadowing check (assumption: action data cannot turn the template into a signer for fake states).** Repeat the idea of test R0-TV-25 once on the real instance, when the TV is clearly in one state (for example playing):

1. Leave the installed command templates as they are (the function-call form `states('<ENTITY_ID>')` only; no `data:` on the live automation).
2. In Developer tools → Actions, call `shell_command.guppi_r0_change` once with no extra data. **Pass:** HA pushes the real current state, and GUPPI can show it. This is the **first test reading**.
3. Call the same action once more, this time with extra action data that tries to shadow the name `states` (for example a field named `states` with the value `paused`). **Pass:** the command fails (you see no new reading); GUPPI does not record `paused` unless the TV really is paused. Nothing new and false is signed.
4. Remove any leftover test data from Developer tools. Do not add `data:` to the live automation.

**Host-only isolation (assumption: the host-only network reaches only the host and VMs on it).** Repeat section 2.3, checks A–C, including `lsof` and the phone test against `<MAC_WIFI_ADDRESS>` first. **Pass:** only the HA VM is attached; the receiver is bound to `<HOST_ONLY_ADDRESS>` only; the phone cannot connect to the Wi-Fi address and port.

**Exclusions (assumption: APFS snapshots can hold copies; assumption: full HA backups include `/config`).** Repeat section 3, including the backup-target list. **Pass:** Time Machine, Spotlight, and cloud-sync exclusions are in place; the snapshot check is done; you have a list of every automatic backup, its schedule and where it goes; any off-site target has been handled (exclude `/config/guppi_r0/` or rotate); you will rotate the key if a backup is shared.

**Home folder (assumption: your home folder on the Mac does not resolve through a symlink).** If it did, the receiver and the adapter would refuse every start (K-R0-9, fail closed). On the Mac, from the GUPPI checkout, run `python3 -m guppi.r0 check-home` once (it reads paths only and writes nothing). Run it as the same user, with the same environment, that runs the receiver (it checks the home folder of whoever runs it; not with `sudo` or as another account). **Pass:** it prints `check-home: ok (no symlink in the home folder or ~/guppi-r0)`. If it prints `check-home: refuse: ...`, stop and record it; do not work around it with a symlink.

**Monotonic clock / sleep (assumption: Python's monotonic clock does not advance during macOS sleep).** Offline tests already inject a clock. At go-live, do it once for real. **The TV should be playing** when you start this check, so a wrong "still current" answer would be visible:

1. With a current playing reading on screen, sleep the Mac for at least two minutes (more than the 60-second jump).
2. Wake it. Before a new HA push arrives, look at the answer.
3. **Pass:** it says there is no current reading since the sleep, not "playing", "paused", or "idle".
4. When pushes resume, those in the first six minutes after wake should read "may be on" if the state is playing, not "probably on".

**Drills — each one is a checkbox, and each one needs a row in the section 4.5 log.**

- [ ] First test reading arrived (path works) before any drill.
- [ ] K1 at the setup session, logged, pass.
- [ ] K2 at the setup session, logged, pass.
- [ ] K3 at the setup session, logged, pass; `r0.key.aside` removed.
- [ ] Kill-while-ingesting once, logged, pass.
- [ ] `lsof` check (section 2.3 C.3), pass: listen address is `<HOST_ONLY_ADDRESS>` only.
- [ ] Phone test against `<MAC_WIFI_ADDRESS>:<RECEIVER_PORT>` does not connect.

**Mutual TLS was not used (assumption: `rest_command` has no client-certificate option in its public docs; C3 is no TLS under C2).** This is a design choice, not a command to run. **Pass:** you still accept no TLS because the receiver is host-only, HMAC covers integrity, and no other VM is on that network. If you later attach another VM, bind to the LAN, or otherwise weaken C2, stop and revisit C3 before continuing.

### 6.6 No recording yet

- [ ] No real household recordings have been copied into the repo or used as fixtures.
- [ ] You understand that doing so later needs its own approval, and anonymization.

### 6.7 Setup yes

When sections 6.2 and 6.3 are honestly ticked, the owner writes a dated, explicit **setup yes**: keys, the host-only network, installing the sender, exclusions, one first test reading, and the drills may start. This is not go-live. It does not authorize leaving the automation on as a trial.

### 6.8 First live session yes

When every box above, including section 6.4, every setup-session drill checkbox in 6.5, the `lsof` check, and the drill log, is honestly ticked (the end-of-session drills in section 4.2 are not required before this yes), the owner writes a dated, explicit yes that this first live session may start, and the owner starts it. Anything short of that (a merged PR, a passing test, this checklist left in the repo, the setup yes alone, or "defaults OK") is not go-live.
