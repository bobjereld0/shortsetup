import { state, h, field, api, toast } from "./core.js";
import { installUpdate } from "./update.js";
import { notificationsAvailable } from "./status.js";
import { helpersSection } from "./helpers.js";

const when = (seconds) => {
  const left = Math.max(0, Math.round(seconds - Date.now() / 1000));
  if (left < 90) return `back in ${left}s`;
  return left < 5400 ? `back in ${Math.round(left / 60)} min` : "back later";
};

const copyRow = (value) => {
  const input = h("input", { readOnly: true, value });
  const button = h("button", {}, "Copy");
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(value);
      button.textContent = "Copied";
    } catch {
      input.select();
      button.textContent = "Press Ctrl+C";
    }
    setTimeout(() => (button.textContent = "Copy"), 2000);
  };
  return h("div", { className: "command" }, input, button);
};

function keysSection(settings, refresh) {
  const act = async (body) => {
    state.home.settings = await api("keys", body);
    refresh();
  };
  const list = settings.keys.length
    ? settings.keys.map((item, index) => {
      const label = { ok: "Working", limited: item.until ? `Used up, ${when(item.until)}` : "Used up", invalid: "Rejected" }[item.state];
      return h("div", { className: "key" },
        h("div", {}, h("strong", {}, item.label), h("small", {}, `${settings.providers[item.provider].label} · ending ${item.tail}${item.owned ? "" : " · shared by the host"}`)),
        h("span", { className: `badge ${item.state}`, title: item.note }, label),
        item.owned ? [
          index > 0 ? h("button", { title: "Try this key earlier", onclick: () => act({ action: "move", id: item.id, direction: "up" }) }, "↑") : null,
          h("button", { className: "danger", onclick: () => act({ action: "remove", id: item.id }) }, "Remove"),
        ] : null);
    })
    : [h("p", { className: "dim" }, "No keys yet.")];

  const provider = h("select", {}, Object.entries(settings.providers).map(([id, info]) => h("option", { value: id }, info.label)));
  const key = h("input", { type: "password", autocomplete: "off", placeholder: "Paste a key" });
  const label = h("input", { placeholder: "Name (optional)", maxLength: 30 });
  const address = h("input", { placeholder: "https://api.openai.com/v1" });
  const model = h("input", { placeholder: "Default" });
  const extra = h("div", { className: "row", hidden: true }, field("Address (for OpenAI-compatible services)", address), field("Model", model));
  const links = { gemini: "https://aistudio.google.com/apikey", openai: "https://platform.openai.com/api-keys", anthropic: "https://console.anthropic.com/settings/keys" };
  const getKey = h("a", { href: links.gemini, target: "_blank", rel: "noreferrer" }, "Get a key");
  provider.onchange = () => {
    extra.hidden = provider.value === "gemini";
    address.placeholder = settings.providers[provider.value].base || "";
    model.placeholder = settings.providers[provider.value].model;
    address.parentElement.hidden = provider.value !== "openai";
    getKey.href = links[provider.value];
  };
  provider.onchange();
  const add = h("button", {
    onclick: async () => {
      await act({ action: "add", provider: provider.value, key: key.value, label: label.value, base_url: address.value, model: model.value });
      key.value = "";
      label.value = "";
    },
  }, "Add key");

  return h("section", {},
    h("h2", {}, "AI keys"),
    h("p", { className: "dim" }, "Add as many as you like. They are used in this order. When one runs out, the next one takes over by itself, and you get a notice if every key is used up."),
    h("div", { className: "keys" }, list),
    settings.keys.some((k) => k.state !== "ok") ? h("button", { onclick: () => act({ action: "recheck" }) }, "Check them again now") : null,
    h("div", { className: "row" }, field("Service", provider), field("Key", key)),
    h("div", { className: "row" }, field("Name", label)),
    extra,
    h("div", { className: "row" }, add, getKey),
    settings.share_keys !== null ? h("label", { className: "check" },
      h("input", { type: "checkbox", checked: settings.share_keys, onchange: (event) => act({ action: "share", value: event.target.checked }) }),
      "Let people on my wifi use my keys") : null,
    h("p", { className: "note" }, "Keys are encrypted on this computer."));
}

