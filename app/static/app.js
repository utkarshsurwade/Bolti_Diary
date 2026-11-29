/* Bolti Diary: the diary page.
 *
 * Deliberately thin: it handles the microphone, the speaker, the screen and local storage.
 * Everything that decides what to say lives on the server. For each turn it sends what was
 * heard plus the stored state to /api/turn, then plays and shows what comes back.
 */
(() => {
  "use strict";

  const { KEYS, store, el, clockMode, dayOffset, nowISO, timeLabel, post } = window.Bolti;
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const CAN_RECORD = !!(window.MediaRecorder && navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  const DESKTOP = window.matchMedia("(min-width: 980px)");

  const SECONDS_PER_CHAR_MIN = 0.03;  // a device voice faster than this skipped the line
  const REOPEN_DELAY_MS = 450;        // pause before the mic reopens, so it does not hear the app's own voice
  const SILENCE_MS = 1400;            // Sarvam listening stops this long after she stops talking
  const NO_SPEECH_MS = 7000;          // ... or when nothing is said at all
  const MAX_RECORD_MS = 28000;        // Sarvam takes up to 30 seconds per request

  const $ = (id) => document.getElementById(id);
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const PACE = Number(window.BOLTI_DEMO_PACE) || 1;   // automated checks play the demo faster

  const S = {
    state: store.get(KEYS.state, null),
    log: store.get(KEYS.log, []),
    voiceIn: store.get(KEYS.voiceIn, null),        // "sarvam" | "chrome" | null = the best one available
    voiceOut: store.get(KEYS.voiceOut, "sarvam"),  // "sarvam" | "device"
    status: { sarvam: false, saaras: false, recorded_clips: 0 },
    busy: false,
    listening: false,
    recognising: false,   // Sarvam is turning the recording into text
    speaking: false,
    speakGen: 0,          // bumped whenever speech is stopped, so an old reply cannot keep talking
    voiceMode: false,     // true while she is talking to it: the mic then reopens by itself after each reply
    unlocked: false,      // browsers block sound until the first tap or key press
    rec: null,            // Chrome recognition in progress
    recorder: null,       // Sarvam recording in progress
    audio: new Audio(),
    lastScreen: null,
  };
  let DEMO = { story: [], cases: [] };

  // The demo playing by itself. Any tap, typing or speech from the person stops it.
  const Auto = {
    on: false,
    token: 0,
    stop() {
      if (!this.on) return;
      this.on = false;
      this.token += 1;
      $("play-bar").hidden = true;
      document.body.classList.remove("playing");
      showPlayButtons();
    },
  };

  // ---------------------------------------------------------------- server
  // opts.label / opts.meaning: what to show under the card for this input.
  // opts.demo: it came from a demo step.  opts.auto: the demo is playing by itself.
  // opts.fresh: start from the home screen.  opts.silent: show the reply without speaking it.
  async function send(kind, text, opts = {}) {
    if (S.busy) return false;
    if (!opts.auto) Auto.stop();
    S.busy = true;
    // Only a spoken answer keeps the conversation hands-free. A tap or typing turns auto-listening
    // off, so the mic does not reopen and pick up the room while someone clicks through a demo.
    if (kind !== "speech") S.voiceMode = false;
    stopListening();
    stopSpeaking();
    setMic();
    if (!opts.demo) clearNextMarker();
    const shown = opts.label || (kind === "person" ? "" : text);
    if (shown) showHeard(shown, false, opts.demo ? "demo" : kind, opts.meaning);
    let data;
    try {
      data = await post("/api/turn", {
        input: { kind, text: text || "", fresh: !!opts.fresh },
        state: S.state,
        now: nowISO(),
      });
    } catch (err) {
      notice("Could not reach the server. Your data is safe on this device. Please try again.");
      S.busy = false;
      setMic();
      return false;
    }
    S.state = data.state;
    store.set(KEYS.state, S.state);
    if (text && (kind === "speech" || kind === "typed" || kind === "tap")) addLog(kind, text, data.say);
    render(data.screen, data.say, data.say_en, data.state.step);
    S.busy = false;
    if (!opts.silent) await speakParts(data.parts || []);
    setMic();
    if (data.listen && S.voiceMode && !S.busy) {
      setTimeout(() => {
        if (S.voiceMode && !S.busy && !S.speaking && !S.listening && !S.recognising) startListening();
      }, REOPEN_DELAY_MS);
    }
    return true;
  }

  // ---------------------------------------------------------------- voice out
  function stopSpeaking() {
    S.speakGen += 1;
    try { S.audio.pause(); } catch { /* ignore */ }
    if (window.speechSynthesis) window.speechSynthesis.cancel();
    S.speaking = false;
  }

  async function speakParts(parts) {
    if (!S.unlocked || !parts.length) return;   // before the first tap, show the text only
    const gen = ++S.speakGen;
    S.speaking = true;
    setMic();
    const clips = S.voiceOut === "sarvam";
    // Fetch the later clips while the first one plays, so there is no gap between sentences.
    if (clips) for (const p of parts.slice(1)) if (p.clip_url) fetch(p.clip_url).catch(() => {});
    for (const part of parts) {
      if (gen !== S.speakGen) return;
      const played = clips ? await playClip(part.clip_url) : false;
      if (gen !== S.speakGen) return;
      if (!played) await speakDevice(part.text, gen);
    }
    if (gen === S.speakGen) {
      S.speaking = false;
      setMic();
    }
  }

  function playClip(url) {
    return new Promise((resolve) => {
      if (!url) return resolve(false);
      const audio = S.audio;
      let done = false;
      const finish = (ok) => { if (!done) { done = true; cleanup(); resolve(ok); } };
      const onEnd = () => finish(true);
      const onErr = () => finish(false);
      const onPause = () => finish(true);   // stopped by a tap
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

  async function speakDevice(text, gen) {
    if (!window.speechSynthesis || !text) return;
    const voices = hindiVoices();
    const tries = voices.length ? voices.slice(0, 3) : [null];
    for (const v of tries) {
      if (gen !== S.speakGen) return;
      if (await speakWith(v, text)) return;   // played fully
    }
  }
  if (window.speechSynthesis) window.speechSynthesis.onvoiceschanged = () => {};

  // ---------------------------------------------------------------- voice in
  const sarvamInOk = () => !!S.status.saaras && CAN_RECORD;

  function voiceInEngine() {
    if (S.voiceIn === "sarvam" && sarvamInOk()) return "sarvam";
    if (S.voiceIn === "chrome" && SR) return "chrome";
    if (sarvamInOk()) return "sarvam";      // the better recogniser, whenever the server has a key
    return SR ? "chrome" : "none";
  }

  function startListening() {
    if (S.listening || S.busy || S.recognising) return;
    const engine = voiceInEngine();
    if (engine === "sarvam") return startRecording();
    if (engine === "chrome") return startChrome();
    S.voiceMode = false;
    notice("This browser cannot listen. Open the app in Chrome, or type below, or use the demo steps.");
  }

  function startChrome() {
    const rec = new SR();
    const R = { rec, cancelled: false };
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
        R.cancelled = true;
        notice("Microphone permission was denied. Allow the microphone in the browser, or type below.");
      } else if (e.error === "network") {
        R.cancelled = true;
        notice("Speech recognition needs an internet connection. You can also type below.");
      }
    };
    rec.onend = () => {
      if (S.rec === R) { S.rec = null; S.listening = false; setMic(); }
      if (R.cancelled) return;
      const text = (finalText || lastInterim).trim();
      if (text) send("speech", text);
      else notice("I didn't hear anything. Tap the mic and speak.");   // silence is not sent as an answer
    };
    S.rec = R;
    S.listening = true;
    setMic();
    try { rec.start(); } catch { S.rec = null; S.listening = false; setMic(); }
  }

  // Sarvam Saaras: record, stop by itself when she pauses, send the clip to the server.
  async function startRecording() {
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
    } catch {
      S.voiceMode = false;
      notice("Microphone permission was denied. Allow the microphone in the browser, or type below.");
      return;
    }
    if (S.busy || S.listening) { stream.getTracks().forEach((t) => t.stop()); return; }

    const mime = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"]
      .find((m) => MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(m)) || "";
    const recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    const chunks = [];
    recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };

    const R = {
      cancelled: false,
      spoke: false,
      finish() { R.spoke = true; stop(); },          // second tap on the mic: send what was said
      cancel() { R.cancelled = true; stop(); },      // something else happened: throw it away
    };
    const stop = () => { if (recorder.state === "recording") recorder.stop(); };

    // Listen to the level, to know when she has started and stopped talking.
    let ctx = null;
    let timer = null;
    const AC = window.AudioContext || window.webkitAudioContext;
    try {
      if (AC) {
        ctx = new AC();
        if (ctx.state === "suspended") await ctx.resume();
      }
    } catch { ctx = null; }
    if (ctx && ctx.state === "running") {
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      ctx.createMediaStreamSource(stream).connect(analyser);
      const buf = new Uint8Array(analyser.fftSize);
      const started = performance.now();
      let lastLoud = started;
      let noise = 0.012;
      let loudFrames = 0;
      timer = setInterval(() => {
        analyser.getByteTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i++) { const x = (buf[i] - 128) / 128; sum += x * x; }
        const rms = Math.sqrt(sum / buf.length);
        const now = performance.now();
        if (rms > Math.max(0.025, noise * 3)) {
          loudFrames += 1;
          if (loudFrames >= 2) { R.spoke = true; lastLoud = now; }
        } else {
          loudFrames = 0;
          if (!R.spoke) noise = noise * 0.9 + rms * 0.1;   // learn the room's background level
        }
        setLevel(Math.min(1, rms * 9));
        const done = R.spoke ? now - lastLoud > SILENCE_MS : now - started > NO_SPEECH_MS;
        if (done || now - started > MAX_RECORD_MS) stop();
      }, 80);
    } else {
      R.spoke = true;   // no level meter here: she taps the mic again when done
      timer = setTimeout(stop, MAX_RECORD_MS);
    }

    recorder.onstop = async () => {
      clearInterval(timer);
      clearTimeout(timer);
      setLevel(0);
      stream.getTracks().forEach((t) => t.stop());
      if (ctx) ctx.close().catch(() => {});
      if (S.recorder === R) { S.recorder = null; S.listening = false; }
      setMic();
      if (R.cancelled) return;
      if (!R.spoke) { notice("I didn't hear anything. Tap the mic and speak."); return; }
      const type = (recorder.mimeType || mime || "audio/webm").split(";")[0];
      const ext = { "audio/webm": "webm", "audio/mp4": "m4a", "audio/ogg": "ogg" }[type] || "webm";
      const form = new FormData();
      form.append("file", new Blob(chunks, { type }), `speech.${ext}`);
      S.recognising = true;
      setMic();
      let text = null;
      try {
        const res = await fetch("/api/stt", { method: "POST", body: form });
        if (!res.ok) throw new Error(String(res.status));
        text = ((await res.json()).text || "").trim();
      } catch { text = null; }
      S.recognising = false;
      setMic();
      if (text) return send("speech", text);
      if (text === "") return notice("I didn't catch that. Tap the mic and say it again.");
      S.voiceMode = false;
      if (SR) {
        setVoiceIn("chrome");
        notice("Sarvam could not recognise that just now, so listening switched to Chrome. Tap the mic and say it again.");
      } else {
        notice("Sarvam could not recognise that just now. Tap the mic to try again, or type below.");
      }
    };

    S.recorder = R;
    S.listening = true;
    setMic();
    recorder.start();
  }

  function stopListening() {
    if (S.rec) {
      S.rec.cancelled = true;
      try { S.rec.rec.abort(); } catch { /* ignore */ }
      S.rec = null;
    }
    if (S.recorder) {
      const r = S.recorder;
      S.recorder = null;
      r.cancel();
    }
    S.listening = false;
  }

  function onMic() {
    S.unlocked = true;
    Auto.stop();
    if (S.listening) {             // second tap: she is done, send it now
      if (S.recorder) S.recorder.finish();
      else if (S.rec) { try { S.rec.rec.stop(); } catch { /* ignore */ } }
      return;
    }
    if (S.recognising || S.busy) return;
    S.voiceMode = true;
    if (S.speaking) { stopSpeaking(); setMic(); }
    startListening();
  }

  function setLevel(v) {
    $("mic").style.setProperty("--level", String(v));
  }

  function setMic() {
    const mic = $("mic");
    const sarvam = !!S.recorder;
    mic.classList.toggle("listening", S.listening);
    mic.classList.toggle("meter", S.listening && sarvam);
    mic.classList.toggle("speaking", S.speaking && !S.listening);
    mic.classList.toggle("busy", S.busy || S.recognising);
    let hint = "Tap the mic and speak in Hindi or Hinglish";
    if (S.listening) hint = sarvam ? "Listening with Sarvam… it stops when you pause" : "Listening with Chrome… speak now";
    else if (S.recognising) hint = "Understanding…";
    else if (S.speaking) hint = Auto.on ? "Speaking…" : "Speaking… tap the mic to interrupt and talk";
    else if (S.busy) hint = "…";
    else if (voiceInEngine() === "none") hint = "This browser cannot listen: type below or use the demo";
    $("mic-hint").textContent = hint;
  }

  // ---------------------------------------------------------------- voice settings
  function setVoiceIn(value) {
    S.voiceIn = value;
    store.set(KEYS.voiceIn, value);
    showVoice();
    setMic();
  }

  function setVoiceOut(value) {
    S.voiceOut = value;
    store.set(KEYS.voiceOut, value);
    stopSpeaking();
    showVoice();
    setMic();
  }

  function showVoice() {
    const engine = voiceInEngine();
    for (const r of document.querySelectorAll('input[name="voice-in"]')) {
      r.checked = r.value === engine;
      r.disabled = r.value === "sarvam" ? !sarvamInOk() : !SR;
    }
    for (const r of document.querySelectorAll('input[name="voice-out"]')) r.checked = r.value === S.voiceOut;
    $("saaras-note").textContent = sarvamInOk()
      ? "Best with Hindi names and numbers. Works in any browser. Stops listening when you pause."
      : (S.status.saaras ? "This browser cannot record audio." : "Sarvam key not set on this server.");
    $("chrome-note").textContent = SR
      ? "Free, no key. Needs Chrome and an internet connection."
      : "Not available in this browser (it needs Chrome).";
    $("bulbul-note").textContent = S.status.sarvam
      ? "Natural Hindi voice (Ritu) for every line."
      : `Natural Hindi voice (Ritu). ${S.status.recorded_clips || 0} recorded lines play with no key; any other line uses this device's voice.`;
    const inName = { sarvam: "Sarvam Saaras", chrome: "Chrome", none: "typing only" }[engine];
    const outName = S.voiceOut === "sarvam" ? "Sarvam Bulbul" : "this device's voice";
    $("voice-summary").textContent = `Listens with ${inName} · speaks with ${outName}`;
    $("sarvam-status").textContent = S.status.sarvam
      ? "Sarvam key is set on this server: live Sarvam voice and Sarvam listening are on."
      : "Sarvam key not set on this server. Everything still works, with the recorded Sarvam voice, Chrome's listening " +
        "and the device voice. Set SARVAM_API on the server to switch on live Sarvam voice and Sarvam listening.";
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

  function render(screen, say, sayEn, step) {
    screen = screen || { kind: "home" };
    S.lastScreen = screen;
    const level = LEVEL_LABEL[screen.level] ? screen.level : "";
    $("card").className = "card" + (level ? " " + level : "");
    $("level").hidden = !level;
    $("level").textContent = LEVEL_LABEL[level] || "";
    const title = $("title");
    title.textContent = screen.title || (screen.kind === "home" ? "New visit" : "");
    if (screen.kind === "home" && screen.due_count) {
      title.append(el("span", { class: "badge" }, `${screen.due_count} due today`));
    }
    const note = $("note");
    note.textContent = screen.note || "";
    if (screen.note && screen.person_id) {
      note.append(" · ", el("a", { href: `/families#${screen.person_id}`, class: "note-link" }, "see in the families list"));
    }
    $("say").textContent = say || "";
    $("say-en").textContent = sayEn || "";
    $("rows").replaceChildren(...(screen.rows || []).map((r) => el("li", {}, r)));
    $("calls").hidden = !screen.call;
    const extra = $("extra");
    extra.replaceChildren();
    if (screen.kind === "slip" && screen.slip) extra.append(slipView(screen.slip));
    if (screen.kind === "due") extra.append(dueView(screen.items || []));
    if (screen.kind === "summary" && screen.summary) extra.append(summaryView(screen.summary));
    const buttons = (screen.buttons || []).map((b) => {
      const label = typeof b === "string" ? b : b.label;
      const text = typeof b === "string" ? b : b.text;
      return el("button", { type: "button", onclick: () => send("tap", text, { label }) }, label);
    });
    if (step === "home" && screen.kind !== "home") {
      // The flow is finished: offer the way on, so nobody has to hunt for it.
      buttons.push(el("button", { type: "button", class: "quiet", onclick: () => send("home", "", { silent: true }) },
        "Start a new visit"));
    }
    $("buttons").replaceChildren(...buttons);
    $("examples").hidden = screen.kind !== "home";
    $("app-col").scrollTop = 0;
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
      btn.addEventListener("click", () => send("person", item.person_id, { label: item.name }));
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

  const HEARD_PREFIX = {
    speech: "You said: ", typed: "You typed: ", tap: "You tapped: ", person: "You opened: ", demo: "Demo step: ",
  };

  function showHeard(text, interim, kind = "speech", meaning = "") {
    const h = $("heard");
    h.hidden = !text;
    h.replaceChildren(el("b", {}, HEARD_PREFIX[kind] || ""), document.createTextNode(text || ""));
    if (meaning) h.append(el("span", { class: "heard-meaning" }, meaning));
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
    store.set(KEYS.log, S.log);
    showLog();
  }

  function showLog() {
    $("log").textContent = S.log.length
      ? S.log.slice(-30).map((l) => `${l.t.slice(11, 16)} [${l.kind}] ${l.heard}\n   → ${l.said}`).join("\n")
      : "Nothing yet.";
  }

  // ---------------------------------------------------------------- the app clock
  function segButton(title, sub, attrs, onclick) {
    const b = el("button", { type: "button", ...attrs, onclick });
    b.append(el("span", { class: "seg-title" }, title), el("span", { class: "seg-sub" }, sub));
    return b;
  }

  function buildTime() {
    [["Day 1", "the first visits"], ["Day 2", "the next morning"], ["Day 3", "the day after"]]
      .forEach(([name, sub], i) => $("day-seg").append(segButton(name, sub, { "data-day": i }, () => setDay(i))));
    [["morning", "Morning, 9:30", "health centre open"], ["evening", "Evening, 7:00", "health centre closed"],
      ["real", "My real clock", "the actual time now"]]
      .forEach(([mode, name, sub]) => $("clock-seg").append(segButton(name, sub, { "data-clock": mode }, () => setClock(mode))));
  }

  function showTime(flash) {
    const label = $("time-now");
    label.textContent = timeLabel();
    for (const b of $("day-seg").children) b.setAttribute("aria-pressed", String(Number(b.dataset.day) === dayOffset()));
    for (const b of $("clock-seg").children) b.setAttribute("aria-pressed", String(b.dataset.clock === clockMode()));
    if (flash) {
      label.classList.remove("flash");
      void label.offsetWidth;        // restart the animation
      label.classList.add("flash");
    }
  }

  // Changing the day or the clock goes back to the home screen: the visit in progress belonged to the old time.
  function setDay(day, opts = {}) {
    store.set(KEYS.day, day);
    showTime(true);
    return send("home", "", { silent: true, auto: opts.auto });
  }

  function setClock(mode, opts = {}) {
    store.set(KEYS.clock, mode);
    showTime(true);
    return send("home", "", { silent: true, auto: opts.auto });
  }

  // ---------------------------------------------------------------- demo cases
  const caseBox = (ci) => $(`case-${DEMO.cases[ci].id}`);
  const stepButton = (ci, si) => caseBox(ci).querySelectorAll(".steps button")[si];

  function buildCases() {
    const box = $("cases");
    let messyHeadShown = false;
    DEMO.cases.forEach((c, ci) => {
      if (c.group === "messy" && !messyHeadShown) {
        messyHeadShown = true;
        box.append(el("h3", { class: "group-head" }, "When speech is messy"),
          el("p", { class: "case-about" }, "Short cases. Each one starts from the home screen, so try them in any order."));
      }
      const d = el("details", { class: "case", id: `case-${c.id}` });
      d.open = ci === 0;
      const sum = el("summary");
      sum.append(el("span", { class: "case-title" }, c.title),
        el("span", { class: "case-count" }, `${c.steps.length} steps`));
      d.append(sum, el("p", { class: "case-story" }, c.story));
      if (c.shows) d.append(el("p", { class: "case-about" }, `Shows: ${c.shows}.`));
      d.append(el("button", { type: "button", class: "ghost play-case", onclick: () => playCases([ci]) }, "▶ Play this case"));
      const ol = el("ol", { class: "steps" });
      c.steps.forEach((s, si) => {
        const b = el("button", { type: "button", onclick: () => {
          runStep(ci, si);
          // On a phone the app card is above the steps: bring the answer into view.
          if (!DESKTOP.matches) $("card").scrollIntoView({ behavior: "smooth", block: "start" });
        } });
        b.append(el("span", { class: "step-said" }, s.say), el("span", { class: "step-en" }, s.means));
        const li = el("li");
        li.append(b);
        ol.append(li);
      });
      d.append(ol);
      box.append(d);
    });
  }

  function clearNextMarker() {
    document.querySelectorAll(".steps button.next").forEach((x) => x.classList.remove("next"));
  }

  function clearMarks() {
    document.querySelectorAll(".steps button").forEach((x) => x.classList.remove("done", "last", "next"));
  }

  function markStep(ci, si) {
    document.querySelectorAll(".steps button.last, .steps button.next").forEach((x) => x.classList.remove("last", "next"));
    const b = stepButton(ci, si);
    b.classList.add("done", "last");
    const next = stepButton(ci, si + 1);
    if (next) next.classList.add("next");   // point at the step to tap next
    if (Auto.on && DESKTOP.matches) b.scrollIntoView({ behavior: "smooth", block: "center" });   // clear of the play bar
  }

  // Case C continues from A and B: Sunita has a recheck due and Chhotu an appointment on that day.
  function storyReady(day) {
    const db = S.state && S.state.db;
    if (!db) return false;
    const date = nowISO(day).slice(0, 10);
    const recheck = db.rechecks.some((r) => r.person_id === "p01" && r.status === "open" && r.due <= date);
    const visit = db.appointments.some((a) => a.person_id === "p09" && a.status === "booked" && a.time.slice(0, 10) === date);
    return recheck && visit;
  }

  async function forgetPerson(name) {
    const p = S.state && S.state.db && S.state.db.people.find((x) => x.name === name);
    if (!p) return;
    try {
      const data = await post("/api/people", { action: "remove", person: { id: p.id }, state: S.state, now: nowISO() });
      S.state = data.state;
      store.set(KEYS.state, S.state);
    } catch { /* the case still runs; the first reply will just differ */ }
  }

  async function prepareCase(c, opts) {
    if (c.needs_story) {
      if (!storyReady(c.day)) {
        notice("Case C continues the story from Cases A and B. Press “Play the full story”, " +
          "or press “Start over” and run Case A and Case B first.");
        return false;
      }
      if (dayOffset() !== c.day) await setDay(c.day, { auto: opts.auto });   // jump to the next morning
    }
    if (c.forget) await forgetPerson(c.forget);   // so "not in the list" is true every time
    return true;
  }

  async function runStep(ci, si, opts = {}) {
    const c = DEMO.cases[ci];
    if (!opts.auto) Auto.stop();
    if (si === 0 && !(await prepareCase(c, opts))) return false;
    markStep(ci, si);
    const s = c.steps[si];
    return send("typed", s.say, { demo: true, fresh: si === 0, auto: !!opts.auto, label: s.say, meaning: s.means });
  }

  function showPlayButtons() {
    $("play-all").disabled = Auto.on;
    document.querySelectorAll(".play-case").forEach((b) => { b.disabled = Auto.on; });
  }

  async function resetAll(opts = {}) {
    S.state = null;
    store.remove(KEYS.state);
    store.set(KEYS.day, 0);
    if (opts.clock) store.set(KEYS.clock, opts.clock);
    clearMarks();
    showTime();
    return send("reset", "", { silent: true, auto: opts.auto });
  }

  // Play cases by themselves: each step is "said", the app answers aloud, then the next step.
  async function playCases(indexes, opts = {}) {
    Auto.stop();
    stopSpeaking();
    stopListening();
    S.unlocked = true;
    S.voiceMode = false;
    while (S.busy) await sleep(50);
    const token = ++Auto.token;
    Auto.on = true;
    document.body.classList.add("playing");
    $("play-bar").hidden = false;
    showPlayButtons();
    const alive = () => Auto.on && token === Auto.token;
    const status = (t, said = "") => { $("play-status").textContent = t; $("play-said").textContent = said; };

    if (opts.reset) {
      status("Starting from a clean slate…");
      await resetAll({ auto: true, clock: "morning" });
    }
    if (!DESKTOP.matches) $("card").scrollIntoView({ behavior: "smooth", block: "start" });
    for (const ci of indexes) {
      const c = DEMO.cases[ci];
      caseBox(ci).open = true;
      for (let si = 0; si < c.steps.length; si++) {
        if (!alive()) return;
        status(`Playing ${c.short} · step ${si + 1} of ${c.steps.length}`, `“${c.steps[si].say}”`);
        const began = performance.now();
        const ok = await runStep(ci, si, { auto: true });
        if (!alive()) return;
        if (!ok) { Auto.stop(); return; }
        // With sound the reply has just been spoken. Without it, leave time to read the reply.
        const reading = Math.min(7000, 1500 + 35 * ($("say-en").textContent || "").length);
        await sleep(Math.max(700, reading - (performance.now() - began)) / PACE);
      }
      if (!alive()) return;
      await sleep(600 / PACE);
    }
    if (alive()) {
      Auto.stop();
      notice("That was the demo. Tap any step to try it yourself, or tap the microphone and speak.");
    }
  }

  // ---------------------------------------------------------------- examples on the home screen
  const EXAMPLES = [
    ["Sunita Devi, BP 150 by 90, pairon mein soojan", "a pregnant woman with high BP and swollen feet"],
    ["Chhotu ko teen din se bukhar hai", "a child with fever for three days"],
    ["Aaj ki list", "today's to-do list"],
  ];

  function buildExamples() {
    for (const [said, meaning] of EXAMPLES) {
      const b = el("button", { type: "button", onclick: () => send("typed", said, { fresh: true, label: said, meaning }) });
      b.append(el("span", { class: "step-said" }, said), el("span", { class: "step-en" }, meaning));
      $("example-chips").append(b);
    }
  }

  // ---------------------------------------------------------------- intro
  function setIntro(hidden) {
    $("intro").hidden = hidden;
    $("about-btn").setAttribute("aria-expanded", String(!hidden));
    store.set(KEYS.intro, hidden);
  }

  // ---------------------------------------------------------------- start
  async function loadStatus() {
    try {
      const res = await fetch("/api/status");
      if (res.ok) S.status = await res.json();
    } catch { /* offline: keep defaults */ }
    showVoice();
    setMic();
  }

  async function loadDemo() {
    try {
      const res = await fetch("/static/demo.json");
      if (res.ok) DEMO = await res.json();
    } catch { /* no demo panel content */ }
    buildCases();
  }

  let resetArmed = false;
  function wire() {
    $("mic").addEventListener("click", onMic);
    $("nav-diary").addEventListener("click", (e) => { e.preventDefault(); send("home", "", { silent: true }); });
    $("type-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const input = $("type-input");
      const t = input.value.trim();
      if (!t) return;
      input.value = "";
      send("typed", t);
    });
    $("play-all").addEventListener("click", () => {
      const ids = DEMO.cases.map((c) => c.id);
      playCases(DEMO.story.map((id) => ids.indexOf(id)).filter((i) => i >= 0), { reset: true });
    });
    $("stop-play").addEventListener("click", () => { Auto.stop(); stopSpeaking(); setMic(); });
    $("reset").addEventListener("click", (e) => {
      const btn = e.currentTarget;
      if (!resetArmed) {
        resetArmed = true;
        btn.textContent = "Sure? Tap again to clear everything";
        setTimeout(() => { resetArmed = false; btn.textContent = "Start over"; }, 4000);
        return;
      }
      resetArmed = false;
      btn.textContent = "Start over";
      resetAll();
    });
    $("copy-log").addEventListener("click", () => copy(JSON.stringify(S.log, null, 1)));
    for (const r of document.querySelectorAll('input[name="voice-in"]')) {
      r.addEventListener("change", () => { if (r.checked) setVoiceIn(r.value); });
    }
    for (const r of document.querySelectorAll('input[name="voice-out"]')) {
      r.addEventListener("change", () => { if (r.checked) setVoiceOut(r.value); });
    }
    $("hide-intro").addEventListener("click", () => setIntro(true));
    $("about-btn").addEventListener("click", () => {
      const show = $("intro").hidden;
      setIntro(!show);
      if (show) window.scrollTo({ top: 0, behavior: "smooth" });
    });

    const unlock = () => { S.unlocked = true; };
    window.addEventListener("pointerdown", unlock, { once: true, capture: true });
    window.addEventListener("keydown", unlock, { once: true, capture: true });

    // The Families page (or another tab) may change the stored data: pick it up.
    window.addEventListener("storage", (e) => {
      if (e.key === KEYS.state && !S.busy) S.state = store.get(KEYS.state, null);
      if (e.key === KEYS.day || e.key === KEYS.clock) showTime();
    });
    window.addEventListener("pageshow", (e) => {
      if (e.persisted) { S.state = store.get(KEYS.state, null); showTime(); }
    });
  }

  async function init() {
    if (DESKTOP.matches) $("demo").open = true;
    setIntro(store.get(KEYS.intro, false));
    wire();
    buildTime();
    buildExamples();
    showTime();
    showLog();
    showVoice();
    setMic();
    loadStatus();
    await loadDemo();
    await send("start", "", { silent: true });
    // "Record a visit" on the Families page lands here with ?visit=<person id>.
    const visit = new URLSearchParams(location.search).get("visit");
    if (visit) {
      history.replaceState(null, "", "/");
      const p = S.state && S.state.db.people.find((x) => x.id === visit);
      await send("person", visit, { label: p ? p.name : "", silent: true });
      $("card").scrollIntoView({ block: "start" });
    }
  }

  init();
})();
