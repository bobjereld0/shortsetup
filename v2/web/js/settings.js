import { state, h, field, api } from "./core.js";

export function openSettings(render) {
  const dialog = document.getElementById("settings");
  const settings = state.home.settings;
  const key = h("input", { type: "password", autocomplete: "off", placeholder: settings.has_key ? "Saved. Paste to replace" : "Paste your key" });
  const model = h("select", {}, [["base", "Fast"], ["small", "Balanced"], ["medium", "Accurate, slow"]].map(([v, l]) => h("option", { value: v }, l)));
  model.value = settings.whisper_model;
  const file = h("input", { type: "file", accept: ".json" });

  const save = async () => {
    const body = { gemini_key: key.value, whisper_model: model.value };
    if (file.files[0]) body.client_file = await file.files[0].text();
    state.home.settings = await api("settings", body);
  };
  const connect = async () => {
    await save();
    const tab = window.open("", "_blank");
    try {
      tab.location = (await api("youtube/connect", {})).url;
    } catch (error) {
      tab.close();
      throw error;
    }
    const watch = setInterval(async () => {
      state.home = await api("home");
      if (state.home.settings.channel || !dialog.open) {
        clearInterval(watch);
        if (dialog.open) openSettings(render);
        render();
      }
    }, 2000);
  };

  dialog.replaceChildren(
    h("h1", {}, "Settings"),
    field("Gemini API key", key),
    h("p", { className: "dim" }, h("a", { href: "https://aistudio.google.com/apikey", target: "_blank", rel: "noreferrer" }, "Get a free key")),
    field("Caption accuracy", model),
    h("h2", {}, "YouTube publishing"),
    h("p", {}, settings.channel ? `Connected to ${settings.channel}` : "Not connected"),
    h("ol", {},
      h("li", {}, h("a", { href: "https://console.cloud.google.com/apis/library/youtube.googleapis.com", target: "_blank", rel: "noreferrer" }, "Create a project and enable YouTube Data API v3")),
      h("li", {}, "Set up the consent screen and publish the app to In production, or sign-in expires weekly"),
      h("li", {}, "Create an OAuth client of type Desktop app and download its JSON file")),
    field(settings.has_client ? "OAuth client file (saved)" : "OAuth client file", file),
    h("div", { className: "row spread" },
      h("button", { onclick: connect }, "Connect YouTube"),
      h("div", { className: "row" },
        h("button", { onclick: () => dialog.close() }, "Cancel"),
        h("button", { className: "primary", onclick: async () => { await save(); dialog.close(); render(); } }, "Save"))));
  if (!dialog.open) dialog.showModal();
}
