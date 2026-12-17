import { state, h, projectApi, keptClips, clock } from "./core.js";
import { icon } from "./icons.js";

function card(clip, { update }) {
  const video = h("video", { src: `/media/${state.project.id}#t=${clip.start}`, preload: "metadata", playsInline: true });
  const toggle = () => {
    if (!video.paused) return video.pause();
    document.querySelectorAll("video").forEach((other) => other.pause());
    if (video.currentTime < clip.start || video.currentTime >= clip.end - 0.2) video.currentTime = clip.start;
    video.play();
  };
  video.onclick = toggle;
  video.ontimeupdate = () => {
    if (video.currentTime >= clip.end) video.pause();
  };

  const change = async (body) => update(await projectApi(`/clips/${clip.id}`, body));
  const trim = (edge, label) => h("div", { className: "trimmer" },
    h("span", {}, label),
    h("div", { className: "group" }, [-2, 2].map((amount) =>
      h("button", { onclick: () => change({ [edge]: clip[edge] + amount }) }, `${amount > 0 ? "+" : ""}${amount}s`))));
  const kept = clip.status === "kept";
  const playButton = h("button", { onclick: toggle }, icon("play"), "Play");
  video.onplay = () => playButton.replaceChildren(icon("pause"), "Pause");
  video.onpause = () => playButton.replaceChildren(icon("play"), "Play");

  return h("article", { className: `card ${clip.status}` },
    video,
    h("div", { className: "body" },
      h("h3", {}, clip.title),
      h("p", { className: "dim" }, `${clock(clip.start)} to ${clock(clip.end)}, ${Math.round(clip.end - clip.start)}s. ${clip.reason}`),
      h("div", { className: "row spread" }, trim("start", "Start"), trim("end", "End")),
      h("div", { className: "row spread" },
        playButton,
        h("div", { className: "row" },
          h("button", { className: "skip", onclick: () => change({ status: "rejected" }) }, icon("close"), "Skip"),
          h("button", { className: `keep ${kept ? "on" : ""}`, onclick: () => change({ status: kept ? "pending" : "kept" }) }, icon("check"), kept ? "Kept" : "Keep")))));
}

export function reviewView(root, actions) {
  const project = state.project;
  const clips = project.clips.filter((c) => c.status !== "rejected");
  const rejected = project.clips.filter((c) => c.status === "rejected");
  const kept = keptClips().length;
  const busy = project.job.busy;

  const page = h("div", { className: "page" });
  root.append(page);
  page.append(
    h("div", { className: "row spread" },
      h("h1", {}, `${kept} of ${project.wanted} kept`),
      h("div", { className: "row" },
        kept < clips.length ? h("button", {
          onclick: async () => {
            for (const clip of clips.filter((c) => c.status !== "kept")) actions.update(await projectApi(`/clips/${clip.id}`, { status: "kept" }));
          },
        }, "Keep all") : null,
        rejected.length ? h("button", {
          onclick: async () => actions.update(await projectApi(`/clips/${rejected.at(-1).id}`, { status: "pending" })),
        }, icon("undo"), "Undo skip") : null,
        clips.length < project.wanted && !busy ? h("button", { onclick: async () => actions.update(await projectApi("/retry", {})) }, "Find more") : null,
        h("button", { className: "primary", disabled: !kept, onclick: () => actions.go("framing") }, "Frame kept clips"))),
    h("div", { className: "cards" }, clips.map((clip) => card(clip, actions))));

  const keys = (event) => {
    if (event.target.closest("input, textarea, select, dialog") || event.ctrlKey || event.metaKey) return;
    const next = clips.find((c) => c.status === "pending");
    const action = { k: "kept", x: "rejected" }[event.key.toLowerCase()];
    if (next && action) projectApi(`/clips/${next.id}`, { status: action }).then(actions.update);
  };
  document.addEventListener("keydown", keys);
  if (kept < clips.length) page.append(h("p", { className: "dim" }, "Keyboard: K keeps the next clip, X skips it."));

  return () => {
    document.removeEventListener("keydown", keys);
    root.querySelectorAll("video").forEach((video) => video.pause());
  };
}