function youtubeSection(settings, refresh, dialog, render) {
  const file = h("input", { type: "file", accept: ".json" });
  const paste = h("div", { hidden: true });
  const connect = async () => {
    if (file.files[0]) state.home.settings = await api("settings", { client_file: await file.files[0].text() });
    const tab = settings.user.owner ? window.open("", "_blank") : null;
    let reply;
    try {
      reply = await api("youtube/connect", {});
      if (tab) tab.location = reply.url;
    } catch (error) {
      tab?.close();
      throw error;
    }
    const before = settings.accounts.length;
    if (reply.paste) {
      const address = h("input", { placeholder: "Paste the address from the page that failed to load" });
      paste.hidden = false;
      paste.replaceChildren(
        h("p", { className: "dim" }, "Google will send you to a page that says it can't be reached. That is expected. Copy its full address from the browser bar and paste it here."),
        h("a", { href: reply.url, target: "_blank", rel: "noreferrer" }, "Open Google sign-in"),
        h("div", { className: "command" }, address, h("button", {
          onclick: async () => {
            const result = await api("youtube/finish", { address: address.value });
            state.home.settings = result;
            toast(`Connected ${result.connected}`, "ok");
            refresh();
          },
        }, "Finish")));
      return;
    }
    const watch = setInterval(async () => {
      state.home = await api("home");
      if (state.home.settings.accounts.length !== before || !dialog.open) {
        clearInterval(watch);
        if (dialog.open) refresh();
        render();
      }
    }, 2000);
  };
  const accounts = settings.accounts.length
    ? settings.accounts.map((item) => h("div", { className: "key" },
      h("div", {}, h("strong", {}, item.title), item.expired ? h("small", { className: "danger" }, "Sign-in expired. Connect again") : null),
      h("button", { className: "danger", onclick: async () => { state.home.settings = await api("youtube/remove", { id: item.id }); refresh(); render(); } }, "Remove")))
    : [h("p", { className: "dim" }, "No channels connected.")];

  const own = settings.has_client && !settings.client_bundled;
  return h("section", {},
    h("h2", {}, "YouTube channels"),
    h("div", { className: "keys" }, accounts),
    settings.has_client ? h("button", { className: "primary", onclick: connect }, settings.accounts.length ? "Add another channel" : "Sign in with Google") : null,
    settings.has_client ? h("p", { className: "note" }, "Google asks which account to use. If that account has several channels, it also asks which channel. Repeat to add more.") : null,
    paste,
    !settings.has_client || own || !settings.client_bundled ? h("details", { open: !settings.has_client },
      h("summary", { className: "dim" }, settings.has_client ? "Use my own Google app instead" : "One-time setup"),
      h("ol", {},
        h("li", {}, h("a", { href: "https://console.cloud.google.com/apis/library/youtube.googleapis.com", target: "_blank", rel: "noreferrer" }, "Create a project and enable YouTube Data API v3")),
        h("li", {}, "Set up the consent screen and add your email under Audience, Test users. In testing mode sign-in lasts 7 days"),
        h("li", {}, "Create an OAuth client of type Desktop app and download its JSON file")),
      field(settings.has_client ? "OAuth client file (saved)" : "OAuth client file", file),
      settings.has_client ? null : h("button", { onclick: connect }, "Save and sign in")) : null);
}

function autoUpdate(settings) {
  const box = h("input", { type: "checkbox", checked: settings.auto_update });
  box.onchange = async () => (state.home.settings = await api("settings", { auto_update: box.checked }));
  return h("label", { className: "check" }, box, "Check for updates and install them every time the app starts");
}

function followingSection(settings) {
  const auto = h("input", { type: "checkbox", checked: settings.auto_start });
  auto.onchange = async () => (state.home.settings = await api("settings", { auto_start: auto.checked }));
  return h("section", {},
    h("h2", {}, "People you follow"),
    h("label", { className: "check" }, auto, "Start finding clips as soon as I press Use this video"),
    h("p", { className: "note" }, "When this is off, the link is filled in and you press Find clips yourself."));
}

