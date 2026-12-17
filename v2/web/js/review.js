import { state, h, projectApi, keptClips, clock } from "./core.js";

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
  const trim = (label, body) => h("button", { onclick: () => change(body) }, label);
  const kept = clip.status === "kept";

  return h("article", { className: `card ${clip.status}` },
    video,
    h("div", { className: "body" },
      h("strong", {}, clip.title),
      h("div", { className: "dim" }, `${clock(clip.start)} to ${clock(clip.end)}, ${Math.round(clip.end - clip.start)}s. ${clip.reason}`),
      h("div", { className: "row" },
        h("span", { className: "dim" }, "Start"), trim("-2s", { start: clip.start - 2 }), trim("+2s", { start: clip.start + 2 }),
        h("span", { className: "dim" }, "End"), trim("-2s", { end: clip.end - 2 }), trim("+2s", { end: clip.end + 2 })),
      h("div", { className: "row spread" },
        h("button", { onclick: toggle }, "Play"),
        h("div", { className: "row" },
          h("button", { className: "skip", onclick: () => change({ status: "rejected" }) }, "\u2715 Skip"),
          h("button", { className: `keep ${kept ? "on" : ""}`, onclick: () => change({ status: kept ? "pending" : "kept" }) }, "\u2713 Keep")))));
}

export function reviewView(root, actions) {
  const project = state.project;
  const clips = project.clips.filter((c) => c.status !== "rejected");
  const rejected = project.clips.filter((c) => c.status === "rejected");
  const kept = keptClips().length;
  const busy = project.job.busy;

  root.append(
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
        }, "Undo skip") : null,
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
  if (kept < clips.length) root.append(h("p", { className: "dim" }, "Keyboard: K keeps the next clip, X skips it."));

  return () => {
    document.removeEventListener("keydown", keys);
    root.querySelectorAll("video").forEach((video) => video.pause());
  };
}
