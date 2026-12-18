import { state, toast } from "./core.js";

const COLORS = { idle: "#7d7a72", busy: "#f2b33d", input: "#5cc8ff", error: "#ec7163", done: "#79c97d" };
const TITLES = { idle: "", busy: "Working", input: "Needs you", error: "Problem", done: "Done" };
const PRIORITY = ["error", "input", "done"];
const link = document.getElementById("icon");
const banner = document.getElementById("alert");
let pending = null;
let busy = false;
let after = -1;
let frame = 0;
let shown = "";

function faviconFor(mode, big) {
  const dot = mode === "busy" ? (big ? 8 : 5.5) : 6.5;
  const fade = mode === "busy" && !big ? 0.7 : 1;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#191917"/>`
    + `<path d="M11 8v16l13-8z" fill="${mode === "idle" ? "#7d7a72" : "#ecebe6"}"/>`
    + (mode === "idle" ? "" : `<circle cx="24" cy="24" r="${dot}" fill="${COLORS[mode]}" fill-opacity="${fade}" stroke="#111110" stroke-width="2"/>`)
    + "</svg>";
  return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}

function mode() {
  return pending || (busy ? "busy" : "idle");
}

function paint() {
  const current = mode();
  const key = `${current}${current === "busy" ? frame : ""}`;
  if (key === shown) return;
  shown = key;
  link.href = faviconFor(current, frame === 1);
  document.title = TITLES[current] ? `${TITLES[current]} · Shorts Studio` : "Shorts Studio";
}

function seen() {
  if (document.visibilityState === "visible" && document.hasFocus() && pending) {
    pending = null;
    paint();
  }
}

function desktopNotice(event) {
  if (state.home.settings.user.owner || !("Notification" in window) || Notification.permission !== "granted") return;
  const notice = new Notification(event.title, { body: event.message, icon: faviconFor(event.kind, true), tag: String(event.id) });
  notice.onclick = () => {
    window.focus();
    notice.close();
  };
}

function handle(event) {
  const watching = document.visibilityState === "visible" && document.hasFocus();
  if (watching) {
    toast(event.message ? `${event.title}. ${event.message}` : event.title, event.kind === "error" ? "error" : "ok");
    return;
  }
  desktopNotice(event);
  const kind = event.kind in COLORS ? event.kind : "input";
  if (!pending || PRIORITY.indexOf(kind) < PRIORITY.indexOf(pending)) pending = kind;
}

function showAlerts(alerts) {
  const first = alerts[0];
  banner.hidden = !first;
  if (first) banner.querySelector("span").textContent = first.text;
}

let reopened = null;

async function tick() {
  try {
    const visible = document.visibilityState === "visible" && document.hasFocus() ? 1 : 0;
    const response = await fetch(`/api/pulse?after=${after}&visible=${visible}`);
    if (response.status === 401) return (location.href = "/login.html");
    const data = await response.json();
    if (reopened !== null && data.reopen !== reopened) {
      location.reload();
      return;
    }
    reopened = data.reopen;
    busy = data.busy;
    showAlerts(data.alerts);
    if (after >= 0) data.events.forEach(handle);
    after = data.latest;
    paint();
  } catch {
    // The app may be restarting. Try again on the next beat.
  }
}

export function notificationsAvailable() {
  return "Notification" in window;
}

export function startStatus(openSettings) {
  banner.querySelector("button").onclick = openSettings;
  for (const name of ["focus", "pointerdown", "keydown"]) window.addEventListener(name, seen);
  document.addEventListener("visibilitychange", seen);
  setInterval(() => {
    frame = 1 - frame;
    if (mode() === "busy") paint();
  }, 700);
  window.addEventListener("pagehide", () => {
    navigator.sendBeacon("/api/gone", new Blob(["{}"], { type: "application/json" }));
  });
  setInterval(tick, 3000);
  tick();
}
