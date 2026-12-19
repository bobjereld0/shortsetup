import { state, h, field, api, projectApi, keptClips, saveLater, flush, clock, toast } from "./core.js";
import { boxesAt, createMove, moveBox, format, MIN_GLIDE } from "./motion.js";
import { OUT_W, OUT_H, targetAspect, activeBoxes, fitStyle, maxWidth, sizeBox } from "./geometry.js";
import { draw, groupWords, tidyWords } from "./preview.js";
import { soundPanel, soundPlayer } from "./sound.js";
import { icon } from "./icons.js";
import { voiceTimeline } from "./voice.js";
import { trimBar } from "./trim.js";
import { tracks } from "./tracks.js";

const copy = (value) => JSON.parse(JSON.stringify(value));
const boxLabels = { fill: "Screen", top: "Top", bottom: "Bottom", full: "Visible area" };

export function editorView(root, { go, render, update }) {
  const tab = () => state.tab || "layout";
  const project = state.project;
  const clips = keptClips();
  state.selected = Math.min(state.selected, clips.length - 1);
  const clip = clips[state.selected];
  const style = () => clip.style || project.style;
  const fit = () => fitStyle(style(), project.width, project.height);
  fit();

  const save = () => {
    if (clip.style) saveLater(clip.id, () => projectApi(`/clips/${clip.id}`, { style: clip.style }));
    else saveLater("style", () => projectApi("/style", { style: project.style }));
  };

  const video = h("video", { src: `/media/${project.id}#t=${clip.start}`, preload: "auto", playsInline: true });
  const resume = state.resume;
  state.resume = null;
  if (resume !== null) video.addEventListener("loadedmetadata", () => (video.currentTime = clip.start + resume), { once: true });
  // The next clip loads quietly in the background so switching clips is quick.
  const ahead = clips[state.selected + 1];
  const warm = ahead ? h("video", { src: `/media/${project.id}#t=${ahead.start}`, preload: "metadata", muted: true }) : null;
  const stage = h("div", { className: "stage" }, video);
  stage.style.setProperty("--ratio", project.width / project.height);
  const canvas = h("canvas", { width: OUT_W, height: OUT_H });
  const context = canvas.getContext("2d");

  function drag(element, onMove, done = save) {
    element.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      event.stopPropagation();
      element.setPointerCapture(event.pointerId);
      const origin = { x: event.clientX, y: event.clientY };
      const start = onMove.begin();
      element.onpointermove = (move) => onMove(start, move.clientX - origin.x, move.clientY - origin.y);
      element.onpointerup = element.onpointercancel = () => {
        element.onpointermove = null;
        done();
      };
    });
  }

  function positionBoxes() {
    for (const element of stage.querySelectorAll(".box")) {
      const box = style().boxes[element.dataset.name];
      Object.assign(element.style, { left: `${box.x * 100}%`, top: `${box.y * 100}%`, width: `${box.w * 100}%`, height: `${box.h * 100}%` });
    }
    for (const slider of root.querySelectorAll("input[data-box]")) slider.value = boxSize(slider.dataset.box);
  }

  function boxSize(name) {
    const box = style().boxes[name];
    return box.w / maxWidth(box, targetAspect(name, style()), project.width, project.height);
  }

  function scaleBox(name, width) {
    style().boxes[name] = sizeBox(style().boxes[name], width, targetAspect(name, style()), project.width, project.height);
    positionBoxes();
    save();
  }

  function sizeControls() {
    return activeBoxes(style()).map((name) => {
      const slider = h("input", { type: "range", min: 0.05, max: 1, step: 0.005, value: boxSize(name), "data-box": name });
      slider.oninput = () => {
        const box = style().boxes[name];
        scaleBox(name, Number(slider.value) * maxWidth(box, targetAspect(name, style()), project.width, project.height));
      };
      return field(`${boxLabels[name]} box size`, slider);
    });
  }

  const lanes = tracks({ clip, video, select: (id) => camera.select(id) });
  const trim = trimBar({
    clip, project, video,
    commit: async (start, end) => {
      const playhead = video.currentTime;
      await flush();
      state.resume = Math.min(end - start, Math.max(0, playhead - start));
      update(await projectApi(`/clips/${clip.id}`, { start, end }));
    },
  });

  function buildBoxes() {
    stage.querySelectorAll(".box").forEach((element) => element.remove());
    if (tab() !== "layout") return;
    activeBoxes(style()).forEach((name, index) => {
      const handle = h("i");
      const element = h("div", { className: `box ${index ? "second" : ""}`, "data-name": name }, h("b", {}, boxLabels[name]), handle);

      const move = (start, dx, dy) => {
        const bounds = stage.getBoundingClientRect();
        style().boxes[name] = {
          ...start,
          x: Math.min(1 - start.w, Math.max(0, start.x + dx / bounds.width)),
          y: Math.min(1 - start.h, Math.max(0, start.y + dy / bounds.height)),
        };
        positionBoxes();
      };
      move.begin = () => ({ ...style().boxes[name] });

      const resize = (start, dx, dy) => {
        const bounds = stage.getBoundingClientRect();
        const aspect = targetAspect(name, style());
        const byWidth = dx / bounds.width;
        const byHeight = dy / bounds.height;
        let w;
        let height;
        if (aspect) {
          const ratio = project.width / (aspect * project.height);
          const delta = Math.abs(byWidth) > Math.abs(byHeight / ratio) ? byWidth : byHeight / ratio;
          w = Math.min(maxWidth(start, aspect, project.width, project.height), Math.max(0.05, start.w + delta));
          height = Math.min(1, w * ratio);
        } else {
          w = Math.min(1, Math.max(0.05, start.w + byWidth));
          height = Math.min(1, Math.max(0.05, start.h + byHeight));
        }
        style().boxes[name] = { x: Math.min(start.x, 1 - w), y: Math.min(start.y, 1 - height), w, h: height };
        positionBoxes();
      };
      resize.begin = move.begin;

      element.addEventListener("wheel", (event) => {
        event.preventDefault();
        scaleBox(name, style().boxes[name].w * (event.deltaY < 0 ? 1.04 : 1 / 1.04));
      }, { passive: false });

      drag(element, move);
      drag(handle, resize);
      stage.append(element);
    });
    positionBoxes();
  }

  const position = (start, dx, dy) => {
    style().captions.y = Math.min(0.92, Math.max(0.08, start + dy / canvas.getBoundingClientRect().height));
  };
  position.begin = () => style().captions.y;
  drag(canvas, position);

  const scrub = h("input", { type: "range", min: 0, max: clip.end - clip.start, step: 0.05, value: 0 });
  const time = h("span", { className: "dim" }, "0:00");
  const play = h("button", {}, icon("play"), "Play");
  scrub.oninput = () => (video.currentTime = clip.start + Number(scrub.value));
  play.onclick = () => {
    if (!video.paused) return video.pause();
    if (video.currentTime >= clip.end - 0.2 || video.currentTime < clip.start) video.currentTime = clip.start;
    video.play();
  };
  video.onplay = () => play.replaceChildren(icon("pause"), "Pause");
  video.onpause = () => play.replaceChildren(icon("play"), "Play");

  const sounds = soundPlayer(clip, style);
  const camera = { selected: clip.moves?.some((m) => m.id === state.move) ? state.move : null, select: null };
  const voice = voiceTimeline(clip, video, render, camera);
  let frame;
  let skipping = false;
  const stopSkipping = () => {
    skipping = false;
    video.playbackRate = 1;
    if (!voice) video.muted = false;
  };
  const tick = () => {
    voice?.sync();
    if (!video.paused) {
      const now = video.currentTime - clip.start;
      const cut = clip.cuts.find(([from, to]) => now >= from && now < to);
      if (cut && cut[1] - cut[0] <= 3) {
        // A short cut is played through fast and muted. Jumping would make the video wait for data and look paused.
        if (!skipping) {
          skipping = true;
          video.playbackRate = 16;
        }
        video.muted = true;
      } else if (cut) {
        video.currentTime = clip.start + cut[1];
      } else {
        if (skipping) stopSkipping();
        sounds(now);
      }
    } else if (skipping) {
      stopSkipping();
    }
    if (!video.paused && video.currentTime >= clip.end) video.pause();
    stage.classList.toggle("playing", !video.paused);
    const elapsed = Math.max(0, video.currentTime - clip.start);
    if (document.activeElement !== scrub) scrub.value = elapsed;
    time.textContent = clock(elapsed);
    trim.sync(video.currentTime);
    lanes.sync(video.currentTime);
    draw(context, video, style(), clip.lines, elapsed, tab() === "layout" ? style().boxes : boxesAt(style(), clip.moves, elapsed));
    frame = requestAnimationFrame(tick);
  };

  const length = clip.end - clip.start;
  const saveMoves = () => saveLater(`moves-${clip.id}`, () => projectApi(`/clips/${clip.id}`, { moves: clip.moves }));
  const selectedMove = () => (clip.moves || []).find((m) => m.id === camera.selected);

  async function changeMoves(moves) {
    await flush();
    state.resume = Math.max(0, video.currentTime - clip.start);
    state.project = await projectApi(`/clips/${clip.id}`, { moves });
    render();
  }

  function buildGhosts() {
    stage.querySelectorAll(".ghost").forEach((element) => element.remove());
    const move = selectedMove();
    if (!move || tab() !== "camera") return;
    Object.keys(move.pos).forEach((name, index) => {
      const size = style().boxes[name];
      const element = h("div", { className: `box ghost ${index ? "second" : ""}`, "data-name": name }, h("b", {}, `Camera: ${boxLabels[name]}`));
      Object.assign(element.style, { width: `${size.w * 100}%`, height: `${size.h * 100}%` });
      const place = () => Object.assign(element.style, { left: `${move.pos[name].x * 100}%`, top: `${move.pos[name].y * 100}%` });
      const slide = (start, dx, dy) => {
        const bounds = stage.getBoundingClientRect();
        moveBox(style(), clip.moves, move, name, start.x + dx / bounds.width, start.y + dy / bounds.height);
        place();
      };
      slide.begin = () => ({ ...move.pos[name] });
      drag(element, slide, saveMoves);
      place();
      stage.append(element);
    });
  }

  function select(id) {
    const move = (clip.moves || []).find((m) => m.id === id);
    camera.selected = move ? id : null;
    state.move = camera.selected;
    if (move && tab() !== "camera") setTab("camera");
    if (move) {
      video.pause();
      // Show the picture after the move, which is the picture the person is adjusting.
      video.currentTime = clip.start + Math.min(length, move.end + 0.05);
    }
    voice?.mark(camera.selected);
    buildGhosts();
    cameraList();
  }
  camera.select = select;

  const moveList = h("div", { className: "sounds" });
  function cameraList() {
    const moves = clip.moves || [];
    moveList.replaceChildren(...moves.map((move) => {
      const row = h("div", { className: `row spread move-row ${move.id === camera.selected ? "on" : ""}` },
        h("button", { className: "quiet", onclick: () => select(move.id) }, `${move.ai ? "AI " : ""}${format(move)}`));
      const tools = h("div", { className: "row" });
      if (move.kind === "glide") {
        const seconds = h("input", { type: "number", min: MIN_GLIDE, max: 10, step: 0.1, value: (move.end - move.at).toFixed(1), title: "Seconds the pan takes" });
        seconds.onchange = () => {
          move.end = Math.round(Math.min(length, move.at + Math.max(MIN_GLIDE, Number(seconds.value) || 1)) * 100) / 100;
          changeMoves(moves);
        };
        tools.append(seconds, h("span", { className: "dim" }, "s"));
      }
      tools.append(h("button", { title: "Remove", onclick: () => changeMoves(moves.filter((m) => m.id !== move.id)) }, icon("close")));
      row.append(tools);
      return row;
    }));
  }

  async function add(kind) {
    const moves = clip.moves || [];
    const move = createMove(style(), moves, kind, Math.max(0, video.currentTime - clip.start), length);
    if (!move) return toast("There is no room for another move here. Move the playhead earlier.");
    state.move = move.id;
    state.resume = move.end + 0.05;
    await flush();
    state.project = await projectApi(`/clips/${clip.id}`, { moves: [...moves, move].sort((a, b) => a.at - b.at) });
    render();
  }

  async function askAi(targets) {
    const replacing = targets.some((c) => c.moves?.length);
    if (replacing && !confirm("The AI will replace the camera moves on these clips. Sounds you added yourself stay. Continue?")) return;
    await flush();
    update(await projectApi("/ai-edit", { clips: targets.length === clips.length && clips.length > 1 ? null : targets.map((c) => c.id) }));
  }

  function cameraSection() {
    const busy = project.job.busy;
    cameraList();
    return h("section", {},
      h("h2", {}, "Camera"),
      h("p", { className: "dim" }, "Pan glides the frame smoothly to a new spot. Snap jumps to it. Put the playhead where it should start, add one, then drag the dashed box on the video to where the camera should end up."),
      h("div", { className: "row" },
        h("button", { onclick: () => add("glide") }, "Add pan"),
        h("button", { onclick: () => add("snap") }, "Add snap"),
        clip.moves?.length ? h("button", { className: "quiet danger", onclick: () => confirm("Remove all camera moves from this clip?") && changeMoves([]) }, "Clear") : null),
      moveList,
      h("div", { className: "ai-edit" },
        h("button", { className: "primary", disabled: busy, onclick: () => askAi([clip]) }, icon("wand"), "AI edit this clip"),
        clips.length > 1 ? h("button", { disabled: busy, onclick: () => askAi(clips) }, icon("wand"), `AI edit all ${clips.length} clips`) : null),
      h("p", { className: "dim" }, "The AI follows whoever is talking: it looks at the picture and the words, cuts to each speaker as they start, and adds a couple of sounds for big moments. Change anything it does."));
  }

  function scopeControls() {
    const own = h("input", { type: "checkbox", checked: !!clip.style });
    own.onchange = async () => {
      await flush();
      clip.style = own.checked ? copy(project.style) : null;
      await projectApi(`/clips/${clip.id}`, { style: clip.style });
      render();
    };
    return h("label", { className: "check scope", title: "Give this clip its own framing, captions and sound settings" }, own, "This clip only");
  }

  function presetControls() {
    const presets = state.home.presets;
    const list = h("select", {}, h("option", { value: "" }, "Choose a preset"), Object.keys(presets).map((name) => h("option", { value: name }, name)));
    const name = h("input", { placeholder: "Preset name, e.g. jynxzi" });
    const apply = async () => {
      if (!list.value) return;
      const next = fitStyle(copy(presets[list.value]), project.width, project.height);
      if (clip.style) clip.style = next;
      else project.style = next;
      save();
      await flush();
      render();
    };
    const store = async (preset, value) => {
      if (!preset) return;
      state.home.presets = await api("presets", { name: preset, style: value });
      render();
    };
    list.onchange = apply;
    return [
      h("h2", {}, "Presets"),
      field("Apply", list),
      h("div", { className: "row" }, field("Save current as", name), h("button", { onclick: () => store(name.value.trim(), style()) }, "Save")),
      h("button", { className: "quiet danger", onclick: () => list.value && store(list.value, null) }, "Delete selected preset"),
    ];
  }

  function framingPanel() {
    const layouts = { fill: "Fill screen", split: "Two part", full: "Full screen" };
    const buttons = Object.entries(layouts).map(([key, label]) => h("button", {
      className: style().layout === key ? "on" : "",
      onclick: () => {
        style().layout = key;
        fit();
        save();
        buildBoxes();
        refreshPane();
      },
    }, label));
    const split = h("input", { type: "range", min: 0.2, max: 0.7, step: 0.01, value: style().split });
    split.oninput = () => {
      style().split = Number(split.value);
      fit();
      positionBoxes();
      save();
    };
    return [
      h("section", {},
        h("h2", {}, "Layout"),
        h("div", { className: "segmented" }, buttons),
        style().layout === "split" ? field("Height of top part", split) : "",
        h("p", { className: "dim" }, "Drag a box to move it. Scroll over it or drag its corner to resize."),
        ...sizeControls(),
        ),
      h("section", {}, ...presetControls()),
    ];
  }

  function captionPanel() {
    const captions = style().captions;
    const bind = (element, key, read = (e) => e.value) => {
      element.oninput = () => {
        captions[key] = read(element);
        save();
      };
      return element;
    };
    const font = h("select", {}, ["Arial Black", "Impact", "Segoe UI Black", "Arial", "Verdana"].map((f) => h("option", { value: f }, f)));
    font.value = captions.font;

    const lines = groupWords(tidyWords(clip.lines), captions.words).map((line) => {
      const input = h("input", { value: line.map((w) => w.text).join(" ") });
      input.onchange = async () => {
        const tokens = input.value.trim().split(/\s+/).filter(Boolean);
        const start = line[0].start;
        const from = clip.lines.findIndex((w) => w.start >= start - 0.01);
        const step = (line.at(-1).end - start) / Math.max(1, tokens.length);
        const words = tokens.map((text, i) => ({ text, start: start + i * step, end: start + (i + 1) * step }));
        clip.lines.splice(from, line.length, ...words);
        clip.words = clip.lines;
        await projectApi(`/clips/${clip.id}`, { words: clip.words });
        refreshPane();
      };
      return input;
    });

    const words = bind(h("input", { type: "number", min: 1, max: 8, value: captions.words }), "words", (e) => Math.max(1, Number(e.value) || 1));
    words.onchange = () => refreshPane();

    return [
      h("section", {},
        h("h2", {}, "Style"),
        h("label", { className: "check" }, bind(h("input", { type: "checkbox", checked: captions.enabled }), "enabled", (e) => e.checked), "Auto captions"),
        field("Font", bind(font, "font")),
        field("Size", bind(h("input", { type: "range", min: 50, max: 160, value: captions.size }), "size", (e) => Number(e.value))),
        field("Words at a time", words),
        h("div", { className: "row" },
          field("Text color", bind(h("input", { type: "color", value: captions.color }), "color")),
          field("Spoken word color", bind(h("input", { type: "color", value: captions.highlight }), "highlight"))),
        h("label", { className: "check" }, bind(h("input", { type: "checkbox", checked: captions.uppercase }), "uppercase", (e) => e.checked), "All capitals"),
        h("p", { className: "dim" }, "Drag up or down on the preview to place captions.")),
      h("section", {}, h("h2", {}, "Fix words"), h("div", { className: "lines" }, lines)),
    ];
  }

  const tabs = { layout: "Layout", captions: "Captions", camera: "Camera", sound: "Sound" };
  const contents = () => {
    if (tab() === "layout") return framingPanel();
    if (tab() === "captions") return captionPanel();
    if (tab() === "camera") return [cameraSection()];
    return soundPanel({ clip, style, save, render, time: () => Math.max(0, video.currentTime - clip.start),
      seek: (value) => (video.currentTime = clip.start + value) });
  };
  const pane = h("div", { className: "pane" }, contents());
  const tabBar = h("div", { className: "tabs", role: "tablist" });
  const refreshPane = () => pane.replaceChildren(...contents());
  const refreshTabs = () => tabBar.replaceChildren(...Object.entries(tabs).map(([key, label]) => h("button", {
    role: "tab", "aria-selected": String(tab() === key), className: tab() === key ? "on" : "",
    onclick: () => setTab(key),
  }, label)));
  function setTab(name) {
    state.tab = name;
    if (name !== "camera") camera.selected = null;
    buildBoxes();
    buildGhosts();
    refreshTabs();
    refreshPane();
  }
  refreshTabs();
  const panel = h("aside", { className: "panel" }, tabBar, pane,
    h("div", { className: "next" }, h("button", { className: "primary", onclick: () => go("publish") }, "Export and publish", icon("arrow"))));
  const strip = h("div", { className: "strip" }, clips.map((other, index) => h("button", {
    className: index === state.selected ? "on" : "",
    onclick: async () => {
      await flush();
      state.selected = index;
      render();
    },
  }, h("span", {}, `${index + 1}. ${other.title}${other.style ? " (custom)" : ""}`))));

  root.append(h("div", { className: "clipbar" }, strip, scopeControls()), h("div", { className: "editor" },
    h("div", { className: "work" }, stage, h("div", { className: "transport" }, play, scrub, time), lanes.element, voice?.element ?? "", trim.element),
    canvas,
    panel));
  buildBoxes();
  buildGhosts();
  tick();

  const keys = (event) => {
    if (event.target.closest("input, textarea, select, button, dialog")) return;
    if (event.code === "Space") play.click();
    else if (event.code === "ArrowLeft") video.currentTime = Math.max(clip.start, video.currentTime - (event.shiftKey ? 5 : 1));
    else if (event.code === "ArrowRight") video.currentTime = Math.min(clip.end, video.currentTime + (event.shiftKey ? 5 : 1));
    else if (event.key === "," || event.key === ".") {
      video.pause();
      video.currentTime = Math.min(clip.end, Math.max(clip.start, video.currentTime + (event.key === "." ? 1 : -1) / 30));
    } else if (event.key === "i" || event.key === "I") trim.setStart();
    else if (event.key === "o" || event.key === "O") trim.setEnd();
    else return;
    event.preventDefault();
  };
  document.addEventListener("keydown", keys);

  return () => {
    cancelAnimationFrame(frame);
    video.pause();
    if (warm) {
      warm.removeAttribute("src");
      warm.load();
    }
    voice?.stop();
    document.removeEventListener("keydown", keys);
  };
}
