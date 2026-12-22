# convers-open-mods

**Free, open recipes for changing the Ford Convers+ instrument cluster firmware.** One place,
several small projects, each with an explanation and a script. Written for people who modify
their own cluster and for the AI agents that help them.

| Project | What you get | |
|---|---|---|
| **[Colour themes](themes/README.md)** | one more row in `Settings > Colour themes`, with day and night colours. First theme: **[Onyx](themes/onyx/README.md)** | ![Onyx](themes/onyx/img/main_day.png) |
| **[Light pack](light-pack/README.md)** | the car picture shows which lights are on: position, low, high, flash, fog, rear, turn signals. **Rally edition**: a flash of the high beams shows instantly. Drawn by an AI model, Claude Opus 5.5 | ![Light pack](light-pack/img/low.png) |
| **[Speed-camera alerts](speedcam-alerts/README.md)** | a camera sign with the distance in the navigation box, and an **[open message format](speedcam-alerts/PROTOCOL.md)** any device can send | ![Camera](speedcam-alerts/img/sign.png) |
| **[21-character CD / MP3 text](cd-text-21/README.md)** | longer titles and artists on the CD screen instead of 14 characters | ![CD text](cd-text-21/img/cd_stock_vs_patch.png) |

Everything here is public and free for everyone. That is the point of the repository: take it,
use it in your own firmware, change it, share it.

## Supported firmware

| Application | Version | |
|---|---|---|
| `CS7T-14C026-CG` | 15.07 | factory image |
| `CS7T-14C026-CD` | 14.12 | factory image, and images already modified by others where the bytes a mod needs are untouched |

Any other version is refused. The graphics partition is never changed.

## Quick start

You need Python 3.8+ and **your own** application VBF. No Ford firmware is included here.

```bash
python build.py --vbf YOUR_APP.vbf --out new.vbf \
    --theme themes/onyx/theme.json --light-pack --speedcam --cd-text
```

Leave out what you do not want. The script checks every byte it replaces, refuses an image it does
not recognise, corrects the cluster's internal flash checksum and reads the finished VBF back. It
does not talk to the car: flash the file with the tool you normally use.

## Before you flash

- A failed flash can **brick the cluster**: no speedometer, no warning lamps. Recovery may need
  JTAG or a replacement unit.
- **Back up your firmware and EEPROM first** and check the copies.
- Never publish your dumps: they contain Ford code and may contain your VIN.
- Unofficial, not endorsed by Ford, no warranty. You do this at your own risk ([LICENSE](LICENSE)).

## What has been tested

| | In a car (Mondeo MK4 facelift, 15.07) |
|---|---|
| Speed-camera alerts | works |
| Onyx | works |
| Light pack, with the instant flash | works |
| CD / MP3 text | installed; the factory radio still sends 14 characters |

The install scripts for Onyx and the light pack are a newer version than the one in that car. They
and everything for 14.12 were checked in simulation only. Feedback from other cars is welcome.

## Using an AI agent

Point it at [AGENTS.md](AGENTS.md). It holds the rules that prevent broken images: address
conventions, the memory map, the flash checksum and what must never be touched.

## Contributing

New themes, light packs and corrections are welcome. A theme is one small text file
([how to make one](themes/README.md#make-your-own-theme)). Please do not add firmware files or
anyone else's work without their permission.

## Related

- [convers-bt-audio](https://github.com/andrzejogh/convers-bt-audio): track titles on the
  Bluetooth audio screen, with a [flashing walkthrough](https://github.com/andrzejogh/convers-bt-audio/blob/main/docs/FLASHING.md)
- [convers-gauge-sweep](https://github.com/andrzejogh/convers-gauge-sweep): needle sweep at
  ignition on

## Thanks

m0rtal and [@wojtkowiak](https://github.com/wojtkowiak), for ideas and knowledge about this cluster.
The code and drawings here were written for this project; none of theirs is included.
