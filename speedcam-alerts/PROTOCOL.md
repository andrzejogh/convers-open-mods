# Speed-camera message for Convers+: a common format

Version 1. Free for everyone to implement, on either side, without asking. The source of the camera
data does not matter: radio, phone, GPS box or something else. The aim is that they all speak the
same language.

## Message

Eight bytes, the same layout as the factory's turn instruction:

| Byte | Value | Meaning |
|---|---|---|
| 0 | `22` | turn instruction |
| 1 | `00` | bit 0 = 0: distance in units of 10 m; bit 0 = 1: units of 100 m |
| 2 | low byte | distance |
| 3 | high byte | distance |
| 4 | `00` | leave 0 |
| 5 | `01` | one entry |
| 6 | `00` | attribute, leave 0 |
| 7 | **type** | what to draw |

| Type | Meaning | Distance |
|---|---|---|
| **`1C`** | speed camera ahead | to the camera |
| **`1D`** | average-speed section ahead | to its start |
| **`1E`** | inside a section | to its end, 0 if not known |

Types `15..1B` and `1F` are also unused in the factory firmware. Please do not give them a private
meaning; open an issue so that everybody gets the same one.

Example, camera in 300 m (30 x 10 m = `1E`):

```
22 00 1E 00 00 01 00 1C
```

## On the bus

- Multimedia CAN bus (MM-CAN), 125 kbit/s.
- Identifier `0x4C0`, sender to cluster. The cluster answers with flow control on `0x4C8`.
- ISO-TP (ISO 15765-2). Eight bytes do not fit in a single frame, so there are two:

```
4C0   10 08 22 00 1E 00 00 01      first frame, length 8
4C8   30 ..                        flow control from the cluster: wait for it
4C0   21 00 1C                     consecutive frame
```

## Timing

- **Repeat the message every 0.5 s** with the current distance for as long as the alert lasts.
- **To end the alert, stop sending.** The box disappears after 2 to 3 seconds.
- The first box after the cluster has started can take about 3 seconds to appear.

## Sharing the box with navigation

The factory radio uses the same identifier for its own turn instructions.

- **If the sender is the radio**, hold back the turn instruction while an alert is shown,
  otherwise the two alternate. A turn that is close, say within 300 m, should win.
- **If the sender is a separate device**, two transmitters with the same identifier can disturb each
  other's frames, above all while the radio is guiding. The clean solution is a gateway: the
  device sits between radio and cluster, passes everything on and inserts the alert between two
  complete messages. **This variant has not been tested here.** If you build one, please report
  how it behaves.

## Compatibility

| Cluster | Reaction |
|---|---|
| with this mod | sign, distance and bar |
| factory | hides the navigation box until the next normal instruction, draws nothing wrong |
