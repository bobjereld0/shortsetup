export const state = { home: null, project: null, step: "source", selected: 0, move: null, resume: null, inflight: 0 };

// 0 to 1 shown as 00.00%, so the width never jumps around while it counts up.
export const percent = (fraction) => `${(Math.min(1, Math.max(0, fraction)) * 100).toFixed(2).padStart(5, "0")}%`;

export function h(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) element.addEventListener(key.slice(2), value);
    else if (key in element && key !== "list") element[key] = value;
    else element.setAttribute(key, value);
  }
  element.append(...children.flat().filter((child) => child !== null && child !== false && child !== undefined));
  return element;
}

export const field = (label, control) => h("label", { className: "field" }, h("span", {}, label), control);

let toastTimer;
export function toast(message, kind = "error") {
  const element = document.getElementById("toast");
  element.textContent = message;
  element.dataset.kind = kind;
  element.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (element.hidden = true), 7000);
}

export async function api(path, body) {
  const options = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const response = await fetch(`/api/${path}`, options);
  const data = await response.json();
  if (response.status === 401 && data.login) location.href = "/login.html";
  if (!response.ok) {
    toast(data.error);
    throw new Error(data.error);
  }
  return data;
}

export const projectApi = (path, body) => api(`projects/${state.project.id}${path}`, body);

export const keptClips = () => state.project.clips.filter((clip) => clip.status === "kept");

export const clock = (seconds) => {
  const s = Math.floor(seconds);
  const hours = Math.floor(s / 3600);
  const rest = `${String(Math.floor((s % 3600) / 60)).padStart(hours ? 2 : 1, "0")}:${String(s % 60).padStart(2, "0")}`;
  return hours ? `${hours}:${rest}` : rest;
};

const pending = new Map();
export function saveLater(key, send) {
  clearTimeout(pending.get(key)?.timer);
  const run = () => {
    pending.delete(key);
    return send();
  };
  pending.set(key, { run, timer: setTimeout(run, 400) });
}

export async function flush() {
  await Promise.all([...pending.values()].map((item) => {
    clearTimeout(item.timer);
    return item.run();
  }));
}
