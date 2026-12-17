import { state, h, field, api } from "./core.js";
import { installUpdate } from "./update.js";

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

  const status = h("p", { className: "dim" }, "");
  const update = h("button", {}, "Check for updates");
  let available = false;
  const command = h("input", { readOnly: true });
  const copyButton = h("button", {}, "Copy");
  const install = h("div", { className: "command", hidden: true }, command, copyButton);
  copyButton.onclick = async () => {
    try {
      await navigator.clipboard.writeText(command.value);
      copyButton.textContent = "Copied";
    } catch {
      command.select();
      copyButton.textContent = "Press Ctrl+C";
    }
    setTimeout(() => (copyButton.textContent = "Copy"), 2000);
  };
  update.onclick = async () => {
    if (available) return installUpdate(update);
    update.disabled = true;
    status.textContent = "Checking...";
    try {
      const result = await api("update");
      available = result.available;
      command.value = result.install;
      install.hidden = result.managed;
      if (available) {
        update.textContent = "Install update";
        update.className = "primary";
        status.textContent = "A new version is ready.";
      } else {
        status.textContent = result.managed
          ? `You have the latest version (${result.version}).`
          : "This copy can't update itself. Close the app, then run this in " + (result.install.startsWith("irm") ? "PowerShell:" : "a terminal:");
      }
    } catch (error) {
      status.textContent = error.message;
    } finally {
      update.disabled = false;
    }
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
      h("li", {}, "Set up the consent screen and add your email under Audience, Test users. Sign-in lasts 7 days, then connect again"),
      h("li", {}, "Create an OAuth client of type Desktop app and download its JSON file")),
    field(settings.has_client ? "OAuth client file (saved)" : "OAuth client file", file),
    h("button", { onclick: connect }, "Connect YouTube"),
    h("h2", {}, "Updates"),
    update,
    status,
    install,
    h("div", { className: "row spread" },
      h("span", {}),
      h("div", { className: "row" },
        h("button", { onclick: () => dialog.close() }, "Cancel"),
        h("button", { className: "primary", onclick: async () => { await save(); dialog.close(); render(); } }, "Save"))));
  if (!dialog.open) dialog.showModal();
}
