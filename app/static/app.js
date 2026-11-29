/* Bolti Diary browser client.
 *
 * Deliberately thin: it handles the microphone, the speaker, the screen and
 * local storage. Everything that decides what to say lives on the server.
 * For each turn it sends what was heard plus the stored state to /api/turn,
 * then plays and shows what comes back.
 */
(() => {
  "use strict";

  const STATE_KEY = "bolti.state.v1";
  const LOG_KEY = "bolti.log.v1";
  const OFFSET_KEY = "bolti.dayOffset";
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const SECONDS_PER_CHAR_MIN = 0.03; // device voice faster than this skipped the line
  const REOPEN_DELAY_MS = 450;        // pause before the mic reopens, so it does not hear the app's own voice

  const $ = (id) => document.getElementById(id);
  const el = (tag, attrs = {}, text) => {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "class") node.className = v;
      else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v);
    }
    if (text !== undefined) node.textContent = text;
    return node;
  };

  const store = {
    get(key, fallback) {
      try { const v = localStorage.getItem(key); return v === null ? fallback : JSON.parse(v); }
      catch { return fallback; }
    },
    set(key, value) {
      try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* storage full or blocked */ }
    },
  };

  const S = {
    state: store.get(STATE_KEY, null),
    dayOffset: store.get(OFFSET_KEY, 0),
    log: store.get(LOG_KEY, []),
    busy: false,
    listening: false,
    speaking: false,
    voiceMode: false,     // true once she has used the mic: the mic then reopens by itself
    rec: null,
    recorder: null,
    status: { sarvam: false, saaras: false },
    audio: new Audio(),
    lastScreen: null,
  };

  // ---------------------------------------------------------------- time
  function nowISO() {
    const d = new Date(Date.now() + S.dayOffset * 86400000);
    const pad = (n) => String(Math.floor(Math.abs(n))).padStart(2, "0");
    const off = -d.getTimezoneOffset();
    const sign = off >= 0 ? "+" : "-";
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:` +
      `${pad(d.getMinutes())}:${pad(d.getSeconds())}${sign}${pad(off / 60)}:${pad(off % 60)}`;
  }

  // ---------------------------------------------------------------- server
  async function send(kind, text) {
    if (S.busy) return;
    S.busy = true;
    stopListening();
    stopSpeaking();
    setMic();
    if (text) showHeard(text);
    let data;
    try {
      const res = await fetch("/api/turn", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ input: { kind, text: text || "" }, state: S.state, now: nowISO() }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      data = await res.json();
    } catch (err) {
      notice("Could not reach the server. Your data is safe on this device. Please try again.");
      S.busy = false;
      setMic();
      return;
    }
    S.state = data.state;
    store.set(STATE_KEY, S.state);
    if (text) addLog(kind, text, data.say);
    render(data.screen, data.say, data.say_en);
    S.busy = false;
    await speakParts(data.parts || []);
    setMic();
    if (data.listen && S.voiceMode && !S.busy) {
      setTimeout(() => { if (!S.busy && !S.speaking && !S.listening) startListening(); }, REOPEN_DELAY_MS);
    }
  }

  // ---------------------------------------------------------------- voice out
  function stopSpeaking() {
    try { S.audio.pause(); } catch { /* ignore */ }
    if (window.speechSynthesis) window.speechSynthesis.cancel();
    S.speaking = false;
  }

  async function speakParts(parts) {
    S.speaking = true;
    setMic();
    for (const part of parts) {
      if (!S.speaking) break;
      const played = await playClip(part.clip_url);
      if (!played && S.speaking) await speakDevice(part.text);
    }
    S.speaking = false;
  }

  function playClip(url) {
    return new Promise((resolve) => {
      if (!url) return resolve(false);
      const audio = S.audio;
      let done = false;
      const finish = (ok) => { if (!done) { done = true; cleanup(); resolve(ok); } };
      const onEnd = () => finish(true);
      const onErr = () => finish(false);
      const onPause = () => finish(true);   // stopped by a tap on the mic
      const cleanup = () => {
        audio.removeEventListener("ended", onEnd);
        audio.removeEventListener("error", onErr);
        audio.removeEventListener("pause", onPause);
      };
      audio.addEventListener("ended", onEnd);
      audio.addEventListener("error", onErr);
      audio.addEventListener("pause", onPause);
      audio.src = url;
      audio.play().catch(() => finish(false));
    });
  }

  function hindiVoices() {
    if (!window.speechSynthesis) return [];
    const all = window.speechSynthesis.getVoices().filter((v) => /^hi(-|_|$)/i.test(v.lang));
    return all.sort((a, b) => (/google/i.test(b.name) ? 1 : 0) - (/google/i.test(a.name) ? 1 : 0));
  }

  function speakWith(voice, text) {
    return new Promise((resolve) => {
      const u = new SpeechSynthesisUtterance(text);
      u.lang = "hi-IN";
      if (voice) u.voice = voice;
      u.rate = 0.95;
      const started = performance.now();
      const limit = setTimeout(() => resolve(true), Math.max(5000, text.length * 200));
      u.onend = () => {
        clearTimeout(limit);
        const seconds = (performance.now() - started) / 1000;
        resolve(seconds >= text.length * SECONDS_PER_CHAR_MIN);
      };
      u.onerror = () => { clearTimeout(limit); resolve(false); };
      window.speechSynthesis.speak(u);
    });
  }

  async function speakDevice(text) {
    if (!window.speechSynthesis || !text) return;
    const voices = hindiVoices();
    const tries = voices.length ? voices.slice(0, 3) : [null];
    for (const v of tries) {
      if (!S.speaking) return;
      if (await speakWith(v, text)) return;   // played fully
    }
  }
  if (window.speechSynthesis) window.speechSynthesis.onvoiceschanged = () => {};

  // ---------------------------------------------------------------- voice in
  function useSaaras() {
    return S.status.saaras && ($("use-saaras").checked || !SR) && window.MediaRecorder;
  }

  function startListening() {
    if (S.listening || S.busy) return;
    if (useSaaras()) return startRecording();
    if (!SR) {
      notice("This browser has no speech recognition. Use Chrome, or type below, or tap sentences in demo mode.");
      return;
    }
    const rec = new SR();
    rec.lang = "hi-IN";
    rec.interimResults = true;
    rec.continuous = false;
    rec.maxAlternatives = 1;
    let finalText = "";
    let lastInterim = "";
    rec.onresult = (e) => {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        if (r.isFinal) finalText += r[0].transcript;
        else interim += r[0].transcript;
      }
      lastInterim = interim;
      showHeard((finalText + " " + interim).trim(), true);
    };
    rec.onerror = (e) => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        S.voiceMode = false;
        notice("Microphone permission was denied. Allow the microphone in the browser, or type below.");
      } else if (e.error === "network") {
        notice("Speech recognition needs an internet connection. You can also type below.");
      }
    };
    rec.onend = () => {
      S.listening = false;
      S.rec = null;
      setMic();
      const text = (finalText || lastInterim).trim();
      if (text) send("speech", text);
      else notice("I didn't hear anything. Tap the mic and speak.");   // silence is not sent as an answer
    };
    S.rec = rec;
    S.listening = true;
    setMic();
    try { rec.start(); } catch { S.listening = false; setMic(); }
  }

  async function startRecording() {
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch { notice("Microphone permission was denied."); return; }
    const chunks = [];
    const recorder = new MediaRecorder(stream);
    recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    recorder.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      S.listening = false;
      S.recorder = null;
      setMic();
      const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
      const form = new FormData();
      form.append("file", blob, "speech.webm");
      try {
        const res = await fetch("/api/stt", { method: "POST", body: form });
        if (!res.ok) throw new Error(String(res.status));
        const { text } = await res.json();
        send("speech", text || "");
      } catch {
        notice("Sarvam recognition failed. Switching back to Chrome's speech recognition.");
        $("use-saaras").checked = false;
      }
    };
    S.recorder = recorder;
    S.listening = true;
    setMic();
    recorder.start();
    setTimeout(() => { if (recorder.state === "recording") recorder.stop(); }, 25000);
  }

  function stopListening() {
    if (S.rec) { try { S.rec.abort(); } catch { /* ignore */ } S.rec = null; }
    if (S.recorder && S.recorder.state === "recording") S.recorder.stop();
    S.listening = false;
  }

  function onMic() {
    S.voiceMode = true;
    if (S.listening) {
      if (S.recorder) S.recorder.stop();          // Saaras: second tap sends
      else if (S.rec) S.rec.stop();
      return;
    }
    if (S.speaking) { stopSpeaking(); setMic(); }
    startListening();
  }

  function setMic() {
    const mic = $("mic");
    mic.classList.toggle("listening", S.listening);
    mic.classList.toggle("speaking", S.speaking && !S.listening);
    mic.classList.toggle("busy", S.busy);
    let hint = "Tap the mic and speak in Hindi or Hinglish";
    if (S.listening) hint = S.recorder ? "Listening… tap again when done" : "Listening… speak now";
    else if (S.speaking) hint = "Speaking… tap to stop";
    else if (S.busy) hint = "…";
    $("mic-hint").textContent = hint;
  }

  // ---------------------------------------------------------------- screens
  const LEVEL_LABEL = { red: "PHC today", yellow: "PHC within a day", green: "No danger signs now" };
  const TAG = {
    red_recheck: ["t-red", "Recheck"], missed: ["t-red", "Missed"], today_appt: ["t-appt", "PHC today"],
    yellow_recheck: ["t-yellow", "Recheck"], green_recheck: ["t-yellow", "Check again"], vaccine: ["t-vaccine", "Vaccine"],
  };

  function render(screen, say, sayEn) {
    screen = screen || { kind: "home" };
    S.lastScreen = screen;
    const card = $("card");
    card.className = "card" + (screen.level && LEVEL_LABEL[screen.level] ? " " + screen.level : "");
    const level = $("level");
    level.hidden = !(screen.level && LEVEL_LABEL[screen.level]);
    level.textContent = LEVEL_LABEL[screen.level] || "";
    $("title").textContent = screen.title || (screen.kind === "home" ? "New visit" : "");
    $("say").textContent = say || "";
    $("say-en").textContent = sayEn || "";
    const rows = $("rows");
    rows.replaceChildren(...(screen.rows || []).map((r) => el("li", {}, r)));
    $("calls").hidden = !screen.call;
    const extra = $("extra");
    extra.replaceChildren();
    if (screen.kind === "slip" && screen.slip) extra.append(slipView(screen.slip));
    if (screen.kind === "due") extra.append(dueView(screen.items || []));
    if (screen.kind === "summary" && screen.summary) extra.append(summaryView(screen.summary));
    if (screen.kind === "home" && screen.due_count) {
      $("title").append(el("span", { class: "badge" }, `${screen.due_count} due today`));
    }
    const buttons = $("buttons");
    buttons.replaceChildren(...(screen.buttons || []).map((b) => {
      const label = typeof b === "string" ? b : b.label;
      const text = typeof b === "string" ? b : b.text;
      return el("button", { type: "button", onclick: () => send("tap", text) }, label);
    }));
  }

  function slipView(slip) {
    const box = el("div", { class: "slip" });
    box.append(el("h2", {}, "Referral slip"));
    const dl = el("dl");
    for (const [k, v] of slip.rows_en || slip.rows) { dl.append(el("dt", {}, k), el("dd", {}, v)); }
    box.append(dl);
    const actions = el("div", { class: "slip-actions" });
    actions.append(el("button", { type: "button", class: "ghost", onclick: () => copy(slip.text) }, "Copy"));
    if (navigator.share) {
      actions.append(el("button", { type: "button", class: "ghost",
        onclick: () => navigator.share({ title: "Referral slip", text: slip.text }).catch(() => {}) }, "Share"));
    }
    box.append(actions);
    return box;
  }

  function dueView(items) {
    const list = el("ul", { class: "due" });
    for (const item of items) {
      const btn = el("button", { type: "button" });
      const seen = new Set();
      for (const k of item.kinds) {
        const [cls, label] = TAG[k] || ["", k];
        if (seen.has(label)) continue;
        seen.add(label);
        btn.append(el("span", { class: `tag ${cls}` }, label));
      }
      btn.append(document.createTextNode(item.line));
      const recheck = item.kinds.some((k) => k.endsWith("_recheck") || k === "missed");
      btn.addEventListener("click", () => send("tap", recheck ? `${item.name} recheck` : item.name));
      const li = el("li");
      li.append(btn);
      list.append(li);
    }
    return list;
  }

  function summaryView(s) {
    const box = el("div");
    const stats = el("div", { class: "stats" });
    stats.append(stat(s.visits, "Visits"), stat(s.referrals, "Sent to PHC"), stat(s.anm.length, "Tell the ANM"));
    box.append(stats);
    if (s.anm.length) {
      const anm = el("div", { class: "anm" });
      anm.append(el("h2", {}, "Tell the ANM (supervisor)"));
      const ul = el("ul");
      for (const a of s.anm) ul.append(el("li", {}, `${a.name}: ${a.why_en}`));
      anm.append(ul);
      box.append(anm);
    }
    const register = s.register_en || s.register;
    if (register) {
      box.append(el("h2", { class: "small-head" }, "For the register"));
      box.append(el("div", { class: "register" }, register));
    }
    const actions = el("div", { class: "slip-actions" });
    if (register) actions.append(el("button", { type: "button", class: "ghost", onclick: () => copy(register) }, "Copy register text"));
    actions.append(el("button", { type: "button", class: "ghost", onclick: () => download(s.csv) }, "Download CSV"));
    box.append(actions);
    return box;
  }

  function stat(n, label) {
    const d = el("div", { class: "stat" });
    d.append(el("b", {}, String(n)), document.createTextNode(label));
    return d;
  }

  function showHeard(text, interim) {
    const h = $("heard");
    h.hidden = !text;
    h.textContent = text;
    h.style.fontStyle = interim ? "italic" : "normal";
    $("notice").hidden = true;
  }

  function notice(text) {
    const n = $("notice");
    n.textContent = text;
    n.hidden = false;
  }

  async function copy(text) {
    try { await navigator.clipboard.writeText(text); notice("Copied."); }
    catch { notice("Could not copy. Press and hold the text to copy it."); }
  }

  function download(csv) {
    const blob = new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8" });
    const a = el("a", { href: URL.createObjectURL(blob), download: `bolti-diary-${nowISO().slice(0, 10)}.csv` });
    document.body.append(a);
    a.click();
    a.remove();
  }

  // ---------------------------------------------------------------- heard log
  function addLog(kind, heard, said) {
    S.log.push({ t: nowISO(), kind, heard, said });
    if (S.log.length > 200) S.log.shift();
    store.set(LOG_KEY, S.log);
    showLog();
  }

  function showLog() {
    $("log").textContent = S.log.slice(-30).map((l) => `${l.t.slice(11, 16)} [${l.kind}] ${l.heard}\n   → ${l.said}`).join("\n");
  }

  // ---------------------------------------------------------------- demo mode
  // Sentences in Hinglish (Latin script) so anyone can read them; the parser reads Devanagari too.
  const DEMO = [
    ["Case A: pregnant woman, high BP", [
      "Sunita Devi, saatvaan mahina, BP 140 by 90, pairon mein soojan, iron ki goli khatam",
      "Nahi, BP 150 by 90", "Haan", "Teen baje"]],
    ["Case B: child with fever", ["Chhotu ko teen din se bukhar hai, khansi bhi hai", "Haan", "Nahi", "Das baje"]],
    ["Case C: next morning (tap 'Next day' first)", ["Aaj ki list", "Nahi", "145 by 92", "Do baje",
      "Chhotu ka appointment 11 baje kar do", "Chhotu ka appointment cancel karo", "Aaj ka saar"]],
    ["Messy input", ["Sunita, Rampur, BP 130 by 80", "Sunita Devi, BP 410 by 90",
      "Mohan ka beta, Penta do ka teeka laga", "रामकली, पांचवां महीना, बीपी 120 बाय 80", "Rehne do"]],
  ];

  function buildChips() {
    const box = $("chips");
    for (const [head, items] of DEMO) {
      box.append(el("div", { class: "chip-head" }, head));
      for (const t of items) box.append(el("button", { type: "button", onclick: () => send("typed", t) }, t));
    }
  }

  function showDay() {
    const d = new Date(Date.now() + S.dayOffset * 86400000);
    $("day-label").textContent = S.dayOffset ?
      `App date: ${d.toLocaleDateString("en-IN", { day: "numeric", month: "short" })} (+${S.dayOffset} day${S.dayOffset > 1 ? "s" : ""})` :
      "App date: today";
  }

  // ---------------------------------------------------------------- start
  async function loadStatus() {
    try {
      const res = await fetch("/api/status");
      S.status = await res.json();
    } catch { /* offline: keep defaults */ }
    const parts = [];
    parts.push(S.status.sarvam ? "Sarvam: on (live voice)" : "Sarvam key not set: recorded voice clips, then the device voice");
    parts.push(SR ? "Speech recognition: Chrome (Hindi)" : "Speech recognition: not available in this browser");
    $("status").textContent = parts.join(" · ");
    $("use-saaras").disabled = !S.status.saaras;
  }

  let resetArmed = false;
  function wire() {
    $("mic").addEventListener("click", onMic);
    $("home-btn").addEventListener("click", () => send("home", ""));
    $("type-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const input = $("type-input");
      const t = input.value.trim();
      if (!t) return;
      input.value = "";
      send("typed", t);
    });
    $("next-day").addEventListener("click", () => {
      S.dayOffset += 1; store.set(OFFSET_KEY, S.dayOffset); showDay(); send("home", "");
    });
    $("today").addEventListener("click", () => {
      S.dayOffset = 0; store.set(OFFSET_KEY, 0); showDay(); send("home", "");
    });
    $("reset").addEventListener("click", (e) => {
      if (!resetArmed) {
        resetArmed = true;
        e.target.textContent = "Sure? Tap again to clear";
        setTimeout(() => { resetArmed = false; e.target.textContent = "Clear all data"; }, 4000);
        return;
      }
      resetArmed = false;
      e.target.textContent = "Clear all data";
      S.state = null; S.dayOffset = 0; S.log = [];
      store.set(OFFSET_KEY, 0); store.set(LOG_KEY, []);
      showDay(); showLog();
      send("reset", "");
    });
    $("copy-log").addEventListener("click", () => copy(JSON.stringify(S.log, null, 1)));
  }

  wire();
  buildChips();
  showDay();
  showLog();
  setMic();
  loadStatus();
  send("start", "");
})();
