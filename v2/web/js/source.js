import { state, h, field, api } from "./core.js";
import { icon } from "./icons.js";

export function sourceView(root, { open }) {
  const source = h("input", { placeholder: "YouTube, Twitch or Kick link, or a file path", required: true });
  const wanted = h("input", { type: "number", min: 1, max: 30, value: 3 });
  const min = h("input", { type: "number", min: 5, max: 170, value: 20 });
  const max = h("input", { type: "number", min: 10, max: 180, value: 60 });
  const submit = h("button", { className: "primary" }, "Find clips");

  const form = h("form", {
    className: "form",
    onsubmit: async (event) => {
      event.preventDefault();
      submit.disabled = true;
      try {
        const project = await api("projects", { source: source.value, wanted: wanted.value, min: min.value, max: max.value });
        await open(project.id);
      } finally {
        submit.disabled = false;
      }
    },
  },
  field("Video", source),
  h("div", { className: "row" }, field("How many clips", wanted), field("Shortest (seconds)", min), field("Longest (seconds)", max)),
  submit);

  root.append(h("div", { className: "narrow" },
    h("h1", {}, "New video"),
    h("p", { className: "dim" }, "Paste a long video or stream. You choose which clips to keep before anything is exported."),
    form,
    state.home.projects.length ? h("h2", {}, "Recent") : null,
    h("div", { className: "recent" }, state.home.projects.map((p) => h("button", { onclick: () => open(p.id) }, h("span", {}, p.title), icon("arrow"))))));
}
