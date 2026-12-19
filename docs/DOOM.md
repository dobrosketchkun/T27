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
| J | Fire the pistol in the textured first-person view |
| Space | Open a nearby type 1 manual door |
| 0 | Return to the player start or fit the overhead map |
| [ / ] | Load previous / next map in directory order |
| M | Overhead map with position and direction |
| Arrows, +, - | Pan and zoom the overhead map |
| V | Return to the first-person view |
| X | Toggle textured scenery with sprites and flat geometry |
| I | Switch the first-person footer between inventory and controls |
| F | Pause or resume enemies and idle animation |
| R | Restart the current map after death |
| P / T | Palette / title picture |
| Esc or Q | Exit the viewer |

The default build lives in `build/doom`. A custom `T27_BUILD_TAG` selects
a different build directory. `--build-only` leaves a ROM and `doom.timg`
there. Rebuilding replaces that disposable image. The image contains the
supplied data. Keep it and screenshots local. Neither the optional program
nor its data is installed on the normal desktop disk.

## Pistol

Press J once per shot. Wait for the pistol to return to its ready pose
before firing again. Each shot uses one bullet. The inventory footer
shows the remaining count after B and the last result (MISS, HIT, KILL
or EMPTY). With F enabled, you can still move, collect items and fire.
Recoil and falling animations still work.

The pistol traces a horizontal ray from eye level up to 1,024 map units.
It selects the nearest living monster by centre depth within its radius
and checks the intervening walls and openings at the height of the shot.
A hit deals a fixed 10 damage. Dead monsters stop blocking movement and
shots immediately. Their sprites fall during the flash and recoil and
remain on the floor until the map reloads. The player cannot yet aim
vertically or shoot barrels.

## Enemy encounters

In textured first-person view, up to four nearby monsters can be alert
at once. A monster can join this group when it comes into view or takes
a hit within 768 map units. Once alerted it can attack from behind.
Switching to another view or pressing F clears the group and cancels
pending attacks. Returning to live play lets visible monsters alert again.

The group takes turns. Watch the red warning above the view. You have
at least 1.5 guest seconds to get behind cover or kill the attacker.
The guest checks line of sight again when the attack lands. Ranged
monsters attack from where they stand. Demons, spectres and lost souls
move directly toward you and can strike within 72 units. Back away to
dodge them. Their movement checks walls, monster barriers, other solid
objects and elevation changes. They cannot navigate around obstacles.

A hit costs 10 to 35 points before armour. Green armour and armour
bonuses absorb a third of the damage, blue armour half, rounded down
and limited by remaining armour. The red number in the footer shows
the health lost. At zero health, R reloads the current map and resets
your position, health, inventory, enemies, pickups and doors. Esc exits.

This is a simplified encounter model. It uses eye-level sight checks,
direct damage and a shared attack timer. Monsters do not fire travelling
projectiles, open doors, hear distant shots or fight each other.

## Inventory

Walk up to an item to collect it. The first successful pickup displays
the inventory. A full slot leaves the item in place. The footer shows
health, armour, bullets, shells, rockets and cells, in that order.
The next six positions show blue, yellow and red cards in uppercase
and skull keys in lowercase. The last six mark the shotgun, chaingun,
rocket launcher, plasma rifle, chainsaw and BFG in pickup type order.
These are ownership indicators. Only the starting pistol fires. Keys
do not yet unlock doors.

Backpacks double ammunition capacity once. Health and armour bonuses
can take you above 100. Timed power-ups remain scenery. Returning to
the start with 0 keeps the inventory, removed items and opened doors.
Loading a map with the bracket keys starts a fresh inventory.

## Scope and limits

The textured view shows monsters, pickups and decorations using the
single-player placements for medium difficulty. The angle from each
object to the camera determines its sprite rotation. Monsters and some
items and decorations cycle through idle frames. The flat view hides
sprites but keeps the same movement and pickup rules.

This is an interactive walkthrough. Movement is discrete. A 16-unit radius,
56-unit height and 24-unit step limit approximate a player. Monsters,
barrels and selected decorations block movement using approximate radii
and a common 56-unit height. Pickups require a clear path and at most
24 units of horizontal and vertical separation. Manual doors
open immediately and stay open until the map is reloaded. The viewer
doesn't simulate lifts, switches, level completion, sound or saves.
Lighting, sky projection and texture alignment are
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
groups. After a redraw, idle animation waits for twice the measured
render time before it can update again. Input wakes the guest immediately.
Views without animated objects sleep until input or a timeout.
Up to 16 queued events share one redraw. A shot ends the batch so the
flash appears before the next action. Both flash and recoil get at least
120 guest milliseconds after their respective frames are presented.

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
packed octets, spawn flags, patch cropping, rotation, transparency, portal
clipping, animation timing, object collisions, inventory limits,
pistol timing, line of sight, ammunition, pursuit, armour and death.
The third command reads every episode map in the guest. The last
compares map counts, player positions and sectors
against independent host parsing, checks damaged copies and captures each
start. Omit `--screens` for the headless checks alone. The screen tests
pause enemies and animation for repeatable comparisons and assume the
default display and font. They check the map label, palette membership, movement of the
view on rotation, and reset. They don't establish pixel parity with the
original engine.

For a manual pickup check with the classic episode maps, start E1M1.
Press D three times, then W nine times. The health bonus on the right
should bring up the inventory with HP101. For a collision check, start
E2M5, press F to pause enemies, press W twice, then Space. Walk
straight ahead until the monster blocks further progress. Press S to back away.

For the pistol check, start E2M5, pause with F and press J before
opening the door. Expect MISS. Then press W twice and Space. Fire three times, letting the
pistol recover between shots. Expect HIT, HIT and KILL with 46 bullets
left. Walk forward through the spot the monster occupied.

Run the automated check with the classic E2M5 layout and medium
difficulty placements. It uses separate starts for the closed door and
open door cases, so the three-shot case ends with 47 bullets.

```powershell
& $python tests/reliability/doom_viewer.py --pistol
```

To test a live encounter, start E2M5, press W twice and Space, then
stay in the doorway. The shotgunner warns, attacks and eventually kills
the player. Press R to restart. The automated test compares the restored
scene and inventory with a fresh start.

```powershell
& $python tests/reliability/doom_viewer.py --enemies
```
