import { state, h, field, api, projectApi, flush, clock, toast } from "./core.js";

let catalog = null;

function starts(clip, style) {
  const moments = [];
  if (!style.sfx.enabled) return moments;
  if (style.sfx.intro) moments.push([style.sfx.intro, 0.01]);
  if (style.sfx.transition) {
    let last = -10;
    let removed = 0;
    for (const [from, to] of clip.cuts) {
      const output = from - removed;
      removed += to - from;
      if (from > 0 && to < clip.end - clip.start && output - last >= 1.5) {
        moments.push([style.sfx.transition, to]);
        last = output;
      }
    }
  }
  return moments.concat((clip.sounds || []).map((s) => [s.id, s.at]));
}

export function soundPlayer(clip, style) {
  let previous = 0;
  return (now) => {
    if (now > previous && now - previous < 3) {
      for (const [id, at] of starts(clip, style())) {
        if (at > previous && at <= now) new Audio(`/sfx/${id}`).play().catch(() => {});
      }
    }
    previous = now;
  };
}

function picker(value, onChange, none) {
  const select = h("select", {}, h("option", { value: "" }, none));
  for (const category of [...new Set(catalog.map((s) => s.category))]) {
    select.append(h("optgroup", { label: category }, catalog.filter((s) => s.category === category).map((s) => h("option", { value: s.id }, s.name))));
  }
  select.value = value;
  select.onchange = () => {
    if (select.value) new Audio(`/sfx/${select.value}`).play().catch(() => {});
    onChange(select.value);
  };
  return select;
}

export function soundPanel({ clip, style, save, go, render, time, seek, scope }) {
  const holder = h("div", {});

  const refresh = async () => {
    save();
    await flush();
    state.project = await projectApi("");
    render();
  };
  const changeClip = async (body) => {
    await flush();
    state.project = await projectApi(`/clips/${clip.id}`, body);
    render();
  };

  const download = async () => {
    await api("sfx", {});
    const wait = async () => {
      const result = await api("sfx");
      if (result.job.error) return toast(result.job.error);
      if (result.job.busy) return setTimeout(wait, 1500);
      catalog = result.sounds;
      build();
    };
    wait();
  };

  function build() {
    const { cuts, sfx } = style();
    const enabled = h("input", { type: "checkbox", checked: cuts.enabled });
    enabled.onchange = () => {
      cuts.enabled = enabled.checked;
      refresh();
    };
    const gap = h("input", { type: "range", min: 0.3, max: 2, step: 0.1, value: cuts.gap });
    gap.onchange = () => {
      cuts.gap = Number(gap.value);
      refresh();
    };
    const saved = clip.cuts.reduce((sum, [from, to]) => sum + to - from, 0);
    const restored = clip.restored || [];

    const effects = h("input", { type: "checkbox", checked: sfx.enabled });
    effects.onchange = () => {
      sfx.enabled = effects.checked;
      save();
    };
    const volume = h("input", { type: "range", min: -18, max: 9, step: 1, value: sfx.volume });
    volume.oninput = () => {
      sfx.volume = Number(volume.value);
      save();
    };
    const choose = (key) => (value) => {
      sfx[key] = value;
      save();
    };

    let chosen = "";
    const soundControls = !catalog ? [h("button", { onclick: download }, "Download sound effects")] : [
      field("On every cut", picker(sfx.transition, choose("transition"), "No sound")),
      field("At the start", picker(sfx.intro, choose("intro"), "No sound")),
      field("Volume", volume),
      field("Add a sound where the video is paused", picker("", (value) => (chosen = value), "Choose a sound")),
      h("button", { onclick: () => chosen && changeClip({ sounds: [...(clip.sounds || []), { id: chosen, at: Math.round(time() * 100) / 100 }] }) }, "Add here"),
      h("div", { className: "sounds" }, (clip.sounds || []).map((sound, index) => h("div", { className: "row spread" },
        h("span", {}, `${clock(sound.at)} ${catalog.find((s) => s.id === sound.id)?.name ?? sound.id}`),
        h("button", { onclick: () => changeClip({ sounds: clip.sounds.filter((_, i) => i !== index) }) }, "Remove")))),
    ];

    holder.replaceChildren(
      h("section", {},
        h("h2", {}, "Dead space"),
        h("label", { className: "check" }, enabled, "Cut pauses automatically"),
        field(`Cut pauses longer than ${cuts.gap}s`, gap),
        h("p", { className: "dim" }, `${clip.cuts.length} cuts, ${saved.toFixed(1)}s removed from this clip.`),
        h("div", { className: "sounds" }, clip.cuts.map(([from, to]) => h("div", { className: "row spread" },
          h("button", { className: "quiet", title: "Jump to this cut", onclick: () => seek(Math.max(0, from - 1)) }, `${clock(from)} (${(to - from).toFixed(1)}s)`),
          h("button", { onclick: () => changeClip({ restored: [...restored, (from + to) / 2] }) }, "Keep this pause")))),
        restored.length ? h("button", { onclick: () => changeClip({ restored: [] }) }, "Cut kept pauses again") : ""),
      h("section", {},
        h("h2", {}, "Sound effects"),
        h("label", { className: "check" }, effects, "Add sound effects"),
        ...soundControls,
        scope()),
      h("div", { className: "next" }, h("button", { className: "primary", onclick: () => go("publish") }, "Next: export and publish")));
  }

  build();
  api("sfx").then((result) => {
    if (result.sounds.length && !catalog) {
      catalog = result.sounds;
      build();
    }
  });
  return [holder];
}
