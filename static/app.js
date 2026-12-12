// Bol-ke-Order frontend: voice in, read-back out, nothing saved until "haan, pakka".
const $ = (id) => document.getElementById(id);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
const IS_ANDROID = /Android/i.test(navigator.userAgent);
const SILENCE_MS = 8000;
const LOW_CONFIDENCE = 0.4;

const state = { cfg: null, draft: null, blob: null, blobName: null, order: null, dispatch: null, autoTimer: null };

// ------------------------------------------------------------------ network
async function api(path, opts = {}, tries = 3) {
  for (let i = 0; i < tries; i++) {
    try {
      const r = await fetch(path, opts);
      const data = await r.json().catch(() => ({}));
      if (!r.ok) {
        if (r.status === 401 && data.error === 'pin' && await askPin()) { i--; continue; } // shop PIN, then retry
        if (r.status >= 500 && r.status < 502 && i < tries - 1) { await sleep(800 * (i + 1)); continue; }
        const e = new Error(data.detail || data.message || `HTTP ${r.status}`);
        e.status = r.status; e.data = data; throw e;
      }
      return data;
    } catch (e) {
      if (e.status) throw e;
      if (i === tries - 1) { e.network = true; throw e; }
      await sleep(800 * (i + 1)); // network blip: wait and retry
    }
  }
}
// Optional shop PIN (BKO_PIN on the server): asked once, then kept as a cookie for 90 days.
// A full-page gate that only a right PIN opens (a window.prompt closed on any tap outside
// it, and the app showed without the PIN). Every call that meets the PIN waits for the
// same gate; it resolves true once the server took the PIN.
let pinWait = null;
const PIN_WAIT_KEY = 'bko-pin-wait';
function askPin() {
  if (pinWait) return pinWait;
  pinWait = new Promise((resolve) => {
    const gate = $('pinGate'), form = $('pinForm'), input = $('pinInput'), msg = $('pinMsg'), go = $('pinGo');
    document.body.classList.add('locked');
    gate.classList.remove('hidden');
    msg.textContent = '';
    input.value = '';
    setTimeout(() => input.focus(), 50);
    // too many wrong PINs: the wait is shown again after a reload (QA report 4, bug 11)
    const waitFor = (until) => {
      try { localStorage.setItem(PIN_WAIT_KEY, String(until)); } catch (_) {}
      go.disabled = true;
      const tick = () => {
        const left = Math.ceil((until - Date.now()) / 1000);
        if (left <= 0) {
          msg.textContent = 'Ab dobara PIN daalein'; go.disabled = false;
          try { localStorage.removeItem(PIN_WAIT_KEY); } catch (_) {}
          return;
        }
        msg.textContent = `Bahut galat PIN. ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')} baad try karein`;
        setTimeout(tick, 1000);
      };
      tick();
    };
    let saved = 0;
    try { saved = Number(localStorage.getItem(PIN_WAIT_KEY)) || 0; } catch (_) {}
    if (saved > Date.now()) waitFor(saved);
    form.onsubmit = async (ev) => {
      ev.preventDefault();
      const pin = input.value.trim();
      if (!pin) { msg.textContent = 'PIN daalein'; return; }
      // a typo that cannot be the PIN never uses up one of the 5 tries (QA report 3, BUG-09)
      if (!/^\d{4,12}$/.test(pin)) { msg.textContent = 'PIN sirf number hota hai (4 se 12 ank)'; input.value = ''; input.focus(); return; }
      go.disabled = true;
      try {
        const r = await fetch('/api/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ pin }) });
        if (r.ok) {
          try { localStorage.removeItem(PIN_WAIT_KEY); } catch (_) {}
          gate.classList.add('hidden');
          document.body.classList.remove('locked');
          pinWait = null;
          resolve(true);
          return;
        }
        const d = await r.json().catch(() => ({}));
        msg.textContent = d.detail || 'PIN galat hai';
        const wait = Number(r.headers.get('Retry-After')) || 0;
        if (r.status === 429 && wait > 0) { // too many wrong tries: show the time left, keep the button off
          waitFor(Date.now() + wait * 1000);
          input.value = '';
          return;
        }
        input.value = '';
        input.focus();
      } catch (_) {
        msg.textContent = 'Network nahi hai, dobara try karein';
      } finally {
        go.disabled = /baad try karein$/.test(msg.textContent); // stays off while the wait runs
      }
    };
  });
  return pinWait;
}
const post = (p, body) => api(p,{ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

function toast(msg, ms = 3000) {
  const t = $('toast'); t.textContent = msg; t.classList.remove('hidden');
  clearTimeout(t._h); t._h = setTimeout(() => t.classList.add('hidden'), ms);
}

// One way to write a date everywhere: "30 Nov" on screen, "30 Nov 2026" on the parchi.
const SHOP_TZ = 'Asia/Kolkata'; // the shop's clock on every phone, even one set to another zone (QA report 3, BUG-10)
const shortDate = (d) => d ? new Date(`${d}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }) : '';
const longDate = (d) => d ? new Date(`${d}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '';

// ---------------------------------------------------------------------- TTS
let voices = [];
if ('speechSynthesis' in window) {
  const load = () => { voices = speechSynthesis.getVoices(); };
  load(); speechSynthesis.onvoiceschanged = load;
}
// The app's voice: the server's local Hindi voice (Piper) when installed,
// else the browser's own voice. Either way speak() resolves when it is done.
//
// Android Chrome/Edge (11 Dec): the Piper audio came back (200) but did not play, and the
// phone's default voice spoke instead. A new Audio() started after the fetch counts as
// autoplay and can be blocked. So one audio element is kept and unlocked on the first tap
// (a tiny silent clip); later plays on it are allowed. If it still cannot play, the
// reason is shown once, so it can be fixed rather than guessed.
const SILENT_WAV = 'data:audio/wav;base64,UklGRrQBAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YZABAACAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICA';
const voiceEl = new Audio();
voiceEl.preload = 'auto';
let voiceUnlocked = false;
function unlockVoice() {
  if (voiceUnlocked) return;
  voiceUnlocked = true;
  voiceEl.src = SILENT_WAV;
  voiceEl.play().then(() => voiceEl.pause()).catch(() => { voiceUnlocked = false; });
}
['pointerdown', 'touchend', 'keydown'].forEach((ev) => document.addEventListener(ev, unlockVoice, { capture: true, passive: true }));
let voiceIssueShown = false;
function voiceIssue(why) {
  state.voiceIssue = why;
  if (voiceIssueShown) return;
  voiceIssueShown = true;
  toast(`App ki Hindi awaaz nahi baj payi (${why}). Screen pe ek baar tap karein; tab tak phone ki awaaz bolegi.`, 6000);
}
let currentAudio = null;
// Every stop moves this on. A line still being fetched from the server when the person left the
// page (or locked the phone) sees it changed and stays quiet: the QA report (12 Dec) heard the app
// talk minutes later, on another tab.
let speakGen = 0;
function stopSpeaking() {
  speakGen++;
  voiceState(null); // the "App bol rahi hai" strip goes with the voice
  if ('speechSynthesis' in window) speechSynthesis.cancel();
  if (currentAudio) { const a = currentAudio; currentAudio = null; a.pause(); a.dispatchEvent(new Event('ended')); }
}
// What the app said last and when it stopped: a mic the app opens by itself right after could hear
// the app's own voice ("Haan pakka bolein" heard back as "Haan pakka" saved order #6 in QA report 4).
const lastSaid = { words: new Set(), until: 0 };
const wordsOf = (t) => String(t || '').toLowerCase().replace(/[^a-z0-9\u0900-\u097f ]+/g, ' ').split(/\s+/).filter(Boolean);
// True when every word heard is a word the app itself just said: likely its own voice, not the person.
function soundsLikeEcho(text) {
  const w = wordsOf(text);
  return w.length > 0 && Date.now() - lastSaid.until < 15000 && w.every((x) => lastSaid.words.has(x));
}
// The app opens the mic itself only after its voice has ended plus a short gap (bug 2).
function listenAfterSpeech(mic, screenId) {
  setTimeout(() => {
    // never behind an open box ("Kisi item se jodo", "Naya item"): a "Haan" heard there linked the wrong item (live test, 12 Dec)
    if (!document.hidden && micAvailable() && $(screenId).classList.contains('active') && !mic.busy() && !document.querySelector('dialog[open]')) mic.listen();
  }, ECHO_GAP_MS);
}
const ECHO_GAP_MS = 800;
// Resolves false when the line was stopped before it finished (so nothing should follow it).
async function speak(text) {
  if (!text) return;
  stopSpeaking();
  lastSaid.words = new Set(wordsOf(text)); lastSaid.until = Date.now() + 60000;
  const gen = speakGen;
  voiceState('speak');
  try { return await speakNow(text); } finally {
    lastSaid.until = Date.now();
    if (gen === speakGen) voiceState(null);
  }
}
// Who has the turn, on a strip at the top: the app talking (wait), or the mic open (speak now). The
// mic the app opens by itself after a question is otherwise easy to miss (UX, 12 Dec).
let listening = 0;
function voiceState(kind) {
  const el = $('voiceState');
  if (!el) return;
  const k = kind || (listening ? 'listen' : null);
  el.textContent = k === 'speak' ? '🔊 App bol rahi hai… (mic dabane se ruk jayegi)' : k === 'listen' ? '🎤 Ab boliye, main sun raha hoon' : '';
  el.className = `voice-state ${k || 'hidden'}`;
}
async function speakNow(text) {
  const gen = speakGen;
  if (document.hidden) return false; // the phone is locked or another app is in front
  if (state.cfg?.server_tts) {
    try {
      const r = await fetch('/api/speak', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) });
      if (gen !== speakGen) return false; // stopped while the voice was on its way
      if (r.ok) {
        const note = r.headers.get('X-Voice-Note'); // "ritu" could not speak; the local voice did
        if (note) voiceIssue(note);
        const blob = await r.blob();
        if (gen !== speakGen) return false;
        const url = URL.createObjectURL(blob);
        const played = await new Promise((resolve) => {
          const a = voiceEl;
          currentAudio = a;
          let done = false;
          const finish = (ok, why) => {
            if (done) return; done = true;
            a.onended = null; a.onerror = null;
            URL.revokeObjectURL(url);
            if (currentAudio === a) currentAudio = null;
            if (!ok && why) voiceIssue(why);
            resolve(ok);
          };
          a.onended = () => finish(true);
          a.onerror = () => finish(false, 'audio error');
          setTimeout(() => finish(true), 30000); // never hang
          a.src = url;
          a.play().catch((e) => finish(false, e && e.name ? e.name : 'blocked')); // e.g. NotAllowedError: autoplay
        });
        if (played) return gen === speakGen;
        if (gen !== speakGen) return false;
      } else if (r.status !== 401) {
        let why = `server ${r.status}`;
        try { why = (await r.json()).message || why; } catch (_) {}
        voiceIssue(why);
      }
    } catch (_) { /* network: fall back to the browser voice */ }
  }
  if (gen !== speakGen) return false;
  await browserSpeak(text, gen);
  return gen === speakGen;
}
// The browser's own voice, in Hindi when the phone has one. Android loads its voice list
// late, so wait a moment for it rather than speak in the default voice.
async function browserSpeak(text, gen = speakGen) {
  if (!text || !('speechSynthesis' in window)) return;
  if (!voices.length) {
    await new Promise((r) => { const t = setTimeout(r, 1000); speechSynthesis.addEventListener('voiceschanged', () => { clearTimeout(t); r(); }, { once: true }); });
    voices = speechSynthesis.getVoices();
  }
  if (gen !== speakGen) return;
  return new Promise((resolve) => {
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    const v = voices.find((x) => x.lang === 'hi-IN' || x.lang === 'hi_IN') || voices.find((x) => /^hi/i.test(x.lang))
      || voices.find((x) => x.lang === 'en-IN' || x.lang === 'en_IN');
    if (v) u.voice = v;
    u.lang = v ? v.lang.replace('_', '-') : 'hi-IN';
    u.rate = 1.02;
    u.onend = resolve; u.onerror = resolve;
    speechSynthesis.speak(u);
    setTimeout(resolve, 12000); // never hang if the engine is silent
  });
}

// ----------------------------------------------------------- speech capture
// Two engines:
//  * "sarvam": record the mic and send the clip to the server (Sarvam saaras:v4),
//    used whenever the server has SARVAM_API_KEY. Much better with Hinglish and
//    shop noise than the browser recogniser. A level meter decides when you stop.
//  * "browser": Web Speech (hi-IN), used when no key is set or the user picks it.
const hasRecorder = () => !!(navigator.mediaDevices && window.MediaRecorder);
function micEngine() {
  let pick = null; try { pick = localStorage.getItem('bko-mic'); } catch (_) {}
  const sarvamOk = state.cfg?.server_stt && hasRecorder();
  if (pick === 'browser' && SR) return 'browser';
  if (sarvamOk && !state.sttDown) return 'sarvam';
  return SR ? 'browser' : (hasRecorder() ? 'record' : 'none');
}
const micAvailable = () => micEngine() !== 'none';
// Sarvam has no credits (12 Dec, the day before the finale): from now on this page uses the
// phone's own recogniser, and says so once, instead of a mic that silently gives nothing.
function sttDown(e) {
  if (e?.data?.error !== 'no_credits') return false;
  state.sttDown = true;
  toast('Sarvam ke credits khatam. Ab phone ka apna recogniser chalega: dobara bolein.', 6000);
  const pill = $('pills').querySelector('[data-mic]');
  if (pill) { pill.outerHTML = micPill(); $('pills').querySelector('[data-mic]')?.addEventListener('click', toggleMic); }
  return true;
}
const blobExt = (type) => (/mp4|aac|m4a/.test(type) ? 'm4a' : /ogg/.test(type) ? 'ogg' : 'webm');

// Starts capture (+ a recording kept for retries).
function startCapture({ onInterim, onAutoStop, onFail }) {
  const engine = micEngine();
  const ctl = { finals: [], conf: [], interim: '', blob: null, autoStop: false, prompted: false, stopping: false,
    heard: false, engine };
  let rec = null, recorder = null, chunks = [], stream = null, silenceTimer = null, quietTimer = null;
  let audioCtx = null, levelTimer = null;
  const t0 = Date.now();

  const resetSilence = () => {
    clearTimeout(silenceTimer);
    silenceTimer = setTimeout(async () => {
      if (ctl.stopping) return;
      if (!ctl.prompted) { // prompt once, gently, on screen only: a spoken prompt nobody asked for
        ctl.prompted = true; // (a scroll that touched the mic) was heard as the app talking by itself
        onInterim && onInterim('… Boliye, main sun raha hoon.');
        resetSilence();
      } else if (ctl.autoStop) onAutoStop && onAutoStop();
    }, SILENCE_MS);
  };

  // Voice-activity detection from the mic level: knows when someone is talking
  // and when they stopped, without needing the browser recogniser.
  const watchLevel = (s) => {
    try {
      audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      const an = audioCtx.createAnalyser(); an.fftSize = 1024;
      audioCtx.createMediaStreamSource(s).connect(an);
      const buf = new Float32Array(an.fftSize);
      let floor = 0.01, lastLoud = 0, loudRun = 0;
      levelTimer = setInterval(() => {
        an.getFloatTimeDomainData(buf);
        let sum = 0; for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
        const rms = Math.sqrt(sum / buf.length), now = Date.now();
        const thr = Math.max(0.015, floor * 2.8);
        document.documentElement.style.setProperty('--mic-lvl', Math.min(1, rms / (thr * 3)).toFixed(2)); // the bar on the mic
        if (rms > thr) {
          loudRun++;
          if (loudRun >= 2) { // ~200 ms of sound = speech, not a click
            lastLoud = now;
            if (!ctl.heard) { ctl.heard = true; if (engine !== 'browser') onInterim && onInterim('🎙 Sun raha hoon…'); }
            resetSilence();
          }
        } else {
          loudRun = 0;
          floor = floor * 0.95 + rms * 0.05; // follows the shop's background noise
        }
        if (engine !== 'browser' && ctl.autoStop && ctl.heard && !ctl.stopping && now - lastLoud > 1600 && now - t0 > 1200) {
          onAutoStop && onAutoStop();
        }
      }, 100);
      ctl.meter = true;
    } catch (_) { /* no level meter: hold-to-speak and the 8 s timeout still work */ }
  };

  const useSR = SR && (engine === 'browser' || (engine === 'sarvam' && !IS_ANDROID)); // desktop: live preview too
  const wantRecorder = hasRecorder() && (engine !== 'browser' || !IS_ANDROID); // Android can't share the mic with SR
  if (wantRecorder) {
    ctl.recorderReady = navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
    }).then((s) => {
      if (ctl.stopping) { s.getTracks().forEach((t) => t.stop()); return; } // cancelled while the mic opened
      stream = s; recorder = new MediaRecorder(s);
      recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      recorder.start();
      watchLevel(s);
      if (engine !== 'browser' && !ctl.heard) onInterim && onInterim('🎙 Boliye…');
    }).catch(() => { // no mic or no permission: the button goes back to idle (QA report 3, BUG-05)
      toast('Mic permission chahiye. Mic nahi hai to order type karein.');
      ctl.failed = true; onFail && onFail();
    });
  }

  if (useSR) {
    rec = new SR();
    rec.lang = localStorage.getItem('bko-lang') || 'hi-IN';
    rec.interimResults = true; rec.continuous = true; rec.maxAlternatives = 1;
    rec.onresult = (e) => {
      let interim = '';
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        if (r.isFinal) { ctl.finals.push(r[0].transcript); ctl.conf.push(r[0].confidence || 0); }
        else interim += r[0].transcript;
      }
      ctl.interim = interim;
      ctl.heard = true;
      onInterim && onInterim((ctl.finals.join(' ') + ' ' + interim).trim());
      resetSilence();
      if (ctl.autoStop && engine === 'browser') { // auto mode: stop after a short pause once something was said
        clearTimeout(quietTimer);
        quietTimer = setTimeout(() => ctl.finals.length && !ctl.stopping && onAutoStop && onAutoStop(), 1800);
      }
    };
    rec.onerror = (e) => {
      if (e.error === 'not-allowed' || e.error === 'audio-capture') {
        toast('Mic permission chahiye. Mic nahi hai to order type karein.');
        ctl.failed = true; onFail && onFail();
      }
    };
    rec.onend = () => { if (!ctl.stopping) { try { rec.start(); } catch (_) {} } }; // Chrome stops on pauses
    try { rec.start(); } catch (_) {}
  }
  resetSilence();

  ctl.stop = async () => {
    ctl.stopping = true;
    clearTimeout(silenceTimer); clearTimeout(quietTimer); clearInterval(levelTimer);
    document.documentElement.style.setProperty('--mic-lvl', '0');
    if (rec) { try { rec.stop(); } catch (_) {} }
    if (ctl.recorderReady) await ctl.recorderReady;
    if (recorder && recorder.state !== 'inactive') {
      await new Promise((res) => { recorder.onstop = res; recorder.stop(); });
      ctl.blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' });
    }
    if (stream) stream.getTracks().forEach((t) => t.stop());
    if (audioCtx) audioCtx.close().catch(() => {});
    await sleep(rec ? 350 : 0); // let the last final result arrive
    const browserText = (ctl.finals.join(' ') + ' ' + (ctl.interim || '')).trim();
    const conf = ctl.conf.length ? ctl.conf.reduce((a, b) => a + b, 0) / ctl.conf.length : null;
    const blobName = ctl.blob ? `mic.${blobExt(ctl.blob.type)}` : null;
    const base = { text: browserText, conf, blob: ctl.blob, blobName, source: 'browser' };

    if (engine === 'sarvam' && ctl.blob && ctl.blob.size > 1500) {
      if (!ctl.heard && !browserText) return { ...base, text: '' }; // nothing said: don't spend a call
      onInterim && onInterim('⏳ Samajh raha hoon… (Sarvam AI)');
      const fd = new FormData(); fd.append('file', ctl.blob, blobName);
      try {
        const r = await api('/api/transcribe', { method: 'POST', body: fd }, 2);
        if (r.transcript && r.transcript.trim()) return { ...base, text: r.transcript.trim(), conf: null, source: 'server' };
        return { ...base, conf: null }; // Sarvam heard nothing: keep the browser's text, if any
      } catch (e) {
        if (sttDown(e)) return base;
        toast(e.network ? 'Network slow hai — browser wala text use kar rahe hain' : `Sarvam: ${e.message}`);
        return base;
      }
    }
    return base;
  };
  return ctl;
}

