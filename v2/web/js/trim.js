import { h, api, clock } from "./core.js";

const MIN = 3;
const MAX = 180;
const BAR_HEIGHT = 64;

const precise = (seconds) => `${clock(seconds)}.${Math.floor((seconds % 1) * 10)}`;

export function trimBar({ clip, project, video, commit }) {
  const pad = Math.max(20, (clip.end - clip.start) * 0.75);
  const low = Math.max(0, clip.start - pad);
  const high = Math.min(project.duration, clip.end + pad);
  const span = high - low;
  let start = clip.start;
  let end = clip.end;
  let peaks = [];

  const canvas = h("canvas", { height: BAR_HEIGHT });
  const context = canvas.getContext("2d");
  const cuts = clip.cuts.map(([from, to]) => h("div", { className: "dead", title: "Dead space that gets cut" }));
  const head = h("div", { className: "head" });
  const shade = h("div", { className: "shade" });
  const startEdge = h("div", { className: "edge start", role: "slider", tabIndex: 0, "aria-label": "Clip start" });
  const endEdge = h("div", { className: "edge end", role: "slider", tabIndex: 0, "aria-label": "Clip end" });
  const track = h("div", { className: "track" }, canvas, shade, ...cuts, head, startEdge, endEdge);
  const readout = h("div", { className: "readout" });

  const percent = (time) => `${((time - low) / span) * 100}%`;

  function paint() {
    const width = canvas.clientWidth;
    if (!width) return;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(BAR_HEIGHT * ratio);
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, BAR_HEIGHT);
    const styles = getComputedStyle(track);
    const inside = styles.getPropertyValue("--accent").trim();
    const outside = styles.getPropertyValue("--line-strong").trim();
    const step = width / Math.max(1, peaks.length);
    peaks.forEach((peak, index) => {
      const time = low + (index / peaks.length) * span;
      const bar = Math.max(2, peak * (BAR_HEIGHT - 8));
      context.fillStyle = time >= start && time <= end ? inside : outside;
      context.fillRect(index * step, (BAR_HEIGHT - bar) / 2, Math.max(1, step - 1), bar);
    });
  }

  function place() {
    Object.assign(startEdge.style, { left: percent(start) });
    Object.assign(endEdge.style, { left: percent(end) });
    Object.assign(shade.style, { left: percent(start), width: `${((end - start) / span) * 100}%` });
    startEdge.setAttribute("aria-valuetext", precise(start));
    endEdge.setAttribute("aria-valuetext", precise(end));
    clip.cuts.forEach(([from, to], index) => {
      Object.assign(cuts[index].style, { left: percent(clip.start + from), width: `${((to - from) / span) * 100}%` });
    });
    readout.replaceChildren(
      h("span", {}, h("span", { className: "dim" }, "Start "), precise(start)),
      h("strong", {}, `${(end - start).toFixed(1)}s`),
      h("span", {}, h("span", { className: "dim" }, "End "), precise(end)));
    paint();
  }

  const clamp = (edge, value) => {
    if (edge === "start") return Math.min(end - MIN, Math.max(Math.max(0, end - MAX), value));
    return Math.max(start + MIN, Math.min(Math.min(project.duration, start + MAX), value));
  };

  const set = (edge, value) => {
    value = Math.round(clamp(edge, value) * 100) / 100;
    if (edge === "start") start = value;
    else end = value;
    place();
    video.currentTime = value;
  };

  const finish = () => {
    if (start !== clip.start || end !== clip.end) commit(start, end);
  };

  function grab(element, edge) {
    element.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      video.pause();
      element.setPointerCapture(event.pointerId);
      element.classList.add("held");
      const bounds = track.getBoundingClientRect();
      element.onpointermove = (move) => set(edge, low + ((move.clientX - bounds.left) / bounds.width) * span);
      element.onpointerup = element.onpointercancel = () => {
        element.onpointermove = null;
        element.classList.remove("held");
        finish();
      };
    });
    element.addEventListener("keydown", (event) => {
      const direction = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
      if (!direction) return;
      event.preventDefault();
      event.stopPropagation();
      video.pause();
      set(edge, (edge === "start" ? start : end) + direction * (event.shiftKey ? 1 : 0.1));
      clearTimeout(element.settle);
      element.settle = setTimeout(finish, 500);
    });
  }
  grab(startEdge, "start");
  grab(endEdge, "end");

  track.addEventListener("pointerdown", (event) => {
    if (event.target.closest(".edge")) return;
    const bounds = track.getBoundingClientRect();
    const time = low + ((event.clientX - bounds.left) / bounds.width) * span;
    video.currentTime = Math.min(end, Math.max(start, time));
  });

  api(`waveform/${project.id}/${low.toFixed(2)}-${high.toFixed(2)}`).then((result) => {
    peaks = result.peaks;
    paint();
  }).catch(() => {});
  new ResizeObserver(paint).observe(canvas);

  const element = h("div", { className: "trimbar" }, track, readout,
    h("p", { className: "dim hint" }, "Drag the amber edges to trim. Press I or O to set the start or end at the playhead."));
  place();

  return {
    element,
    sync(time) {
      head.style.left = percent(Math.min(high, Math.max(low, time)));
    },
    setStart: () => {
      set("start", video.currentTime);
      finish();
    },
    setEnd: () => {
      set("end", video.currentTime);
      finish();
    },
  };
}
