# Native WAD walkthrough

Explore a classic DOOM episode map in a T27 window. The guest reads the
directory, builds the map, resolves the player's starting sector, handles
movement and draws the scene. The host packs the supplied file, builds a
separate disk and starts the standard emulator.

## Run

Supply your own classic episode IWAD. Keep it outside Git. From the project
root in PowerShell, with the project's usual Python environment:

```powershell
$python = 'C:/anaconda3/envs/general_env_2/python.exe'
& $python tools/doom.py
& $python tools/doom.py _local/DOOM.WAD --map E2M1
```

The first command uses `_local/DOOM.WAD` and starts at E1M1. The second
chooses a file and a starting map. The launcher types the command in the
guest shell. Allow time for the initial texture loads. If you exit to that
shell, type `doom E1M1` to start again.

| Input | Action |
| --- | --- |
| W / S or up / down | Walk forward / backward |
| A / D or left / right | Turn by 22.5 degrees |
| Space | Open a nearby type 1 manual door |
| 0 | Return to the player start or fit the overhead map |
| [ / ] | Load previous / next map in directory order |
| M | Overhead map with position and direction |
| Arrows, +, - | Pan and zoom the overhead map |
| V | Return to the first-person view |
| X | Toggle textured scenery with sprites and flat geometry |
| F | Freeze sprites on their first frame or resume animation |
| P / T | Palette / title picture |
| Esc or Q | Exit the viewer |

The default build lives in `build/doom`. A custom `T27_BUILD_TAG` selects
a different build directory. `--build-only` leaves a ROM and `doom.timg`
there. Rebuilding replaces that disposable image. The image contains the
supplied data. Keep it and screenshots local. Neither the optional program
nor its data is installed on the normal desktop disk.

## Scope and limits

The textured view shows monsters, pickups and decorations using the
single-player placements for medium difficulty. The viewer selects a sprite rotation
based on the direction from each object to the camera. Monsters and some
items and decorations cycle through idle frames. The flat view shows just the geometry.

This is an interactive walkthrough. Movement is discrete. A 16-unit radius,
56-unit height and 24-unit step limit approximate a player. Manual doors
open immediately and stay open until the map is reloaded. The viewer
doesn't simulate actors, weapons, damage, lifts, switches, level completion,
sound or saves. Lighting, sky projection and texture alignment are
approximations. Masked middle textures are omitted.

The loader targets classic `E#M#` IWADs with a bottom-up BSP, contiguous
subsectors, 64 by 64 flats, and a 320 by 200 title patch. It supports up to
8,192 directory entries, 4,096 vertices, linedefs, sidedefs and segments
each, 2,048 subsectors, 1,024 sectors, and composite textures of up to
32,768 pixels. It reads up to 8,192 placements per map and uses classic
sprite patches of up to 32,768 pixels between `S_START` and `S_END`.
Unknown object types and missing frames are skipped. Use trusted data.
A successful map check covers the geometry read by the viewer.
It cannot verify every texture, gameplay resource or mod.

## Storage and rendering

`/apps/doom.wad` starts with the original length in octets. Subsequent
words hold five little-endian octets each, zero-padded at the end. These
40-bit positive values fit in a balanced 27-trit word. The guest seeks in
word units and unpacks only requested ranges. This encoding is private to
the optional disk. Ordinary T27 binary imports still use one word per byte.

`sw/optional/doom` uses the user runtime. The renderer walks the BSP from
front to back, clipping each column against the remaining opening through
the sectors. It uses the IWAD's palette and light tables and caches wall
composites and flats. Each column retains the depth and vertical extent
of up to 16 successive openings. Further openings close that column for
sprites. The guest rejects hidden objects before loading patches, then
draws the rest from far to near through the openings in front of them.
The 24-entry sprite cache uses a separate transparency value so palette
index zero remains visible.

The guest clock selects an idle frame every 250 ms. While the camera
is still, the renderer restores the geometry under the previous sprites,
repaints the visible list in depth order and uploads the changed column
groups. Views without animated objects sleep until input or a timeout.
Up to 16 queued events share one redraw.

The T27 assembly loops in `columns.tasm` assume a
640 by 400 canvas, 320 column pairs and three trytes per word. Keep those
strides synchronized with `display.t27`.

## Verification

```powershell
& $python do.py test fast
& $python tests/reliability/doom_motion.py
& $python tools/doom.py --check
& $python tests/reliability/doom_viewer.py --screens
```

The first two commands need no IWAD. The guest fixture covers movement,
packed octets, spawn flags, patch cropping, rotation, transparency and
clipping through portals. The third reads every episode map
in the guest. The last compares map counts, player positions and sectors
against independent host parsing, checks damaged copies and captures each
start. Omit `--screens` for the headless checks alone. The screen tests
freeze animation for repeatable comparisons and assume the default display and font. They check the map label, palette
membership, movement of the view on rotation, and reset. They don't
establish pixel parity with the original engine.
