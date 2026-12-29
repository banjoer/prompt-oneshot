/*
  Mo-Chan — Big-Eye Motion Buddy  ·  app.js
  Built: 2026-12-28 19:42 CET (UTC+01:00)
  Author/model: Qwen 3.8 Flash (xhigh) via OpenCode
  Vanilla JS, zero dependencies. All media stays local in the browser.
*/
(() => {
'use strict';

/* ───────────────────────── helpers ───────────────────────── */
const $ = (id) => document.getElementById(id);
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const lerp = (a, b, t) => a + (b - a) * t;
const rand = (a, b) => a + Math.random() * (b - a);
const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];
const perfNow = () => performance.now();

function pad2(n){ return String(n).padStart(2, '0'); }
function localHMS(d = new Date()){
  return `${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
}
function fmtDur(s){
  if(!isFinite(s) || s < 0) s = 0;
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  return `${m}:${pad2(sec)}`;
}
function fmtBytes(n){
  if(!isFinite(n) || n <= 0) return '0 B';
  if(n < 1024) return `${Math.round(n)} B`;
  if(n < 1024 * 1024) return `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}
function browserLabel(){
  const ua = navigator.userAgent || '';
  if(/Edg\//.test(ua)) return 'Edge';
  if(/OPR\//.test(ua)) return 'Opera';
  if(/Firefox\//.test(ua)) return 'Firefox';
  if(/Chrome\//.test(ua)) return 'Chrome';
  if(/Safari\//.test(ua)) return 'Safari';
  return 'Browser';
}

/* ───────────────────────── DOM refs ───────────────────────── */
const stageEl = $('stage');
const camPip = $('camPip');
const camVideo = $('camPreview');
const pausedBadge = $('pausedBadge');
const topEmotion = $('topEmotion');
const hudEmotion = $('hudEmotion');
const hudGesture = $('hudGesture');
const hudMotion = $('hudMotion');
const hudMic = $('hudMic');
const hudAccel = $('hudAccel');
const hudIdle = $('hudIdle');
const hudAmbient = $('hudAmbient');
const errorBox = $('errorBox');
const errorText = $('errorText');
const errorDismiss = $('errorDismiss');
const noticeBox = $('noticeBox');
const micToggle = $('micToggle');
const camToggle = $('camToggle');
const voiceToggle = $('voiceToggle');
const motionBtn = $('motionBtn');
const motionBtnLabel = $('motionBtnLabel');
const motionHint = $('motionHint');
const micStateLabel = $('micStateLabel');
const camStateLabel = $('camStateLabel');
const voiceStateLabel = $('voiceStateLabel');
const drawer = $('drawer');
const drawerBackdrop = $('drawerBackdrop');
const drawerToggle = $('drawerToggle');
const drawerClose = $('drawerClose');
const pickerSheet = $('pickerSheet');
const pickerBackdrop = $('pickerBackdrop');
const pickerToggle = $('pickerToggle');
const pickerClose = $('pickerClose');
const gesturesBtn = $('gesturesBtn');
const playbackOverlay = $('playbackOverlay');
const playerTitle = $('playerTitle');
const playerMeta = $('playerMeta');
const playerVideo = $('playerVideo');
const playerAudio = $('playerAudio');
const playerAudioArt = $('playerAudioArt');
const playerPlay = $('playerPlay');
const playerSeek = $('playerSeek');
const playerTime = $('playerTime');
const playerStop = $('playerStop');
const playerClose = $('playerClose');
const feedList = $('feedList');
const feedEmptyEl = $('feedEmpty');
const feedCount = $('feedCount');
const timelineCanvas = $('timelineCanvas');
const diagCaps = $('diagCaps');
const diagMic = $('diagMic');
const diagVad = $('diagVad');
const diagCam = $('diagCam');
const diagMotion = $('diagMotion');
const diagAccel = $('diagAccel');
const diagEmotion = $('diagEmotion');
const diagGesture = $('diagGesture');
const diagIdle = $('diagIdle');
const diagClips = $('diagClips');
const diagLog = $('diagLog');
const diagSecureTag = $('diagSecureTag');
const micMeter = $('micMeter');
const micMeterFill = $('micMeterFill');
const micMeterVal = $('micMeterVal');
const clipList = $('clipList');
const clipSummary = $('clipSummary');
const clipEmptyEl = $('clipEmpty');
const clearAllBtn = $('clearAllBtn');

/* ───────────────────────── avatar element refs ───────────────────────── */
const svg = {
  charRoot: $('charRoot'), bounceGroup: $('bounceGroup'), headGroup: $('headGroup'),
  eyeL: $('eyeL'), eyeR: $('eyeR'), eyeRectL: $('eyeRectL'), eyeRectR: $('eyeRectR'),
  mouthPath: $('mouthPath'), mouthGroup: $('mouthGroup')
};

/* ───────────────────────── error / notices ───────────────────────── */
let errorTimer = null;
function showError(msg){
  errorText.textContent = msg;
  errorBox.hidden = false;
  clearTimeout(errorTimer);
  errorTimer = setTimeout(() => { errorBox.hidden = true; }, 14000);
}
function clearError(){
  clearTimeout(errorTimer);
  errorBox.hidden = true;
  errorText.textContent = '';
}
errorDismiss.addEventListener('click', () => errorBox.hidden = true);

function describeMediaError(err, device){
  const name = (err && err.name) ? err.name : 'Error';
  const label = device === 'microphone' ? 'Microphone' : 'Camera';
  let msg, short;
  switch(name){
    case 'NotAllowedError':
    case 'PermissionDeniedError':
      msg = `${label} permission was denied. Allow access in your browser's site settings, then try again.`;
      short = `${name} — permission denied`;
      break;
    case 'NotFoundError':
    case 'DevicesNotFoundError':
      msg = `No ${device} was found on this device.`;
      short = `${name} — no device found`;
      break;
    case 'NotReadableError':
    case 'TrackStartError':
      msg = `${label} could not be started — it may be in use by another app or unavailable.`;
      short = `${name} — device in use or unreadable`;
      break;
    case 'OverconstrainedError':
    case 'ConstraintNotSatisfiedError':
      msg = `No ${device} matches the requested settings.`;
      short = `${name} — constraints not satisfiable`;
      break;
    case 'SecurityError':
      msg = `${label} access was blocked for security reasons — use HTTPS or localhost.`;
      short = `${name} — blocked by security policy`;
      break;
    case 'AbortError':
      msg = `${label} access was aborted.`;
      short = `${name} — access aborted`;
      break;
    default:
      msg = `${label} could not be started: ${(err && err.message) || name}`;
      short = `${name} — ${(err && err.message) || 'unknown error'}`;
  }
  return { msg, short, name };
}

/* ───────────────────────── activity feed ───────────────────────── */
const MAX_FEED = 200;
const feedRows = [];
function logEvent(cat, text){
  const nowD = new Date();
  const time = localHMS(nowD);
  feedRows.push({ t: time, cat, text, ts: nowD.getTime() });
  const row = document.createElement('div');
  row.className = 'feed-row';
  const sTime = document.createElement('span');
  sTime.className = 'f-time'; sTime.textContent = time;
  const sCat = document.createElement('span');
  sCat.className = 'f-cat cat-' + String(cat).toLowerCase(); sCat.textContent = cat;
  const sText = document.createElement('span');
  sText.className = 'f-text'; sText.textContent = text;
  row.append(sTime, sCat, sText);
  if(feedEmptyEl) feedEmptyEl.hidden = true;
  feedList.appendChild(row);
  while(feedRows.length > MAX_FEED){
    feedRows.shift();
    const first = feedList.querySelector('.feed-row');
    if(first) first.remove();
  }
  feedCount.textContent = `${feedRows.length} ${feedRows.length === 1 ? 'entry' : 'entries'}`;
  feedList.scrollTop = feedList.scrollHeight;
}

/* ───────────────────────── activity timeline ───────────────────────── */
const timelineCtx = timelineCanvas.getContext('2d');
const intervals = { speech: [], motion: [], playback: [] };
function openInterval(kind, now){
  const arr = intervals[kind];
  if(!arr) return;
  for(const iv of arr){ if(!iv.end) iv.end = now; }
  arr.push({ start: now, end: 0 });
  drawTimeline();
}
function closeInterval(kind, now){
  const arr = intervals[kind];
  if(!arr) return;
  for(const iv of arr){ if(!iv.end) iv.end = now; }
  pruneIntervals(now);
  drawTimeline();
}
function pruneIntervals(now){
  for(const k of Object.keys(intervals)){
    intervals[k] = intervals[k].filter(iv => (iv.end || now) > now - 65000);
  }
}
function resizeTimeline(){
  const r = timelineCanvas.getBoundingClientRect();
  if(r.width > 0){
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    timelineCanvas.width = Math.round(r.width * dpr);
    timelineCanvas.height = Math.round(26 * dpr);
  }
  drawTimeline();
}
function drawTimeline(){
  const w = timelineCanvas.width, h = timelineCanvas.height;
  if(!w || !h) return;
  const now = perfNow();
  const span = 60000;
  timelineCtx.clearRect(0, 0, w, h);
  timelineCtx.fillStyle = '#080c14';
  timelineCtx.fillRect(0, 0, w, h);
  timelineCtx.strokeStyle = 'rgba(120,146,190,.18)';
  timelineCtx.lineWidth = 1;
  for(let i = 0; i <= 6; i++){
    const x = Math.round(i / 6 * (w - 1)) + 0.5;
    timelineCtx.beginPath(); timelineCtx.moveTo(x, 0); timelineCtx.lineTo(x, h); timelineCtx.stroke();
  }
  const drawSet = (arr, color, y0, y1) => {
    timelineCtx.fillStyle = color;
    for(const iv of arr){
      const s = Math.max(now - span, iv.start);
      const e = Math.min(now, iv.end || now);
      if(e <= s) continue;
      const x1 = ((s - (now - span)) / span) * w;
      const x2 = ((e - (now - span)) / span) * w;
      timelineCtx.fillRect(x1, y0 * h, Math.max(2, x2 - x1), (y1 - y0) * h);
    }
  };
  drawSet(intervals.speech, '#6db9ff', 0.12, 0.36);
  drawSet(intervals.motion, '#ffb454', 0.40, 0.64);
  drawSet(intervals.playback, '#c29bff', 0.68, 0.92);
  timelineCtx.fillStyle = 'rgba(234,241,251,.4)';
  timelineCtx.fillRect(w - 2, 0, 2, h);
}

/* ───────────────────────── emotions ───────────────────────── */
const EMOTION_NAMES = ['idle', 'curious', 'happy', 'surprised', 'sleepy', 'grumpy', 'shy', 'excited', 'dizzy', 'proud'];
// Minimal floating-face expressions: glowing rounded-square eyes + tiny mouth + gaze/glow pose.
const EMOTION_PARAMS = {
  idle:      { eyeW: 1,    eyeH: 1,    eyeAsym: 0,   eyeY: 0,   mouthW: 20, mouthH: 4,   mouthC: .5,   mouthWobble: 0,   glow: 1,    eyeR: 142, eyeG: 244, eyeB: 255, gazeX: 0,    gazeY: 0,    headLift: 0,   headTilt: 0,  bounce: 0,   orbit: 0 },
  curious:   { eyeW: .95,  eyeH: 1.1,  eyeAsym: .32, eyeY: -1,  mouthW: 13, mouthH: 11,  mouthC: .1,   mouthWobble: 0,   glow: 1.05, eyeR: 158, eyeG: 247, eyeB: 255, gazeX: .24,  gazeY: -.05, headLift: -2,  headTilt: -5, bounce: 0,   orbit: 0 },
  happy:     { eyeW: 1.02, eyeH: .82,  eyeAsym: 0,   eyeY: -2,  mouthW: 32, mouthH: 12,  mouthC: 1,    mouthWobble: 0,   glow: 1.15, eyeR: 170, eyeG: 255, eyeB: 200, gazeX: 0,    gazeY: 0,    headLift: -3,  headTilt: 2,  bounce: .5,  orbit: 0 },
  surprised: { eyeW: 1.1,  eyeH: 1.26, eyeAsym: 0,   eyeY: -2,  mouthW: 15, mouthH: 17,  mouthC: 0,    mouthWobble: 0,   glow: 1.3,  eyeR: 245, eyeG: 250, eyeB: 255, gazeX: 0,    gazeY: 0,    headLift: -8,  headTilt: 0,  bounce: .22, orbit: 0 },
  sleepy:    { eyeW: 1,    eyeH: .42,  eyeAsym: 0,   eyeY: 6,   mouthW: 14, mouthH: 15,  mouthC: 0,    mouthWobble: 0,   glow: .55,  eyeR: 100, eyeG: 168, eyeB: 186, gazeX: 0,    gazeY: .12,  headLift: 6,   headTilt: 6,  bounce: 0,   orbit: 0 },
  grumpy:    { eyeW: 1.02, eyeH: .46,  eyeAsym: 0,   eyeY: 2,   mouthW: 21, mouthH: 4,   mouthC: -.8,  mouthWobble: 0,   glow: .85,  eyeR: 255, eyeG: 170, eyeB: 120, gazeX: 0,    gazeY: 0,    headLift: 3,   headTilt: -2, bounce: 0,   orbit: 0 },
  shy:       { eyeW: .92,  eyeH: .72,  eyeAsym: 0,   eyeY: 4,   mouthW: 19, mouthH: 4.4, mouthC: .42,  mouthWobble: 1,   glow: .95,  eyeR: 255, eyeG: 175, eyeB: 210, gazeX: -.7,  gazeY: .28,  headLift: 2,   headTilt: 5,  bounce: .04, orbit: 0 },
  excited:   { eyeW: 1.06, eyeH: 1.16, eyeAsym: 0,   eyeY: -2,  mouthW: 32, mouthH: 19,  mouthC: 1,    mouthWobble: 0,   glow: 1.35, eyeR: 255, eyeG: 226, eyeB: 140, gazeX: 0,    gazeY: 0,    headLift: -6,  headTilt: 0,  bounce: 1,   orbit: 0 },
  dizzy:     { eyeW: 1,    eyeH: 1,    eyeAsym: 0,   eyeY: 0,   mouthW: 15, mouthH: 10,  mouthC: 0,    mouthWobble: .9,  glow: .95,  eyeR: 200, eyeG: 178, eyeB: 255, gazeX: 0,    gazeY: 0,    headLift: 0,   headTilt: 0,  bounce: .1,  orbit: 1 },
  proud:     { eyeW: 1,    eyeH: .68,  eyeAsym: 0,   eyeY: 0,   mouthW: 22, mouthH: 6,   mouthC: .85,  mouthWobble: 0,   glow: 1.05, eyeR: 255, eyeG: 222, eyeB: 150, gazeX: 0,    gazeY: -.06, headLift: -12, headTilt: -3, bounce: .06, orbit: 0 }
};
const CUR_KEYS = Object.keys(EMOTION_PARAMS.idle);
const cur = { ...EMOTION_PARAMS.idle };

let currentEmotion = 'idle';
let emotionHoldUntil = 0;
let lastInputAt = -1e9;

let ambientEmotion = null;
let ambientUntil = 0;
let ambientLabel = '';

const lastGesture = { name: null, emotion: null, at: null, ts: 0, line: null };

function markDeliberateInput(){ lastInputAt = perfNow(); }

function updateEmotionUI(){
  topEmotion.textContent = currentEmotion;
  hudEmotion.textContent = currentEmotion;
  document.querySelectorAll('.pick').forEach(btn => {
    const on = btn.dataset.emotion === currentEmotion;
    btn.setAttribute('aria-pressed', String(on));
    btn.classList.toggle('active', on);
  });
}

function setEmotion(name, source, opts = {}){
  if(!EMOTION_NAMES.includes(name)) return;
  const prev = currentEmotion;
  const now = perfNow();
  if(name === 'idle'){
    currentEmotion = 'idle';
    emotionHoldUntil = 0;
  } else {
    const ms = (opts.holdMs != null) ? opts.holdMs : rand(3000, 4800);
    currentEmotion = name;
    emotionHoldUntil = now + ms;
  }
  updateEmotionUI();
  if(prev !== name){
    let suffix = '';
    if(source === 'self') suffix = ' (self)';
    else if(source === 'picker') suffix = ' (manual)';
    else if(source === 'shake') suffix = ' (shake)';
    else if(source === 'timeout') suffix = ' (hold ended)';
    logEvent('EMOTION', `${prev} → ${name}${suffix}`);
  }
}

function updateGestureUI(){
  if(lastGesture.line){
    hudGesture.innerHTML = `Last gesture: <b>${lastGesture.line} · ${lastGesture.at}</b>`;
    diagGesture.textContent = `${lastGesture.line} · ${lastGesture.at}`;
  } else {
    hudGesture.innerHTML = 'Last gesture: <b>—</b>';
    diagGesture.textContent = '—';
  }
}

function triggerGesture(gestureName, emotion, holdMs){
  markDeliberateInput();
  const nowD = new Date();
  lastGesture.name = gestureName;
  lastGesture.emotion = emotion;
  lastGesture.at = localHMS(nowD);
  lastGesture.ts = nowD.getTime();
  lastGesture.line = `${gestureName} → ${emotion}`;
  updateGestureUI();
  logEvent('GESTURE', lastGesture.line);
  setEmotion(emotion, 'gesture', { holdMs: holdMs != null ? holdMs : rand(3000, 4800) });
  if(emotion !== 'idle') babble('gesture');
}

function setAmbient(name, ms, label){
  ambientEmotion = name;
  ambientUntil = perfNow() + ms;
  ambientLabel = label || '';
}

/* ───────────────────────── audio: babble + context ───────────────────────── */
let audioCtx = null;
let noiseBuf = null;
let voiceMuted = false;
const babbleState = { active: false, dur: 0, startedAt: 0, nodes: [], gain: null, timer: null, micPaused: false };

function ensureAudio(){
  const AC = window.AudioContext || window.webkitAudioContext;
  if(!AC) return null;
  if(!audioCtx){
    try { audioCtx = new AC(); } catch(err){ return null; }
  }
  if(audioCtx.state === 'suspended'){
    audioCtx.resume().catch(() => {});
  }
  return audioCtx;
}

function getNoiseBuffer(ctx){
  if(!noiseBuf){
    const len = Math.floor(ctx.sampleRate * 0.35);
    noiseBuf = ctx.createBuffer(1, len, ctx.sampleRate);
    const d = noiseBuf.getChannelData(0);
    for(let i = 0; i < len; i++) d[i] = Math.random() * 2 - 1;
  }
  return noiseBuf;
}

function updateVoiceUI(){
  const hasWA = !!(window.AudioContext || window.webkitAudioContext);
  voiceToggle.setAttribute('aria-pressed', String(!voiceMuted));
  voiceToggle.setAttribute('aria-label', voiceMuted ? 'Avatar voice muted' : 'Avatar voice on');
  voiceStateLabel.textContent = voiceMuted ? 'MUTED' : 'ON';
  if(!hasWA){ voiceToggle.disabled = true; voiceStateLabel.textContent = 'N/A'; }
}

function babble(reason){
  if(voiceMuted || playbackActive) return false;
  const ctx = audioCtx;
  if(!ctx || ctx.state !== 'running') return false;
  if(babbleState.active) stopBabble(true);

  const dur = rand(0.45, 1.15);
  const t0 = ctx.currentTime + 0.02;
  const master = ctx.createGain();
  master.gain.setValueAtTime(0.0001, t0);
  master.gain.exponentialRampToValueAtTime(0.26, t0 + 0.03);
  master.gain.setValueAtTime(0.26, t0 + Math.max(0.05, dur - 0.14));
  master.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
  master.connect(ctx.destination);

  const nodes = [];
  const pattern = Math.floor(Math.random() * 3); // 3 distinct syllable patterns
  const basePitch = rand(150, 300) * (Math.random() < 0.4 ? 1.35 : 1);
  const vowels = [[730, 1090], [270, 2290], [300, 870], [530, 1840], [570, 840], [440, 1020], [660, 1720]];
  const syllables = 2 + Math.floor(Math.random() * 3); // 2–4
  const avail = dur - 0.08;
  const sylDur = avail / syllables;
  let cursor = t0 + 0.01;

  for(let i = 0; i < syllables; i++){
    const sd = Math.max(0.09, sylDur * rand(0.66, 0.94));
    const st = cursor + (sylDur - sd) * rand(0, 0.55);
    const f0 = basePitch * rand(0.85, 1.3);
    const vowel = pick(vowels);

    const osc = ctx.createOscillator();
    osc.type = pattern === 0 ? 'sawtooth' : pattern === 1 ? 'triangle' : 'square';
    const fStart = pattern === 2 ? f0 * rand(0.75, 1.15) : f0;
    const fEnd = fStart * rand(1.08, 1.95) * (i % 2 ? 1.22 : 0.85);
    osc.frequency.setValueAtTime(Math.max(55, fStart), st);
    osc.frequency.exponentialRampToValueAtTime(Math.max(50, fEnd), st + sd * 0.82);

    const form1 = ctx.createBiquadFilter();
    form1.type = pattern === 2 ? 'lowpass' : 'bandpass';
    form1.frequency.setValueAtTime(vowel[0] * rand(0.85, 1.15), st);
    form1.frequency.linearRampToValueAtTime(vowel[0] * rand(1.12, 1.75), st + sd * 0.7);
    form1.Q.value = form1.type === 'bandpass' ? rand(4, 9) : rand(1, 4);

    const form2 = ctx.createBiquadFilter();
    form2.type = 'bandpass';
    form2.Q.value = rand(5, 10);
    form2.frequency.setValueAtTime(vowel[1] * rand(0.9, 1.1), st);
    form2.frequency.linearRampToValueAtTime(vowel[1] * rand(0.72, 1.25), st + sd * 0.8);

    const g = ctx.createGain();
    const peak = rand(0.5, 0.95);
    g.gain.setValueAtTime(0.0001, st);
    g.gain.exponentialRampToValueAtTime(peak, st + 0.025);
    g.gain.setValueAtTime(peak * 0.85, st + sd * 0.55);
    g.gain.exponentialRampToValueAtTime(0.0001, st + sd);

    osc.connect(form1); form1.connect(form2); form2.connect(g); g.connect(master);
    osc.start(st); osc.stop(st + sd + 0.02);
    nodes.push(osc, form1, form2, g);

    // consonant-like noise chirp
    if(Math.random() < 0.75){
      const ns = ctx.createBufferSource();
      ns.buffer = getNoiseBuffer(ctx);
      const nf = ctx.createBiquadFilter();
      nf.type = 'bandpass';
      nf.frequency.value = rand(1200, 3200);
      nf.Q.value = 1.2;
      const ng = ctx.createGain();
      ng.gain.setValueAtTime(0.0001, st);
      ng.gain.exponentialRampToValueAtTime(rand(0.08, 0.24), st + 0.008);
      ng.gain.exponentialRampToValueAtTime(0.0001, st + 0.016 + Math.random() * 0.025);
      ns.connect(nf); nf.connect(ng); ng.connect(master);
      ns.start(st); ns.stop(st + 0.07);
      nodes.push(ns, nf, ng);
    }
    cursor += sylDur * rand(0.86, 1.02);
  }

  babbleState.active = true;
  babbleState.dur = dur;
  babbleState.startedAt = perfNow();
  babbleState.nodes = nodes;
  babbleState.gain = master;
  logEvent('VOICE', `babble ${dur.toFixed(1)} s`);

  if(micState.on && !playbackActive){
    babbleState.micPaused = true;
    logEvent('MIC', 'paused for babble');
    if(vad.speechActive || vad.rec) cancelMicRecording('babble');
    vad.highSince = 0; vad.lowSince = 0;
  } else {
    babbleState.micPaused = false;
  }
  clearTimeout(babbleState.timer);
  babbleState.timer = setTimeout(() => onBabbleEnd(false), Math.ceil(dur * 1000) + 40);
  return true;
}

function onBabbleEnd(silent){
  if(!babbleState.active && !babbleState.gain && !babbleState.nodes.length) return;
  babbleState.active = false;
  clearTimeout(babbleState.timer); babbleState.timer = null;
  const nodes = babbleState.nodes;
  babbleState.nodes = [];
  babbleState.gain = null;
  for(const n of nodes){ try { n.disconnect(); } catch(err){} }
  if(babbleState.micPaused){
    babbleState.micPaused = false;
    if(micState.on && !playbackActive){
      if(!silent) logEvent('MIC', 'resumed after babble');
      vad.guardUntil = perfNow() + 320;
      vad.highSince = 0; vad.lowSince = 0;
    }
  }
}

function stopBabble(silent){
  if(!babbleState.active && !babbleState.gain && !babbleState.nodes.length) return;
  const ctx = audioCtx;
  if(babbleState.gain && ctx){
    try {
      const now = ctx.currentTime;
      const g = babbleState.gain.gain;
      g.cancelScheduledValues(now);
      g.setValueAtTime(Math.max(0.0001, g.value || 0.0001), now);
      g.exponentialRampToValueAtTime(0.0001, now + 0.03);
    } catch(err){}
  }
  for(const n of babbleState.nodes){
    if(typeof n.stop === 'function'){
      try { n.stop(ctx ? ctx.currentTime + 0.04 : 0); } catch(err){}
    }
  }
  onBabbleEnd(silent);
}

/* ───────────────────────── microphone / VAD / clipping ───────────────────────── */
const AUDIO_MIMES = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'];
const MIC_CONSTRAINTS = { audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } };

const micState = {
  on: false, busy: false, stream: null, source: null, analyser: null, data: null,
  level: -100, chosenMime: '', timer: null, suspendedForPlayback: false
};
const vad = {
  level: -100, floor: -60, calibrating: false, calibSamples: [],
  speechActive: false, highSince: 0, lowSince: 0, guardUntil: 0,
  rec: null, recStart: 0, speechStartAt: 0,
  voicedMs: 0, lastTickAt: 0, calibStartedAt: 0
};

function pickAudioMime(){
  if(typeof window.MediaRecorder === 'undefined') return '';
  for(const m of AUDIO_MIMES){
    try { if(MediaRecorder.isTypeSupported(m)) return m; } catch(err){}
  }
  return '';
}

function updateMicUI(){
  micToggle.setAttribute('aria-pressed', String(micState.on));
  micToggle.setAttribute('aria-label', micState.on ? 'Turn microphone off' : 'Turn microphone on');
  micStateLabel.textContent = micState.on ? 'ON' : 'OFF';
  if(!micState.on){
    micMeterFill.style.width = '0%';
    micMeter.setAttribute('aria-valuenow', '-100');
    micMeterVal.textContent = 'off';
  } else if(playbackActive){
    micMeterFill.style.width = '0%';
    micMeterVal.textContent = 'paused';
  }
  updateMicHud();
}

function updateMicHud(){
  if(micState.on){
    hudMic.classList.add('mic-on');
    const lvl = playbackActive ? 'paused' : `${Math.round(micState.level)} dB${babbleState.active ? ' · paused' : ''}`;
    hudMic.innerHTML = `Mic: <b>on</b> · ${lvl}`;
  } else {
    hudMic.classList.remove('mic-on');
    hudMic.innerHTML = 'Mic: <b>off</b>';
  }
}

function updateMicMeter(db){
  const pct = clamp((db + 90) / 90 * 100, 0, 100);
  micMeterFill.style.width = pct.toFixed(1) + '%';
  micMeter.setAttribute('aria-valuenow', String(Math.round(db)));
  if(playbackActive){
    micMeterVal.textContent = 'paused';
  } else {
    micMeterVal.textContent = `${Math.round(db)} dB`;
  }
  updateMicHud();
}

function vadTick(){
  if(!micState.on || !micState.analyser || !micState.data) return;
  if(playbackActive) return;
  const now = perfNow();
  const tickDt = vad.lastTickAt ? clamp(now - vad.lastTickAt, 0, 120) : 40;
  vad.lastTickAt = now;
  micState.analyser.getFloatTimeDomainData(micState.data);
  const data = micState.data;
  let sum = 0;
  for(let i = 0; i < data.length; i++){ const v = data[i]; sum += v * v; }
  const rms = Math.sqrt(sum / data.length);
  const db = rms > 1e-7 ? clamp(20 * Math.log10(rms), -100, 0) : -100;
  micState.level = db;
  vad.level = db;
  updateMicMeter(db);

  if(vad.calibrating){
    // ignore digital-silence samples while the stream/analyser warms up
    if(db > -99) vad.calibSamples.push(db);
    if(vad.calibSamples.length >= 12 || (now - vad.calibStartedAt) > 1600){ // ~0.5 s of real samples
      if(vad.calibSamples.length > 0){
        const sorted = [...vad.calibSamples].sort((a, b) => a - b);
        vad.floor = clamp(sorted[Math.floor(sorted.length * 0.5)], -92, -15);
      } else {
        vad.floor = -90;
      }
      vad.calibrating = false;
      vad.calibSamples = [];
    }
    return;
  }
  if(babbleState.active || now < vad.guardUntil) return;

  // slow adaptive noise floor (only outside speech)
  if(!vad.speechActive && db < vad.floor + 6 && db > -96){
    vad.floor = clamp(vad.floor + (db - vad.floor) * 0.02, -95, -20);
  }
  const startTh = vad.floor + 8;
  const endTh = vad.floor + 4;

  if(!vad.speechActive){
    if(db >= startTh){
      if(!vad.highSince) vad.highSince = now;
      if(now - vad.highSince >= 115) startSpeech(now, db);
    } else {
      vad.highSince = 0;
    }
  } else {
    if(db > endTh) vad.voicedMs += tickDt;
    if(db <= endTh){
      if(!vad.lowSince) vad.lowSince = now;
      if(now - vad.lowSince >= 700) endSpeech(now, db);
    } else {
      vad.lowSince = 0;
    }
    const rec = vad.rec;
    if(rec && rec.state === 'recording' && now - vad.recStart >= 15000){
      splitMicRecorder(now);
    }
  }
}

function startSpeech(now, db){
  vad.speechActive = true;
  vad.speechStartAt = now;
  vad.highSince = 0;
  vad.lowSince = 0;
  vad.voicedMs = 120; // time already spent above the start threshold
  logEvent('MIC', `speech start (level ${Math.round(db)} dB, floor ${Math.round(vad.floor)} dB)`);
  openInterval('speech', now);
  startMicRecorder(now);
  if(currentEmotion === 'idle') setAmbient('curious', 2000, 'listening');
}

function startMicRecorder(now){
  if(!micState.stream || typeof window.MediaRecorder === 'undefined' || playbackActive || babbleState.active) return;
  const mime = pickAudioMime() || micState.chosenMime || '';
  let rec;
  try {
    rec = mime ? new MediaRecorder(micState.stream, { mimeType: mime }) : new MediaRecorder(micState.stream);
  } catch(err){
    try { rec = new MediaRecorder(micState.stream); }
    catch(err2){ logEvent('ERROR', `microphone recorder failed: ${err2.message || err2.name}`); return; }
  }
  rec._chunks = [];
  rec._startPerf = now;
  rec._startWall = Date.now();
  rec._discard = false;
  rec._silent = false;
  rec._split = false;
  rec._stoppedAt = 0;
  rec._finalized = false;
  rec.ondataavailable = (ev) => { if(ev.data && ev.data.size) rec._chunks.push(ev.data); };
  rec.onstop = () => finalizeMicRecorder(rec);
  rec.onerror = (ev) => { logEvent('ERROR', `microphone recorder error: ${ev.error ? ev.error.name : 'unknown'}`); };
  try { rec.start(); }
  catch(err){ logEvent('ERROR', `microphone recorder start failed: ${err.message || err.name}`); return; }
  vad.rec = rec;
  vad.recStart = now;
}

function splitMicRecorder(now){
  const rec = vad.rec;
  if(!rec) return;
  vad.rec = null;
  rec._split = true;
  rec._voicedMs = vad.voicedMs;
  rec._stoppedAt = now;
  vad.voicedMs = 0;
  try { if(rec.state !== 'inactive') rec.stop(); else finalizeMicRecorder(rec); } catch(err){ finalizeMicRecorder(rec); }
  logEvent('MIC', '15 s limit — clip split, recorder restarted on live stream');
  startMicRecorder(now);
}

function endSpeech(now, db){
  if(!vad.speechActive) return;
  vad.speechActive = false;
  vad.highSince = 0;
  vad.lowSince = 0;
  closeInterval('speech', now);
  const rec = vad.rec;
  vad.rec = null;
  if(rec){
    rec._voicedMs = vad.voicedMs;
    rec._stoppedAt = now;
    try { if(rec.state !== 'inactive') rec.stop(); else finalizeMicRecorder(rec); }
    catch(err){ finalizeMicRecorder(rec); }
  } else {
    logEvent('MIC', `speech end (level ${Math.round(db)} dB)`);
  }
}

function cancelMicRecording(reason){
  const rec = vad.rec;
  vad.rec = null;
  vad.speechActive = false;
  vad.highSince = 0;
  vad.lowSince = 0;
  vad.voicedMs = 0;
  closeInterval('speech', perfNow());
  if(!rec) return;
  rec._discard = true;
  rec._silent = true;
  rec._stoppedAt = perfNow();
  try { if(rec.state !== 'inactive') rec.stop(); } catch(err){}
}

function finalizeMicRecorder(rec){
  if(rec._finalized) return;
  rec._finalized = true;
  if(rec._silent || rec._discard) return;
  const dur = Math.max(0, ((rec._stoppedAt || perfNow()) - rec._startPerf) / 1000);
  const size = rec._chunks.reduce((a, c) => a + c.size, 0);
  const mime = rec.mimeType || micState.chosenMime || 'audio/webm';
  const voicedSec = (typeof rec._voicedMs === 'number') ? rec._voicedMs / 1000 : dur;
  if(size === 0 || dur < 0.4){
    logEvent('MIC', `speech end → discarded — clip too short (${dur.toFixed(1)} s < 0.4 s)`);
    return;
  }
  if(voicedSec < 0.35){
    logEvent('MIC', `speech end → discarded — no sustained speech (${voicedSec.toFixed(1)} s voiced < 0.4 s)`);
    return;
  }
  const blob = new Blob(rec._chunks, { type: mime });
  const id = 'audio-' + String(++audioSeq).padStart(3, '0');
  const startWall = rec._startWall;
  const endWall = startWall + Math.round(dur * 1000);
  const blobUrl = URL.createObjectURL(blob);
  const clip = {
    id, kind: 'audio',
    startedAt: new Date(startWall).toISOString(),
    endedAt: new Date(endWall).toISOString(),
    duration: +dur.toFixed(2), size: blob.size, blobUrl,
    mime: blob.type, startMs: startWall, endMs: endWall
  };
  addClip(clip);
  const saved = `clip saved ${id} (${dur.toFixed(1)} s, ${fmtBytes(blob.size)})${rec._split ? ' [15 s split]' : ''}`;
  if(rec._split) logEvent('MIC', saved);
  else logEvent('MIC', `speech end → ${saved}`);
}

async function handleMicToggle(){
  if(micState.busy) return;
  markDeliberateInput();
  ensureAudio();
  if(micState.on){
    disableMic('user');
    return;
  }
  if(!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== 'function'){
    showError('Microphone is unavailable: this browser does not support getUserMedia, or the page is not in a secure context (use HTTPS or localhost).');
    logEvent('ERROR', 'microphone unavailable — getUserMedia unsupported or insecure context');
    return;
  }
  micState.busy = true;
  micToggle.disabled = true;
  try {
    const stream = await navigator.mediaDevices.getUserMedia(MIC_CONSTRAINTS);
    const ctx = ensureAudio();
    if(!ctx){
      stream.getTracks().forEach(t => t.stop());
      throw new Error('Web Audio is not available');
    }
    micState.stream = stream;
    micState.on = true;
    stream.getAudioTracks().forEach(t => {
      t.addEventListener('ended', () => {
        if(micState.on && micState.stream === stream){
          logEvent('ERROR', 'microphone track ended unexpectedly');
          disableMic('ended');
        }
      });
    });
    micState.source = ctx.createMediaStreamSource(stream);
    micState.analyser = ctx.createAnalyser();
    micState.analyser.fftSize = 1024;
    micState.analyser.smoothingTimeConstant = 0.15;
    micState.data = new Float32Array(micState.analyser.fftSize);
    micState.suspendedForPlayback = false;
    if(!playbackActive){
      micState.source.connect(micState.analyser); // analyser is NOT connected to destination
    } else {
      micState.suspendedForPlayback = true;
    }
    micState.chosenMime = pickAudioMime();
    vad.calibrating = true;
    vad.calibSamples = [];
    vad.calibStartedAt = perfNow();
    vad.speechActive = false;
    vad.highSince = 0;
    vad.lowSince = 0;
    vad.voicedMs = 0;
    vad.lastTickAt = 0;
    vad.floor = -60;
    vad.level = -100;
    vad.rec = null;
    clearInterval(micState.timer);
    micState.timer = setInterval(vadTick, 40); // 25 Hz
    updateMicUI();
    clearError();
    logEvent('MIC', `on — stream live (${stream.getAudioTracks().length} track), MIME ${micState.chosenMime || 'MediaRecorder unavailable'}`);
    if(typeof window.MediaRecorder === 'undefined'){
      showError('MediaRecorder is unavailable in this browser — microphone level and VAD work, but automatic audio clipping is disabled.');
    }
  } catch(err){
    const info = describeMediaError(err, 'microphone');
    showError(info.msg);
    const cat = (info.name === 'NotAllowedError' || info.name === 'PermissionDeniedError' || info.name === 'SecurityError') ? 'PERM' : 'ERROR';
    logEvent(cat, `microphone: ${info.short}`);
    disableMic('error', true);
  } finally {
    micState.busy = false;
    micToggle.disabled = false;
    updateMicUI();
  }
}

function disableMic(reason, silent){
  clearInterval(micState.timer);
  micState.timer = null;
  if(vad.rec || vad.speechActive) cancelMicRecording(reason || 'stop');
  vad.rec = null;
  vad.speechActive = false;
  vad.highSince = 0;
  vad.lowSince = 0;
  const wasOn = micState.on;
  const stream = micState.stream;
  const source = micState.source;
  const analyser = micState.analyser;
  micState.on = false;
  micState.stream = null;
  micState.source = null;
  micState.analyser = null;
  micState.data = null;
  micState.level = -100;
  micState.suspendedForPlayback = false;
  vad.level = -100;
  if(source){ try { source.disconnect(); } catch(err){} }
  if(analyser){ try { analyser.disconnect(); } catch(err){} }
  if(stream){ try { stream.getTracks().forEach(t => t.stop()); } catch(err){} }
  updateMicUI();
  if(!silent && wasOn && reason !== 'error'){
    logEvent('MIC', `off — microphone released (${reason || 'user'})`);
  }
}

/* ───────────────────────── camera / motion detection / clipping ───────────────────────── */
const VIDEO_MIMES = ['video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus', 'video/webm', 'video/mp4'];
const camState = {
  on: false, busy: false, stream: null, chosenMime: '', timer: null,
  score: 0, motionActive: false, highStreak: 0, lowSince: 0,
  fps: 0, frameTimes: [], centroidX: 0.5, centroidY: 0.5,
  rec: null, recStart: 0, suspendedForPlayback: false,
  activeMs: 0, lastFrameAt: 0
};
const ANALYSIS_W = 160, ANALYSIS_H = 120;
const offCanvas = document.createElement('canvas');
offCanvas.width = ANALYSIS_W;
offCanvas.height = ANALYSIS_H;
const offCtx = offCanvas.getContext('2d', { willReadFrequently: true });
let prevGray = null;
let grayScratch = new Uint8Array(ANALYSIS_W * ANALYSIS_H);

function pickVideoMime(){
  if(typeof window.MediaRecorder === 'undefined') return '';
  for(const m of VIDEO_MIMES){
    try { if(MediaRecorder.isTypeSupported(m)) return m; } catch(err){}
  }
  return '';
}

function updateCamUI(){
  camToggle.setAttribute('aria-pressed', String(camState.on));
  camToggle.setAttribute('aria-label', camState.on ? 'Turn camera off' : 'Turn camera on');
  camStateLabel.textContent = camState.on ? 'ON' : 'OFF';
  camPip.hidden = !camState.on;
}

function updateMotionHud(){
  if(!camState.on){
    hudMotion.innerHTML = 'Motion: <b>off</b>';
    hudMotion.classList.remove('motion-on');
  } else {
    hudMotion.innerHTML = `Motion: <b>${camState.motionActive ? 'MOTION' : 'IDLE'}</b> · ${(camState.score * 100).toFixed(1)}%${playbackActive ? ' · paused' : ''}`;
    hudMotion.classList.toggle('motion-on', camState.motionActive);
  }
}

function updateMotionScoreUI(){
  updateMotionHud();
}

function analyzeMotionFrame(){
  if(!camState.on || !camState.stream) return;
  if(playbackActive) return; // suspend detection during playback
  const video = camVideo;
  if(video.readyState < 2 || !video.videoWidth || !video.videoHeight) return;
  const now = perfNow();
  const frameDt = camState.lastFrameAt ? clamp(now - camState.lastFrameAt, 0, 250) : 70;
  camState.lastFrameAt = now;
  camState.frameTimes.push(now);
  while(camState.frameTimes.length && now - camState.frameTimes[0] > 1000) camState.frameTimes.shift();
  camState.fps = camState.frameTimes.length;

  const vw = video.videoWidth, vh = video.videoHeight;
  const scale = Math.max(ANALYSIS_W / vw, ANALYSIS_H / vh);
  const sw = ANALYSIS_W / scale, sh = ANALYSIS_H / scale;
  const sx = (vw - sw) / 2, sy = (vh - sh) / 2;
  try { offCtx.drawImage(video, sx, sy, sw, sh, 0, 0, ANALYSIS_W, ANALYSIS_H); } catch(err){ return; }
  let img;
  try { img = offCtx.getImageData(0, 0, ANALYSIS_W, ANALYSIS_H).data; } catch(err){ return; }
  const gray = grayScratch;
  for(let i = 0, p = 0; i < img.length; i += 4, p++){
    gray[p] = (img[i] * 77 + img[i + 1] * 150 + img[i + 2] * 29) >> 8;
  }
  if(!prevGray){
    prevGray = new Uint8Array(gray);
    camState.score = 0;
    updateMotionScoreUI();
    return;
  }
  let changed = 0, sumX = 0, sumY = 0;
  for(let y = 0; y < ANALYSIS_H; y++){
    const row = y * ANALYSIS_W;
    for(let x = 0; x < ANALYSIS_W; x++){
      if(Math.abs(gray[row + x] - prevGray[row + x]) > 18){
        changed++;
        sumX += x;
        sumY += y;
      }
    }
  }
  prevGray.set(gray);
  const score = changed / (ANALYSIS_W * ANALYSIS_H);
  camState.score = score;
  if(changed > 0){
    camState.centroidX = (sumX / changed) / ANALYSIS_W;
    camState.centroidY = (sumY / changed) / ANALYSIS_H;
  }

  if(!camState.motionActive){
    if(score > 0.02){
      camState.highStreak++;
      if(camState.highStreak >= 2) startMotion(now, score);
    } else {
      camState.highStreak = 0;
    }
  } else {
    if(score > 0.01) camState.activeMs += frameDt;
    if(score < 0.01){
      if(!camState.lowSince) camState.lowSince = now;
      if(now - camState.lowSince >= 600) endMotion(now, score);
    } else {
      camState.lowSince = 0;
    }
    const rec = camState.rec;
    if(rec && rec.state === 'recording' && now - camState.recStart >= 15000){
      splitCamRecorder(now);
    }
  }
  updateMotionScoreUI();
}

function startMotion(now, score){
  camState.motionActive = true;
  camState.lowSince = 0;
  camState.highStreak = 0;
  camState.activeMs = 0;
  logEvent('CAM', `motion start (score ${(score * 100).toFixed(1)}%)`);
  openInterval('motion', now);
  startCamRecorder(now);
  if(currentEmotion === 'idle') setAmbient('curious', 1800, 'motion glance');
  updateMotionHud();
  updateMotionScoreUI();
}

function endMotion(now, score){
  camState.motionActive = false;
  camState.lowSince = 0;
  closeInterval('motion', now);
  const rec = camState.rec;
  camState.rec = null;
  if(rec){
    rec._activeMs = camState.activeMs;
    rec._stoppedAt = now;
    try { if(rec.state !== 'inactive') rec.stop(); else finalizeCamRecorder(rec); }
    catch(err){ finalizeCamRecorder(rec); }
  } else {
    logEvent('CAM', `motion end (score ${(score * 100).toFixed(1)}%)`);
  }
  camState.activeMs = 0;
  updateMotionHud();
  updateMotionScoreUI();
}

function startCamRecorder(now){
  if(!camState.stream || typeof window.MediaRecorder === 'undefined' || playbackActive) return;
  const mime = pickVideoMime() || camState.chosenMime || '';
  let rec;
  try {
    rec = mime ? new MediaRecorder(camState.stream, { mimeType: mime }) : new MediaRecorder(camState.stream);
  } catch(err){
    try { rec = new MediaRecorder(camState.stream); }
    catch(err2){ logEvent('ERROR', `camera recorder failed: ${err2.message || err2.name}`); return; }
  }
  rec._chunks = [];
  rec._startPerf = now;
  rec._startWall = Date.now();
  rec._discard = false;
  rec._silent = false;
  rec._split = false;
  rec._stoppedAt = 0;
  rec._finalized = false;
  rec.ondataavailable = (ev) => { if(ev.data && ev.data.size) rec._chunks.push(ev.data); };
  rec.onstop = () => finalizeCamRecorder(rec);
  rec.onerror = (ev) => { logEvent('ERROR', `camera recorder error: ${ev.error ? ev.error.name : 'unknown'}`); };
  try { rec.start(); }
  catch(err){ logEvent('ERROR', `camera recorder start failed: ${err.message || err.name}`); return; }
  camState.rec = rec;
  camState.recStart = now;
}

function splitCamRecorder(now){
  const rec = camState.rec;
  if(!rec) return;
  camState.rec = null;
  rec._split = true;
  rec._activeMs = camState.activeMs;
  rec._stoppedAt = now;
  camState.activeMs = 0;
  try { if(rec.state !== 'inactive') rec.stop(); else finalizeCamRecorder(rec); } catch(err){ finalizeCamRecorder(rec); }
  logEvent('CAM', '15 s limit — clip split, recorder restarted on live stream');
  startCamRecorder(now);
}

function cancelCamRecording(){
  const rec = camState.rec;
  camState.rec = null;
  camState.motionActive = false;
  camState.lowSince = 0;
  camState.highStreak = 0;
  closeInterval('motion', perfNow());
  if(!rec) return;
  rec._discard = true;
  rec._silent = true;
  rec._stoppedAt = perfNow();
  try { if(rec.state !== 'inactive') rec.stop(); } catch(err){}
}

function finalizeCamRecorder(rec){
  if(rec._finalized) return;
  rec._finalized = true;
  if(rec._silent || rec._discard) return;
  const dur = Math.max(0, ((rec._stoppedAt || perfNow()) - rec._startPerf) / 1000);
  const size = rec._chunks.reduce((a, c) => a + c.size, 0);
  const mime = rec.mimeType || camState.chosenMime || 'video/webm';
  const activeSec = (typeof rec._activeMs === 'number') ? rec._activeMs / 1000 : dur;
  if(dur < 0.4 || size === 0){
    logEvent('CAM', `motion end → discarded — clip too short (${dur.toFixed(1)} s < 0.4 s)`);
    return;
  }
  if(activeSec < 0.35){
    logEvent('CAM', `motion end → discarded — clip too short (${activeSec.toFixed(1)} s motion < 0.4 s)`);
    return;
  }
  const blob = new Blob(rec._chunks, { type: mime });
  const id = 'video-' + String(++videoSeq).padStart(3, '0');
  const startWall = rec._startWall;
  const endWall = startWall + Math.round(dur * 1000);
  const blobUrl = URL.createObjectURL(blob);
  const clip = {
    id, kind: 'video',
    startedAt: new Date(startWall).toISOString(),
    endedAt: new Date(endWall).toISOString(),
    duration: +dur.toFixed(2), size: blob.size, blobUrl,
    mime: blob.type, startMs: startWall, endMs: endWall, thumb: null
  };
  addClip(clip);
  makeVideoThumb(clip);
  const saved = `clip saved ${id} (${dur.toFixed(1)} s, ${fmtBytes(blob.size)})${rec._split ? ' [15 s split]' : ''}`;
  if(rec._split) logEvent('CAM', saved);
  else logEvent('CAM', `motion end → ${saved}`);
}

function makeVideoThumb(clip){
  const v = document.createElement('video');
  v.muted = true;
  v.playsInline = true;
  v.preload = 'auto';
  v.src = clip.blobUrl;
  let done = false;
  const cleanup = () => {
    if(done) return;
    done = true;
    try { v.removeAttribute('src'); v.load(); } catch(err){}
    try { v.remove(); } catch(err){}
  };
  const capture = () => {
    if(done) return;
    try {
      const c = document.createElement('canvas');
      c.width = 128; c.height = 96;
      const cx = c.getContext('2d');
      const vw = v.videoWidth || 128, vh = v.videoHeight || 96;
      const s = Math.max(c.width / vw, c.height / vh);
      const sw = c.width / s, sh = c.height / s;
      cx.drawImage(v, (vw - sw) / 2, (vh - sh) / 2, sw, sh, 0, 0, c.width, c.height);
      clip.thumb = c.toDataURL('image/jpeg', 0.72);
      updateClipThumb(clip);
    } catch(err){}
    cleanup();
  };
  v.addEventListener('loadeddata', () => {
    try { v.currentTime = Math.min(0.1, Math.max(0.01, (isFinite(v.duration) ? v.duration : 1) * 0.05)); }
    catch(err){ capture(); }
  });
  v.addEventListener('seeked', capture);
  v.addEventListener('error', cleanup);
  setTimeout(() => {
    if(!done && v.readyState >= 2) capture();
    else cleanup();
  }, 1600);
  try { v.load(); } catch(err){}
}

async function handleCamToggle(){
  if(camState.busy) return;
  markDeliberateInput();
  if(camState.on){
    disableCam('user');
    return;
  }
  if(!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== 'function'){
    showError('Camera is unavailable: this browser does not support getUserMedia, or the page is not in a secure context (use HTTPS or localhost).');
    logEvent('ERROR', 'camera unavailable — getUserMedia unsupported or insecure context');
    return;
  }
  camState.busy = true;
  camToggle.disabled = true;
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: 'user' },
      audio: false
    });
    camState.stream = stream;
    camState.on = true;
    stream.getVideoTracks().forEach(t => {
      t.addEventListener('ended', () => {
        if(camState.on && camState.stream === stream){
          logEvent('ERROR', 'camera track ended unexpectedly');
          disableCam('ended');
        }
      });
    });
    camVideo.srcObject = stream;
    camPip.hidden = false;
    camVideo.play().catch(() => {});
    camState.chosenMime = pickVideoMime();
    camState.score = 0;
    camState.motionActive = false;
    camState.highStreak = 0;
    camState.lowSince = 0;
    camState.frameTimes = [];
    camState.fps = 0;
    camState.rec = null;
    camState.activeMs = 0;
    camState.lastFrameAt = 0;
    camState.suspendedForPlayback = !!playbackActive;
    prevGray = null;
    clearInterval(camState.timer);
    camState.timer = setInterval(analyzeMotionFrame, 70); // ~14.3 fps
    updateCamUI();
    updateMotionHud();
    updateMotionScoreUI();
    clearError();
    logEvent('CAM', `on — stream live, MIME ${camState.chosenMime || 'default'}`);
    if(typeof window.MediaRecorder === 'undefined'){
      showError('MediaRecorder is unavailable in this browser — camera preview and motion detection work, but automatic video clipping is disabled.');
    }
  } catch(err){
    const info = describeMediaError(err, 'camera');
    showError(info.msg);
    const cat = (info.name === 'NotAllowedError' || info.name === 'PermissionDeniedError' || info.name === 'SecurityError') ? 'PERM' : 'ERROR';
    logEvent(cat, `camera: ${info.short}`);
    disableCam('error', true);
  } finally {
    camState.busy = false;
    camToggle.disabled = false;
    updateCamUI();
  }
}

function disableCam(reason, silent){
  clearInterval(camState.timer);
  camState.timer = null;
  if(camState.rec || camState.motionActive) cancelCamRecording();
  const wasOn = camState.on;
  const stream = camState.stream;
  camState.on = false;
  camState.stream = null;
  camState.score = 0;
  camState.fps = 0;
  camState.frameTimes = [];
  camState.motionActive = false;
  camState.highStreak = 0;
  camState.lowSince = 0;
  camState.activeMs = 0;
  camState.lastFrameAt = 0;
  camState.suspendedForPlayback = false;
  prevGray = null;
  try { camVideo.pause(); } catch(err){}
  camVideo.srcObject = null;
  camPip.hidden = true;
  if(stream){ try { stream.getTracks().forEach(t => t.stop()); } catch(err){} }
  updateCamUI();
  updateMotionHud();
  updateMotionScoreUI();
  if(!silent && wasOn && reason !== 'error'){
    logEvent('CAM', `off — camera released (${reason || 'user'})`);
  }
}

/* ───────────────────────── clip library ───────────────────────── */
const clips = [];
let audioSeq = 0;
let videoSeq = 0;
let totalBytes = 0;
const MAX_CLIPS = 50;
const MAX_BYTES = 200 * 1024 * 1024;

function updateClipSummary(){
  clipSummary.textContent = `${clips.length} ${clips.length === 1 ? 'clip' : 'clips'} · ${fmtBytes(totalBytes)}`;
  clearAllBtn.disabled = clips.length === 0;
  if(clipEmptyEl) clipEmptyEl.hidden = clips.length !== 0;
  diagClips.textContent = `${clips.length} ${clips.length === 1 ? 'clip' : 'clips'} · ${fmtBytes(totalBytes)} (cap 50 / 200 MB)`;
}

function updateClipThumb(clip){
  const row = clipList.querySelector(`.clip-row[data-id="${clip.id}"]`);
  if(!row || !clip.thumb) return;
  const box = row.querySelector('.clip-thumb');
  if(!box) return;
  box.textContent = '';
  const img = document.createElement('img');
  img.alt = `Thumbnail for video clip ${clip.id}`;
  img.src = clip.thumb;
  box.appendChild(img);
}

function renderClipRow(clip){
  const row = document.createElement('div');
  row.className = 'clip-row';
  row.dataset.id = clip.id;
  const thumb = document.createElement('div');
  thumb.className = 'clip-thumb';
  if(clip.thumb){
    const img = document.createElement('img');
    img.alt = `Thumbnail for video clip ${clip.id}`;
    img.src = clip.thumb;
    thumb.appendChild(img);
  } else {
    thumb.textContent = clip.kind === 'video' ? '▶' : '♪';
  }
  const info = document.createElement('div');
  info.className = 'clip-info';
  const title = document.createElement('div');
  title.className = 'clip-title';
  const badge = document.createElement('span');
  badge.className = 'badge ' + clip.kind;
  badge.textContent = clip.kind === 'audio' ? 'AUDIO' : 'VIDEO';
  const idEl = document.createElement('span');
  idEl.className = 'clip-id';
  idEl.textContent = clip.id;
  title.append(badge, idEl);
  const meta = document.createElement('div');
  meta.className = 'clip-meta';
  meta.textContent = `${clip.duration.toFixed(1)} s · ${localHMS(new Date(clip.startMs))} · ${fmtBytes(clip.size)}`;
  info.append(title, meta);
  const actions = document.createElement('div');
  actions.className = 'clip-actions';
  const playBtn = document.createElement('button');
  playBtn.type = 'button';
  playBtn.className = 'play-clip';
  playBtn.textContent = 'Play';
  playBtn.setAttribute('aria-label', `Play ${clip.kind} clip ${clip.id}`);
  playBtn.addEventListener('click', () => {
    markDeliberateInput();
    ensureAudio();
    openPlayer(clip);
  });
  const delBtn = document.createElement('button');
  delBtn.type = 'button';
  delBtn.className = 'del-clip';
  delBtn.textContent = 'Delete';
  delBtn.setAttribute('aria-label', `Delete ${clip.kind} clip ${clip.id}`);
  delBtn.addEventListener('click', () => deleteClip(clip.id));
  actions.append(playBtn, delBtn);
  row.append(thumb, info, actions);
  clipList.appendChild(row);
}

function addClip(clip){
  clips.push(clip);
  totalBytes += clip.size;
  renderClipRow(clip);
  while((clips.length > MAX_CLIPS || totalBytes > MAX_BYTES) && clips.length > 0){
    const old = clips.shift();
    totalBytes -= old.size;
    if(totalBytes < 0) totalBytes = 0;
    if(playbackClip && playbackClip.id === old.id) finishPlayback('close');
    if(old.blobUrl){ try { URL.revokeObjectURL(old.blobUrl); } catch(err){} }
    const row = clipList.querySelector(`.clip-row[data-id="${old.id}"]`);
    if(row) row.remove();
    logEvent('CLIP', `evicted ${old.id} — cap reached (${MAX_CLIPS} clips / 200 MB)`);
  }
  updateClipSummary();
}

function deleteClip(id){
  markDeliberateInput();
  const idx = clips.findIndex(c => c.id === id);
  if(idx < 0) return;
  const clip = clips[idx];
  if(playbackClip && playbackClip.id === id) finishPlayback('close');
  clips.splice(idx, 1);
  totalBytes -= clip.size;
  if(totalBytes < 0) totalBytes = 0;
  if(clip.blobUrl){ try { URL.revokeObjectURL(clip.blobUrl); } catch(err){} }
  const row = clipList.querySelector(`.clip-row[data-id="${id}"]`);
  if(row) row.remove();
  updateClipSummary();
  logEvent('CLIP', `deleted ${id} (${fmtBytes(clip.size)})`);
}

function clearAllClips(){
  markDeliberateInput();
  if(playbackActive) finishPlayback('close');
  const n = clips.length;
  for(const c of clips){
    if(c.blobUrl){ try { URL.revokeObjectURL(c.blobUrl); } catch(err){} }
  }
  clips.length = 0;
  totalBytes = 0;
  clipList.querySelectorAll('.clip-row').forEach(r => r.remove());
  updateClipSummary();
  logEvent('CLIP', `cleared all — ${n} ${n === 1 ? 'clip' : 'clips'} removed`);
}

/* ───────────────────────── playback + virtual pause ───────────────────────── */
let playbackActive = false;
let playbackClip = null;
let playerMedia = null;
let seekDragging = false;

function stopMediaElement(m){
  if(!m) return;
  try { m.pause(); } catch(err){}
  try { m.currentTime = 0; } catch(err){}
  try { m.removeAttribute('src'); m.load(); } catch(err){}
}

function updatePlayerPlayLabel(){
  if(!playbackActive || !playerMedia){ playerPlay.textContent = 'Play'; return; }
  playerPlay.textContent = (!playerMedia.paused && !playerMedia.ended) ? 'Pause' : 'Play';
}

function onPlayerTime(){
  if(!playerMedia) return;
  const curT = playerMedia.currentTime || 0;
  const dur = (isFinite(playerMedia.duration) && playerMedia.duration > 0)
    ? playerMedia.duration
    : (playbackClip ? playbackClip.duration : 0);
  if(!seekDragging) playerSeek.value = dur ? String(Math.round(curT / dur * 1000)) : '0';
  playerTime.textContent = `${fmtDur(curT)} / ${fmtDur(dur)}`;
}

function openPlayer(clip){
  if(!clip) return;
  if(playbackActive) finishPlayback('close');
  closePicker();
  closeDrawer();
  drawerToggle.disabled = true;
  playbackClip = clip;
  playbackActive = true;
  suspendLiveCapture();
  playerTitle.textContent = `Playback — ${clip.kind === 'audio' ? 'Audio' : 'Video'} ${clip.id}`;
  playerMeta.textContent = `${clip.kind.toUpperCase()} · ${clip.id} · ${clip.duration.toFixed(1)} s · started ${localHMS(new Date(clip.startMs))} · ${fmtBytes(clip.size)} · ${clip.mime || 'unknown type'}`;
  playerSeek.value = '0';
  playerTime.textContent = `0:00 / ${fmtDur(clip.duration)}`;
  stopMediaElement(playerVideo);
  stopMediaElement(playerAudio);
  playerVideo.hidden = true;
  playerAudioArt.hidden = true;
  if(clip.kind === 'video'){
    playerMedia = playerVideo;
    playerVideo.hidden = false;
    playerVideo.src = clip.blobUrl;
    try { playerVideo.load(); } catch(err){}
  } else {
    playerMedia = playerAudio;
    playerAudioArt.hidden = false;
    playerAudioArt.textContent = `♪ Audio clip ${clip.id} — ${clip.duration.toFixed(1)} s`;
    playerAudio.src = clip.blobUrl;
    try { playerAudio.load(); } catch(err){}
  }
  playbackOverlay.hidden = false;
  pausedBadge.hidden = false;
  stageEl.classList.add('live-paused');
  openInterval('playback', perfNow());
  logEvent('PLAYBACK', `start ${clip.id} — live capture paused`);
  const p = playerMedia.play();
  if(p && typeof p.catch === 'function'){
    p.catch(err => { logEvent('ERROR', `playback failed to start: ${err.name || err.message}`); });
  }
  updatePlayerPlayLabel();
  try { playerClose.focus({ preventScroll: true }); } catch(err){}
}

function suspendLiveCapture(){
  stopBabble(true);
  // microphone: cancel any active clip silently, disconnect analyser path, keep stream live
  if(vad.rec){ cancelMicRecording('playback'); }
  vad.speechActive = false;
  vad.highSince = 0;
  vad.lowSince = 0;
  closeInterval('speech', perfNow());
  if(micState.source){
    try { micState.source.disconnect(); } catch(err){}
    micState.suspendedForPlayback = true;
  }
  if(micState.on){
    micMeterFill.style.width = '0%';
    micMeterVal.textContent = 'paused';
  }
  // camera: cancel active clip silently, stop detection, keep stream/preview live
  if(camState.rec || camState.motionActive){ cancelCamRecording(); }
  camState.motionActive = false;
  camState.highStreak = 0;
  camState.lowSince = 0;
  camState.activeMs = 0;
  camState.lastFrameAt = 0;
  camState.suspendedForPlayback = camState.on;
  prevGray = null;
  updateMotionHud();
  updateMotionScoreUI();
  updateMicHud();
}

function resumeLiveCapture(){
  // microphone: reconnect analyser only if still on
  if(micState.on && micState.source && micState.analyser){
    try { micState.source.connect(micState.analyser); } catch(err){}
    vad.speechActive = false;
    vad.highSince = 0;
    vad.lowSince = 0;
    vad.voicedMs = 0;
    vad.guardUntil = perfNow() + 280;
    vad.lastTickAt = 0;
    vad.calibrating = false;
    vad.calibSamples = [];
  }
  micState.suspendedForPlayback = false;
  // camera: detection picks up next tick on the still-live stream
  if(camState.on){
    camState.motionActive = false;
    camState.highStreak = 0;
    camState.lowSince = 0;
    camState.activeMs = 0;
    camState.lastFrameAt = 0;
    camState.frameTimes = [];
    camState.fps = 0;
    prevGray = null;
  }
  camState.suspendedForPlayback = false;
  updateMicUI();
  updateCamUI();
  updateMotionHud();
  updateMotionScoreUI();
}

function finishPlayback(reason){
  if(!playbackActive) return;
  playbackActive = false;
  drawerToggle.disabled = false;
  if(playerMedia){
    try { playerMedia.pause(); } catch(err){}
  }
  stopMediaElement(playerMedia);
  playerMedia = null;
  playbackOverlay.hidden = true;
  pausedBadge.hidden = true;
  stageEl.classList.remove('live-paused');
  closeInterval('playback', perfNow());
  playbackClip = null;
  resumeLiveCapture();
  logEvent('PLAYBACK', 'end — live capture resumed');
}

playerPlay.addEventListener('click', () => {
  if(!playbackActive || !playerMedia) return;
  ensureAudio();
  if(playerMedia.paused || playerMedia.ended){
    const p = playerMedia.play();
    if(p && p.catch) p.catch(() => {});
    logEvent('PLAYBACK', `resume ${playbackClip ? playbackClip.id : ''}`);
  } else {
    playerMedia.pause();
    logEvent('PLAYBACK', `pause ${playbackClip ? playbackClip.id : ''}`);
  }
  updatePlayerPlayLabel();
});
playerStop.addEventListener('click', () => {
  markDeliberateInput();
  finishPlayback('stop');
});
playerClose.addEventListener('click', () => {
  markDeliberateInput();
  finishPlayback('close');
});
playerSeek.addEventListener('input', () => {
  if(!playerMedia || !playbackClip) return;
  const dur = (isFinite(playerMedia.duration) && playerMedia.duration > 0) ? playerMedia.duration : playbackClip.duration;
  if(dur > 0){
    const t = (Number(playerSeek.value) / 1000) * dur;
    try { playerMedia.currentTime = clamp(t, 0, dur); } catch(err){}
    playerTime.textContent = `${fmtDur(playerMedia.currentTime || 0)} / ${fmtDur(dur)}`;
  }
});
playerSeek.addEventListener('pointerdown', () => { seekDragging = true; });
window.addEventListener('pointerup', () => { seekDragging = false; });
playerSeek.addEventListener('change', () => { seekDragging = false; });

[playerVideo, playerAudio].forEach(m => {
  m.addEventListener('timeupdate', onPlayerTime);
  m.addEventListener('loadedmetadata', onPlayerTime);
  m.addEventListener('durationchange', onPlayerTime);
  m.addEventListener('play', updatePlayerPlayLabel);
  m.addEventListener('pause', updatePlayerPlayLabel);
  m.addEventListener('ended', () => {
    if(playbackActive && playerMedia === m) finishPlayback('ended');
  });
  m.addEventListener('error', () => {
    if(playbackActive && playerMedia === m){
      logEvent('ERROR', 'clip playback error');
      finishPlayback('error');
    }
  });
});

/* ───────────────────────── accelerometer ───────────────────────── */
const motion = {
  status: 'unavailable', detail: 'tap Enable motion to start', listening: false, requesting: false,
  timedOut: false, lastError: null, x: null, y: null, z: null, lastEventAt: 0, timeoutTimer: null
};
const tiltInput = { x: 0, y: 0 };
const tiltSpring = { x: 0, y: 0, vx: 0, vy: 0 };
// Accelerometer-driven inertia wobble for the floating eyes (anchored spring at 0).
const inertiaSpring = { x: 0, y: 0, vx: 0, vy: 0 };
const inertiaTarget = { x: 0, y: 0 };
const inertiaDrive = { x: 0, y: 0 };
let accelMagSmooth = 0;
let accelBounce = 0;
let shakeSamples = [];
let lastShakeAt = -1e9;
let gravityLP = null;

function updateMotionButtonUI(){
  if(!motionBtn || !motionBtnLabel) return;
  const unsupported = (typeof window.DeviceMotionEvent === 'undefined');
  const enabled = motion.status === 'live' || (motion.listening && !motion.timedOut && motion.status !== 'denied');
  motionBtn.setAttribute('aria-pressed', String(enabled));
  motionBtn.setAttribute('aria-busy', String(!!motion.requesting));
  let label, aria;
  if(motion.requesting){
    label = 'Requesting…';
    aria = 'Requesting motion sensor permission';
  } else if(motion.status === 'live'){
    label = 'Motion live';
    aria = 'Motion sensors live';
  } else if(motion.status === 'denied'){
    label = 'Retry motion';
    aria = 'Retry enabling motion sensors; permission was denied';
  } else if(motion.timedOut){
    label = 'Retry motion';
    aria = 'Retry enabling motion sensors; no motion events arrived';
  } else if(motion.lastError && motion.lastError.kind === 'threw'){
    label = 'Retry motion';
    aria = 'Retry enabling motion sensors; the permission request failed';
  } else if(motion.listening){
    label = 'Motion on';
    aria = 'Motion sensors enabled, waiting for motion events';
  } else if(unsupported){
    label = 'Motion unavailable';
    aria = 'Motion sensors unavailable in this browser';
  } else {
    label = 'Enable motion';
    aria = 'Enable motion sensors for tilt and shake';
  }
  motionBtnLabel.textContent = label;
  motionBtn.setAttribute('aria-label', aria);
  motionBtn.classList.toggle('on', enabled);
}

function updateAccelUI(){
  hudAccel.innerHTML = `Accel: <b>${motion.status}</b>`;
  updateMotionButtonUI();
  if(diagAccel){
    diagAccel.textContent = `${motion.status} · x ${fmtNum(motion.x)} / y ${fmtNum(motion.y)} / z ${fmtNum(motion.z)}${motion.detail ? ' · ' + motion.detail : ''}`;
  }
  if((motion.status === 'live' || motion.listening) && motionHint){
    motionHint.hidden = true;
  }
}

function initAccel(){
  motion.status = 'unavailable';
  motion.listening = false;
  motion.requesting = false;
  motion.timedOut = false;
  motion.lastError = null;
  if(typeof window.DeviceMotionEvent === 'undefined'){
    motion.detail = 'DeviceMotionEvent API not supported';
  } else if(!window.isSecureContext){
    motion.detail = 'insecure context — motion requires HTTPS or localhost';
  } else {
    motion.detail = 'tap Enable motion to request tilt & shake';
  }
  updateAccelUI();
}

function stepInertiaSpring(dt, drive){
  const k = 120, c = 10.5;
  const gain = reduceMotion ? 420 : 1400; // px/s² per unit normalized acceleration
  const maxX = reduceMotion ? 11 : 40, maxY = reduceMotion ? 9 : 34;
  const vmax = reduceMotion ? 240 : 820;
  const steps = Math.max(1, Math.ceil(dt / 0.012));
  const h = dt / steps;
  for(let i = 0; i < steps; i++){
    const ax = drive.x * gain - inertiaSpring.x * k - inertiaSpring.vx * c;
    const ay = drive.y * gain - inertiaSpring.y * k - inertiaSpring.vy * c;
    inertiaSpring.vx = clamp(inertiaSpring.vx + ax * h, -vmax, vmax);
    inertiaSpring.vy = clamp(inertiaSpring.vy + ay * h, -vmax, vmax);
    inertiaSpring.x += inertiaSpring.vx * h;
    inertiaSpring.y += inertiaSpring.vy * h;
    // hard clamp so the eyes can never fly off-canvas
    if(inertiaSpring.x > maxX){ inertiaSpring.x = maxX; if(inertiaSpring.vx > 0) inertiaSpring.vx = 0; }
    else if(inertiaSpring.x < -maxX){ inertiaSpring.x = -maxX; if(inertiaSpring.vx < 0) inertiaSpring.vx = 0; }
    if(inertiaSpring.y > maxY){ inertiaSpring.y = maxY; if(inertiaSpring.vy > 0) inertiaSpring.vy = 0; }
    else if(inertiaSpring.y < -maxY){ inertiaSpring.y = -maxY; if(inertiaSpring.vy < 0) inertiaSpring.vy = 0; }
  }
}

let motionHintTimer = null;

function showMotionHint(){
  if(!motionHint) return;
  const enabled = motion.status === 'live' || (motion.listening && !motion.timedOut && motion.status !== 'denied');
  if(enabled) return;
  if(typeof window.DeviceMotionEvent === 'undefined'){
    motionHint.textContent = 'Motion sensors are unavailable in this browser';
  } else {
    const btn = (motionBtnLabel && motionBtnLabel.textContent) ? motionBtnLabel.textContent : 'Enable motion';
    if(motion.status === 'denied'){
      motionHint.textContent = `Motion not active — tap “${btn}” above after allowing Motion & Orientation Access`;
    } else if(motion.timedOut){
      motionHint.textContent = `No motion events yet — tap “${btn}” above to retry`;
    } else if(motion.lastError && motion.lastError.kind === 'threw'){
      motionHint.textContent = `Motion request failed — tap “${btn}” above to retry`;
    } else {
      motionHint.textContent = `Tap “${btn}” above for tilt, shake & inertial wobble`;
    }
  }
  motionHint.hidden = false;
  if(motionBtn){
    motionBtn.classList.remove('nudge');
    void motionBtn.offsetWidth; // restart the subtle pulse
    motionBtn.classList.add('nudge');
  }
  clearTimeout(motionHintTimer);
  motionHintTimer = setTimeout(() => {
    if(motionHint) motionHint.hidden = true;
    if(motionBtn) motionBtn.classList.remove('nudge');
  }, 3200);
}

function clearMotionTimeout(){
  clearTimeout(motion.timeoutTimer);
  motion.timeoutTimer = null;
}

function detachMotionListener(){
  clearMotionTimeout();
  if(motion.listening){
    try { window.removeEventListener('devicemotion', onDeviceMotion); } catch(err){}
  }
  motion.listening = false;
}

function handleMotionDenied(res){
  motion.requesting = false;
  const returned = (res === undefined || res === null || res === '') ? 'denied' : String(res);
  detachMotionListener();
  motion.status = 'denied';
  motion.timedOut = false;
  motion.detail = `permission denied — requestPermission() returned "${returned}" (NotAllowedError)`;
  motion.lastError = { kind: 'denied', name: 'NotAllowedError', message: `requestPermission() returned "${returned}"` };
  updateAccelUI();
  logEvent('SENSOR', `accelerometer permission denied — requestPermission() returned "${returned}" (NotAllowedError)`);
  showError(`Motion permission denied (NotAllowedError — requestPermission() returned "${returned}"). Allow Motion & Orientation Access or reset site permissions, then tap Retry motion.`);
}

function handleMotionRequestError(err){
  motion.requesting = false;
  const name = (err && err.name) ? String(err.name) : 'Error';
  const message = (err && err.message) ? String(err.message) : String(err);
  detachMotionListener();
  motion.timedOut = false;
  const isDeniedName = (name === 'NotAllowedError' || name === 'PermissionDeniedError');
  motion.status = isDeniedName ? 'denied' : 'unavailable';
  motion.detail = `requestPermission() threw ${name}: ${message}`;
  motion.lastError = { kind: 'threw', name, message };
  updateAccelUI();
  logEvent('SENSOR', `accelerometer request error — ${name}: ${message}`);
  showError(`Motion permission request failed (${name}: ${message}). Tap Retry motion to try again.`);
}

function attachMotionListener(origin){
  clearMotionTimeout();
  if(!motion.listening){
    window.addEventListener('devicemotion', onDeviceMotion, { passive: true });
    motion.listening = true;
  }
  motion.requesting = false;
  motion.timedOut = false;
  motion.lastError = null;
  motion.status = 'unavailable';
  motion.detail = origin === 'granted'
    ? 'permission granted — waiting for motion events'
    : 'devicemotion listener attached — waiting for motion events';
  motion.lastEventAt = 0;
  updateAccelUI();
  clearError();
  logEvent('SENSOR', `accelerometer ${origin === 'granted' ? 'permission granted' : 'listener attached'} — waiting for motion events`);
  motion.timeoutTimer = setTimeout(() => {
    motion.timeoutTimer = null;
    if(motion.status === 'live') return;
    motion.timedOut = true;
    motion.status = 'unavailable';
    motion.detail = origin === 'granted'
      ? 'no motion events received after permission granted'
      : 'no motion events received after listener attached';
    motion.lastError = { kind: 'no-events', name: 'NoMotionEvents', message: motion.detail };
    updateAccelUI();
    logEvent('SENSOR', `accelerometer unavailable — ${motion.detail}`);
    showError(`Motion sensors are enabled, but no motion events arrived (${motion.detail}). On a phone check Motion & Orientation Access and tap Retry motion; on a desktop this is normal.`);
  }, 2600);
}

function onMotionButtonClick(){
  markDeliberateInput();
  if(motion.requesting) return;
  if(!window.isSecureContext){
    motion.status = 'unavailable';
    motion.timedOut = false;
    motion.listening = false;
    motion.detail = 'insecure context — motion requires HTTPS or localhost';
    motion.lastError = { kind: 'insecure', name: 'SecurityError', message: motion.detail };
    updateAccelUI();
    logEvent('SENSOR', 'accelerometer unavailable — insecure context (HTTPS or localhost required)');
    showError('Motion permission requires a secure context: open this page over HTTPS or localhost (current origin is insecure).');
    return;
  }
  if(typeof window.DeviceMotionEvent === 'undefined'){
    motion.status = 'unavailable';
    motion.timedOut = false;
    motion.listening = false;
    motion.detail = 'DeviceMotionEvent API not supported';
    motion.lastError = { kind: 'unsupported', name: 'NotSupportedError', message: motion.detail };
    updateAccelUI();
    logEvent('SENSOR', 'accelerometer unavailable — DeviceMotionEvent API not supported');
    showError('Motion sensors are not available: DeviceMotionEvent is missing in this browser.');
    return;
  }
  const DME = window.DeviceMotionEvent;
  if(typeof DME.requestPermission === 'function'){
    // IMPORTANT: call synchronously inside this click handler, before any promise/await.
    let permResult;
    motion.requesting = true;
    try {
      permResult = DME.requestPermission();
    } catch(err){
      handleMotionRequestError(err);
      return;
    }
    updateMotionButtonUI();
    Promise.resolve(permResult).then(res => {
      if(res === 'granted'){
        attachMotionListener('granted');
      } else {
        handleMotionDenied(res);
      }
    }).catch(err => {
      handleMotionRequestError(err);
    });
  } else {
    attachMotionListener('listener');
  }
}

function onDeviceMotion(e){
  const accG = e.accelerationIncludingGravity;
  const accL = e.acceleration;
  const hasG = !!(accG && typeof accG.x === 'number' && typeof accG.y === 'number' && typeof accG.z === 'number');
  const hasL = !!(accL && typeof accL.x === 'number' && typeof accL.y === 'number' && typeof accL.z === 'number');
  if(!hasG && !hasL) return; // never fake sensor data
  const now = perfNow();
  const oldTiltX = tiltInput.x, oldTiltY = tiltInput.y;
  const gx = hasG ? accG.x : 0, gy = hasG ? accG.y : 0, gz = hasG ? accG.z : 0;
  if(hasG){
    motion.x = gx; motion.y = gy; motion.z = gz;
    let inX, inY;
    if(typeof e.gamma === 'number' && isFinite(e.gamma)) inX = clamp(e.gamma / 40, -1, 1);
    else inX = clamp(gx / 6, -1, 1);
    if(typeof e.beta === 'number' && isFinite(e.beta)) inY = clamp(e.beta / 50, -1, 1);
    else inY = clamp(gy / 6, -1, 1);
    tiltInput.x = inX;
    tiltInput.y = inY;
  } else {
    motion.x = accL.x; motion.y = accL.y; motion.z = accL.z;
  }
  motion.lastEventAt = now;
  if(motion.status !== 'live'){
    motion.status = 'live';
    motion.detail = '';
    motion.timedOut = false;
    motion.lastError = null;
    motion.listening = true;
    motion.requesting = false;
    clearMotionTimeout();
    updateAccelUI();
    clearError();
    logEvent('SENSOR', 'accelerometer live');
  }
  let lx = 0, ly = 0, lz = 0;
  if(hasL){
    lx = accL.x || 0; ly = accL.y || 0; lz = accL.z || 0;
  } else {
    if(!gravityLP) gravityLP = { x: gx, y: gy, z: gz };
    else {
      gravityLP.x = gravityLP.x * 0.9 + gx * 0.1;
      gravityLP.y = gravityLP.y * 0.9 + gy * 0.1;
      gravityLP.z = gravityLP.z * 0.9 + gz * 0.1;
    }
    lx = gx - gravityLP.x; ly = gy - gravityLP.y; lz = gz - gravityLP.z;
  }
  const mag = Math.sqrt(lx * lx + ly * ly + lz * lz);
  accelMagSmooth += (mag - accelMagSmooth) * 0.25;
  // Inertial drive: linear acceleration (and quick tilt changes) push the eyes
  // opposite to the device acceleration; the anchored spring later settles them back to center.
  const tiltDX = tiltInput.x - oldTiltX;
  const tiltDY = tiltInput.y - oldTiltY;
  inertiaTarget.x = clamp((-lx / 14) + (-tiltDX * 2.6), -1.6, 1.6);
  inertiaTarget.y = clamp((-ly / 14) + (-tiltDY * 2.6), -1.6, 1.6);
  if(mag > 9.5){
    const ax = Math.abs(lx), ay = Math.abs(ly), az = Math.abs(lz);
    let v;
    if(ax >= ay && ax >= az) v = lx;
    else if(ay >= az) v = ly;
    else v = lz;
    const s = v >= 0 ? 1 : -1;
    const last = shakeSamples[shakeSamples.length - 1];
    if(!last || now - last.t > 25) shakeSamples.push({ t: now, s });
    while(shakeSamples.length && now - shakeSamples[0].t > 650) shakeSamples.shift();
    const comp = [];
    for(const smp of shakeSamples){
      if(!comp.length || comp[comp.length - 1].s !== smp.s) comp.push(smp);
    }
    const reversals = comp.length - 1;
    if(comp.length >= 3 && (now - comp[0].t) <= 650 && reversals >= 2 && (now - lastShakeAt) > 2200){
      lastShakeAt = now;
      shakeSamples = [];
      triggerGesture('shake', 'dizzy', 4000);
    }
  } else if(shakeSamples.length && now - shakeSamples[shakeSamples.length - 1].t > 650){
    shakeSamples = [];
  }
}

/* ───────────────────────── gestures (stage pointer recognizer) ───────────────────────── */
const pointers = new Map();
let single = null;
let longPressTimer = null;
let pendingTapTimer = null;
let lastTap = { t: 0, x: 0, y: 0 };
let pinch = { active: false, startDist: 0, fired: false };
let suppressGestures = false;

const TAP_MOVE = 14;
const TAP_MAX_TIME = 500;
const DOUBLE_WINDOW = 340;
const SINGLE_TAP_DELAY = 360;
const LONG_PRESS_MS = 600;
const SWIPE_MIN = 56;
const SWIPE_MAX_TIME = 3000;
const CIRCLE_MIN_SWEEP = Math.PI * 1.5;
const CIRCLE_MAX_TIME = 3500;

function anyOverlayOpen(){
  return !drawer.hidden || !pickerSheet.hidden || !playbackOverlay.hidden;
}

function updatePointerGaze(e){
  const r = stageEl.getBoundingClientRect();
  if(!r.width || !r.height) return;
  const nx = ((e.clientX - r.left) / r.width) * 2 - 1;
  const ny = ((e.clientY - r.top) / r.height) * 2 - 1;
  pointerTarget.x = clamp(nx, -1, 1);
  pointerTarget.y = clamp(ny, -1, 1);
}

function onStagePointerDown(e){
  if(anyOverlayOpen()) return;
  if(e.pointerType === 'mouse' && e.button !== 0) return;
  ensureAudio();
  if(!(motion.status === 'live' || (motion.listening && !motion.timedOut && motion.status !== 'denied'))){
    showMotionHint();
  }
  updatePointerGaze(e);
  try { stageEl.setPointerCapture(e.pointerId); } catch(err){}
  const now = perfNow();
  const pid = e.pointerId;
  pointers.set(pid, {
    x: e.clientX, y: e.clientY, startX: e.clientX, startY: e.clientY, startT: now, moved: false
  });
  if(pointers.size === 1){
    if(!suppressGestures){
      single = {
        id: pid, longPressed: false, circularDone: false,
        sweep: 0, sweepStartT: 0, sweepLastT: 0, lastAngle: null, points: 0
      };
      clearTimeout(longPressTimer);
      longPressTimer = setTimeout(() => {
        longPressTimer = null;
        if(single && single.id === pid && pointers.size === 1 && !suppressGestures){
          const p = pointers.get(pid);
          if(p){
            const dx = p.x - p.startX, dy = p.y - p.startY;
            if(Math.hypot(dx, dy) <= 14 && !single.circularDone && !single.longPressed){
              single.longPressed = true;
              triggerGesture('long-press', 'grumpy');
            }
          }
        }
      }, LONG_PRESS_MS);
    }
  } else if(pointers.size === 2){
    clearTimeout(longPressTimer);
    longPressTimer = null;
    if(pendingTapTimer){ clearTimeout(pendingTapTimer); pendingTapTimer = null; }
    single = null;
    suppressGestures = true;
    const pts = [...pointers.values()];
    pinch = {
      active: true,
      startDist: Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1,
      fired: false
    };
  }
}

function onStagePointerMove(e){
  if(anyOverlayOpen()) return;
  updatePointerGaze(e);
  const p = pointers.get(e.pointerId);
  if(!p) return;
  const now = perfNow();
  p.x = e.clientX; p.y = e.clientY;
  const dxs = p.x - p.startX, dys = p.y - p.startY;
  if(Math.hypot(dxs, dys) > 14) p.moved = true;

  if(single && single.id === e.pointerId && pointers.size === 1 && !suppressGestures){
    if(!single.longPressed && Math.hypot(dxs, dys) > 14){
      clearTimeout(longPressTimer);
      longPressTimer = null;
    }
    if(!single.longPressed && !single.circularDone){
      const r = stageEl.getBoundingClientRect();
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      const dist = Math.hypot(e.clientX - cx, e.clientY - cy);
      if(dist > 26){
        const ang = Math.atan2(e.clientY - cy, e.clientX - cx);
        if(single.lastAngle === null){
          single.lastAngle = ang;
          single.sweep = 0;
          single.sweepStartT = now;
          single.sweepLastT = now;
          single.points = 1;
        } else {
          if(now - single.sweepLastT > 700){
            single.sweep = 0;
            single.sweepStartT = now;
            single.points = 0;
            single.lastAngle = ang;
          } else {
            let delta = ang - single.lastAngle;
            while(delta > Math.PI) delta -= Math.PI * 2;
            while(delta < -Math.PI) delta += Math.PI * 2;
            if(Math.abs(delta) > 1.3){
              single.sweep = 0;
              single.sweepStartT = now;
              single.points = 0;
            } else {
              if(single.sweep !== 0 && Math.sign(delta) !== Math.sign(single.sweep) && Math.abs(delta) > 0.12){
                single.sweep = 0;
                single.sweepStartT = now;
                single.points = 0;
              }
              single.sweep += delta;
              single.points++;
              single.sweepLastT = now;
              if(Math.abs(single.sweep) >= CIRCLE_MIN_SWEEP && (now - single.sweepStartT) <= CIRCLE_MAX_TIME && single.points >= 8){
                single.circularDone = true;
                clearTimeout(longPressTimer);
                longPressTimer = null;
                triggerGesture('circular drag', 'curious');
              }
            }
            single.lastAngle = ang;
          }
        }
      } else {
        single.lastAngle = null;
      }
    }
  }

  if(pinch.active && pointers.size === 2){
    const pts = [...pointers.values()];
    const d = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
    if(!pinch.fired && pinch.startDist > 0){
      const ratio = d / pinch.startDist;
      if(ratio >= 1.28 || ratio <= 0.78){
        pinch.fired = true;
        triggerGesture(ratio > 1 ? 'pinch out' : 'pinch in', 'dizzy');
      }
    }
  }
}

function onStagePointerUp(e){
  const p = pointers.get(e.pointerId);
  if(!p) return;
  const now = perfNow();
  const wasSingle = !!(single && single.id === e.pointerId && pointers.size === 1);
  const dx = p.x - p.startX, dy = p.y - p.startY;
  const dist = Math.hypot(dx, dy);
  const dt = now - p.startT;
  pointers.delete(e.pointerId);
  try { stageEl.releasePointerCapture(e.pointerId); } catch(err){}

  if(wasSingle && single && single.id === e.pointerId){
    clearTimeout(longPressTimer);
    longPressTimer = null;
    if(e.type !== 'pointercancel' && !single.longPressed && !single.circularDone && !suppressGestures){
      if(dist >= SWIPE_MIN && dt <= SWIPE_MAX_TIME){
        let dir, emotion;
        if(Math.abs(dx) >= Math.abs(dy)){
          if(dx > 0){ dir = 'right'; emotion = 'proud'; }
          else { dir = 'left'; emotion = 'shy'; }
        } else {
          if(dy < 0){ dir = 'up'; emotion = 'excited'; }
          else { dir = 'down'; emotion = 'sleepy'; }
        }
        triggerGesture(`swipe ${dir}`, emotion);
      } else if(dist <= TAP_MOVE && dt <= TAP_MAX_TIME && !p.moved){
        const nowWall = Date.now();
        if(pendingTapTimer && (nowWall - lastTap.t) <= DOUBLE_WINDOW &&
           Math.hypot(p.startX - lastTap.x, p.startY - lastTap.y) <= 48){
          clearTimeout(pendingTapTimer);
          pendingTapTimer = null;
          lastTap.t = 0;
          triggerGesture('double-tap', 'surprised');
        } else {
          lastTap = { t: nowWall, x: p.startX, y: p.startY };
          clearTimeout(pendingTapTimer);
          pendingTapTimer = setTimeout(() => {
            pendingTapTimer = null;
            lastTap.t = 0;
            triggerGesture('tap', 'happy');
          }, SINGLE_TAP_DELAY);
        }
      }
    }
    single = null;
  }

  if(pointers.size === 0){
    clearTimeout(longPressTimer);
    longPressTimer = null;
    pinch.active = false;
    pinch.fired = false;
    suppressGestures = false;
  }
}

/* ───────────────────────── avatar state + render loop ───────────────────────── */
const pointerTarget = { x: 0, y: 0 };
const pointerSm = { x: 0, y: 0 };
const saccadeTarget = { x: 0, y: 0 };
const saccadeSm = { x: 0, y: 0 };
const ambientSm = { x: 0, y: 0 };

let blinkStart = 0;
let nextBlink = 0;
let blinkAmt = 0;
let nextSaccade = 0;
let nextFlick = 0;
let flick = { type: null, start: 0, dur: 1 };
let nextSelfTrigger = 0;
let lastFrameNow = 0;
let avatarTime = 0;
let idleLife = true;
let wasIdleLife = true;
let reduceMotion = false;

const mqReduce = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
function updateReduceMotion(){ reduceMotion = !!(mqReduce && mqReduce.matches); }
if(mqReduce){
  updateReduceMotion();
  if(typeof mqReduce.addEventListener === 'function') mqReduce.addEventListener('change', updateReduceMotion);
  else if(typeof mqReduce.addListener === 'function') mqReduce.addListener(updateReduceMotion);
}

function buildMouthPath(w, h, c, wob, phase){
  w = Math.max(6, w);
  h = Math.max(2, h);
  const N = 22;
  const top = [], bot = [];
  for(let i = 0; i <= N; i++){
    const u = -1 + (2 * i) / N;
    const x = u * w / 2;
    const env = Math.sqrt(Math.max(0, 1 - u * u));
    let yLine = c * 7 * (1 - u * u);
    if(wob > 0.01) yLine += wob * 4 * Math.sin(u * Math.PI * 3 + phase);
    const half = (h / 2) * env;
    top.push([x, yLine - half]);
    bot.push([x, yLine + half]);
  }
  let d = `M ${top[0][0].toFixed(1)} ${top[0][1].toFixed(1)} `;
  for(let i = 1; i < top.length; i++) d += `L ${top[i][0].toFixed(1)} ${top[i][1].toFixed(1)} `;
  for(let i = bot.length - 1; i >= 0; i--) d += `L ${bot[i][0].toFixed(1)} ${bot[i][1].toFixed(1)} `;
  return d + 'Z';
}

function stepSpring(axis, target, dt){
  const k = 120, d = 13;
  const steps = Math.max(1, Math.ceil(dt / 0.016));
  const h = dt / steps;
  const vKey = 'v' + axis;
  for(let i = 0; i < steps; i++){
    const a = (target - tiltSpring[axis]) * k - tiltSpring[vKey] * d;
    tiltSpring[vKey] += a * h;
    tiltSpring[axis] += tiltSpring[vKey] * h;
  }
}

function animate(now){
  requestAnimationFrame(animate);
  const dt = lastFrameNow ? clamp((now - lastFrameNow) / 1000, 0.001, 0.05) : 0.016;
  lastFrameNow = now;
  avatarTime += dt * (reduceMotion ? 0.55 : 1);
  const t = avatarTime;
  const motionScale = reduceMotion ? 0.32 : 1;

  // emotion hold expiry
  if(currentEmotion !== 'idle' && now >= emotionHoldUntil){
    setEmotion('idle', 'timeout');
  }
  if(ambientUntil && now >= ambientUntil){
    ambientEmotion = null;
    ambientUntil = 0;
    ambientLabel = '';
  }

  // idle life is active when there has been no deliberate input for ~5 s
  idleLife = (now - lastInputAt) > 5000;
  if(idleLife && !wasIdleLife){
    nextSaccade = now + rand(800, 2200);
    nextFlick = now + rand(3000, 6500);
    nextSelfTrigger = now + rand(6000, 10000);
  }
  wasIdleLife = idleLife;

  // target expression priority: explicit emotion > ambient sensor glance > idle
  let base;
  if(currentEmotion !== 'idle') base = EMOTION_PARAMS[currentEmotion];
  else if(ambientEmotion && now < ambientUntil) base = EMOTION_PARAMS[ambientEmotion] || EMOTION_PARAMS.idle;
  else base = EMOTION_PARAMS.idle;

  const canAmbient = currentEmotion === 'idle';
  const loud = (micState.on && !playbackActive && canAmbient)
    ? clamp((micState.level - (vad.floor + 8)) / 26, 0, 1)
    : 0;
  const eyeHExtra = loud * 0.08;
  const glowExtra = loud * 0.35;

  const smoothK = 1 - Math.exp(-dt / 0.095); // ~150–400 ms transitions
  for(const key of CUR_KEYS){
    let tv = base[key];
    if(key === 'eyeH') tv += eyeHExtra;
    if(key === 'glow') tv += glowExtra;
    cur[key] += (tv - cur[key]) * smoothK;
  }

  // pointer gaze easing
  pointerSm.x += (pointerTarget.x - pointerSm.x) * (1 - Math.exp(-dt / 0.08));
  pointerSm.y += (pointerTarget.y - pointerSm.y) * (1 - Math.exp(-dt / 0.08));

  // idle saccades / gaze drift
  if(idleLife && now >= nextSaccade){
    saccadeTarget.x = rand(-0.62, 0.62);
    saccadeTarget.y = rand(-0.45, 0.45);
    nextSaccade = now + rand(2000, 4400);
  }
  if(!idleLife){
    saccadeTarget.x *= Math.exp(-dt / 0.4);
    saccadeTarget.y *= Math.exp(-dt / 0.4);
  }
  saccadeSm.x += (saccadeTarget.x - saccadeSm.x) * (1 - Math.exp(-dt / 0.24));
  saccadeSm.y += (saccadeTarget.y - saccadeSm.y) * (1 - Math.exp(-dt / 0.24));

  // blinks every 2–6 s (irregular)
  if(!blinkStart && now >= nextBlink){
    blinkStart = now;
    nextBlink = now + rand(2000, 6000);
  }
  if(blinkStart){
    const bp = (now - blinkStart) / 190;
    if(bp >= 1){ blinkAmt = 0; blinkStart = 0; }
    else if(bp < 0.35) blinkAmt = Math.sin((bp / 0.35) * Math.PI / 2);
    else blinkAmt = Math.cos(((bp - 0.35) / 0.65) * Math.PI / 2);
  }

  // idle eye / glow / tilt flicks
  if(now >= nextFlick && idleLife && !flick.type){
    const r = Math.random();
    if(r < 0.35) flick = { type: 'eyeL', start: now, dur: 360 };
    else if(r < 0.65) flick = { type: 'eyeR', start: now, dur: 360 };
    else if(r < 0.85) flick = { type: 'glow', start: now, dur: 420 };
    else flick = { type: 'tilt', start: now, dur: 380 };
    nextFlick = now + rand(4500, 8500);
  }
  let flickEyeL = 0, flickEyeR = 0, flickGlow = 0, flickTilt = 0;
  if(flick.type){
    const fp = (now - flick.start) / flick.dur;
    if(fp >= 1) flick.type = null;
    else {
      const a = Math.sin(Math.PI * fp);
      if(flick.type === 'eyeL') flickEyeL = a * 0.16;
      else if(flick.type === 'eyeR') flickEyeR = a * 0.16;
      else if(flick.type === 'glow') flickGlow = a * 0.3;
      else if(flick.type === 'tilt') flickTilt = a * 2.2;
    }
  }

  // occasional idle self-triggered emotion (6–12 s while idle, hold 3–4 s)
  if(idleLife && currentEmotion === 'idle' && !playbackActive && now >= nextSelfTrigger){
    const pool = EMOTION_NAMES.filter(n => n !== 'idle');
    const name = pick(pool);
    const holdMs = rand(3000, 4000);
    setEmotion(name, 'self', { holdMs });
    nextSelfTrigger = now + rand(6000, 12000);
    if(Math.random() < 0.5) babble('idle');
  }

  // tilt spring (device motion) and acceleration bounce
  stepSpring('x', tiltInput.x, dt);
  stepSpring('y', tiltInput.y, dt);
  if(now - motion.lastEventAt > 120) accelMagSmooth *= Math.exp(-dt / 0.22);
  const accelTarget = clamp(accelMagSmooth / 28, 0, 1);
  accelBounce += (accelTarget - accelBounce) * (1 - Math.exp(-dt / 0.12));

  // inertial wobble spring: force decays back to zero and the spring settles to center
  if(now - motion.lastEventAt > 60){
    const decay = Math.exp(-dt / 0.12);
    inertiaTarget.x *= decay;
    inertiaTarget.y *= decay;
  }
  const driveK = 1 - Math.exp(-dt / 0.035);
  inertiaDrive.x += (inertiaTarget.x - inertiaDrive.x) * driveK;
  inertiaDrive.y += (inertiaTarget.y - inertiaDrive.y) * driveK;
  stepInertiaSpring(dt, inertiaDrive);

  // ambient camera-motion centroid gaze (mirrored horizontally to match preview)
  let ambTargetX = 0, ambTargetY = 0;
  if(canAmbient && camState.on && camState.motionActive && !playbackActive){
    ambTargetX = clamp((0.5 - camState.centroidX) * 2 * 0.85, -0.9, 0.9);
    ambTargetY = clamp((camState.centroidY - 0.5) * 2 * 0.7, -0.7, 0.7);
  }
  ambientSm.x += (ambTargetX - ambientSm.x) * (1 - Math.exp(-dt / 0.12));
  ambientSm.y += (ambTargetY - ambientSm.y) * (1 - Math.exp(-dt / 0.12));

  // babble mouth envelope (expression only, no lip-sync)
  let babbleEnv = 0;
  if(babbleState.active){
    const elapsed = (now - babbleState.startedAt) / 1000;
    babbleEnv = 0.35 + 0.65 * Math.abs(Math.sin(elapsed * 24 + Math.sin(elapsed * 9) * 1.4));
  }

  const tiltX = clamp(tiltSpring.x, -1.35, 1.35);
  const tiltY = clamp(tiltSpring.y, -1.35, 1.35);
  const orbitAmt = clamp(cur.orbit, 0, 1);
  const wobbleTilt = orbitAmt > 0.02 ? Math.sin(t * 8) * 5 * orbitAmt * motionScale : 0;
  const dizzyBounceX = orbitAmt > 0.02 ? Math.sin(t * 7) * 2.6 * orbitAmt * motionScale : 0;
  const bounceAmp = 11 * cur.bounce * motionScale;
  const bounceOff = -Math.abs(Math.sin(t * (cur.bounce > 0.6 ? 7 : 4.4))) * bounceAmp;
  const breathe = Math.sin(t * 1.5) * 2.2 * motionScale;
  const swayRot = Math.sin(t * 0.9) * 0.9 * motionScale;

  svg.charRoot.setAttribute('transform',
    `translate(${(tiltX * 18 + dizzyBounceX).toFixed(2)} ${(tiltY * 13 + breathe - accelBounce * 7 * motionScale).toFixed(2)}) rotate(${swayRot.toFixed(2)} 320 250)`);
  svg.bounceGroup.setAttribute('transform', `translate(0 ${bounceOff.toFixed(2)})`);
  const inertiaX = clamp(inertiaSpring.x, reduceMotion ? -11 : -40, reduceMotion ? 11 : 40);
  const inertiaY = clamp(inertiaSpring.y, reduceMotion ? -9 : -34, reduceMotion ? 9 : 34);
  svg.headGroup.setAttribute('transform',
    `translate(${inertiaX.toFixed(2)} ${(cur.headLift + Math.sin(t * 1.5) * 1.1 * motionScale + inertiaY).toFixed(2)}) rotate(${(cur.headTilt + wobbleTilt + tiltX * 2 + Math.sin(t * 0.8) * 0.7 * motionScale + flickTilt + inertiaX * -0.07).toFixed(2)} 320 250)`);

  // gaze (pointer + saccade + emotion + ambient + tilt)
  const gx = clamp(pointerSm.x * 0.8 + saccadeSm.x * 0.34 + cur.gazeX * 0.8 + ambientSm.x * 0.85 + tiltX * 0.3, -1.05, 1.05);
  const gy = clamp(pointerSm.y * 0.8 + saccadeSm.y * 0.34 + cur.gazeY * 0.8 + ambientSm.y * 0.85 + tiltY * 0.3, -1.05, 1.05);

  // glowing rounded-square eyes floating on the dark canvas
  const blinkScale = 1 - blinkAmt * 0.9;
  const asym = clamp(cur.eyeAsym, -1, 1);
  const eyeWBase = clamp(cur.eyeW, 0.4, 1.6);
  const eyeHBase = clamp(cur.eyeH, 0.15, 1.6) * blinkScale;
  const wL = 84 * eyeWBase * (1 + asym * 0.22);
  const wR = 84 * eyeWBase * (1 - asym * 0.22);
  const hL = clamp(88 * eyeHBase * (1 + asym * 0.28) * (1 + flickEyeL), 5, 150);
  const hR = clamp(88 * eyeHBase * (1 - asym * 0.28) * (1 + flickEyeR), 5, 150);
  let exL = 250 + gx * 42;
  let exR = 390 + gx * 42;
  let eyL = 240 + gy * 28 + cur.eyeY;
  let eyR = eyL;
  let rotL = 0, rotR = 0;
  if(orbitAmt > 0.01){
    const spin = t * 5.2;
    const r = 15 * orbitAmt * motionScale;
    exL += Math.cos(spin) * r;
    eyL += Math.sin(spin) * r * 0.6;
    exR += Math.cos(spin + Math.PI) * r;
    eyR += Math.sin(spin + Math.PI) * r * 0.6;
    rotL = Math.sin(spin) * 20 * orbitAmt * motionScale;
    rotR = -Math.sin(spin) * 20 * orbitAmt * motionScale;
  }
  exL = clamp(exL, 60 + wL / 2, 580 - wL / 2);
  exR = clamp(exR, 60 + wR / 2, 580 - wR / 2);
  eyL = clamp(eyL, 50 + hL / 2, 430 - hL / 2);
  eyR = clamp(eyR, 50 + hR / 2, 430 - hR / 2);

  svg.eyeL.setAttribute('transform', `translate(${exL.toFixed(2)} ${eyL.toFixed(2)}) rotate(${rotL.toFixed(1)})`);
  svg.eyeR.setAttribute('transform', `translate(${exR.toFixed(2)} ${eyR.toFixed(2)}) rotate(${rotR.toFixed(1)})`);
  svg.eyeRectL.setAttribute('x', (-wL / 2).toFixed(2));
  svg.eyeRectL.setAttribute('y', (-hL / 2).toFixed(2));
  svg.eyeRectL.setAttribute('width', wL.toFixed(2));
  svg.eyeRectL.setAttribute('height', hL.toFixed(2));
  svg.eyeRectL.setAttribute('rx', Math.min(22, Math.min(wL, hL) * 0.28).toFixed(2));
  svg.eyeRectR.setAttribute('x', (-wR / 2).toFixed(2));
  svg.eyeRectR.setAttribute('y', (-hR / 2).toFixed(2));
  svg.eyeRectR.setAttribute('width', wR.toFixed(2));
  svg.eyeRectR.setAttribute('height', hR.toFixed(2));
  svg.eyeRectR.setAttribute('rx', Math.min(22, Math.min(wR, hR) * 0.28).toFixed(2));

  const er = clamp(Math.round(cur.eyeR), 0, 255);
  const eg = clamp(Math.round(cur.eyeG), 0, 255);
  const eb = clamp(Math.round(cur.eyeB), 0, 255);
  const fill = `rgb(${er},${eg},${eb})`;
  const eyeOpacity = clamp(0.42 + 0.55 * clamp((cur.glow - 0.4) / 0.7, 0, 1) + flickGlow * 0.4, 0.3, 1);
  svg.eyeRectL.setAttribute('fill', fill);
  svg.eyeRectR.setAttribute('fill', fill);
  svg.eyeRectL.setAttribute('opacity', eyeOpacity.toFixed(2));
  svg.eyeRectR.setAttribute('opacity', eyeOpacity.toFixed(2));

  // mouth (expression animation; never speech lip-sync)
  let mW = cur.mouthW, mH = cur.mouthH, mC = cur.mouthC, mWob = cur.mouthWobble;
  if(babbleState.active){
    mW = lerp(mW, 18, 0.6);
    mH = lerp(mH, 3.5 + 9 * babbleEnv, 0.7);
    mC = lerp(mC, 0.85, 0.55);
    mWob = 0;
  }
  svg.mouthGroup.setAttribute('transform', `translate(320 ${(340 + gy * 7).toFixed(1)})`);
  svg.mouthPath.setAttribute('d', buildMouthPath(mW, mH, mC, mWob, t * 6));
  svg.mouthPath.setAttribute('fill', fill);
  svg.mouthPath.setAttribute('opacity', eyeOpacity.toFixed(2));

  // periodic diagnostics / HUD sync (~8 Hz)
  if(!animate._lastDiag || now - animate._lastDiag > 140){
    animate._lastDiag = now;
    updateDiagnostics(now);
  }
}

/* ───────────────────────── diagnostics / HUD updates ───────────────────────── */
function fmtNum(v){ return (typeof v === 'number' && isFinite(v)) ? v.toFixed(2) : '—'; }

function updateDiagnostics(now){
  // mic state
  if(micState.on){
    let s = `on · level ${Math.round(micState.level)} dB · floor ${Math.round(vad.floor)} dB · ${vad.calibrating ? 'calibrating floor…' : vad.speechActive ? 'SPEECH' : 'listening'}`;
    if(babbleState.active) s += ' · paused for babble';
    if(playbackActive) s += ' · paused for playback (analysis disconnected)';
    s += ` · MIME ${micState.chosenMime || 'unavailable'}`;
    diagMic.textContent = s;
    diagVad.textContent = `start floor+8 dB (${Math.round(vad.floor + 8)} dB) / 120 ms · end floor+4 dB (${Math.round(vad.floor + 4)} dB) / 700 ms · min clip 0.4 s · split 15 s`;
  } else {
    diagMic.textContent = 'off';
    diagVad.textContent = 'start floor+8 dB / 120 ms · end floor+4 dB / 700 ms · min clip 0.4 s · split 15 s (mic off)';
  }

  // camera state + motion score + fps
  if(camState.on){
    diagCam.textContent = `on · score ${(camState.score * 100).toFixed(1)}% · ${camState.motionActive ? 'MOTION' : 'IDLE'} · analysis ${camState.fps} fps · MIME ${camState.chosenMime || 'default'}${playbackActive ? ' · paused for playback' : ''}`;
    diagMotion.textContent = `${camState.motionActive ? 'MOTION' : 'IDLE'} · score ${(camState.score * 100).toFixed(1)}% · start >2.0% ×2 frames · end <1.0% for 600 ms · preview 160×120`;
  } else {
    diagCam.textContent = 'off';
    diagMotion.textContent = `off · last score ${(camState.score * 100).toFixed(1)}% · start >2.0% ×2 frames · end <1.0% for 600 ms · preview 160×120`;
  }

  // accelerometer
  diagAccel.textContent = `${motion.status} · x ${fmtNum(motion.x)} / y ${fmtNum(motion.y)} / z ${fmtNum(motion.z)}${motion.detail ? ' · ' + motion.detail : ''}`;
  hudAccel.innerHTML = `Accel: <b>${motion.status}</b>`;

  // emotion / ambient
  let emo = currentEmotion;
  if(currentEmotion !== 'idle'){
    emo += ` (hold ${Math.max(0, (emotionHoldUntil - now) / 1000).toFixed(1)} s left)`;
  }
  if(currentEmotion === 'idle' && ambientEmotion && now < ambientUntil){
    emo += ` · ambient: ${ambientEmotion}${ambientLabel ? ' (' + ambientLabel + ')' : ''}`;
  }
  diagEmotion.textContent = emo;

  // idle life
  const idleAgo = lastInputAt < -1e8 ? 'never' : `${((now - lastInputAt) / 1000).toFixed(1)} s ago`;
  diagIdle.textContent = `idle life: ${idleLife ? 'on' : 'off'} · last deliberate input ${idleAgo}`;
  hudIdle.innerHTML = `Idle life: <b>${idleLife ? 'on' : 'off'}</b>`;
  if(currentEmotion === 'idle' && ambientEmotion && now < ambientUntil){
    hudAmbient.hidden = false;
    hudAmbient.innerHTML = `Ambient: <b>${ambientEmotion}${ambientLabel ? ' · ' + ambientLabel : ''}</b>`;
  } else {
    hudAmbient.hidden = true;
  }

  // clips + log counts
  diagClips.textContent = `${clips.length} ${clips.length === 1 ? 'clip' : 'clips'} · ${fmtBytes(totalBytes)} (cap 50 / 200 MB)`;
  diagLog.textContent = `${feedRows.length} ${feedRows.length === 1 ? 'entry' : 'entries'} (max ${MAX_FEED})`;
  feedCount.textContent = `${feedRows.length} ${feedRows.length === 1 ? 'entry' : 'entries'}`;

  // mic HUD + meter paused state handled live
  updateMicHud();
  updateMotionHud();

  // timeline repaint
  drawTimeline();
}

/* ───────────────────────── drawer / picker / controls ───────────────────────── */
const drawerTabs = [...document.querySelectorAll('.tab-btn')];
let activeTab = 'feed';

function switchDrawerTab(tab){
  if(!tab) return;
  activeTab = tab;
  drawerTabs.forEach(btn => {
    const on = btn.dataset.tab === tab;
    btn.classList.toggle('active', on);
    btn.setAttribute('aria-selected', String(on));
  });
  document.querySelectorAll('.tab-panel').forEach(p => {
    p.hidden = p.dataset.panel !== tab;
  });
}
function openDrawer(tab){
  markDeliberateInput();
  switchDrawerTab(tab || activeTab || 'feed');
  drawer.hidden = false;
  drawerBackdrop.hidden = false;
  drawerToggle.setAttribute('aria-expanded', 'true');
  try { drawerClose.focus({ preventScroll: true }); } catch(err){}
}
function closeDrawer(){
  if(drawer.hidden) return;
  drawer.hidden = true;
  drawerBackdrop.hidden = true;
  drawerToggle.setAttribute('aria-expanded', 'false');
  try { drawerToggle.focus({ preventScroll: true }); } catch(err){}
}
function openPicker(){
  markDeliberateInput();
  pickerSheet.hidden = false;
  pickerBackdrop.hidden = false;
  pickerToggle.setAttribute('aria-expanded', 'true');
  const active = pickerSheet.querySelector('.pick[aria-pressed="true"]');
  try { (active || pickerClose).focus({ preventScroll: true }); } catch(err){}
}
function closePicker(){
  if(pickerSheet.hidden) return;
  pickerSheet.hidden = true;
  pickerBackdrop.hidden = true;
  pickerToggle.setAttribute('aria-expanded', 'false');
  try { pickerToggle.focus({ preventScroll: true }); } catch(err){}
}

drawerToggle.addEventListener('click', () => {
  if(playbackActive) return;
  markDeliberateInput();
  if(drawer.hidden) openDrawer(activeTab || 'feed');
  else closeDrawer();
});
pickerToggle.addEventListener('click', () => {
  if(playbackActive) return;
  markDeliberateInput();
  if(pickerSheet.hidden) openPicker();
  else closePicker();
});
gesturesBtn.addEventListener('click', () => {
  if(playbackActive) return;
  closePicker();
  openDrawer('help');
  const sec = $('gestureSection');
  if(sec && typeof sec.scrollIntoView === 'function'){
    setTimeout(() => {
      try { sec.scrollIntoView({ block: 'start', behavior: reduceMotion ? 'auto' : 'smooth'}); } catch(err){}
    }, 40);
  }
});
drawerClose.addEventListener('click', closeDrawer);
drawerBackdrop.addEventListener('pointerdown', closeDrawer);
drawerTabs.forEach(btn => {
  btn.addEventListener('click', () => {
    markDeliberateInput();
    switchDrawerTab(btn.dataset.tab);
  });
});
pickerClose.addEventListener('click', closePicker);
pickerBackdrop.addEventListener('pointerdown', closePicker);

micToggle.addEventListener('click', handleMicToggle);
camToggle.addEventListener('click', handleCamToggle);
motionBtn.addEventListener('click', onMotionButtonClick);
voiceToggle.addEventListener('click', () => {
  markDeliberateInput();
  ensureAudio();
  voiceMuted = !voiceMuted;
  updateVoiceUI();
  if(voiceMuted) stopBabble(false);
  logEvent('SYSTEM', voiceMuted ? 'avatar voice muted' : 'avatar voice unmuted');
});

document.querySelectorAll('.pick').forEach(btn => {
  btn.addEventListener('click', () => {
    ensureAudio();
    markDeliberateInput();
    const name = btn.dataset.emotion;
    if(name === 'idle') setEmotion('idle', 'picker');
    else setEmotion(name, 'picker', { holdMs: rand(3000, 4800) });
  });
});

clearAllBtn.addEventListener('click', clearAllClips);

const KEY_MAP = {
  '1': 'idle', '2': 'curious', '3': 'happy', '4': 'surprised', '5': 'sleepy',
  '6': 'grumpy', '7': 'shy', '8': 'excited', '9': 'dizzy', '0': 'proud'
};
window.addEventListener('keydown', (e) => {
  const t = e.target;
  const tag = t && t.tagName ? t.tagName.toLowerCase() : '';
  const editable = tag === 'input' || tag === 'textarea' || tag === 'select' || (t && t.isContentEditable);
  if(e.key === 'Escape'){
    if(!pickerSheet.hidden){ closePicker(); e.preventDefault(); return; }
    if(playbackActive){ finishPlayback('close'); e.preventDefault(); return; }
    if(!drawer.hidden){ closeDrawer(); e.preventDefault(); return; }
    return;
  }
  if(editable) return;
  if(e.ctrlKey || e.metaKey || e.altKey) return;
  if(playbackActive && e.key === ' '){
    e.preventDefault();
    playerPlay.click();
    return;
  }
  if(playbackActive || !drawer.hidden) return;
  const name = KEY_MAP[e.key];
  if(name){
    ensureAudio();
    markDeliberateInput();
    if(name === 'idle') setEmotion('idle', 'picker');
    else setEmotion(name, 'picker', { holdMs: rand(3000, 4800) });
    e.preventDefault();
  }
});

stageEl.addEventListener('pointerdown', onStagePointerDown);
stageEl.addEventListener('pointermove', onStagePointerMove);
stageEl.addEventListener('pointerup', onStagePointerUp);
stageEl.addEventListener('pointercancel', onStagePointerUp);
stageEl.addEventListener('pointerleave', () => {
  if(pointers.size === 0){
    pointerTarget.x = 0;
    pointerTarget.y = 0;
  }
});
stageEl.addEventListener('contextmenu', (e) => e.preventDefault());

/* ───────────────────────── page lifecycle / cleanup ───────────────────────── */
let releasedOnHide = false;
function releaseAllOnPageHide(){
  if(releasedOnHide) return;
  releasedOnHide = true;
  try { stopBabble(true); } catch(err){}
  clearInterval(micState.timer); micState.timer = null;
  clearInterval(camState.timer); camState.timer = null;
  clearTimeout(longPressTimer);
  if(pendingTapTimer){ clearTimeout(pendingTapTimer); pendingTapTimer = null; }
  if(vad.rec){
    const rec = vad.rec; vad.rec = null;
    rec._discard = true; rec._silent = true; rec._stoppedAt = perfNow();
    try { if(rec.state !== 'inactive') rec.stop(); } catch(err){}
  }
  if(camState.rec){
    const rec = camState.rec; camState.rec = null;
    rec._discard = true; rec._silent = true; rec._stoppedAt = perfNow();
    try { if(rec.state !== 'inactive') rec.stop(); } catch(err){}
  }
  if(micState.source){ try { micState.source.disconnect(); } catch(err){} }
  if(micState.analyser){ try { micState.analyser.disconnect(); } catch(err){} }
  if(micState.stream){ try { micState.stream.getTracks().forEach(t => t.stop()); } catch(err){} }
  if(camState.stream){ try { camState.stream.getTracks().forEach(t => t.stop()); } catch(err){} }
  try { camVideo.pause(); } catch(err){}
  camVideo.srcObject = null;
  micState.on = false; micState.stream = null; micState.source = null; micState.analyser = null;
  camState.on = false; camState.stream = null;
  if(audioCtx && audioCtx.state !== 'closed'){
    try { audioCtx.close(); } catch(err){}
  }
}
window.addEventListener('pagehide', releaseAllOnPageHide);
window.addEventListener('beforeunload', releaseAllOnPageHide);
document.addEventListener('visibilitychange', () => {
  if(document.hidden){
    if(micState.on) disableMic('page hidden', true);
    if(camState.on) disableCam('page hidden', true);
  }
});
window.addEventListener('resize', resizeTimeline);

/* ───────────────────────── init ───────────────────────── */
function initCapabilities(){
  const issues = [];
  const secure = !!window.isSecureContext;
  const hasGUM = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  const hasMR = typeof window.MediaRecorder !== 'undefined';
  const hasWA = !!(window.AudioContext || window.webkitAudioContext);
  const hasDM = typeof window.DeviceMotionEvent !== 'undefined';
  if(!secure) issues.push('This page is not in a secure context (HTTPS or localhost). Camera, microphone and motion require a secure origin.');
  if(!hasGUM) issues.push('getUserMedia is not available in this browser — camera and microphone are unavailable.');
  if(!hasMR) issues.push('MediaRecorder is not available in this browser — automatic audio/video clipping is disabled.');
  if(!hasWA) issues.push('Web Audio is not available in this browser — synthesized avatar babble is disabled.');
  noticeBox.innerHTML = '';
  for(const txt of issues){
    const d = document.createElement('div');
    d.className = 'notice';
    d.textContent = txt;
    noticeBox.appendChild(d);
  }
  noticeBox.hidden = issues.length === 0;
  diagSecureTag.textContent = secure ? 'secure context' : 'insecure context';
  diagCaps.textContent = `Browser: ${browserLabel()} · Secure context: ${secure ? 'yes' : 'NO'} · getUserMedia: ${hasGUM ? 'yes' : 'no'} · MediaRecorder: ${hasMR ? 'yes' : 'no'} · Web Audio: ${hasWA ? 'yes' : 'no'} · DeviceMotion: ${hasDM ? 'yes' : 'no'}`;
  if(!hasWA){
    voiceMuted = true;
    updateVoiceUI();
  }
}

function init(){
  initCapabilities();
  initAccel();
  updateVoiceUI();
  updateEmotionUI();
  updateGestureUI();
  updateMicUI();
  updateCamUI();
  updateMotionHud();
  updateMotionScoreUI();
  updateClipSummary();
  updateAccelUI();
  resizeTimeline();

  const start = perfNow();
  nextBlink = start + rand(1000, 2400);
  nextSaccade = start + rand(1500, 2800);
  nextFlick = start + rand(4000, 8000);
  nextSelfTrigger = start + rand(7000, 11000);
  lastFrameNow = 0;

  logEvent('SYSTEM', 'Mo-Chan ready — no device permissions requested on load');
  if(!window.isSecureContext){
    logEvent('ERROR', 'insecure context — camera, microphone and motion may be unavailable');
  }

  requestAnimationFrame(animate);
}

init();
})();
