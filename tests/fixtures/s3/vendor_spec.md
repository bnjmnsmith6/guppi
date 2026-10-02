# CompWatch CW-3 Compressor Monitor
## Telemetry Integration Guide

Tolvane Systems Ltd. | Document TS-DOC-0412 | Rev. E | 2025-06-30

Applies to: CW-3 monitors, hardware revisions A2, B3, C1; firmware 1.0.0 and later.
Supersedes Rev. D. Changes in Rev. E are marked [E].

---

## 1. Scope

The CW-3 is a clamp-on monitor for the outdoor unit of residential split air conditioners and heat pumps. It is installed on the compressor feed inside the outdoor unit, with a split-core current sensor on one leg, a voltage sense lead on the line terminals, and two clip-on thermistors on the discharge and suction lines. It reports compressor electrical load, line voltage, refrigerant line temperatures and a coarse operating state.

This document describes the uplink message format only. Installer-app pairing, the portal API and the downlink (configuration) channel are covered in TS-DOC-0388 and TS-DOC-0401.

## 2. Conventions

- Frames are 7-bit ASCII. Items are separated by the vertical bar character `|`.
- All numeric values are unsigned decimal integers unless stated otherwise. Items that are hexadecimal are marked "hex" in the tables below and use upper-case digits.
- **Frames carry no unit tags.** All physical units, offsets and scale factors are defined by this document, per firmware version where they differ.
- Receivers must ignore items (keys) they do not recognise. Devices may emit additional diagnostic items that are not covered by this document.

## 3. Transport

The device opens a TLS stream to the configured collector (or publishes to an MQTT topic, if so configured) and sends one frame per message. Frame length does not exceed 512 bytes. Each frame ends with the two bytes CR LF (0x0D 0x0A). Receivers should also accept a bare LF.

## 4. Frame structure

```
frame   = "CW3" "|" ftype { "|" item } "|" "CK=" crc CRLF
ftype   = "R" / "H"
item    = hitem / sitem
hitem   = key "=" value
sitem   = "@" age ":" key "=" value { "," key "=" value }
crc     = 4 hex digits
```

- `ftype` R is a periodic report. H is a hello frame sent at start-up. All other frame types are reserved.
- Header items (`hitem`) come first, then zero or more sample items (`sitem`) in order of decreasing `age` (oldest first).
- `CK` is CRC-16/CCITT-FALSE (polynomial 0x1021, initial value 0xFFFF, no reflection, no final XOR), written as 4 upper-case hex digits. It is computed over every byte of the frame from the first character `C` up to and including the `|` that immediately precedes `CK=`. The CRLF is not covered.

### 4.1 Header items

| Key | Frames | Description |
|-----|--------|-------------|
| `ID` | R, H | Device identifier, 6 hex digits. Printed on the unit label. |
| `SQ` | R, H | Frame sequence number, decimal 0-65535, incremented for every new frame and wrapping to 0. Restarts at 0 (the H frame) after every device start-up. A retransmission carries the same `SQ`. |
| `FV` | R, H | Firmware version, packed as `major*10000 + minor*100 + patch`. Example: 10302 is firmware 1.3.2; 20000 is 2.0.0. |
| `TB` | R, H | Device time at frame assembly, hex, see section 7. Omitted when the device clock is not set. |
| `CY` | R | Lifetime compressor start counter, decimal. Non-volatile; it does not reset on start-up. Counts each transition into state 1. |
| `HW` | H | Hardware revision, two characters. |
| `RR` | H | Reason for the most recent reset, see 6.2. |
| `NP` | H | [E] Compressor nameplate input power, watts, decimal. Programmed at commissioning; the factory default is the rated input of the model. Sent in H frames from firmware 2.0.0. |

H frames carry no sample items.

### 4.2 Sample items

Each sample item holds one set of readings. `age` is the age of the sample at the moment the frame was assembled, in ticks of 5 seconds (decimal). The number of samples in a frame is not transmitted; counting the sample items gives it. The sampling period (default 120 s, adjustable 60-300 s at commissioning) is not transmitted either. Samples within one frame are always evenly spaced. The batch size is 1-8 samples (default 5).

| Key | Description | Encoding |
|-----|-------------|----------|
| `RS` | Operating state | enumeration, see 6.1 |
| `PWR` | Real power drawn at the compressor feed, computed on the device from the sensed current, voltage and phase angle | **FW < 2.0.0:** 25 W per count, range 0-255 (255 = saturated). **FW >= 2.0.0 [E]:** percent of `NP`, 1 % per count, range 0-255 (255 = saturated) |
| `IC` | Compressor feed current, RMS | 10 mA per count |
| `VL` | Line voltage at the compressor terminals, RMS | 0.1 V per count |
| `TD` | Discharge line temperature | 0.5 degC per count; count 0 = -20.0 degC (temperature in degC = count / 2 - 20) |
| `TS` | Suction line temperature | same encoding as `TD` |
| `FC` | Alarm cause code, only present when `RS` = 7 | enumeration, see 6.3 |

Within a sample item the keys are always listed in the order shown above.

## 5. Commissioning parameters

NP, the sampling period, the batch size and the collector address are set with the installer app or from the portal. Parameter changes can be made at any time and take effect from the next frame assembled. They are not signalled in-band and do not alter `FV`.

