export const OUT_W = 1080;
export const OUT_H = 1920;

export const topHeight = (style) => Math.round((OUT_H * style.split) / 2) * 2;

export function targetAspect(name, style) {
  if (name === "fill") return OUT_W / OUT_H;
  if (name === "top") return OUT_W / topHeight(style);
  if (name === "bottom") return OUT_W / (OUT_H - topHeight(style));
  return null;
}

export function fitBox(box, aspect, width, height) {
  if (!aspect) return box;
  const ratio = width / (aspect * height);
  const cx = box.x + box.w / 2;
  const cy = box.y + box.h / 2;
  let w = box.w;
  let h = w * ratio;
  if (h > 1) {
    h = 1;
    w = h / ratio;
  }
  if (w > 1) {
    w = 1;
    h = w * ratio;
  }
  return { x: Math.min(1 - w, Math.max(0, cx - w / 2)), y: Math.min(1 - h, Math.max(0, cy - h / 2)), w, h };
}

export const activeBoxes = (style) => (style.layout === "split" ? ["top", "bottom"] : [style.layout]);

export function fitStyle(style, width, height) {
  for (const name of activeBoxes(style)) style.boxes[name] = fitBox(style.boxes[name], targetAspect(name, style), width, height);
  return style;
}
