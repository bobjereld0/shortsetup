import { state, h, projectApi, flush, clock } from "./core.js";
import { icon } from "./icons.js";
import { format } from "./motion.js";

let armed = false;

export function voiceTimeline(clip, video, render, camera = {}) {
  const length = clip.end - clip.start;
  const ranges = clip.voice || [];
  const percent = (seconds) => `${(seconds / length) * 100}%`;
  const audio = new Audio();
  if (ranges.length) audio.src = `/voice/${state.project.id}/${clip.id}?v=${clip.start}-${clip.end}`;

  const save = async (next) => {
    await flush();
    state.project = await projectApi(`/clips/${clip.id}`, { voice: next });
    render();
  };

  const block = (name, from, to, ...children) => {
    const element = h("div", { className: name }, ...children);
    element.style.left = percent(from);
    element.style.width = percent(to - from);
    return element;
  };

  const marks = (clip.moves || []).map((move) => {
    const element = block(`move ${move.kind === "snap" ? "snap" : "pan"} ${camera.selected === move.id ? "on" : ""}`, move.at, move.kind === "snap" ? move.at : move.end);
    element.title = format(move);
    element.dataset.id = move.id;
    element.onpointerdown = (event) => event.stopPropagation();
    element.onclick = () => camera.select?.(move.id);
    return element;
  });
  const head = h("div", { className: "head" });
  const timeline = h("div", { className: `timeline ${armed ? "armed" : ""}` },
    clip.cuts.map(([from, to]) => block("cut", from, to)),
    ranges.map(([from, to], index) => {
      const remove = h("button", { title: "Remove this part", "aria-label": "Remove this part" }, icon("close"));
      remove.onpointerdown = (event) => event.stopPropagation();
      remove.onclick = () => save(ranges.filter((_, i) => i !== index));
      return block("high", from, to, remove);
    }),
    marks,
    head);

  const at = (event) => {
    const bounds = timeline.getBoundingClientRect();
    return Math.min(length, Math.max(0, ((event.clientX - bounds.left) / bounds.width) * length));
  };
  timeline.onpointerdown = (event) => {
    const from = at(event);
    video.currentTime = clip.start + from;
    if (!armed) return;
    timeline.setPointerCapture(event.pointerId);
    const selection = block("high", from, from);
    timeline.append(selection);
    let to = from;
    timeline.onpointermove = (move) => {
      to = at(move);
      selection.style.left = percent(Math.min(from, to));
      selection.style.width = percent(Math.abs(to - from));
    };
    timeline.onpointerup = () => {
      timeline.onpointermove = timeline.onpointerup = null;
      if (Math.abs(to - from) < 0.2) return selection.remove();
      save([...ranges, [Math.min(from, to), Math.max(from, to)]]);
    };
  };

  const toggle = h("button", { className: armed ? "on" : "", title: "Chipmunk voice" }, "Los");
  toggle.onclick = () => {
    armed = !armed;
    toggle.classList.toggle("on", armed);
    timeline.classList.toggle("armed", armed);
  };

  const element = h("div", { className: "voice" },
    toggle,
    timeline,
    h("span", { className: "dim" }, ranges.length
      ? `Chipmunk voice: ${ranges.map(([from, to]) => `${clock(from)} to ${clock(to)}`).join(", ")}`
      : "Turn on Los, then drag across the timeline to add the chipmunk voice."));

  return {
    element,
    mark: (id) => marks.forEach((m) => m.classList.toggle("on", m.dataset.id === id)),
    stop: () => {
      audio.pause();
      video.muted = false;
    },
    sync: () => {
      const now = video.currentTime - clip.start;
      head.style.left = percent(Math.min(length, Math.max(0, now)));
      const high = ranges.some(([from, to]) => now >= from && now < to);
      video.muted = high;
      if (high && !video.paused) {
        if (Math.abs(audio.currentTime - now) > 0.25) audio.currentTime = now;
        if (audio.paused) audio.play().catch(() => {});
      } else if (!audio.paused) {
        audio.pause();
      }
    },
  };
}
