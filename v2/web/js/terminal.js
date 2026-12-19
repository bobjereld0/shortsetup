import { state, h, api, toast } from "./core.js";
import { icon } from "./icons.js";
import { restartApp } from "./update.js";

// The window that used to open behind the app now lives here. It shows the same log the console would have printed.
let position = -1;
let timer = null;
let text = "";

export function openTerminal() {
  const dialog = document.getElementById("terminal");
  const output = h("pre", { className: "console", tabIndex: 0 }, text || "Waiting for messages...");
  const owner = state.home.settings.user.owner;

  const stick = () => output.scrollHeight - output.scrollTop - output.clientHeight < 40;
  async function pull() {
    clearTimeout(timer);
    if (!dialog.open) return;
    try {
      const data = await fetch(`/api/logs?after=${position}`).then((r) => r.json());
      if (data.reset) text = "";
      if (data.text) {
        const follow = stick();
        text += data.text;
        if (text.length > 200000) text = text.slice(-150000);
        output.textContent = text;
        if (follow) output.scrollTop = output.scrollHeight;
      }
      if (typeof data.next === "number") position = data.next;
    } catch {
      // The app may be restarting. Try again in a moment.
    }
    timer = setTimeout(pull, 1000);
  }

  const restart = async (event) => {
    const busy = state.project?.job?.busy;
    if (!confirm(busy ? "A task is still running and will be lost. Restart Shorts Studio anyway?" : "Restart Shorts Studio? This page reloads when it is back.")) return;
    try {
      await restartApp(event.currentTarget);
    } catch {
      // The message is already shown.
    }
  };

  const quit = async () => {
    const busy = state.project?.job?.busy;
    if (!confirm(busy ? "A task is still running and will be lost. Close Shorts Studio anyway?" : "Close Shorts Studio? You can open it again from the desktop shortcut.")) return;
    try {
      await api("quit", {});
    } catch {
      return;
    }
    dialog.close();
    document.body.replaceChildren(h("p", { className: "narrow" }, "Shorts Studio has closed. You can close this tab."));
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      toast("Copied", "ok");
    } catch {
      toast("Could not copy. Select the text and press Ctrl+C.");
    }
  };

  dialog.replaceChildren(
    h("h1", {}, "Terminal"),
    h("p", { className: "dim pad" }, "Everything the app reports while it works. Keys and passwords are hidden. Send this if something goes wrong."),
    output,
    h("footer", {},
      owner ? h("button", { className: "danger", onclick: quit }, "Quit app") : null,
      owner ? h("button", { onclick: restart }, "Restart app") : null,
      h("button", { onclick: copy }, "Copy"),
      h("button", { className: "primary", onclick: () => dialog.close() }, "Close")));
  dialog.onclose = () => clearTimeout(timer);
  dialog.showModal();
  output.scrollTop = output.scrollHeight;
  pull();
}

export const terminalIcon = () => icon("terminal");
