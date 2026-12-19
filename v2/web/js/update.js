import { api, flush } from "./core.js";

export async function installUpdate(button) {
  const label = button.textContent;
  await flush();
  button.disabled = true;
  button.textContent = "Updating...";
  try {
    const result = await api("update", {});
    if (!result.restarting) return location.reload();
    const wait = () => setTimeout(() => fetch("/api/home").then(() => location.reload()).catch(wait), 1500);
    wait();
  } catch (error) {
    button.disabled = false;
    button.textContent = label;
    throw error;
  }
}

export async function restartApp(button) {
  await flush();
  button.disabled = true;
  button.textContent = "Restarting...";
  await api("restart", {});
  const wait = () => setTimeout(() => fetch("/api/home").then(() => location.reload()).catch(wait), 2500);
  wait();
}