function performanceSection(settings) {
  const limits = settings.limits;
  const speed = h("select", {}, [["base", "Fast"], ["small", "Balanced"], ["medium", "Accurate, slow"]].map(([v, l]) => h("option", { value: v }, l)));
  speed.value = settings.whisper_model;
  speed.onchange = async () => (state.home.settings = await api("settings", { whisper_model: speed.value }));
  const output = h("span", {}, `${limits.percent}%`);
  const slider = h("input", { type: "range", min: 30, max: 100, step: 5, value: limits.percent });
  slider.oninput = () => (output.textContent = `${slider.value}%`);
  slider.onchange = async () => (state.home.settings = await api("settings", { cpu_percent: Number(slider.value) }));
  return h("section", {},
    h("h2", {}, "Performance"),
    field("Caption accuracy", speed),
    h("label", { className: "field" }, h("span", {}, "Most of this computer the app may use"), h("div", { className: "row" }, slider, output)),
    h("p", { className: "note" }, `The rest stays free for your other programs. Work is slower on weaker computers but still finishes. ${limits.cores} cores here, ${limits.threads} used. Applies fully after the app restarts.`));
}

function wifiSection(settings, refresh) {
  const lan = settings.lan;
  const password = h("input", { type: "password", autocomplete: "new-password", minLength: 8, placeholder: lan.has_password ? "Saved. Type to change it" : "At least 8 characters" });
  const change = async (enabled) => {
    state.home.settings = await api("lan", { enabled, password: password.value });
    refresh();
  };
  return h("section", {},
    h("h2", {}, "Other devices on your wifi"),
    h("p", { className: "dim" }, "Phones and computers on the same wifi can open the app with this password. Each person signs in with their own name and password and gets their own videos, keys and channels. They never get control of this computer."),
    field("Wifi password", password),
    lan.enabled
      ? h("div", { className: "row" },
        h("button", { className: "primary", onclick: () => change(true) }, "Save password"),
        h("button", { onclick: () => change(false) }, "Turn off"))
      : h("button", { onclick: () => change(true) }, "Turn on"),
    lan.running ? h("div", { className: "addresses" },
      h("span", { className: "note" }, "Open one of these on the other device. Your browser will warn about the certificate once. Continue anyway. The connection is encrypted."),
      lan.urls.map(copyRow)) : null,
    lan.running && lan.people.length ? h("p", { className: "note" }, `People: ${lan.people.join(", ")}`) : null);
}

function notificationsSection() {
  if (!notificationsAvailable()) return null;
  const status = h("p", { className: "note" }, "");
  const button = h("button", {}, "Allow notifications");
  const refresh = () => {
    const permission = Notification.permission;
    button.hidden = permission !== "default";
    status.textContent = { granted: "On. You will be told when something finishes or needs you.", denied: "Blocked in the browser settings for this site.", default: "Get a message when something finishes or needs you while you are in another window." }[permission];
  };
  button.onclick = async () => {
    await Notification.requestPermission();
    refresh();
  };
  refresh();
  const section = h("section", {}, h("h2", {}, "Notifications"), status, button);
  if (state.home.settings.user.owner) status.append(" Windows notices from this computer are always on.");
  return section;
}

export function openSettings(render) {
  const dialog = document.getElementById("settings");
  const settings = state.home.settings;
  const refresh = () => openSettings(render);

  const status = h("p", { className: "dim" }, "");
  const update = h("button", {}, "Check for updates");
  let available = false;
  const command = h("input", { readOnly: true });
  const install = h("div", { className: "command", hidden: true }, command);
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
    h("h1", {}, settings.user.owner ? "Settings" : `Settings for ${settings.user.name}`),
    keysSection(settings, refresh),
    youtubeSection(settings, refresh, dialog, render),
    notificationsSection(),
    followingSection(settings),
    settings.user.owner ? performanceSection(settings) : null,
    settings.user.owner ? wifiSection(settings, refresh) : null,
    settings.user.owner ? helpersSection(refresh) : null,
    settings.user.owner ? h("section", {}, h("h2", {}, "Updates"), autoUpdate(settings), update, status, install) : null,
    h("footer", {},
      !settings.user.owner ? h("button", { onclick: async () => { await api("logout", {}); location.href = "/login.html"; } }, "Sign out") : null,
      h("button", { className: "primary", onclick: () => { dialog.close(); render(); } }, "Done")));
  if (!dialog.open) dialog.showModal();
}
