// Camera moves. The maths is the same as app/motion.py, which the export uses, so the preview matches the video.
// A move only says where the top left corner of each box goes. Box sizes come from the style, so a pan never zooms.

export const MIN_GLIDE = 0.3;

const ease = (p) => p * p * (3 - 2 * p);
const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

export const primary = (style) => (style.layout === "split" ? "bottom" : style.layout);

const limit = (box, x, y) => [Math.min(Math.max(0, 1 - box.w), Math.max(0, x)), Math.min(Math.max(0, 1 - box.h), Math.max(0, y))];

export function positionsAt(style, moves, time) {
  let state = {};
  for (const [name, box] of Object.entries(style.boxes)) state[name] = [box.x, box.y];
  for (const move of moves || []) {
    if (time < move.at) break;
    const target = { ...state };
    for (const [name, p] of Object.entries(move.pos)) if (name in state) target[name] = [p.x, p.y];
    if (move.kind === "snap" || time >= move.end) {
      state = target;
      continue;
    }
    const k = ease((time - move.at) / (move.end - move.at));
    const mixed = {};
    for (const name of Object.keys(state)) {
      mixed[name] = [state[name][0] + (target[name][0] - state[name][0]) * k, state[name][1] + (target[name][1] - state[name][1]) * k];
    }
    return mixed;
  }
  return state;
}

export function boxesAt(style, moves, time) {
  if (!moves?.length) return style.boxes;
  const positions = positionsAt(style, moves, time);
  const result = {};
  for (const [name, box] of Object.entries(style.boxes)) {
    const [x, y] = limit(box, ...positions[name]);
    result[name] = { ...box, x, y };
  }
  return result;
}

// Where the boxes are once a move has finished. This is what the person drags around when editing that move.
export const boxesAfter = (style, moves, move) => boxesAt(style, moves, move.end + 0.0001);

export function format(move) {
  const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  return move.kind === "snap" ? `Snap at ${clock(move.at)}` : `Pan ${clock(move.at)} to ${clock(move.end)}`;
}

// A new move starts where the boxes are right now, so nothing changes until the person drags a box.
export function createMove(style, moves, kind, time, length) {
  const last = [...moves].reverse().find((m) => m.at <= time + 1e-6);
  const at = Math.max(time, last ? last.end : 0);
  if (at > length - 0.5) return null;
  const here = boxesAt(style, moves, at);
  const names = style.layout === "split" ? ["top", "bottom"] : [style.layout];
  const pos = Object.fromEntries(names.map((name) => [name, { x: here[name].x, y: here[name].y }]));
  const end = kind === "glide" ? clamp(at + 1.5, at + MIN_GLIDE, length) : at;
  return { id: Math.random().toString(16).slice(2, 10), kind, at: Math.round(at * 100) / 100, end: Math.round(end * 100) / 100, pos };
}

export function moveBox(style, moves, move, name, x, y) {
  const box = boxesAfter(style, moves, move)[name] || style.boxes[name];
  const [nx, ny] = limit(box, x, y);
  move.pos[name] = { x: nx, y: ny };
}