// Three ways to use a mic button:
//  * hold: records only while pressed, stops on release. Never stops on its own.
//  * lock: tap once (or slide up while holding, like WhatsApp). Records hands-free,
//    through pauses, until the button is tapped again. Never stops on its own
//    (only a 5 minute safety cap).
//  * auto: started by the app itself (listen(), e.g. after a question is read
//    back): stops by itself after a short pause once something was said.
const LOCK_SLIDE_PX = 60;
const LOCK_MAX_MS = 5 * 60 * 1000;
const STOP_GUARD_MS = 700; // a second touch this soon after starting is a slip, not "stop"
const mics = []; // every mic button, so leaving a page or locking the phone can switch them off
function bindMic(btn, { onInterim, onResult }) {
  let ctl = null, t0 = 0, mode = null, y0 = 0, pid = null, capTimer = null;
  const hint = btn.querySelector('.mic-hint');
  const hintText = hint ? hint.textContent : '';
  btn.setAttribute('aria-pressed', 'false'); // screen readers hear "on" / "off" (Round 4 QA, GAP-06)
  const setHint = (t) => { if (hint) hint.textContent = t; };
  const begin = (m) => {
    stopSpeaking(); // pressing the mic stops the app talking
    ctl = startCapture({ onInterim, onAutoStop: finish, onFail: () => cancel() });
    setMode(m);
    btn.classList.add('listening'); btn.setAttribute('aria-pressed', 'true');
    listening++; voiceState('listen');
  };
  function setMode(m) {
    mode = m; ctl.autoStop = m === 'auto';
    btn.classList.toggle('locked', m === 'lock');
    clearTimeout(capTimer);
    if (m === 'lock') {
      setHint('🔒 Lock on: boliye, ruk ruk kar bhi. Khatam ho toh dobara dabayein.');
      capTimer = setTimeout(finish, LOCK_MAX_MS);
    } else if (m === 'hold') setHint('Bolte rahiye… chhodte hi band. Upar khiskao = lock 🔒');
    else setHint('Sun raha hoon… dabane se band.');
  }
  async function finish() {
    if (!ctl) return;
    const auto = mode === 'auto'; // opened by the app itself, not by a tap
    const c = ctl; ctl = null; mode = null; pid = null;
    listening = Math.max(0, listening - 1); voiceState(null);
    clearTimeout(capTimer);
    btn.classList.remove('listening', 'locked'); btn.setAttribute('aria-pressed', 'false');
    setHint(hintText);
    const res = await c.stop();
    res.auto = auto;
    if (c.failed) { if (onInterim) onInterim(''); return; } // the mic never opened: nothing to show
    // Nothing was said (a touch while scrolling, a lock left on): end quietly. Before, this showed
    // "Awaaz saaf nahi aayi" and said it out loud, minutes later on the 5-minute cap.
    if (!res.text && !c.heard && (c.meter || c.engine === 'browser')) {
      if (onInterim) onInterim('');
      return;
    }
    onResult(res);
  }
  // Switch the mic off and throw the recording away (left the page, phone locked).
  async function cancel() {
    if (!ctl) return;
    const c = ctl; ctl = null; mode = null; pid = null;
    listening = Math.max(0, listening - 1); voiceState(null);
    clearTimeout(capTimer);
    btn.classList.remove('listening', 'locked'); btn.setAttribute('aria-pressed', 'false');
    setHint(hintText);
    if (onInterim) onInterim('');
    try { await c.stop(); } catch (_) {}
  }
  btn.addEventListener('pointerdown', (e) => {
    if (e.button > 0) return; // right/middle mouse button: ignore
    e.preventDefault();
    if (ctl) { // second tap ends lock / auto; a slip of the finger right after starting does not
      if (mode !== 'hold' && Date.now() - t0 > STOP_GUARD_MS) finish();
      return;
    }
    pid = e.pointerId; t0 = Date.now(); y0 = e.clientY;
    try { btn.setPointerCapture(e.pointerId); } catch (_) {} // release still arrives if the finger/mouse drifts off
    begin('hold');
  });
  btn.addEventListener('pointermove', (e) => {
    if (ctl && mode === 'hold' && e.pointerId === pid && y0 - e.clientY > LOCK_SLIDE_PX) setMode('lock');
  });
  const up = (e) => {
    if (!ctl || mode !== 'hold' || (pid !== null && e.pointerId !== pid)) return;
    if (Date.now() - t0 < 400) setMode('lock'); // a quick tap locks recording on
    else finish();
  };
  btn.addEventListener('pointerup', up);
  // pointercancel / lost capture: the system took the pointer away (call, scroll,
  // window switch). Keep recording as locked rather than cutting the order short.
  // A scroll that began on the mic also ends here, at once and with nothing said: that was never
  // meant as an order, so the mic goes off quietly instead of staying locked on (QA report, 12 Dec).
  const lost = (e) => {
    if (!ctl || mode !== 'hold' || e.pointerId !== pid) return;
    if (Date.now() - t0 < STOP_GUARD_MS && !ctl.heard) cancel(); else setMode('lock');
  };
  btn.addEventListener('pointercancel', lost);
  btn.addEventListener('contextmenu', (e) => e.preventDefault());
  // keyboard (laptop at the counter): Enter or Space starts recording locked on, the same key stops it
  btn.addEventListener('keydown', (e) => {
    if ((e.key !== 'Enter' && e.key !== ' ') || e.repeat) return;
    e.preventDefault();
    if (ctl) finish(); else begin('lock');
  });
  const mic = { btn, listen: () => { if (!ctl) { t0 = Date.now(); begin('auto'); } }, busy: () => !!ctl, stop: finish, cancel };
  mics.push(mic);
  return mic;
}
// Leaving the page or locking the phone: stop talking and switch every mic off, so nothing plays
// or records behind the person's back.
function quietAll() {
  stopSpeaking();
  mics.forEach((m) => m.cancel());
}
document.addEventListener('visibilitychange', () => { if (document.hidden) quietAll(); });
// A reload or closed tab on "Order check karo" loses the order: the browser asks first (QA report 4, bug 10)
window.addEventListener('beforeunload', (e) => {
  if ($('screen-confirm')?.classList.contains('active') && state.draft?.lines?.length) { e.preventDefault(); e.returnValue = ''; }
});

// ------------------------------------------------------------------ screens
// Pages: Order (with its flow screens), Orders, Dispatch, Items. One per tab.
const TABS = ['order', 'orders', 'dispatch', 'items', 'reports', 'pilot'];
function markTab(tab) {
  document.querySelectorAll('.tab').forEach((t) => {
    const on = t.dataset.tab === tab;
    t.classList.toggle('active', on);
    if (on) t.setAttribute('aria-current', 'page'); else t.removeAttribute('aria-current');
  });
}
function show(name) {
  stopSpeaking(); // a line meant for the page being left is not said on the next one
  mics.forEach((m) => { if (m.busy() && !m.btn.closest(`#screen-${name}`)) m.cancel(); });
  let tab = 'order';
  document.querySelectorAll('.screen').forEach((sc) => {
    const on = sc.id === `screen-${name}`;
    sc.classList.toggle('active', on);
    if (on) tab = sc.dataset.tab;
  });
  markTab(tab);
  if (name !== 'done') state.doneFrom = null;
  if (location.hash !== `#${tab}`) history.replaceState(null, '', `#${tab}`);
  window.scrollTo(0, 0);
  if (name === 'orders' || name === 'dispatch') loadOrders();
  if (name === 'items') loadItems();
  if (name === 'pilot') loadPilot();
  if (name === 'reports') loadReports();
}
function route() {
  const tab = location.hash.replace('#', '');
  show(TABS.includes(tab) ? tab : 'order');
}

