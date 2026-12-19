import { state, h, field, api } from "./core.js";
import { icon } from "./icons.js";

const PLATFORMS = { youtube: "YouTube", twitch: "Twitch", kick: "Kick" };
const ALL = "all";

// Videos whose date is not known yet are placed by their neighbours, so the list still mixes everyone newest first
// instead of showing one person after another.
function newestFirst(items) {
  const rank = new Map();
  for (const owner of items.map((i) => i.owner).filter((o, n, all) => all.indexOf(o) === n)) {
    const groups = {};
    for (const video of owner.videos) (groups[`${video.platform}${video.kind}`] ||= []).push(video);
    for (const list of Object.values(groups)) {
      let last = null;
      list.forEach((video, index) => {
        if (video.date) last = video.date;
        rank.set(video.id, video.date || (last ? last - (index + 1) : -index));
      });
    }
  }
  return items.sort((a, b) => rank.get(b.video.id) - rank.get(a.video.id));
}

function ago(seconds) {
  if (!seconds) return "";
  const when = new Date(seconds * 1000);
  const midnight = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const days = Math.round((midnight(new Date()) - midnight(when)) / 86400000);
  const date = when.toLocaleDateString(undefined, { month: "short", day: "numeric", year: when.getFullYear() === new Date().getFullYear() ? undefined : "numeric" });
  if (days <= 0) return `${date} (today)`;
  if (days === 1) return `${date} (yesterday)`;
  return `${date} (${days} days ago)`;
}

const initials = (name) => name.split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase();

function embed(video) {
  if (video.platform === "youtube") return `${video.embed}?autoplay=1&rel=0`;
  if (video.platform === "twitch") return `https://player.twitch.tv/?video=v${video.embed}&parent=${location.hostname}&autoplay=true`;
  return "";
}