## 6. Enumerations

### 6.1 `RS` operating state

| Value | Meaning |
|-------|---------|
| 0 | Idle: compressor not drawing current, no call for cooling or heating |
| 1 | Starting: first 10 seconds after current onset |
| 2 | Running |
| 3 | Call present but no compressor current (e.g. restart delay). Firmware 1.2.0 and later |
| 7 | Alarm latched, see `FC` |
| 9 | Self-test (reserved, not emitted by current firmware) |

Values 4-6 and 8 are unassigned.

### 6.2 `RR` reset reason

| Value | Meaning |
|-------|---------|
| 0 | Power-on |
| 1 | Watchdog |
| 2 | Firmware update |
| 3 | Brown-out |

### 6.3 `FC` alarm cause

| Value | Meaning |
|-------|---------|
| 1 | Discharge or suction thermistor open or shorted |
| 2 | Overcurrent |
| 3 | Locked-rotor signature |
| 4 | Low line voltage (VL below 2080 for 10 s) |
| 5 | High line voltage |
| 6-15 | Reserved |

## 7. Timekeeping

`TB` is the device's real-time clock reading at the moment the frame was assembled, expressed as a number of seconds elapsed since **2016-07-01 00:00:00 UTC** (the "CW epoch"), written as 8 hex digits. Every day counts as exactly 86400 seconds (no leap seconds).

The time of a sample is:

```
sample time = TB - (5 * age) seconds
```

The clock is set from cellular network time when the modem attaches and then every 24 hours; between synchronisations the drift is within +/-20 ppm. A device whose clock has not been set since it started up omits `TB` (firmware 1.2.0 and later; earlier firmware sent `TB=00000000`). Ages are still valid in that case, so sample times relative to the moment of assembly remain known; the receiving system should anchor them to its own time of receipt.

Frames are time-stamped by the collector on arrival. That time is not part of the frame.

## 8. Firmware versions

`FV` is present in every frame. Minor and patch releases within a major version do not change the encoding, scaling or meaning of any item. A major release may do so; consult the changelog in section 10 for each major version before consuming its data. Field encodings listed in 4.2 apply to a frame according to the `FV` that frame carries.

Firmware is updated over the air; the device restarts into the new image and sends an H frame (`RR=2`).

## 9. Reliability and error behaviour

- A receiver acknowledges each complete frame by returning the single byte `+` (0x2B) within 10 seconds. If no acknowledgement arrives the device retransmits the identical frame (same bytes, same `SQ`, same `TB`) after 30 seconds, up to 3 times, and then discards it.
- A receiver may return `-` (0x2D) to ask for one immediate resend. Support for this is optional.
- Receivers must discard frames whose `CK` does not match, frames that lack the terminating CRLF, and frames that cannot be parsed. The device does not distinguish these cases and does not resend unless the rules above apply.
- Receivers should de-duplicate on the combination (`ID`, `SQ`, `TB`).
- Frames are not authenticated or encrypted at the application layer. The `ID` is the only device identity in the frame.

## 10. Firmware changelog

| Version | Date | Change |
|---------|------|--------|
| 1.0.0 | 2022-02-14 | First production release. Frame types R and H. Items RS, PWR, IC, VL, TD, TS, FC. One sample per R frame. `TB=00000000` sent when the clock is not set. |
| 1.1.0 | 2022-07-05 | Batching of up to 8 samples per R frame. Added `CY` to R frames. |
| 1.2.0 | 2022-11-21 | Added `RS=3`. `TB` is now omitted, rather than sent as zero, when the clock is not set. |
| 1.3.0 | 2023-05-09 | Added idle-time ADC auto-zero (removes current offset when the compressor is off). |
| 1.3.1 | 2023-07-18 | Fixed age counter wrap in batches longer than 20 minutes. |
| 1.3.2 | 2023-09-27 | Improved clock-sync retry behaviour. |
| 1.4.0 | 2024-03-12 | Added `HW` and `RR` to H frames. Added alarm causes `FC=4` and `FC=5`. |
| 1.4.1 | 2024-08-30 | Low-line-voltage alarm now requires VL below 2080 for 10 s (previously 5 s). |
| 2.0.0 | 2025-06-09 | `PWR` is now reported as a percentage of `NP` (previously 25 W counts), to simplify fleet dashboards. H frames carry `NP`. No other item changed. Over-the-air upgrade supported from 1.3.0 and later. |

## 11. Example

An R frame from a unit running firmware 1.4.1 (line wrapped for display only; the real frame is a single line followed by CR LF):

```
CW3|R|ID=00A1F2|SQ=17|FV=10401|TB=105BE612|CY=412|
@36:RS=2,PWR=84,IC=1006,VL=2403,TD=172,TS=61|
@0:RS=2,PWR=85,IC=1011,VL=2401,TD=173,TS=61|CK=7037
```

`TB=105BE612` is 2025-03-12 14:22:10 UTC. The first sample is 36 ticks (180 s) older than the frame, the second was taken at assembly time. In the first sample, `TD=172` is 66.0 degC.

## 12. Open items

- Frame type A (asynchronous alarm frames) is planned for a later release.
- Accuracy and calibration figures: see datasheet DS-CW3-07.
- Cellular attach behaviour and back-off timers: see TS-DOC-0388.