const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

// ------------------------------------------------------------ order capture
async function handleCaptured(res, source) {
  state.source = 'mic';
  state.blob = res.blob || state.blob;
  state.blobName = res.blob ? res.blobName : state.blobName;
  if (res.source !== 'server' && !res.text && res.blob && micEngine() === 'record') return sendRecording(); // no browser speech: server does it
  const unclear = !res.text || res.text.split(/\s+/).length < 2 || (res.conf !== null && res.conf > 0 && res.conf < LOW_CONFIDENCE);
  showTranscript(res.text, unclear);
}

function showTranscript(text, unclear, statusMsg) {
  state.textKind = null; // spoken or typed text
  show('transcript');
  $('trText').value = text || '';
  const st = $('trStatus');
  if (unclear) {
    st.className = 'status bad'; st.textContent = 'Awaaz saaf nahi aayi, dobara bolein. (Recording rakhi hai)';
    speak('Awaaz saaf nahi aayi, dobara bolein.');
  } else {
    st.className = 'status info'; st.textContent = statusMsg || 'Samajh raha hoon…';
  }
  const audio = $('trAudio');
  if (audio.src.startsWith('blob:')) URL.revokeObjectURL(audio.src); // the last recording, no longer shown (BUG-28)
  if (state.blob) { audio.src = URL.createObjectURL(state.blob); audio.classList.remove('hidden'); } else audio.classList.add('hidden');
  $('trRetry').classList.toggle('hidden', !(state.blob && state.cfg?.server_stt));
  clearTimeout(state.autoTimer);
  if (!unclear && text) state.autoTimer = setTimeout(parseTranscript, 1200); // continue hands-free
}

async function sendRecording() {
  if (!state.blob) return;
  show('transcript');
  $('trText').value = '';
  const st = $('trStatus');
  st.className = 'status info'; st.textContent = 'Recording bhej rahe hain… lambi recording parts mein chalti hai.';
  $('trRetry').classList.add('hidden');
  const fd = new FormData();
  fd.append('file', state.blob, state.blobName || 'audio.webm');
  try {
    const r = await api('/api/transcribe', { method: 'POST', body: fd });
    showTranscript(r.transcript, r.unclear, `Suna: ${r.seconds}s audio, ${r.chunks} part(s).`);
  } catch (e) {
    st.className = 'status bad';
    if (e.data?.error === 'key_not_set') st.textContent = 'Speech key not set on server (SARVAM_API_KEY). Type the order, or use live mic in Chrome.';
    else if (e.data?.error === 'no_credits') { sttDown(e); st.textContent = 'Sarvam ke credits khatam: recording ka text abhi nahi ban sakta. Order bol ke (phone ka recogniser) ya likh ke dein.'; }
    else if (e.network) st.textContent = 'Network nahi hai. Recording rakhi hai — "Send again" dabayein.';
    else st.textContent = e.message;
    // a file that is not audio, too short, empty or the wrong type fails the same way again: no "Send again"
    $('trRetry').classList.toggle('hidden', !state.blob || [400, 413, 422].includes(e.status));
  }
}

async function parseTranscript() {
  clearTimeout(state.autoTimer);
  let text = $('trText').value.trim();
  if (!text) return toast('Pehle order bolein ya likhein');
  // "Kaun si party? Sharma Traders ya ...?" then just "Sharma Traders": the same question, for that party (GAP-03)
  const opts = state.askOptions; state.askOptions = null;
  if (opts && !/\d/.test(text) && text.split(/\s+/).length <= 3) text = `${text} ka order kahan hai?`;
  try {
    const d = await post('/api/parse', {
      text, kind: state.textKind || null, source: state.source || 'typed', test: $('testOrder').checked,
      elapsed: state.startedAt ? (Date.now() - state.startedAt) / 1000 : null,
      carry: state.carry || null, // after "Back": same order, same clock
    });
    state.carry = null;
    if (d.answer) return showAnswer(d.answer); // "aaj kitne order baaki hain?": a spoken answer, no order
    $('askAnswer').classList.add('hidden'); // an order now: the last answer goes
    $('answerLive').textContent = ''; // a new order: the last order's heard answer goes (GAP-05)
    state.draft = d;
    if (d.notice === 'unclear') {
      if (state.textKind === 'transcript') return toast('Is transcript mein koi item nahi mila. Text check karein.', 4000);
      return showTranscript(text, true);
    }
    renderConfirm(true);
  } catch (e) {
    toast(e.network ? 'Network nahi hai, dobara try karein' : e.message);
  }
}

// Bol-ke-Poochho: the answer to a question about the orders, shown on the order page and spoken
async function askText(q) {
  try {
    const d = await post('/api/parse', { text: q, source: 'typed' });
    if (d.answer) showAnswer(d.answer);
    $('askAnswer').scrollIntoView({ behavior: 'smooth', block: 'center' });
  } catch (e) {
    toast(e.network ? 'Network nahi hai, dobara try karein' : e.message);
  }
}
function showAnswer(a) {
  show('order');
  const b = $('askAnswer');
  const opts = a.options || [];
  state.askOptions = opts.length ? opts : null; // the next short answer is one of these parties
  const chips = opts.map((n) => `<button type="button" class="ask-chip" data-party="${esc(n)}">${esc(n)}</button>`).join('');
  b.innerHTML = `<b>🗣 Jawab</b><div>${esc(a.text)}</div>${chips ? `<div class="ask-chips">${chips}</div>` : ''}<small>${opts.length ? 'Party dabao ya naam bolo.' : 'Aur poochho, ya order bolo.'}</small>`;
  b.querySelectorAll('[data-party]').forEach((x) => x.onclick = () => { state.askOptions = null; askText(`${x.dataset.party} ka order kahan hai?`); });
  b.classList.remove('hidden');
  speak(a.text);
}

// ---------------------------------------------------------------- confirm
function lineHtml(ln, asked) {
  const qty = ln.qty !== null && ln.qty !== undefined ? ln.qty : (ln.qty_alts.length ? ln.qty_alts.join(' / ') : '?');
  const name = ln.item ? ln.item.name : (ln.group ? `${ln.group}?` : (ln.item_text || '?'));
  const flag = ln.uncertain ? '<div class="flag">⚠ Pakka nahi hoon.</div>' : '';
  // a line whose item is not settled: staff can link it (and teach the words) or make a new item
  const teachBtns = `<div class="teach">${ln.match !== 'ok' ? `<button class="btn btn-outline btn-xs" data-jodo="${esc(ln.id)}">🔗 Kisi item se jodo</button><button class="btn btn-outline btn-xs" data-naya="${esc(ln.id)}">＋ Naya item banao</button>` : ''}<button class="btn btn-outline btn-xs hatao" data-hatao="${esc(ln.id)}" title="Ye line order mein nahi hai">✕ Hatao</button></div>`;
  const note = ln.note ? `<div class="flag cond">❓ Shart: "${esc(ln.note)}" — party se poochh kar tay karein</div>` : '';
  return `<div class="line ${ln.uncertain ? 'unsure' : ''} ${asked ? 'asked' : ''}">
    <div class="qty">${esc(qty)}<small>${esc(ln.unit || '')}</small></div>
    <div class="name">${esc(name)}${ln.item ? ` <small>(${esc(ln.item.code)})</small>` : ''}</div>
    <div class="heard-as">suna: "${esc(ln.heard)}"</div>${note}${flag}${teachBtns}</div>`;
}

let answerMic;
const DRAFT_KEY = 'bko-draft';
function keepDraft() { try { sessionStorage.setItem(DRAFT_KEY, JSON.stringify({ draft: state.draft, at: Date.now() })); } catch (_) {} }
function dropDraft() { try { sessionStorage.removeItem(DRAFT_KEY); } catch (_) {} }
// A reload (or the phone dropping the page) on "Order check karo": the same order opens again, not lost.
function restoreDraft() {
  let kept = null;
  try { kept = JSON.parse(sessionStorage.getItem(DRAFT_KEY) || 'null'); } catch (_) {}
  if (!kept?.draft?.lines?.length || Date.now() - kept.at > 3 * 3600 * 1000) return dropDraft();
  if (location.hash && location.hash !== '#order') return;
  state.draft = kept.draft;
  renderConfirm(false);
  toast('Reload se pehle wala order wapas khola. Check karke "haan pakka" bolein.', 5000);
}
function renderConfirm(speakIt) {
  const d = state.draft;
  keepDraft();
  show('confirm');
  const tag = document.querySelector('#screen-confirm .pill.pending');
  if (tag) tag.textContent = d.edit_of != null ? `Order #${d.edit_of} badal rahe hain` : 'Save nahi hua';
  $('cfHeard').textContent = d.heard;
  $('cfParty').innerHTML = d.party.status === 'ok' ? esc(d.party.party.name) : '<span class="miss">Party ?</span>';
  $('cfDate').innerHTML = d.delivery ? `Delivery: ${d.delivery.label && d.delivery.label !== d.delivery.date ? `${esc(d.delivery.label)}, ` : ''}${esc(shortDate(d.delivery.date))}` : '<span class="miss">Delivery ?</span>';
  $('cfLines').innerHTML = d.lines.map((ln) => lineHtml(ln, d.question?.line_id === ln.id)).join('');
  $('cfLines').querySelectorAll('[data-jodo]').forEach((b) => b.onclick = () => openTeach(b.dataset.jodo));
  $('cfLines').querySelectorAll('[data-naya]').forEach((b) => b.onclick = () => newItemForLine(b.dataset.naya));
  $('cfLines').querySelectorAll('[data-hatao]').forEach((b) => b.onclick = async () => {
    try {
      state.draft = await post('/api/line/remove', { draft: state.draft, line_id: b.dataset.hatao });
      renderConfirm(false);
    } catch (e) { toast(e.network ? 'Network nahi hai, dobara try karein' : e.message); }
  });
  const q = d.question, qb = $('cfQuestion');
  if (q) {
    qb.classList.remove('hidden');
    const opts = (q.options || []).slice(0, 8) // server already caps unsure matches at 3; a brand group shows all
      .map((o) => `<button class="btn btn-outline" data-opt="${esc(o.name)}">${esc(o.name)}</button>`).join('');
    qb.innerHTML = `${esc(q.text)}${opts ? `<div class="opts">${opts}</div>` : ''}`;
    qb.querySelectorAll('[data-opt]').forEach((b) => b.onclick = () => sendAnswer(b.dataset.opt));
    // on a small phone the question can start under the sticky Confirm bar: bring it into view
    requestAnimationFrame(() => qb.scrollIntoView({ block: 'nearest', behavior: 'smooth' }));
  } else qb.classList.add('hidden');
  const notes = [d.repeat_note, d.dup_note].filter(Boolean);
  const side = d.dup_of ? `<div class="dup-side"><div><b>Pehle wala #${esc(d.dup_of.id)}</b> <small>${esc(String(d.dup_of.created_at).slice(11, 16))} baje</small>
      <ul>${d.dup_of.lines.map((l) => `<li>${esc(l.qty)} ${esc(l.unit)} ${esc(l.name)}</li>`).join('')}</ul></div>
    <div><b>Ye naya</b><ul>${d.lines.map((l) => `<li>${esc(l.qty ?? '?')} ${esc(l.unit || '')} ${esc(l.item ? l.item.name : l.item_text)}</li>`).join('')}</ul></div></div>
    <small>Alag order hai to "haan pakka" se save karein; wahi hai to ← Peeche.</small>` : '';
  $('cfNotes').innerHTML = notes.map((n) => `<div>⚠ ${esc(n)}</div>`).join('') + side;
  $('cfNotes').classList.toggle('hidden', !notes.length);
  // the party's usual items that are not in this order: a reminder to ask, never added on their own
  const usual = d.usual || [];
  $('cfUsual').innerHTML = usual.length ? `<b>Ye party aksar ye bhi leti hai</b> <small>(pichle 90 din)</small>
    <ul>${usual.map((u) => `<li>${esc(u.name)} <small>· ${esc(u.orders)} order mein · pichli baar ${esc(u.last_qty)} ${esc(u.unit)}</small></li>`).join('')}</ul>
    <small>Party se poochh lo: "aur ye bhi chahiye?" Chahiye to bol kar jodo.</small>` : '';
  $('cfUsual').classList.toggle('hidden', !usual.length);
  $('cfSay').textContent = `🔊 ${d.say}`;
  $('cfSay').title = 'Tap karke dobara sunein';
  $('cfSay').onclick = () => speak(d.say); // a tap: the phone always lets this play
  $('cfConfirm').disabled = !d.ready;
  // say why Confirm is greyed out, right where the person looks for it
  const why = !d.lines.length ? 'Order mein koi item nahi hai' : (q ? 'Pehle upar ke sawaal ka jawab do' : '');
  $('cfWhy').textContent = why; $('cfWhy').classList.toggle('hidden', !why);
  // listen for the answer only when the line was said to the end on this page (not stopped, not hidden)
  if (speakIt) speak(d.say).then((ok) => { if (ok !== false) listenAfterSpeech(answerMic, 'screen-confirm'); });
}

async function sendAnswer(text) {
  if (!text) return;
  $('answerLive').textContent = `"${text}"`;
  try {
    const r = await post('/api/answer', { draft: state.draft, text });
    state.draft = r.draft;
    if (r.action === 'confirm') return saveOrder();
    renderConfirm(true);
  } catch (e) {
    toast(e.network ? 'Network nahi hai. Jawab dobara bolein.' : e.message);
  }
}

