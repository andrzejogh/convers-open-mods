# 21 characters of CD / MP3 text

The CD screen of the cluster cuts titles, artists, albums, file names and folders to 14 characters,
although there is room for more.

![Factory and patched](img/cd_stock_vs_patch.png)

*15.07, the same made-up title and artist. Left: factory, `Example song t`. Right:
`Example song title nu`.*

```bash
python build.py --vbf YOUR_APP.vbf --out new.vbf --cd-text
```

## This is only half of the way

**The factory radio also cuts the text to 14 characters before it sends it.** We measured that on
the Blaupunkt MCA. With such a radio you will see no longer text until the radio sends more. The
cluster half is here, ready for a radio or another sender that does.

What the sender must do: on CAN `0x4C1` (MM-CAN, ISO-TP, flow control `0x4C9`) send
`[field][text][00]` with up to 21 characters.

| Field | |
|---|---|
| `0C` | title |
| `28` | artist |
| `08` | album |
| `27` | file name |
| `0B` | folder |

One thing works with the factory radio already: a track that has an artist but no title tag shows
its **file name** in the first line instead of an empty line.

## Where the limit is

| Step | 15.07 | Limit |
|---|---|---|
| the radio's message | | 14 |
| field handlers, table `0x8F620` | `0x63E6E..0x63F20` | 15 |
| line builder and pixel fitter | `0x640D8`, `0x6407E` | 162 pixels |
| text entry in the **graphics** partition | `0x300BF520`, `0x300BF54C` | **14** |

The last row is the surprise: the limit is part of the screen description, not of the code.

## How the patch works

It does not touch the graphics. The factory buffers stay as they are, and longer copies are kept
beside them:

1. The five field handlers run as before, then the new code stores up to 21 characters.
2. The two lines are built again from the long copies, using the factory's own cleaner and fitter.
3. When the screen asks for one of these two lines, it gets the long version, but only if the
   factory line is the beginning of it. An outdated copy can therefore never appear.

The copies need 160 bytes of RAM, taken from the lower end of the stack guard band (see
[AGENTS.md](../AGENTS.md#memory-map)). The pixel fitter still applies, so a line of wide letters
ends earlier than 21.

14.12 has the same code at other addresses; both sets are in [`cd_text.py`](cd_text.py).
