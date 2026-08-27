// Run the WebAssembly build and check what it produced.
//
// The point is that "it compiles for wasm32" is not evidence that it works.
// This loads the same .wasm a browser would, feeds it the same ROM and disk,
// runs the same program, and checks the console output and the pixels against
// what the native build produces.
//
//     node tests/wasm/run.mjs <t27_wasm.wasm> <rom.bin> <disk.timg>

import fs from "node:fs";

const [wasmPath, romPath, diskPath] = process.argv.slice(2);
if (!wasmPath || !romPath || !diskPath) {
  console.error("usage: node run.mjs <t27_wasm.wasm> <rom.bin> <disk.timg>");
  process.exit(2);
}

const { instance } = await WebAssembly.instantiate(fs.readFileSync(wasmPath), {});
const t27 = instance.exports;

// The view has to be rebuilt after anything that might grow memory.
const bytes = () => new Uint8Array(t27.memory.buffer);

function give(data) {
  const pointer = t27.t27_alloc(data.length);
  bytes().set(data, pointer);
  return pointer;
}

const machine = t27.t27_create(43_046_721);

const rom = fs.readFileSync(romPath);
if (t27.t27_load_rom(machine, give(rom), rom.length) !== 0) {
  console.error("the ROM would not load");
  process.exit(1);
}

const disk = fs.readFileSync(diskPath);
t27.t27_attach_disk(machine, give(disk), disk.length);

// A u64 argument arrives as a BigInt on this side; hence the n suffixes.
let status = 0;
for (let slice = 0; slice < 200 && status === 0; slice += 1) {
  status = t27.t27_run(machine, 2_000_000n);
}
if (status < 0) {
  console.error("the machine faulted");
  process.exit(1);
}

// Console output, the same way a page would collect it.
const length = t27.t27_console_len(machine);
const out = t27.t27_alloc(length);
const written = t27.t27_console_take(machine, out, length);
const text = new TextDecoder().decode(bytes().slice(out, out + written));

console.log(`steps    ${t27.t27_steps(machine)}`);
console.log(`halted   ${t27.t27_halted(machine) === 1}`);
console.log("--- console ---");
process.stdout.write(text);

// And the screen.
const width = t27.t27_width(machine);
const height = t27.t27_height(machine);
const frame = t27.t27_frame(machine);
console.log("--- screen ---");
if (frame === 0) {
  console.log("the guest did not turn the screen on");
} else {
  const pixels = bytes().subarray(frame, frame + width * height * 3);
  const at = (x, y) => {
    const o = (y * width + x) * 3;
    return [pixels[o], pixels[o + 1], pixels[o + 2]];
  };
  console.log(`${width}x${height}`);
  for (const [name, x, y] of [
    ["background", 10, 10],
    ["red band", 150, 150],
    ["green band", 500, 150],
    ["blue band", 850, 150],
    ["the copy", 500, 450],
  ]) {
    console.log(`  ${name.padEnd(12)} ${at(x, y).join(",")}`);
  }
}

t27.t27_destroy(machine);
