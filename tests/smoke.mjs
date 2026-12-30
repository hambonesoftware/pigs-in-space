import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import vm from "node:vm";

const source = readFileSync("game.js", "utf8");
new vm.Script(source, { filename: "game.js" });
new vm.Script(readFileSync("sw.js", "utf8"), { filename: "sw.js" });
const manifest = JSON.parse(readFileSync("manifest.webmanifest", "utf8"));
assert.equal(manifest.display, "standalone");
for (const path of ["index.html", "styles.css", "icon.svg", "apple-icon.svg", ".github/workflows/pages.yml"]) {
  assert.ok(existsSync(path), "Missing " + path);
}
const html = readFileSync("index.html", "utf8");
for (const target of ["game.js", "styles.css", "manifest.webmanifest", 'data-mode="chicken"', 'data-mode="pasta"', 'data-mode="gonzo"']) {
  assert.ok(html.includes(target), "Missing HTML target " + target);
}

function mockElement(id, dataset = {}) {
  const listeners = {};
  const classes = new Set();
  const el = {
    id, dataset, textContent: "", width: 0, height: 0, style: {}, open: false,
    classList: {
      add(key) { classes.add(key); },
      remove(key) { classes.delete(key); },
      contains(key) { return classes.has(key); }
    },
    addEventListener(key, handler) { (listeners[key] ??= []).push(handler); },
    emit(key, event = {}) {
      const evt = { pointerId: 7, preventDefault() {}, ...event };
      for (const handler of listeners[key] ?? []) handler(evt);
    },
    getBoundingClientRect() { return { left: 0, top: 0, width: 600, height: 760 }; },
    setPointerCapture() {},
    setAttribute() {},
    showModal() { this.open = true; },
    getContext() { return drawingContext; }
  };
  return el;
}
// Pixel size of an extended (lossy + alpha) WebP, straight from its header.
function webpSize(path) {
  const data = readFileSync(path);
  assert.equal(data.toString("latin1", 12, 16), "VP8X", path + " should be a WebP with alpha");
  return { width: data.readUIntLE(24, 3) + 1, height: data.readUIntLE(27, 3) + 1 };
}
const spritesDrawn = new Map();
class Image {
  complete = true;
  set src(path) { this.path = path; const size = webpSize(path); this.naturalWidth = size.width; this.naturalHeight = size.height; }
}
function drawImage(image, x, y, w, h) {
  assert.ok(x >= 0 && y >= 0 && x + w <= image.naturalWidth && y + h <= image.naturalHeight, "Frame outside " + image.path);
  if (!spritesDrawn.has(image.path)) spritesDrawn.set(image.path, new Set());
  spritesDrawn.get(image.path).add(x + "," + y);
}
const translations = [];
const drawingContext = new Proxy({ translate(x, y) { translations.push([x, y]); }, drawImage }, {
  get(target, prop) {
    if (prop === "createLinearGradient" || prop === "createRadialGradient")
      return () => ({ addColorStop() {} });
    if (prop in target) return target[prop];
    return () => {};
  },
  set(target, prop, value) { target[prop] = value; return true; }
});
const ids = [
  "app",
  "game", "menu", "gameView", "overlay", "controlHint", "fireText",
  "scoreText", "roundText", "livesText", "homeBest", "modeLabel",
  "toast", "overlayIcon", "overlayKicker", "overlayTitle", "overlayText", "overlayScore",
  "overlayMain", "overlaySecondary", "backButton", "pauseButton",
  "helpButton", "muteButton", "helpDialog"
];
const elements = Object.fromEntries(ids.map((id) => [id, mockElement(id)]));
const modes = ["chicken", "pasta", "gonzo"].map((mode) => mockElement(mode, { mode }));
const controls = ["left", "right", "up", "down", "fire"].map((control) => mockElement(control, { control }));
const windowListeners = {};
const doc = {
  getElementById(id) { assert.ok(elements[id], "Missing mocked element " + id); return elements[id]; },
  querySelectorAll(selector) {
    if (selector === "[data-mode]") return modes;
    if (selector === "[data-control]") return controls;
    return [];
  },
  addEventListener() {},
  hidden: false
};
const fakeWindow = {
  devicePixelRatio: 2,
  addEventListener(key, cb) { windowListeners[key] = cb; }
};
const local = {};
const localStorage = {
  getItem(key) { return local[key] ?? null; },
  setItem(key, value) { local[key] = String(value); }
};
let gamepads = [];
let nextFrame = null;
let now = 0;
const requestAnimationFrame = (callback) => { nextFrame = callback; };
const sandbox = {
  window: fakeWindow, document: doc, navigator: { getGamepads: () => gamepads },
  localStorage, location: { protocol: "http:" },
  performance: { now: () => now }, requestAnimationFrame,
  Image, Math, Number, String, Object, Array, console
};

new vm.Script(source).runInNewContext(sandbox);
assert.ok(nextFrame, "Animation loop did not start");
assert.equal(elements.game.width, 1200, "High-DPI backing canvas width");
assert.equal(elements.game.height, 1520, "High-DPI backing canvas height");
assert.equal(elements.homeBest.textContent, "000000");

