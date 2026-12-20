# DOOM on T27

Play the classic episodes in a T27 window. The guest reads the
directory, builds the map, resolves the player's starting sector, handles
movement and draws the scene. The guest accepts raw and packed IWADs. The optional Python launcher
packs the supplied file, builds a separate disk and starts the emulator.

## Use your own IWAD inside T27

Use a complete, episode-based DOOM IWAD such as the original or Ultimate
DOOM `DOOM.WAD`. A patch WAD (PWAD) or a DOOM II map set won't work.
The optional DOOM desktop includes the game and File Transfer. The
standard T27 desktop alone does not include the game.

If you already have the DOOM desktop disk, you can switch WADs without
running Python. Keep a copy of the disk for the original WAD and saves.
From the repository root, this creates a play disk on first use and reopens it on later runs.

```powershell
if (-not (Test-Path -LiteralPath build/doom/play.timg)) {
    Copy-Item -LiteralPath build/doom/doom.timg -Destination build/doom/play.timg -ErrorAction Stop
}
.\build\rust\release\t27-gui.exe --rom build/doom/rom.bin --disk build/doom/play.timg --disk-out build/doom/play.timg
```

1. Quit DOOM inside T27 so the old WAD is closed. Open **Applications > File Transfer**.
2. In Windows, open **t27-transfer.exe** beside the emulator. Add your IWAD,
   set the destination folder to `/apps` and press **F2** on the queued file
   to set its name to exactly `doom.wad`.
3. Choose **Packed binary (DOOM WAD)** and **Send package**. The transfer
   app packs the original file automatically. **Raw files** also works
   when the disk has enough free space. Raw uses one guest word per byte.
   Packed uses one word per five bytes plus a length word. A replacement
   needs space for both files until the upload finishes.
4. If prompted, click **Allow replacements** in the guest and **Replace**
   in Windows. Wait for 100%, then **Stop sharing** and open
   **Applications > DOOM**. Start a new game after changing IWADs.

Boot `play.timg` directly again to keep the change. Rebuilding through
the Python launcher creates a disk from the host IWAD you specify.
See [File Transfer](FILE_TRANSFER.md) for the command-line equivalent.

## Run from a checkout

Supply your own classic episode IWAD. Keep it outside Git. From the project
root in PowerShell, with the project's usual Python environment:

```powershell
$python = 'C:/anaconda3/envs/general_env_2/python.exe'
& $python tools/doom.py
& $python tools/doom.py 'D:\Games\DOOM.WAD'
& $python tools/doom.py _local/DOOM.WAD --map E2M1
& $python tools/doom.py --sound --music
```

The first command uses `_local/DOOM.WAD` and boots a dedicated T27
desktop with the game open. After quitting, choose **Applications** and
open **DOOM** to play again. The game runs as a restricted application
with private storage. Its manifest requests network access only when
you enable loopback audio. Allow time for the initial texture loads.

The second command accepts an IWAD anywhere on your computer.
The third command starts a separate developer viewer at a specific
map using the terminal. The default T27 system image stays unchanged.

On Windows the fourth command enables effects and music. You can use
either flag alone. The default launch is silent. The launcher decodes
DMX samples in memory and listens on a temporary loopback port. The
guest sends effect names over the modem. The Windows PCM mixer plays
three simultaneous voices at 11,025 Hz, using the original channel
priorities for common effects. Monster attacks, wakeup calls, deaths and
explosions use distance and stereo separation. Moving or turning updates
active voices without restarting the sample. The guest tracks up to 64
recent sound origins for the duration of their WAD samples.

