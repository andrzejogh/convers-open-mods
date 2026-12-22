# Colour themes

The factory has two themes in `Settings > Colour themes`. `add_theme.py` adds rows to the **end**
of that list and leaves the existing ones alone.

| Theme | Folder |
|---|---|
| **Onyx**: graphite and muted wine | [onyx/](onyx/README.md) |

More will follow. Each theme is a folder with a `theme.json`, a short README and screenshots.

```bash
python build.py --vbf YOUR_APP.vbf --out new.vbf --theme themes/onyx/theme.json
```

Repeat `--theme` to add several. On a factory image the first one becomes row 3. On an image that
already has six themes it becomes **row 7**.

## Make your own theme

Copy `onyx/theme.json` and change the colours:

```json
{
  "name": "My theme",
  "day":   { "3": "15181D", "27": "925063" },
  "night": { "3": "0E1115", "27": "753C4D" }
}
```

- Keys are palette entries 1..254, values are `RRGGBB`.
- An entry you leave out keeps the colour of the factory **Dark** theme.
- `night` is used while the lights are on. Make it clearly darker than `day`.
- The name is shown as written in every language, at most 19 Latin-1 characters.

### Which entry does what

| Entry | Role |
|---|---|
| 3 | panel background |
| 27 | accent colour |
| 28..40 | edges between accent and panel (icons) |
| 41 | watermark behind the Bluetooth screen |
| 26 | frame lines |
| 64, 65, 66 | selection bar: two highlights and the fill |
| 118 | lower half of the selection bar, coolant tick, some lamps |
| 70 | area around the car picture |
| 97, 126, 137..141, 143..145, 147, 148 | shadow of the car: entry 70, darker |
| 121 | screen titles |

**Leave these alone:** 0 and 255 (transparency), 98..117, 179..184 and 193 (warning lamps and
tell-tales). 240 and 241 also stay factory. Entry 118 is a judgement call, because it colours a few
lamps too; Onyx changes it.

Tips that saved us time:

- Keep the order of brightness within a group. The factory uses neighbouring entries for shading
  and smooth text edges, and swapping them makes edges look dirty.
- White text on the selection bar needs contrast of about 4.6:1 by day.
- Judge a theme by letting the firmware redraw the screen. Recolouring an old screenshot gives
  wrong pixels, because images such as the light pack pick their nearest colour while drawing.

## How it works

| Step | 14.12 | 15.07 |
|---|---|---|
| `clut_select(mode)`: loads the palette of a theme. At `+0x12` modes 2 and up are sent to the new code | `0x3EB66` | `0x3E8DE` |
| copy palette to RAM / send it to the display | `0x3EB46` / `0x3EAEE` | `0x3E8BE` / `0x3E866` |
| OK handler of the Colour themes screen: replaced by a loop over all rows | `0x4BE84` | `0x4BC84` |
| pointers to the screen descriptor, moved to a longer copy | `0x4C080`, `0x4CB14` | `0x4BE80`, `0x4C914` |

- **Palette:** 256 entries of 4 bytes, `[unused][B][G][R]`. Mode = row number, starting at 0.
- **Day and night:** the firmware calls `clut_select` again when the lights change, so the new
  code only asks `is_day()` and picks one of two tables.
- **Screen descriptor:** a `0x7C`-byte header (row count and visible rows at `+0x3C`, pointer to
  itself at `+0x50`), then `0x48` bytes per row: 11 name pointers, one per language, at `+4`, and
  the address of the radio dot at `+0x40`.
- **Radio dot without extra RAM:** the unused top byte of palette entry 244 (245 for the next
  theme, and so on) is 1 only in that theme's own tables. Loading the palette sets the dot.

A row takes about 2.9 KB in `0x0F2000..0x0F5000`, so four fit.