async function saveOrder() {
  if (!state.draft?.ready) return toast('Pehle sawaal ka jawab dein');
  if (state.saving) return; // a second tap (or "haan pakka" + tap) must not save twice
  state.saving = true;
  $('cfConfirm').disabled = true;
  try {
    state.order = await post('/api/orders', { draft: state.draft });
    dropDraft();
    if (state.draft?.draft_id) writeQueue(readQueue().filter((x) => x.draft.draft_id !== state.draft.draft_id));
    state.startedAt = null; // the next order starts its own clock
    renderDone();
    speak(`Order ${state.order.id} save ho gaya.`);
    if (state.order.billing_note) toast(state.order.billing_note, 6000);
  } catch (e) {
    if (e.network && state.draft?.draft_id && state.draft.edit_of == null) {
      // keep it on the phone; it is sent when the network is back
      const kept = writeQueue([...readQueue().filter((x) => x.draft.draft_id !== state.draft.draft_id), { draft: state.draft, at: Date.now() }]);
      if (!kept) { // phone storage full or blocked: the order stays on screen, never lost
        toast('Network nahi hai, aur phone mein bhi nahi rakh paaye. Order abhi save nahi hua, dobara dabayein.', 6000);
        $('cfConfirm').disabled = false;
        return;
      }
      toast('Network nahi hai. Order phone mein rakha hai, network aate hi save ho jayega.', 5000);
      dropDraft();
      state.draft = null; state.blob = null; state.startedAt = null;
      show('order');
      return;
    }
    toast(e.network ? 'Network nahi hai. Order abhi save nahi hua, dobara dabayein.' : e.message, 4000);
    $('cfConfirm').disabled = !state.draft?.ready; // a retry sends the same draft: still one order
  } finally {
    state.saving = false;
  }
}

function renderDone(viewOnly) {
  const o = state.order;
  show('done');
  $('dnTitle').textContent = viewOnly ? `Parchi #${o.id}` : '✔ Order save ho gaya';
  $('dnNew').textContent = viewOnly ? '← Orders par wapas' : '+ Naya order';
  $('dnNew').onclick = viewOnly ? () => show('orders') : () => { state.draft = null; state.blob = null; state.startedAt = null; show('order'); };
  const part = o.part_sent || o.short_closed_at; // part of it went: show what went and what is left
  const rows = o.lines.map((l, i) => `<tr><td>${i + 1}</td><td>${esc(l.name)}<br><small>${esc(l.code)}</small></td><td><b>${esc(l.qty)}</b> ${esc(l.unit)}${part ? `<br><small>${esc(l.sent)} gaya · <b>${esc(l.left)} ${o.short_closed_at ? 'nahi gaya' : 'baaki'}</b></small>` : ''}</td></tr>`).join('');
    const created = new Date(o.created_at).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: SHOP_TZ });
  const gone = o.status === 'cancelled' ? '<div class="void">CANCELLED · ye maal mat bhejo</div>' : '';
  const practice = o.stats?.test ? '<div class="void practice">PRACTICE ORDER · asli nahi</div>' : '';
  $('parchi').innerHTML = `${gone}${practice}<h2>PARCHI #${o.id}</h2>
    <div class="meta"><span><b>${esc(o.party)}</b></span><span>Delivery: <b>${esc(longDate(o.delivery_date))}</b></span></div>
    <div class="meta"><small>Order taken ${esc(created)}</small>${o.dispatch_mode ? `<small>${o.part_sent ? `Kuch maal ${esc(o.dispatch_mode)} se gaya` : `Sent by ${esc(o.dispatch_mode)}`}</small>` : ''}</div>
    <table><tr><th>#</th><th>Item</th><th>Qty</th></tr>${rows}</table>`;
  // What the app heard is for staff to check on screen only; it is not printed.
  $('dnHeard').innerHTML = o.heard_text ? `<b>App ne suna:</b> "${esc(o.heard_text)}"` : '';
  $('dnCsv').href = `/api/orders/${o.id}/csv`;
  const open = o.status === 'confirmed' && !o.part_sent; // once part has gone the order is not edited or cancelled
  $('dnEdit').classList.toggle('hidden', !open);
  $('dnCancel').classList.toggle('hidden', !open);
  $('dnFix').classList.toggle('hidden', !open);
  $('dnClose').classList.toggle('hidden', !o.part_sent);
  const undoable = o.status !== 'cancelled' && o.dispatch_date === istToday(); // a dispatch of today
  $('dnUndo').classList.toggle('hidden', !undoable);
  $('dnUndo').onclick = async () => {
    if (!window.confirm(`Order #${o.id} ka aaj ka dispatch wapas lein? Order phir pending hoga.${billedWarn(o)}`)) return;
    try { state.order = await post(`/api/orders/${o.id}/undispatch`, {}); toast(`Order #${o.id}: dispatch wapas, ab pending`); renderDone(true); loadOrders(); }
    catch (e) { toast(e.network ? 'Network nahi hai, dobara try karein' : e.message, 4000); }
  };
  $('dnClose').onclick = async () => {
    const left = o.lines.filter((l) => l.left > 0).map((l) => `${l.left} ${l.unit} ${l.name}`).join(', ');
    if (!window.confirm(`Order #${o.id}: ${left} nahi jaayega. Order band karein? Ye wapas nahi hoga.`)) return;
    try { state.order = await post(`/api/orders/${o.id}/close`, {}); toast(`Order #${o.id} band: baaki nahi gaya`); renderDone(true); loadOrders(); }
    catch (e) { toast(e.network ? 'Network nahi hai, dobara try karein' : e.message, 4000); }
  };
  document.querySelector('#screen-done details.more').open = !!o.wrong_reason;
  if (state.doneFrom === 'orders') markTab('orders'); // opened from the Orders list: Orders stays lit (bug 12)
  $('dnTitle').textContent = o.status === 'cancelled' ? `Parchi #${o.id} · cancelled` : $('dnTitle').textContent;
  $('dnWa').onclick = () => window.open(`https://wa.me/?text=${encodeURIComponent(parchiText(o))}`, '_blank', 'noopener');
  $('dnRepeat').onclick = () => repeatOrder(o);
  $('dnOk').classList.toggle('hidden', o.status === 'cancelled');
  $('dnOk').textContent = o.checked === 'right' ? '✔ Sahi tha (check hua)' : '✔ Sahi tha';
  $('dnOk').disabled = o.checked === 'right';
  $('dnOk').onclick = async () => {
    try { state.order = await post(`/api/orders/${o.id}/checked`, {}); toast(o.stats?.test ? `Order #${o.id} (practice): sahi tha` : `Order #${o.id}: sahi tha, Pilot mein gina`); renderDone(true); }
    catch (e) { toast(e.network ? 'Network nahi hai, dobara try karein' : e.message, 4000); }
  };
  $('dnEdit').onclick = () => editOrder(o.id, o);
  $('dnCancel').onclick = () => cancelOrder(o);
  renderWrong();
}

// Parchi as plain text for WhatsApp (the shop picks the contact in WhatsApp).
function parchiText(o) {
  const lines = o.lines.map((l, i) => `${i + 1}. ${l.name} — ${l.qty} ${l.unit}${o.part_sent ? ` (${l.sent} gaya, ${l.left} baaki)` : ''}`).join('\n');
  const top = o.status === 'cancelled' ? '*CANCELLED — ye maal mat bhejo*\n' : (o.stats?.test ? '*PRACTICE ORDER — asli nahi*\n' : '');
  return `${top}*Parchi #${o.id}*\n${o.party}\nDelivery: ${longDate(o.delivery_date)}\n\n${lines}\n\n— Bol-ke-Order`;
}

// "Ye order dobara": the same lines as a NEW order; the app asks the delivery day, then "haan pakka".
async function repeatOrder(o) {
  try {
    state.draft = await post(`/api/orders/${o.id}/repeat`, { test: $('testOrder').checked });
    state.startedAt = Date.now();
    renderConfirm(true);
  } catch (e) { toast(e.network ? 'Network nahi hai, dobara try karein' : e.message, 4000); }
}

// Edit: the saved order comes back to "Check the order"; voice or taps change it; Confirm saves under the same number.
// An order already in a Busy/Tally bill file: changing it here does not change that bill.
const billedWarn = (o) => (o && o.busy_exported_at
  ? `\n\nDhyaan: ye order pehle hi Busy/Tally file mein ja chuka hai. Wahan ka bill bhi khud badalna/cancel karna hoga.` : '');

async function editOrder(id, o) {
  if (o && o.busy_exported_at && !window.confirm(`Order #${id} badlein?${billedWarn(o)}`)) return;
  try {
    state.draft = await api(`/api/orders/${id}/draft`);
    state.startedAt = null;
    renderConfirm(true);
  } catch (e) { toast(e.network ? 'Network nahi hai, dobara try karein' : e.message, 4000); }
}

async function cancelOrder(o) {
  if (!window.confirm(`Order #${o.id} (${o.party}) cancel karein? Ye wapas nahi hoga.${billedWarn(o)}`)) return;
  try {
    state.order = await post(`/api/orders/${o.id}/cancel`, {});
    toast(state.order.billing_note || `Order #${o.id} cancel ho gaya`, state.order.billing_note ? 6000 : undefined);
    renderDone(true);
    loadOrders();
  } catch (e) { toast(e.network ? 'Network nahi hai, dobara try karein' : e.message, 4000); }
}

// Offline: a confirmed order that could not reach the server waits on the phone
// and is sent when the network is back. The draft id stops it being saved twice.
const QUEUE_KEY = 'bko-queue';
const readQueue = () => { try { return JSON.parse(localStorage.getItem(QUEUE_KEY) || '[]'); } catch (_) { return []; } };
const writeQueue = (q) => { // true only when the phone really kept it
  let ok = false;
  try { localStorage.setItem(QUEUE_KEY, JSON.stringify(q)); ok = localStorage.getItem(QUEUE_KEY) === JSON.stringify(q); } catch (_) {}
  renderQueuePill();
  return ok;
};
function renderQueuePill() {
  const q = readQueue();
  const stuck = q.filter((x) => x.error);
  let p = document.querySelector('#pills [data-queue]');
  if (!q.length) { p?.remove(); return; }
  if (!p) {
    p = document.createElement('button'); p.type = 'button'; p.className = 'pill queue'; p.dataset.queue = '1';
    p.onclick = openStuck; $('pills').appendChild(p);
  }
  p.textContent = stuck.length ? `${stuck.length} order atka hai · kholein` : `${q.length} order ruka hai`;
  p.title = stuck.length ? stuck[0].error : 'Network aate hi save hoga';
}
// An order the server refused after waiting offline (say its date has passed) is never
// thrown away: it opens in "Check the order" to fix and confirm again.
function openStuck() {
  const item = readQueue().find((x) => x.error);
  if (!item) return toast('Network aate hi save hoga');
  state.draft = item.draft;
  state.startedAt = null;
  renderConfirm(false);
  toast(`Save nahi hua: ${item.error}. Theek karke Confirm karein.`, 6000);
}
let flushing = false;
async function flushQueue() {
  if (flushing || !navigator.onLine) return;
  flushing = true;
  let saved = 0;
  try {
    for (const item of readQueue().filter((x) => !x.error)) {
      try {
        // the time it waited for the network is not time spent taking the order
        const draft = { ...item.draft, stats: item.draft.stats ? { ...item.draft.stats, offline_seconds: (Date.now() - item.at) / 1000 } : item.draft.stats };
        const o = await api('/api/orders', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ draft }) }, 1);
        writeQueue(readQueue().filter((x) => x.draft.draft_id !== item.draft.draft_id));
        saved++;
        toast(`Ruka hua order #${o.id} save ho gaya`);
      } catch (e) {
        if (e.network) break; // still offline: try later
        // keep it, marked, so it can be opened and fixed (never lost)
        writeQueue(readQueue().map((x) => (x.draft.draft_id === item.draft.draft_id ? { ...x, error: e.message } : x)));
        toast(`Ruka hua order save nahi hua: ${e.message}. Upar "order atka hai" dabayein.`, 6000);
      }
    }
  } finally { flushing = false; }
  if (saved && (location.hash === '#orders' || location.hash === '#dispatch')) loadOrders(); // only if the list changed
}

// "Galat nikla": the saved order turned out wrong. Counted in the pilot numbers.
const WRONG = { item: 'Item galat', qty: 'Quantity galat', party: 'Party galat', missing: 'Item chhoot gaya', other: 'Kuch aur' };
function renderWrong(open) {
  const o = state.order, box = $('dnWrong');
  if (o.wrong_reason) {
    box.innerHTML = `<div class="status bad">✗ Galat nikla: ${esc(WRONG[o.wrong_reason] || o.wrong_reason)}
      <button class="btn btn-outline btn-xs" id="wrongUndo">Undo</button></div>`;
    $('wrongUndo').onclick = async () => {
      try {
        state.order = await api(`/api/orders/${o.id}/wrong`, { method: 'DELETE' });
        renderWrong(); toast('Hata diya');
      } catch (e) { toast(e.network ? 'Network nahi hai, dobara try karein' : e.message); }
    };
    return;
  }
  if (!open) {
    box.innerHTML = '<button class="btn btn-outline btn-sm" id="wrongOpen">✗ Galat nikla?</button>';
    $('wrongOpen').onclick = () => renderWrong(true);
    return;
  }
  box.innerHTML = `<div class="card small"><b>Kya galat tha?</b><div class="opts">${
    Object.entries(WRONG).map(([k, v]) => `<button class="btn btn-outline btn-sm" data-r="${k}">${v}</button>`).join('')
  }</div></div>`;
  box.querySelectorAll('[data-r]').forEach((b) => b.onclick = async () => {
    try {
      state.order = await post(`/api/orders/${o.id}/wrong`, { reason: b.dataset.r });
      renderWrong();
      toast('Note ho gaya');
    } catch (e) { toast(e.network ? 'Network nahi hai, dobara try karein' : e.message); }
  });
}

