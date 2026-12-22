# Onyx

A dark theme: graphite panel, one muted wine accent, white digits. The night version is softer so
that it does not glare.

**Anyone may use this theme in any way they like**, unchanged or as a starting point.

| Day | Night |
|---|---|
| ![day](img/main_day.png) | ![night](img/main_night.png) |
| ![list, day](img/list_day.png) | ![list, night](img/list_night.png) |

*Factory 15.07 image with Onyx added.*

| | Day | Night |
|---|---|---|
| Panel (3) | `15181D` | `0E1115` |
| Accent (27) | `925063` | `753C4D` |
| Selection bar (66) | `925063` | `632B3C` |

```bash
python build.py --vbf YOUR_APP.vbf --out new.vbf --theme themes/onyx/theme.json
```

All colours are in [theme.json](theme.json). Entries that are not listed there, including the
warning-lamp colours, stay factory. Entry 118 is changed so that the selection bar has one hue; a
few lamps drawn with the same entry turn wine as well. Delete `"118"` from both lists to keep the
factory red there.

If you add Onyx to a firmware by another route, only the two colour lists matter. The rest of this
repository is one way of installing them.
