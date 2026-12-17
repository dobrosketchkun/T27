"""Decode ordinary host PNGs inside the guest, within View's memory budget."""
from pathlib import Path
import io
import random
import struct
import subprocess
import sys
import zlib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do
from PIL import Image


def chunk(kind, data):
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))


def fixtures():
    # Every filter, ring wrap, overlapping matches, and multiple IDAT chunks.
    for filter_kind in range(5):
        width, height = 256, 64
        row = bytes((23, 71, 199)) * width
        raw = bytearray()
        previous = bytes(len(row))
        for _ in range(height):
            raw.append(filter_kind)
            for i, value in enumerate(row):
                left = row[i - 3] if i >= 3 else 0
                above = previous[i]
                corner = previous[i - 3] if i >= 3 else 0
                p = left + above - corner
                paeth = min((left, above, corner), key=lambda v: abs(p - v))
                prediction = (0, left, above, (left + above) // 2, paeth)[filter_kind]
                raw.append((value - prediction) % 256)
            previous = row
        packed = zlib.compress(raw, 0 if filter_kind == 0 else 6)
        header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
        yield b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + b''.join(
            chunk(b'IDAT', packed[i:i + 997]) for i in range(0, len(packed), 997)
        ) + chunk(b'IEND', b'')
    # First-row Up has no reference. Then repeat nonuniform data twice,
    # change only the last byte (with wrap), repeat again and use Paeth.
    # Exercise literals and history matches with the same scanlines.
    blank = bytes(27)
    raw = b"".join(bytes([kind]) + residual for kind, residual in [
        (2, blank), (0, bytes(range(229, 256))), (2, blank), (2, blank),
        (2, blank[:-1] + bytes([3])), (2, blank), (4, blank),
    ])
    header = struct.pack(">IIBBBBB", 9, 7, 8, 2, 0, 0, 0)
    for level in (0, 6):
        yield (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header)
               + chunk(b'IDAT', zlib.compress(raw, level)) + chunk(b'IEND', b''))
    for mode in ('L', 'LA', 'P', 'RGBA', 'RGB'):
        size = (1920, 1088) if mode == 'RGB' else (128, 96)
        picture = Image.new(mode, size)
        if mode == 'P':
            picture.putpalette([v for i in range(256) for v in (i, 255 - i, i // 2)])
        picture.putdata([
            ((x * 7 + y * 3) % 256 if mode in ('L', 'P') else
             ((x * 7) % 256, 255) if mode == 'LA' else
             ((x * 7) % 256, (y * 3) % 256, (x + y) % 256, 255) if mode == 'RGBA' else
             ((x * 7) % 256, (y * 3) % 256, (x + y) % 256))
            for y in range(size[1]) for x in range(size[0])
        ])
        output = io.BytesIO()
        picture.save(output, format='PNG', bits=8)
        yield output.getvalue()

    # Narrow rows, small palettes and noisy data give the matcher
    # different distances and lengths than the repeated scanlines above.
    rng = random.Random(2701)
    for width, height, colors in [(1, 3000, 4), (37, 111, 2), (189, 55, 256),
                                  (500, 70, 8), (9, 9, 5), (17, 809, 3)]:
        image = Image.new('RGB', (width, height))
        palette = [tuple(rng.randrange(256) for _ in range(3)) for _ in range(colors)]
        image.putdata([rng.choice(palette) for _ in range(width * height)])
        output = io.BytesIO()
        image.save(output, format='PNG')
        yield output.getvalue()


def reference_pixels(image, isa, mkimage):
    """Pack Pillow's RGB bytes independently using the display's balanced levels."""
    span = isa.PIXEL_WHITE - isa.PIXEL_BLACK
    levels = [isa.PIXEL_BLACK + i * span // 255 for i in range(256)]
    base = span + 1
    raw = bytearray()
    for r, g, b in struct.iter_unpack('BBB', image.tobytes()):
        pixel = (levels[r] * base + levels[g]) * base + levels[b]
        raw.extend(mkimage._word_bytes(pixel))
    return bytes(raw)


def run(local_disk=None):
    do.require_conda_env()
    tas = do.tas_module()
    import mkimage
    samples = list(fixtures())
    samples.extend((ROOT / 'sw/pictures' / name).read_bytes() for name in ('tall.png', 'testcard.png'))
    built_in = len(samples)
    checked = 0
    if local_disk:
        def walk(tree):
            for name, node in tree.items():
                if node[0] == 'dir':
                    yield from walk(node[1])
                elif name.lower().endswith('.png'):
                    yield bytes(mkimage._word_at(node[1], i) for i in range(len(node[1]) // 6))
        samples.extend(walk(mkimage.read_tree(Path(local_disk).read_bytes())['workspace'][1]))
    _, paths = do.program_sources('sw/app/view')
    sources = [(p.as_posix(), p.read_text(encoding='utf-8').replace('func main()', 'func original_main()'))
               for p in paths if p.suffix == '.t27']
    matches = Path(__file__).with_name('png_matches.t27')
    sources.append((matches.as_posix(), matches.read_text(encoding='utf-8')))
    source = '''func verify(ok) { if ok == 0 { puts("FAIL PNG ") puts(pic_trouble) newline() exit(1) } }
func main() {
    var began = 0
    var limits[3]
    limits[0] = 729 limits[1] = 9 limits[2] = 6
    verify(syscall(SYS_AUTHORITY, 1, AUTH_SANDBOX, "/") == 0)
    verify(syscall(SYS_LIMITS, 1, limits) == 0)
'''
    files = {}
    for index, data in enumerate(samples):
        image = Image.open(io.BytesIO(data)).convert('RGB')
        width, height = image.size
        name = f'case{index}.png'
        files[name] = ('file', mkimage._words(data), False)
        source += f'puts("PNG {index}: {width}x{height}\\n")\nverify(read_all("/cases/{name}") >= 0)\n'
        source += 'began = ticks() verify(viewer_decode() == 0) putnum(ticks() - began) puts(" guest ms\\n")\n'
        source += f'verify(pic_width == {width} && pic_height == {height})\n'
        if index < built_in:
            files[f'expected{index}'] = ('file', reference_pixels(image, tas.generated.isa, mkimage), False)
            source += f'check_pixels("/cases/expected{index}")\n'
            checked += width * height
        else:
            # Arbitrary local collections may not fit alongside full reference images.
            for x, y in [(0, 0), (width // 2, height // 2), (width - 1, height - 1)]:
                r, g, b = image.getpixel((x, y))
                source += f'verify(pic_pixels[{y * width + x}] == rgb(level_of({r}), level_of({g}), level_of({b})))\n'
        source += 'free(file) file = 0 free(pic_pixels) pic_pixels = 0 heap_trim()\n'
    # Force both ring pointers to wrap at different offsets within one
    # overlapping match. Each scanline has filter Sub and samples 7,31,1,7,31.
    # Filtering a completed line must leave the history untouched.
    source += '''
    out_base = alloc(HISTORY_BYTES * 3)
    out_at = HISTORY_BYTES - 2 out_slot = out_at out_room = out_at + 18
    out_base[out_slot - 3] = 1 out_base[out_slot - 2] = 7 out_base[out_slot - 1] = 31
    pic_width = 5 pic_height = 3 pic_pixels = alloc(15 * 3)
    png_channels = 1 png_colour = PNG_GREY png_stride = 5 png_used = 0 png_y = 0
    png_row = alloc(6 * 3) png_above = alloc(6 * 3)
    fill_level_table()
    verify(put_out(-1) < 0 && put_out(256) < 0)
    verify(inflate_match(3, 18) == 0)
    verify(out_slot == 16 && out_at == out_room && png_y == 3 && png_used == 0)
    var expected[5]
    expected[0] = 7 expected[1] = 38 expected[2] = 39 expected[3] = 46 expected[4] = 77
    var pixel = 0
    while pixel < 15 {
        let shade = level_of(expected[modulo(pixel, 5)])
        verify(pic_pixels[pixel] == rgb(shade, shade, shade))
        pixel = pixel + 1
    }
    verify(out_base[13] == 1 && out_base[14] == 7 && out_base[15] == 31)
    free(png_row) free(png_above) free(pic_pixels) free(out_base)
    check_matches()
'''
    source += 'puts("PNG decode checks passed\\n") exit(0)\n}\n'
    sources.append(('png-check.t27', source))
    assembly = do.tcomp_module().compile_sources(sources)
    do.BUILD.mkdir(parents=True, exist_ok=True)
    generated = do.BUILD / 'png-check.tasm'
    generated.write_text(assembly, encoding='utf-8')
    asm, memory = tas.assemble_files([generated] + [p for p in paths if p.suffix == '.tasm'], origin=tas.generated.isa.PROGRAM_BASE)
    programs = {name: ('file', mkimage._sectored(do.build_texe('sw/user/' + name)[1]), True) for name in ('sh',)}
    programs['png-check'] = ('file', mkimage._sectored(tas.to_texe(memory, asm.entry())), True)
    image = do.BUILD / 'png-check.timg'
    image.write_bytes(mkimage.build_tree(do.build_texe('sw/kernel')[1], {'system': ('dir', programs), 'cases': ('dir', files)}))
    with (do.BUILD / 'png-check.log').open('wb') as output:
        result = subprocess.run([str(do.FAST_CLI), '--rom', str(do.build_rom()), '--disk', str(image), '--max-steps', '0'],
                                input=b'png-check\nexit\n', stdout=output, stderr=subprocess.PIPE, timeout=1800)
    output = (do.BUILD / 'png-check.log').read_text(encoding='utf-8', errors='replace')
    print(output)
    assert result.returncode == 0 and 'PNG decode checks passed' in output and 'FAIL' not in output, result.stderr
    print(f"ok: {checked:,} pixels matched Pillow across {built_in} built-in PNGs")
    return 0


if __name__ == '__main__':
    raise SystemExit(run(sys.argv[1] if len(sys.argv) > 1 else None))
