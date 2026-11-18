# R0 TV owner runbook and go-live checklist

**This document authorizes nothing live.** It is the owner runbook and the go-live checklist for the R0 TV read-only slice (spec table row R0-PR4). Going live still needs a separate, explicit final sign-off from the owner (spec section 11, and the checklist in section 6 below). Until that sign-off, do not connect GUPPI to Home Assistant, do not put a real key or entity id in the repository, and do not collect household recordings.

**Who this is for.** The owner, on a phone or a Mac, without assuming developer habits. Commands you can paste are in boxes. Placeholders are in angle brackets. If a step is unclear, stop and ask; do not improvise around a security step.

**Defaults already chosen.** On 2026-11-18 the owner said the recommended defaults are OK for setup choices C1 to C14 (spec section 10). That covers those 14 choices only. The C14 gate exception still has to be typed by the owner, in his own words and dated, into the gate file (see the separate owner-exception note; no agent writes that entry).

Companion: [`R0-TV-READONLY-SPEC.md`](R0-TV-READONLY-SPEC.md). If this runbook and the spec disagree, the spec wins, and the mismatch should be fixed before go-live.

## Start here

1. Read the household notice (section 5) and, when you are ready, share it and record consent.
2. Do not generate keys, attach networks, or run drills until R0-PR1 through R0-PR3 are merged, the gate exception is in place, and you have given the go-live sign-off. The steps are written now so you can review them on a phone.
3. When you do run them, work on the Mac for keys and VirtualBox, and on your phone for Home Assistant toggles and GitHub if you want. Never paste a key, a signature, a real address, or a real entity id into chat, email, Notes, a pull request, or the repo.
4. Tick the go-live checklist (section 6) in order. Every ASSUMPTION in the spec is a concrete check there.

## Placeholders (use these; never commit the real values)

| Placeholder | What it stands for | Where the real value lives |
|---|---|---|
| `<ENTITY_ID>` | The one Cast media-player entity in Home Assistant | HA config on the VM, and the receiver config on the Mac. The repo and tests use `media_player.example_tv` only. |
| `<HA_VM_NAME>` | The VirtualBox name of the Home Assistant VM | Your VirtualBox window |
| `<HOST_ONLY_IF>` | The VirtualBox host-only adapter name (for example the name `VBoxManage list hostonlyifs` prints) | VirtualBox, on the Mac |
| `<HOST_ONLY_ADDRESS>` | The Mac's address on that host-only adapter | VirtualBox / the Mac. Not a LAN or Wi-Fi address. |
| `<RECEIVER_PORT>` | The local port the receiver listens on | Receiver config on the Mac |
| `<START_DATE>` | Trial start date, `YYYY-MM-DD`, America/Chicago | The trial folder name |
| `<TRIAL_END>` | Trial end date (default: 14 days after the first live session), America/Chicago | The gate exception and this checklist |

Trial folder: `~/guppi-r0/trial-<START_DATE>/` (mode 700).  
Mac key: `~/guppi-r0/receiver.key` (mode 600).  
HA files, all under `/config/guppi_r0/`: `r0.key` (mode 600), `config.json` (mode 600), `seq.json` (the counter), `push.py`, and the YAML you install from the merged repo (placeholders replaced only on the VM).

---

## 1. Key generation on the Mac and in Home Assistant

The two sides share one 32-byte random key. The sender on HA signs with it; the receiver on the Mac checks the signature. The key is never in `secrets.yaml`, a template, a chat, a pull request, or the repo.

Do this only after go-live sign-off, on the Mac, with no one screen-sharing or filming the terminal.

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

Pick one file-copy path. Do not paste the key into the HA UI, a browser, or a message.

**Preferred:** a short-lived VirtualBox shared folder.

1. In VirtualBox, add a shared folder that points at `~/guppi-r0` (read-only is enough), only while you copy.
2. In the HA VM, copy just the key file to `/config/guppi_r0/r0.key`.
3. Remove the shared folder as soon as the copy is done.

