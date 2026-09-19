# Interface font source

Inter is distributed under the SIL Open Font License; see Inter-OFL.txt.
Source: https://github.com/google/fonts/tree/main/ofl/inter
Downloaded 2026-09-19. Inter.ttf SHA256:
29160a80ff49ddcab2c97711247e08b1fab27a484a329ce8b813d820dc559031

`tools/ui_font.py` prepares the checked-in native coverage asset in
`sw/font/ui.ufont`. The guest loads and rasterizes it; the running emulator
has no host-font dependency. Regeneration requires Pillow with FreeType.

Noto Sans Mono uses the SIL Open Font License; see NotoSansMono-OFL.txt.
Source: https://github.com/google/fonts/tree/main/ofl/notosansmono
Downloaded 2026-09-19. NotoSansMono.ttf SHA256:
2cb2adb378a8f574213e23df697050b83c54c27df465a2015552740b2769a081
The fourth native style supplies smooth fixed 12 by 20 pixel document cells.
