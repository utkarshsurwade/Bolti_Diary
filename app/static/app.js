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
  const CLOCK_KEY = "bolti.demoClock";
  const DEMO_HOUR = 9, DEMO_MINUTE = 30;   // demo clock: PHC open, so every case can book a slot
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
    demoClock: store.get(CLOCK_KEY, true),
    log: store.get(LOG_KEY, []),
    busy: false,
    listening: false,
    speaking: false,
    voiceMode: false,     // true while she is talking to it: the mic then reopens by itself after each reply
    unlocked: false,      // browsers block sound until the first tap or key press
    rec: null,
    recorder: null,
    status: { sarvam: false, saaras: false },
    audio: new Audio(),
    lastScreen: null,
  };

  // ---------------------------------------------------------------- time
  function nowISO() {
    const d = new Date(Date.now() + S.dayOffset * 86400000);
    if (S.demoClock) d.setHours(DEMO_HOUR, DEMO_MINUTE, 0, 0);
    const pad = (n) => String(Math.floor(Math.abs(n))).padStart(2, "0");
    const off = -d.getTimezoneOffset();
    const sign = off >= 0 ? "+" : "-";
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:` +
      `${pad(d.getMinutes())}:${pad(d.getSeconds())}${sign}${pad(off / 60)}:${pad(off % 60)}`;
  }

  // ---------------------------------------------------------------- server
  // opts.label: what to show for a tap (the button's English label, not the Hindi sent behind it).
  // opts.demo: the input came from a demo step; any other input leaves the demo script.
  async function send(kind, text, opts = {}) {
    if (S.busy) return;
    S.busy = true;
    // Only a spoken answer keeps the conversation hands-free; a tap or typing turns auto-listening off,
    // so the mic does not reopen and pick up the room while someone is clicking through demo steps.
    if (kind !== "speech") S.voiceMode = false;
    stopListening();
    stopSpeaking();
    setMic();
    if (!opts.demo) document.querySelectorAll(".steps button.next").forEach((x) => x.classList.remove("next"));
    if (text) showHeard(opts.label || text, false, opts.demo ? "demo" : kind);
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
    showPeople();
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
    if (!S.unlocked) return;   // before the first tap, show the text only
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
      showHeard((finalText + " " + interim).trim(), true, "speech");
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
  const LEVEL_LABEL = {
    red: "Urgent: go to the health centre (PHC) today",
    yellow: "See the health centre (PHC) within a day",
    green: "No danger signs now",
  };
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
    const note = $("note");
    note.textContent = screen.note || "";
    if (screen.note && screen.person_id) {
      note.append(" · ", el("a", { href: "#people-box", class: "note-link", onclick: (e) => {
        e.preventDefault();
        $("demo").open = true;
        $("people-box").open = true;
        const row = document.querySelector(`#people tr[data-id="${screen.person_id}"]`);
        (row || $("people-box")).scrollIntoView({ behavior: "smooth", block: "center" });
      } }, "see the list"));
    }
    showPeople();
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
      return el("button", { type: "button", onclick: () => send("tap", text, { label }) }, label);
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
      btn.addEventListener("click", () => send("tap", recheck ? `${item.name} recheck` : item.name, { label: item.name }));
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

  const HEARD_PREFIX = { speech: "You said: ", typed: "You typed: ", tap: "You tapped: ", demo: "Demo step: " };

  function showHeard(text, interim, kind = "speech") {
    const h = $("heard");
    h.hidden = !text;
    h.replaceChildren(el("b", {}, HEARD_PREFIX[kind] || ""), document.createTextNode(text || ""));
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
  // Each case is a numbered script: tap the steps in order. The sentence is what the ASHA
  // says (Hinglish, so anyone can read it); the grey line is its English meaning.
  const DEMO = [
    {
      title: "Case A: pregnant woman with high BP",
      story: "The health worker visits Sunita, 7 months pregnant. Her blood pressure is high and her feet are swollen, a danger sign. The app spots it, says she must see a doctor today, offers the free ambulance and books her a slot.",
      about: "Shows the read-back, correcting a number by voice, the red result with 102/108 buttons, booking and the slip.",
      steps: [
        ["Sunita Devi, saatvaan mahina, BP 140 by 90, pairon mein soojan, iron ki goli khatam",
          "Sunita Devi, 7th month, BP 140/90, swollen feet, iron tablets finished"],
        ["Nahi, BP 150 by 90", "No, the BP is 150/90 (corrects one value)"],
        ["Haan", "Yes, that's right (saves the visit; the check says PHC today)"],
        ["Haan", "Yes, we need a vehicle (answers “gaadi chahiye?”)"],
        ["Das baje", "At 10 o'clock: the first time offered (or tap a time button)"],
      ],
    },
    {
      title: "Case B: child with fever",
      story: "Two-year-old Chhotu has had fever and a cough for three days. The app asks three quick safety questions, finds no emergency, and books a doctor's visit for tomorrow morning.",
      about: "Shows the danger-sign questions, a yellow result and booking for tomorrow morning.",
      steps: [
        ["Chhotu ko teen din se bukhar hai, khansi bhi hai", "Chhotu has had fever for three days, and a cough"],
        ["Haan", "Yes, that's right"],
        ["Haan", "Yes, the child is taking milk or food"],
        ["Nahi", "No, breathing is not fast"],
        ["Nahi", "No fits, not very sleepy"],
        ["Das baje", "At 10 o'clock tomorrow (or tap a time button)"],
        ["Haan", "Yes, we need a vehicle"],
      ],
    },
    {
      title: "Case C: next morning",
      story: "Next day the app reads out the health worker's to-do list. Sunita skipped her appointment and her BP is still high, so the app flags her to the supervisor (ANM) and books again. Then Chhotu's visit is moved and cancelled by voice.",
      nextDay: true,
      about: "Run A and B first, then tap “Go to the next day”. Shows the due list, a recheck, the ANM list, moving and cancelling by voice, and the day summary.",
      steps: [
        ["Aaj ki list", "Read me today's list"],
        ["Haan", "Yes, start with Sunita Devi"],
        ["Nahi", "No, she did not go to the PHC yesterday"],
        ["145 by 92", "Her BP is 145/92"],
        ["Haan", "Yes, that's right"],
        ["Haan", "Yes, she takes her tablets daily"],
        ["Haan", "Yes, find a time today"],
        ["Das baje", "At 10 o'clock: the first time offered (or tap a time button)"],
        ["Haan", "Yes, we need a vehicle"],
        ["Chhotu ka appointment 11 baje kar do", "Move Chhotu's appointment to 11 o'clock"],
        ["Chhotu ka appointment cancel karo", "Cancel Chhotu's appointment"],
        ["Haan", "Yes, cancel it"],
        ["Aaj ka saar", "Give me today's summary"],
      ],
    },
    {
      title: "Messy input",
      story: "Real speech is messy: two women with the same name, a reading that cannot be right, a baby named only through the father (\u201cMohan's son\u201d), a new person, and changing your mind.",
      about: "Each one works on its own, from the home screen.",
      steps: [
        ["Sunita, Rampur, BP 130 by 80", "Two Sunitas live in Rampur, so the app asks which one"],
        ["Sunita Kumari", "Picks Sunita Kumari (answer to the question above)"],
        ["Sunita Devi, BP 410 by 90", "An impossible BP: the app asks for it again"],
        ["Mohan ka beta, Penta do ka teeka laga",
          "\u201cMohan's son got his Penta 2 shot\u201d (a routine baby vaccine). She did not say the baby's name: the app finds Mohan's son in her list, 10-week-old Golu, and reads back \u201cGolu, son of Mohan\u201d"],
        ["रामकली, पांचवां महीना, बीपी 120 बाय 80", "Ramkali, not in the list, 5th month, BP 120/80 (typed in Devanagari): offers to add her"],
        ["Rehne do", "Never mind: drops the visit that is not saved yet"],
      ],
    },
  ];

  function buildChips() {
    const box = $("chips");
    for (const c of DEMO) {
      const sec = el("section", { class: "case" });
      sec.append(el("h3", {}, c.title), el("p", { class: "case-story" }, c.story), el("p", { class: "case-about" }, c.about));
      if (c.nextDay) {
        sec.append(el("button", { type: "button", class: "ghost next-day-inline", onclick: () => $("next-day").click() },
          "Go to the next day →"));
      }
      const ol = el("ol", { class: "steps" });
      for (const [said, meaning] of c.steps) {
        const b = el("button", { type: "button" });
        b.addEventListener("click", () => {
          document.querySelectorAll(".steps button.last, .steps button.next").forEach((x) => x.classList.remove("last", "next"));
          b.classList.add("done", "last");
          // Point at the step to tap next, so the case is easy to follow in order.
          const nextLi = b.parentElement.nextElementSibling;
          if (nextLi) nextLi.querySelector("button").classList.add("next");
          send("typed", said, { demo: true });
          // On a phone the app card is above the steps: bring the answer into view.
          if (!window.matchMedia("(min-width: 980px)").matches) {
            $("card").scrollIntoView({ behavior: "smooth", block: "start" });
          }
        });
        b.append(el("span", { class: "step-said", lang: "hi-Latn" }, said), el("span", { class: "step-en" }, meaning));
        const li = el("li");
        li.append(b);
        ol.append(li);
      }
      sec.append(ol);
      box.append(sec);
    }
  }

  const GROUP_EN = { pregnant: "Pregnant", child: "Child under 5", other: "Adult" };
  const RELATION_EN = { pati: "husband", maa: "mother", pita: "father" };

  function showPeople() {
    const box = $("people");
    const list = (S.state && S.state.db && S.state.db.people) || [];
    box.replaceChildren();
    if (!list.length) { box.append(el("p", { class: "case-about" }, "The list appears after the app first loads.")); return; }
    const table = el("table", { class: "people" });
    const head = el("tr");
    for (const h of ["Name", "Village", "Who", "Family"]) head.append(el("th", {}, h));
    table.append(head);
    for (const p of list) {
      const tr = el("tr", { "data-id": p.id });
      if (S.lastScreen && S.lastScreen.person_id === p.id) tr.className = "found";
      let who = GROUP_EN[p.group] || p.group;
      if (p.group === "pregnant" && p.month) who += `, month ${p.month}`;
      const family = p.relative ? `${RELATION_EN[p.relation] || ""} ${p.relative}`.trim() : "";
      tr.append(el("td", {}, p.name), el("td", {}, p.village || ""), el("td", {}, who), el("td", {}, family));
      table.append(tr);
    }
    box.append(table);
  }

  function showDay() {
    const d = new Date(Date.now() + S.dayOffset * 86400000);
    const date = d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
    const time = S.demoClock ? "9:30 am (demo clock)" : "real time";
    $("day-label").textContent = `App time: ${date}${S.dayOffset ? ` (+${S.dayOffset} day${S.dayOffset > 1 ? "s" : ""})` : ""}, ${time}`;
    $("demo-clock").checked = S.demoClock;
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
      document.querySelectorAll(".steps button").forEach((x) => x.classList.remove("done", "last", "next"));
      store.set(OFFSET_KEY, 0); store.set(LOG_KEY, []);
      showDay(); showLog();
      send("reset", "");
    });
    $("copy-log").addEventListener("click", () => copy(JSON.stringify(S.log, null, 1)));
    $("demo-clock").addEventListener("change", (e) => {
      S.demoClock = e.target.checked; store.set(CLOCK_KEY, S.demoClock); showDay(); send("home", "");
    });
  }

  const unlock = () => { S.unlocked = true; };
  window.addEventListener("pointerdown", unlock, { once: true, capture: true });
  window.addEventListener("keydown", unlock, { once: true, capture: true });
  if (window.matchMedia("(min-width: 980px)").matches) $("demo").open = true;

  // The intro explains the app to first-time visitors; it can be hidden and brought back.
  const INTRO_KEY = "bolti.introHidden";
  const setIntro = (hidden) => {
    $("intro").hidden = hidden;
    $("about-btn").hidden = !hidden;
    store.set(INTRO_KEY, hidden);
  };
  setIntro(store.get(INTRO_KEY, false));
  $("hide-intro").addEventListener("click", () => setIntro(true));
  $("about-btn").addEventListener("click", () => { setIntro(false); window.scrollTo({ top: 0, behavior: "smooth" }); });

  wire();
  buildChips();
  showDay();
  showLog();
  showPeople();
  setMic();
  loadStatus();
  send("start", "");
})();
