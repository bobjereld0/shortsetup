import { state, h, api } from "./core.js";
import { icon } from "./icons.js";

const readable = (bytes) => {
  if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(2)} GB`;
  return `${(bytes / 1e6).toFixed(bytes && bytes < 1e7 ? 1 : 0)} MB`;
};

export function libraryView(root, { open, render }) {
  const items = state.library;
  const total = items.reduce((sum, item) => sum + item.source_bytes + item.export_bytes, 0);

  const remove = async (item, what, forever, label) => {
    const action = forever ? "PERMANENTLY delete" : "Move to Trash:";
    const warning = forever ? "\n\nThis cannot be undone." : "";
    if (!confirm(`${action} ${label} for "${item.title}"?${warning}`)) return;
    release();
    try {
      state.library = await api(`library/${item.id}`, { what, forever });
    } catch (error) {
      render();
      throw error;
    }
    if (state.project?.id === item.id) {
      state.project = what === "project" ? null : await api(`projects/${item.id}`);
    }
    render();
  };

  const release = () => root.querySelectorAll("video").forEach((video) => {
    video.pause();
    video.removeAttribute("src");
    video.load();
  });

  const show = (item, name) => h("button", { onclick: () => api(`library/${item.id}/show`, { name }) }, icon("folder"), "Show in folder");
  const file = (item, name) => `/files/${item.id}/${encodeURIComponent(name)}`;
  const player = (src, poster) => {
    const video = h("video", { src, controls: true, preload: poster ? "none" : "metadata", playsInline: true });
    if (poster) video.poster = poster;
    video.onplay = () => root.querySelectorAll("video").forEach((other) => other !== video && other.pause());
    return video;
  };

  const source = (item) => item.source_bytes ? h("div", { className: "source" },
    player(`/media/${item.id}#t=1`),
    h("div", {}, h("strong", {}, "Downloaded video"), h("div", { className: "dim" }, readable(item.source_bytes)), show(item, null))) : null;

  const shorts = (item) => item.shorts.length ? h("div", { className: "shorts" }, item.shorts.map((short) => h("figure", {},
    player(file(item, short.name) + (short.image ? "" : "#t=0.5"), short.image && file(item, short.image)),
    h("figcaption", {},
      h("div", { className: "name", title: short.name }, short.name.replace(/\.mp4$/, "")),
      h("div", { className: "dim" }, readable(short.bytes)),
      show(item, short.name))))) : h("p", { className: "dim" }, "No exported shorts.");

  const line = (item, what, label, bytes) => h("div", { className: "row" },
    h("span", {}, bytes === null ? label : `${label}: ${readable(bytes)}`),
    h("button", { disabled: item.busy || bytes === 0, onclick: () => remove(item, what, false, label.toLowerCase()) }, "Move to Trash"),
    h("button", { className: "danger", disabled: item.busy || bytes === 0, onclick: () => remove(item, what, true, label.toLowerCase()) }, "Delete forever"));

  const page = h("div", { className: "page" });
  root.append(page);
  page.append(
    h("h1", {}, `Storage: ${readable(total)}`),
    h("p", { className: "dim" }, "Removing files here does not touch videos already on YouTube, or your own original files. Trash still uses disk space until you empty it."),
    items.length ? h("div", { className: "items" }, items.map((item) => h("article", { className: "card" }, h("div", { className: "body" },
      h("div", { className: "row spread" },
        h("h3", {}, item.title),
        h("button", { onclick: () => open(item.id) }, "Open")),
      h("div", { className: "origin dim" },
        h("span", { title: item.origin }, item.origin),
        h("span", {}, item.published ? `${item.published} published` : "Nothing published yet")),
      source(item),
      shorts(item),
      h("div", { className: "cleanup" },
        h("h2", {}, "Free up space"),
        line(item, "source", "Downloaded video", item.source_bytes),
        line(item, "exports", "Exported shorts", item.export_bytes),
        line(item, "project", "Everything, including the project", null)))))) : h("p", { className: "dim" }, "Nothing saved yet. Videos you add show up here."));
}