// ------------------------------------------------------------------ pilot
const fmtSec = (s) => (s === null || s === undefined ? '–' : s < 90 ? `${Math.round(s)} s` : `${(s / 60).toFixed(1)} min`);
const fmtPct = (p) => (p === null || p === undefined ? '–' : `${p}%`);
async function loadPilot() {
  let p;
  try { p = await api('/api/pilot'); } catch (e) { $('pilotTiles').innerHTML = empty('Numbers nahi aaye. Network check karein.'); return; }
  const tile = (big, label) => `<div class="stat"><b>${big}</b><span>${label}</span></div>`;
  $('pilotTiles').innerHTML = [
    tile(`${p.today} / ${p.orders}`, 'Orders (aaj / kul)'),
    tile(fmtSec(p.median_seconds), `App: order shuru se pakka (median, ${p.n_timed ?? 0} order)`),
    tile(fmtSec(p.baseline_median), 'Pehle: parchi + Busy (median)'),
    tile(fmtPct(p.pct_right_after_save), `Galti report nahi hui (${p.n_not_reported_wrong ?? 0} / ${p.orders}; "Galat nikla" se ginti)`),
    tile(p.scorecard?.checked ? `${p.scorecard.checked_right} / ${p.scorecard.checked}` : '–', `Check karke sahi nikle${p.scorecard?.checked ? ` (${fmtPct(p.scorecard.pct_right_of_checked)}); ${p.scorecard.unchecked} check nahi hue` : ' (parchi par "Sahi tha" / "Galat nikla")'}`),
    tile(fmtPct(p.pct_no_questions), `Bina sawaal ke pakke (${p.n_no_questions ?? 0} / ${p.n_with_stats ?? 0})`),
    tile(p.corrections_per_order ?? '–', 'Sudhaar per order'),
  ].join('');
  const src = Object.entries(p.by_source).map(([k, v]) => `${esc(k)} ${v}`).join(' · ') || '–';
  const wrong = Object.entries(p.wrong_by_reason).map(([k, v]) => `${esc(WRONG[k] || k)} ${v}`).join(' · ') || 'koi nahi';
  $('pilotMore').innerHTML = `<div><b>Order kaise aaye:</b> ${src}</div><div><b>Galat nikle:</b> ${wrong}</div>
    <div><b>Average time:</b> ${fmtSec(p.avg_seconds)} · <b>Pehle ke naap:</b> ${p.baseline_count}</div>`;
  $('baseInput').value = (p.baseline || []).join(', ');
}
async function saveBaseline() {
  const seconds = $('baseInput').value.split(/[,\s]+/).filter(Boolean).map(Number);
  if (seconds.some((n) => !Number.isFinite(n))) return toast('Sirf numbers likhein, jaise 180, 240');
  try {
    await api('/api/pilot/baseline', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ seconds }) });
    toast('Save ho gaya'); loadPilot();
  } catch (e) { toast(e.network ? 'Network nahi hai' : e.message); }
}

