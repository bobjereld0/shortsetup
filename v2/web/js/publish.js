import { state, h, field, api, projectApi, keptClips, saveLater, flush } from "./core.js";
import { icon } from "./icons.js";

const options = { privacy: "private", forKids: false, later: false, start: "", every: 24, skip: new Set(), account: "" };

const localNow = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16);

function thumbnail(clip, update) {
  if (!clip.thumb) return null;
  const change = async (body) => update(await projectApi("/thumbnail", { clip: clip.id, ...body }));
  const text = h("input", { value: clip.thumb.text, maxLength: 80 });
  text.onchange = () => change({ text: text.value });
  return h("div", { className: "thumbnail" },
    h("img", { src: `/thumb/${state.project.id}/${clip.id}?v=${clip.thumb.version}`, alt: "Thumbnail" }),
    h("div", {},
      field("Thumbnail text", text),
      h("button", { onclick: () => change({ another: true }) }, "Use another frame")));
}

function postCard(clip, index, update) {
  const save = () => saveLater(`post-${clip.id}`, () => projectApi(`/clips/${clip.id}`, { post: clip.post }));
  const edit = (element, key) => {
    element.oninput = () => {
      clip.post[key] = element.value;
      save();
    };
    return element;
  };
  const include = h("input", { type: "checkbox", checked: !options.skip.has(clip.id) });
  include.onchange = () => (include.checked ? options.skip.delete(clip.id) : options.skip.add(clip.id));

  const name = clip.file?.split(/[\\/]/).pop();

  return h("article", { className: "card publish-card" }, h("div", { className: "body" },
    h("h3", {}, `${index + 1}. ${clip.post?.title || clip.title}`),
    name ? h("div", { className: "file" },
      h("span", { className: "dim", title: clip.file }, name),
      h("button", { onclick: () => api(`library/${state.project.id}/show`, { name }) }, icon("folder"), "Show in folder"))
      : h("p", { className: "dim" }, "Not exported yet. Export all makes the video, thumbnail and post."),
    thumbnail(clip, update),
    clip.thumb_note ? h("div", { className: "danger" }, clip.thumb_note) : null,
    clip.post ? [
      field("Title", edit(h("input", { value: clip.post.title, maxLength: 100 }), "title")),
      field("Description and hashtags", edit(h("textarea", { rows: 7, value: clip.post.description }), "description")),
    ] : null,
    clip.url && (clip.post_dirty || clip.post_unknown) ? h("p", { className: "danger" },
      clip.post_dirty ? "The title or description changed after this was uploaded. YouTube still has the old text."
        : "This was uploaded before the app tracked what YouTube has. Update it to be sure it matches.") : null,
    clip.url ? h("a", { href: clip.url, target: "_blank", rel: "noreferrer" }, clip.url)
      : h("label", { className: "check" }, include, "Include when publishing")));
}

