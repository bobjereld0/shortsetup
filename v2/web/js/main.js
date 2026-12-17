import { state, h, api, projectApi, keptClips, flush, toast } from "./core.js";
import { sourceView } from "./source.js";
import { reviewView } from "./review.js";
import { editorView } from "./editor.js";
import { publishView } from "./publish.js";
import { openSettings } from "./settings.js";
import { libraryView } from "./library.js";

const views = { source: sourceView, clips: reviewView, framing: editorView, captions: editorView, sound: editorView, publish: publishView, library: libraryView };
const labels = { source: "1 Video", clips: "2 Clips", framing: "3 Framing", captions: "4 Captions", sound: "5 Sound", publish: "6 Publish" };
let cleanup = null;
let timer = null;
let shown = "";

const unlocked = (step) => step === "source" || (state.project?.ready && (step === "clips" || keptClips().length > 0));

function signature() {
  const project = state.project;
  if (!project) return "";
  const clips = project.clips.map((c) => [c.id, c.status, c.start, c.end, c.file, c.url, c.post ? 1 : 0, c.thumb?.version, c.thumb_note]);
  return JSON.stringify([project.ready, project.has_source, project.job.busy, project.job.error, clips]);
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
  if (job.progress === null) progress.removeAttribute("value");
  else progress.value = job.progress;
  bar.querySelector("button").hidden = !job.error || state.step === "publish";
}

export function render() {
  cleanup?.();
  cleanup = null;
  shown = signature();
  document.getElementById("steps").replaceChildren(...Object.keys(labels).map((step) =>
    h("button", { className: step === state.step ? "on" : "", disabled: !unlocked(step), onclick: () => go(step) }, labels[step])));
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
  state.project = project;
  if (signature() !== shown) {
    if (state.step === "source" && project.ready) state.step = "clips";
    render();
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

document.getElementById("home").onclick = () => go("source");
document.getElementById("open-library").onclick = () => go("library");
document.getElementById("open-settings").onclick = () => openSettings(render);
document.querySelector("#job button").onclick = async () => update(await projectApi("/retry", {}));
window.addEventListener("unhandledrejection", (event) => toast(event.reason.message));

state.home = await api("home");
render();
const updateButton = document.getElementById("update");
api("update").then((result) => (updateButton.hidden = !result.available)).catch(() => {});
updateButton.onclick = async () => {
  await flush();
  updateButton.disabled = true;
  updateButton.textContent = "Updating...";
  try {
    const result = await api("update", {});
    if (!result.restarting) return location.reload();
    const wait = () => setTimeout(() => fetch("/api/home").then(() => location.reload()).catch(wait), 1500);
    wait();
  } catch (error) {
    updateButton.disabled = false;
    updateButton.textContent = "Update available";
    throw error;
  }
};
if (!state.home.settings.has_key) openSettings(render);
