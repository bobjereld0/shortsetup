import { state, h, field, api } from "./core.js";

const gigabytes = (value) => (value ? `${Math.round(value)} GB RAM` : "");

function copyRow(value) {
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
}

function controls(info, apply) {
  const box = (key, label, disabled = false) => {
    const input = h("input", { type: "checkbox", checked: Boolean(info[key]), disabled });
    input.onchange = () => apply({ [key]: input.checked });
    return h("label", { className: "check" }, input, label);
  };
  const output = h("span", {}, `${info.percent}%`);
  const slider = h("input", { type: "range", min: 30, max: 100, step: 5, value: info.percent });
  slider.oninput = () => (output.textContent = `${slider.value}%`);
  slider.onchange = () => apply({ percent: Number(slider.value) });
  return h("div", { className: "helper-options" },
    box("storage", "Store videos here"),
    box("processing", "Help with processing"),
    info.processing ? h("div", { className: "sub" },
      box("cpu", `CPU (${info.cores} cores)`),
      box("ram", gigabytes(info.ram) || "RAM"),
      box("gpu", info.gpu ? "GPU" : "GPU (none found)", !info.gpu)) : null,
    h("label", { className: "field" }, h("span", {}, "Most of that PC the app may use"), h("div", { className: "row" }, slider, output)));
}

export function helpersSection(refresh) {
  const section = h("section", { className: "helpers" }, h("h2", {}, "Helper PCs"), h("p", { className: "dim" }, "Loading..."));
  const show = (data) => {
    const own = data.self;
    const turn = h("input", { type: "checkbox", checked: own.enabled });
    turn.onchange = async () => show(await api("helpers", { action: "self", changes: { enabled: turn.checked } }));
    const code = h("input", { placeholder: "Paste the code from the helper PC" });
    const add = h("button", { className: "primary" }, "Add helper PC");
    add.onclick = async () => {
      add.disabled = true;
      try {
        show(await api("helpers", { action: "add", code: code.value }));
      } finally {
        add.disabled = false;
      }
    };
    section.replaceChildren(
      h("h2", {}, "Helper PCs"),
      h("p", { className: "dim" }, "Let a second PC that also runs Shorts Studio store your videos and share the work. Turn this on there, copy its code, and add it here."),
      h("label", { className: "check" }, turn, `Use this PC (${own.name}) as a helper for another PC`),
      own.enabled ? h("div", { className: "helper-card" },
        h("span", { className: "note" }, "Copy this code to the PC that will use this one. Anyone with the code can use this PC, so keep it private."),
        copyRow(own.code),
        controls(own, async (changes) => show(await api("helpers", { action: "self", changes })))) : null,
      h("h3", {}, "PCs that help this one"),
      data.devices.length ? data.devices.map((device) => h("div", { className: "helper-card" },
        h("div", { className: "row spread" },
          h("strong", {}, device.name),
          h("span", { className: device.online ? "dim" : "danger" }, device.online ? `${device.os}, online` : "Not reachable")),
        device.online
          ? controls(device, async (changes) => show(await api("helpers", { action: "configure", id: device.id, changes })))
          : h("p", { className: "note" }, device.error),
        h("button", { className: "danger", onclick: async () => confirm(`Stop using ${device.name} as a helper?`) && show(await api("helpers", { action: "remove", id: device.id })) }, "Remove")))
        : h("p", { className: "dim" }, "None added yet."),
      field("Add a helper PC", code),
      add);
  };
  api("helpers").then(show).catch((error) => section.replaceChildren(h("h2", {}, "Helper PCs"), h("p", { className: "danger" }, error.message)));
  return section;
}
