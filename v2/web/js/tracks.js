import { h, clock } from "./core.js";
import { format } from "./motion.js";

export function tracks({ clip, video, select, catalog }) {
  const length = clip.end - clip.start;
  const at = (seconds) => `${Math.min(100, Math.max(0, (seconds / length) * 100))}%`;
  const head = h("div", { className: "head" });

  const seek = (event, lane) => {
    const bounds = lane.getBoundingClientRect();
    video.currentTime = clip.start + Math.min(length, Math.max(0, ((event.clientX - bounds.left) / bounds.width) * length));
  };

  const lane = (label, children) => {
    const body = h("div", { className: "lane" }, ...children);
    body.addEventListener("pointerdown", (event) => {
      if (!event.target.closest("button")) seek(event, body);
    });
    return [h("span", { className: "dim" }, label), body];
  };

  const moves = (clip.moves || []).map((move) => {
    const block = h("button", {
      className: `block ${move.kind}`, title: `${move.ai ? "AI " : ""}${format(move)}`,
      style: `left:${at(move.at)};width:max(10px,${((move.end - move.at) / length) * 100}%)`,
      onclick: () => select(move.id),
    });
    return block;
  });

  const names = catalog?.() || [];
  const sounds = (clip.sounds || []).map((sound) => h("button", {
    className: "dot", title: `${clock(sound.at)} ${names.find((s) => s.id === sound.id)?.name ?? sound.id}`,
    style: `left:${at(sound.at)}`, onclick: () => (video.currentTime = clip.start + sound.at),
  }));

  const cuts = clip.cuts.map(([from, to]) => h("div", {
    className: "cutmark", title: "Cut dead space", style: `left:${at(from)};width:${((to - from) / length) * 100}%`,
  }));

  const element = h("div", { className: "tracks" },
    ...lane("Camera", moves),
    ...lane("Sound", sounds),
    ...lane("Cuts", cuts),
    h("div", { className: "playline" }, head));

  return {
    element,
    sync(time) {
      head.style.left = at(time - clip.start);
    },
  };
}
