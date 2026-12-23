// SPDX-License-Identifier: Apache-2.0
// Draws a canvas element's text, as `Drawing` in traceable/src/ui.rs writes it. It decides nothing itself.
const drawing = (() => {
  const lights = new Map(), hex = n => "#" + n.toString(16).padStart(6, "0"), rgba = (n, a) => `rgba(${n >> 16},${n >> 8 & 255},${n & 255},${a})`;
  let grain = null;
  function light(colour) {
    let made = lights.get(colour);
    if (!made) {
      made = document.createElement("canvas");
      made.width = made.height = 256;
      const c = made.getContext("2d"), g = c.createRadialGradient(128, 128, 0, 128, 128, 128);
      for (let i = 0; i <= 16; i++) g.addColorStop(i / 16, rgba(colour, ((1 - i / 16) ** 2.6).toFixed(4)));
      c.fillStyle = g;
      c.fillRect(0, 0, 256, 256);
      if (lights.size > 400) lights.clear();
      lights.set(colour, made);
    }
    return made;
  }
  function band(c, [top, bottom, ...colours]) {
    const g = c.createLinearGradient(0, top / 16, 0, bottom / 16);
    colours.forEach((colour, i) => g.addColorStop(colours.length > 1 ? i / (colours.length - 1) : 0, hex(colour)));
    c.fillStyle = g;
    c.fillRect(0, top / 16, 1920, (bottom - top) / 16);
  }
  function streak(c, colour, strength, wide, p) {
    // A ribbon with one smooth side after the other. It ends in a point.
    const n = p.length / 2, left = [], right = [];
    if (n < 2) return;
    for (let i = 0; i < n; i++) {
      const a = Math.max(i - 1, 0) * 2, b = Math.min(i + 1, n - 1) * 2, dx = p[b] - p[a], dy = p[b + 1] - p[a + 1];
      const far = Math.hypot(dx, dy) || 1, half = wide / 2 * (1 - i / (n - 1));
      left.push([(p[i * 2] - dy / far * half) / 16, (p[i * 2 + 1] + dx / far * half) / 16]);
      right.unshift([(p[i * 2] + dy / far * half) / 16, (p[i * 2 + 1] - dx / far * half) / 16]);
    }
    const g = c.createLinearGradient(p[0] / 16, p[1] / 16, p[n * 2 - 2] / 16, p[n * 2 - 1] / 16);
    g.addColorStop(0, rgba(colour, 1)); g.addColorStop(.35, rgba(colour, .45)); g.addColorStop(1, rgba(colour, 0));
    c.globalAlpha = strength / 255;
    c.fillStyle = g;
    c.beginPath();
    c.moveTo(...left[0]);
    for (const side of [left, right]) {
      for (let i = 0; i < n - 1; i++) c.quadraticCurveTo(...side[i], (side[i][0] + side[i + 1][0]) / 2, (side[i][1] + side[i + 1][1]) / 2);
      c.lineTo(...side[n - 1]);
    }
    c.fill();
  }
  function words(c, colour, strength, high, x, y, text) {
    c.globalAlpha = strength / 255;
    c.fillStyle = hex(colour);
    c.font = `600 ${high / 16}px system-ui`;
    c.textBaseline = "alphabetic";
    if (!/^[\d ]+$/.test(text)) return c.fillText(text, x / 16, y / 16);
    // A counter's digits have a place each, so that nothing jumps.
    const wide = c.measureText("0").width;
    for (const digit of text) { c.fillText(digit, x / 16 + (digit === " " ? 0 : (wide - c.measureText(digit).width) / 2), y / 16); x += (digit === " " ? .32 : 1) * wide * 16; }
  }
  return function draw(canvas, text) {
    const c = canvas.getContext("2d"), scale = canvas.width / 1920;
    c.setTransform(scale, 0, 0, scale, 0, 0);
    for (const part of text.split(";")) {
      const kind = part[0];
      if (!kind) continue;
      c.globalAlpha = 1;
      c.globalCompositeOperation = kind === "G" || kind === "L" ? "lighter" : "source-over";
      if (kind === "W") {
        const at = /^W(\d+) (-?\d+) (-?\d+) (-?\d+) (-?\d+) (.*)$/.exec(part);
        words(c, ...at.slice(1, 6).map(Number), at[6]);
        continue;
      }
      const n = part.slice(1).trimEnd().split(" ").map(Number);
      if (kind === "B") { band(c, n); continue; }
      const strength = Math.max(0, Math.min(255, n[1]));
      if (kind === "S") {
        c.globalAlpha = strength / 255;
        c.fillStyle = hex(n[0]);
        c.beginPath();
        for (let i = 2; i < n.length; i += 2) c.lineTo(n[i] / 16, n[i + 1] / 16);
        c.fill();
      } else if (kind === "G" && n[4] > 0 && n[5] > 0) {
        c.globalAlpha = strength / 255;
        c.drawImage(light(n[0]), (n[2] - n[4]) / 16, (n[3] - n[5]) / 16, n[4] / 8, n[5] / 8);
      } else if (kind === "L") streak(c, n[0], strength, n[2], n.slice(3));
    }
    // A grain too fine to see, since eight bits of a colour would show as steps in the sky.
    if (!grain) {
      grain = document.createElement("canvas");
      grain.width = grain.height = 256;
      const g = grain.getContext("2d"), dots = g.createImageData(256, 256);
      let seed = 1;
      for (let i = 0; i < dots.data.length; i += 4) {
        seed ^= seed << 13; seed ^= seed >>> 17; seed ^= seed << 5;
        dots.data[i] = dots.data[i + 1] = dots.data[i + 2] = seed >>> 16 & 1 ? 255 : 0;
        dots.data[i + 3] = seed >>> 20 & 7;
      }
      g.putImageData(dots, 0, 0);
    }
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.globalAlpha = 1;
    c.globalCompositeOperation = "source-over";
    c.fillStyle = c.createPattern(grain, "repeat");
    c.fillRect(0, 0, canvas.width, canvas.height);
  };
})();
