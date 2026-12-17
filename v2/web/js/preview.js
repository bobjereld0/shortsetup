import { OUT_W, OUT_H, topHeight } from "./geometry.js";

const emRatio = { "Arial Black": 0.71, Impact: 0.82, Arial: 0.87, Verdana: 0.82, "Segoe UI Black": 0.75 };

export function tidyWords(words) {
  const result = [];
  for (const word of [...words].sort((a, b) => a.start - b.start)) {
    const last = result.at(-1);
    const start = last ? Math.max(word.start, last.start + 0.05) : Math.max(0, word.start);
    if (last) last.end = Math.min(last.end, start);
    result.push({ text: word.text, start, end: Math.max(word.end, start + 0.05) });
  }
  return result;
}

export function groupWords(words, size) {
  const lines = [];
  let line = [];
  for (const word of words) {
    if (line.length && (line.length >= size || word.start - line.at(-1).end > 0.6)) {
      lines.push(line);
      line = [];
    }
    line.push(word);
  }
  if (line.length) lines.push(line);
  return lines;
}

function place(context, video, box, dx, dy, dw, dh, mode) {
  let sx = box.x * video.videoWidth;
  let sy = box.y * video.videoHeight;
  let sw = box.w * video.videoWidth;
  let sh = box.h * video.videoHeight;
  if (mode === "cover") {
    const scale = Math.max(dw / sw, dh / sh);
    sx += (sw - dw / scale) / 2;
    sy += (sh - dh / scale) / 2;
    sw = dw / scale;
    sh = dh / scale;
  } else {
    const scale = Math.min(dw / sw, dh / sh);
    dx += (dw - sw * scale) / 2;
    dy += (dh - sh * scale) / 2;
    dw = sw * scale;
    dh = sh * scale;
  }
  context.drawImage(video, sx, sy, sw, sh, dx, dy, dw, dh);
}

function captionAt(words, style, time) {
  const lines = groupWords(tidyWords(words), style.words);
  for (let i = lines.length - 1; i >= 0; i--) {
    const line = lines[i];
    const end = Math.min(line.at(-1).end + 0.3, lines[i + 1]?.[0].start ?? Infinity);
    if (time >= line[0].start && time < end) {
      let active = 0;
      line.forEach((word, index) => {
        if (time >= word.start) active = index;
      });
      return { line, active };
    }
  }
  return lines.length && time < lines[0][0].start ? { line: lines[0], active: 0 } : null;
}

function drawCaption(context, words, style, time) {
  const caption = captionAt(words, style, time);
  if (!caption) return;
  context.font = `bold ${style.size * (emRatio[style.font] ?? 0.8)}px "${style.font}", sans-serif`;
  context.textBaseline = "middle";
  context.lineJoin = "round";
  context.lineWidth = 14;
  context.strokeStyle = "#000";
  const space = context.measureText(" ").width;
  const rows = [[]];
  let width = 0;
  caption.line.forEach((word, index) => {
    const text = style.uppercase ? word.text.toUpperCase() : word.text;
    const size = context.measureText(text).width;
    if (width && width + space + size > OUT_W - 120) {
      rows.push([]);
      width = 0;
    }
    width += (width ? space : 0) + size;
    rows.at(-1).push({ text, size, index });
  });
  rows.forEach((row, number) => {
    let x = (OUT_W - row.reduce((sum, w) => sum + w.size, 0) - space * (row.length - 1)) / 2;
    const y = style.y * OUT_H + (number - (rows.length - 1) / 2) * style.size;
    for (const word of row) {
      context.strokeText(word.text, x, y);
      context.fillStyle = word.index === caption.active ? style.highlight : style.color;
      context.fillText(word.text, x, y);
      x += word.size + space;
    }
  });
}

export function draw(context, video, style, words, time) {
  context.fillStyle = "#000";
  context.fillRect(0, 0, OUT_W, OUT_H);
  if (!video.videoWidth) return;
  const { boxes } = style;
  if (style.layout === "split") {
    const top = topHeight(style);
    place(context, video, boxes.top, 0, 0, OUT_W, top, "cover");
    place(context, video, boxes.bottom, 0, top, OUT_W, OUT_H - top, "cover");
  } else if (style.layout === "full") {
    context.filter = "blur(30px)";
    place(context, video, { x: 0, y: 0, w: 1, h: 1 }, 0, 0, OUT_W, OUT_H, "cover");
    context.filter = "none";
    place(context, video, boxes.full, 0, 0, OUT_W, OUT_H, "contain");
  } else {
    place(context, video, boxes.fill, 0, 0, OUT_W, OUT_H, "cover");
  }
  if (style.captions.enabled) drawCaption(context, words, style.captions, time);
}