export function publishView(root, { update, go }) {
  const clips = keptClips();
  const busy = state.project.job.busy;
  const accounts = state.home.settings.accounts.filter((a) => !a.expired);
  if (!accounts.some((a) => a.id === options.account)) options.account = accounts.length === 1 ? accounts[0].id : "";
  const channel = accounts.find((a) => a.id === options.account)?.title;
  const act = async (name, body = {}) => {
    await flush();
    update(await projectApi(`/${name}`, body));
  };
  const exportAll = () => act("export");
  const queued = state.project.queue;

  const account = h("select", {}, [h("option", { value: "" }, "Choose a channel..."), ...accounts.map((a) => h("option", { value: a.id }, a.title))]);
  account.value = options.account;
  account.onchange = () => {
    options.account = account.value;
    page.replaceChildren();
    root.replaceChildren();
    publishView(root, { update, go });
  };
  const privacy = h("select", {}, ["private", "unlisted", "public"].map((v) => h("option", { value: v }, v[0].toUpperCase() + v.slice(1))));
  privacy.value = options.privacy;
  const start = h("input", { type: "datetime-local", value: options.start || localNow(), disabled: !options.later });
  const later = h("input", { type: "checkbox", checked: options.later });
  later.onchange = () => {
    options.later = later.checked;
    start.disabled = !later.checked;
    if (!options.start) start.value = localNow();
  };
  const every = h("input", { type: "number", min: 1, max: 168, value: options.every });
  const kids = h("input", { type: "checkbox", checked: options.forKids });
  privacy.onchange = () => (options.privacy = privacy.value);
  start.onchange = () => (options.start = start.value);
  every.onchange = () => (options.every = Number(every.value) || 24);
  kids.onchange = () => (options.forKids = kids.checked);

  const publish = async () => {
    const targets = clips.filter((c) => !c.url && !options.skip.has(c.id));
    if (!targets.length) return;
    const when = options.later ? new Date(start.value).getTime() || Date.now() : null;
    const schedule = {};
    if (when) targets.forEach((c, i) => (schedule[c.id] = new Date(when + i * options.every * 3600000).toISOString()));
    let summary = options.privacy;
    if (when) summary = when <= Date.now() ? "PUBLIC right now (the scheduled time has passed)" : `scheduled to go public from ${new Date(when).toLocaleString()}`;
    if (!confirm(`Upload ${targets.length} video(s) to ${channel} as ${summary}?`)) return;
    await act("publish", { clips: targets.map((c) => c.id), privacy: options.privacy, schedule, for_kids: options.forKids, account: options.account });
  };

  const ready = clips.every((c) => c.file && c.post);
  const stale = clips.filter((c) => c.url && (c.post_dirty || c.post_unknown));

  const people = h("input", { value: (state.project.people || []).join(", "), placeholder: "e.g. Jynxzi, Kai Cenat", maxLength: 200 });
  people.onchange = async () => update(await projectApi("/people", { people: people.value.split(",") }));
  const rewrite = async () => {
    if (!confirm("Write new titles and descriptions for every clip? This replaces the ones now, including anything you edited.")) return;
    await act("rewrite-posts");
  };
  const refresh = async () => {
    if (!confirm(`Change the title and description of ${stale.length} video(s) already on ${channel}?`)) return;
    await act("update-posts", { clips: stale.map((c) => c.id), account: options.account });
  };

  const page = h("div", { className: "page" });
  root.append(page);
  page.append(
    h("div", { className: "row spread" },
      h("h1", {}, "Export and publish"),
      h("div", { className: "row" },
        state.home.settings.user.owner ? h("button", { onclick: () => projectApi("/reveal", {}) }, "Open folder") : null,
        h("button", { onclick: () => go("library") }, "Manage storage"),
        h("button", { className: ready ? "" : "primary", disabled: busy, onclick: exportAll }, "Export all"))),
    h("section", { className: "people" },
      h("div", { className: "row" },
        field("Streamers and people in these videos (used in descriptions and hashtags)", people),
        h("button", { disabled: busy || !clips.some((c) => c.post), onclick: rewrite }, "Rewrite titles and descriptions")),
      h("p", { className: "dim" }, "Names are found automatically from the video. Fix them here, then rewrite.")),
    queued ? h("section", { className: "queued" },
      h("h2", {}, `${queued.clips.length} video${queued.clips.length === 1 ? "" : "s"} waiting to upload`),
      h("p", { className: "dim" }, `YouTube's daily upload limit was reached. These are saved and upload by themselves after ${new Date(queued.retry_at * 1000).toLocaleString()} while this app is open.`),
      h("div", { className: "row" },
        h("button", { disabled: busy, onclick: () => act("publish-queue") }, "Try uploading now"),
        h("button", { disabled: busy, onclick: () => act("queue-cancel") }, "Stop waiting"))) : null,
    h("div", { className: "cards publish-cards" }, clips.map((clip, index) => postCard(clip, index, update))),
    h("section", { className: "youtube" },
      h("h2", {}, "YouTube"),
      accounts.length ? [
        field("Channel", account),
        h("div", { className: "row" },
          field("Who can see it", privacy),
          field("Date and time", start),
          field("Hours between", every)),
        h("label", { className: "check" }, later, "Schedule for this time (goes public then)"),
        h("label", { className: "check" }, kids, "These videos are made for kids"),
        h("button", { className: "primary", disabled: busy || !ready || !channel, onclick: publish }, channel ? `Publish to ${channel}` : "Choose a channel first"),
        stale.length ? h("button", { disabled: busy || !channel, onclick: refresh }, `Update ${stale.length} published video${stale.length > 1 ? "s" : ""} on YouTube`) : null,
      ] : h("p", { className: "dim" }, "Connect a channel in Settings to publish from here.")));
}
