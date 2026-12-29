/*
  Mo-Chan — Big-Eye Motion Buddy
  Produced: 2026-12-28 21:13:10 CET (UTC+01:00)
  Author / Model: DeepSeek V4.1 Flash 1214 (opencode-go / deepseek-v4.1-flash)

  Standalone vanilla JS application:
  - Procedural SVG avatar with 10 emotions, idle life, pointer gaze and DeviceMotion tilt/shake
  - Stage-scoped pointer gesture recognizer (tap, double-tap, long-press, swipes, pinch, circle)
  - Web Audio synthesized nonsense babble (no TTS, no samples)
  - Live microphone VAD + MediaRecorder auto-clipping on the already-live stream
  - Live camera preview + downscaled luminance motion detection + auto-clipping
  - Clip library with bounded activity feed, timeline, virtual-pause playback and diagnostics
  - No network calls, no uploads, no external assets, no permission requests on load.
*/
(() => {
  'use strict';

  // ---------------------------------------------------------------------------
  // Small utilities
  // ---------------------------------------------------------------------------
  const $ = (id) => document.getElementById(id);
  const clamp = (v, min, max) => Math.min(max, Math.max(min, v));
  const lerp = (a, b, t) => a + (b - a) * t;
  const rand = (min, max) => min + Math.random() * (max - min);
  const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];
  const nowPerf = () => performance.now();

  function pad2(n) { return String(n).padStart(2, '0'); }
  function formatClock(d = new Date()) {
    return `${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
  }
  function formatMediaTime(sec) {
    if (!Number.isFinite(sec) || sec < 0) sec = 0;
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return `${m}:${pad2(s)}`;
  }
  function formatBytes(bytes) {
    if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10240 ? 1 : 0)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  // ---------------------------------------------------------------------------
  // DOM references
  // ---------------------------------------------------------------------------
  const els = {
    app: $('app'),
    supportNotice: $('supportNotice'),
    stage: $('stage'),
    avatarSvg: $('avatarSvg'),
    emotionName: $('emotionName'),
    gestureHud: $('gestureHud'),
    sensorHud: $('sensorHud'),
    camPreview: $('camPreview'),
    camVideo: $('camVideo'),
    livePausedBadge: $('livePausedBadge'),
    emotionPicker: $('emotionPicker'),
    pickerBtns: Array.from(document.querySelectorAll('.emotion-btn')),
    captureSummary: $('captureSummary'),
    micToggle: $('micToggle'),
    micStateLabel: $('micStateLabel'),
    camToggle: $('camToggle'),
    camStateLabel: $('camStateLabel'),
    voiceToggle: $('voiceToggle'),
    mediaError: $('mediaError'),
    recorderNotice: $('recorderNotice'),
    micDbLabel: $('micDbLabel'),
    micMeter: $('micMeter'),
    micMeterFill: $('micMeterFill'),
    micFloorMarker: $('micFloorMarker'),
    floorLabel: $('floorLabel'),
    motionStateLabel: $('motionStateLabel'),
    motionBar: $('motionBar'),
    motionScoreLabel: $('motionScoreLabel'),
    accelStatus: $('accelStatus'),
    accelX: $('accelX'),
    accelY: $('accelY'),
    accelZ: $('accelZ'),
    accelDetail: $('accelDetail'),
    statEmotion: $('statEmotion'),
    statMic: $('statMic'),
    statMotion: $('statMotion'),
    statAccel: $('statAccel'),
    statClips: $('statClips'),
    clipSummary: $('clipSummary'),
    clearClipsBtn: $('clearClipsBtn'),
    clipList: $('clipList'),
    feedCount: $('feedCount'),
    timelineCanvas: $('timelineCanvas'),
    activityFeed: $('activityFeed'),
    playbackOverlay: $('playbackOverlay'),
    playerTitle: $('playerTitle'),
    playerMeta: $('playerMeta'),
    playerVideo: $('playerVideo'),
    playerAudio: $('playerAudio'),
    audioVisual: $('audioVisual'),
    playerPlayPause: $('playerPlayPause'),
    playerSeek: $('playerSeek'),
    playerTime: $('playerTime'),
    playerStop: $('playerStop'),
    playerClose: $('playerClose'),
    playerError: $('playerError'),
    helpOverlay: $('helpOverlay'),
    legendOverlay: $('legendOverlay'),
    diagOverlay: $('diagOverlay'),
    legendBtn: $('legendBtn'),
    helpBtn: $('helpBtn'),
    diagBtn: $('diagBtn'),
    controlsBtn: $('controlsBtn'),
    controlsOverlay: $('controlsOverlay'),
    // Minimal cube SVG
    deskShadow: $('deskShadow'),
    avatarRig: $('avatarRig'),
    faceRig: $('faceRig'),
    bodyGroup: $('bodyGroup'),
    blushGroup: $('blushGroup'),
    browL: $('browL'),
    browR: $('browR'),
    eyeL: $('eyeL'),
    eyeR: $('eyeR'),
    eyeShapeL: $('eyeShapeL'),
    eyeShapeR: $('eyeShapeR'),
    coreL: $('coreL'),
    coreR: $('coreR'),
    spiralL: $('spiralL'),
    spiralR: $('spiralR'),
    spiralPathL: $('spiralPathL'),
    spiralPathR: $('spiralPathR'),
    starL: $('starL'),
    starR: $('starR'),
    sparkleL: $('sparkleL'),
    sparkleR: $('sparkleR'),
    mouthGroup: $('mouthGroup'),
    mouthFill: $('mouthFill'),
    mouthStroke: $('mouthStroke'),
  };

  // ---------------------------------------------------------------------------
  // Capabilities & secure-context notice
  // ---------------------------------------------------------------------------
  const caps = {
    secure: window.isSecureContext === true,
    gum: !!(navigator.mediaDevices && typeof navigator.mediaDevices.getUserMedia === 'function'),
    recorder: typeof window.MediaRecorder !== 'undefined',
    audioCtx: !!(window.AudioContext || window.webkitAudioContext),
    deviceMotionApi: 'DeviceMotionEvent' in window,
    pointer: 'PointerEvent' in window,
  };

  function initEnvironmentNotice() {
    const notices = [];
    if (!caps.secure) {
      notices.push('Insecure context: camera, microphone, and motion sensors need HTTPS or localhost. The avatar, gestures, and stored clips still work.');
    }
    if (!caps.gum) {
      notices.push('Camera/microphone APIs are unavailable in this browser; live capture is disabled, everything else still works.');
    }
    if (notices.length) {
      els.supportNotice.textContent = notices.join(' ');
      els.supportNotice.hidden = false;
    }
    if (!caps.recorder) {
      els.recorderNotice.textContent = 'MediaRecorder is unavailable in this browser — live monitoring and detection work, but clips cannot be recorded.';
      els.recorderNotice.hidden = false;
    }
    if (!caps.audioCtx) {
      els.recorderNotice.textContent = `${els.recorderNotice.textContent || ''} Web Audio is unavailable — avatar babble and microphone VAD cannot run.`.trim();
      els.recorderNotice.hidden = false;
    }
    if (!caps.pointer) {
      const msg = 'Pointer Events are unavailable in this browser — stage gestures cannot be recognized.';
      els.supportNotice.textContent = `${els.supportNotice.textContent ? `${els.supportNotice.textContent} ` : ''}${msg}`;
      els.supportNotice.hidden = false;
    }
  }

  // ---------------------------------------------------------------------------
  // Activity feed & timeline
  // ---------------------------------------------------------------------------
  const MAX_FEED = 200;
  let feedTotalEvents = 0;
  const timelineIntervals = [];
  const sessionStart = Date.now();

  function logEvent(category, message) {
    const row = document.createElement('li');
    row.className = `feed-row cat-${String(category).toLowerCase()}`;
    const time = document.createElement('span');
    time.className = 'feed-time';
    time.textContent = formatClock();
    const cat = document.createElement('span');
    cat.className = 'feed-cat';
    cat.textContent = category;
    const msg = document.createElement('span');
    msg.className = 'feed-msg';
    msg.textContent = message;
    row.append(time, cat, msg);
    els.activityFeed.appendChild(row);
    while (els.activityFeed.children.length > MAX_FEED) {
      els.activityFeed.removeChild(els.activityFeed.firstElementChild);
    }
    feedTotalEvents++;
    els.feedCount.textContent = `${els.activityFeed.children.length} / ${MAX_FEED}`;
    els.activityFeed.scrollTop = els.activityFeed.scrollHeight;
  }

  function startInterval(type) {
    const item = { type, start: Date.now(), end: null };
    timelineIntervals.push(item);
    if (timelineIntervals.length > 600) timelineIntervals.shift();
    return item;
  }
  function endInterval(item) {
    if (item && item.end == null) item.end = Date.now();
  }

  function drawTimeline() {
    const canvas = els.timelineCanvas;
    const cssW = canvas.clientWidth || 320;
    const cssH = 42;
    const dpr = window.devicePixelRatio || 1;
    const targetW = Math.max(1, Math.round(cssW * dpr));
    const targetH = Math.round(cssH * dpr);
    if (canvas.width !== targetW || canvas.height !== targetH) {
      canvas.width = targetW;
      canvas.height = targetH;
    }
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cssW, cssH);

    const now = Date.now();
    const windowMs = 120000;
    const start = Math.max(sessionStart, now - windowMs);
    const end = Math.max(now, start + 1200);
    const span = end - start;
    const xOf = (t) => ((t - start) / span) * cssW;

    // subtle grid
    ctx.strokeStyle = 'rgba(255,255,255,0.055)';
    ctx.lineWidth = 1;
    for (let i = 1; i < 6; i++) {
      const x = (cssW * i) / 6;
      ctx.beginPath();
      ctx.moveTo(x + 0.5, 0);
      ctx.lineTo(x + 0.5, cssH);
      ctx.stroke();
    }

    for (const item of timelineIntervals) {
      const ivStart = Math.max(start, item.start);
      const ivEnd = Math.min(end, item.end == null ? now : item.end);
      if (ivEnd < start || ivStart > end) continue;
      const x1 = xOf(ivStart);
      const x2 = Math.max(x1 + 2, xOf(ivEnd));
      if (item.type === 'speech') {
        ctx.fillStyle = 'rgba(233, 231, 223, 0.9)';
        ctx.fillRect(x1, cssH - 15, x2 - x1, 9);
      } else if (item.type === 'motion') {
        ctx.fillStyle = 'rgba(169, 243, 255, 0.9)';
        ctx.fillRect(x1, 6, x2 - x1, 9);
      } else if (item.type === 'playback') {
        ctx.fillStyle = 'rgba(192, 178, 255, 0.88)';
        ctx.fillRect(x1, 18, x2 - x1, 7);
      }
    }

    // playhead at right edge of live window
    ctx.fillStyle = 'rgba(255,255,255,0.45)';
    ctx.fillRect(cssW - 1, 0, 1, cssH);
  }

  // ---------------------------------------------------------------------------
  // Avatar definitions & state
  // ---------------------------------------------------------------------------
  const EMOTIONS = ['idle', 'curious', 'happy', 'surprised', 'sleepy', 'grumpy', 'shy', 'excited', 'dizzy', 'proud'];

  const BASE_PARAMS = {
    lidL: 1, lidR: 1,
    browLY: 0, browLR: 0, browRY: 0, browRR: 0, browOpacity: 0,
    mouthW: 20, mouthSmile: 4, mouthOpen: 0, mouthWavy: 0, mouthRound: 0, mouthY: 0,
    blush: 0, cheek: 0,
    bodyY: 0, bodyRot: 0, bodyScaleY: 1, bodyScaleX: 1,
    headX: 0, headY: 0, headRot: 0,
    pupilL: 1, pupilR: 1,
    star: 0, sparkle: 0, spiral: 0,
    bounce: 0,
    overrideGaze: 0, gazeX: 0, gazeY: 0,
    catchlight: 0.4,
  };
  const NUM_KEYS = Object.keys(BASE_PARAMS);

  function emo(overrides) { return Object.assign({}, BASE_PARAMS, overrides); }

  const EMOTION_PARAMS = {
    idle: emo({}),
    curious: emo({
      lidL: 1.06, lidR: 0.88,
      browLY: -10, browLR: -5, browRY: 2, browRR: 2, browOpacity: 1,
      pupilL: 0.68, pupilR: 1.28,
      mouthW: 15, mouthSmile: 1, mouthOpen: 12, mouthRound: 0.75,
      headRot: 6, headY: -2, blush: 0.08,
      catchlight: 0.5,
    }),
    happy: emo({
      lidL: 0.72, lidR: 0.72,
      browLY: -4, browLR: -2, browRY: -4, browRR: 2, browOpacity: 0.22,
      pupilL: 1.05, pupilR: 1.05,
      mouthW: 42, mouthSmile: 10, mouthOpen: 16,
      blush: 0.36, cheek: 0.95, bounce: 0.2, bodyY: 1, headY: -2,
      catchlight: 1,
    }),
    surprised: emo({
      lidL: 1.14, lidR: 1.14,
      browLY: -12, browLR: -2, browRY: -12, browRR: 2, browOpacity: 1,
      pupilL: 0.5, pupilR: 0.5,
      mouthW: 18, mouthSmile: 0, mouthOpen: 26, mouthRound: 0.85,
      bodyY: -8, bodyScaleY: 1.03, headY: -6,
      catchlight: 0.8,
    }),
    sleepy: emo({
      lidL: 0.26, lidR: 0.26,
      browLY: 7, browLR: 3, browRY: 7, browRR: -3, browOpacity: 0.28,
      pupilL: 0.9, pupilR: 0.9,
      mouthW: 26, mouthSmile: -2, mouthOpen: 18, mouthRound: 1,
      headY: 16, headRot: 5, bodyY: 10, bodyRot: 1.2, bodyScaleY: 0.98,
      overrideGaze: 0.45, gazeX: 0, gazeY: 0.3, blush: 0.05,
    }),
    grumpy: emo({
      lidL: 0.58, lidR: 0.58,
      browLY: 6, browLR: 20, browRY: 6, browRR: -20, browOpacity: 1,
      pupilL: 0.85, pupilR: 0.85,
      mouthW: 26, mouthSmile: -8, mouthOpen: 0,
      headY: 5, bodyY: 4, bodyScaleY: 0.98,
      blush: 0.18, catchlight: 0.15,
    }),
    shy: emo({
      lidL: 0.8, lidR: 0.8,
      browLY: -2, browLR: 5, browRY: -2, browRR: -5, browOpacity: 0.55,
      mouthW: 22, mouthSmile: 2, mouthWavy: 1.25,
      blush: 0.9,
      overrideGaze: 0.95, gazeX: -0.78, gazeY: 0.2,
      headRot: -6, headY: 5, bodyRot: -2, bodyScaleY: 0.99,
      catchlight: 0.45,
    }),
    excited: emo({
      lidL: 1.1, lidR: 1.1,
      browLY: -10, browLR: -3, browRY: -10, browRR: 3, browOpacity: 0.5,
      pupilL: 1.1, pupilR: 1.1,
      star: 1,
      mouthW: 48, mouthSmile: 9, mouthOpen: 28,
      blush: 0.3, cheek: 0.7, bounce: 1, bodyY: -2, headY: -4,
      catchlight: 0.85,
    }),
    dizzy: emo({
      lidL: 0.9, lidR: 0.9,
      browLY: -3, browLR: 9, browRY: 2, browRR: -9, browOpacity: 0.5,
      spiral: 1,
      mouthW: 26, mouthSmile: 1, mouthOpen: 14,
      blush: 0.06, bodyScaleY: 0.99, catchlight: 0.2,
    }),
    proud: emo({
      lidL: 0.72, lidR: 0.72,
      browLY: -8, browLR: -3, browRY: -8, browRR: 3, browOpacity: 0.5,
      sparkle: 1,
      mouthW: 32, mouthSmile: 9, mouthOpen: 3,
      headY: -14, headRot: -3, bodyY: -5, bodyScaleY: 1.04,
      blush: 0.2, overrideGaze: 0.35, gazeX: 0, gazeY: -0.2,
      catchlight: 0.7,
    }),
  };

  const state = {
    emotion: 'idle',
    hold: { active: false, source: null, until: 0, holdMs: 0, previous: 'idle' },
    lastInputAt: nowPerf(),
    idleMode: false,
    nextSelfTriggerAt: Infinity,
    lastGesture: null,
    pointer: { x: 0, y: 0, active: false, lastMove: -1e9 },
    saccade: { x: 0, y: 0 },
    gaze: { x: 0, y: 0 },
    listeningUntil: 0,
    motionGlanceUntil: 0,
    motionCentroid: null,
    voiceMuted: false,
    lastGestureTime: 0,
    lastUnavailableLog: false,
  };

  const cur = Object.assign({}, BASE_PARAMS);

  function makeSpiralPath(maxR, turns) {
    let d = '';
    const steps = 128;
    for (let i = 0; i <= steps; i++) {
      const t = i / steps;
      const angle = t * Math.PI * 2 * turns;
      const r = 3 + (maxR - 3) * t;
      const x = Math.cos(angle) * r;
      const y = Math.sin(angle) * r;
      d += `${i === 0 ? 'M' : 'L'} ${x.toFixed(1)} ${y.toFixed(1)} `;
    }
    return d.trim();
  }

  function makeStarPath(cx, cy, outer, inner, points = 4, rotation = -Math.PI / 2) {
    let d = '';
    for (let i = 0; i < points * 2; i++) {
      const r = i % 2 === 0 ? outer : inner;
      const a = rotation + (i * Math.PI) / points;
      const x = cx + Math.cos(a) * r;
      const y = cy + Math.sin(a) * r;
      d += `${i === 0 ? 'M' : 'L'} ${x.toFixed(1)} ${y.toFixed(1)} `;
    }
    return `${d.trim()} Z`;
  }

  function buildEyeHighlights() {
    const ns = 'http://www.w3.org/2000/svg';
    const add = (group, cx, cy, outer, inner, fill, points = 4, rot = -Math.PI / 2) => {
      if (!group) return;
      const path = document.createElementNS(ns, 'path');
      path.setAttribute('d', makeStarPath(cx, cy, outer, inner, points, rot));
      path.setAttribute('fill', fill);
      path.setAttribute('stroke', 'rgba(6, 40, 52, 0.48)');
      path.setAttribute('stroke-width', '1.6');
      path.setAttribute('stroke-linejoin', 'round');
      group.appendChild(path);
    };
    for (const g of [els.starL, els.starR]) {
      if (!g) continue;
      g.textContent = '';
      add(g, -15, 21, 9.5, 3.1, '#ffffff');
      add(g, 15, -21, 7.5, 2.5, '#ffffff');
      add(g, 16, 22, 4.8, 1.6, '#fff8d8');
      add(g, -19, -21, 4.2, 1.4, '#ffffff');
    }
    for (const g of [els.sparkleL, els.sparkleR]) {
      if (!g) continue;
      g.textContent = '';
      add(g, -17, -19, 8, 2.3, '#ffffff');
      add(g, 16, 18, 7, 2.1, '#ffffff');
      add(g, 15, -22, 5, 1.6, '#fff8d8');
      add(g, -6, 25, 3.8, 1.2, '#ffffff');
    }
  }

  function initAvatarSvg() {
    const d = makeSpiralPath(21, 3.8);
    if (els.spiralPathL) els.spiralPathL.setAttribute('d', d);
    if (els.spiralPathR) els.spiralPathR.setAttribute('d', d);
    buildEyeHighlights();
    renderAvatar(nowPerf(), 0.016);
  }

  function updateEmotionUI() {
    els.emotionName.textContent = state.emotion;
    els.statEmotion.textContent = state.emotion;
    document.body.dataset.emotion = state.emotion;
    for (const btn of els.pickerBtns) {
      btn.setAttribute('aria-pressed', String(btn.dataset.emotion === state.emotion));
    }
  }

  function noteDeliberateInput(t = nowPerf()) {
    state.lastInputAt = t;
    state.idleMode = false;
    state.nextSelfTriggerAt = Infinity;
  }

  function triggerEmotion(name, source = 'manual', opts = {}) {
    if (!EMOTIONS.includes(name)) return false;
    const prev = state.emotion;
    const now = nowPerf();

    if (name === 'idle') {
      state.emotion = 'idle';
      state.hold.active = false;
      state.hold.source = null;
      state.hold.until = 0;
      state.hold.holdMs = 0;
      if (source !== 'self' && source !== 'ambient') noteDeliberateInput(now);
      if (prev !== 'idle') logEvent('EMOTION', `${prev} → idle (${source})`);
      updateEmotionUI();
      return prev !== 'idle';
    }

    let holdMs;
    if (opts.holdMs != null) holdMs = opts.holdMs;
    else if (source === 'self') holdMs = rand(3000, 4000);
    else if (source === 'shake') holdMs = rand(3900, 4100);
    else holdMs = rand(3400, 4600);

    state.emotion = name;
    state.hold.active = true;
    state.hold.source = source;
    state.hold.until = now + holdMs;
    state.hold.holdMs = holdMs;
    state.hold.previous = prev;

    if (source !== 'self') noteDeliberateInput(now);

    if (source === 'self') {
      state.nextSelfTriggerAt = now + holdMs + rand(6000, 12000);
      logEvent('IDLE', `self-trigger: idle → ${name} (self)`);
    } else if (source === 'shake') {
      logEvent('EMOTION', `${prev} → ${name} (shake)`);
    } else if (source === 'gesture') {
      logEvent('EMOTION', `${prev} → ${name}`);
    } else {
      logEvent('EMOTION', `${prev} → ${name} (manual)`);
    }

    updateEmotionUI();
    return prev !== name;
  }

  function computeMouthPaths(p) {
    const cx = 300;
    const cy = 334 + p.mouthY;
    const w = Math.max(7, p.mouthW);
    const hw = w / 2;
    const smile = p.mouthSmile;
    const open = Math.max(0, p.mouthOpen);
    const wavy = p.mouthWavy;
    const lx = cx - hw;
    const rx = cx + hw;
    const cornersY = cy - smile;

    if (open <= 1.2) {
      if (wavy > 0.05) {
        const amp = 3.4 * Math.min(1.4, wavy);
        const d = `M ${lx} ${cornersY} C ${cx - hw * 0.55} ${cornersY - amp} ${cx - hw * 0.28} ${cornersY + amp} ${cx} ${cornersY} S ${rx - hw * 0.28} ${cornersY + amp} ${rx} ${cornersY}`;
        return { fill: 'none', stroke: d };
      }
      const ctrlY = cy + smile * 1.6;
      return { fill: 'none', stroke: `M ${lx} ${cornersY} Q ${cx} ${ctrlY} ${rx} ${cornersY}` };
    }

    const roundBoost = (p.mouthRound || 0) * open * 0.18;
    const topCtrl = cornersY - 1.5 - open * 0.06 - roundBoost;
    const botCtrl = cornersY + open + smile * 0.5;
    const d = `M ${lx} ${cornersY} Q ${cx} ${topCtrl} ${rx} ${cornersY} Q ${cx} ${botCtrl} ${lx} ${cornersY} Z`;
    return { fill: d, stroke: d };
  }

  // ---------------------------------------------------------------------------
  // Motion sensor (DeviceMotion) state — real sensor only, never synthetic
  // ---------------------------------------------------------------------------
  const motion = {
    initStarted: false,
    permissionState: 'idle',
    attached: false,
    live: false,
    timeout: null,
    lastEvent: 0,
    x: null, y: null, z: null,
    gravityLP: { x: 0, y: 0, z: 0 },
    lpInit: false,
    tilt: { x: 0, y: 0, vx: 0, vy: 0 },
    bounceKick: 0,
    lastShakeTrigger: 0,
    shake: { lastDir: 0, lastChange: 0, reversals: [] },
  };

  function setAccelStatus(status, detail) {
    els.accelStatus.textContent = status;
    els.accelStatus.className = status;
    els.statAccel.textContent = status;
    if (detail != null) els.accelDetail.textContent = detail;
  }

  function initAccelInitialState() {
    if (!caps.deviceMotionApi) {
      setAccelStatus('unavailable', 'DeviceMotion API not supported in this browser');
    } else if (!caps.secure) {
      setAccelStatus('unavailable', 'secure context required (HTTPS or localhost)');
    } else {
      setAccelStatus('unavailable', 'awaiting first stage touch (permission requested only then)');
    }
  }

  function attachMotionListener() {
    if (motion.attached) return;
    motion.attached = true;
    window.addEventListener('devicemotion', onDeviceMotion, { passive: true });
    setAccelStatus('unavailable', 'listening for motion events…');
    if (motion.timeout) clearTimeout(motion.timeout);
    motion.timeout = setTimeout(() => {
      motion.timeout = null;
      if (!motion.live) {
        setAccelStatus('unavailable', 'no motion events from this device');
        if (!state.lastUnavailableLog) {
          state.lastUnavailableLog = true;
          logEvent('ACCEL', 'accelerometer unavailable (no motion events)');
        }
      }
    }, 2500);
  }

  function initMotionPermission() {
    if (motion.initStarted) return;
    motion.initStarted = true;

    if (!caps.deviceMotionApi || !caps.secure) {
      setAccelStatus('unavailable', !caps.secure ? 'secure context required (HTTPS or localhost)' : 'DeviceMotion API not supported in this browser');
      if (!state.lastUnavailableLog) {
        state.lastUnavailableLog = true;
        logEvent('ACCEL', 'accelerometer unavailable');
      }
      return;
    }

    const DME = window.DeviceMotionEvent;
    if (typeof DME.requestPermission === 'function') {
      motion.permissionState = 'requesting';
      let promise;
      try {
        promise = DME.requestPermission();
      } catch (err) {
        motion.permissionState = 'denied';
        setAccelStatus('denied', `motion permission request failed: ${err && err.name ? err.name : 'error'}`);
        logEvent('ERROR', 'accelerometer permission denied');
        return;
      }
      Promise.resolve(promise).then((res) => {
        if (res === 'granted') {
          motion.permissionState = 'granted';
          attachMotionListener();
        } else {
          motion.permissionState = 'denied';
          setAccelStatus('denied', 'motion permission denied');
          logEvent('ERROR', 'accelerometer permission denied');
        }
      }).catch((err) => {
        motion.permissionState = 'denied';
        setAccelStatus('denied', `motion permission denied (${err && err.name ? err.name : 'error'})`);
        logEvent('ERROR', 'accelerometer permission denied');
      });
    } else {
      motion.permissionState = 'granted';
      attachMotionListener();
    }
  }

  function onDeviceMotion(e) {
    // Some browsers emit a placeholder event with null axes; never treat null as 0 or fake motion.
    const ag = e.accelerationIncludingGravity;
    const lin = e.acceleration;
    const source = (ag && ag.x != null && ag.y != null && ag.z != null) ? ag
      : (lin && lin.x != null && lin.y != null && lin.z != null) ? lin
        : null;
    if (!source) return;
    const x = Number(source.x);
    const y = Number(source.y);
    const z = Number(source.z);
    if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) return;

    const now = nowPerf();
    if (!motion.live) {
      motion.live = true;
      if (motion.timeout) { clearTimeout(motion.timeout); motion.timeout = null; }
      setAccelStatus('live', 'live motion stream');
    }
    motion.lastEvent = now;
    motion.x = x; motion.y = y; motion.z = z;
    els.accelX.textContent = x.toFixed(2);
    els.accelY.textContent = y.toFixed(2);
    els.accelZ.textContent = z.toFixed(2);

    if (!motion.lpInit) {
      motion.gravityLP.x = x; motion.gravityLP.y = y; motion.gravityLP.z = z;
      motion.lpInit = true;
    }
    const lx = x - motion.gravityLP.x;
    const ly = y - motion.gravityLP.y;
    const lz = z - motion.gravityLP.z;
    const alpha = 0.08;
    motion.gravityLP.x += (x - motion.gravityLP.x) * alpha;
    motion.gravityLP.y += (y - motion.gravityLP.y) * alpha;
    motion.gravityLP.z += (z - motion.gravityLP.z) * alpha;

    const linMag = Math.hypot(lx, ly, lz);
    const magDeviation = Math.abs(Math.hypot(x, y, z) - 9.81);
    motion.bounceKick = Math.max(
      motion.bounceKick * 0.86,
      Math.min(1, Math.max(linMag / 14, (magDeviation / 8) * 0.45))
    );

    // Shake: at least two clear direction reversals above threshold within ~600 ms.
    const threshold = 4.0;
    const ax = Math.abs(lx), ay = Math.abs(ly), az = Math.abs(lz);
    let axisVal = lx;
    let absMax = ax;
    if (ay > absMax) { absMax = ay; axisVal = ly; }
    if (az > absMax) { absMax = az; axisVal = lz; }

    if (absMax >= threshold && linMag >= threshold) {
      const dir = Math.sign(axisVal);
      if (dir !== 0) {
        if (motion.shake.lastDir === 0) {
          motion.shake.lastDir = dir;
          motion.shake.lastChange = now;
        } else if (dir !== motion.shake.lastDir) {
          if (now - motion.shake.lastChange > 35) {
            motion.shake.lastDir = dir;
            motion.shake.lastChange = now;
            motion.shake.reversals.push(now);
            while (motion.shake.reversals.length && now - motion.shake.reversals[0] > 600) {
              motion.shake.reversals.shift();
            }
            if (motion.shake.reversals.length >= 2 && now - motion.lastShakeTrigger > 2500) {
              motion.lastShakeTrigger = now;
              motion.shake.reversals.length = 0;
              logEvent('SHAKE', 'shake detected → dizzy');
              triggerEmotion('dizzy', 'shake', { holdMs: 4000 });
              requestBabble('shake');
            }
          }
        }
      }
    } else if (now - motion.shake.lastChange > 260) {
      motion.shake.lastDir = 0;
      while (motion.shake.reversals.length && now - motion.shake.reversals[0] > 600) {
        motion.shake.reversals.shift();
      }
    }
  }

  // ---------------------------------------------------------------------------
  // Avatar rendering loop
  // ---------------------------------------------------------------------------
  const reducedMotionMq = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
  let reducedMotion = reducedMotionMq ? reducedMotionMq.matches : false;
  if (reducedMotionMq) {
    const onMq = (e) => { reducedMotion = e.matches; };
    if (reducedMotionMq.addEventListener) reducedMotionMq.addEventListener('change', onMq);
    else if (reducedMotionMq.addListener) reducedMotionMq.addListener(onMq);
  }

  let nextBlinkAt = nowPerf() + rand(1800, 4200);
  let blinkStart = 0;
  let blinkDur = 200;
  let blinkVal = 0;
  let blinkQueued = false;

  let nextEarFlickAt = nowPerf() + rand(4000, 8500);
  let earFlickStart = 0;
  let earFlickDur = 420;
  let earFlickSide = 1;
  let browFlick = 0;

  let nextSaccadeAt = nowPerf() + rand(2000, 4500);
  let lastHudUpdate = 0;
  let lastTimelineDraw = 0;
  let lastFrame = nowPerf();

  function renderAvatar(now, dt) {
    const tSec = now / 1000;

    // Emotion hold expiry
    if (state.hold.active && now >= state.hold.until) {
      const prev = state.emotion;
      state.emotion = 'idle';
      state.hold.active = false;
      state.hold.source = null;
      state.hold.until = 0;
      state.hold.holdMs = 0;
      logEvent('EMOTION', `${prev} → idle (hold ended)`);
      updateEmotionUI();
    }

    // Idle life: after 5 s without deliberate input, schedule self-triggered emotions every 6–12 s.
    if (now - state.lastInputAt >= 5000) {
      if (!state.idleMode) {
        state.idleMode = true;
        state.nextSelfTriggerAt = now + rand(6000, 12000);
      }
      if (!state.hold.active && !playback.active && now >= state.nextSelfTriggerAt) {
        const choices = ['curious', 'happy', 'surprised', 'sleepy', 'grumpy', 'shy', 'excited', 'dizzy', 'proud'];
        const choice = pick(choices);
        triggerEmotion(choice, 'self');
        if (Math.random() < 0.45) {
          setTimeout(() => { if (!playback.active) requestBabble('idle'); }, 260);
        }
      }
    } else {
      state.idleMode = false;
      state.nextSelfTriggerAt = Infinity;
    }

    // Blinks: irregular every 2–6 s, occasional quick double blink.
    if (blinkStart === 0 && now >= nextBlinkAt) {
      blinkStart = now;
      blinkDur = rand(160, 225);
    }
    if (blinkStart !== 0) {
      const p = (now - blinkStart) / blinkDur;
      if (p >= 1) {
        blinkVal = 0;
        blinkStart = 0;
        if (blinkQueued) {
          blinkQueued = false;
          nextBlinkAt = now + rand(120, 180);
        } else {
          nextBlinkAt = now + rand(2000, 6000);
          blinkQueued = Math.random() < 0.16;
        }
      } else {
        blinkVal = Math.pow(Math.sin(Math.PI * p), 0.8);
      }
    }

    // Occasional minimal eye/brow flick.
    if (earFlickStart === 0 && now >= nextEarFlickAt) {
      earFlickStart = now;
      earFlickDur = rand(300, 480);
      earFlickSide = Math.random() < 0.5 ? -1 : 1;
      browFlick = reducedMotion ? 0.35 : 0.8;
      nextEarFlickAt = now + rand(4200, 9000);
    }
    let flickVal = 0;
    if (earFlickStart !== 0) {
      const p = (now - earFlickStart) / earFlickDur;
      if (p >= 1) {
        earFlickStart = 0;
      } else {
        flickVal = Math.pow(Math.sin(Math.PI * p), 2);
      }
    }
    browFlick = Math.max(0, browFlick - dt * 4.5);
    const flickL = earFlickSide < 0 ? flickVal : 0;
    const flickR = earFlickSide > 0 ? flickVal : 0;

    // Saccades / gaze drift when pointer is not recently moving.
    const pointerActive = state.pointer.active && (now - state.pointer.lastMove < 2800);
    if (!pointerActive && now >= nextSaccadeAt) {
      const angle = rand(0, Math.PI * 2);
      const r = rand(0.18, 0.55);
      state.saccade.x = Math.cos(angle) * r;
      state.saccade.y = Math.sin(angle) * r * 0.8;
      nextSaccadeAt = now + rand(2200, 4800);
    }

    // Motion tilt spring (springy damping, clamped).
    let targetTX = 0;
    let targetTY = 0;
    if (motion.live && motion.x != null) {
      targetTX = clamp(motion.x / 9.81, -1, 1);
      targetTY = clamp(motion.y / 9.81, -1, 1);
    }
    const stiffness = 68;
    const damping = 10;
    motion.tilt.vx += (targetTX - motion.tilt.x) * stiffness * dt - motion.tilt.vx * damping * dt;
    motion.tilt.vy += (targetTY - motion.tilt.y) * stiffness * dt - motion.tilt.vy * damping * dt;
    motion.tilt.x += motion.tilt.vx * dt;
    motion.tilt.y += motion.tilt.vy * dt;
    motion.tilt.x = clamp(motion.tilt.x, -1.15, 1.15);
    motion.tilt.y = clamp(motion.tilt.y, -1.15, 1.15);
    motion.bounceKick *= Math.exp(-dt * 5.5);
    if (motion.bounceKick < 0.002) motion.bounceKick = 0;

    // Ambient sensor → avatar life (yields during explicit/self holds).
    const holdActive = state.hold.active;
    const target = Object.assign({}, EMOTION_PARAMS[state.emotion]);
    const listeningW = holdActive ? 0 : clamp((state.listeningUntil - now) / 350, 0, 1);
    const motionGlanceW = holdActive ? 0 : clamp((state.motionGlanceUntil - now) / 350, 0, 1);
    const loudness = (mic.on && !playback.active) ? clamp((mic.db + 65) / 55, 0, 1) : 0;

    if (!holdActive) {
      target.pupilL *= 1 + 0.24 * loudness;
      target.pupilR *= 1 + 0.24 * loudness;
      target.lidL = clamp(target.lidL + 0.06 * loudness, 0, 1.18);
      target.lidR = clamp(target.lidR + 0.06 * loudness, 0, 1.18);
      target.catchlight = Math.max(target.catchlight, 0.3 + 0.35 * loudness);
      if (listeningW > 0) {
        target.browOpacity = Math.max(target.browOpacity, 0.72 * listeningW);
        target.browLY -= 7 * listeningW;
        target.browRY -= 2 * listeningW;
        target.mouthOpen += 6 * listeningW;
        target.mouthW -= 3 * listeningW;
        target.mouthRound += 0.3 * listeningW;
        target.headRot += 3 * listeningW;
      }
      if (motionGlanceW > 0) {
        target.browOpacity = Math.max(target.browOpacity, 0.55 * motionGlanceW);
        target.browLY -= 4 * motionGlanceW;
        target.browRY -= 3 * motionGlanceW;
        target.mouthOpen += 2 * motionGlanceW;
      }
    }

    // Babble expression motion (not speech lip-sync; just a lively mouth).
    if (audio.active) {
      const b = 0.5 + 0.5 * Math.sin(now * 0.045);
      target.mouthOpen += 6 + 5 * b;
      target.mouthW += 3 * Math.sin(now * 0.035);
      target.headY -= 1.5 * b;
      target.bounce = Math.max(target.bounce, 0.18);
    }

    // Smooth transitions (~200 ms scale).
    const ease = 1 - Math.exp(-dt * 10.5);
    for (const k of NUM_KEYS) {
      cur[k] += (target[k] - cur[k]) * ease;
    }

    // Gaze target: pointer, saccade, tilt, ambient motion centroid, forced emotion glance.
    let gx = pointerActive ? state.pointer.x : state.saccade.x;
    let gy = pointerActive ? state.pointer.y : state.saccade.y;
    gx += Math.sin(tSec * 0.9) * 0.035;
    gy += Math.cos(tSec * 1.1) * 0.028;
    gx += motion.tilt.x * 0.62;
    gy += motion.tilt.y * 0.62;
    if (!holdActive && now < state.motionGlanceUntil && state.motionCentroid) {
      gx = lerp(gx, state.motionCentroid.x, 0.82);
      gy = lerp(gy, state.motionCentroid.y, 0.82);
    }
    gx = lerp(gx, cur.gazeX, cur.overrideGaze);
    gy = lerp(gy, cur.gazeY, cur.overrideGaze);
    const glen = Math.hypot(gx, gy);
    if (glen > 1) { gx /= glen; gy /= glen; }
    const gazeRate = pointerActive ? 8.5 : 4.6;
    const gease = 1 - Math.exp(-dt * gazeRate);
    state.gaze.x += (gx - state.gaze.x) * gease;
    state.gaze.y += (gy - state.gaze.y) * gease;

    // --- Apply body / face pose ---
    const breath = reducedMotion ? 0.004 : 0.01;
    const breathScale = 1 + breath * Math.sin(tSec * 1.7);
    const sway = (reducedMotion ? 0.3 : 1) * Math.sin(tSec * 0.8) * 0.9;
    const bounceScale = reducedMotion ? 0.3 : 1;
    let bounceY = 0;
    if (cur.bounce > 0.01) {
      bounceY = -Math.abs(Math.sin(tSec * 8.5)) * 12 * cur.bounce * bounceScale;
    }
    const accelBounceY = -motion.bounceKick * 8 * bounceScale;
    const bodyY = cur.bodyY + bounceY + accelBounceY;
    const bodyScaleY = cur.bodyScaleY * breathScale + Math.abs(bounceY) * 0.001;
    const bodyRot = cur.bodyRot + sway + motion.tilt.x * 2.2;
    const bodyScaleX = cur.bodyScaleX + (reducedMotion ? 0.002 : 0.006) * Math.sin(tSec * 1.3 + 0.7);

    els.avatarRig.setAttribute(
      'transform',
      `translate(0 ${bodyY.toFixed(2)}) translate(300 470) rotate(${bodyRot.toFixed(2)}) scale(${bodyScaleX.toFixed(4)} ${bodyScaleY.toFixed(4)}) translate(-300 -470)`
    );

    const lift = Math.max(0, -bodyY);
    els.deskShadow.setAttribute('rx', (194 - lift * 1.2).toFixed(1));
    els.deskShadow.setAttribute('opacity', clamp(0.88 - lift * 0.008, 0.46, 0.94).toFixed(2));

    let wobbleX = 0;
    let extraHeadRot = 0;
    if (cur.spiral > 0.01) {
      wobbleX = Math.sin(tSec * 6.1) * 5 * cur.spiral;
      extraHeadRot = Math.sin(tSec * 7.5) * 3.5 * cur.spiral;
    }
    const headX = clamp(cur.headX + motion.tilt.x * 10 + wobbleX, -14, 14);
    const headY = clamp(cur.headY - motion.tilt.y * 7, -16, 16);
    const headRot = cur.headRot + motion.tilt.x * 1.8 + extraHeadRot;
    els.faceRig.setAttribute(
      'transform',
      `translate(${headX.toFixed(2)} ${headY.toFixed(2)}) rotate(${headRot.toFixed(2)} 300 276)`
    );

    // --- Glowing LED eyes: gaze shift, blink/squint scaling, inner core pupils ---
    const dx = state.gaze.x * 24;
    const dy = state.gaze.y * 17;
    const effLidL = clamp(cur.lidL - blinkVal * 1.05 - flickL * 0.16, 0.07, 1.2);
    const effLidR = clamp(cur.lidR - blinkVal * 1.05 - flickR * 0.16, 0.07, 1.2);
    const eyeScale = (eff) => {
      const sy = clamp(eff, 0.07, 1.2);
      const sx = clamp(1 + (1 - Math.min(1.12, eff)) * 0.1, 0.95, 1.15);
      return { sx, sy };
    };
    const scL = eyeScale(effLidL);
    const scR = eyeScale(effLidR);
    els.eyeL.setAttribute(
      'transform',
      `translate(${(240 + dx).toFixed(2)} ${(266 + dy).toFixed(2)}) scale(${scL.sx.toFixed(3)} ${scL.sy.toFixed(3)})`
    );
    els.eyeR.setAttribute(
      'transform',
      `translate(${(360 + dx).toFixed(2)} ${(266 + dy).toFixed(2)}) scale(${scR.sx.toFixed(3)} ${scR.sy.toFixed(3)})`
    );

    const pupilScaleL = clamp(cur.pupilL, 0.32, 1.5);
    const pupilScaleR = clamp(cur.pupilR, 0.32, 1.5);
    els.coreL.setAttribute('transform', `scale(${pupilScaleL.toFixed(3)})`);
    els.coreR.setAttribute('transform', `scale(${pupilScaleR.toFixed(3)})`);
    const coreOpacity = clamp(0.56 + 0.24 * cur.catchlight, 0.5, 0.96);
    els.coreL.setAttribute('opacity', coreOpacity.toFixed(2));
    els.coreR.setAttribute('opacity', coreOpacity.toFixed(2));

    // Dizzy: spinning spiral marks inside the eyes.
    const spiralOpacity = clamp(cur.spiral, 0, 1);
    els.spiralL.setAttribute('opacity', spiralOpacity.toFixed(3));
    els.spiralR.setAttribute('opacity', spiralOpacity.toFixed(3));
    const spin = tSec * 420;
    els.spiralL.setAttribute('transform', `rotate(${spin.toFixed(1)})`);
    els.spiralR.setAttribute('transform', `rotate(${(-spin * 1.07).toFixed(1)})`);

    // Starry / sparkle eye glints.
    const starOpacity = clamp(cur.star, 0, 1);
    const sparkleOpacity = clamp(cur.sparkle, 0, 1);
    const twinkle = 0.82 + 0.18 * Math.sin(tSec * 6.2);
    els.starL.setAttribute('opacity', (starOpacity * twinkle).toFixed(3));
    els.starR.setAttribute('opacity', (starOpacity * twinkle).toFixed(3));
    els.starL.setAttribute('transform', `rotate(${(Math.sin(tSec * 2.4) * 7).toFixed(2)})`);
    els.starR.setAttribute('transform', `rotate(${(Math.sin(tSec * 2.4 + 1.1) * -7).toFixed(2)})`);
    els.sparkleL.setAttribute('opacity', (sparkleOpacity * (0.8 + 0.2 * Math.sin(tSec * 5.1 + 1.2))).toFixed(3));
    els.sparkleR.setAttribute('opacity', (sparkleOpacity * (0.8 + 0.2 * Math.sin(tSec * 5.1 + 2.7))).toFixed(3));
    els.sparkleL.setAttribute('transform', `rotate(${(Math.sin(tSec * 1.8 + 0.4) * 5).toFixed(2)})`);
    els.sparkleR.setAttribute('transform', `rotate(${(Math.sin(tSec * 1.8 + 1.7) * -5).toFixed(2)})`);

    // Minimal glowing brows (shown only for expressive states + idle twitch).
    const browOpacity = clamp(cur.browOpacity + browFlick * 0.42, 0, 1);
    const wobbleBrow = cur.spiral > 0.01 ? Math.sin(tSec * 7.1) * 5 * cur.spiral : 0;
    const browLY = cur.browLY - browFlick * 2;
    const browRY = cur.browRY;
    els.browL.setAttribute('opacity', browOpacity.toFixed(3));
    els.browR.setAttribute('opacity', browOpacity.toFixed(3));
    els.browL.setAttribute('transform', `translate(0 ${browLY.toFixed(2)}) rotate(${(cur.browLR + wobbleBrow).toFixed(2)} 240 212)`);
    els.browR.setAttribute('transform', `translate(0 ${browRY.toFixed(2)}) rotate(${(cur.browRR - wobbleBrow).toFixed(2)} 360 212)`);

    // Soft body blush for shy / happy / excited.
    els.blushGroup.setAttribute('opacity', clamp(cur.blush, 0, 1).toFixed(3));

    // Minimal glowing mouth.
    const mouth = computeMouthPaths(cur);
    if (mouth.fill !== 'none') {
      els.mouthFill.setAttribute('d', mouth.fill);
      els.mouthFill.setAttribute('opacity', '0.92');
      els.mouthStroke.setAttribute('d', mouth.stroke);
      els.mouthStroke.setAttribute('opacity', '0.92');
    } else {
      els.mouthFill.setAttribute('d', '');
      els.mouthFill.setAttribute('opacity', '0');
      els.mouthStroke.setAttribute('d', mouth.stroke);
      els.mouthStroke.setAttribute('opacity', '1');
    }
    if (cur.spiral > 0.01) {
      const mdx = Math.sin(tSec * 9) * 2.5 * cur.spiral;
      const mrot = Math.sin(tSec * 8.2 + 0.6) * 5 * cur.spiral;
      els.mouthGroup.setAttribute('transform', `translate(${mdx.toFixed(2)} 0) rotate(${mrot.toFixed(2)} 300 334)`);
    } else {
      els.mouthGroup.removeAttribute('transform');
    }

    // Throttled HUD / timeline / diagnostics
    if (now - lastHudUpdate > 180) {
      lastHudUpdate = now;
      const micText = mic.on ? (playback.active ? 'paused' : `${mic.db.toFixed(1)} dB`) : 'off';
      const camState = camera.motionActive ? 'MOTION' : 'IDLE';
      els.sensorHud.textContent = `Mic ${micText} · Cam ${camState} ${camera.score.toFixed(1)}%`;
      if (mic.on && !playback.active) els.statMic.textContent = `${mic.db.toFixed(0)} dB`;
      if (!els.diagOverlay.hidden) updateDiagnostics();
    }
    if (now - lastTimelineDraw > 350) {
      lastTimelineDraw = now;
      drawTimeline();
    }
  }

  function frame(now) {
    requestAnimationFrame(frame);
    const dt = clamp((now - lastFrame) / 1000, 0.001, 0.05);
    lastFrame = now;
    renderAvatar(now, dt);
  }

  // ---------------------------------------------------------------------------
  // Audio: Web Audio synthesized babble (no TTS, no samples, no loop)
  // ---------------------------------------------------------------------------
  const audio = {
    ctx: null,
    master: null,
    noiseBuffer: null,
    active: null,
  };

  function warmAudio() {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    if (!audio.ctx) {
      try {
        audio.ctx = new AC();
        audio.master = audio.ctx.createGain();
        audio.master.gain.value = 0.2;
        audio.master.connect(audio.ctx.destination);
      } catch (err) {
        audio.ctx = null;
        audio.master = null;
        return;
      }
    }
    if (audio.ctx.state === 'suspended') {
      audio.ctx.resume().catch(() => {});
    }
  }

  const VOWEL_FORMANTS = {
    a: [820, 1250],
    e: [520, 1850],
    i: [300, 2300],
    o: [520, 920],
    u: [350, 760],
    ae: [700, 1700],
    eh: [600, 1500],
  };

  function pickBabblePattern() {
    const patterns = [
      { name: 'two', vowels: ['ae', 'i'], count: 2, dur: [0.16, 0.22], gap: 0.035, pitch: [210, 320], contour: 'up' },
      { name: 'three', vowels: ['i', 'o', 'a'], count: 3, dur: [0.13, 0.19], gap: 0.035, pitch: [230, 350], contour: 'arch' },
      { name: 'wub', vowels: ['u', 'ae', 'o'], count: 3, dur: [0.15, 0.21], gap: 0.045, pitch: [175, 275], contour: 'down' },
      { name: 'chatter', vowels: ['a', 'e', 'i', 'o'], count: 4, dur: [0.095, 0.15], gap: 0.02, pitch: [245, 390], contour: 'random' },
      { name: 'nya', vowels: ['i', 'a', 'i'], count: 3, dur: [0.15, 0.21], gap: 0.04, pitch: [260, 360], contour: 'updown' },
    ];
    const pat = pick(patterns);
    const basePitch = rand(pat.pitch[0], pat.pitch[1]);
    const syllables = [];
    let t = 0;
    for (let i = 0; i < pat.count; i++) {
      const dur = rand(pat.dur[0], pat.dur[1]);
      const vowel = pat.vowels[i % pat.vowels.length];
      const formants = VOWEL_FORMANTS[vowel] || VOWEL_FORMANTS.a;
      const contourMul = pat.contour === 'up' ? 1 + i * 0.07
        : pat.contour === 'down' ? 1 - i * 0.06
          : pat.contour === 'arch' ? 1 + Math.sin((i + 0.5) / pat.count * Math.PI) * 0.12
            : rand(0.85, 1.18);
      const pStart = basePitch * contourMul * rand(0.9, 1.12);
      const pEnd = pStart * (pat.contour === 'updown' ? rand(0.78, 0.94) : rand(0.9, 1.16));
      syllables.push({
        start: t,
        dur,
        f1: formants[0],
        f2: formants[1],
        pitchStart: pStart,
        pitchEnd: pEnd,
        consonant: Math.random() < 0.78,
        vibrato: Math.random(),
      });
      t += dur + rand(pat.gap * 0.55, pat.gap * 1.4);
    }
    let total = Math.max(t, 0.4);
    if (total > 1.18) {
      const s = 1.18 / total;
      for (const sy of syllables) { sy.start *= s; sy.dur *= s; }
      total = 1.18;
    } else if (total < 0.42) {
      const s = 0.42 / total;
      for (const sy of syllables) { sy.start *= s; sy.dur *= s; }
      total = 0.42;
    }
    return { name: pat.name, syllables, total };
  }

  function startBabble(source = 'gesture') {
    if (state.voiceMuted || playback.active) return;
    if (audio.active) finishBabble(audio.active, 'restart');
    const ctx = audio.ctx;
    if (!ctx || ctx.state !== 'running' || !audio.master) return;

    try {
      if (!audio.noiseBuffer) {
        const len = Math.floor(ctx.sampleRate * 0.08);
        const buf = ctx.createBuffer(1, len, ctx.sampleRate);
        const data = buf.getChannelData(0);
        for (let i = 0; i < len; i++) data[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, 2);
        audio.noiseBuffer = buf;
      }

      const pattern = pickBabblePattern();
      const startTime = ctx.currentTime + 0.02;
      const nodes = [];

      for (const sy of pattern.syllables) {
        const st = startTime + sy.start;
        const dur = Math.max(0.07, sy.dur);

        const osc = ctx.createOscillator();
        osc.type = Math.random() < 0.5 ? 'sawtooth' : 'triangle';
        osc.frequency.setValueAtTime(sy.pitchStart, st);
        osc.frequency.exponentialRampToValueAtTime(Math.max(70, sy.pitchEnd), st + dur);

        if (sy.vibrato > 0.42) {
          const lfo = ctx.createOscillator();
          const lfoGain = ctx.createGain();
          lfo.frequency.value = rand(13, 23);
          lfoGain.gain.value = rand(4, 10);
          lfo.connect(lfoGain);
          lfoGain.connect(osc.frequency);
          lfo.start(st);
          lfo.stop(st + dur + 0.04);
          nodes.push(lfo, lfoGain);
        }

        const out = ctx.createGain();
        const peak = 0.55;
        out.gain.setValueAtTime(0.0001, st);
        out.gain.exponentialRampToValueAtTime(peak, st + 0.025);
        out.gain.setValueAtTime(peak, st + Math.max(0.035, dur * 0.6));
        out.gain.exponentialRampToValueAtTime(0.0001, st + dur);
        out.connect(audio.master);

        const f1 = ctx.createBiquadFilter();
        f1.type = 'bandpass';
        f1.frequency.value = sy.f1;
        f1.Q.value = 6;
        const f2 = ctx.createBiquadFilter();
        f2.type = 'bandpass';
        f2.frequency.value = sy.f2;
        f2.Q.value = 8;
        const g1 = ctx.createGain();
        g1.gain.value = 1;
        const g2 = ctx.createGain();
        g2.gain.value = 0.7;
        const dry = ctx.createGain();
        dry.gain.value = 0.22;

        osc.connect(f1);
        f1.connect(g1);
        g1.connect(out);
        osc.connect(f2);
        f2.connect(g2);
        g2.connect(out);
        osc.connect(dry);
        dry.connect(out);
        osc.start(st);
        osc.stop(st + dur + 0.02);
        nodes.push(osc, f1, f2, g1, g2, out, dry);

        if (sy.consonant && audio.noiseBuffer) {
          const src = ctx.createBufferSource();
          src.buffer = audio.noiseBuffer;
          const nf = ctx.createBiquadFilter();
          nf.type = 'bandpass';
          nf.frequency.value = rand(1700, 4200);
          nf.Q.value = 2.2;
          const ng = ctx.createGain();
          ng.gain.setValueAtTime(0.0001, st);
          ng.gain.exponentialRampToValueAtTime(0.16, st + 0.008);
          ng.gain.exponentialRampToValueAtTime(0.0001, st + Math.min(0.065, dur * 0.42));
          src.connect(nf);
          nf.connect(ng);
          ng.connect(audio.master);
          src.start(st);
          src.stop(st + 0.085);
          nodes.push(src, nf, ng);
        }
      }

      const token = {
        pattern,
        nodes,
        endTimer: null,
        startedAt: nowPerf(),
      };
      audio.active = token;

      logEvent('VOICE', `babble ${pattern.total.toFixed(1)} s`);

      if (mic.on && !vad.babblePaused) {
        vad.babblePaused = true;
        if (vad.activeHandle) {
          const h = vad.activeHandle;
          vad.activeHandle = null;
          stopClipRecorder(h, { discard: true, silent: true, reason: 'babble' });
        }
        vad.speaking = false;
        vad.aboveStartSince = null;
        vad.quietSince = null;
        logEvent('MIC', 'mic paused for babble');
        updateMicUiState();
      }

      token.endTimer = setTimeout(() => {
        finishBabble(token, 'natural');
      }, pattern.total * 1000 + 90);
    } catch (err) {
      // Never leave a half-scheduled babble stuck.
      audio.active = null;
    }
  }

  function finishBabble(token, reason = 'natural') {
    if (!token || audio.active !== token) return;
    if (token.endTimer) clearTimeout(token.endTimer);
    token.endTimer = null;
    for (const n of token.nodes) {
      try { if (typeof n.stop === 'function') n.stop(); } catch (err) { /* already stopped */ }
      try { if (typeof n.disconnect === 'function') n.disconnect(); } catch (err) { /* already disconnected */ }
    }
    audio.active = null;
    if (reason !== 'restart' && vad.babblePaused) {
      vad.babblePaused = false;
      vad.aboveStartSince = null;
      vad.quietSince = null;
      vad.speaking = false;
      if (reason === 'natural' && mic.on && !playback.active) {
        logEvent('MIC', 'mic resumed after babble');
      }
      updateMicUiState();
    }
  }

  function stopBabble(reason = 'stop') {
    if (!audio.active) return;
    finishBabble(audio.active, reason);
  }

  function requestBabble(source = 'gesture') {
    if (state.voiceMuted || playback.active) return;
    startBabble(source);
  }

  function toggleVoice() {
    state.voiceMuted = !state.voiceMuted;
    els.voiceToggle.setAttribute('aria-pressed', String(!state.voiceMuted));
    els.voiceToggle.textContent = state.voiceMuted ? 'Avatar voice: muted' : 'Avatar voice: on';
    els.voiceToggle.setAttribute('aria-label', state.voiceMuted ? 'Avatar voice muted — click to unmute' : 'Avatar voice on — click to mute');
    if (state.voiceMuted) {
      stopBabble('mute');
      logEvent('VOICE', 'avatar voice muted');
    } else {
      warmAudio();
      logEvent('VOICE', 'avatar voice on');
    }
    noteDeliberateInput();
  }

  // ---------------------------------------------------------------------------
  // Clip library
  // ---------------------------------------------------------------------------
  const MAX_CLIPS = 50;
  const MAX_CLIP_BYTES = 200 * 1024 * 1024;
  const clips = [];
  const clipCounters = { audio: 0, video: 0 };
  let totalClipBytes = 0;

  function updateClipCounters() {
    const summary = `${clips.length} clip${clips.length === 1 ? '' : 's'} · ${formatBytes(totalClipBytes)}`;
    els.clipSummary.textContent = summary;
    els.statClips.textContent = summary;
    els.clearClipsBtn.disabled = clips.length === 0;
  }

  function renderClipList() {
    els.clipList.textContent = '';
    if (!clips.length) {
      const p = document.createElement('p');
      p.className = 'empty';
      p.id = 'clipEmpty';
      p.textContent = 'No clips yet. Turn on the microphone or camera, then speak or wave.';
      els.clipList.appendChild(p);
      updateClipCounters();
      return;
    }
    for (const clip of clips) {
      const row = document.createElement('div');
      row.className = 'clip-row';
      row.setAttribute('role', 'listitem');
      row.dataset.id = clip.id;

      const thumb = document.createElement('div');
      thumb.className = `clip-thumb ${clip.kind === 'audio' ? 'audio' : 'video'}`;
      if (clip.kind === 'video' && clip.thumb) {
        const img = document.createElement('img');
        img.src = clip.thumb;
        img.alt = `Thumbnail for ${clip.id}`;
        thumb.appendChild(img);
      } else {
        thumb.textContent = clip.kind === 'audio' ? 'AUDIO' : 'VIDEO';
      }

      const meta = document.createElement('div');
      meta.className = 'clip-meta';
      const title = document.createElement('div');
      title.className = 'clip-title';
      const idSpan = document.createElement('span');
      idSpan.textContent = clip.id;
      const kind = document.createElement('span');
      kind.className = `clip-kind ${clip.kind}`;
      kind.textContent = clip.kind;
      title.append(idSpan, kind);
      const detail = document.createElement('div');
      detail.className = 'clip-detail';
      detail.textContent = `${clip.duration.toFixed(1)} s · starts ${formatClock(new Date(clip.startedAt))} · ${formatBytes(clip.size)}`;
      meta.append(title, detail);

      const actions = document.createElement('div');
      actions.className = 'clip-actions';
      const playBtn = document.createElement('button');
      playBtn.type = 'button';
      playBtn.className = 'btn btn-primary';
      playBtn.dataset.action = 'play';
      playBtn.setAttribute('aria-label', `Play ${clip.id}`);
      playBtn.textContent = 'Play';
      const delBtn = document.createElement('button');
      delBtn.type = 'button';
      delBtn.className = 'btn btn-danger';
      delBtn.dataset.action = 'delete';
      delBtn.setAttribute('aria-label', `Delete ${clip.id}`);
      delBtn.textContent = 'Delete';
      actions.append(playBtn, delBtn);

      row.append(thumb, meta, actions);
      els.clipList.appendChild(row);
    }
    updateClipCounters();
  }

  function generateVideoThumbnail(clip) {
    const temp = document.createElement('video');
    temp.preload = 'metadata';
    temp.muted = true;
    temp.playsInline = true;
    temp.src = clip.blobUrl;
    let done = false;
    const cleanup = () => {
      if (done) return;
      done = true;
      try { temp.removeAttribute('src'); temp.load(); } catch (err) { /* ignore */ }
    };
    const capture = () => {
      if (done) return;
      try {
        if (temp.readyState >= 2 && temp.videoWidth > 0) {
          const c = document.createElement('canvas');
          c.width = 160;
          c.height = 90;
          const ctx = c.getContext('2d');
          if (ctx) {
            ctx.drawImage(temp, 0, 0, 160, 90);
            clip.thumb = c.toDataURL('image/jpeg', 0.72);
            renderClipList();
          }
        }
      } catch (err) { /* thumbnail optional */ }
      cleanup();
    };
    temp.addEventListener('loadeddata', () => {
      try { temp.currentTime = Math.min(0.08, (clip.duration || 1) / 3); } catch (err) { capture(); }
      setTimeout(() => { if (!done) capture(); }, 500);
    }, { once: true });
    temp.addEventListener('seeked', capture, { once: true });
    temp.addEventListener('error', cleanup, { once: true });
    setTimeout(() => { if (!done && !clip.thumb) capture(); }, 2600);
  }

  function addClip({ kind, startedAt, endedAt, duration, size, blob, mimeType }) {
    while (clips.length >= MAX_CLIPS || (clips.length > 0 && totalClipBytes + size > MAX_CLIP_BYTES)) {
      const old = clips.shift();
      if (!old) break;
      totalClipBytes -= old.size;
      try { URL.revokeObjectURL(old.blobUrl); } catch (err) { /* ignore */ }
      logEvent('CLIP', `evicted ${old.id} (oldest, 50-clip / 200 MB cap)`);
    }
    if (size > MAX_CLIP_BYTES) {
      logEvent('CLIP', `discarded ${kind} clip (${formatBytes(size)} exceeds 200 MB cap)`);
      return null;
    }
    clipCounters[kind] = (clipCounters[kind] || 0) + 1;
    const id = `${kind}-${String(clipCounters[kind]).padStart(3, '0')}`;
    const blobUrl = URL.createObjectURL(blob);
    const clip = {
      id,
      kind,
      startedAt,
      endedAt,
      duration,
      size,
      blobUrl,
      mimeType,
      thumb: null,
    };
    clips.push(clip);
    totalClipBytes += size;
    logEvent('CLIP', `clip saved ${id} (${duration.toFixed(1)} s, ${formatBytes(size)})`);
    renderClipList();
    if (kind === 'video') generateVideoThumbnail(clip);
    return clip;
  }

  function deleteClip(id) {
    const idx = clips.findIndex((c) => c.id === id);
    if (idx < 0) return;
    if (playback.active && playback.clip && playback.clip.id === id) {
      closePlayback('delete');
    }
    const [clip] = clips.splice(idx, 1);
    totalClipBytes -= clip.size;
    try { URL.revokeObjectURL(clip.blobUrl); } catch (err) { /* ignore */ }
    logEvent('CLIP', `deleted ${clip.id}`);
    renderClipList();
    noteDeliberateInput();
  }

  function clearAllClips() {
    if (!clips.length) return;
    if (playback.active) closePlayback('clear');
    const count = clips.length;
    for (const clip of clips) {
      try { URL.revokeObjectURL(clip.blobUrl); } catch (err) { /* ignore */ }
    }
    clips.length = 0;
    totalClipBytes = 0;
    logEvent('CLIP', `cleared all clips (${count})`);
    renderClipList();
    noteDeliberateInput();
  }

  // ---------------------------------------------------------------------------
  // MediaRecorder helpers (clip cutting always on the already-live stream)
  // ---------------------------------------------------------------------------
  const VIDEO_MIMES = [
    'video/webm;codecs=vp9,opus',
    'video/webm;codecs=vp8,opus',
    'video/webm',
    'video/mp4',
  ];
  const AUDIO_MIMES = [
    'audio/webm;codecs=opus',
    'audio/webm',
    'audio/ogg;codecs=opus',
    'audio/mp4',
  ];

  function pickSupportedMime(list) {
    if (!window.MediaRecorder || typeof window.MediaRecorder.isTypeSupported !== 'function') return null;
    for (const mime of list) {
      try {
        if (window.MediaRecorder.isTypeSupported(mime)) return mime;
      } catch (err) { /* keep looking */ }
    }
    return null;
  }

  let recorderWarned = false;

  function startClipRecorder(kind, stream, meta = {}) {
    if (!caps.recorder || !window.MediaRecorder || !stream) {
      if (!recorderWarned) {
        recorderWarned = true;
        logEvent('ERROR', 'MediaRecorder unavailable — clip not recorded');
      }
      return null;
    }
    const mime = kind === 'video' ? pickSupportedMime(VIDEO_MIMES) : pickSupportedMime(AUDIO_MIMES);
    let rec = null;
    try {
      rec = mime ? new window.MediaRecorder(stream, { mimeType: mime }) : new window.MediaRecorder(stream);
    } catch (err) {
      try {
        rec = new window.MediaRecorder(stream);
      } catch (err2) {
        logEvent('ERROR', `${kind} MediaRecorder failed: ${err2 && err2.message ? err2.message : 'error'}`);
        return null;
      }
    }
    const handle = {
      kind,
      recorder: rec,
      chunks: [],
      startedAt: Date.now(),
      stopAt: null,
      mimeType: rec.mimeType || mime || 'browser default',
      discard: false,
      silent: false,
      finalized: false,
      stopReason: meta.reason || null,
      context: meta.context || null,
      signalDuration: null,
    };
    rec.ondataavailable = (e) => {
      if (e.data && e.data.size > 0) handle.chunks.push(e.data);
    };
    rec.onerror = (e) => {
      const name = e && e.error ? (e.error.name || e.error.message) : 'unknown';
      logEvent('ERROR', `${kind} recorder error: ${name}`);
    };
    rec.onstop = () => finalizeClipRecorder(handle);
    try {
      rec.start();
    } catch (err) {
      logEvent('ERROR', `${kind} recorder could not start: ${err && err.message ? err.message : 'error'}`);
      return null;
    }
    return handle;
  }

  function stopClipRecorder(handle, opts = {}) {
    if (!handle || handle.finalized) return;
    if (opts.discard) handle.discard = true;
    if (opts.silent) handle.silent = true;
    if (opts.reason) handle.stopReason = opts.reason;
    if (opts.signalDuration != null) handle.signalDuration = opts.signalDuration;
    if (!handle.stopAt) handle.stopAt = Date.now();
    const rec = handle.recorder;
    if (!rec || rec.state === 'inactive') {
      finalizeClipRecorder(handle);
      return;
    }
    try {
      rec.stop();
    } catch (err) {
      if (!handle.silent) logEvent('ERROR', `could not stop ${handle.kind} recorder: ${err && err.message ? err.message : 'error'}`);
      handle.finalized = true;
    }
  }

  function finalizeClipRecorder(handle) {
    if (handle.finalized) return;
    handle.finalized = true;
    const endedAt = handle.stopAt || Date.now();
    const duration = Math.max(0, (endedAt - handle.startedAt) / 1000);
    if (handle.discard) {
      if (!handle.silent) {
        logEvent('CLIP', `discarded ${handle.kind} clip (${duration.toFixed(1)} s, ${handle.stopReason || 'aborted'})`);
      }
      return;
    }
    const blob = new Blob(handle.chunks, { type: handle.mimeType || 'application/octet-stream' });
    const effectiveDuration = handle.signalDuration != null ? handle.signalDuration : duration;
    if (effectiveDuration < 0.4 || blob.size === 0) {
      logEvent('CLIP', `discarded ${handle.kind} clip (${effectiveDuration.toFixed(2)} s < 0.4 s${blob.size === 0 ? ', empty' : ''})`);
      return;
    }
    addClip({
      kind: handle.kind,
      startedAt: handle.startedAt,
      endedAt,
      duration,
      size: blob.size,
      blob,
      mimeType: handle.mimeType,
    });
  }

  // ---------------------------------------------------------------------------
  // Microphone, meter, VAD and auto-clipping
  // ---------------------------------------------------------------------------
  const mic = {
    on: false,
    starting: false,
    startToken: 0,
    stream: null,
    ctx: null,
    source: null,
    analyser: null,
    buffer: null,
    timer: null,
    db: -100,
    floor: -60,
    floorReady: false,
    calibrating: false,
    calStart: 0,
    calSamples: [],
    chosenMime: null,
    sourceConnected: true,
  };

  const vad = {
    speaking: false,
    aboveStartSince: null,
    quietSince: null,
    speechStartedAt: 0,
    segmentStartedAt: 0,
    activeHandle: null,
    timelineInterval: null,
    babblePaused: false,
  };

  const playback = {
    active: false,
    clip: null,
    media: null,
    suppressPause: false,
    suppressPlayOnce: false,
    interval: null,
    returnFocus: null,
  };

  function friendlyMediaError(err, deviceName) {
    const name = err && err.name ? err.name : 'Error';
    switch (name) {
      case 'NotAllowedError':
      case 'PermissionDeniedError':
        return `${deviceName} permission denied. Allow access in your browser settings and try again.`;
      case 'NotFoundError':
      case 'DevicesNotFoundError':
        return `No ${deviceName.toLowerCase()} device was found.`;
      case 'NotReadableError':
      case 'TrackStartError':
        return `${deviceName} is busy or could not be started (device in use).`;
      case 'OverconstrainedError':
      case 'ConstraintNotSatisfiedError':
        return `${deviceName} does not support the requested settings.`;
      case 'SecurityError':
        return `${deviceName} requires a secure context (HTTPS or localhost).`;
      case 'AbortError':
        return `${deviceName} start was aborted.`;
      default:
        return `${deviceName} could not be started: ${err && err.message ? err.message : name}.`;
    }
  }

  function showMediaError(message) {
    els.mediaError.textContent = message;
    els.mediaError.hidden = false;
  }
  function clearMediaError() {
    els.mediaError.textContent = '';
    els.mediaError.hidden = true;
  }

  function failMedia(deviceName, errOrMessage) {
    const message = typeof errOrMessage === 'string'
      ? errOrMessage
      : friendlyMediaError(errOrMessage, deviceName);
    showMediaError(message);
    logEvent('ERROR', message);
  }

  function updateCaptureSummary() {
    const micPart = mic.on ? (playback.active ? 'mic on (paused)' : 'mic on') : 'mic off';
    const camPart = camera.on ? (playback.active ? 'cam on (paused)' : 'cam on') : 'cam off';
    els.captureSummary.textContent = `${micPart} · ${camPart}`;
  }

  function updateMicUiState() {
    const on = mic.on;
    els.micToggle.setAttribute('aria-pressed', String(on));
    els.micToggle.setAttribute('aria-label', on ? 'Microphone on — click to turn off' : 'Microphone off — click to turn on');
    els.micToggle.setAttribute('aria-busy', String(mic.starting));
    let sub = 'Off';
    if (mic.starting) sub = 'Starting…';
    else if (on) {
      if (playback.active) sub = 'On · paused';
      else if (vad.babblePaused) sub = 'On · VAD paused';
      else sub = 'On';
    }
    els.micStateLabel.textContent = sub;
    els.statMic.textContent = on ? (playback.active ? 'on · paused' : `${mic.db.toFixed(0)} dB`) : (mic.starting ? 'starting…' : 'off');
    updateCaptureSummary();
  }

  function resetMicMeterUi() {
    els.micDbLabel.textContent = '— dB';
    els.micMeterFill.style.width = '0%';
    els.micMeter.setAttribute('aria-valuenow', '-100');
    els.micMeter.setAttribute('aria-valuetext', 'off');
    els.micFloorMarker.hidden = true;
    els.floorLabel.textContent = '—';
  }

  function updateMicMeterUi(db, paused = false) {
    if (!mic.on) {
      resetMicMeterUi();
      return;
    }
    if (paused) {
      els.micDbLabel.textContent = 'paused';
      els.micMeterFill.style.width = '0%';
      els.micMeter.setAttribute('aria-valuenow', '-100');
      els.micMeter.setAttribute('aria-valuetext', 'paused for playback');
      els.micFloorMarker.hidden = true;
      els.floorLabel.textContent = mic.floorReady ? `${mic.floor.toFixed(1)} dB` : 'calibrating…';
      return;
    }
    const percent = clamp(((db + 80) / 80) * 100, 0, 100);
    els.micMeterFill.style.width = `${percent.toFixed(1)}%`;
    els.micDbLabel.textContent = `${db.toFixed(1)} dB`;
    els.micMeter.setAttribute('aria-valuenow', db.toFixed(1));
    els.micMeter.setAttribute('aria-valuetext', `${db.toFixed(1)} dBFS`);
    if (mic.floorReady) {
      const floorPct = clamp(((mic.floor + 80) / 80) * 100, 0, 100);
      els.micFloorMarker.hidden = false;
      els.micFloorMarker.style.left = `${floorPct.toFixed(1)}%`;
      els.floorLabel.textContent = `${mic.floor.toFixed(1)} dB`;
    } else {
      els.micFloorMarker.hidden = true;
      els.floorLabel.textContent = 'calibrating…';
    }
  }

  function resetVadState() {
    vad.speaking = false;
    vad.aboveStartSince = null;
    vad.quietSince = null;
    vad.speechStartedAt = 0;
    vad.segmentStartedAt = 0;
  }

  async function startMic() {
    if (mic.on || mic.starting) return;
    clearMediaError();
    if (!caps.secure || !caps.gum) {
      failMedia('Microphone', !caps.secure
        ? 'Microphone requires HTTPS or localhost (secure context).'
        : 'Microphone is unavailable: this browser lacks getUserMedia.');
      updateMicUiState();
      return;
    }
    if (!caps.audioCtx) {
      failMedia('Microphone', 'Web Audio API is unavailable — microphone analysis cannot run.');
      updateMicUiState();
      return;
    }
    mic.starting = true;
    const token = ++mic.startToken;
    updateMicUiState();
    let stream = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      if (token !== mic.startToken || !mic.starting) {
        for (const t of stream.getTracks()) {
          t.onended = null;
          try { t.stop(); } catch (err) { /* ignore */ }
        }
        return;
      }
      mic.stream = stream;
      for (const track of stream.getAudioTracks()) {
        track.onended = () => {
          if (mic.on) {
            failMedia('Microphone', 'Microphone disconnected or removed.');
            stopMic('device-removed');
          }
        };
      }
      const AC = window.AudioContext || window.webkitAudioContext;
      mic.ctx = new AC();
      if (mic.ctx.state === 'suspended') {
        try { await mic.ctx.resume(); } catch (err) { /* Analyser may still work after gesture */ }
      }
      mic.source = mic.ctx.createMediaStreamSource(stream);
      mic.analyser = mic.ctx.createAnalyser();
      mic.analyser.fftSize = 1024;
      mic.analyser.smoothingTimeConstant = 0.2;
      mic.buffer = new Float32Array(mic.analyser.fftSize);
      mic.source.connect(mic.analyser); // never connected to destination — visual monitoring only
      mic.sourceConnected = true;
      mic.on = true;
      mic.starting = false;
      mic.db = -100;
      mic.floor = -60;
      mic.floorReady = false;
      mic.calibrating = true;
      mic.calStart = nowPerf();
      mic.calSamples = [];
      resetVadState();
      vad.babblePaused = false;
      vad.activeHandle = null;
      vad.timelineInterval = null;
      mic.chosenMime = pickSupportedMime(AUDIO_MIMES);
      if (caps.recorder) logEvent('MIC', `chosen MIME: ${mic.chosenMime || 'browser default'}`);
      if (mic.timer) clearInterval(mic.timer);
      mic.timer = setInterval(tickMic, 40); // 25 Hz meter + VAD
      updateMicMeterUi(-100);
      updateMicUiState();
      updateCaptureSummary();
      noteDeliberateInput();
      logEvent('MIC', 'microphone on — live stream started');
    } catch (err) {
      if (token !== mic.startToken) return; // a newer click superseded this request
      if (stream) {
        for (const t of stream.getTracks()) {
          t.onended = null;
          try { t.stop(); } catch (e) { /* ignore */ }
        }
      }
      if (mic.source) { try { mic.source.disconnect(); } catch (e) { /* ignore */ } }
      if (mic.analyser) { try { mic.analyser.disconnect(); } catch (e) { /* ignore */ } }
      if (mic.ctx) { try { mic.ctx.close(); } catch (e) { /* ignore */ } }
      if (mic.timer) { clearInterval(mic.timer); mic.timer = null; }
      mic.stream = null;
      mic.ctx = null;
      mic.source = null;
      mic.analyser = null;
      mic.buffer = null;
      mic.on = false;
      mic.starting = false;
      mic.db = -100;
      mic.floorReady = false;
      mic.calibrating = false;
      resetMicMeterUi();
      updateMicUiState();
      failMedia('Microphone', err);
    }
  }

  function stopMic(reason = 'user') {
    const wasOn = mic.on || mic.starting;
    mic.startToken++;
    if (mic.timer) { clearInterval(mic.timer); mic.timer = null; }
    if (vad.activeHandle) {
      const h = vad.activeHandle;
      vad.activeHandle = null;
      stopClipRecorder(h, { discard: true, silent: false, reason: reason === 'user' ? 'mic-off' : reason });
    }
    if (vad.timelineInterval) {
      endInterval(vad.timelineInterval);
      vad.timelineInterval = null;
    }
    resetVadState();
    vad.babblePaused = false;
    if (mic.source) {
      try { mic.source.disconnect(); } catch (err) { /* ignore */ }
    }
    if (mic.analyser) {
      try { mic.analyser.disconnect(); } catch (err) { /* ignore */ }
    }
    if (mic.ctx) {
      try { mic.ctx.close(); } catch (err) { /* ignore */ }
    }
    if (mic.stream) {
      for (const track of mic.stream.getTracks()) {
        track.onended = null;
        try { track.stop(); } catch (err) { /* ignore */ }
      }
    }
    mic.stream = null;
    mic.ctx = null;
    mic.source = null;
    mic.analyser = null;
    mic.buffer = null;
    mic.on = false;
    mic.starting = false;
    mic.db = -100;
    mic.floorReady = false;
    mic.calibrating = false;
    mic.calSamples = [];
    mic.sourceConnected = false;
    resetMicMeterUi();
    updateMicUiState();
    if (wasOn && reason === 'user') {
      noteDeliberateInput();
      logEvent('MIC', 'microphone off — tracks released');
    } else if (wasOn && reason !== 'pagehide') {
      logEvent('MIC', 'microphone off — device released');
    }
  }

  function computeRmsDb() {
    if (!mic.analyser || !mic.buffer) return -100;
    try {
      mic.analyser.getFloatTimeDomainData(mic.buffer);
    } catch (err) {
      return mic.db;
    }
    let sum = 0;
    for (let i = 0; i < mic.buffer.length; i++) {
      const v = mic.buffer[i];
      sum += v * v;
    }
    const rms = Math.sqrt(sum / mic.buffer.length);
    const db = 20 * Math.log10(Math.max(rms, 1e-7));
    return clamp(db, -100, 0);
  }

  function startSpeech(now, db) {
    vad.speaking = true;
    vad.quietSince = null;
    vad.aboveStartSince = null;
    vad.speechStartedAt = now;
    vad.segmentStartedAt = now;
    vad.timelineInterval = startInterval('speech');
    logEvent('MIC', `speech start (level ${db.toFixed(1)} dB, floor ${mic.floor.toFixed(1)} dB)`);
    vad.activeHandle = startClipRecorder('audio', mic.stream, { context: 'speech' });
    state.listeningUntil = now + 2000;
  }

  function endSpeech(now) {
    const handle = vad.activeHandle;
    vad.activeHandle = null;
    const duration = handle
      ? Math.max(0, (Date.now() - handle.startedAt) / 1000)
      : Math.max(0, (now - vad.speechStartedAt) / 1000);
    const activeEnd = vad.quietSince != null ? vad.quietSince : now;
    const activeDuration = Math.max(0, (activeEnd - vad.segmentStartedAt) / 1000);
    vad.speaking = false;
    vad.quietSince = null;
    vad.aboveStartSince = null;
    vad.segmentStartedAt = 0;
    if (vad.timelineInterval) {
      endInterval(vad.timelineInterval);
      vad.timelineInterval = null;
    }
    logEvent('MIC', `speech end (${duration.toFixed(1)} s)`);
    if (handle) stopClipRecorder(handle, { reason: 'end', signalDuration: activeDuration });
  }

  function tickMic() {
    if (!mic.on || !mic.analyser || !mic.ctx) return;
    if (playback.active) {
      updateMicMeterUi(-100, true);
      return;
    }
    const now = nowPerf();
    const db = computeRmsDb();
    mic.db = db;
    updateMicMeterUi(db, false);

    if (vad.babblePaused) {
      return; // VAD and clipping are suspended while the avatar babbles
    }

    if (mic.calibrating) {
      mic.calSamples.push(db);
      if (now - mic.calStart >= 500) {
        const avg = mic.calSamples.length
          ? mic.calSamples.reduce((a, b) => a + b, 0) / mic.calSamples.length
          : -60;
        mic.floor = clamp(avg, -90, -25);
        mic.floorReady = true;
        mic.calibrating = false;
        logEvent('MIC', `noise floor calibrated at ${mic.floor.toFixed(1)} dB`);
      }
      return;
    }

    const startThreshold = mic.floor + 8;
    const endThreshold = mic.floor + 4;

    if (!vad.speaking) {
      if (db >= startThreshold) {
        if (vad.aboveStartSince === null) vad.aboveStartSince = now;
        if (now - vad.aboveStartSince >= 120) {
          startSpeech(now, db);
        }
      } else {
        vad.aboveStartSince = null;
        // Adaptive noise floor: follows quiet ambience slowly, faster downward.
        const rate = db < mic.floor ? 0.06 : 0.015;
        mic.floor = clamp(mic.floor + rate * (db - mic.floor), -90, -25);
      }
    } else if (vad.speaking) {
      if (db <= endThreshold) {
        if (vad.quietSince === null) vad.quietSince = now;
        if (now - vad.quietSince >= 700) {
          endSpeech(now);
        }
      } else {
        vad.quietSince = null;
      }
      // Continuous speech longer than 15 s is split into consecutive clips while stream stays live.
      if (vad.speaking && vad.activeHandle && Date.now() - vad.activeHandle.startedAt >= 15000) {
        const old = vad.activeHandle;
        const splitSignalDuration = Math.max(0.4, (now - vad.segmentStartedAt) / 1000);
        vad.segmentStartedAt = now;
        vad.activeHandle = startClipRecorder('audio', mic.stream, { context: 'speech-split' });
        stopClipRecorder(old, { reason: 'split', signalDuration: splitSignalDuration });
        logEvent('MIC', 'continuous speech >15 s — split clip, microphone stays live');
      }
    }
    if (vad.speaking && vad.activeHandle != null) {
      /* recorder running */
    }
    updateMicUiState();
  }

  // ---------------------------------------------------------------------------
  // Camera, live preview, motion detection and auto-clipping
  // ---------------------------------------------------------------------------
  const camera = {
    on: false,
    starting: false,
    startToken: 0,
    stream: null,
    timer: null,
    canvas: null,
    ctx2d: null,
    prevGray: null,
    score: 0,
    centroid: null,
    fps: 0,
    lastFrameTime: 0,
    consecutiveAbove: 0,
    belowSince: null,
    segmentStartedAt: 0,
    motionActive: false,
    activeHandle: null,
    timelineInterval: null,
    chosenMime: null,
  };

  const FRAME_W = 160;
  const FRAME_H = 120;

  function initCameraCanvas() {
    const c = document.createElement('canvas');
    c.width = FRAME_W;
    c.height = FRAME_H;
    camera.canvas = c;
    try {
      camera.ctx2d = c.getContext('2d', { willReadFrequently: true });
    } catch (err) {
      camera.ctx2d = c.getContext('2d');
    }
  }

  function updateCamUiState() {
    const on = camera.on;
    els.camToggle.setAttribute('aria-pressed', String(on));
    els.camToggle.setAttribute('aria-label', on ? 'Camera on — click to turn off' : 'Camera off — click to turn on');
    els.camToggle.setAttribute('aria-busy', String(camera.starting));
    let sub = 'Off';
    if (camera.starting) sub = 'Starting…';
    else if (on) sub = playback.active ? 'On · paused' : 'On';
    els.camStateLabel.textContent = sub;
    updateCaptureSummary();
  }

  function updateMotionUi() {
    const active = camera.motionActive;
    els.motionStateLabel.textContent = active ? 'MOTION' : 'IDLE';
    els.motionStateLabel.className = active ? 'active' : '';
    els.motionScoreLabel.textContent = `${camera.score.toFixed(1)}%`;
    els.motionBar.style.width = `${clamp((camera.score / 12) * 100, 0, 100).toFixed(1)}%`;
    els.statMotion.textContent = `${active ? 'MOTION' : 'IDLE'} ${camera.score.toFixed(1)}%`;
  }

  function resetCameraDetectionState() {
    camera.prevGray = null;
    camera.score = 0;
    camera.centroid = null;
    camera.fps = 0;
    camera.lastFrameTime = 0;
    camera.consecutiveAbove = 0;
    camera.belowSince = null;
    camera.segmentStartedAt = 0;
    camera.motionActive = false;
    camera.activeHandle = null;
    camera.timelineInterval = null;
    state.motionCentroid = null;
    state.motionGlanceUntil = 0;
    updateMotionUi();
  }

  async function startCamera() {
    if (camera.on || camera.starting) return;
    clearMediaError();
    if (!caps.secure || !caps.gum) {
      failMedia('Camera', !caps.secure
        ? 'Camera requires HTTPS or localhost (secure context).'
        : 'Camera is unavailable: this browser lacks getUserMedia.');
      updateCamUiState();
      return;
    }
    camera.starting = true;
    const token = ++camera.startToken;
    updateCamUiState();
    let stream = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: {
          width: { ideal: 1280 },
          height: { ideal: 720 },
          facingMode: 'user',
        },
        audio: false,
      });
      if (token !== camera.startToken || !camera.starting) {
        for (const t of stream.getTracks()) {
          t.onended = null;
          try { t.stop(); } catch (err) { /* ignore */ }
        }
        return;
      }
      camera.stream = stream;
      for (const track of stream.getVideoTracks()) {
        track.onended = () => {
          if (camera.on) {
            failMedia('Camera', 'Camera disconnected or removed.');
            stopCamera('device-removed');
          }
        };
      }
      els.camVideo.srcObject = stream;
      els.camPreview.hidden = false;
      try { await els.camVideo.play(); } catch (err) { /* muted autoplay should succeed */ }
      camera.on = true;
      camera.starting = false;
      resetCameraDetectionState();
      if (caps.recorder) {
        camera.chosenMime = pickSupportedMime(VIDEO_MIMES);
        logEvent('CAM', `chosen MIME: ${camera.chosenMime || 'browser default'}`);
      } else {
        camera.chosenMime = null;
      }
      if (camera.timer) clearInterval(camera.timer);
      camera.timer = setInterval(analyzeCameraFrame, 1000 / 13); // ~13 fps
      updateCamUiState();
      updateMotionUi();
      noteDeliberateInput();
      logEvent('CAM', 'camera on — live mirrored preview started');
    } catch (err) {
      if (token !== camera.startToken) return; // a newer click superseded this request
      if (stream) {
        for (const t of stream.getTracks()) {
          t.onended = null;
          try { t.stop(); } catch (e) { /* ignore */ }
        }
      }
      if (camera.timer) { clearInterval(camera.timer); camera.timer = null; }
      camera.stream = null;
      camera.on = false;
      camera.starting = false;
      els.camPreview.hidden = true;
      try { els.camVideo.srcObject = null; } catch (e) { /* ignore */ }
      updateCamUiState();
      failMedia('Camera', err);
    }
  }

  function stopCamera(reason = 'user') {
    const wasOn = camera.on || camera.starting;
    camera.startToken++;
    if (camera.timer) { clearInterval(camera.timer); camera.timer = null; }
    if (camera.activeHandle) {
      const h = camera.activeHandle;
      camera.activeHandle = null;
      stopClipRecorder(h, { discard: true, silent: false, reason: reason === 'user' ? 'camera-off' : reason });
    }
    if (camera.timelineInterval) {
      endInterval(camera.timelineInterval);
      camera.timelineInterval = null;
    }
    if (camera.stream) {
      for (const track of camera.stream.getTracks()) {
        track.onended = null;
        try { track.stop(); } catch (err) { /* ignore */ }
      }
    }
    camera.stream = null;
    camera.on = false;
    camera.starting = false;
    try {
      els.camVideo.pause();
    } catch (err) { /* ignore */ }
    try {
      els.camVideo.srcObject = null;
      els.camVideo.removeAttribute('src');
      els.camVideo.load();
    } catch (err) { /* ignore */ }
    els.camPreview.hidden = true;
    resetCameraDetectionState();
    updateCamUiState();
    if (wasOn && reason === 'user') {
      noteDeliberateInput();
      logEvent('CAM', 'camera off — tracks released');
    } else if (wasOn && reason !== 'pagehide') {
      logEvent('CAM', 'camera off — device released');
    }
  }

  function startMotion(nowPerfMs, score) {
    camera.motionActive = true;
    camera.segmentStartedAt = nowPerfMs;
    camera.timelineInterval = startInterval('motion');
    state.motionGlanceUntil = nowPerfMs + 2000;
    logEvent('CAM', `motion start (score ${score.toFixed(1)}%)`);
    camera.activeHandle = startClipRecorder('video', camera.stream, { context: 'motion' });
    updateMotionUi();
  }

  function endMotion() {
    const handle = camera.activeHandle;
    camera.activeHandle = null;
    const duration = handle ? Math.max(0, (Date.now() - handle.startedAt) / 1000) : 0;
    const now = nowPerf();
    const activeEnd = camera.belowSince != null ? camera.belowSince : now;
    const activeDuration = Math.max(0, (activeEnd - camera.segmentStartedAt) / 1000);
    camera.motionActive = false;
    camera.belowSince = null;
    camera.consecutiveAbove = 0;
    camera.segmentStartedAt = 0;
    if (camera.timelineInterval) {
      endInterval(camera.timelineInterval);
      camera.timelineInterval = null;
    }
    logEvent('CAM', `motion end (${duration.toFixed(1)} s)`);
    if (handle) stopClipRecorder(handle, { reason: 'end', signalDuration: activeDuration });
    updateMotionUi();
  }

  function analyzeCameraFrame() {
    if (!camera.on || playback.active) return;
    const video = els.camVideo;
    if (!video || video.readyState < 2 || !video.videoWidth || !video.videoHeight) return;
    if (!camera.ctx2d) initCameraCanvas();
    if (!camera.ctx2d) return;

    const now = nowPerf();
    if (camera.lastFrameTime > 0) {
      const instant = 1000 / Math.max(1, now - camera.lastFrameTime);
      camera.fps = camera.fps > 0 ? camera.fps * 0.85 + instant * 0.15 : instant;
    }
    camera.lastFrameTime = now;

    let imageData;
    try {
      camera.ctx2d.drawImage(video, 0, 0, FRAME_W, FRAME_H);
      imageData = camera.ctx2d.getImageData(0, 0, FRAME_W, FRAME_H).data;
    } catch (err) {
      return;
    }

    const total = FRAME_W * FRAME_H;
    const gray = new Uint8Array(total);
    for (let i = 0, j = 0; i < total; i++, j += 4) {
      gray[i] = (imageData[j] * 77 + imageData[j + 1] * 150 + imageData[j + 2] * 29) >> 8;
    }

    let changed = 0;
    let sumX = 0;
    let sumY = 0;
    if (camera.prevGray) {
      const prev = camera.prevGray;
      for (let y = 0; y < FRAME_H; y++) {
        const row = y * FRAME_W;
        for (let x = 0; x < FRAME_W; x++) {
          const idx = row + x;
          const diff = gray[idx] - prev[idx];
          if (diff > 18 || diff < -18) {
            changed++;
            sumX += x;
            sumY += y;
          }
        }
      }
    }
    camera.prevGray = gray;

    const score = (changed / total) * 100;
    camera.score = score;

    if (changed > 0) {
      const cx = (sumX / changed) / FRAME_W;
      const cy = (sumY / changed) / FRAME_H;
      // Mirror x to match the mirrored preview the user sees.
      camera.centroid = {
        x: clamp(-(cx * 2 - 1), -1, 1),
        y: clamp(cy * 2 - 1, -1, 1),
      };
      state.motionCentroid = camera.centroid;
    }

    if (changed > 0 && score >= 1.0) {
      state.motionGlanceUntil = now + 1500;
    }

    // Hysteresis: start after >2% for two consecutive frames; end after <1% for 600 ms.
    if (score > 2.0) {
      camera.consecutiveAbove++;
      if (!camera.motionActive && camera.consecutiveAbove >= 2) {
        startMotion(now, score);
      }
    } else {
      camera.consecutiveAbove = 0;
    }
    if (score < 1.0) {
      if (camera.belowSince === null) camera.belowSince = now;
      if (camera.motionActive && now - camera.belowSince >= 600) {
        endMotion();
      }
    } else {
      camera.belowSince = null;
    }

    // Continuous motion >15 s: split clip while keeping stream live.
    if (camera.motionActive && camera.activeHandle && Date.now() - camera.activeHandle.startedAt >= 15000) {
      const old = camera.activeHandle;
      const splitSignalDuration = Math.max(0.4, (now - camera.segmentStartedAt) / 1000);
      camera.segmentStartedAt = now;
      camera.activeHandle = startClipRecorder('video', camera.stream, { context: 'motion-split' });
      stopClipRecorder(old, { reason: 'split', signalDuration: splitSignalDuration });
      logEvent('CAM', 'continuous motion >15 s — split clip, camera stays live');
    }

    updateMotionUi();
  }

  // ---------------------------------------------------------------------------
  // Playback overlay & virtual pause
  // ---------------------------------------------------------------------------
  function updatePlayerProgress() {
    const media = playback.media;
    if (!media) return;
    const clipDur = playback.clip ? playback.clip.duration : 0;
    const dur = Number.isFinite(media.duration) && media.duration > 0 ? media.duration : clipDur;
    const curTime = Number.isFinite(media.currentTime) ? media.currentTime : 0;
    if (dur > 0 && Number.isFinite(dur)) {
      if (Number(els.playerSeek.max) !== dur) els.playerSeek.max = String(dur);
      if (document.activeElement !== els.playerSeek) els.playerSeek.value = String(curTime);
    }
    els.playerTime.textContent = `${formatMediaTime(curTime)} / ${formatMediaTime(dur)}`;
  }

  function setPlayerPlayPause(isPlaying) {
    els.playerPlayPause.textContent = isPlaying ? 'Pause' : 'Play';
    els.playerPlayPause.setAttribute('aria-label', isPlaying ? 'Pause playback' : 'Play playback');
  }

  function showPlayerError(message) {
    els.playerError.textContent = message;
    els.playerError.hidden = false;
  }

  function enterPlaybackPause(clip) {
    playback.active = true;
    playback.clip = clip;
    playback.interval = startInterval('playback');
    logEvent('PLAYBACK', `start ${clip.id} — live capture paused`);

    // Suppress avatar babble while any clip is playing.
    if (audio.active) stopBabble('playback');

    if (mic.on) {
      if (vad.activeHandle) {
        const h = vad.activeHandle;
        vad.activeHandle = null;
        stopClipRecorder(h, { discard: true, silent: true, reason: 'playback' });
      }
      if (vad.timelineInterval) {
        endInterval(vad.timelineInterval);
        vad.timelineInterval = null;
      }
      resetVadState();
      vad.babblePaused = false;
      if (mic.source && mic.sourceConnected) {
        try { mic.source.disconnect(); } catch (err) { /* ignore */ }
      }
      mic.sourceConnected = false;
      mic.db = -100;
      updateMicMeterUi(-100, true);
    }

    if (camera.on) {
      if (camera.activeHandle) {
        const h = camera.activeHandle;
        camera.activeHandle = null;
        stopClipRecorder(h, { discard: true, silent: true, reason: 'playback' });
      }
      if (camera.timelineInterval) {
        endInterval(camera.timelineInterval);
        camera.timelineInterval = null;
      }
      if (camera.timer) {
        clearInterval(camera.timer);
        camera.timer = null;
      }
      camera.motionActive = false;
      camera.consecutiveAbove = 0;
      camera.belowSince = null;
      camera.segmentStartedAt = 0;
      camera.prevGray = null;
      updateMotionUi();
    }

    state.listeningUntil = 0;
    state.motionGlanceUntil = 0;
    document.body.classList.add('playback-active');
    els.livePausedBadge.hidden = false;
    updateMicUiState();
    updateCamUiState();
    updateCaptureSummary();
    drawTimeline();
  }

  function exitPlayback(reason = 'close') {
    if (!playback.active) return;
    playback.active = false;
    const clip = playback.clip;
    const media = playback.media;

    playback.suppressPause = true;
    if (media) {
      try { media.pause(); } catch (err) { /* ignore */ }
      try {
        media.removeAttribute('src');
        media.load();
      } catch (err) { /* ignore */ }
    }
    playback.media = null;
    playback.clip = null;
    playback.suppressPause = false;
    if (playback.interval) {
      endInterval(playback.interval);
      playback.interval = null;
    }

    els.playbackOverlay.hidden = true;
    els.playerError.hidden = true;
    document.body.classList.remove('playback-active');
    els.livePausedBadge.hidden = true;

    logEvent('PLAYBACK', `end${clip ? ` ${clip.id}` : ''} — live capture resumed`);

    // Resume microphone analysis with the same toggle state; never stops/re-requests tracks.
    if (mic.on) {
      if (mic.source && mic.analyser && !mic.sourceConnected) {
        try {
          mic.source.connect(mic.analyser);
          mic.sourceConnected = true;
        } catch (err) { /* ignore */ }
      }
      resetVadState();
      vad.babblePaused = false;
      mic.db = -100;
      updateMicMeterUi(-100, false);
      if (mic.lastFrameTime) { /* no-op, keeps flow readable */ }
    }

    // Resume camera detection and clipping with the same toggle state; preview/video stays streaming.
    if (camera.on) {
      camera.prevGray = null;
      camera.consecutiveAbove = 0;
      camera.belowSince = null;
      camera.segmentStartedAt = 0;
      camera.motionActive = false;
      camera.lastFrameTime = 0;
      if (els.camVideo.paused) {
        els.camVideo.play().catch(() => {});
      }
      if (!camera.timer) {
        camera.timer = setInterval(analyzeCameraFrame, 1000 / 13);
      }
      updateMotionUi();
    }

    updateMicUiState();
    updateCamUiState();
    updateCaptureSummary();
    drawTimeline();
    if (playback.returnFocus && typeof playback.returnFocus.focus === 'function' && document.contains(playback.returnFocus)) {
      try { playback.returnFocus.focus(); } catch (err) { /* ignore */ }
    }
    playback.returnFocus = null;
  }

  function closePlayback(reason = 'close') {
    exitPlayback(reason);
  }

  function openPlayback(clip) {
    if (!clip) return;
    if (playback.active) exitPlayback('switch');
    noteDeliberateInput();
    playback.returnFocus = document.activeElement;
    els.playerError.hidden = true;
    els.playerTitle.textContent = `Playing ${clip.id}`;
    els.playerMeta.textContent = `${clip.kind.toUpperCase()} · ${clip.duration.toFixed(1)} s · recorded ${formatClock(new Date(clip.startedAt))} · ${formatBytes(clip.size)}`;
    const isVideo = clip.kind === 'video';
    els.playerVideo.hidden = !isVideo;
    els.audioVisual.hidden = isVideo;
    els.playerAudio.hidden = isVideo;
    els.playerVideo.removeAttribute('src');
    els.playerAudio.removeAttribute('src');
    try { els.playerVideo.load(); } catch (err) { /* ignore */ }
    try { els.playerAudio.load(); } catch (err) { /* ignore */ }
    const media = isVideo ? els.playerVideo : els.playerAudio;
    playback.media = media;
    playback.suppressPlayOnce = true;
    els.playerSeek.value = '0';
    els.playerSeek.max = String(clip.duration || 0);
    els.playerTime.textContent = `0:00 / ${formatMediaTime(clip.duration || 0)}`;
    setPlayerPlayPause(false);

    enterPlaybackPause(clip);

    els.playbackOverlay.hidden = false;
    media.src = clip.blobUrl;
    try { media.load(); } catch (err) { /* ignore */ }
    const playPromise = media.play();
    if (playPromise && typeof playPromise.then === 'function') {
      playPromise.then(() => {
        setPlayerPlayPause(true);
      }).catch(() => {
        playback.suppressPlayOnce = false;
        setPlayerPlayPause(false);
        showPlayerError('Playback could not start automatically. Press Play.');
      });
    }
    try { els.playerClose.focus(); } catch (err) { /* ignore */ }
  }

  function wirePlayer() {
    const mediaEls = [els.playerVideo, els.playerAudio];
    for (const m of mediaEls) {
      m.addEventListener('play', () => {
        if (!playback.active || m !== playback.media) return;
        setPlayerPlayPause(true);
        if (playback.suppressPlayOnce) {
          playback.suppressPlayOnce = false;
        } else {
          logEvent('PLAYBACK', 'resume');
        }
      });
      m.addEventListener('pause', () => {
        if (!playback.active || m !== playback.media || playback.suppressPause) return;
        setPlayerPlayPause(false);
        if (!m.ended) logEvent('PLAYBACK', 'pause');
      });
      m.addEventListener('timeupdate', () => {
        if (m === playback.media) updatePlayerProgress();
      });
      m.addEventListener('loadedmetadata', () => {
        if (m === playback.media) updatePlayerProgress();
      });
      m.addEventListener('durationchange', () => {
        if (m === playback.media) updatePlayerProgress();
      });
      m.addEventListener('ended', () => {
        if (!playback.active || m !== playback.media) return;
        exitPlayback('ended');
      });
      m.addEventListener('error', () => {
        if (!playback.active || m !== playback.media) return;
        setPlayerPlayPause(false);
        showPlayerError('This clip could not be played. It may have been removed.');
      });
    }

    els.playerPlayPause.addEventListener('click', () => {
      if (!playback.active || !playback.media) return;
      noteDeliberateInput();
      const m = playback.media;
      if (m.paused) {
        const p = m.play();
        if (p && typeof p.catch === 'function') p.catch(() => showPlayerError('Playback failed.'));
      } else {
        m.pause();
      }
    });
    els.playerSeek.addEventListener('input', () => {
      if (!playback.active || !playback.media) return;
      const val = Number(els.playerSeek.value);
      if (Number.isFinite(val)) {
        try { playback.media.currentTime = val; } catch (err) { /* ignore */ }
        updatePlayerProgress();
      }
    });
    els.playerStop.addEventListener('click', () => {
      noteDeliberateInput();
      closePlayback('stop');
    });
    els.playerClose.addEventListener('click', () => {
      noteDeliberateInput();
      closePlayback('close');
    });
  }

  // ---------------------------------------------------------------------------
  // Gesture recognizer (stage only, pointer events)
  // ---------------------------------------------------------------------------
  const gesture = {
    pointers: new Map(),
    startTime: 0,
    startX: 0,
    startY: 0,
    moved: false,
    maxDist: 0,
    longPressTimer: null,
    longPressFired: false,
    handled: false,
    pinchActive: false,
    pinchStartDist: 0,
    pinchFired: false,
    circleLastAngle: null,
    circleLastTime: 0,
    circleSegments: [],
    lastTap: null,
    secondTapCandidate: null,
    singleTapTimer: null,
  };

  function getStagePoint(e) {
    const rect = els.stage.getBoundingClientRect();
    return { x: e.clientX - rect.left, y: e.clientY - rect.top, rect };
  }

  function updatePointerGaze(e) {
    const p = getStagePoint(e);
    const rect = p.rect;
    if (!rect.width || !rect.height) return;
    state.pointer.x = clamp((p.x - rect.width / 2) / (rect.width / 2), -1, 1) * 0.94;
    state.pointer.y = clamp((p.y - rect.height / 2) / (rect.height / 2), -1, 1) * 0.88;
    state.pointer.active = true;
    state.pointer.lastMove = nowPerf();
  }

  function recordGesture(name, emotion) {
    const d = new Date();
    state.lastGesture = { name, emotion, time: d };
    state.lastGestureTime = nowPerf();
    els.gestureHud.textContent = `Last gesture: ${name} → ${emotion} · ${formatClock(d)}`;
    logEvent('GESTURE', `${name} → ${emotion}`);
  }

  function clearLongPressTimer() {
    if (gesture.longPressTimer) {
      clearTimeout(gesture.longPressTimer);
      gesture.longPressTimer = null;
    }
  }

  function resetSingleSequence() {
    clearLongPressTimer();
    gesture.moved = false;
    gesture.maxDist = 0;
    gesture.longPressFired = false;
    gesture.handled = false;
    gesture.pinchActive = false;
    gesture.pinchFired = false;
    gesture.circleLastAngle = null;
    gesture.circleSegments = [];
  }

  function checkCircleGesture(p, now) {
    if (gesture.handled) return;
    const rect = els.stage.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const cx = rect.width / 2;
    const cy = rect.height / 2;
    const dx = p.x - cx;
    const dy = p.y - cy;
    const radius = Math.hypot(dx, dy);
    const minRadius = Math.max(38, Math.min(rect.width, rect.height) * 0.14);
    if (radius < minRadius) {
      gesture.circleLastAngle = null;
      gesture.circleSegments = [];
      return;
    }
    const angle = Math.atan2(dy, dx);
    if (gesture.circleLastAngle !== null && now - gesture.circleLastTime <= 240) {
      let delta = angle - gesture.circleLastAngle;
      while (delta > Math.PI) delta -= Math.PI * 2;
      while (delta < -Math.PI) delta += Math.PI * 2;
      if (Math.abs(delta) < 1.45) gesture.circleSegments.push({ t: now, delta });
    }
    gesture.circleLastAngle = angle;
    gesture.circleLastTime = now;
    const cutoff = now - 1800;
    while (gesture.circleSegments.length && gesture.circleSegments[0].t < cutoff) {
      gesture.circleSegments.shift();
    }
    let sum = 0;
    for (const seg of gesture.circleSegments) sum += seg.delta;
    if (Math.abs(sum) >= Math.PI * 1.5) { // >= 270 degrees within about 1.5-1.8 s
      gesture.handled = true;
      gesture.circleSegments = [];
      gesture.secondTapCandidate = null;
      clearLongPressTimer();
      recordGesture('circular drag', 'curious');
      const changed = triggerEmotion('curious', 'gesture');
      if (changed) requestBabble('gesture');
    }
  }

  function onStagePointerDown(e) {
    warmAudio();
    initMotionPermission();
    if (playback.active || isAnyModalOpen()) return;
    if (e.button != null && e.button !== 0 && e.pointerType === 'mouse') return;
    const p = getStagePoint(e);
    try { els.stage.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
    const now = nowPerf();
    gesture.pointers.set(e.pointerId, {
      id: e.pointerId,
      startX: p.x,
      startY: p.y,
      x: p.x,
      y: p.y,
      startTime: now,
      pointerType: e.pointerType,
    });

    if (gesture.pointers.size === 1) {
      resetSingleSequence();
      gesture.startTime = now;
      gesture.startX = p.x;
      gesture.startY = p.y;

      // Check whether this could be the second tap of a double-tap; if so, hold the first single tap.
      if (gesture.lastTap && now - gesture.lastTap.time <= 350 && Math.hypot(p.x - gesture.lastTap.x, p.y - gesture.lastTap.y) <= 46) {
        if (gesture.singleTapTimer) {
          clearTimeout(gesture.singleTapTimer);
          gesture.singleTapTimer = null;
        }
        gesture.secondTapCandidate = gesture.lastTap;
        gesture.lastTap = null;
      } else {
        gesture.secondTapCandidate = null;
      }

      gesture.longPressTimer = setTimeout(() => {
        if (playback.active || isAnyModalOpen()) return;
        if (gesture.pointers.size !== 1 || gesture.pinchActive || gesture.handled || gesture.moved) return;
        gesture.longPressFired = true;
        gesture.handled = true;
        gesture.secondTapCandidate = null;
        recordGesture('long-press', 'grumpy');
        const changed = triggerEmotion('grumpy', 'gesture');
        if (changed) requestBabble('gesture');
      }, 600);
    } else if (gesture.pointers.size === 2) {
      if (gesture.singleTapTimer) {
        clearTimeout(gesture.singleTapTimer);
        gesture.singleTapTimer = null;
      }
      gesture.lastTap = null;
      gesture.secondTapCandidate = null;
      clearLongPressTimer();
      gesture.pinchActive = true;
      gesture.pinchFired = false;
      gesture.handled = true;
      gesture.moved = true;
      const pts = [...gesture.pointers.values()];
      gesture.pinchStartDist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1;
    }
  }

  function onStagePointerMove(e) {
    if (!playback.active && !isAnyModalOpen()) updatePointerGaze(e);
    const gp = gesture.pointers.get(e.pointerId);
    if (!gp) return;
    const p = getStagePoint(e);
    gp.x = p.x;
    gp.y = p.y;
    if (playback.active || isAnyModalOpen()) return;
    const now = nowPerf();
    const dx = p.x - gp.startX;
    const dy = p.y - gp.startY;
    const dist = Math.hypot(dx, dy);

    if (gesture.pointers.size === 1) {
      if (dist > 14) {
        gesture.moved = true;
        clearLongPressTimer();
      }
      gesture.maxDist = Math.max(gesture.maxDist, dist);
      checkCircleGesture(p, now);
    } else if (gesture.pointers.size === 2 && gesture.pinchActive && !gesture.pinchFired) {
      const pts = [...gesture.pointers.values()];
      const currentDist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1;
      const ratio = currentDist / gesture.pinchStartDist;
      if (ratio <= 0.78 || ratio >= 1.28) {
        gesture.pinchFired = true;
        gesture.handled = true;
        gesture.secondTapCandidate = null;
        clearLongPressTimer();
        const name = ratio < 1 ? 'pinch in' : 'pinch out';
        recordGesture(name, 'dizzy');
        const changed = triggerEmotion('dizzy', 'gesture');
        if (changed) requestBabble('gesture');
      }
    }
  }

  function onStagePointerUp(e) {
    const gp = gesture.pointers.get(e.pointerId);
    if (!gp) return;
    const now = nowPerf();
    const p = getStagePoint(e);
    gp.x = p.x;
    gp.y = p.y;
    gesture.pointers.delete(e.pointerId);
    try { els.stage.releasePointerCapture(e.pointerId); } catch (err) { /* ignore */ }
    clearLongPressTimer();

    if (gesture.pointers.size > 0) {
      if (gesture.pinchActive || gesture.pinchFired) gesture.handled = true;
      return;
    }

    const wasPinch = gesture.pinchActive || gesture.pinchFired;
    if (e.type === 'pointercancel') {
      if (gp.pointerType !== 'mouse') state.pointer.active = false;
      resetSingleSequence();
      return;
    }
    if (gp.pointerType !== 'mouse') state.pointer.active = false;
    if (gesture.handled || gesture.longPressFired || wasPinch) {
      resetSingleSequence();
      return;
    }
    if (playback.active || isAnyModalOpen()) {
      resetSingleSequence();
      return;
    }

    const duration = now - gesture.startTime;
    const dx = p.x - gesture.startX;
    const dy = p.y - gesture.startY;
    const dist = Math.hypot(dx, dy);

    if (duration <= 380 && dist <= 16) {
      // Tap or double-tap
      if (gesture.secondTapCandidate) {
        const first = gesture.secondTapCandidate;
        gesture.secondTapCandidate = null;
        if (now - first.time <= 460 && Math.hypot(p.x - first.x, p.y - first.y) <= 50) {
          recordGesture('double-tap', 'surprised');
          const changed = triggerEmotion('surprised', 'gesture');
          if (changed) requestBabble('gesture');
        }
        resetSingleSequence();
        return;
      }
      const tapInfo = { time: now, x: p.x, y: p.y };
      gesture.lastTap = tapInfo;
      if (gesture.singleTapTimer) clearTimeout(gesture.singleTapTimer);
      gesture.singleTapTimer = setTimeout(() => {
        gesture.singleTapTimer = null;
        if (gesture.lastTap !== tapInfo) return;
        gesture.lastTap = null;
        if (playback.active || isAnyModalOpen()) return;
        recordGesture('tap', 'happy');
        const changed = triggerEmotion('happy', 'gesture');
        if (changed) requestBabble('gesture');
      }, 300);
      resetSingleSequence();
      return;
    }

    if (duration <= 1400 && dist >= 55) {
      let name = null;
      let emotion = null;
      if (Math.abs(dx) > Math.abs(dy) * 1.15) {
        if (dx > 0) { name = 'swipe right'; emotion = 'proud'; }
        else { name = 'swipe left'; emotion = 'shy'; }
      } else if (Math.abs(dy) > Math.abs(dx) * 1.15) {
        if (dy < 0) { name = 'swipe up'; emotion = 'excited'; }
        else { name = 'swipe down'; emotion = 'sleepy'; }
      }
      if (name) {
        gesture.lastTap = null;
        gesture.secondTapCandidate = null;
        if (gesture.singleTapTimer) {
          clearTimeout(gesture.singleTapTimer);
          gesture.singleTapTimer = null;
        }
        recordGesture(name, emotion);
        const changed = triggerEmotion(emotion, 'gesture');
        if (changed) requestBabble('gesture');
        resetSingleSequence();
        return;
      }
    }
    resetSingleSequence();
  }

  function onStagePointerCancel(e) {
    const gp = gesture.pointers.get(e.pointerId);
    if (gp) {
      if (gp.pointerType !== 'mouse') state.pointer.active = false;
      gesture.pointers.delete(e.pointerId);
      try { els.stage.releasePointerCapture(e.pointerId); } catch (err) { /* ignore */ }
    }
    if (gesture.pointers.size === 0) resetSingleSequence();
  }

  function onStagePointerLeave(e) {
    if (!gesture.pointers.has(e.pointerId)) {
      state.pointer.active = false;
    }
  }

  // ---------------------------------------------------------------------------
  // Overlays, diagnostics, keyboard
  // ---------------------------------------------------------------------------
  const overlayReturnFocus = new Map();

  function isAnyModalOpen() {
    return !els.controlsOverlay.hidden || !els.helpOverlay.hidden || !els.legendOverlay.hidden || !els.diagOverlay.hidden || !els.playbackOverlay.hidden;
  }

  function openOverlay(overlay, focusTarget) {
    if (overlay.hidden) {
      overlayReturnFocus.set(overlay.id, document.activeElement);
      overlay.hidden = false;
      if (overlay === els.diagOverlay) {
        els.diagBtn.setAttribute('aria-pressed', 'true');
        updateDiagnostics();
      }
      if (overlay === els.controlsOverlay) els.controlsBtn.setAttribute('aria-expanded', 'true');
      const target = focusTarget || overlay.querySelector('button, [href], input, [tabindex]:not([tabindex="-1"])');
      if (target && typeof target.focus === 'function') {
        try { target.focus(); } catch (err) { /* ignore */ }
      }
    }
  }

  function closeOverlay(overlay) {
    if (overlay.hidden) return;
    overlay.hidden = true;
    if (overlay === els.diagOverlay) els.diagBtn.setAttribute('aria-pressed', 'false');
    if (overlay === els.controlsOverlay) els.controlsBtn.setAttribute('aria-expanded', 'false');
    const prev = overlayReturnFocus.get(overlay.id);
    overlayReturnFocus.delete(overlay.id);
    if (prev && typeof prev.focus === 'function' && document.contains(prev)) {
      try { prev.focus(); } catch (err) { /* ignore */ }
    }
  }

  function updateDiagnostics() {
    if (els.diagOverlay.hidden) return;
    const loc = location.protocol === 'about:' || !location.host ? location.href : `${location.protocol}//${location.host}`;
    $('diagOrigin').textContent = loc;
    $('diagSecure').textContent = caps.secure ? 'yes' : 'no — HTTPS or localhost required';
    $('diagGum').textContent = caps.gum ? 'supported' : 'unavailable';
    $('diagRecorder').textContent = caps.recorder ? 'supported' : 'unavailable (clips disabled)';
    $('diagWebAudio').textContent = caps.audioCtx ? `supported${audio.ctx ? ` (${audio.ctx.state})` : ''}` : 'unavailable';
    $('diagMotionApi').textContent = caps.deviceMotionApi ? 'DeviceMotionEvent available' : 'unavailable';

    let micState = 'off';
    if (mic.starting) micState = 'starting…';
    else if (mic.on) {
      if (playback.active) micState = 'on — paused for playback (VAD/clipping suspended)';
      else if (vad.babblePaused) micState = 'on — VAD paused for babble';
      else micState = 'on — live';
    }
    $('diagMicState').textContent = micState;
    $('diagMicDb').textContent = mic.on ? (playback.active ? 'paused' : `${mic.db.toFixed(1)} dBFS`) : '—';
    $('diagMicFloor').textContent = mic.floorReady ? `${mic.floor.toFixed(1)} dB` : (mic.calibrating ? 'calibrating (0.5 s)…' : '—');
    $('diagMicThresholds').textContent = mic.floorReady
      ? `start ${(mic.floor + 8).toFixed(1)} dB · end ${(mic.floor + 4).toFixed(1)} dB`
      : '— (adaptive floor calibrates for 500 ms)';
    $('diagVadTiming').textContent = 'start 120 ms · end 700 ms at floor+4 · calibrate 500 ms · max 15 s';
    let speechText = 'silent';
    if (mic.calibrating) speechText = 'calibrating floor';
    else if (playback.active) speechText = 'suspended for playback';
    else if (vad.babblePaused) speechText = 'suspended for babble';
    else if (vad.speaking) speechText = 'speech active';
    else speechText = 'listening (idle)';
    const recState = vad.activeHandle && vad.activeHandle.recorder ? vad.activeHandle.recorder.state : 'idle';
    $('diagVadState').textContent = `${speechText} · recorder ${recState}`;
    $('diagAudioMime').textContent = caps.recorder ? (mic.chosenMime || (mic.on ? 'browser default' : 'not selected')) : 'MediaRecorder unavailable';

    let camState = 'off';
    if (camera.starting) camState = 'starting…';
    else if (camera.on) camState = playback.active ? 'on — live preview dimmed, detection/clipping paused' : 'on — live';
    $('diagCamState').textContent = camState;
    $('diagMotionState').textContent = camera.motionActive ? 'MOTION' : (playback.active && camera.on ? 'IDLE (paused for playback)' : 'IDLE');
    $('diagMotionScore').textContent = `${camera.score.toFixed(1)}%`;
    $('diagMotionThresholds').textContent = 'start >2% for 2 frames · end <1% for 600 ms';
    $('diagLumDelta').textContent = '18 / 255 luminance';
    $('diagCamFps').textContent = camera.on ? camera.fps.toFixed(1) : '0.0';
    $('diagCamFrame').textContent = `${FRAME_W} × ${FRAME_H} analysis canvas`;
    $('diagVideoMime').textContent = caps.recorder ? (camera.chosenMime || (camera.on ? 'browser default' : 'not selected')) : 'MediaRecorder unavailable';
    $('diagCentroid').textContent = camera.centroid ? `x ${camera.centroid.x.toFixed(2)}, y ${camera.centroid.y.toFixed(2)}` : '—';

    $('diagAccelStatus').textContent = motion.live ? 'live' : els.accelStatus.textContent;
    $('diagAccelXyz').textContent = motion.x != null ? `${motion.x.toFixed(2)} / ${motion.y.toFixed(2)} / ${motion.z.toFixed(2)}` : '— / — / —';
    $('diagAccelDetail').textContent = els.accelDetail.textContent || '—';
    $('diagEmotion').textContent = state.emotion;
    const holdLeft = state.hold.active ? Math.max(0, (state.hold.until - nowPerf()) / 1000) : 0;
    $('diagHold').textContent = state.hold.active ? `${holdLeft.toFixed(1)} s left · source ${state.hold.source}` : 'none';
    $('diagLastGesture').textContent = state.lastGesture
      ? `${state.lastGesture.name} → ${state.lastGesture.emotion} · ${formatClock(state.lastGesture.time)}`
      : 'none';
    $('diagPlayback').textContent = playback.active && playback.clip
      ? `active — ${playback.clip.id}${playback.media && playback.media.paused ? ' (paused)' : ''}`
      : 'idle';
    $('diagClips').textContent = `${clips.length} clips · ${formatBytes(totalClipBytes)} (cap 50 clips / 200 MB)`;
    $('diagFeedCount').textContent = `${els.activityFeed.children.length} entries (max 200; ${feedTotalEvents} total events)`;
  }

  function onGlobalKeyDown(e) {
    if (e.defaultPrevented) return;
    if (e.key === 'Escape') {
      if (playback.active) {
        e.preventDefault();
        closePlayback('escape');
        return;
      }
      if (!els.diagOverlay.hidden) { e.preventDefault(); closeOverlay(els.diagOverlay); return; }
      if (!els.helpOverlay.hidden) { e.preventDefault(); closeOverlay(els.helpOverlay); return; }
      if (!els.legendOverlay.hidden) { e.preventDefault(); closeOverlay(els.legendOverlay); return; }
      if (!els.controlsOverlay.hidden) { e.preventDefault(); closeOverlay(els.controlsOverlay); return; }
      return;
    }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const target = e.target;
    const tag = target && target.tagName ? target.tagName.toLowerCase() : '';
    if (tag === 'input' || tag === 'textarea' || tag === 'select' || (target && target.isContentEditable)) return;
    // Controls drawer allows emotion shortcuts; playback/help/legend/diagnostics overlay it.
    if (!els.playbackOverlay.hidden || !els.helpOverlay.hidden || !els.legendOverlay.hidden || !els.diagOverlay.hidden) return;
    let emotion = null;
    if (e.key >= '1' && e.key <= '9') {
      emotion = EMOTIONS[Number(e.key) - 1];
    } else if (e.key === '0') {
      emotion = 'proud';
    }
    if (emotion) {
      e.preventDefault();
      triggerEmotion(emotion, 'manual');
    }
  }

  // ---------------------------------------------------------------------------
  // Lifecycle / cleanup
  // ---------------------------------------------------------------------------
  function cleanupAllMedia() {
    stopBabble('pagehide');
    if (playback.active) {
      playback.suppressPause = true;
      const m = playback.media;
      if (m) {
        try { m.pause(); } catch (err) { /* ignore */ }
        try { m.removeAttribute('src'); m.load(); } catch (err) { /* ignore */ }
      }
      playback.active = false;
      playback.media = null;
      els.playbackOverlay.hidden = true;
    }
    if (mic.on || mic.starting) {
      stopMic('pagehide');
    }
    if (camera.on || camera.starting) {
      stopCamera('pagehide');
    }
    if (audio.ctx) {
      try { audio.ctx.close(); } catch (err) { /* ignore */ }
      audio.ctx = null;
      audio.master = null;
    }
  }

  // ---------------------------------------------------------------------------
  // Wiring & initialization
  // ---------------------------------------------------------------------------
  function wireUi() {
    // Picker buttons
    els.emotionPicker.addEventListener('click', (e) => {
      const btn = e.target.closest('.emotion-btn');
      if (!btn) return;
      warmAudio();
      triggerEmotion(btn.dataset.emotion, 'manual');
    });

    // Device toggles
    els.micToggle.addEventListener('click', () => {
      warmAudio();
      if (mic.on || mic.starting) {
        stopMic('user');
      } else {
        startMic();
      }
    });
    els.camToggle.addEventListener('click', () => {
      warmAudio();
      if (camera.on || camera.starting) {
        stopCamera('user');
      } else {
        startCamera();
      }
    });
    els.voiceToggle.addEventListener('click', () => {
      warmAudio();
      toggleVoice();
    });

    // Clip library actions
    els.clipList.addEventListener('click', (e) => {
      const btn = e.target.closest('button[data-action]');
      if (!btn) return;
      const row = btn.closest('.clip-row');
      if (!row) return;
      const id = row.dataset.id;
      const clip = clips.find((c) => c.id === id);
      if (!clip) return;
      if (btn.dataset.action === 'play') {
        openPlayback(clip);
      } else if (btn.dataset.action === 'delete') {
        deleteClip(id);
      }
    });
    els.clearClipsBtn.addEventListener('click', () => {
      clearAllClips();
    });

    // Stage pointer events
    els.stage.addEventListener('pointerdown', onStagePointerDown);
    els.stage.addEventListener('pointermove', onStagePointerMove);
    els.stage.addEventListener('pointerup', onStagePointerUp);
    els.stage.addEventListener('pointercancel', onStagePointerCancel);
    els.stage.addEventListener('pointerleave', onStagePointerLeave);
    els.stage.addEventListener('click', () => initMotionPermission());
    els.stage.addEventListener('contextmenu', (e) => e.preventDefault());
    els.stage.addEventListener('dragstart', (e) => e.preventDefault());

    // Overlays
    els.controlsBtn.addEventListener('click', () => {
      if (els.controlsOverlay.hidden) openOverlay(els.controlsOverlay);
      else closeOverlay(els.controlsOverlay);
    });
    els.helpBtn.addEventListener('click', () => openOverlay(els.helpOverlay));
    els.legendBtn.addEventListener('click', () => openOverlay(els.legendOverlay));
    els.diagBtn.addEventListener('click', () => {
      if (els.diagOverlay.hidden) openOverlay(els.diagOverlay);
      else closeOverlay(els.diagOverlay);
    });
    document.querySelectorAll('[data-close]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const overlay = $(btn.dataset.close);
        if (overlay) closeOverlay(overlay);
      });
    });
    [els.controlsOverlay, els.helpOverlay, els.legendOverlay, els.diagOverlay].forEach((overlay) => {
      overlay.addEventListener('click', (e) => {
        if (e.target === overlay) closeOverlay(overlay);
      });
    });

    // Keyboard
    document.addEventListener('keydown', onGlobalKeyDown);

    // AudioContext may only be unlocked/resumed from a user gesture.
    document.addEventListener('pointerdown', warmAudio, { capture: true, passive: true });
    document.addEventListener('keydown', warmAudio, { capture: true });
    document.addEventListener('click', warmAudio, { capture: true });

    // Page lifecycle: release hardware tracks on hide/unload.
    window.addEventListener('pagehide', cleanupAllMedia);
    window.addEventListener('beforeunload', cleanupAllMedia);
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'hidden') {
        // Do not leave active hardware streams running while page is hidden/closed.
        // (Media streams are re-requested only by explicit user toggles.)
        if (mic.on) stopMic('hidden');
        if (camera.on) stopCamera('hidden');
      }
    });

    window.addEventListener('resize', drawTimeline, { passive: true });
  }

  function init() {
    initCameraCanvas();
    initEnvironmentNotice();
    initAccelInitialState();
    renderClipList();
    updateEmotionUI();
    updateMicUiState();
    updateCamUiState();
    updateMotionUi();
    updateCaptureSummary();
    initAvatarSvg();
    wireUi();
    wirePlayer();
    logEvent('SYSTEM', 'Mo-Chan ready — local-only session; no permissions requested on load');
    if (!caps.recorder) logEvent('ERROR', 'MediaRecorder unavailable — clip saving disabled');
    if (!caps.secure) logEvent('ERROR', 'insecure context — camera, microphone, and motion sensors unavailable');
    drawTimeline();
    requestAnimationFrame(frame);
    setInterval(() => {
      if (!els.diagOverlay.hidden) updateDiagnostics();
    }, 220);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, { once: true });
  } else {
    init();
  }
})();
