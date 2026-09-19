// Driving the T27 from a page.
//
// No framework and no build step: the .wasm is what `cargo build` produces and
// this is what talks to it. Everything crossing the boundary is a number or a
// block of bytes, which is why there is no generator involved.

export async function boot({ wasm, rom, disk, canvas, output, ram = 43046721 }) {
  const module = await WebAssembly.instantiate(await fetchBytes(wasm), {});
  const t27 = module.instance.exports;

  // Rebuilt after anything that might grow the module's memory.
  const bytes = () => new Uint8Array(t27.memory.buffer);
  const give = (data) => {
    const pointer = t27.t27_alloc(data.length);
    bytes().set(data, pointer);
    return pointer;
  };

  const machine = t27.t27_create(ram);

  const romBytes = await fetchBytes(rom);
  if (t27.t27_load_rom(machine, give(romBytes), romBytes.length) !== 0) {
    throw new Error("the ROM would not load");
  }
  if (disk) {
    const diskBytes = await fetchBytes(disk);
    t27.t27_attach_disk(machine, give(diskBytes), diskBytes.length);
  }

  const context = canvas.getContext("2d");
  let image = null;
  let running = true;

  // Keys with a character of their own go as that character; the rest as the
  // negative codes from spec/devices.toml, so nothing needs an escape.
  const SPECIAL = {
    Escape: -1, ArrowUp: -2, ArrowDown: -3, ArrowLeft: -4, ArrowRight: -5,
    Home: -6, End: -7, PageUp: -8, PageDown: -9, Delete: -10, Insert: -11,
  };
  window.addEventListener("keydown", (event) => {
    let code = null;
    if (event.key in SPECIAL) code = SPECIAL[event.key];
    else if (event.key === "Enter") code = 10;
    else if (event.key === "Backspace") code = 8;
    else if (event.key === "Tab") code = 9;
    else if ([...event.key].length === 1) code = event.key.codePointAt(0);
    if (code !== null) {
      t27.t27_key(machine, BigInt(code), event.repeat ? 1n : 0n);
      event.preventDefault();
    }
  });

  window.addEventListener("keyup", () => t27.t27_key(machine, 1n, -1n));
  window.addEventListener("blur", () => t27.t27_key(machine, 1n, -1n));

  canvas.addEventListener("mousemove", (event) => {
    const box = canvas.getBoundingClientRect();
    const x = Math.round((event.clientX - box.left) * (canvas.width / box.width));
    const y = Math.round((event.clientY - box.top) * (canvas.height / box.height));
    t27.t27_mouse(machine, BigInt(x), BigInt(y), BigInt(event.buttons & 1 ? 1 : 0));
  });

  function drain() {
    const length = t27.t27_console_len(machine);
    if (length === 0 || !output) return;
    const buffer = t27.t27_alloc(length);
    const written = t27.t27_console_take(machine, buffer, length);
    output.textContent += new TextDecoder().decode(
      bytes().slice(buffer, buffer + written),
    );
    t27.t27_free(buffer, length);
    output.scrollTop = output.scrollHeight;
  }

  function paint() {
    const frame = t27.t27_frame(machine);
    if (frame === 0) return;
    const width = t27.t27_width(machine);
    const height = t27.t27_height(machine);
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
      image = context.createImageData(width, height);
    }
    const rgb = bytes().subarray(frame, frame + width * height * 3);
    const rgba = image.data;
    for (let i = 0, o = 0; i < width * height; i += 1, o += 3) {
      rgba[i * 4] = rgb[o];
      rgba[i * 4 + 1] = rgb[o + 1];
      rgba[i * 4 + 2] = rgb[o + 2];
      rgba[i * 4 + 3] = 255;
    }
    context.putImageData(image, 0, 0);
  }

  function frame() {
    if (running) {
      // One slice a frame. A step limit is this budget running out, not a
      // fault, which is what keeps the page responsive.
      const status = t27.t27_run(machine, 2000000n);
      if (status !== 0) running = false;
      drain();
      if (t27.t27_dirty(machine) || status !== 0) paint();
    }
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);

  return {
    stop: () => { running = false; },
    steps: () => t27.t27_steps(machine),
  };
}

async function fetchBytes(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`cannot fetch ${url}: ${response.status}`);
  return new Uint8Array(await response.arrayBuffer());
}
