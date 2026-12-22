# Speed-camera alerts

A speed-camera sign with the distance and the countdown bar, drawn in the cluster's navigation box.

| Type | Meaning |
|---|---|
| `0x1C` | speed camera ahead |
| `0x1D` | start of an average-speed section ahead |
| `0x1E` | driving inside a section, distance to its end |

## Two styles to choose from

| `board` (default) | `ring` |
|---|---|
| ![board](img/board.png) | ![ring](img/ring.png) |
| blue board, white camera | red ring, black camera |

```bash
python build.py --vbf YOUR_APP.vbf --out new.vbf --speedcam --speedcam-style board
python build.py --vbf YOUR_APP.vbf --out new.vbf --speedcam --speedcam-style ring
```

Both understand the same messages. The style is only a matter of taste.

**The cluster only displays the alert.** It does not know where cameras are. Something has to send
the message: a modified radio, a phone with a CAN adapter, a small ESP32 box, anything.

That is why the message is the important part. **[PROTOCOL.md](PROTOCOL.md) describes it, and we
suggest that everybody uses the same one.** Then every sender works with every cluster, whoever
made them.

A factory cluster that receives such a message hides the navigation box for a moment and draws
nothing wrong, so a sender does not have to know which cluster it talks to.

Check whether speed-camera warnings are legal where you drive. In some countries they are not.

## How it works

The cluster already draws turn instructions: an image, a distance and a bar. Types `0x15..0x1F` are
unused in the factory firmware: a check refuses them, and their drawing routines are empty.

| | 14.12 | 15.07 |
|---|---|---|
| type check, let our three types through | `0x68BB8` | `0x68A40` |
| table of drawing routines, word `(type - 3) * 4` | `0x0D2904` | `0x0D3140` |
| image position | 334, 36 | 334, 36 |
| image size | 58 x 80 | 58 x 80 |

Distance and bar are factory code. **Never use a type above `0x25`** (except the factory's `0x30`):
the drawing table has no bounds check.

The signs are drawn by functions in [`speedcam.py`](speedcam.py). Your own 58 x 80 PNGs work too:
`speedcam.py --cam-png`, `--sec-png`, `--secin-png`. That script writes a raw image without the
flash checksum correction, so finish it with the balancing step from `build.py`.

An on/off switch can be added by whoever builds a menu: `patch(..., flag=ADDRESS)` makes the code
read a RAM byte, 0 = behave like the factory.