**Also acceptable:** an add-on that already maps `/config` (File Editor, Samba, or SSH). That add-on can read the key. That is already disclosed in C10. Still: upload or copy the file; do not paste its bytes into a text box if you can avoid it.

Then, on the HA side (SSH add-on or a terminal in the VM):

```bash
mkdir -p /config/guppi_r0
chmod 700 /config/guppi_r0
# after the file is in place as /config/guppi_r0/r0.key:
chmod 600 /config/guppi_r0/r0.key
ls -l /config/guppi_r0/r0.key
```

You should again see a 32-byte file with mode `600`. The Mac file and the HA file must be the same bytes. Check without printing them, from a context that can see both files (for example the shared folder, still open, or a copy you have not deleted yet):

```bash
cmp -s "$HOME/guppi-r0/receiver.key" "/path/to/the/copy/you/just/placed" && echo SAME || echo DIFFERENT
```

`SAME` is required. Then remove the shared folder or any extra copy. Leave only `~/guppi-r0/receiver.key` on the Mac and `/config/guppi_r0/r0.key` on HA.

### 1.3 Receiver and sender config files (still no secrets in the repo)

On the Mac, in the trial folder (create it at go-live, mode 700), the receiver config names `<HOST_ONLY_ADDRESS>`, `<RECEIVER_PORT>`, and `<ENTITY_ID>`. Mode 600. That file stays on the Mac.

On HA, `/config/guppi_r0/config.json` names the receiver URL on the host-only network (`http://<HOST_ONLY_ADDRESS>:<RECEIVER_PORT>/...` as the merged sender docs specify) and `<ENTITY_ID>`. Mode 600. That file stays on the VM.

The automation YAML in the repo keeps `media_player.example_tv`. When you install it on the VM, replace that placeholder with `<ENTITY_ID>` only in the live copy. Do not commit the live copy.

### 1.4 Rotate the key

Generate a fresh key the same way, copy it to both sides, and retire the old files, at all of these times:

- the end of the 14-day trial
- after any HA backup is shared or restored somewhere else
- after any automation trace, HA log, or receiver log is shared
- if you think the key was displayed or copied into chat

Until both sides have the new key, pushes will fail the signature check. That is expected.

---

## 2. Host-only network setup and checks

The receiver listens only on the VirtualBox host-only interface. No other VM may be on that network. No TLS is used under those conditions (C2, C3). The Mac's Wi-Fi or LAN address is never the bind address.

### 2.1 Create or pick the host-only network

On the Mac, in Terminal:

```bash
VBoxManage list hostonlyifs
```

If there is already a host-only adapter, reuse it only if the checks in 2.3 pass. If you need one, use VirtualBox: **File → Tools → Network Manager → Host-only Networks → Add**. Write down the adapter name and the Mac's address on it privately, as `<HOST_ONLY_IF>` and `<HOST_ONLY_ADDRESS>`. Do not put those values in the repo or in a chat.

### 2.2 Attach only the HA VM

1. Shut the HA VM down if VirtualBox requires that to change adapters.
2. VM **Settings → Network**: one adapter is **Host-only Adapter**, name `<HOST_ONLY_IF>`.
3. A second adapter may stay NAT so the VM can update Home Assistant. That is fine. The GUPPI receiver still binds only to `<HOST_ONLY_ADDRESS>` on the Mac, and HA must push to that address, not to a LAN address.
4. Save and start the VM.

### 2.3 Checks (do these before the receiver starts, and again at go-live)

**A. List every VM's attachments.** Replace the example names with what `VBoxManage list vms` prints, or run this as is:

```bash
VBoxManage list vms
VBoxManage list hostonlyifs
VBoxManage list runningvms
```

For each VM name you see:

```bash
VBoxManage showvminfo "<HA_VM_NAME>" --machinereadable | grep -E '^(name=|nic[0-9]+=|hostonlyadapter[0-9]+=)'
```