export function peopleSection({ use }) {
  let data = { people: [], refreshing: false };
  let selected = ALL;
  let platform = "";
  let playing = null;
  let editing = null;
  let timer = null;
  let stopped = false;

  const root = h("section", { className: "following" });
  const chips = h("div", { className: "chips" });
  const stage = h("div", { className: "people-stage" });
  const player = h("div", { className: "people-player" });
  const rail = h("div", { className: "rail" });
  root.append(chips, stage, player, rail);

  const person = () => data.people.find((p) => p.id === selected);
  const totalNew = () => data.people.reduce((sum, p) => sum + p.new, 0);

  async function load(path, body) {
    data = await api(path, body);
    if (selected !== ALL && !person()) selected = ALL;
    paint();
    clearTimeout(timer);
    if (data.refreshing && !stopped) timer = setTimeout(() => load("creators"), 2500);
  }

  const check = (force) => load("creators", { action: "refresh", force });

  function seen(owner, video) {
    if (!video.new) return;
    video.new = false;
    owner.new = Math.max(0, owner.new - 1);
    api("creators", { action: "seen", id: owner.id, video: video.id }).catch(() => {});
    paintChips();
    paintRail();
  }

  function play(owner, video) {
    if (playing?.video.id === video.id) return close();
    playing = { owner, video };
    seen(owner, video);
    const source = embed(video);
    player.replaceChildren(h("div", { className: "stage-box" },
      source
        ? h("iframe", { src: source, allow: "autoplay; encrypted-media; picture-in-picture; fullscreen", allowfullscreen: "true", referrerpolicy: "strict-origin-when-cross-origin", title: video.title })
        : h("div", { className: "no-embed" }, video.thumb ? h("img", { src: video.thumb, alt: "" }) : null,
          h("p", {}, `${PLATFORMS[video.platform]} videos cannot be played inside the app. Open it on the site, or use it here.`))),
      h("div", { className: "now row spread" },
        h("div", {}, h("strong", {}, video.title), h("div", { className: "dim" }, `${owner.name} on ${PLATFORMS[video.platform]}`)),
        h("div", { className: "row" },
          h("a", { href: video.url, target: "_blank", rel: "noreferrer", className: "button" }, "Open on site"),
          h("button", { onclick: close }, icon("close"), "Close"),
          h("button", { className: "primary", onclick: () => choose(owner, video) }, "Use this video", icon("arrow")))));
    paintRail();
  }

  function close() {
    playing = null;
    player.replaceChildren();
    paintRail();
  }

  function choose(owner, video) {
    seen(owner, video);
    use(video.url.split("#__youtubedl_smuggle")[0]);
  }

  function card(owner, video, label) {
    const open = playing?.video.id === video.id;
    return h("button", { className: `video ${open ? "open" : ""}`, onclick: () => play(owner, video), title: video.title },
      h("div", { className: "thumb" },
        video.thumb ? h("img", { src: video.thumb, alt: "", loading: "lazy", referrerpolicy: "no-referrer" }) : null,
        video.new ? h("b", { className: "new" }, "New") : null,
        video.kind === "stream" ? h("i", { className: "kind" }, "Stream") : null),
      h("span", { className: "name" }, video.title),
      h("span", { className: "dim small" }, [label, PLATFORMS[video.platform], ago(video.date)].filter(Boolean).join(" · ")));
  }

  function paintChips() {
    chips.replaceChildren(
      h("button", { className: `chip ${selected === ALL ? "on" : ""}`, onclick: () => select(ALL) },
        h("span", { className: "avatar all" }, icon("play")), "All videos", totalNew() ? h("b", { className: "alert", title: "Videos you have not seen yet" }, "!") : null),
      ...data.people.map((p) => h("button", { className: `chip ${selected === p.id ? "on" : ""}`, onclick: () => select(p.id) },
        h("span", { className: "avatar" }, initials(p.name)), p.name, p.new ? h("b", { className: "alert", title: `${p.new} video${p.new === 1 ? "" : "s"} you have not seen yet` }, "!") : null)),
      h("button", { className: "chip add", onclick: () => edit({}) }, icon("plus"), "Add person"));
  }

  function paintRail() {
    rail.replaceChildren();
    if (editing) return;
    if (selected === ALL) {
      const items = newestFirst(data.people.flatMap((p) => p.videos.map((v) => ({ owner: p, video: v }))));
      rail.append(...(items.length
        ? items.map(({ owner, video }) => card(owner, video, owner.name))
        : [h("p", { className: "dim empty" }, data.people.length ? (data.refreshing ? "Checking their channels..." : "No videos found yet.") : "Add a streamer or creator and their videos and past streams show up here. A ! appears over their name when they post something you have not seen.")]));
      return;
    }
    const owner = person();
    if (!owner) return;
    const videos = owner.videos.filter((v) => !platform || v.platform === platform);
    rail.append(...(videos.length ? videos.map((v) => card(owner, v)) : [h("p", { className: "dim empty" }, data.refreshing ? "Checking their channels..." : "No videos found yet.")]));
  }

  function paintStage() {
    stage.replaceChildren();
    if (editing) return stage.append(form());
    const owner = person();
    if (!owner) {
      stage.append(h("div", { className: "row spread" },
        h("span", { className: "dim" }, data.refreshing ? "Checking for new videos..." : "Everything from the people you follow, newest first."),
        data.people.length ? h("div", { className: "row" },
          totalNew() ? h("button", { className: "quiet", onclick: markAll }, "Mark all as seen") : null,
          h("button", { className: "quiet", disabled: data.refreshing, onclick: () => check(true) }, "Check now")) : null));
      return;
    }
    const used = Object.keys(PLATFORMS).filter((k) => owner.links[k]);
    stage.append(h("div", { className: "row spread" },
      h("div", { className: "row" },
        h("button", { className: `pill ${platform === "" ? "on" : ""}`, onclick: () => { platform = ""; paintStage(); paintRail(); } }, "All"),
        ...used.map((k) => h("button", { className: `pill ${platform === k ? "on" : ""}`, onclick: () => { platform = k; paintStage(); paintRail(); } }, PLATFORMS[k]))),
      h("div", { className: "row" },
        h("button", { className: "quiet", disabled: data.refreshing, onclick: () => check(true) }, data.refreshing ? "Checking..." : "Check now"),
        h("button", { className: "quiet", onclick: () => edit(owner) }, "Edit"))),
      ...Object.entries(owner.errors).filter(([k]) => owner.links[k]).map(([k, message]) =>
        h("p", { className: "danger small" }, `Could not check ${PLATFORMS[k]}: ${message}`)));
  }

  async function markAll() {
    for (const owner of data.people) {
      for (const video of owner.videos) {
        if (video.new) {
          video.new = false;
          api("creators", { action: "seen", id: owner.id, video: video.id }).catch(() => {});
        }
      }
      owner.new = 0;
    }
    paint();
  }

  function form() {
    const owner = editing;
    const name = h("input", { value: owner.name || "", placeholder: "Name, e.g. Jynxzi", required: true });
    const inputs = Object.fromEntries(Object.entries(PLATFORMS).map(([key, label]) => [key,
      h("input", { value: owner.links?.[key] || "", placeholder: key === "youtube" ? "@name or channel link" : "name or channel link" })]));
    const save = h("button", { className: "primary", type: "submit" }, owner.id ? "Save" : "Add person");
    return h("form", {
      className: "person-form",
      onsubmit: async (event) => {
        event.preventDefault();
        save.disabled = true;
        try {
          const links = Object.fromEntries(Object.entries(inputs).map(([k, input]) => [k, input.value]));
          const wasNew = !owner.id;
          editing = null;
          await load("creators", { action: "save", id: owner.id, name: name.value, links });
          if (wasNew) selected = data.people.at(-1).id;
          paint();
        } catch {
          editing = owner;
        } finally {
          save.disabled = false;
        }
      },
    },
    h("strong", {}, owner.id ? `Edit ${owner.name}` : "Follow someone"),
    field("Name", name),
    h("div", { className: "row" }, ...Object.entries(PLATFORMS).map(([key, label]) => field(label, inputs[key]))),
    h("p", { className: "dim small" }, "Fill in any of the three. Their existing videos are not marked new. Only videos posted from now on are."),
    h("div", { className: "row" },
      save,
      h("button", { type: "button", onclick: () => { editing = null; paint(); } }, "Cancel"),
      owner.id ? h("button", { type: "button", className: "quiet danger", onclick: async () => {
        if (!confirm(`Stop following ${owner.name}?`)) return;
        editing = null;
        selected = ALL;
        await load("creators", { action: "remove", id: owner.id });
      } }, "Remove") : null));
  }

  function edit(owner) {
    editing = owner;
    close();
    paint();
  }

  function select(id) {
    selected = id;
    platform = "";
    editing = null;
    close();
    paint();
  }

  function paint() {
    paintChips();
    paintStage();
    paintRail();
  }

  paint();
  load("creators").then(() => check(false));
  const interval = setInterval(() => check(false), 15 * 60 * 1000);

  return {
    element: root,
    stop() {
      stopped = true;
      clearTimeout(timer);
      clearInterval(interval);
    },
  };
}