// --------------------------------------------------------------- reports
const fmtQty = (n) => (Number.isInteger(n) ? n : Math.round(n * 100) / 100);
function reportQuery() {
  const p = new URLSearchParams();
  if ($('rpDay').value) p.set('day', $('rpDay').value);
  if ($('rpPractice').checked) p.set('practice', '1');
  return p;
}
async function loadReports() {
  if (!$('rpDay').value) $('rpDay').value = istToday();
  const q = reportQuery();
  const days = $('rpDays').querySelector('.on')?.dataset.d || '7';
  const dq = new URLSearchParams(q); dq.set('days', days);
  $('rpLoadCsv').href = `/api/reports/loading.csv?${q}`;
  $('rpLateCsv').href = `/api/reports/late.csv?${q}`;
  $('rpDemandCsv').href = `/api/reports/demand.csv?${dq}`;
  let L, D, M, B;
  try {
    [L, D, M, B] = await Promise.all([api(`/api/reports/loading?${q}`), api(`/api/reports/demand?${dq}`), api('/api/reports/missed'),
      api(`/api/reports/busy?${q}`)]);
  } catch (e) { $('rpLoading').innerHTML = empty(e.network ? 'Network nahi hai. Dobara kholo.' : e.message); return; }
  $('rpLoadCount').textContent = L.orders.length ? `${L.orders.length} order` : '';
  $('rpLoading').innerHTML = L.items.length ? L.items.map((r) => `<div class="load-item">
      <div class="tot"><span><b>${esc(r.name)}</b> <small>(${esc(r.code)})</small></span><b class="q">${esc(fmtQty(r.total))} ${esc(r.unit)}</b></div>
      <ul>${r.parties.map((p) => `<li>#${esc(p.order_id)} ${esc(p.party)}: ${esc(p.qty)} ${esc(r.unit)}${p.delivery_date < L.day ? ` <span class="late-days">late (${esc(shortDate(p.delivery_date))})</span>` : ''}</li>`).join('')}</ul></div>`).join('')
    : empty('Is din tak jaane wala koi order baaki nahi.');
  $('rpLateCount').textContent = L.late.length || '';
  $('rpLate').innerHTML = L.late.length ? L.late.map((o) => `<div class="row-card static"><div class="rc-main"><b>#${esc(o.id)} ${esc(o.party)}</b>
      <small>${orderSummary(o)}</small><small class="late-days">${esc(o.days_late)} din late (delivery ${esc(shortDate(o.delivery_date))})</small></div></div>`).join('')
    : empty('Koi order late nahi.');
  $('rpBalCount').textContent = L.balance.length || '';
  $('rpBalCsv').href = `/api/reports/balance.csv?${q}`;
  $('rpBalance').innerHTML = L.balance.length ? L.balance.map((o) => `<div class="row-card static"><div class="rc-main"><b>#${esc(o.id)} ${esc(o.party)}</b>
      <small>${o.lines.map((l) => `${esc(l.left)} ${esc(l.unit)} ${esc(l.name)} baaki (${esc(l.sent)}/${esc(l.qty)} gaya)`).join(', ')}</small>
      <small class="muted">Pehla maal ${esc(shortDate(o.first_sent))} ko gaya${o.days_waiting ? ` · ${esc(o.days_waiting)} din se baaki` : ''}</small></div></div>`).join('')
    : empty('Kisi party ka adha maal baaki nahi.');
  renderBusy(B);
  const g = L.dispatched.vehicles;
  $('rpGone').innerHTML = g.length ? g.map((v) => `<div class="gaadi"><b>${esc(v.mode)}</b> · ${v.orders.length} order (${v.orders.map((o) => `#${esc(o.id)} ${esc(o.party)}`).join(', ')})
      <ul>${v.items.map((r) => `<li>${esc(fmtQty(r.total))} ${esc(r.unit)} ${esc(r.name)}</li>`).join('')}</ul></div>`).join('')
    : empty('Is din kuch dispatch nahi hua.');
  const top = D.items.slice(0, 15), most = Math.max(1, ...top.map((r) => r.orders));
  $('rpDemand').innerHTML = top.length ? `<p class="fine">${esc(D.orders)} order, ${esc(shortDate(D.since))} se</p>` + top.map((r) => `<div class="load-item">
      <div class="tot"><span>${esc(r.name)}</span><b>${esc(fmtQty(r.total))} ${esc(r.unit)}</b></div>
      <small class="muted">${r.orders} order mein</small><div class="bar" style="width:${Math.round(100 * r.orders / most)}%"></div></div>`).join('')
    : empty('In dinon mein koi order nahi.');
  const open = M.words.filter((m) => !m.taught_code);
  $('rpMissCount').textContent = open.length || '';
  $('rpMissed').innerHTML = M.words.length ? M.words.slice(0, 40).map((m) => `<div class="row-card static"><div class="rc-main">
      <b>"${esc(m.words)}"</b><small>${esc(m.times)} baar · aakhri ${esc(String(m.last_at).slice(0, 10))}</small></div>
      ${m.suggest ? `<small class="muted">Shayad: ${esc(m.suggest.name)} (${esc(m.suggest.code)})</small>` : ''}</div>
      ${m.taught_code ? `<span class="badge dispatched">jod diya: ${esc(m.taught_code)}</span>` : '<span class="badge confirmed">baaki</span>'}</div>`).join('')
    : empty('Abhi tak sab naam pehchaane gaye.');
}
function renderBusy(B) {
  const card = (o, tick) => `<div class="row-card static"><div class="rc-main"><b>#${esc(o.id)} ${esc(o.party)}</b><small>${orderSummary(o)}</small>
      ${o.why ? `<small class="late-days">${esc(o.why)}</small>` : ''}</div>${tick ? `<button class="btn btn-outline btn-xs" data-busy="${esc(o.id)}">✔ Busy mein ho gaya</button>` : ''}</div>`;
  $('rpBusyCount').textContent = B.fix.length ? `${B.fix.length} badlo` : '';
  $('rpBusy').innerHTML = `<p><b>${B.orders}</b> order · <b>${B.exported}</b> CSV/Busy/Tally file mein gaye · <b>${B.entered}</b> billing mein daale</p>
    ${B.fix.length ? `<h4>Busy mein bhi badlo</h4><div class="list">${B.fix.map((o) => card(o, false)).join('')}</div>` : ''}
    ${B.waiting.length ? `<h4>CSV mein gaye, Busy mein tick baaki (${B.waiting.length}) <button class="btn btn-outline btn-xs" id="busyAll">✔ Sab ho gaye</button></h4>
      <div class="list">${B.waiting.map((o) => card(o, true)).join('')}</div>` : ''}
    ${B.not_exported.length ? `<h4>Abhi kisi CSV mein nahi (${B.not_exported.length})</h4><div class="list">${B.not_exported.slice(0, 30).map((o) => card(o, true)).join('')}</div>` : ''}
    ${!B.fix.length && !B.waiting.length && !B.not_exported.length ? empty('Sab orders Busy mein hain.') : ''}`;
  const mark = async (ids) => {
    try { await post('/api/busy/entered', { ids, entered: true }); toast(`${ids.length} order Busy mein mark hue`); loadReports(); }
    catch (e) { toast(e.network ? 'Network nahi hai' : e.message, 4000); }
  };
  $('rpBusy').querySelectorAll('[data-busy]').forEach((b) => b.onclick = () => mark([Number(b.dataset.busy)]));
  if ($('busyAll')) $('busyAll').onclick = () => mark(B.waiting.map((o) => o.id));
}
function initReports() {
  $('rpDay').onchange = loadReports;
  $('rpPractice').onchange = loadReports;
  $('rpDays').querySelectorAll('button').forEach((b) => b.onclick = () => {
    $('rpDays').querySelectorAll('button').forEach((x) => x.classList.toggle('on', x === b));
    loadReports();
  });
  $('rpPrint').onclick = () => {
    document.body.classList.add('print-loading');
    window.print();
    setTimeout(() => document.body.classList.remove('print-loading'), 500);
  };
  $('pilotPrint').onclick = () => window.print();
  $('restoreGo').onclick = async () => {
    const f = $('restoreFile').files[0];
    if (!f) return toast('Pehle backup (.db) file chunein');
    if ($('restoreConfirm').value.trim() !== 'RESTORE') return toast('Pakka karne ke liye RESTORE likhein');
    const fd = new FormData(); fd.append('file', f, f.name); fd.append('confirm', 'RESTORE');
    try {
      const r = await api('/api/restore', { method: 'POST', body: fd });
      toast(`Backup wapas aa gaya: ${r.orders} order`, 5000);
      setTimeout(() => location.reload(), 1200);
    } catch (e) { toast(e.network ? 'Network nahi hai' : e.message, 5000); }
  };
  $('ordSearch').oninput = () => renderOrders();
}

// --------------------------------------------------------------- dispatch
let dispatchMic;
async function handleDispatch(res) {
  const box = $('dispatchBox');
  box.classList.remove('hidden');
  if (!res.text) { box.textContent = 'Awaaz saaf nahi aayi, dobara bolein.'; return speak(box.textContent); }
  const prev = state.dispatch || {};
  try {
    // Send the order and mode we are already talking about, so "truck se" and "haan pakka" continue it.
    const r = await post('/api/dispatch/parse', { text: res.text, order_ids: (prev.orders || []).map((o) => o.id), mode: prev.mode || null, qtys: prev.qtys || null });
    if (r.action === 'confirm') { state.dispatch = { ...r, ok: true }; return doDispatch(); }
    if (r.action === 'cancel') {
      state.dispatch = null;
      box.innerHTML = `<div><i>Heard: "${esc(res.text)}"</i></div><p><b>${esc(r.say)}</b></p>`;
      return speak(r.say);
    }
    state.dispatch = r;
    let html = `<div><i>Heard: "${esc(res.text)}"</i></div><p><b>${esc(r.say)}</b></p>`;
    if (r.ok) {
      html += `<ul class="ds-items">${r.items.map((t) => `<li>${esc(t)}</li>`).join('')}</ul><div class="actions"><button class="btn" id="dsYes">✔ Haan, pakka</button><button class="btn btn-outline" id="dsNo">Cancel</button></div>`;
    } else if (r.orders?.length) {
      html += `<div class="opts">${MODES.map((m) => `<button class="btn btn-outline" data-mode="${m}">${m}</button>`).join('')}</div>`;
    } else if (r.options) {
      html += `<div class="opts">${r.options.map((o) => `<button class="btn btn-outline" data-party="${esc(o.name)}">${esc(o.name)}</button>`).join('')}</div>`;
    }
    box.innerHTML = html;
    box.querySelectorAll('[data-mode]').forEach((b) => b.onclick = () => { state.dispatch = { ...r, ok: true, mode: b.dataset.mode }; doDispatch(); });
    box.querySelectorAll('[data-party]').forEach((b) => b.onclick = () => handleDispatch({ text: `${b.dataset.party} ${r.mode || ''}` }));
    if (r.ok) {
      $('dsYes').onclick = doDispatch;
      $('dsNo').onclick = () => { state.dispatch = null; box.classList.add('hidden'); };
    }
    const ok = await speak(r.say);
    if (ok !== false && (r.ok || r.orders?.length || r.options)) listenAfterSpeech(dispatchMic, 'screen-dispatch');
  } catch (e) { toast(e.network ? 'Network nahi hai, dobara bolein' : e.message); }
}

async function doDispatch() {
  const r = state.dispatch;
  if (!r?.orders?.length) return;
  const box = $('dispatchBox');
  box.classList.remove('hidden');
  const sent = [], failed = [];
  for (const ord of r.orders) { // one truck can carry several orders; one failing does not stop the rest
    try { sent.push(await post(`/api/orders/${ord.id}/dispatch`, r.qtys && r.orders.length === 1 ? { mode: r.mode, qtys: r.qtys } : { mode: r.mode })); }
    catch (e) { failed.push({ ord, why: e.network ? 'network nahi' : e.message, retry: !!e.network }); }
  }
  const part = sent.length === 1 && sent[0].status === 'confirmed'; // part of the order went, the rest stays pending
  const okLine = !sent.length ? '' : part
    ? `<b>✔ Order #${esc(sent[0].id)} mein se maal ${esc(sent[0].dispatch_mode)} se gaya. Baaki: ${esc(sent[0].lines.filter((l) => l.left > 0).map((l) => `${l.left} ${l.unit} ${l.name}`).join(', '))}.</b>`
    : `<b>✔ Order ${esc(sent.map((o) => `#${o.id}`).join(', '))} dispatched by ${esc(sent[0].dispatch_mode)} on ${esc(sent[0].dispatch_date)}.</b>`;
  const badLine = failed.length ? `<div class="status bad">✖ Nahi gaye: ${failed.map((f) => `#${esc(f.ord.id)} (${esc(f.why)})`).join(', ')}</div>` : '';
  const again = failed.filter((f) => f.retry).map((f) => f.ord);
  box.innerHTML = okLine + badLine + (again.length ? `<div class="actions"><button class="btn" id="dsRetry">Baaki ${again.length} order dobara bhejo</button></div>` : '');
  // only the ones that failed on the network are worth retrying ("Haan pakka" again, or the button)
  state.dispatch = again.length ? { ...r, orders: again } : null;
  if (again.length) $('dsRetry').onclick = doDispatch;
  if (sent.length) { // a wrong dispatch can be taken back (QA report 4, bug 5)
    box.insertAdjacentHTML('beforeend', `<div class="actions"><button class="btn btn-outline btn-sm" id="dsUndo">↩ Galti se bheja? Wapas lo</button></div>`);
    $('dsUndo').onclick = async () => {
      const back = [];
      for (const o of sent) { try { await post(`/api/orders/${o.id}/undispatch`, {}); back.push(`#${o.id}`); } catch (e) { toast(e.network ? 'Network nahi hai, dobara try karein' : e.message, 4000); } }
      if (back.length) { box.innerHTML = `<div class="status info">↩ Order ${esc(back.join(', '))} wapas pending. Kuch nahi gaya.</div>`; toast(`Dispatch wapas: ${back.join(', ')}`); }
      loadOrders();
    };
    speak(sent.length > 1 ? `${sent.length} order dispatch ho gaye.` : `Order ${sent[0].id} dispatch ho gaya.`);
  }
  else if (failed.length) toast(failed[0].why, 4000);
  loadOrders();
}

// ------------------------------------------------------------------ theme
function applyTheme(t, save) {
  document.documentElement.setAttribute('data-theme', t);
  const b = $('themeBtn');
  b.textContent = t === 'dark' ? '☀' : '🌙';
  b.setAttribute('aria-label', t === 'dark' ? 'Switch to light theme' : 'Switch to dark theme');
  if (save) { try { localStorage.setItem('bko-theme', t); } catch (_) {} }
}
function initTheme() {
  applyTheme(document.documentElement.getAttribute('data-theme') || 'light', false);
  $('themeBtn').onclick = () => applyTheme(document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark', true);
  const mq = window.matchMedia && matchMedia('(prefers-color-scheme: dark)');
  mq && mq.addEventListener && mq.addEventListener('change', (e) => {
    let saved = null; try { saved = localStorage.getItem('bko-theme'); } catch (_) {}
    if (!saved) applyTheme(e.matches ? 'dark' : 'light', false); // follow the phone until the user picks
  });
}

// ------------------------------------------------------------------ misc
const MODES = ['rickshaw', 'tempo', 'truck', 'auto', 'self pickup'];
// Today's date in India (IST), from the phone's clock: YYYY-MM-DD.
const istToday = () => new Date(Date.now() + 5.5 * 3600 * 1000).toISOString().slice(0, 10);
const orderSummary = (o) => o.lines.map((l) => `${esc(l.qty)} ${esc(l.unit)} ${esc(l.name)}${o.part_sent && l.sent ? ` (${esc(l.sent)} gaya, ${esc(l.left)} baaki)` : ''}`).join(', ');
const badge = (o) => `<span class="badge ${o.status}">${o.status === 'confirmed' ? 'pending' : o.status === 'cancelled' ? 'cancelled' : 'dispatched'}${o.dispatch_mode && o.status !== 'confirmed' ? ' · ' + esc(o.dispatch_mode) : ''}</span>${o.part_sent ? ' <span class="badge partial">thoda gaya</span>' : ''}${o.short_closed_at ? ' <span class="badge partial">baaki nahi gaya</span>' : ''}${o.stats?.test ? ' <span class="badge practice">practice</span>' : ''}`;
const empty = (msg) => `<div class="empty">${msg}</div>`;

async function loadOrders() {
  try {
    state.orders = await api('/api/orders');
  } catch (_) {
    state.orders = null;
  }
  renderOrders(); renderPending();
}

function renderOrders() {
  const box = $('orders');
  if (!state.orders) { box.innerHTML = empty('Orders load nahi hue (network?). Page dobara kholo.'); return; }
  const f = state.filter || 'all';
  const today = istToday(); // today now, not the day the page was opened (a tab left open overnight)
  let rows = f === 'today' // waiting to go and due today (or already late), earliest first
    ? state.orders.filter((o) => o.status === 'confirmed' && o.delivery_date <= today).sort((a, b) => a.delivery_date.localeCompare(b.delivery_date) || a.id - b.id)
    : state.orders.filter((o) => f === 'all' || o.status === f);
  const pend = state.orders.filter((o) => o.status === 'confirmed');
  const late = pend.filter((o) => o.delivery_date < today).length, due = pend.filter((o) => o.delivery_date === today).length;
  $('ordCounts').innerHTML = `${late ? `<b class="late">Late ${late}</b> · ` : ''}Aaj ${due} · Pending ${pend.length}`;
  const raw = ($('ordSearch').value || '').trim().toLowerCase();
  const q = raw.replace(/^#/, '');
  if (/^#\d+$/.test(raw)) rows = rows.filter((o) => String(o.id) === q); // "#5" = order 5, not "25kg"
  else if (q) rows = rows.filter((o) => String(o.id) === q || o.party.toLowerCase().includes(q) || o.lines.some((l) => l.name.toLowerCase().includes(q) || l.code.toLowerCase() === q));
  box.innerHTML = rows.length ? rows.map((o) => `<button class="row-card" data-id="${o.id}">
      <div class="rc-main"><b>#${o.id} ${esc(o.party)}</b><small>${orderSummary(o)}</small><small class="muted">Delivery ${esc(shortDate(o.delivery_date))}</small></div>
      ${badge(o)}</button>`).join('') : empty(raw ? `"${esc(raw)}" se koi order nahi mila.` : f === 'all' ? 'Abhi koi order nahi. Home par order bolo.' : 'Is list mein koi order nahi.');
  box.querySelectorAll('[data-id]').forEach((b) => b.onclick = () => {
    state.order = state.orders.find((o) => String(o.id) === b.dataset.id);
    state.doneFrom = 'orders';
    renderDone(true);
  });
}

function renderPending() {
  const box = $('pending');
  const rows = (state.orders || []).filter((o) => o.status === 'confirmed');
  $('pendingCount').textContent = rows.length || '';
  box.innerHTML = rows.length ? rows.map((o) => `<div class="row-card static">
      <div class="rc-main"><b>#${o.id} ${esc(o.party)}</b><small>${orderSummary(o)}</small><small class="muted">Delivery ${esc(shortDate(o.delivery_date))}</small>
      <div class="opts small">${MODES.map((m) => `<button class="btn btn-outline btn-xs" data-id="${o.id}" data-mode="${m}">${m}</button>`).join('')}<button class="btn btn-outline btn-xs" data-part="${o.id}">✂ Thoda bheja</button></div>
      <div class="part-form hidden" id="part-${o.id}"></div></div></div>`).join('')
    : empty(!state.orders ? 'Orders load nahi hue (network?). Page dobara kholo.' : (state.orders.some((o) => o.status === 'dispatched') ? 'Saare orders chale gaye.' : 'Abhi koi order nahi. Home par order bolo.'));
  box.querySelectorAll('[data-mode]').forEach((b) => b.onclick = () => {
    // one tap only proposes; "Haan, pakka" sends (a mis-tap must not mark an order as gone)
    const order = state.orders.find((o) => String(o.id) === b.dataset.id);
    state.dispatch = { ok: true, orders: [order], mode: b.dataset.mode };
    const ds = $('dispatchBox');
    ds.classList.remove('hidden');
    ds.innerHTML = `<p><b>#${esc(order.id)} ${esc(order.party)}, ${esc(b.dataset.mode)} se gaya. Pakka?</b></p>
      <ul class="ds-items"><li>${orderSummary(order)}</li></ul>
      <div class="actions"><button class="btn" id="dsYes">✔ Haan, pakka</button><button class="btn btn-outline" id="dsNo">Cancel</button></div>`;
    $('dsYes').onclick = doDispatch;
    $('dsNo').onclick = () => { state.dispatch = null; ds.classList.add('hidden'); };
    ds.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  });
  box.querySelectorAll('[data-part]').forEach((b) => b.onclick = () => openPartForm(state.orders.find((o) => String(o.id) === b.dataset.part)));
}

// Part of an order goes now (10 pipe ordered, 6 went today): the rest stays pending.
function openPartForm(o) {
  const f = $(`part-${o.id}`);
  if (!f.classList.contains('hidden')) { f.classList.add('hidden'); return; }
  const open = o.lines.map((l, i) => ({ l, i })).filter(({ l }) => l.left > 0);
  f.innerHTML = `<p class="fine">Aaj kitna gaya? Jo nahi gaya uske aage 0 likho.</p>
    ${open.map(({ l, i }) => `<label class="part-line"><span>${esc(l.name)} <small>(${esc(l.left)} ${esc(l.unit)} baaki)</small></span>
      <input type="number" inputmode="decimal" min="0" max="${esc(l.left)}" step="any" value="${esc(l.left)}" data-i="${i}"></label>`).join('')}
    <div class="opts small">${MODES.map((m) => `<button class="btn btn-xs" data-go="${esc(m)}">${esc(m)} se bheja</button>`).join('')}</div>`;
  f.classList.remove('hidden');
  f.querySelectorAll('[data-go]').forEach((b) => b.onclick = async () => {
    const qtys = o.lines.map(() => 0);
    let bad = '';
    f.querySelectorAll('input[data-i]').forEach((inp) => {
      const v = inp.value.trim() === '' ? 0 : Number(inp.value);
      const l = o.lines[+inp.dataset.i];
      if (!Number.isFinite(v) || v < 0 || v > l.left) bad = `${l.name}: 0 se ${l.left} tak`;
      qtys[+inp.dataset.i] = v;
    });
    if (bad) return toast(bad, 4000);
    if (!qtys.some((v) => v > 0)) return toast('Kuch to bhejo: sab 0 hai');
    try {
      const r = await post(`/api/orders/${o.id}/dispatch`, { mode: b.dataset.go, qtys });
      toast(r.status === 'dispatched' ? `Order #${o.id} poora chala gaya` : `Order #${o.id}: thoda gaya, baaki pending mein`, 4000);
      loadOrders();
    } catch (e) { toast(e.network ? 'Network nahi hai, dobara try karein' : e.message, 4000); }
  });
}

// ------------------------------------------------------------------ items
function initItems() {
  const c = state.cfg || {};
  $('fUnit').innerHTML = (c.units || ['carton', 'bag', 'packet', 'piece', 'kg', 'litre']).map((u) => `<option>${esc(u)}</option>`).join('');
  $('fGroup').innerHTML = '<option value="">— none —</option>' + (c.groups || []).map((g) => `<option value="${esc(g.key)}">${esc(g.label)} (says "${esc(g.words[0])}")</option>`).join('');
  $('itemSearch').addEventListener('input', renderItems);
  $('itemAdd').onclick = () => openItem(null);
  $('itemClose').onclick = () => $('itemDlg').close();
  $('itemDlg').addEventListener('close', () => { if (!$('screen-confirm').classList.contains('active')) state.teachLine = null; });
  $('teachClose').onclick = () => $('teachDlg').close();
  $('teachSearch').addEventListener('input', renderTeachList);
  $('itemForm').onsubmit = (e) => { e.preventDefault(); saveItem(); };
  $('itemDelete').onclick = deleteItem;
  $('partySearch').addEventListener('input', renderParties);
  $('busyBills').onclick = busyBills;
  $('tallyBills').onclick = tallyBills;
  [['impItems', 'items'], ['impItemsAdd', 'items', true], ['impParties', 'parties'], ['impPartiesAdd', 'parties', true]].forEach(([id, kind, add]) => $(id).onchange = (e) => {
    const f = e.target.files[0]; e.target.value = '';
    if (f) previewImport(kind, f, !!add);
  });
}

// Busy Sales bills: the shop makes the bill straight from the phone order, so the day's
// orders go into Busy as Sales bills (quantities only; rate and discount are put in Busy).
// Orders already in an earlier Busy/Tally file are left out, so importing twice never makes
// every bill twice; this note says so and offers that file again on purpose.
function alreadyNote(r, kind) {
  if (!r.already || !r.already.length) return '';
  const ids = r.already.map((x) => `#${esc(x.id)} ${esc(x.party)}`).join(', ');
  return `<p class="fine"><b>${r.already.length} order pehle hi ${kind} file mein ja chuke</b> (${ids}), isliye is file mein nahi hain. Ek hi file do baar import karne se ${kind} mein bill do baar banenge.
    <a href="/api/${kind.toLowerCase()}/sales.xml?day=today&amp;again=1" download>Galti se file mit gayi ho to poori file dobara lo</a>.</p>`;
}

// Part of an order went: only that part is billed; the balance stays pending and is billed
// on the day it goes.
function pendingNote(r) {
  if (!r.pending || !r.pending.length) return '';
  const rows = r.pending.map((x) => `<li>#${esc(x.id)} ${esc(x.party)}: ${x.left.map(esc).join(', ')}</li>`).join('');
  return `<p class="fine"><b>Bill sirf gaye hue maal ka hai.</b> In orders ka baaki maal pending hai; jis din jaayega, us din ki file mein aayega:</p><ul class="fine">${rows}</ul>`;
}

async function tallyBills() {
  const box = $('busyBox');
  box.classList.remove('hidden');
  box.innerHTML = 'Aaj ke orders dekh rahe hain…';
  let r;
  try { r = await api('/api/tally/sales?day=today'); } catch (e) { box.innerHTML = esc(e.network ? 'Network nahi hai' : e.message); return; }
  const left = r.left_out.map((x) => `<li>#${esc(x.id)} ${esc(x.party)}: ${esc(x.reason)}</li>`).join('');
  const dated = r.bill_date && r.bill_date !== r.day
    ? `<p><b>Bill ki date ${esc(r.bill_date.split('-').reverse().join('-'))} hogi</b> (order ${esc(r.day.split('-').reverse().join('-'))} ke; BKO_TALLY_BILL_DATE se tay).</p>` : '';
  const notChecked = !r.checked.items || !r.checked.parties
    ? '<p><b>Items ya parties Tally ki masters XML se nahi aaye</b>, isliye naam Tally se mila kar nahi dekhe. Tally: Export → Masters (XML) wali file items aur parties mein daalein.</p>' : '';
  box.innerHTML = `<p><b>${r.orders.length} order Tally voucher banenge</b> (voucher type ${esc(r.settings.voucher_type)}, ledger ${esc(r.settings.sales_ledger)}).</p>
    <p class="fine">Rate Tally ke item ke Standard Selling Price se lagega; kisi bill ka rate ya discount alag ho to Tally mein us voucher ko Alter karein. Tally: Import → Transactions → XML → ye file.</p>
    ${dated}${alreadyNote(r, 'Tally')}${pendingNote(r)}${left ? `<p>Ye Tally file mein nahi gaye, haath se daalein:</p><ul>${left}</ul>` : ''}${notChecked}
    <div class="row">${r.orders.length ? '<a class="btn" href="/api/tally/sales.xml?day=today&amp;mark=1" download>⬇ File download karo</a>' : ''}
    <button class="btn btn-outline" type="button" id="busyClose">Band karo</button></div>`;
  $('busyClose').onclick = () => box.classList.add('hidden');
}

async function busyBills() {
  const box = $('busyBox');
  box.classList.remove('hidden');
  box.innerHTML = 'Aaj ke orders dekh rahe hain…';
  let r;
  try { r = await api('/api/busy/sales?day=today'); } catch (e) { box.innerHTML = esc(e.network ? 'Network nahi hai' : e.message); return; }
  const left = r.left_out.map((x) => `<li>#${esc(x.id)} ${esc(x.party)}: ${esc(x.reason)}</li>`).join('');
  const noCompany = r.company ? '' : '<p><b>Pehle Busy ki masters file (.DAT) items ya parties mein daalein.</b> Usme Busy company ki settings hoti hain; unke bina Busy ye file nahi lega.</p>';
  const dated = r.bill_date && r.bill_date !== r.day
    ? `<p><b>Bill ki date ${esc(r.bill_date.split('-').reverse().join('-'))} hogi</b> (order ${esc(r.day.split('-').reverse().join('-'))} ke; BKO_BUSY_BILL_DATE se tay).</p>` : '';
  const notChecked = !r.checked.items || !r.checked.parties
    ? '<p class="fine">Items ya parties Busy ki XML se nahi aaye, isliye naam Busy se mila kar nahi dekhe. Busy import mein koi naam na mile to wo bill wahi rukega.</p>' : '';
  box.innerHTML = `<p><b>${r.orders.length} order Busy bill banenge</b> (series ${esc(r.settings.series)}, ${esc(r.settings.sale_type)}${r.settings.godown ? `, godown ${esc(r.settings.godown)}` : ''}).</p>
    <p class="fine">Rate aur discount file mein nahi hain: Busy mein har bill kholkar rate/discount daal kar save karein. Busy: Administration → Data Export Import → Data Export/Import (XML) → Import Data.</p>
    ${dated}${noCompany}${alreadyNote(r, 'Busy')}${pendingNote(r)}${left ? `<p>Ye Busy file mein nahi gaye, haath se daalein:</p><ul>${left}</ul>` : ''}${notChecked}
    <div class="row">${r.orders.length ? '<a class="btn" href="/api/busy/sales.xml?day=today&amp;mark=1" download>⬇ File download karo</a>' : ''}
    <button class="btn btn-outline" type="button" id="busyClose">Band karo</button></div>`;
  $('busyClose').onclick = () => box.classList.add('hidden');
}

async function loadItems() {
  try { state.items = await api('/api/items'); } catch (_) { state.items = null; }
  renderItems();
  try { state.parties = await api('/api/parties'); } catch (_) { state.parties = null; }
  renderParties();
  loadLearned();
}

// Spoken names the app learned from staff (Jodo, or an answered question then "haan pakka").
const LEARN_SOURCE = { jodo: 'jodo', answer: 'jawab', stt: 'awaaz' };
async function loadLearned() {
  const box = $('learnedList');
  let rows;
  try { rows = await api('/api/learned'); } catch (_) { box.innerHTML = empty('Could not load (offline?).'); return; }
  $('learnedCount').textContent = rows.length;
  box.innerHTML = rows.length ? rows.map((r) => `<div class="row-card static">
      <span class="code">${esc(r.item_code)}</span>
      <div class="rc-main"><b>"${esc(r.words)}"</b> → ${esc(r.item_name || r.item_code)}<small class="muted">${esc(LEARN_SOURCE[r.source] || r.source)}${r.order_id ? ` · order #${esc(r.order_id)}` : ''}</small></div>
      <button class="btn btn-outline btn-sm" data-forget="${esc(r.id)}" aria-label="Bhool jao">✕</button>
    </div>`).join('') : empty('Abhi kuch nahi seekha.');
  box.querySelectorAll('[data-forget]').forEach((b) => b.onclick = async () => {
    try { await api(`/api/learned/${b.dataset.forget}`, { method: 'DELETE' }); toast('Naam hata diya'); loadItems(); }
    catch (e) { toast(e.network ? 'Network nahi hai' : e.message); }
  });
}

function renderParties() {
  const box = $('partiesList');
  if (!state.parties) { box.innerHTML = empty('Could not load parties (offline?).'); return; }
  const q = $('partySearch').value.trim().toLowerCase();
  const rows = state.parties.filter((p) => !q || [p.code, p.name, ...p.aliases].some((t) => t.toLowerCase().includes(q)));
  $('partiesCount').textContent = state.parties.length;
  box.innerHTML = rows.length ? rows.map((p) => `<div class="row-card static">
      <span class="code">${esc(p.code)}</span>
      <div class="rc-main"><b>${esc(p.name)}</b><small class="muted">${esc(p.aliases.join(', '))}</small></div>
    </div>`).join('') : empty(q ? `No party matches "${esc(q)}".` : 'No parties yet.');
}

// Busy import: first a preview, then "haan" replaces the whole list. Items and parties can
// also be added to the current list (Busy exports one file per brand or customer group).
const IMPORT_LABEL = { items: 'items', parties: 'parties' };
async function previewImport(kind, file, add = false) {
  const box = $('impBox');
  box.classList.remove('hidden');
  box.innerHTML = 'File padh rahe hain…';
  const send = (commit) => {
    const fd = new FormData(); fd.append('file', file, file.name);
    const q = [commit ? 'commit=1' : '', add ? 'add=1' : ''].filter(Boolean).join('&');
    return api(`/api/${kind}/import${q ? `?${q}` : ''}`, { method: 'POST', body: fd });
  };
  let p;
  try { p = await send(false); } catch (e) {
    box.innerHTML = `<div class="status bad">${esc(e.network ? 'Network nahi hai' : e.message)}</div>`; return;
  }
  const skipped = p.skipped.length ? `<details><summary>${p.skipped.length} line(s) chhodi</summary><ul>${
    p.skipped.slice(0, 50).map((s) => `<li>${s.row ? `Line ${s.row}: ` : ''}${esc(s.name || '(khaali)')} — ${esc(s.reason)}</li>`).join('')}</ul></details>` : '';
  const odd = Object.entries(p.unknown_units || {});
  const units = odd.length ? `<div class="status bad">Ye unit app nahi jaanta, inhe 'piece' maana: ${
    odd.slice(0, 10).map(([u, n]) => `${esc(u)} (${n})`).join(', ')}. Galat ho to file mein unit badal kar dobara daalein.</div>` : '';
  const clash = (p.code_notes || []).length ? `<div class="status bad">Code takraaye: ${
    p.code_notes.slice(0, 10).map(esc).join('; ')}</div>` : '';
  const names = p.sample.map((x) => `<li>${esc(x.name)}${x.unit ? ` <small>(${esc(x.unit)})</small>` : ''}</li>`).join('');
  box.innerHTML = `<b>${p.count} ${add ? 'naye ' : ''}${IMPORT_LABEL[kind]} mile</b> <small>(${p.total_rows} lines mein se)</small>${units}${clash}
    <ul>${names}</ul>${p.count > 10 ? `<small>…aur ${p.count - 10}</small>` : ''}${skipped}
    ${p.count ? `<div class="actions"><button class="btn btn-outline" id="impNo">Rehne do</button>
      <button class="btn" id="impYes">${add ? 'Haan, list mein jodo' : 'Haan, purani list hata kar ye daalein'}</button></div>` : '<div class="status bad">Is file mein kuch nahi mila.</div>'}`;
  if (!p.count) return;
  $('impNo').onclick = () => box.classList.add('hidden');
  $('impYes').onclick = async () => {
    try {
      const r = await send(true);
      box.classList.add('hidden');
      toast(`${r.count} ${IMPORT_LABEL[kind]} ${add ? 'jod diye' : 'daal diye'}`);
      try { state.cfg = await api('/api/config'); } catch (_) {}
      loadItems();
    } catch (e) { toast(e.network ? 'Network nahi hai, dobara try karein' : e.message, 4000); }
  };
}

function renderItems() {
  const box = $('itemsList');
  if (!state.items) { box.innerHTML = empty('Could not load items (offline?).'); return; }
  const q = $('itemSearch').value.trim().toLowerCase();
  const rows = state.items.filter((i) => !q || [i.code, i.name, ...i.aliases].some((t) => t.toLowerCase().includes(q)));
  $('itemsCount').textContent = state.items.length;
  const groupLabel = (g) => ((state.cfg?.groups || []).find((x) => x.key === g) || {}).label || g;
  box.innerHTML = rows.length ? rows.map((i) => `<button class="row-card" data-code="${esc(i.code)}">
      <span class="code">${esc(i.code)}</span>
      <div class="rc-main"><b>${esc(i.name)}</b><small class="muted">${esc(i.aliases.join(', ')) || '<i>no spoken names</i>'}</small></div>
      <div class="rc-side"><span class="badge">${esc(i.unit)}</span>${i.group ? `<span class="badge grp">${esc(groupLabel(i.group))}</span>` : ''}</div>
    </button>`).join('') : empty(q ? `No item matches "${esc(q)}".` : 'No items yet. Tap “+ Add item”.');
  box.querySelectorAll('[data-code]').forEach((b) => b.onclick = () => openItem(state.items.find((i) => i.code === b.dataset.code)));
}

function nextCode() {
  const nums = (state.items || []).map((i) => i.code.match(/^IT(\d+)$/)).filter(Boolean).map((m) => +m[1]);
  return `IT${String((nums.length ? Math.max(...nums) : 0) + 1).padStart(2, '0')}`;
}

function openItem(item) {
  state.editing = item ? item.code : null;
  $('itemDlgTitle').textContent = item ? `Edit ${item.code}` : 'Add item';
  $('fCode').value = item ? item.code : nextCode();
  $('fName').value = item ? item.name : '';
  $('fUnit').value = item ? item.unit : 'carton';
  $('fGroup').value = item?.group || '';
  $('fAliases').value = item ? item.aliases.join(', ') : '';
  $('fErr').classList.add('hidden');
  $('itemDelete').classList.toggle('hidden', !item);
  quietAll(); // the app stops talking and listening while the box is open
  $('itemDlg').showModal();
  (item ? $('fName') : $('fCode')).focus(); // a new item starts with its code
}

// ------------------------------------------------------------ teach the app
const lineById = (id) => (state.draft?.lines || []).find((l) => l.id === id);
async function linkLine(lineId, code, learn) {
  const r = await post('/api/teach', { draft: state.draft, line_id: lineId, code, learn });
  state.draft = r.draft;
  const ln = lineById(lineId);
  if (r.learned) toast(`Yaad kar liya: "${ln?.item_text}" = ${ln?.item?.name}`, 4000);
  else if (r.note) toast(r.note, 5000);
  renderConfirm(false);
}
async function openTeach(lineId) {
  const ln = lineById(lineId);
  if (!ln) return;
  state.teachLine = lineId;
  $('teachHeard').innerHTML = `Suna: <b>"${esc(ln.item_text || ln.heard)}"</b>${ln.qty != null ? ` · ${esc(ln.qty)} ${esc(ln.unit || '')}` : ''}`;
  $('teachLearnLabel').textContent = ln.item_text ? `"${ln.item_text}" ko is item ka naam yaad rakho` : 'Ye shabd yaad rakho';
  $('teachLearn').checked = !!ln.item_text;
  $('teachSearch').value = '';
  if (!state.items) { try { state.items = await api('/api/items'); } catch (_) { state.items = []; } }
  renderTeachList();
  quietAll();
  $('teachDlg').showModal();
  $('teachSearch').focus();
}
function renderTeachList() {
  const q = $('teachSearch').value.trim().toLowerCase();
  const rows = (state.items || []).filter((i) => !q || [i.code, i.name, ...i.aliases].some((t) => t.toLowerCase().includes(q))).slice(0, 60);
  $('teachList').innerHTML = rows.length ? rows.map((i) => `<button class="row-card" data-code="${esc(i.code)}"><span class="code">${esc(i.code)}</span>
      <div class="rc-main"><b>${esc(i.name)}</b><small class="muted">${esc(i.aliases.slice(0, 6).join(', '))}</small></div></button>`).join('')
    : empty(q ? `"${esc(q)}" jaisa koi item nahi. "Naya item banao" dabayein.` : 'Koi item nahi.');
  $('teachList').querySelectorAll('[data-code]').forEach((b) => b.onclick = async () => {
    try {
      await linkLine(state.teachLine, b.dataset.code, $('teachLearn').checked);
      $('teachDlg').close();
    } catch (e) { toast(e.network ? 'Network nahi hai, dobara try karein' : e.message, 4000); }
  });
}
// "Naya item banao": the add-item form, filled with what was heard; saving it links the line.
function newItemForLine(lineId) {
  const ln = lineById(lineId);
  if (!ln) return;
  openItem(null);
  state.teachLine = lineId;
  const words = (ln.item_text || '').trim();
  $('fName').value = words.replace(/\b\w/g, (c) => c.toUpperCase());
  $('fAliases').value = words;
  if (ln.unit) $('fUnit').value = ln.unit;
}

async function saveItem() {
  const body = {
    code: $('fCode').value, name: $('fName').value, unit: $('fUnit').value,
    group: $('fGroup').value || null,
    aliases: $('fAliases').value.split(/[,\n]/).map((a) => a.trim()).filter(Boolean),
  };
  const err = $('fErr');
  if (!body.name.trim()) { err.textContent = 'Item name chahiye.'; err.classList.remove('hidden'); return; }
  const was = state.editing;
  try {
    const saved = await api(was ? `/api/items/${encodeURIComponent(was)}` : '/api/items', {
      method: was ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }, 1);
    $('itemDlg').close();
    toast(was ? `${saved.name} updated` : `${saved.name} added`);
    state.items = null;
    loadItems();
    if (!was && state.teachLine && lineById(state.teachLine)) { // made from an order line: link it now
      const lineId = state.teachLine; state.teachLine = null;
      await linkLine(lineId, saved.code, false);
    }
  } catch (e) {
    err.textContent = e.network ? 'Network nahi hai, dobara Save dabayein.' : e.message;
    err.classList.remove('hidden');
  }
}

async function deleteItem() {
  const code = state.editing;
  const it = (state.items || []).find((i) => i.code === code);
  if (!code || !confirm(`Remove ${it ? it.name : code}? Old orders keep their item names.`)) return;
  try {
    await api(`/api/items/${encodeURIComponent(code)}`, { method: 'DELETE' }, 1);
    $('itemDlg').close();
    toast(`${it ? it.name : code} removed`);
    loadItems();
  } catch (e) { $('fErr').textContent = e.message; $('fErr').classList.remove('hidden'); }
}

function micPill() {
  const e = micEngine();
  const label = { sarvam: 'Mic: Sarvam AI', browser: 'Mic: browser', record: 'Mic: record only', none: 'Mic: not available' }[e];
  const canSwitch = state.cfg?.server_stt && SR && hasRecorder();
  return `<span class="pill ${e === 'none' ? 'off' : ''}" data-mic ${canSwitch ? 'role="button" tabindex="0" title="Tap to switch speech engine" style="cursor:pointer"' : ''}>${label}${canSwitch ? ' ⇄' : ''}</span>`;
}
function toggleMic() {
  if (!(state.cfg?.server_stt && SR && hasRecorder())) return;
  const next = micEngine() === 'sarvam' ? 'browser' : 'sarvam';
  try { localStorage.setItem('bko-mic', next); } catch (_) {}
  $('pills').querySelector('[data-mic]').outerHTML = micPill();
  $('pills').querySelector('[data-mic]').addEventListener('click', toggleMic);
  toast(next === 'sarvam' ? 'Ab Sarvam AI sunega' : 'Ab browser sunega');
}

async function init() {
  initTheme();
  try { // a shop PIN is asked first, so the page makes no call the server must refuse
    const s = await (await fetch('/api/session')).json();
    if (s.pin && !s.ok) await askPin();
  } catch (_) {}
  try { state.cfg = await api('/api/config'); } catch (_) { state.cfg = { test_phrases: [] }; }
  document.body.classList.remove('locked'); // the page starts hidden until the PIN (if any) is in (BUG-15)
  // 🔒: lock this phone again (QA report 4, bug 6). Only when the shop has a PIN.
  $('lockBtn').classList.toggle('hidden', !state.cfg.pin);
  $('lockBtn').onclick = async () => {
    if (!window.confirm('App band karein? Kholne ke liye PIN dobara lagega.')) return;
    try { await fetch('/api/logout', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }); } catch (_) {}
    location.replace('/#order'); location.reload();
  };
  const c = state.cfg;
  $('pills').innerHTML = [
    micPill(),
    c.server_stt ? '<span class="pill pill-static" title="Call recording upload chalta hai">Uploads: on</span>' : '<span class="pill off" title="' + esc(c.stt_message) + '">Speech key not set</span>',
  ].join('');
  $('pills').querySelector('[data-mic]')?.addEventListener('click', toggleMic);
  $('samples').innerHTML = (c.test_phrases || []).map((p, i) => `<button class="chip" data-i="${i}">${esc(p.text)}</button>`).join('');
  $('samplesCount').textContent = (c.test_phrases || []).length || '';
  $('samples').querySelectorAll('.chip').forEach((b) => b.onclick = () => { state.source = 'typed'; showTranscript(c.test_phrases[b.dataset.i].text, false); });
  // Bol-ke-Poochho chips: the same answer as asking aloud
  document.querySelectorAll('[data-ask]').forEach((b) => b.onclick = () => askText(b.dataset.ask));

  bindMic($('micOrder'), { onInterim: (t) => ($('liveText').textContent = t), onResult: (r) => { $('liveText').textContent = ''; handleCaptured(r, 'mic'); } });
  answerMic = bindMic($('micAnswer'), { onInterim: (t) => ($('answerLive').textContent = t), onResult: (r) => {
    if (!r.text) { $('answerLive').textContent = ''; return; }
    if (r.auto && soundsLikeEcho(r.text)) { // nothing is saved or changed on the app's own voice (bug 2)
      $('answerLive').textContent = '';
      return toast(`Suna: "${r.text}". Shayad app ki apni awaaz thi. Mic dabakar bolein ya button dabayein.`);
    }
    sendAnswer(r.text);
  } });
  // mic blocked or broken: the same dispatch, typed (QA report 3, BUG-12)
  $('dsTypedGo').onclick = () => {
    const t = $('dsTyped').value.trim();
    if (!t) return toast('Pehle likhein, jaise "ABC ka maal gaya, rickshaw se"');
    $('dsTyped').value = '';
    handleDispatch({ text: t });
  };
  // an empty interim (mic off, nothing said) keeps the box: it holds the "Haan, pakka" / Cancel buttons
  dispatchMic = bindMic($('micDispatch'), { onInterim: (t) => { if (!t) return; $('dispatchBox').classList.remove('hidden'); $('dispatchBox').textContent = t; }, onResult: (r) => {
    if (r.auto && soundsLikeEcho(r.text)) { // "Pakka?" heard back must not send a truck (bug 2)
      toast(`Suna: "${r.text}". Shayad app ki apni awaaz thi. Mic dabakar bolein ya button dabayein.`);
      state.dispatch = null; // start that dispatch again, by a tap on the mic
      $('dispatchBox').textContent = 'Kuch nahi bheja. Mic dabakar dobara bolein: kis party ka maal, kis gaadi se.';
      return;
    }
    handleDispatch(r);
  } });

  $('fileInput').onchange = (e) => {
    const f = e.target.files[0]; if (!f) return;
    if (!/\.(m4a|ogg|oga|opus|mp3|wav|webm|aac|mp4|3gp|amr)$/i.test(f.name) && !/^audio\//.test(f.type)) { // (bug 8)
      e.target.value = '';
      return toast('Sirf audio file daalein (m4a, ogg, mp3, wav)', 4000);
    }
    state.blob = f; state.blobName = f.name; e.target.value = '';
    state.source = 'upload';
    sendRecording();
  };
  $('typedGo').onclick = () => {
    const t = $('typed').value.trim();
    if (!t) return toast('Pehle order likhein'); // (QA report 3, BUG-13: an empty box used to hang)
    state.source = 'typed'; state.blob = null; showTranscript(t, false);
  };
  $('baseSave').onclick = saveBaseline;
  // Pilot clock: starts when staff begin an order (mic, recording, paste, type, sample).
  const startClock = () => { if (!state.startedAt) state.startedAt = Date.now(); };
  ['micOrder', 'pasteOpen', 'typedOpen'].forEach((id) => {
    $(id).addEventListener('pointerdown', startClock);
    $(id).addEventListener('click', startClock);
  });
  $('fileInput').addEventListener('click', startClock);
  $('samples').addEventListener('click', startClock, true);
  try { $('testOrder').checked = localStorage.getItem('bko-test') === '1'; } catch (_) {}
  $('testOrder').onchange = () => { try { localStorage.setItem('bko-test', $('testOrder').checked ? '1' : '0'); } catch (_) {} };
  $('trGo').onclick = parseTranscript;
  $('trText').addEventListener('focus', () => clearTimeout(state.autoTimer));
  $('trRetry').onclick = sendRecording;
  $('trAgain').onclick = () => { clearTimeout(state.autoTimer); show('order'); };
  $('ansGo').onclick = () => { sendAnswer($('ansTyped').value); $('ansTyped').value = ''; };
  $('cfConfirm').onclick = saveOrder;
  $('cfBack').onclick = () => {
    // answers and changes made on this screen are lost when the text is read again (QA report 3, BUG-32)
    const st = state.draft?.stats || {};
    if ((st.questions || st.corrections) && !confirm('Peeche jaane par yahan diye jawab aur badlaav hat jayenge. Phir bhi peeche jaayein?')) return;
    state.carry = state.draft?.stats || null; showTranscript(state.draft?.heard || '', false, 'Text theek karein, phir Samjho dabayein.'); clearTimeout(state.autoTimer); };
  $('dnPrint').onclick = () => window.print();
  $('dnNew').onclick = () => { state.draft = null; state.blob = null; state.startedAt = null; show('order'); };
  const openCard = (id, field) => {
    ['pasteCard', 'typedCard'].forEach((c) => { if (c !== id) $(c).classList.add('hidden'); });
    const c = $(id); c.classList.toggle('hidden');
    // the heading says what the open box is for (QA report 4, bug 14)
    $('textTitle').textContent = id === 'typedCard' && !c.classList.contains('hidden') ? 'Order likho' : 'Call ka transcript';
    if (!c.classList.contains('hidden')) { $(field).focus(); c.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }
  };
  $('typedOpen').onclick = () => openCard('typedCard', 'typed');
  $('pasteOpen').onclick = () => openCard('pasteCard', 'pasted');
  if (navigator.clipboard?.readText) {
    $('pasteClip').classList.remove('hidden');
    $('pasteClip').onclick = async () => {
      try {
        const txt = await navigator.clipboard.readText();
        if (!txt || !txt.trim()) return toast('Clipboard khaali hai. Pehle transcript copy karein.');
        $('pasted').value = txt;
      } catch (_) { toast('Clipboard nahi khula. Box mein long-press karke Paste karein.'); }
    };
  }
  $('pasteGo').onclick = () => {
    const t = $('pasted').value.trim();
    if (!t) return toast('Pehle transcript paste karein');
    state.blob = null; state.textKind = 'transcript';
    $('trText').value = t;
    parseTranscript();
  };
  $('ordFilter').querySelectorAll('button').forEach((b) => b.onclick = () => {
    state.filter = b.dataset.f;
    $('ordFilter').querySelectorAll('button').forEach((x) => { x.classList.toggle('on', x === b); x.setAttribute('aria-selected', String(x === b)); });
    renderOrders();
  });
  initItems();
  initReports();
  $('rpPractice').checked = !!c.demo; // the demo has only practice orders
  renderQueuePill();
  flushQueue();
  window.addEventListener('online', flushQueue);
  setInterval(() => { if (readQueue().length) flushQueue(); }, 30000);
  if (c.demo) {
    $('demoCard').classList.remove('hidden');
    $('demoReset').onclick = async () => {
      if ($('demoConfirm').value.trim() !== 'RESET') return toast('Pakka karne ke liye RESET likhein');
      try { await post('/api/demo/reset', { confirm: 'RESET' }); toast('Demo data saaf ho gaya'); setTimeout(() => location.reload(), 800); }
      catch (e) { toast(e.message, 4000); }
    };
  }
  window.addEventListener('hashchange', route);
  // Home while on the transcript / confirm / parchi screen: no hashchange (still #order), so go back here
  document.querySelector('.tab[data-tab="order"]').addEventListener('click', (e) => {
    if (location.hash !== '#order' || $('screen-order').classList.contains('active')) return;
    e.preventDefault();
    if ($('screen-confirm').classList.contains('active') && state.draft?.lines?.length
        && !confirm('Ye order abhi save nahi hua. Chhod kar naya shuru karein?')) return;
    clearTimeout(state.autoTimer);
    dropDraft(); // left on purpose: a reload does not bring it back
    show('order');
  });
  route();
  restoreDraft();
}
// A second tap while the first is still on its way does nothing (QA report 3, BUG-22: a double
// tap on "Samjho" sent the order twice to the server).
const once = (fn) => { let busy = false; return async (...a) => { if (busy) return; busy = true; try { return await fn(...a); } finally { busy = false; } }; };
parseTranscript = once(parseTranscript);
sendAnswer = once(sendAnswer);
handleDispatch = once(handleDispatch);
doDispatch = once(doDispatch);

init();