function tick(frames) {
  for (let i = 0; i < frames; i++) {
    now += 16.667;
    assert.equal(typeof nextFrame, "function");
    const callback = nextFrame; nextFrame = null; callback(now);
  }
}
for (const mode of modes) {
  mode.emit("click");
  assert.equal(elements.gameView.classList.contains("hidden"), false, mode.dataset.mode + " not visible");
  assert.equal(elements.modeLabel.textContent.length > 0, true);
  controls.find((x) => x.dataset.control === "fire").emit("pointerdown");
  controls.find((x) => x.dataset.control === "right").emit("pointerdown");
  tick(100);
  controls.find((x) => x.dataset.control === "fire").emit("pointerup");
  controls.find((x) => x.dataset.control === "right").emit("pointerup");
  elements.game.emit("pointerdown", { clientX: 450, clientY: 300 });
  elements.game.emit("pointermove", { clientX: 300, clientY: 400 });
  tick(25);
  elements.game.emit("pointerup");
  elements.pauseButton.emit("click");
  assert.equal(elements.overlay.classList.contains("hidden"), false, "Pause overlay missing");
  elements.overlayMain.emit("click");
  assert.equal(elements.overlay.classList.contains("hidden"), true, "Resume did not hide pause overlay");
  tick(10);
  elements.backButton.emit("click");
  assert.equal(elements.menu.classList.contains("hidden"), false, "Return to menu failed");
  console.log("PASS: " + mode.dataset.mode + " started, rendered, accepted controls, paused and returned to menu");
}
// Longer stretches of the other two missions, moving and firing, to exercise their animations.
for (const mode of [modes[1], modes[2]]) {
  mode.emit("click");
  const [left, right, , down, fire] = controls;
  down.emit("pointerdown");
  for (let i = 0; i < 12; i++) {
    fire.emit(i % 2 ? "pointerup" : "pointerdown");
    (i % 2 ? left : right).emit("pointerdown"); tick(12); (i % 2 ? left : right).emit("pointerup"); tick(20);
  }
  elements.backButton.emit("click");
}

// The defender is the only thing drawn at y = 660 in Chickenvaders, so its position is observable.
const settle = () => tick(90); // outlast the start-of-mission blinking
const defenderX = () => {
  translations.length = 0; tick(1);
  const at = translations.find(([, y]) => y === 660);
  assert.ok(at, "Defender not drawn");
  return at[0];
};
const rightButton = controls.find((x) => x.dataset.control === "right");
const idlePad = () => ({ axes: [0, 0], buttons: Array.from({ length: 16 }, () => ({ pressed: false })) });

modes[0].emit("click"); settle();
gamepads = [idlePad()];
let before = defenderX();
rightButton.emit("pointerdown"); tick(10); rightButton.emit("pointerup");
assert.ok(defenderX() > before + 20, "An idle gamepad must not block touch controls");

gamepads = [idlePad()]; gamepads[0].axes[0] = -1;
before = defenderX(); tick(10);
assert.ok(defenderX() < before - 20, "Gamepad stick should steer");
gamepads = []; tick(1);
before = defenderX(); tick(10);
assert.equal(defenderX(), before, "Unplugging a gamepad must release its direction");
elements.backButton.emit("click");
console.log("PASS: gamepad and touch input stay independent");

// Fire while sweeping until a run ends, so the lean, fire, hit and egg-laying frames all get used.
modes[0].emit("click");
const fireButton = controls.find((x) => x.dataset.control === "fire");
const leftButton = controls.find((x) => x.dataset.control === "left");
for (let i = 0; i < 400 && elements.overlay.classList.contains("hidden"); i++) {
  const [go, stop] = i % 2 ? [rightButton, leftButton] : [leftButton, rightButton];
  stop.emit("pointerup"); go.emit("pointerdown");
  fireButton.emit(i % 3 ? "pointerup" : "pointerdown"); tick(30);
}
assert.equal(elements.overlay.classList.contains("hidden"), false, "A full Chickenvaders run should end in a win or a loss");
const expected = { captain: 15, chickens: 15, mate: 6, saucers: 5, ship: 3, robots: 4, food: 17 };
for (const [name, least] of Object.entries(expected)) {
  const used = spritesDrawn.get("./assets/sprites/" + name + ".webp")?.size ?? 0;
  assert.ok(used >= least, name + " sheet only used " + used + " frames");
}
console.log("PASS: full Chickenvaders run, every sprite frame inside its sheet");

// Every game on the GitHub Pages origin shares cache storage: only our own old caches may go.
const swHandlers = {};
const stored = new Set(["pigs-cosmic-v1", "hambone-shell-v6", "hambone-game-v1-colony-0123456789abcdef"]);
new vm.Script(readFileSync("sw.js", "utf8")).runInNewContext({
  URL, fetch() {},
  self: { addEventListener(key, cb) { swHandlers[key] = cb; }, skipWaiting() {}, clients: { claim() {} } },
  caches: {
    async open(key) { stored.add(key); return { async addAll(files) {
      for (const file of files) assert.ok(existsSync(file), "Service worker caches a missing file: " + file);
    } }; },
    async keys() { return [...stored]; },
    async delete(key) { return stored.delete(key); }
  }
});
for (const type of ["install", "activate"]) {
  let work; swHandlers[type]({ waitUntil(promise) { work = promise; } }); await work;
}
assert.ok(!stored.has("pigs-cosmic-v1"), "Old game cache should be removed");
assert.ok(stored.has("hambone-shell-v6") && stored.has("hambone-game-v1-colony-0123456789abcdef"), "Other games' caches must survive");
console.log("PASS: service worker leaves other games' caches alone");
console.log("PASS: all three game modes, app shell and syntax checks");
