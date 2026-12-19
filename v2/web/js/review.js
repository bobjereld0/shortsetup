import { state, h, api, projectApi, keptClips, clock } from "./core.js";
import { icon } from "./icons.js";

// Each clip keeps one card, and the card keeps its video. Keeping or skipping changes the card in place,
// so nothing reloads and the videos nearby stay buffered.
function makeCard(first, change, watch) {
  let clip = first;
  const video = h("video", { preload: "metadata", playsInline: true });
  let lead = 0;
  let loaded = "";
  const length = () => clip.end - clip.start;
  const load = async () => {
    const range = `${clip.start}-${clip.end}`;
    if (range === loaded) return;
    loaded = range;
    try {
      const made = await api(`preview/${state.project.id}/${range}`);
      if (loaded !== range) return;
      lead = made.lead;
      video.src = `${made.url}#t=${lead}`;
    } catch {
      loaded = "";
    }
  };
  const toggle = () => {
    if (!video.paused) return video.pause();
    document.querySelectorAll("video").forEach((other) => other.pause());
    if (video.currentTime < lead || video.currentTime >= lead + length() - 0.2) video.currentTime = lead;
    video.play();
  };
  video.onclick = toggle;
  video.ontimeupdate = () => {
    if (video.currentTime >= lead + length()) video.pause();
  };

  const trim = (edge, label) => h("div", { className: "trimmer" },
    h("span", {}, label),
    h("div", { className: "group" }, [-2, 2].map((amount) =>
      h("button", { onclick: () => change(clip.id, { [edge]: clip[edge] + amount }) }, `${amount > 0 ? "+" : ""}${amount}s`))));

  const playButton = h("button", { onclick: toggle }, icon("play"), "Play");
  video.onplay = () => playButton.replaceChildren(icon("pause"), "Pause");
  video.onpause = () => playButton.replaceChildren(icon("play"), "Play");

  const title = h("h3", {});
  const info = h("p", { className: "dim" });
  const keep = h("button", { className: "keep", onclick: () => change(clip.id, { status: clip.status === "kept" ? "pending" : "kept" }) });
  const skip = h("button", { className: "skip", onclick: () => change(clip.id, { status: "rejected" }) }, icon("close"), "Skip");
  const element = h("article", { className: "card" },
    video,
    h("div", { className: "body" }, title, info,
      h("div", { className: "row spread" }, trim("start", "Start"), trim("end", "End")),
      h("div", { className: "row spread" }, playButton, h("div", { className: "row" }, skip, keep))));
  watch(video);

  return {
    element,
    video,
    sync(next) {
      const moved = next.start !== clip.start || next.end !== clip.end;
      clip = next;
      element.className = `card ${clip.status}`;
      title.textContent = clip.post?.title || clip.title;
      info.textContent = `${clock(clip.start)} to ${clock(clip.end)}, ${Math.round(clip.end - clip.start)}s. ${clip.reason}`;
      const kept = clip.status === "kept";
      keep.className = `keep ${kept ? "on" : ""}`;
      keep.replaceChildren(icon("check"), kept ? "Kept" : "Keep");
      if (moved || !loaded) load();
    },
  };
}

