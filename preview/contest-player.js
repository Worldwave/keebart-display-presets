// One isolated simulator per visible entry. Only synthetic activity reaches the preset.
"use strict";
let render;
let tick = 0;
let left = 0;
let right = 0;
let lastPress = 0;
let key = "";
const history = new Uint8Array(10);
const layers = ["BASE", "NAV", "SYM"];
const keys = [["K", "E", "E", "B", "A", "R", "T", "Space"], ["Up", "Home", "Left", "Down"], ["!", "&", "+", "?"]];

async function simulator(id, display) {
  const mip = display === "sharp_mip";
  const response = await fetch("./" + encodeURIComponent(id) + "-" + display + ".wasm");
  if (!response.ok) throw new Error("Missing renderer");
  const { instance } = await WebAssembly.instantiate(await response.arrayBuffer(), {});
  const ex = instance.exports;
  const memory = new Uint8Array(ex.memory.buffer);
  const fn = name => ex[(mip ? "ksm" : "kso") + "_wasm_" + name];
  const write = (name, value) => {
    const ptr = fn(name)();
    for (let i = 0; i < value.length; i++) memory[ptr + i] = value.charCodeAt(i);
    memory[ptr + value.length] = 0;
  };
  if (fn("computer_name")) write("computer_name", "PC1");
  const width = mip ? 68 : 64;
  const height = mip ? 160 : 128;
  const ink = mip ? [19, 27, 36] : [232, 244, 255];
  const paper = mip ? [198, 207, 214] : [9, 13, 20];
  function screen(side) {
    const start = fn(side + "_fb")();
    const image = new ImageData(width, height);
    for (let y = 0, i = 0; y < height; y++) {
      for (let x = 0; x < width; x++) {
        // Sharp MiP stores consecutive pixels. OLED packs eight vertical pixels per byte.
        const bit = mip ? y * width + x : ((y >> 3) * width + x) * 8 + (y & 7);
        const color = memory[start + (bit >> 3)] & (1 << (bit & 7)) ? ink : paper;
        image.data[i++] = color[0];
        image.data[i++] = color[1];
        image.data[i++] = color[2];
        image.data[i++] = 255;
      }
    }
    return image;
  }
  return () => {
    const t = tick % 160;
    const now = 3200 + tick * 100;
    const layer = t < 40 || t >= 100 ? 0 : t < 70 ? 1 : 2;
    const wpm = t < 100 ? Math.round(54 + 24 * Math.sin(t / 14)) : 0;
    const mods = t >= 46 && t < 61 ? 3 : 0;
    if (t % 3 === 0 && wpm) {
      key = keys[layer][Math.floor(t / 3) % keys[layer].length];
      if (tick % 2) left++; else right++;
      lastPress = now;
    }
    if (!wpm) key = "";
    write("layer_name", layers[layer]);
    write("last_key", key);
    if (mip) {
      if (tick % 10 === 0) {
        history.copyWithin(0, 1);
        history[9] = wpm;
      }
      memory.set(history, fn("wpm_hist")());
      fn("render")(86, 0, 72, 0, 1, 1, 1, 3, 2, layer, mods, 0, wpm, now, 0);
    } else {
      fn("render")(layer, mods, 0, wpm, left, right, lastPress, now, 0);
    }
    tick++;
    const pair = [screen("left"), screen("right")];
    postMessage(pair, pair.map(frame => frame.data.buffer));
  };
}

onmessage = async ({ data }) => {
  try {
    if (!render) render = await simulator(data.id, data.display);
    render();
  } catch {
    postMessage(null);
  }
};