For music the guest selects a track, parses the MUS events and sends
timestamped MIDI messages over the same connection. The launcher loops
the score on the default Windows MIDI output. This keeps the tempo
independent of rendering. Episode 4 reuses tracks from earlier episodes
according to the [original track table](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/s_sound.c#L208-L216).
See the [MUS event mapping](https://github.com/chocolate-doom/chocolate-doom/blob/master/src/mus2mid.c)
and [Windows short message interface](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-midioutshortmsg).

## Playing

The player launcher accepts `-warp 2 3 -skill 4` for E2M3 on Ultra-Violence,
`-episode 3` for E3M1, or `-loadgame 0` for the first saved game. Skills run
from 1 to 5 and save slots from 0 to 5. A skill alone starts E1M1. Omit
these arguments for the title sequence. The separate `--map` option opens
the developer viewer.

Add `-fast`, `-respawn` or `-nomonsters` to change monster speed, enable
monster returns or omit enemies on fresh levels. Explosive barrels remain.
These options apply to the launch session. Title demos use their own flags.

Leave the title idle to watch the WAD's single-player 1.9 demos and
credit pages. Use `-playdemo path/to/run.lmp` to play a standalone single-player
DOOM 1.9 recording up to 128 KiB. The app returns to the title afterward.
You can also select a built-in recording by name, for example `-playdemo DEMO2`.

Use `-timedemo DEMO1` or `-timedemo path/to/run.lmp` for a headless benchmark.
The guest draws one frame per command without audio, a window or real-time
pacing. The launcher reports elapsed wall time including guest boot and
level load. Check the command count and stop reason before comparing speeds.
An early death or a level exit can end a run before the demo marker.

Use `-record run.lmp` to start a fresh single-player recording, optionally
with `-warp`, `-skill` and monster switches. The destination must be new.
Press Q to finish recording and close the game. The first death, end of
level, change of game or recording limit also stops capture. Quit the T27
session to export the file. Recording uses the classic four-byte command
format and quantizes turns to 1/256 of a circle during play. Cheats are
disabled during recording.
The guest reads [recorded commands](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/g_game.c)
in [title sequence order](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/d_main.c).
Playback can diverge because collision, AI and random number consumption
still differ. A key or click opens the main menu during playback.

Press a key or click at the title. Choose **New Game**, an episode and
a skill. **Hurt Me Plenty** is selected initially. Use Up and Down to
highlight a row, Enter to select, Left and Right to adjust, Backspace to
return one page, or Esc to close the menu. You can also point and click.
The menu uses the IWAD's original lettering, skull cursor and pictures.

| Input | Action |
| --- | --- |
| Up / Down or W / S | Move forward / backward |
| Left / Right or A / D | Turn |
| Alt + Left / Right, Alt + A / D or comma / period | Strafe |
| Shift | Run while moving |
| Ctrl or left mouse button | Fire, hold for repeated fire with most weapons |
| Space | Use a door or switch, restart after death |
| 1 to 7 | Select weapon, with 1 switching fists and chainsaw |
| Mouse left / right | Turn, or strafe while holding the middle button or Alt |
| Mouse forward / back | Move forward / backward |
| Right mouse button | Move forward |
| Double-click the right or middle button | Use |
| Tab | Toggle automap |
| Minus / equals | Shrink / enlarge the view |
| Pause | Pause or resume |
| Esc | Open the menu and release the pointer |

Live play, recording and playback run the same simulation at 35 game ticks
per second. Live turns keep finer angles than the single byte stored in
a demo. Holding a direction builds momentum. Tapping
an arrow gives a small movement or turn. Holding left or right accelerates
the turn after five ticks. WASD uses the same commands, including Alt to
strafe. The [command speeds](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/g_game.c),
[thrust and view bob](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/p_user.c)
and [friction](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/p_mobj.c)
follow the original single-player calculations. The build generates the
8,192 fine angles and 2,049 slope samples used for wall slides. Each forward
and sideways impulse rounds independently before friction. Collision checks use square footprints and trace the three leading
corners to slide along angled walls. Wall contact and the remaining slide use 16.16 coordinates. Sector lookup,
trigger tests and many object positions still use rounded map coordinates.
Player contact uses the fractional player position. A pickup must be
within 36 units on both axes and between 8 units below and 56 units above
the player's feet. Ground monsters check steps, drops and headroom across
their width. Flying monsters can float over drops and adjust altitude
toward a target.

The emulator captures relative mouse motion during play while its window
has focus. At the default Mouse Sensitivity of 5, a full turn takes 2,048
horizontal counts. Adjust it under **Options**. Forward and strafe track
double-clicks separately in game ticks, with a 20-tick timeout. Maximize before entering play
or press Esc to release the pointer. The picture, menus and status bar scale
together to fit the window at the original 320 by 200 pixel ratio.

In the automap,
F toggles follow mode, G toggles the grid, M marks a spot, C clears marks,
0 toggles the overview and minus / equals change zoom. Turn follow off to
pan with the arrows or WASD. In follow mode the same keys move the player.
Combat, mouse movement, weapons and hazards continue with the map open.
The grid uses the level's BLOCKMAP origin. Holding a zoom key changes
scale by a factor of 1.02 per tic. With the optional English source header
installed, the map shows the original level title beside its marker.

F1 opens the second help page in Ultimate DOOM. Press Backspace to see
the controls, or choose **Read This!** from the main menu. F2 saves,
F3 loads and F4 opens sound volume at the sound effects slider. F5 toggles
detail. F6 selects a quicksave slot the first time you save with it. F9 loads
that slot. Ordinary F2 and F3 saves and loads leave the selection alone.
F7 ends the game, F8 toggles messages, F10 quits and F11 cycles brightness.
Answer confirmation prompts with Y or N. Use Space or Ctrl to finish
the running tally, then press again to show the next map. After four
seconds or another press, the level begins.

Changes between title pages, play, level results and finales use the
[original melt](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/f_wipe.c).
The guest shifts adjacent pairs of source columns on a 35 Hz clock and
pauses gameplay deadlines while the image changes.

Episode endings use the [original finale sequence](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/f_finale.c).
To include the English story screens, put id's
[d_englsh.h](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/d_englsh.h)
in `_local/linuxdoom-1.10/` before building. The build reads the four episode stories
and the automap level titles. Without the stories, the ending goes directly
to the WAD artwork.
Episode 3 scrolls across the two panorama patches and plays the END frames.
Esc opens the main menu over the finale.

The [original key and button defaults](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/m_misc.c),
[menu definitions](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/m_menu.c),
[status bar](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/st_stuff.c)
and [world map layout](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/wi_stuff.c)
guide the T27 player. The renderer, movement, monster behavior and timing
still differ. Mouse aim has 1,024 directions. The five skill choices use
the three IWAD placement masks. The easiest skill
reduces damage, the two extreme skills give extra ammo and Nightmare
shortens enemy delays. On Nightmare, dead monsters that count toward kills
can return at their original positions. After the death animation and 12
seconds, each gets a 5 in 256 chance every 32 ticks. Occupied spots block
the return. A guard's dropped weapon or clip stays where it fell.

## Classic typed codes

Type these during play. The game reads the sequence on key-down.
WASD still moves and turns while a code is being entered.

| Code | Effect |
| --- | --- |
| `iddqd` | Toggle god mode |
| `idfa`, `idkfa` | Fill weapons, ammo and armor, with keys for `idkfa` |
| `idspispopd`, `idclip` | Toggle passing through walls |
| `idbehold` | Follow with V, S, I, R, A or L to toggle a power |
| `idchoppers` | Give the chainsaw and one tic of invulnerability |
| `idclev21` | Start E2M1 with the current difficulty. Replace 21 with the episode and map |
| `idmus23` | Play the E2M3 track when music is enabled |
| `idmypos` | Show heading and fixed-point coordinates |
| `iddt` | With the automap open, cycle through revealed lines, objects and normal view |

## Developer viewer

Use `--map E1M1` or the guest command `doom E1M1` for diagnostics and
automated routes. The following controls and the detailed walkthrough
instructions below use the viewer layout.

| Input | Action |
| --- | --- |
| W / S or up / down | Walk forward / backward |
| G | Run forward up to 192 units. Start near a ledge to cross a short gap. |
| A / D or left / right | Turn by 22.5 degrees |
| 1 through 7 | Select an owned weapon in textured first person |
| J | Attack with the selected weapon |
| Space | Use a nearby door, lift, switch or exit |
| 0 | Return to the player start or fit the overhead map |
| [ / ] | Load previous / next map in directory order |
| M | Overhead map with position and direction |
| Arrows, +, - | Pan and zoom the overhead map |
| V | Return to the first-person view |
| X | Toggle textured scenery with sprites and flat geometry |
| I | Switch the first-person footer between inventory and controls |
| F | Pause or resume enemies and idle animation |
| K / L | Save / restore one checkpoint |
| R | Restart after death or replay after episode completion |
| N | Start the next available episode after finishing one |
| P / T | Palette / title picture |
| Esc or Q | Exit the viewer |

The default build lives in `build/doom`. A custom `T27_BUILD_TAG` selects
a different build directory. `--build-only` leaves a ROM and `doom.timg`
there. Rebuilding replaces that disposable image. The image contains the
supplied data. Keep disk images and IWAD files out of Git. Neither the optional program
nor its data is installed on the normal desktop disk.

## Checkpoints

Press F2 between shots, select one of six slots, enter a name and press
Enter. In the viewer use K to save
and L to restore, including after death or changing maps. A save keeps
the player, inventory, remaining power-up time, actors, pickups,
switches, moving sectors, map exploration, secrets and enemy projectiles
in flight. Version 14 keeps all 8,192 missile bearings. Earlier files
convert their 1,024 directions when loaded. Version 13 adds flying monster height and climb state.
Version 12 added monster recoil. Version 11 keeps the randomized initial animation phases.
Version 10 preserves eye height and recovery speed during a stair
step or a hard landing. Version 9 also stores active monsters in decision order, with
their targets, remaining delays, movement and attack states. Saving
mid-shot preserves the weapon pose, queued switch and firing deadline. Version 8
introduced power-up times in game tics. Earlier saves convert remaining
seconds to tics on load. Player saves include the name, difficulty,
fine aim, level time, gameplay random index, respawn timers, loose drops, movement and active missiles. The viewer writes version 4. Both read older files,
with fresh exploration for versions 1 through 3. Saves earlier than version 9 restart enemy alerts on load.

Play launches and `--build-only` reuse compiled guest programs under
the build directory when their source and executable hashes match.
`--check` rebuilds the guest from source. Every launch repacks the IWAD
and builds the disk with the selected permissions.

The launcher keeps a play disk at `_local/doom-saves/<SHA-256 of IWAD>.timg`.
Exit the emulator normally to keep changes. On the next launch with the
same IWAD it copies `doom.sav`, `doom2.sav` through `doom6.sav` and
`options.cfg` onto the new disk. Legacy `doom.cfg` files are preserved
and ignored. Quit the game to save options. The desktop uses
`/data/apps/doom/` and the standalone developer
viewer uses `/apps/`. The launcher transfers these files between both
layouts. Choose Load Game to resume. The guest checks the format version, length and checksum.
The game displays a warning if it cannot write a save. The play
disk contains game data, so keep it private. A plain guest command such
as `doom E1M1` keeps the checkpoint in memory for that session only.
`--check` and `--build-only` leave the play disk alone.

## Weapons

You start with fists, a pistol and 50 bullets. Walk over a weapon to
collect and equip it. Use Ctrl or the left mouse button to attack. A weapon
change requested during an attack takes effect after the firing sequence.
Weapons lower and rise six pixels per tic, with firing disabled during
the change. Saves retain the transition and queued weapon. The developer
viewer uses J for individual attacks and F to freeze enemies and floor
damage while leaving movement, pickups and weapon controls available.

| Key | Weapon | Cost per attack | Guest combat rules |
| --- | --- | --- | --- |
| 1 | Fists or chainsaw | None | Roll 2 to 20 damage in even steps. Punch within 64 units or saw within 65. Press 1 again to toggle once you have the saw. |
| 2 | Pistol | 1 bullet | 5, 10 or 15 damage |
| 3 | Shotgun | 1 shell | Seven pellets, 5 to 15 damage each, followed by a pump cycle |
| 4 | Chaingun | Up to 2 bullets | Two shots of 5 to 15 damage each. The second follows your current aim. |
| 5 | Rocket launcher | 1 rocket | 20 to 160 direct damage plus a 128-unit blast. Nearby blasts can hurt you and push you across gaps. |
| 6 | Plasma rifle | 1 cell | 5 to 40 damage on contact |
| 7 | BFG | 40 cells | 100 to 800 direct damage, followed by 40 rays from the player. |

The player uses the [original bullet damage and spread rules](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/p_pspr.c).
The [weapon states](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/info.c)
fire the pistol four tics into its cycle and the shotgun three tics in.
A single pistol tap fires straight. Holding fire adds spread. Each bullet
or shotgun pellet rolls 5, 10 or 15 damage. When the local
`_local/linuxdoom-1.10/m_random.c` reference is present, the build includes
id's byte table for gunfire and monster returns. Otherwise T27 supplies
the random bytes. The engine still consumes them in a different order
from a DOS demo. The developer viewer keeps fixed
10-damage bullets and a repeatable shotgun pattern for route tests.

The guest checks the [diagonal across the target's box](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/p_maputl.c)
and [aims through openings](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/p_map.c)
up to 1,024 units away. Bullets travel up to 2,048 units. A low opening
can expose the legs of a monster, and shots can reach a higher ledge.
A pistol, shotgun or chaingun round can open a type 46 door, raise a type
24 floor or raise and retexture a type 47 platform. A nearer enemy or
solid wall blocks it. The opening round stops at a closed door.
Bullets leave rising puffs on solid walls and barrels. Hits on living
targets use the three blood frames with gravity and damage-dependent
lifetimes. These short-lived effects share depth sorting with teleport fog.

Player missiles and impacts share 96 slots. Rockets travel 20 units per
tic. Plasma and BFG shots travel 25. Their initial aim includes vertical
autoaim. You can turn, change weapons or launch more shots while earlier
ones are in flight. Rocket blasts also affect the direct target unless it
is immune to splash damage. The BFG's [spray](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/p_pspr.c)
uses the original launch angle and the player's position when the spray fires.
The developer viewer retains single-projectile timing for scripted routes.

[Barrels](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/info.c)
have 20 HP and can take two to four pistol hits. The five explosion
frames run independently of recoil. The fourth frame deals damage up
to 128 units from the nearest side of a target's box, subject to line
of sight. Chained barrels run their own timers. The cyberdemon and
spider mastermind are immune to the barrel blast. Saves preserve an
explosion in progress.

Death animations in the game run on their own timers and resume across
saves. Heavy damage can trigger the alternate death sequence for troopers,
shotgunners and imps. Lost souls disappear at the end of their sequence.
A boss triggers its level action on reaching its final death state.

Dead monsters immediately stop blocking shots and movement. Shotgunners
leave a shotgun with four shells. Troopers leave five bullets. Walk over
a drop to take it. Picking it up leaves the corpse in place.

## Enemy encounters

In the player app, monsters check their own field of view, including
when behind the player. [Sight](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/p_sight.c)
uses the WAD's REJECT matrix and BSP to test visibility through openings.
[Gunfire](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/p_enemy.c)
can cross one sound-blocking line along an open path. Closed doors stop
sound. Each idle monster checks for the player and remembered gunfire on
its own ten-tic cycle. Ambush monsters require sight before reacting to gunfire.
The developer viewer retains four alert slots and a 768-unit range
for its route replays. Leaving first person in the viewer clears active alerts.

The player uses [monster attack sequences](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/info.c)
and [attack rules](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/p_enemy.c).
Guards shoot one or three pellets with independent spread and damage
rolls. Imps, barons and cacodemons use melee attacks up close and throw
fireballs at range. Cyberdemons launch volleys of three rockets. Lost
souls charge. Pain can interrupt an attack. Monster missiles use the
same 96 slots as player projectiles. A wall, barrel or another monster
can intercept them. A projectile survives the death of its shooter.

Green armour absorbs a third of damage and blue armour half, rounded
down and limited by the remaining armour. On death the weapon lowers, the
view drops to six units above the floor and turns toward the attacker at
five degrees per tic. Press Space after death to
restart the map. The developer viewer uses R and retains stationary
ranged attacks and fixed damage for route replays.

Alert monsters keep pursuing their target out of sight. They try the
direct diagonal, the two axes, the previous heading, then sweep the
remaining directions before reversing. Diagonal steps carry fractional
distance between decisions. Collision tests use integer map coordinates. Monsters can intercept
one another's shots and retaliate with melee, hitscan or missile attacks.
The damage source takes priority for 100 chase decisions. A dead target
releases that priority. Saves from before version 9 reacquire targets on load.

## Inventory

Walk up to an item to collect it. The first successful pickup displays
the inventory. A full slot leaves the item in place. The footer shows
health, armour, bullets, shells, rockets and cells, in that order.
The next six positions show blue, yellow and red cards in uppercase
and skull keys in lowercase. The final six positions show the keys for
owned pickups in order (1, 3, 4, 5, 6, 7). The 1 indicator means the
chainsaw is available. The starter pistol is always available on 2.
Press Space within 64 units of a manual door. A colour lock accepts
either the matching card or the matching skull. The key stays in your
inventory. A missing key shows a colour prompt above the view. Manual
door actions 1, 31, 117 and 118 and locked actions 26 through 28 and 32 through 34
use the same opening speed. Switches 99 and 133 through 137 check the
matching colour before opening tagged doors. The gap grows as the ceiling rises.
You can shoot through it once the shot clears the door, then walk
through when the gap is tall enough. In the game, raise-and-return doors
hold for 150 tics (about 4.3 seconds), then close. Normal doors move
2 units per tic and fast doors move 8. Using a manual raise door again
reverses its direction. They reopen for a
player on the sill or a live monster in the sector. Saving retains the
remaining hold time. Open-stay doors and developer replay doors stay up.

Backpacks double ammunition capacity once. Health and armour bonuses
can take you above 100. Power-ups reset between maps. Returning to
the start with 0 keeps the inventory, removed items and opened doors.
Loading a map with the bracket keys starts a fresh inventory.

### Power-ups

The last five status columns show active effects when there is no
combat message. F pauses timed effects. Partial invisibility and suit
protection use simplified rules.

| Mark | Pickup | Effect |
| --- | --- | --- |
| S | Radiation suit | Blocks ordinary floor damage for 60 seconds |
| I | Invulnerability | Blocks incoming damage for 30 seconds |
| V | Partial invisibility | Doubles the warning time for ranged attacks for 60 seconds |
| L | Light amplification | Lights walls, floors and sprites for 120 seconds |
| B | Berserk | Restores at least 100 health and increases fist damage to 100 for the map |

In the game, hazardous floors deal damage every 32 tics while the
player is on the ground. Sector types 4 and 16 can leak through a
radiation suit. The final trap bypasses the suit and leaves at least
one health point for the exit check. Select
fists with 1 to use berserk. The chainsaw keeps its regular damage.

## Level progression

Face a switch within 64 units and press Space. A solid wall in front
of the switch blocks use. Other actions fire when you walk across a
line. A switch can affect several distant sectors with the same tag.
On E1M1, try the back of the pillar in the west room, then head back
to the east side of the starting area to find the new outdoor passage.

To finish E1M1, go north and east through the first door, cross the
zigzag walkway and continue south through the two doors. Turn west in
the final room and use the exit switch. E1M2 starts immediately. Health,
armour, weapons, selected weapon, ammunition and backpack carry over.
Keys, active attacks and enemy alerts reset. F pauses enemies on both
sides of a transition. Lift timers keep running. The three-second lift
wait begins at the bottom and counts time spent waiting for input plus 28 ms per key. Drawing
the scene and processing the input do not use up the wait.

The action numbers follow the original [line triggers](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/p_spec.c),
[switches](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/p_switch.c)
and [floor actions](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/p_floor.c).
T27 resolves surface transfers when the motion starts. Repeatable buttons
restore their original texture after 35 tics. A second press keeps the
first deadline. One-shot switches stay pressed.

| Action | Switch types | Walk-over types |
| --- | --- | --- |
| Open tagged doors | 29, 61, 63, 103, 111, 112, 114, 115 | 2, 4, 86, 90, 105, 106, 108, 109 |
| Close tagged doors | 42 | 3, 75 |
| Close and reopen after 30 seconds | | 16, 76 |
| Lower floors to lowest neighbour | 23, 60 | 38, 82 |
| Lower floors to highest neighbour | 45, 102 | 19, 83 |
| Leave an eight-unit lip | 70, 71 | 36, 98 |
| Lower lifts and return after three seconds | 21, 62, 122, 123 | 10, 88, 120, 121 |
| Build eight-unit stairs | 7 | 8 |
| Build sixteen-unit stairs | 127 | |
| Move floor to lowest adjacent ceiling | 101 | 5, 91 |
| Raise to next higher floor | 18 | |
| Raise and copy the switch-side floor texture | 20 | 22 |
| Start / stop cycling platforms | | 87 / 89 |
| Raise a crushing floor | 65 | 56 |
| Start normal or fast crushers | | 25, 73 / 6, 77 |
| Stop crushers, retaining direction | | 57, 74 |
| Lower ceiling once to eight units above floor | | 44, 72 |
| Raise by 24 / 32 units and copy the floor | 14 (32) | 59 (24) |
| Raise by 24 units | | 58 |
| Raise by shortest lower texture | | 30 |
| Lower and copy the adjoining surface | | 37 |
| Raise ceiling to highest neighbor | | 40 |
| Brighten / dim / match darkest neighbor | | 13 / 35 / 104 |
| Lower pillar and raise ring to match surrounding floor | 9 | |
| Player or monster teleport, once / repeat | | 39 / 97 |
| Monster-only teleport, once / repeat | | 125 / 126 |
| Exit / secret exit | 11 / 51 | 52 / 124 |

The lowest adjacent ceiling can be below the current floor. In E4M7
this lets a raised platform drop to the height of the opening. To use
a recessed switch, face it through the opening between the sectors.

On E1M2, head east for the red card, then return west through the
locked door. Take the north lift down, clear the room and press the
switch on the north wall. Follow the narrow passage east to the exit.
Two optional mechanisms are the shootable door in the southwest and
the switch that levels a pillar and its surrounding ring in the west.

In E1M3, the west passage leads to both routes. For the normal exit,
take the north door and raise the island at the pool. Collect the blue
card, return through the west passage and unlock the east door. Walk
toward the stairs to trigger them and let them finish rising before
climbing. The exit leads to E1M4.

For the secret exit, use the recessed switch west of the passage to
open the northwest route. Cross the timed platform and follow the
narrow passage to the switch that raises the bridge near the start.
Ride the lift back up, return to the starting room and cross the bridge.
Fight through the room at its far end and open the concealed east door
to find the E1M9 switch.

In E1M9, take the yellow card in the west, then unlock the east wing
for red. Open the red door in the west and use the south switch. This
exposes blue in the middle of the demon pack. Go north through the
blue door, drop off the west side and follow the low corridor around
to the switch. It raises the bridge. Take the southwest lift back up,
cross the bridge and use the exit to return to E1M4.

In E1M4, head northwest from the first door, then south to blue.
Use the southwest blue door and follow the passage north to yellow.
Press the switch beside the yellow door before going through. Follow
the raised crossing west to the exit into E1M5.

In E1M5, walk east to trigger the bridge, return west and cross from
the high landing. Clear the far end and go west for yellow. Unlock
the west lift, circle the pit and use the east-facing switch. Ride the
lift back and follow the newly opened passage east. The narrow door
at the far end opens even with a gap under it. Loop north and west
to blue. Use the switch south of the card and head north to the exit.

In E1M6, pick up red in the east and use the southwest red door
to reach blue. Unlock the blue door and use the far southeast switch.
Return to the yellow card, open the yellow door and go north to the
switch. Take the low west passage into the pit. The east-facing
switch opens the way north past the spectres to the exit.

In E1M7, ride the eastern lift for yellow, then the western lift for
red. Return to the red door near the start. Approach the blue card
from the east and stand against the ledge. Go south, unlock the blue
door and loop around to the back of the switch room. Press the switch,
return to the east passage and follow it to the exit.

In E1M8, lower the wall ahead, then collect the shotgun and shell boxes
in the west alcove. Ride the north lift and defeat both barons. The
arena wall drops after the second kill. Go north, use the switch west
of the stairs and climb to the teleporter. If you paused combat with F,
resume in the final room. At 10 health or less the episode ends.
Press R to replay the map, brackets to change maps or Esc to leave.

Sector types 7, 5 and 4/16 inflict 5, 10 and 20 damage respectively
once a second, subject to armour. Sector 11 also deals 20 and triggers
the ending. Changing views or pressing F suspends the timer. A slow
redraw cannot cause a burst of accumulated damage.

Teleporters work from the front side. You arrive facing the direction
of the destination marker. Landing on monsters kills them. A solid
decoration, intact barrel or low ceiling prevents the jump and keeps
a one-shot trigger available. Monsters cannot telefrag the player.
Some landing pads must be lowered first. To try the first E2M1 jump,
press W 17 times, A four times, then W twice.

Exits look up the next map by name. Secret exits lead to M9, which
returns to M4, M6, M7 or M3 in episodes 1 through 4 respectively.
In the viewer an ordinary exit on M8 displays an episode completion message.
Press N to start the next episode with a fresh inventory when available.
R restarts the current map.
An unavailable destination leaves you on the current map.

Spectres and the partially invisible weapon use the original 50-step
sequence of neighbouring pixels darkened through COLORMAP row six.
The renderer maps packed display colours back to palette entries, so
duplicate colours can resolve to the first matching index.

The game uses the IWAD's PLAYPAL damage, berserk, pickup and radiation
palettes. Invulnerability and light amplification select fixed COLORMAP
rows. The status face reacts to the direction of attacks, sustained fire
and newly collected weapons.

## Scope and limits

The textured view shows monsters, pickups and decorations using the
single-player placement flags for easy, medium or hard. The developer
viewer defaults to medium. Saves retain the chosen placements and
version 1 checkpoints load on medium. The angle from each
object to the camera determines its sprite rotation. Monsters and some
items and decorations cycle through idle frames. The flat view hides
sprites but keeps the same movement and pickup rules.

The developer viewer uses discrete movement. A 16-unit radius,
56-unit height and 24-unit step limit approximate a player. Monsters,
barrels and selected decorations block movement using approximate radii
and a common 56-unit height. Pickups normally require a clear path and at most
24 units of horizontal and vertical separation. Items on high ledges
can be reached from below if they are at most 56 units up and less
than 36 units away horizontally.

The game moves floors on the same 35 Hz clock as doors. Lifts move
4 units per tic (8 for blazing lifts), wait 105 tics at the bottom
and reverse if the rider runs out of headroom. Normal stairs move a
quarter unit per tic, turbo stairs 4, and the pillar and ring each move
half a unit. Fractional movement accumulates until a whole unit is visible.

In the developer viewer, doors, lifts and floors update every 100 ms while
idle. Walking or firing also advances travel so a queue of keys can
cross a doorway or board a lift between redraws. Stairs and rising
floors advance 16 units per step, descending floors and lifts 40.
Door ceilings rise 24 units per timed step or 56 per input step.
Walk-triggered doors start with player clearance so the crossing
that triggers them can finish.
The viewer changes both donut heights immediately. In the game the pillar
and ring move half a unit per tic. The ring takes the sampled outer flat
and loses its sector effect on completion.
Permanent changes show a pressed
switch when a matching SW2 texture exists.

In E2M8 and E3M8, defeating the last cyberdemon or spider mastermind
respectively ends the episode. In E4M6, the last cyberdemon opens
the tagged doors. In E4M8, the last spider mastermind lowers the exit
floor. The developer viewer skips the game intermissions.

In the game, normal crushers move one unit per tic, slowing to one
eighth of a unit on contact. Fast crushers move two units per tic.
Occupants take 10 damage every fourth tic while being crushed.
Stopped crushers retain their direction across saves. In the developer
viewer crushers move every 100 guest milliseconds. F pauses crusher motion
along with enemies and damaging floors. The frozen developer routes
skip walk-over traps that close doors, raise crushing floors or start
cycling platforms. In live play a stopped platform remembers its direction
and any remaining wait. Rising crushing floors stop eight units below
the target ceiling.
In the game, walls marked 48 scroll one texel per tic. Liquid surfaces
and animated walls advance every eight tics, including the fire, slime,
blood, rock and fountain sequences present in the IWAD. Sector lights use the neighboring minimum brightness and 35 Hz
timers for glow, fire, flashing and synchronized or staggered strobes.
The current brightness and time to the next change survive a save. Visible effects schedule a new scene after at least 250 guest
milliseconds, leaving more time after an expensive frame. Weapon and
enemy events take priority. The developer renderer uses static surfaces.
The game samples the sky by viewing angle, with texture row 100 at the
horizon. The game uses 16 brightness bands, 48 wall and sprite scales,
and the floor distance lookup. Axis-aligned walls get the original
one-band directional adjustment. Weapon flashes light nearby surfaces.
Distance rounding and wall texture alignment can still differ. Two-sided middle textures such as grates and vines
use transparent posts. Each screen column retains up to 16 layers.
The renderer draws them over the room, then reapplies foreground
posts where animated sprites or projectiles intersect them.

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

The player uses 35 Hz level time for standing monsters, pickups and decorations.
Walking frames follow chase steps. Full-bright frames bypass sector shading.
The diagnostic viewer advances idle frames every 250 ms. While the camera
is still, the renderer restores the geometry under the previous sprites,
repaints the visible list in depth order and uploads the changed column
groups. After a redraw, idle animation waits for twice the measured
render time before it can update again. Input wakes the guest immediately.
Views without animated objects sleep until input or a timeout.
Up to 16 queued events share one redraw. A shot ends the batch so the
flash appears before the next action. In the game, monsters due together
act before the next redraw. A late frame can process up to eight groups of
decisions per iteration. The developer viewer advances one enemy event per
picture and holds each weapon stage for at least 120 guest milliseconds.

The T27 assembly loops in `columns.tasm` assume a
640 by 400 canvas, 320 column pairs and three trytes per word. Keep those
strides synchronized with `display.t27`. Close walls reuse the last
shaded pixel while the rounded texture row stays the same. Sky columns
sample the full-height viewport without distance shading.

Movement keeps nearby line and thing indices in map order. The per-step
query filters those lists again for reach. A moving actor invalidates
the thing list. Moving floors and doors change heights, so collision
always checks the live opening. A map load invalidates both lists.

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
weapon timing, pellet spread, projectile paths, blast cover, drops,
line of sight, ammunition, pursuit, armour and death.
The third command reads every episode map in the guest. The last
compares map counts, player positions and sectors
against independent host parsing, checks damaged copies and captures each
start. Omit `--screens` for the headless checks alone. The screen tests
pause enemies and animation for repeatable comparisons and assume the
default display and font. They check the map label, palette membership,
movement of the view on rotation, and reset. They don't establish pixel parity with the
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
& $python tests/reliability/doom_viewer.py --encounter
& $python tests/reliability/doom_viewer.py --live
& $python tests/reliability/doom_viewer.py --app
& $python tests/reliability/doom_viewer.py --starts
```

The `--app` check compares desktop captures to pixels decoded directly
from the local IWAD. It clicks New Game, saves, transfers the save to a
fresh disk and fires via Ctrl and the mouse. A guest replay walks E1M1
in movement ticks and saves at the exit switch. The desktop test resumes
that save, uses the switch, checks the results, quits, relaunches from
Applications and continues to E1M2.

The `--live` check includes an uninterrupted Hurt Me Plenty run from
E1M1 through the yellow door to the west lift in E1M5. The guest checks
for the key before using the door and verifies that the player crosses
alive. It then circles the pit and checks that the east passage switch
activates. It steers with movement, turn, fire and
use commands. Enemies remain active and inventory carries between levels.

The `--starts` check exercises the opening of all 36 levels on each
placement mask in the player controller. It renders each start, fires the
pistol, moves, turns, uses, saves, advances live enemy turns and
projectiles, then restores and redraws. The longer navigation tests
below cover the exits separately.

The headless part of `--live` plays through Hangar, Nuclear Plant and
Toxin Refinery on Hurt Me Plenty. It uses steering, attack and Use inputs
with enemies, doors and floor motion running on the command clock. Each
intermission checks that health and ammunition carry over to the next map.

The desktop `--live` check finishes E1M1 twice with enemies and hazards
active. Waiting under fire inside the first door must cost health while
still allowing the player to reach E1M2 with the starting ammo.

The headless `--encounter` test keeps enemies active and advances
their turns explicitly. It checks that the closed door hides the player,
takes one shotgun hit, interrupts the guard's next attack with pistol
fire and equips the dropped shotgun. In E4M8 it repeats an imp attack
twice. Standing still takes a hit and a sidestep avoids the fireball.

### Weapon checks

To try the shotgun on E2M5, pause enemies with F, press W twice and
open the door with Space. Fire the pistol three times with J, waiting
for recovery after each shot. Press W six times to collect the drop.
Press 3 to equip the shotgun. The shell count should read S004.

Run the following test with the classic E2M5 layout. It checks the
drop, shell count, pump recovery and a checkpoint restored after
changing maps. A separate
disposable disk replaces five unused multiplayer starts with pickups
to exercise the remaining weapons and power-ups without changing
the original IWAD. It checks the five HUD indicators, light amplification
and a berserk punch.

```powershell
& $python tests/reliability/doom_viewer.py --weapons
```

### Progression check

On the supplied IWAD, the desktop test walks E1M1 with enemies paused,
uses the exit and checks HP101 and B050. It compares the resulting scene
pixel for pixel with a fresh E1M2 start and checks the E1M1 pillar switch
before and after use.

```powershell
& $python tests/reliability/doom_viewer.py --progression
```

The E1M2 test collects the red card and fires 14 pistol shots with
enemy movement paused. It checks that E1M3 matches a fresh spawn
with health and ammunition carried over and the card cleared.
The E2M1 test compares the view after teleporting with a separate
disk where the player starts at the destination.

```powershell
& $python tests/reliability/doom_viewer.py --plant --teleport
```

The longer E1M3 replay tests both routes from a fresh start. It leaves
enemies frozen and lets the lift and stair timers run. The test checks
the destination map, ammunition, armour, health and key reset.

```powershell
& $python tests/reliability/doom_viewer.py --refinery
```

The E1M9 and E1M4 through E1M7 tests start each map with a
pistol, pause enemy movement and check the destination, health, armour,
ammunition and cleared keys after using the exit.

```powershell
& $python tests/reliability/doom_viewer.py --military --command --lab --central --computer
```

Use `--anomaly` to check the final room and completion message or
`--episode` to run all nine maps including both E1M3 exits. Each replay
starts separately. The E1M8 replay resumes combat after teleporting.

### Continuous campaign

These checks use the same route through the secret exit, E1M9 and
the E1M8 finale. Health, ammo and equipment carry across transitions.
The run switches to the shotgun in E1M7 because it arrives with
17 bullets. Enemies and hazards are paused until the final trap.

```powershell
& $python tests/reliability/doom_viewer.py --campaign-cli
& $python tests/reliability/doom_viewer.py --campaign
```

The first command runs the guest controls without a display. It skips
presentation delays, advances outstanding weapon and platform timers,
checks the map sequence and inventory, and restarts after the ending.
See `campaign-cli.log` for guest instructions including boot and map loads.
The second command runs a single desktop session and reads the completion
message, health and remaining ammunition from the final screenshot.

### Later episodes

```powershell
& $python tests/reliability/doom_viewer.py --shores --inferno --flesh --finales --episodes
& $python tests/reliability/doom_viewer.py --finale-screen E4M8
& $python tests/reliability/doom_save.py
& $python tests/reliability/doom_audio.py
```

Each of these three tests checks the normal exit from a pistol start
before taking the secret route through the full episode.

`--shores` checks E2M5's normal exit via the southern stairs and the
door behind the demons in the north. It then plays every Episode 2 map
twice. First it starts each map
with a pistol. Then it carries inventory from E2M1 through E2M5's secret
exit, E2M9 and E2M6 through E2M8. In E2M6 the route collects blue, red and
yellow in that order. In E2M7 it lowers the red card pedestal, unlocks
the switch and raises the bridge to the exit.

`--inferno` plays Episode 3 from pistol starts and continuously. In E3M6
run southwest from the island onto the smaller pad for the normal
route. Collect the blue skull, use the western switch and return to
the pad room to leave through the east opening. The secret route uses
rocket recoil to reach E3M9. When returning to the exit passage in
E3M9, use the switch, step past its line, then press Use again to
open the red door.

`--flesh` plays all nine Episode 4 maps from pistol starts and again
with inventory carried through E4M2's secret exit to E4M9, then from
E4M3 through E4M8. In E4M2, run from the stair landings to reach the skull
switches. Shoot the barrel on the narrow staircase. Cross the upper
platform to open the central pad, then return to it to telefrag the
Cyberdemon. Head north through the demons for the normal exit. For the
secret exit, use the switch and hurry southwest to the temporary
opening in the lava pit. In E4M9, run south from the east side of the
starting room to reach the yellow skull walkway.

- **E4M3** Use the west switch under the red skull pillar. Return to
  the west pad, collect the blue skull to the north and exit east.
- **E4M4** Cross the trigger in the southeast to lower the red skull
  gates. Ride the lift twice.
- **E4M5** Collect all three skulls. Walk along the narrow path and
  use G for the last stretch.
- **E4M6** Press Space against the central lift. The side you approach
  determines the destination. Start west and run the gap for blue. Go
  north for yellow, using the blue switch to the east and the pillar
  switch to the west. Approach from the east for the yellow lock,
  bridge and stairs to red. Take the south route for the Cyberdemon
  and pick up plasma and cells along the way.
- **E4M7** Approach the red key ledge from the east. Go through the
  red door and take the west lift. The recessed switch behind the
  baron raises the bridge.

`--finales` plays E2M8, E3M8 and E4M8 from pistol starts. Use
`--finale-screen` with one of those names for a desktop replay.
These routes freeze enemy activity and floor damage with F. They test
movement, pickups, weapons, switches and exits under those conditions.
`--episodes` checks exit and boss triggers directly across the four
episodes. It skips navigation.

The save test uses separate guest boots, rebuilds and damaged saves.
The audio test decodes all 36 level scores, checks event timing and sends
guest sound events and the E1M8 score through a silent receiver. It
checks channel replacement, panning, distance and clipping. It
does not test the sound of the MIDI device or speakers.

### Rendering benchmark

```powershell
& $python tests/reliability/doom_viewer.py --frame-bench
& $python tests/reliability/doom_viewer.py --render-bench
& $python tests/reliability/doom_viewer.py --render-check
```

The `--frame-bench` test uses the interactive GUI budget of 100,000 guest
instructions per turn. It warms the texture cache, turns through 16 headings
in Hangar at each of two window sizes and checks sampled surface pixels.
It prints guest milliseconds for rendering, composition and presentation.
The game is frozen during these turns. A third batch runs 16 live frames
at 1000 by 625 with forward and fire held, advancing eight game ticks per
redraw to exercise the largest input backlog. Guest timings measure
instruction cost and exclude most host work. The GUI writes wall-clock
flush timestamps to `frame.log` at the batch boundaries. The test uses
those intervals to report frames per second on the host. The frame rate
depends on the host, level and number of active enemies.

`--render-bench` draws the start of each Episode 1 map at four headings with
the real guest renderer. The table reports guest milliseconds spent
drawing each view, including texture cache misses. The total instruction
count also includes startup and loading the maps. The benchmark skips
desktop composition and writes `render-cli.log` in the test directory.
Use the same IWAD for comparisons.

`--render-check` compares 144 framebuffer checksums with
`tests/reliability/doom_views.txt`. Each row records the starting view
and the next three quarter turns for one map. The baseline uses the
12,408,292-byte four-episode IWAD. Different releases or intentional
changes to the renderer can produce different pixels. Review the
affected views before changing the baseline. The guest writes separate
logs for each episode so checksum work stays out of the benchmark.
