/* Bolti Diary: the Families page.
 *
 * Shows the ASHA's list of people with what is due for each, and lets her add, change or
 * remove people. Like the diary page it keeps the data in this browser: every call sends the
 * stored state to the server and saves the state that comes back.
 */
(() => {
  "use strict";

  const { KEYS, store, el, nowISO, timeLabel, post } = window.Bolti;
  const $ = (id) => document.getElementById(id);

  let view = null;          // what the server says about the list
  let editing = null;       // id of the person being changed, or null when adding
  const filter = { q: "", show: "all" };

  // ---------------------------------------------------------------- loading
  async function load(highlight) {
    try {
      const data = await post("/api/families", { state: store.get(KEYS.state, null), now: nowISO() });
      store.set(KEYS.state, data.state);
      view = data.families;
      render();
      if (highlight) focusPerson(highlight);
    } catch {
      $("fam-list").replaceChildren(el("p", { class: "notice" }, "Could not reach the server. Please reload the page."));
    }
  }

  async function change(action, person) {
    const data = await post("/api/people", { action, person, state: store.get(KEYS.state, null), now: nowISO() });
    store.set(KEYS.state, data.state);
    view = data.families;
    return data.person;
  }

  // ---------------------------------------------------------------- list
  function matches(p) {
    if (filter.show === "attention" && !p.due.some((d) => d.urgent)) return false;
    if (filter.show === "pregnant" && p.group !== "pregnant") return false;
    if (filter.show === "child" && p.group !== "child") return false;
    if (filter.show.startsWith("village:") && p.village !== filter.show.slice(8)) return false;
    const q = filter.q.trim().toLowerCase();
    if (!q) return true;
    return [p.name, p.name_hi, p.village, p.family, p.who].join(" ").toLowerCase().includes(q);
  }

  function render() {
    if (!view) return;
    const c = view.counts;
    const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
    $("fam-counts").textContent = [
      `${plural(c.total, "person", "people")} in ${plural(view.villages.length, "village", "villages")}`,
      plural(c.pregnant, "pregnant woman", "pregnant women"),
      plural(c.child, "child under 5", "children under 5"),
      `${c.need_attention} need attention today`,
      `app time: ${timeLabel()}`,
    ].join(" · ");

    const filters = [
      ["all", `Everyone (${c.total})`],
      ["attention", `Needs attention today (${c.need_attention})`],
      ["pregnant", `Pregnant women (${c.pregnant})`],
      ["child", `Children under 5 (${c.child})`],
      ...view.villages.map((v) => [`village:${v}`, v]),
    ];
    if (!filters.some(([key]) => key === filter.show)) filter.show = "all";
    $("fam-filters").replaceChildren(...filters.map(([key, label]) =>
      el("button", { type: "button", "aria-pressed": String(filter.show === key),
        onclick: () => { filter.show = key; render(); } }, label)));
    $("fam-villages").replaceChildren(...view.villages.map((v) => el("option", { value: v })));
    renderList();
  }

  function renderList() {
    const box = $("fam-list");
    const shown = view.people.filter(matches);
    if (!shown.length) {
      box.replaceChildren(el("p", { class: "fam-empty" }, "Nobody matches. Clear the search or choose “Everyone”."));
      return;
    }
    const sections = [];
    for (const village of view.villages) {
      const people = shown.filter((p) => p.village === village);
      if (!people.length) continue;
      const sec = el("section", { class: "fam-village" });
      sec.append(el("h2", {}, `${village} (${people.length})`));
      const grid = el("div", { class: "fam-grid" });
      people.forEach((p) => grid.append(card(p)));
      sec.append(grid);
      sections.push(sec);
    }
    box.replaceChildren(...sections);
  }

  function card(p) {
    const a = el("article", { class: "fam-card", id: p.id });
    const head = el("div", { class: "fam-card-head" });
    const name = el("h3", {}, p.name);
    if (p.name_hi && p.name_hi !== p.name) name.append(el("span", { class: "fam-hi", lang: "hi" }, p.name_hi));
    head.append(name, el("span", { class: `fam-badge ${p.group}` }, p.who));
    a.append(head);

    const family = el("p", { class: "fam-family" }, p.family || "No family member given");
    if (p.added) family.append(el("span", { class: "fam-new" }, "added by the ASHA"));
    a.append(family);

    if (p.due.length) {
      const ul = el("ul", { class: "fam-due" });
      for (const d of p.due) ul.append(el("li", { class: d.urgent ? "urgent" : "" }, d.text));
      a.append(ul);
    } else {
      a.append(el("p", { class: "fam-ok" }, "Nothing due."));
    }
    if (p.last) {
      const last = el("p", { class: `fam-last ${p.last.level || ""}` }, p.last.text);
      if (p.last.result) last.append(el("span", { class: "fam-result" }, p.last.result));
      a.append(last);
    }

    const actions = el("div", { class: "fam-actions" });
    actions.append(el("a", { class: "btn primary", href: `/?visit=${encodeURIComponent(p.id)}` }, "Record a visit"));
    actions.append(el("button", { type: "button", class: "ghost", onclick: () => openForm(p) }, "Change"));
    const remove = el("button", { type: "button", class: "ghost danger" }, "Remove");
    let armed = false;
    remove.addEventListener("click", async () => {
      if (!armed) {
        armed = true;
        remove.textContent = `Sure? Remove ${p.name}`;
        setTimeout(() => { armed = false; remove.textContent = "Remove"; }, 4000);
        return;
      }
      try {
        await change("remove", { id: p.id });
        if (editing === p.id) closeForm();
        render();
        notice(`${p.name} was removed from the list. Past visits stay in the record.`);
      } catch (err) {
        notice(err.status === 422 ? err.message : "Could not reach the server. Please try again.");
      }
    });
    actions.append(remove);
    a.append(actions);
    return a;
  }

  function focusPerson(id) {
    let node = document.getElementById(id);
    if (!node && view && view.people.some((p) => p.id === id)) {   // hidden by a filter or the search
      filter.show = "all";
      filter.q = "";
      $("fam-search").value = "";
      render();
      node = document.getElementById(id);
    }
    if (!node) return;
    node.scrollIntoView({ behavior: "smooth", block: "center" });
    node.classList.add("found");
    setTimeout(() => node.classList.remove("found"), 4000);
  }

  function notice(text) {
    const n = $("fam-notice");
    n.textContent = text;
    n.hidden = !text;
  }

  // ---------------------------------------------------------------- the form
  const form = $("fam-form");

  function showGroupFields() {
    const group = form.elements.group.value;
    for (const node of form.querySelectorAll("[data-for]")) {
      node.hidden = !node.dataset.for.split(" ").includes(group);
    }
  }

  function openForm(p) {
    editing = p ? p.id : null;
    form.reset();
    $("fam-error").hidden = true;
    $("fam-form-title").textContent = p ? `Change ${p.name}` : "Add a person";
    $("fam-save").textContent = p ? "Save changes" : "Add to the list";
    if (p) {
      for (const [key, value] of Object.entries(p.form)) {
        if (form.elements[key]) form.elements[key].value = String(value === null || value === undefined ? "" : value);
      }
    } else if (filter.show.startsWith("village:")) {
      form.elements.village.value = filter.show.slice(8);
    }
    showGroupFields();
    form.hidden = false;
    form.scrollIntoView({ behavior: "smooth", block: "start" });
    form.elements.name.focus({ preventScroll: true });
  }

  function closeForm() {
    editing = null;
    form.hidden = true;
  }

  async function submit(e) {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(form).entries());
    if (editing) data.id = editing;
    if (!String(data.name || "").trim()) {      // the server checks everything; this one saves a round trip
      const box = $("fam-error");
      box.textContent = "Please enter the person's name.";
      box.hidden = false;
      form.elements.name.focus();
      return;
    }
    const save = $("fam-save");
    save.disabled = true;
    try {
      const person = await change(editing ? "update" : "add", data);
      const wasEditing = !!editing;
      closeForm();
      filter.show = "all";
      filter.q = "";
      $("fam-search").value = "";
      render();
      notice(wasEditing ? `${person.name}'s details were saved.`
        : `${person.name} was added. The diary now knows the name: say “${person.name}” to record a visit.`);
      focusPerson(person.id);
    } catch (err) {
      const box = $("fam-error");
      box.textContent = err.status === 422 ? err.message : "Could not reach the server. Please try again.";
      box.hidden = false;
    } finally {
      save.disabled = false;
    }
  }

  // ---------------------------------------------------------------- start
  function wire() {
    $("fam-search").addEventListener("input", (e) => { filter.q = e.target.value; if (view) renderList(); });
    $("fam-add").addEventListener("click", () => openForm(null));
    $("fam-cancel").addEventListener("click", closeForm);
    form.addEventListener("submit", submit);
    form.addEventListener("input", () => { $("fam-error").hidden = true; });
    form.elements.group.addEventListener("change", showGroupFields);

    const restore = $("fam-restore");
    let armed = false;
    restore.addEventListener("click", async () => {
      if (!armed) {
        armed = true;
        restore.textContent = "Sure? This clears the list and all recorded visits";
        setTimeout(() => { armed = false; restore.textContent = "Restore the 12 sample people"; }, 5000);
        return;
      }
      armed = false;
      restore.textContent = "Restore the 12 sample people";
      store.remove(KEYS.state);
      store.set(KEYS.day, 0);
      closeForm();
      await load();
      notice("The sample list is back, and the recorded visits were cleared.");
      window.scrollTo({ top: 0, behavior: "smooth" });
    });

    window.addEventListener("hashchange", () => focusPerson(location.hash.slice(1)));
    window.addEventListener("storage", (e) => { if (e.key === KEYS.state) load(); });
    window.addEventListener("pageshow", (e) => { if (e.persisted) load(); });
  }

  wire();
  load(location.hash.slice(1));
})();