Repeat for every other VM. **Pass:** exactly one VM (the HA VM) has a `hostonlyadapter` equal to `<HOST_ONLY_IF>`. Any second VM on that adapter is a fail: detach it before continuing.

**B. The Mac's address is the host-only one, not Wi-Fi.** `VBoxManage list hostonlyifs` shows `IPAddress` for `<HOST_ONLY_IF>`. That value is `<HOST_ONLY_ADDRESS>`. Confirm it is not the address of the Mac's Wi-Fi or Ethernet (System Settings → Network, or `ifconfig` on the Mac). **Pass:** they differ, and you will put only the host-only address in the receiver config.

**C. Isolation assumption (spec 3.4).** The spec assumes a host-only network reaches only the host and VMs on it. Your concrete checks:

1. The adapter type in VirtualBox is **Host-only**, not Bridged, NAT, or NAT Network.
2. Check A passed (one VM only).
3. After the receiver is running (only after go-live sign-off): on the Mac, confirm it is listening on `<HOST_ONLY_ADDRESS>:<RECEIVER_PORT>` and not on `0.0.0.0` or on the Wi-Fi address. A typical command (the merged receiver docs may give an exact one):

```bash
lsof -nP -iTCP:<RECEIVER_PORT> -sTCP:LISTEN
```

**Pass:** the listen address is `<HOST_ONLY_ADDRESS>`, never `*:port` or `0.0.0.0`.

4. From a phone on the home Wi-Fi, try to open `http://<HOST_ONLY_ADDRESS>:<RECEIVER_PORT>/`. **Pass:** it does not connect. If it does, stop. Do not go live. The bind or the network is not host-only.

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