export function reviewView(root, actions) {
  const cards = new Map();
  const grid = h("div", { className: "cards" });
  const top = h("div", { className: "row spread" });
  const note = h("p", { className: "dim" });
  const hint = h("p", { className: "dim" }, "Keyboard: K keeps the next clip, X skips it.");
  // How many clips to aim for. Raising it finds more. Lowering it keeps what is here and only changes the goal.
  const amount = h("input", { type: "number", min: 1, max: 30, step: 1, value: state.project.wanted, title: "How many clips you want" });
  amount.onchange = async () => {
    const value = Math.max(1, Math.min(30, Math.round(Number(amount.value)) || state.project.wanted));
    amount.value = value;
    if (value === state.project.wanted) return;
    state.project.wanted = value;
    sync();
    actions.update(await projectApi("/wanted", { wanted: value }));
  };
  const amountRow = h("div", { className: "row" }, h("label", { className: "dim" }, "How many clips"), amount);
  const page = h("div", { className: "page" }, top, amountRow, note, grid, hint);
  root.append(page);
  let sourceKnown = state.project.has_source;

  // Videos near the screen load ahead of time, so pressing play is instant.
  const preloader = "IntersectionObserver" in window
    ? new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          entry.target.preload = "auto";
          preloader.unobserve(entry.target);
        }
      }
    }, { rootMargin: "900px 0px" })
    : null;
  const watch = (video) => (preloader ? preloader.observe(video) : (video.preload = "auto"));

  // Answers are applied one after another, and only the last one is trusted, so quick clicks never fight each other.
  async function change(id, body) {
    const clip = state.project.clips.find((c) => c.id === id);
    if (!clip) return;
    if (body.status) clip.status = body.status;
    sync();
    state.inflight++;
    try {
      await projectApi(`/clips/${id}`, body);
    } catch {
      // The message is already on screen. The refresh below puts the page back the way the server has it.
    } finally {
      state.inflight--;
    }
    if (!state.inflight) {
      try {
        actions.update(await projectApi(""));
      } catch {
        // Try again on the next change.
      }
    }
  }

  async function keepAll() {
    const todo = state.project.clips.filter((c) => c.status === "pending");
    todo.forEach((c) => (c.status = "kept"));
    sync();
    state.inflight++;
    try {
      for (const clip of todo) await projectApi(`/clips/${clip.id}`, { status: "kept" });
    } catch {
      // Shown already.
    } finally {
      state.inflight--;
    }
    if (!state.inflight) actions.update(await projectApi(""));
  }

  function sync() {
    const project = state.project;
    const clips = project.clips.filter((c) => c.status !== "rejected");
    const rejected = project.clips.filter((c) => c.status === "rejected");
    const kept = keptClips().length;
    const busy = project.job.busy;

    top.replaceChildren(
      h("h1", {}, `${kept} of ${project.wanted} kept`),
      h("div", { className: "row" },
        clips.some((c) => c.status === "pending") ? h("button", { onclick: keepAll }, "Keep all") : null,
        rejected.length ? h("button", { onclick: () => change(rejected.at(-1).id, { status: "pending" }) }, icon("undo"), "Undo skip") : null,
        clips.length < project.wanted && !busy ? h("button", { onclick: async () => actions.update(await projectApi("/retry", {})) }, "Find more") : null,
        h("button", { className: "primary", disabled: !kept, onclick: () => actions.go("edit") }, "Edit kept clips")));
    if (document.activeElement !== amount) amount.value = project.wanted;
    note.textContent = project.note || "";
    note.hidden = !project.note;
    hint.hidden = !clips.some((c) => c.status === "pending");

    for (const [id, card] of cards) {
      if (!clips.some((c) => c.id === id)) {
        card.video.pause();
        preloader?.unobserve(card.video);
        card.element.remove();
        cards.delete(id);
      }
    }
    let before = null;
    for (const clip of clips) {
      let card = cards.get(clip.id);
      if (!card) {
        card = makeCard(clip, change, watch);
        cards.set(clip.id, card);
      }
      card.sync(clip);
      const want = before ? before.nextSibling : grid.firstChild;
      if (card.element !== want) grid.insertBefore(card.element, want);
      before = card.element;
    }
    // The next clip waiting for a decision is the one the person will watch next.
    const next = clips.find((c) => c.status === "pending");
    if (next) cards.get(next.id).video.preload = "auto";
  }
  sync();

  const keys = (event) => {
    if (event.target.closest("input, textarea, select, dialog") || event.ctrlKey || event.metaKey) return;
    const action = { k: "kept", x: "rejected" }[event.key.toLowerCase()];
    const next = state.project.clips.find((c) => c.status === "pending");
    if (next && action) change(next.id, { status: action });
  };
  document.addEventListener("keydown", keys);

  const cleanup = () => {
    document.removeEventListener("keydown", keys);
    preloader?.disconnect();
    root.querySelectorAll("video").forEach((video) => video.pause());
  };
  cleanup.patch = (project) => {
    // A new download or a removed source changes what the page can show, so it needs a full redraw.
    if (project.has_source !== sourceKnown || !project.ready) return false;
    sync();
    return true;
  };
  return cleanup;
}
