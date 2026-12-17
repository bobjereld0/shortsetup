import { state, h, api } from "./core.js";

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
    state.library = await api(`library/${item.id}`, { what, forever });
    if (state.project?.id === item.id) {
      state.project = what === "project" ? null : await api(`projects/${item.id}`);
    }
    render();
  };

  const line = (item, what, label, bytes) => h("div", { className: "row" },
    h("span", {}, bytes === null ? label : `${label}: ${readable(bytes)}`),
    h("button", { disabled: item.busy || bytes === 0, onclick: () => remove(item, what, false, label.toLowerCase()) }, "Move to Trash"),
    h("button", { className: "danger", disabled: item.busy || bytes === 0, onclick: () => remove(item, what, true, label.toLowerCase()) }, "Delete forever"));

  root.append(
    h("h1", {}, `Storage: ${readable(total)}`),
    h("p", { className: "dim" }, "Removing files here does not touch videos already on YouTube, or your own original files. Trash still uses disk space until you empty it."),
    items.length ? h("div", { className: "items" }, items.map((item) => h("article", { className: "card" }, h("div", { className: "body" },
      h("div", { className: "row spread" },
        h("strong", {}, item.title),
        h("button", { onclick: () => open(item.id) }, "Open")),
      h("div", { className: "dim" }, item.published ? `${item.published} published` : "Nothing published yet"),
      line(item, "source", "Downloaded video", item.source_bytes),
      line(item, "exports", "Exported shorts", item.export_bytes),
      line(item, "project", "Everything, including the project", null))))) : h("p", {}, "Nothing saved yet."));
}