**Backups.** Open Home Assistant → Settings → System → Backups. Check whether a full backup includes `/config` (and therefore `/config/guppi_r0/`, the key, the script, and the counter file). **If it does** (the spec's assumption, and the C10 default): treat every backup as holding the key. Do not share or off-site-restore a backup without rotating the key afterwards (section 1.4). If your backup settings can exclude `/config/guppi_r0/`, you may do that; then record that the assumption does not hold for your instance, and still rotate after any backup that did include it.

**Traces.** After a test push (only after go-live sign-off), open the automation's trace: "GUPPI R0: push TV media state (read-only)".

- Traces **may hold:** the action name, the step config (the literal command names), and timing. They can survive a restart.
- Traces **must not hold:** the key, the signed body, or the signature.
- **Pass:** you do not see key bytes, a `v1=` signature, or a JSON body with `guppi.ha-tv-push/2` in the trace. If you do, stop, turn the automation off, and rotate the key.
- Do not share traces or debug logs. If they are shared, rotate the key.

---

## 4. Kill drills (C13)

Three layers, plus a drill that kills while data is still arriving. Kill and erase stay separate; these drills do not erase the trial folder.

| Id | What you do | What must happen |
|---|---|---|
| **K1** | Turn off the HA automation (one toggle) | Nothing new is sent |
| **K2** | Create any entry named `KILL` in the trial folder (file, folder, symlink, even unreadable), or run `r0 stop` once that command ships | Within 5 seconds the receiver drops every body and exits; the adapter stops reading; answers say "R0 is stopped by the owner; no current reading" — never the last reading as if it were still current. An error just checking the folder also counts as killed. |
| **K3** | Delete or move `/config/guppi_r0/r0.key` or `~/guppi-r0/receiver.key` (do not display the file) | The sender exits without sending, or every body fails the signature check; the receiver refuses to start without a key |

Run **K1, then K2, then K3 once at the start** of the first live session, and **the same three once at the end**. Also run **kill-while-ingesting** once (K2 during a burst). Restore after each drill unless you intend to stay stopped. If a drill fails, stay stopped (leave K1 off) and do not trust answers until it is fixed.

The exact answer wording and the `r0 stop` / `r0 erase-trial` commands come from the merged receiver and adapter (R0-PR2, R0-PR3). Until those merge, treat this section as the script you will follow, not as a drill you can run today.

### 4.1 Start of the first session

Do these after the receiver is running, the automation is on, and you have already seen one genuine reading arrive (so you know the path works before you break it).

**K1 — turn the automation off**

1. On your phone, open Home Assistant → Settings → Automations & scenes.
2. Open **GUPPI R0: push TV media state (read-only)** and turn it off.
3. Change the TV's media state (play or pause).
4. **Pass:** GUPPI does not get a new reading. The "last heard" / "since" time does not move. The automation's last-triggered time does not move.
5. Turn the automation back on. Change the TV state again.
6. **Pass:** a new reading arrives, and "last heard" moves.

**K2 — the KILL entry**

1. On the Mac, in the trial folder, create something named exactly `KILL`. Easiest:

```bash
touch "$HOME/guppi-r0/trial-<START_DATE>/KILL"
```

   A folder named `KILL` is also valid. If `r0 stop` is installed, that is an equivalent way to do the same thing.

2. Watch the clock. Within 5 seconds, ask GUPPI for the TV status (or refresh the answer).
3. **Pass:** the answer is that R0 is stopped by the owner and there is no current reading. It does not still say "playing" or "paused". The receiver process has exited.
4. Remove the `KILL` entry (`rm` the file, or delete the folder) and start the receiver the same way you started it for the session (the merged run instructions will name the command).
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

### 4.2 End of the first session

Repeat 4.1 in the same order: K1, restore; K2, restore; K3, restore. If the first session is also the end of the trial, finish the drills, leave the automation off, rotate or delete the keys, and only then consider `r0 erase-trial` (erase is not part of the drill).

### 4.3 Kill while ingesting

1. With the automation on and the receiver running, make a short burst of changes (play, pause, play) so pushes are arriving, or be close to a 5-minute heartbeat.
2. While a push is expected, create the `KILL` entry the same way as in 4.1 K2.
3. **Pass, all three:**
   - answers say stopped, with no current reading, within 5 seconds
   - the last reading is not still shown as current
   - no new inbox record is written after the `KILL` entry appears (check the inbox file's timestamp or size; it should not grow after the kill)
4. Remove `KILL` and restart the receiver only when you are ready to continue the session.

---

## 5. Household notice (C11) — copy and share

You can send or show the text below as it stands. It uses no addresses, keys, or entity ids. Fill the two dates and your name before you send it. Record who was told, when (America/Chicago), and that they agreed. Erasure is file-level: GUPPI cannot forget a single reading inside the trial database; the whole trial folder is what gets deleted.

---

I'm trying a short, optional test of a home helper called GUPPI, for 14 days (from `<START_DATE>` to `<TRIAL_END>`).

What it reads: only whether the living-room TV's media app reports playing, paused, idle, or buffering. It does not read show titles, apps, artwork, volume, or which input is selected. It does not turn the TV on or off, and it does not treat "idle" as "the TV is off." I am the only person who will see GUPPI's answers.

What it does not do: it does not control the TV or Home Assistant. It does not send this information to the cloud, to a chat, or to a public repository.

How long data is kept: short push records are removed after 48 hours. The trial's local database is deleted 7 days after the test ends. The files live only in a folder on my Mac that is excluded from Time Machine, Spotlight, and cloud sync. If I stop the test early, I can delete that folder.

Two Home Assistant details worth knowing:

- Home Assistant keeps automation traces: when the "push TV media state" automation ran, the step names, and how long they took. Those traces are not supposed to contain the signing key or the message itself, but they can survive a restart and can be included in a Home Assistant backup. I will not share those traces. If I ever do, I will replace the key.
- The sender keeps a small counter file on the Home Assistant disk (a random epoch id and a number that goes up with each push). That file is not a watch history: it does not store titles, apps, or states. It can also be included in a Home Assistant backup.

I can stop the test at any time: by turning that automation off, by dropping a stop file on the Mac, or by removing the key. If you are not comfortable with this, say so and I will not start it, or I will stop it and delete the trial folder.

---

## 6. Go-live checklist (spec section 11)

This is a separate final sign-off. Ticking boxes here, merging a PR, or accepting C1–C14 is not go-live. The owner runs the live checks, and only after explicit approval to run them. Real household recordings are not used as fixtures until the owner approves that, separately, and they are anonymized.

### 6.1 Package conditions L1–L12

Each condition from the decision package (section 6) needs evidence in the repo, or a dated owner note that it is met. Status below is as of the runbook PR, against `main` after PR #27 (`4b39b35`). Update the "evidence" column when later PRs merge.

| Id | Condition | Evidence / what you still do |
|---|---|---|
| L1 | A Home Assistant instance exists and its inventory is known | Partly met by the owner report in the package, section 11. Still unreported: HA version, accounts and administrators, remote access, and what else is on the instance. **You:** write those down in a private note (not in the repo if they are sensitive) and confirm the entity is the one Cast media player you intend. |
| L2 | Scope, ownership, principals, sensitivity, external data, hosting, custody, and retention are decided and recorded in the repository | C1–C14 defaults were accepted on 2026-11-18 and are recorded in this runbook and in `docs/STATUS.md` once this PR merges. That is this slice only. |
| L3 | An entry gate is chosen; if Option B, its deviations are accepted in writing | C14 default is Option B plus the scoped gate exception. Option B's recorded deviations (package section 4): FP-M2 deferred; formal FP-M3 security review replaced for this source by the threat model, the boundary tests, and an independent review; stakeholder acceptance narrowed to the owner plus household notice. **You:** the gate exception still has to be added by you, in your own words, dated. |
| L4 | The threat model is reviewed, and the threat-boundary requirement is accepted with a chosen pattern | Spec section 7 is the threat model. The chosen pattern is a push from HA through the sender script, so GUPPI never holds an HA token (package Pattern P). **You:** read section 7 and record that you accept it for this trial. |
| L5 | The integration design is approved | The build spec merged as PR #27 (`4b39b35`). This runbook is the owner-facing half. **You:** still give a separate go-live yes; merging the spec was not that yes. |
| L6 | The read-only structural guard and the pre-registered fault and revocation cases exist and pass in simulation | Not met until R0-PR1..3 are merged and their tests, including the withheld set in R0-PR3, have been run and reported. |
| L7 | The mapping procedure is defined, with independently known values for the real set | States are closed in spec 1.1. **You:** at go-live, supply independently known values (you watch the TV and name playing / paused / idle / buffering / other) and check GUPPI's wording against them. |
| L8 | Credential custody and the host plan are approved | C1, C2, C10, and sections 1–3 of this runbook. **You:** follow those steps; do not put the key in `secrets.yaml`. |
| L9 | Implemented against recorded fixtures only, with CI and no network | The R0 PRs are required to run offline on synthetic fixtures. **You:** merge them only with CI green. |
| L10 | An independent source review and a mutation run are reported, and you sign off the entry gate | Bedrock red-teamed the spec. Code review and the mutation run land in R0-PR1..3. **You:** sign off the entry gate after those reports, not before. |
| L11 | Household members are informed and consent is recorded | Section 5. **You:** share the notice and record consent before the first live byte. |
| L12 | You give explicit approval for the first live session, and you run it | This checklist. The owner runs the session. No agent connects to HA, the Mac, or the VM. |

### 6.2 Merged and reviewed

- [ ] R0-PR1, R0-PR2, R0-PR3, and R0-PR4 are merged by the owner.
- [ ] The withheld set (WH-01 to WH-15) has been run once on the R0-PR3 head, and every result is reported. Misses are recorded, not repaired into passes.
- [ ] Bedrock's findings on the code PRs are closed or recorded.

### 6.3 Choices and the gate exception

- [ ] C1–C14 remain as the accepted defaults, or any change is written down and dated.
- [ ] The owner has added the `owner_exceptions` entry to `docs/integration/di-enrollment-gate.json` in his own words, dated, as his own pull request. `status` is still `"open"`. The entry is not counted toward closing the gate. No agent wrote the entry.

### 6.4 Household consent

- [ ] The notice in section 5 was shared, and consent is recorded (who, when, America/Chicago).

### 6.5 Live checks on the owner's instance (explicit approval first, then the owner runs them)

**Python in the HA container (assumption: `python3` is on that container's PATH).** The public docs do not list `python3` as a guaranteed command.

1. Add a temporary `shell_command`, for example `guppi_r0_pychk: "python3 --version"`, with a response variable, and run it once.
2. **Pass:** the response is a Python 3 version.
3. Delete that `shell_command` and any automation that called it. Do not leave a response variable on the real R0 commands.

**Signing-oracle / shadowing check (assumption: action data cannot turn the template into a signer for fake states).** Repeat the idea of test R0-TV-25 once on the real instance, when the TV is clearly in one state (for example playing):

1. Leave the installed command templates as they are (the function-call form `states('<ENTITY_ID>')` only; no `data:` on the live automation).
2. In Developer tools → Actions, call `shell_command.guppi_r0_change` once with no extra data. **Pass:** HA pushes the real current state, and GUPPI can show it.
3. Call the same action once more, this time with extra action data that tries to shadow the name `states` (for example a field named `states` with the value `paused`). **Pass:** the command fails; GUPPI does not record `paused` unless the TV really is paused. Nothing new and false is signed.
4. Remove any leftover test data from Developer tools. Do not add `data:` to the live automation.

**Host-only isolation (assumption: the host-only network reaches only the host and VMs on it).** Repeat section 2.3, checks A–C, including the phone-from-Wi-Fi test. **Pass:** only the HA VM is attached; the receiver is bound to `<HOST_ONLY_ADDRESS>` only; the phone cannot connect.

**Exclusions (assumption: APFS snapshots can hold copies; assumption: full HA backups include `/config`).** Repeat section 3. **Pass:** Time Machine, Spotlight, and cloud-sync exclusions are in place; the snapshot check is done; you know whether HA backups contain `/config/guppi_r0/` and will rotate the key if a backup is shared.

**Monotonic clock / sleep (assumption: Python's monotonic clock does not advance during macOS sleep).** Offline tests already inject a clock. At go-live, do it once for real:

1. With a current reading on screen, sleep the Mac for at least two minutes (more than the 60-second jump).
2. Wake it. Before a new HA push arrives, look at the answer.
3. **Pass:** it says there is no current reading since the sleep, not "playing", "paused", or "idle".
4. When pushes resume, those in the first six minutes after wake should read "may be on" if the state is playing, not "probably on".

**Drills.** Section 4: K1, K2, and K3 at the start of the first session; kill-while-ingesting once; K1, K2, and K3 again at the end. All pass/fail lines in section 4 are met.

**Mutual TLS was not used (assumption: `rest_command` has no client-certificate option in its public docs; C3 is no TLS under C2).** This is a design choice, not a command to run. **Pass:** you still accept no TLS because the receiver is host-only, HMAC covers integrity, and no other VM is on that network. If you later attach another VM, bind to the LAN, or otherwise weaken C2, stop and revisit C3 before continuing.

### 6.6 No recording yet

- [ ] No real household recordings have been copied into the repo or used as fixtures.
- [ ] You understand that doing so later needs its own approval, and anonymization.

### 6.7 The sign-off itself

When every box above is honestly ticked, the owner writes a dated, explicit yes that this first live session may start, and the owner starts it. Anything short of that (a merged PR, a passing test, this checklist left in the repo, or "defaults OK") is not go-live.
