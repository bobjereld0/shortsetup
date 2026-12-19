import { state, h, api, projectApi, keptClips, flush, toast, percent } from "./core.js";
import { icon } from "./icons.js";
import { sourceView } from "./source.js";
import { reviewView } from "./review.js";
import { editorView } from "./editor.js";
import { publishView } from "./publish.js";
import { openSettings } from "./settings.js";
import { libraryView } from "./library.js";
import { installUpdate, restartApp } from "./update.js";
import { startStatus } from "./status.js";
import { openTerminal } from "./terminal.js";

const views = { source: sourceView, clips: reviewView, edit: editorView, publish: publishView, library: libraryView };
const labels = { source: "Video", clips: "Clips", edit: "Edit", publish: "Publish" };
let cleanup = null;
let timer = null;
let shown = "";

const unlocked = (step) => step === "source" || (state.project?.ready && (step === "clips" || keptClips().length > 0));

function signature() {
  const project = state.project;
  if (!project) return "";
  const clips = project.clips.map((c) => [c.id, c.status, c.start, c.end, c.file, c.url, c.post ? 1 : 0, c.thumb?.version, c.thumb_note, c.moves, c.sounds, c.post?.title, c.post_dirty]);
  return JSON.stringify([project.ready, project.has_source, project.job.busy, project.job.error, project.note, project.wanted, clips]);
}

function jobBar() {
  const bar = document.getElementById("job");
  const job = state.project?.job;
  bar.hidden = !job || (!job.busy && !job.error);
  if (bar.hidden) return;
  bar.classList.toggle("failed", !!job.error);
  bar.querySelector("span").textContent = job.error || job.label;
  const progress = bar.querySelector("progress");
  progress.hidden = !job.busy;
  const readout = bar.querySelector(".percent");
  readout.hidden = !job.busy || job.progress === null;
  if (job.progress === null) progress.removeAttribute("value");
  else {
    progress.value = job.progress;
    readout.textContent = percent(job.progress);
  }
  bar.querySelector(".retry").hidden = !job.error || state.step === "publish";
  bar.querySelector(".cancel").hidden = !job.busy || job.cancellable === false;
}

export function render() {
  cleanup?.();
  cleanup = null;
  shown = signature();
  document.getElementById("steps").replaceChildren(...Object.keys(labels).map((step, index) =>
    h("button", { className: step === state.step ? "on" : "", disabled: !unlocked(step), onclick: () => go(step) },
      h("span", { className: "step-number" }, index + 1), labels[step])));
  const view = document.getElementById("view");
  view.replaceChildren();
  const project = state.project;
  if (project?.ready && !project.has_source && !project.job.busy && !["source", "library"].includes(state.step)) {
    view.append(h("p", { className: "row" }, "The downloaded video for this project was removed.",
      h("button", { onclick: async () => update(await projectApi("/retry", {})) }, "Download again")));
  }
  cleanup = views[state.step](view, { go, update, open, render });
  jobBar();
  poll();
}

export async function go(step) {
  await flush();
  if (state.project) state.project = await projectApi("");
  if (step === "source") state.home = await api("home");
  if (step === "library") state.library = await api("library");
  state.step = step;
  render();
}

export async function open(id) {
  state.project = await api(`projects/${id}`);
  state.selected = 0;
  await go(state.project.ready ? "clips" : "source");
}

export function update(project) {
  // While a keep or skip is still on its way to the server, an older answer must not undo what the person just did.
  if (state.inflight) return poll();
  state.project = project;
  if (signature() !== shown) {
    if (state.step === "source" && project.ready) state.step = "clips";
    // The clips page patches itself so the videos keep playing and stay loaded.
    if (state.step === "clips" && cleanup?.patch?.(project)) {
      shown = signature();
      jobBar();
      poll();
    } else render();
  } else {
    jobBar();
    poll();
  }
}

function poll() {
  clearTimeout(timer);
  if (!state.project?.job.busy) return;
  timer = setTimeout(async () => {
    try {
      const id = state.project.id;
      const next = await api(`projects/${id}`);
      if (state.project?.id === id) update(next);
    } catch {
      poll();
    }
  }, 900);
}

document.getElementById("open-library").prepend(icon("storage"));
document.getElementById("open-settings").prepend(icon("settings"));
document.getElementById("home").onclick = () => go("source");
document.getElementById("open-terminal").prepend(icon("terminal"));
document.getElementById("open-terminal").onclick = openTerminal;
document.getElementById("open-library").onclick = () => go("library");
document.getElementById("open-settings").onclick = () => openSettings(render);
document.querySelector("#job .retry").onclick = async () => update(await projectApi("/retry", {}));
document.querySelector("#job .cancel").onclick = async (event) => {
  const project = state.project;
  const fresh = !project.ready;
  const text = fresh
    ? "Cancel this? The video will be removed and you can start again."
    : "Cancel what is running? Anything it already finished is kept.";
  if (!confirm(text)) return;
  const button = event.currentTarget;
  button.disabled = true;
  button.textContent = "Cancelling...";
  try {
    const result = await projectApi("/cancel", {});
    if (result.gone) {
      state.project = null;
      state.home = await api("home");
      await go("source");
      toast("Cancelled", "ok");
    } else {
      update(result);
      toast("Cancelled", "ok");
    }
  } finally {
    button.disabled = false;
    button.textContent = "Cancel";
  }
};
window.addEventListener("unhandledrejection", (event) => toast(event.reason.message));

state.home = await api("home");
render();
document.getElementById("open-terminal").hidden = !state.home.settings.user.owner;
const updateButton = document.getElementById("update");
if (state.home.settings.stale) {
  updateButton.hidden = false;
  updateButton.textContent = "Restart to finish update";
  updateButton.onclick = () => restartApp(updateButton);
} else {
  if (state.home.settings.user.owner) api("update").then((result) => (updateButton.hidden = !result.available)).catch(() => {});
  updateButton.onclick = () => installUpdate(updateButton);
}
startStatus(() => openSettings(render));
if (!state.home.settings.has_keys) openSettings(render);
