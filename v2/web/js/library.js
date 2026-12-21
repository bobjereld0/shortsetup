import { state, h, api } from "./core.js";
import { icon } from "./icons.js";

const readable = (bytes) => {
  if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(2)} GB`;
  return `${(bytes / 1e6).toFixed(bytes && bytes < 1e7 ? 1 : 0)} MB`;
};

const gigabytes = (bytes) => (bytes >= 1e12 ? `${(bytes / 1e12).toFixed(1)} TB` : `${(bytes / 1e9).toFixed(bytes < 1e10 ? 1 : 0)} GB`);
let pcs = { pcs: [], target: { device: "", drive: "" } };
let poll = 0;

function drivePanel(render) {
  const panel = h("section", { className: "drives" });
  const choose = async (device, drive) => {
    pcs = await api("storage", { device, drive });
    show();
  };
  const tile = (pc, drive) => {
    const picked = pcs.target.device === pc.id && pcs.target.drive === (drive?.id || "");
    const used = drive ? 1 - drive.free / drive.total : 0;
    return h("button", { className: `drive${picked ? " picked" : ""}`, disabled: drive && !drive.writable, onclick: () => choose(pc.id, drive?.id || "") },
      h("strong", {}, drive ? `${drive.id.length <= 2 ? drive.id : drive.label || drive.id}${drive.id.length <= 2 && drive.label ? ` ${drive.label}` : ""}` : "Documents"),
      h("span", { className: "dim" }, drive ? `${gigabytes(drive.free)} free of ${gigabytes(drive.total)}` : "Default place"),
      drive ? h("span", { className: "bar" }, h("i", { style: `width:${Math.round(used * 100)}%` })) : null,
      picked ? h("span", { className: "tag" }, "New videos go here") : null);
  };
  const show = () => panel.replaceChildren(
    h("h2", {}, "Where your videos are kept"),
    ...pcs.pcs.map((pc) => h("div", { className: "pc" },
      h("h3", {}, pc.name, pc.online ? null : h("span", { className: "danger" }, "  not reachable")),
      pc.online && pc.storage ? h("div", { className: "drive-row" }, pc.id ? null : tile(pc, null), pc.drives.map((drive) => tile(pc, drive)))
        : h("p", { className: "dim" }, pc.online ? "Storing videos is off on this PC." : pc.error))));
  panel.append(h("p", { className: "note" }, "New exports are saved on the drive you pick. On another PC they are sent there as soon as they are exported, and brought back when you publish."));
  api("drives").then((data) => {
    const first = !pcs.pcs.length;
    pcs = data;
    if (first) render();
    else show();
  }).catch(() => panel.remove());
  return panel;
}

export function libraryView(root, { open, render }) {
  const items = state.library;
  clearTimeout(poll);
  if (items.some((item) => item.busy)) {
    poll = setTimeout(async () => {
      if (state.step !== "library") return;
      state.library = await api("library");
      render();
    }, 1500);
  }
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

  const show = (item, name, short) => short?.remote
    ? h("span", { className: "dim" }, `On ${item.remote.name}`)
    : h("button", { onclick: () => api(`library/${item.id}/show`, { name }) }, icon("folder"), "Show in folder");
  const file = (item, name, short) => short?.remote
    ? `/api/remote/file?${new URLSearchParams({ device: item.remote.device, drive: item.remote.drive, folder: item.remote.folder, name })}`
    : `/files/${item.id}/${encodeURIComponent(name)}`;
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
    player(file(item, short.name, short) + (short.image ? "" : "#t=0.5"), short.image && file(item, short.image)),
    h("figcaption", {},
      h("div", { className: "name", title: short.name }, short.name.replace(/\.mp4$/, "")),
      h("div", { className: "dim" }, readable(short.bytes)),
      show(item, short.name, short))))) : h("p", { className: "dim" }, "No exported shorts.");

  const mover = (item) => {
    const choices = pcs.pcs.filter((pc) => pc.online && pc.storage).flatMap((pc) => [
      ...(pc.id ? [] : [{ value: "|", label: `${pc.name}: Documents` }]),
      ...pc.drives.filter((drive) => drive.writable).map((drive) => ({ value: `${pc.id}|${drive.id}`, label: `${pc.name}: ${drive.id.length <= 2 ? drive.id : drive.label || drive.id}` }))]);
    if (!choices.length || (!item.export_bytes && !item.remote)) return null;
    const select = h("select", {}, choices.map((choice) => h("option", { value: choice.value }, choice.label)));
    const go = h("button", { disabled: item.busy, onclick: async () => {
      const [device, drive] = select.value.split("|");
      state.library = await api(`library/${item.id}/move`, { device, drive });
      render();
    } }, "Move exported videos");
    return h("div", { className: "row" }, select, go);
  };

  const line = (item, what, label, bytes) => h("div", { className: "row" },
    h("span", {}, bytes === null ? label : `${label}: ${readable(bytes)}`),
    h("button", { disabled: item.busy || bytes === 0, onclick: () => remove(item, what, false, label.toLowerCase()) }, "Move to Trash"),
    h("button", { className: "danger", disabled: item.busy || bytes === 0, onclick: () => remove(item, what, true, label.toLowerCase()) }, "Delete forever"));

  const page = h("div", { className: "page" });
  root.append(page);
  page.append(
    h("h1", {}, `Storage: ${readable(total)}`),
    state.home.settings.user.owner ? drivePanel(render) : null,
    h("p", { className: "dim" }, "Removing files here does not touch videos already on YouTube, or your own original files. Trash still uses disk space until you empty it."),
    items.length ? h("div", { className: "items" }, items.map((item) => h("article", { className: "card" }, h("div", { className: "body" },
      h("div", { className: "row spread" },
        h("h3", {}, item.title),
        h("button", { onclick: () => open(item.id) }, "Open")),
      item.busy && item.working ? h("p", { className: "dim" }, item.working) : null,
      h("div", { className: "origin dim" },
        h("span", { title: item.origin }, item.origin),
        h("span", {}, item.published ? `${item.published} published` : "Nothing published yet")),
      source(item),
      shorts(item),
      h("div", { className: "cleanup" },
        h("h2", {}, "Free up space"),
        line(item, "source", "Downloaded video", item.source_bytes),
        line(item, "exports", "Exported shorts", item.export_bytes),
        line(item, "project", "Everything, including the project", null),
        mover(item)))))) : h("p", { className: "dim" }, "Nothing saved yet. Videos you add show up here."));
}
