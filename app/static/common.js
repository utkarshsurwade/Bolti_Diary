/* Shared by the diary page and the families page: storage, the app clock and server calls. */
window.Bolti = (() => {
  "use strict";

  const KEYS = {
    state: "bolti.state.v1",
    log: "bolti.log.v1",
    day: "bolti.dayOffset",
    clock: "bolti.clock",
    intro: "bolti.introHidden",
    voiceIn: "bolti.voiceIn",
    voiceOut: "bolti.voiceOut",
  };

  const store = {
    get(key, fallback) {
      try { const v = localStorage.getItem(key); return v === null ? fallback : JSON.parse(v); }
      catch { return fallback; }
    },
    set(key, value) {
      try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* storage full or blocked */ }
    },
    remove(key) {
      try { localStorage.removeItem(key); } catch { /* ignore */ }
    },
  };

  const el = (tag, attrs = {}, text) => {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "class") node.className = v;
      else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else if (v !== false && v !== null && v !== undefined) node.setAttribute(k, v === true ? "" : v);
    }
    if (text !== undefined) node.textContent = text;
    return node;
  };

  // The app clock. The health centre only gives slots during the day, so the demo can pretend it is
  // morning (or evening, to show the after-hours path) and can jump to the next day for the follow-up.
  const CLOCKS = {
    morning: { h: 9, m: 30, label: "9:30 am" },
    evening: { h: 19, m: 0, label: "7:00 pm" },
    real: null,
  };
  const MAX_DAY = 2;

  function clockMode() {
    let mode = store.get(KEYS.clock, null);
    if (mode === null && store.get("bolti.demoClock", true) === false) mode = "real";   // older setting
    return Object.prototype.hasOwnProperty.call(CLOCKS, mode) ? mode : "morning";
  }

  function dayOffset() {
    const n = Number(store.get(KEYS.day, 0)) || 0;
    return Math.min(Math.max(Math.round(n), 0), MAX_DAY);
  }

  function appDate(offset = dayOffset()) {
    const d = new Date(Date.now() + offset * 86400000);
    const c = CLOCKS[clockMode()];
    if (c) d.setHours(c.h, c.m, 0, 0);
    return d;
  }

  function toISO(d) {
    const pad = (n) => String(Math.floor(Math.abs(n))).padStart(2, "0");
    const off = -d.getTimezoneOffset();
    const sign = off >= 0 ? "+" : "-";
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:` +
      `${pad(d.getMinutes())}:${pad(d.getSeconds())}${sign}${pad(off / 60)}:${pad(off % 60)}`;
  }

  const nowISO = (offset) => toISO(appDate(offset));

  function timeLabel() {
    const d = appDate();
    const date = d.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
    const c = CLOCKS[clockMode()];
    const time = c ? c.label : d.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" }).toLowerCase();
    return `Day ${dayOffset() + 1} · ${date} · ${time}`;
  }

  async function post(url, body) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    let data = null;
    try { data = await res.json(); } catch { /* not JSON */ }
    if (!res.ok) {
      const err = new Error((data && data.error) || `HTTP ${res.status}`);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  return { KEYS, store, el, CLOCKS, MAX_DAY, clockMode, dayOffset, appDate, nowISO, timeLabel, post };
})();
