/*
  Mo-Chan — Big-Eye Motion Buddy
  Produced: 2026-12-28 21:12 CET (UTC+01:00)
  Author / Model: Muse Spark 1.3 Contributor
  File: app.js — vanilla JS. All animation, sensing, synthesis and recording happen locally.
*/
(function () {
  'use strict';

  /* =====================================================================
     Utilities
     ===================================================================== */
  const $ = (id) => document.getElementById(id);
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const lerp = (a, b, t) => a + (b - a) * t;
  const rand = (a, b) => a + Math.random() * (b - a);
  const pad2 = (n) => String(n).padStart(2, '0');

  function formatClock(ts) {
    const d = new Date(ts == null ? Date.now() : ts);
    return pad2(d.getHours()) + ':' + pad2(d.getMinutes()) + ':' + pad2(d.getSeconds());
  }
  function formatDuration(sec) {
    if (!isFinite(sec) || sec < 0) sec = 0;
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return m + ':' + pad2(s);
  }
  function formatBytes(n) {
    if (!isFinite(n) || n <= 0) return '0 B';
    if (n < 1024) return Math.round(n) + ' B';
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KB';
    return (n / (1024 * 1024)).toFixed(2) + ' MB';
  }
  function fmtDb(db) {
    if (!isFinite(db) || db <= -99) return '−∞';
    return (db < 0 ? '−' : '') + Math.abs(db).toFixed(1);
  }
  function shortMime(m) { return m ? m : 'browser default'; }

  /* =====================================================================
     DOM references
     ===================================================================== */
  const stageEl = $('stage');
  const overlayEl = $('playbackOverlay');
  const pausedBadge = $('pausedBadge');
  const helpModal = $('helpModal');
  const feedEl = $('feed');
  const clipListEl = $('clipList');
  const timelineCanvas = $('timeline');
  const previewEl = $('preview');
  const cameraPanel = $('cameraPanel');

  const emotionNameEl = $('emotionName');
  const hudEmotionEl = $('hudEmotion');
  const lastGestureEl = $('lastGesture');
  const dEmotionEl = $('dEmotion');
  const dGestureEl = $('dGesture');
  const diagEmotionEl = $('diagEmotion');
  const diagGestureEl = $('diagGesture');

  const emotionBtns = Array.from(document.querySelectorAll('.emotion-btn'));

  /* =====================================================================
     Emotion definitions (numeric, interpolated every frame)
     ===================================================================== */
  const KEY_ORDER = ['idle', 'curious', 'happy', 'surprised', 'sleepy', 'grumpy', 'shy', 'excited', 'dizzy', 'proud'];

  const EMOTION_DEFS = {
    idle: {
      lid: 0.08, lidSlant: 0,
      browLiftL: 0, browLiftR: 0, browInnerL: 0, browInnerR: 0,
      gazeX: 0, gazeY: 0,
      pupilL: 1, pupilR: 1, irisScale: 1, glint: 1, eyeScale: 1,
      blush: 0, star: 0, spiral: 0, wobble: 0,
      headY: 0, headTilt: 0, bounce: 0,
      mouthW: 32, mouthOpen: 0, mouthCurve: 7, mouthWave: 0
    },
    curious: {
      lid: 0.02, lidSlant: 0,
      browLiftL: 16, browLiftR: 1, browInnerL: -4, browInnerR: 0,
      gazeX: 0.1, gazeY: -0.16,
      pupilL: 0.72, pupilR: 1.13, irisScale: 1, glint: 1.15, eyeScale: 1.02,
      blush: 0.04, star: 0, spiral: 0, wobble: 0,
      headY: -2, headTilt: -5, bounce: 2,
      mouthW: 20, mouthOpen: 14, mouthCurve: 0, mouthWave: 0
    },
    happy: {
      lid: 0.36, lidSlant: -0.12,
      browLiftL: 9, browLiftR: 9, browInnerL: -5, browInnerR: -5,
      gazeX: 0, gazeY: -0.04,
      pupilL: 1, pupilR: 1, irisScale: 1, glint: 1.5, eyeScale: 1.03,
      blush: 0.4, star: 0, spiral: 0, wobble: 0,
      headY: -3, headTilt: 0, bounce: 3.2,
      mouthW: 46, mouthOpen: 0, mouthCurve: 24, mouthWave: 0
    },
    surprised: {
      lid: -0.18, lidSlant: 0,
      browLiftL: 26, browLiftR: 26, browInnerL: -2, browInnerR: -2,
      gazeX: 0, gazeY: 0,
      pupilL: 1, pupilR: 1, irisScale: 0.94, glint: 0.85, eyeScale: 1.14,
      blush: 0.05, star: 0, spiral: 0, wobble: 0,
      headY: -5, headTilt: 0, bounce: 0,
      mouthW: 22, mouthOpen: 34, mouthCurve: 0, mouthWave: 0
    },
    sleepy: {
      lid: 0.62, lidSlant: 0.15,
      browLiftL: -3, browLiftR: -3, browInnerL: 8, browInnerR: 8,
      gazeX: 0, gazeY: 0.2,
      pupilL: 1, pupilR: 1, irisScale: 1, glint: 0.75, eyeScale: 0.98,
      blush: 0.1, star: 0, spiral: 0, wobble: 0,
      headY: 11, headTilt: 6, bounce: 0.8,
      mouthW: 28, mouthOpen: 31, mouthCurve: -4, mouthWave: 0
    },
    grumpy: {
      lid: 0.34, lidSlant: 0.9,
      browLiftL: -5, browLiftR: -5, browInnerL: 25, browInnerR: 25,
      gazeX: 0, gazeY: 0.05,
      pupilL: 1, pupilR: 1, irisScale: 1, glint: 0.85, eyeScale: 1,
      blush: 0, star: 0, spiral: 0, wobble: 0,
      headY: 3, headTilt: -2, bounce: 0,
      mouthW: 32, mouthOpen: 0, mouthCurve: -17, mouthWave: 0
    },
    shy: {
      lid: 0.15, lidSlant: -0.1,
      browLiftL: 4, browLiftR: 4, browInnerL: -7, browInnerR: -7,
      gazeX: 0.86, gazeY: 0.28,
      pupilL: 0.9, pupilR: 0.9, irisScale: 1, glint: 1.1, eyeScale: 0.98,
      blush: 0.95, star: 0, spiral: 0, wobble: 0,
      headY: 6, headTilt: 8, bounce: 0,
      mouthW: 24, mouthOpen: 0, mouthCurve: 8, mouthWave: 4.5
    },
    excited: {
      lid: -0.04, lidSlant: -0.1,
      browLiftL: 14, browLiftR: 14, browInnerL: -5, browInnerR: -5,
      gazeX: 0, gazeY: -0.08,
      pupilL: 1, pupilR: 1, irisScale: 1, glint: 1.35, eyeScale: 1.12,
      blush: 0.35, star: 1, spiral: 0, wobble: 0,
      headY: -4, headTilt: 0, bounce: 8.5,
      mouthW: 46, mouthOpen: 30, mouthCurve: 14, mouthWave: 0
    },
    dizzy: {
      lid: 0.1, lidSlant: 0,
      browLiftL: 2, browLiftR: -1, browInnerL: 0, browInnerR: 0,
      gazeX: 0, gazeY: 0,
      pupilL: 0.92, pupilR: 0.92, irisScale: 1, glint: 0.4, eyeScale: 1,
      blush: 0.12, star: 0, spiral: 1, wobble: 1,
      headY: 0, headTilt: 0, bounce: 1.2,
      mouthW: 32, mouthOpen: 0, mouthCurve: 5, mouthWave: 5.5
    },
    proud: {
      lid: 0.3, lidSlant: -0.15,
      browLiftL: 12, browLiftR: 12, browInnerL: -8, browInnerR: -8,
      gazeX: 0, gazeY: -0.28,
      pupilL: 1, pupilR: 1, irisScale: 1, glint: 1.25, eyeScale: 1,
      blush: 0.22, star: 0.55, spiral: 0, wobble: 0,
      headY: -17, headTilt: -4, bounce: 1.6,
      mouthW: 39, mouthOpen: 0, mouthCurve: 18, mouthWave: 0
    }
  };

  const state = {
    emotion: 'idle',
    holdUntil: 0,
    holdSource: null,
    cur: Object.assign({}, EMOTION_DEFS.idle),
    lastSelfEmotion: null
  };

  /* =====================================================================
     Activity feed + timeline markers
     ===================================================================== */
  const MAX_FEED = 200;
  const feedCount = { total: 0 };

  const timeline = {
    intervals: [],
    ticks: [],
    open(type, ts) {
      if (type === 'audio' || type === 'motion') this.close(type, ts);
      this.intervals.push({ type, start: ts, end: null });
      this.trim(ts);
    },
    close(type, ts) {
      for (let i = this.intervals.length - 1; i >= 0; i--) {
        const iv = this.intervals[i];
        if (iv.type === type && iv.end === null) { iv.end = ts; break; }
      }
    },
    tick(ts) { this.ticks.push(ts); this.trim(ts); },
    trim(now) {
      const cutoff = now - 75000;
      while (this.intervals.length && this.intervals[0].end !== null && this.intervals[0].end < cutoff) this.intervals.shift();
      while (this.ticks.length && this.ticks[0] < cutoff) this.ticks.shift();
    }
  };

  function logEvent(category, message) {
    const ts = Date.now();
    const row = document.createElement('div');
    row.className = 'feed-row';
    const t = document.createElement('span');
    t.className = 'feed-time';
    t.textContent = formatClock(ts);
    const c = document.createElement('span');
    c.className = 'feed-cat cat-' + category.replace(/[^A-Z]/gi, '');
    c.textContent = category;
    const m = document.createElement('span');
    m.className = 'feed-msg';
    m.textContent = message;
    row.appendChild(t); row.appendChild(c); row.appendChild(m);
    feedEl.appendChild(row);
    while (feedEl.children.length > MAX_FEED) feedEl.removeChild(feedEl.firstElementChild);
    feedEl.scrollTop = feedEl.scrollHeight;
    feedCount.total++;
    timeline.tick(ts);
    updateLogCountUI();
    return ts;
  }

  function updateLogCountUI() {
    const shown = feedEl.children.length;
    $('feedCount').textContent = String(shown);
    $('dFeedCount').textContent = shown + (shown === 1 ? ' event' : ' events');
    $('diagLogCount').textContent = shown + ' / ' + MAX_FEED + ' entries (total ' + feedCount.total + ')';
  }

  /* =====================================================================
     Idle-life / deliberate-input bookkeeping
     ===================================================================== */
  let lastDeliberateInput = Date.now();
  let idleMode = false;
  let nextSelfAt = 0;

  function noteInput() {
    lastDeliberateInput = Date.now();
    if (idleMode) { idleMode = false; nextSelfAt = 0; }
  }

  /* =====================================================================
     Avatar rendering
     ===================================================================== */
  const reducedMQ = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
  let reducedMotion = !!(reducedMQ && reducedMQ.matches);
  if (reducedMQ) {
    const onChange = (e) => { reducedMotion = e.matches; };
    if (reducedMQ.addEventListener) reducedMQ.addEventListener('change', onChange);
    else if (reducedMQ.addListener) reducedMQ.addListener(onChange);
  }

  const el = {
    avatar: $('avatar'),
    cube: $('cube'),
    eyeL: { halo: $('eyeHaloL'), shape: $('eyeShapeL') },
    eyeR: { halo: $('eyeHaloR'), shape: $('eyeShapeR') },
    mouth: $('mouth'),
    mouthHalo: $('mouthHalo'),
    blushL: $('blushL'),
    blushR: $('blushR'),
    sparks: Array.from(document.querySelectorAll('#avatar .spark')),
    deskShadow: $('deskShadow')
  };

  const MINI = {
    screenCx: 280,
    eyeCy: 272,
    eyeLx: 224,
    eyeRx: 336,
    eyeW: 64,
    eyeH: 74,
    mouthCy: 326,
    sparkPos: [[182, 224], [378, 226], [202, 208], [358, 210]]
  };

  // Runtime avatar state
  const pointerGaze = { x: 0, y: 0, active: false, lastMove: -1e9 };
  const gaze = { x: 0, y: 0 };
  const drift = { x: 0, y: 0 };
  let nextDriftAt = 0;
  const blink = { active: false, start: 0, dur: 170, depth: 1 };
  let nextBlinkAt = performance.now() + rand(1200, 3200);
  let nextFlickAt = performance.now() + rand(2500, 6000);
  const flick = { start: -1e9, dur: 480 };
  let spiralAngle = 0;
  const ambient = {
    loudness: 0,
    motionGaze: { x: 0, y: 0, until: 0 }
  };
  const tiltSpring = { x: 0, y: 0, vx: 0, vy: 0, targetX: 0, targetY: 0 };
  let accelEnergy = 0;

  function updateEmotionUI() {
    const emo = state.emotion;
    emotionNameEl.textContent = emo;
    hudEmotionEl.textContent = emo;
    dEmotionEl.textContent = emo;
    diagEmotionEl.textContent = emo;
    for (const b of emotionBtns) {
      const on = b.dataset.emotion === emo;
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    }
  }

  function triggerEmotion(name, source, holdMs, opts) {
    opts = opts || {};
    if (!EMOTION_DEFS[name]) return;
    const prev = state.emotion;
    const nowMs = Date.now();
    if (name === 'idle') {
      state.emotion = 'idle';
      state.holdUntil = 0;
      state.holdSource = null;
      if (prev !== 'idle') {
        logEvent('EMOTION', prev + ' → idle' + (source === 'manual-idle' || source === 'manual' ? ' (manual)' : ''));
      }
      updateEmotionUI();
      return;
    }
    state.emotion = name;
    state.holdUntil = nowMs + (holdMs || 4000);
    state.holdSource = source || 'manual';
    if (source === 'self') {
      logEvent('IDLE', 'self-trigger: ' + prev + ' → ' + name + ' (self)');
    } else if (source === 'ambient') {
      if (prev !== name) logEvent('EMOTION', prev + ' → ' + name + ' (ambient)');
    } else if (source === 'shake') {
      logEvent('EMOTION', prev + ' → ' + name + ' (shake)');
    } else {
      logEvent('EMOTION', prev + ' → ' + name);
    }
    updateEmotionUI();
    if (opts.babble) triggerBabble(source === 'self' || source === 'ambient' ? false : true);
  }

  function setRoundedRect(rectEl, cx, cy, w, h, rx, rot) {
    w = Math.max(1, w); h = Math.max(1, h);
    rectEl.setAttribute('x', (cx - w / 2).toFixed(2));
    rectEl.setAttribute('y', (cy - h / 2).toFixed(2));
    rectEl.setAttribute('width', w.toFixed(2));
    rectEl.setAttribute('height', h.toFixed(2));
    rectEl.setAttribute('rx', Math.max(1, rx).toFixed(2));
    if (rot) rectEl.setAttribute('transform', 'rotate(' + rot.toFixed(1) + ' ' + cx.toFixed(2) + ' ' + cy.toFixed(2) + ')');
    else rectEl.removeAttribute('transform');
  }

  function buildMouthPath(cx, cy, w, openH, curve, wave, phase) {
    const N = 16;
    if (openH < 4) {
      const pts = [];
      for (let i = 0; i <= N; i++) {
        const u = i / N;
        const x = cx - w + 2 * w * u;
        const s = Math.sin(Math.PI * u);
        const y = cy + curve * s + wave * Math.sin(u * Math.PI * 3 + phase) * s;
        pts.push(x.toFixed(1) + ' ' + y.toFixed(1));
      }
      return 'M ' + pts.join(' L ');
    }
    const pts = [];
    for (let i = 0; i <= N; i++) {
      const u = i / N;
      const x = cx - w + 2 * w * u;
      const arch = 1 - Math.pow(Math.abs(u * 2 - 1), 1.6);
      const s = Math.sin(Math.PI * u);
      const y = cy - openH * 0.42 * arch - curve * 0.08 * s + wave * 0.4 * Math.sin(u * Math.PI * 3 + phase) * s;
      pts.push(x.toFixed(1) + ' ' + y.toFixed(1));
    }
    for (let i = N; i >= 0; i--) {
      const u = i / N;
      const x = cx - w + 2 * w * u;
      const arch = 1 - Math.pow(Math.abs(u * 2 - 1), 1.6);
      const s = Math.sin(Math.PI * u);
      const y = cy + openH * 0.62 * arch + curve * 0.55 * arch + wave * Math.sin(u * Math.PI * 3 + phase) * s;
      pts.push(x.toFixed(1) + ' ' + y.toFixed(1));
    }
    return 'M ' + pts.join(' L ') + ' Z';
  }

  function updateGazeAndAmbient(t, dt, nowMs, explicitActive) {
    // Pointer target or slow idle drift
    let gx, gy;
    if (pointerGaze.active && (t - pointerGaze.lastMove) < 2600) {
      const w = explicitActive ? 0.35 : 1;
      gx = pointerGaze.x * w;
      gy = pointerGaze.y * w;
    } else {
      gx = drift.x;
      gy = drift.y;
    }
    const k = 1 - Math.exp(-dt * 7.5);
    gaze.x += (gx - gaze.x) * k;
    gaze.y += (gy - gaze.y) * k;

    // Ambient loudness decay when inactive
    if (!mic.on || playbackActive || mic.babblePaused || babble.active) {
      ambient.loudness *= Math.exp(-dt * 4);
    }
    // Accel energy decay
    accelEnergy *= Math.exp(-dt * 5);
  }

  function renderAvatar(t, dt) {
    const nowMs = Date.now();
    const s = state.cur;
    const rm = reducedMotion ? 0.32 : 1;
    const explicitActive = nowMs < state.holdUntil && state.holdSource !== 'ambient';

    // blink curve
    let blinkAdd = 0;
    if (blink.active) {
      const p = (t - blink.start) / (blink.dur * (reducedMotion ? 1.25 : 1));
      if (p >= 1) { blink.active = false; }
      else blinkAdd = Math.sin(Math.PI * p) * blink.depth;
    }

    // Idle flick: a tiny quick eye nudge + cube twitch (minimal stand-in for ear/brow flicks)
    let flickVal = 0;
    if (t - flick.start < flick.dur) {
      const p = (t - flick.start) / flick.dur;
      flickVal = Math.sin(p * Math.PI * 2) * Math.exp(-p * 3.2);
    }

    const loud = explicitActive ? 0 : ambient.loudness;
    const sizeBoost = 1 + 0.16 * loud;
    const lidAmbient = -0.1 * loud;
    const motionActiveNow = !explicitActive && nowMs < ambient.motionGaze.until;

    updateGazeAndAmbient(t, dt, nowMs, explicitActive);

    // Gaze vector in pixels, clamped so both eyes stay inside the screen face
    let vx = gaze.x * 26 + s.gazeX * 30;
    let vy = gaze.y * 22 + s.gazeY * 26;
    if (motionActiveNow) {
      vx += ambient.motionGaze.x * 22;
      vy += ambient.motionGaze.y * 18;
    }
    vx += tiltSpring.x * 0.7 + flickVal * 3;
    vy += tiltSpring.y * 0.55;
    const vmag = Math.hypot(vx, vy);
    const MAX_GAZE = 32;
    if (vmag > MAX_GAZE) { vx = (vx / vmag) * MAX_GAZE; vy = (vy / vmag) * MAX_GAZE; }

    // Cube transform: gentle breath, emotion pose, spring tilt, bounce
    const breath = Math.sin(t * 0.0019) * 0.012 * rm;
    const bounceY = -Math.abs(Math.sin(t * 0.0065)) * s.bounce * rm;
    const wobbleRot = s.wobble ? Math.sin(t * 0.012) * 6 * rm : 0;
    const accelLift = -Math.min(5, accelEnergy * 5) * rm;
    const headSway = Math.sin(t * 0.0007) * 1.3 * rm;
    const headX = gaze.x * 10 + tiltSpring.x * 0.42 + flickVal * 2;
    const headY = s.headY * 0.9 + gaze.y * 5 + bounceY + accelLift;
    const headRot = s.headTilt * 0.85 + tiltSpring.x * 0.22 + wobbleRot + headSway + flickVal * 2.4;
    const cubeScale = 1 + breath * 0.6;
    el.cube.setAttribute('transform',
      'translate(' + headX.toFixed(2) + ' ' + headY.toFixed(2) + ') ' +
      'translate(280 290) rotate(' + headRot.toFixed(2) + ') scale(' + cubeScale.toFixed(4) + ') translate(-280 -290)');

    spiralAngle = (spiralAngle + dt * (reducedMotion ? 220 : 520)) % 360;

    const lidEff = clamp(s.lid + blinkAdd + lidAmbient, -0.3, 1.12);
    for (const side of ['L', 'R']) {
      const eye = side === 'L' ? el.eyeL : el.eyeR;
      const baseX = side === 'L' ? MINI.eyeLx : MINI.eyeRx;
      const pScale = (side === 'L' ? s.pupilL : s.pupilR) * sizeBoost;
      let w = MINI.eyeW * s.eyeScale * pScale;
      let h = MINI.eyeH * s.eyeScale;
      if (lidEff >= 0) h *= Math.max(0.08, 1 - Math.min(lidEff, 0.92));
      else h *= (1 - lidEff);
      w = Math.max(16, w);
      h = Math.max(8, h);

      let cx = baseX + vx;
      let cy = MINI.eyeCy + vy;

      // Minimal reinterpretation of brow cues: curious raises one eye, grumpy/shy shift subtly
      const lift = side === 'L' ? s.browLiftL : s.browLiftR;
      cy -= lift * 0.11;
      const inner = side === 'L' ? s.browInnerL : s.browInnerR;
      cy += inner * 0.1;

      // Dizzy: spinning + orbiting rounded-square eyes
      let rot = (side === 'L' ? -1 : 1) * s.lidSlant * 16;
      if (s.spiral > 0.001) {
        const ang = ((side === 'L' ? spiralAngle : -spiralAngle) * Math.PI) / 180;
        const rad = 9 * s.spiral;
        cx += Math.cos(ang) * rad;
        cy += Math.sin(ang) * rad * 0.65;
        rot += (side === 'L' ? spiralAngle : -spiralAngle) * s.spiral;
      }

      const rx = Math.min(w, h) * 0.28;
      const gl = s.glint;
      const haloPad = 8 + Math.max(0, gl - 1) * 11;
      const haloOpacity = clamp(0.15 + (gl - 0.75) * 0.16 + loud * 0.08 + s.star * 0.05, 0.07, 0.45);
      setRoundedRect(eye.shape, cx, cy, w, h, rx, rot);
      setRoundedRect(eye.halo, cx, cy, w + haloPad * 2, h + haloPad * 2, rx + haloPad * 0.75, rot);
      eye.halo.style.opacity = haloOpacity.toFixed(3);
      eye.shape.style.opacity = '1';
    }

    // Tiny sparkles (excited / proud)
    const star = clamp(s.star, 0, 1);
    for (let i = 0; i < el.sparks.length; i++) {
      const node = el.sparks[i];
      const pos = MINI.sparkPos[i % MINI.sparkPos.length];
      const pulse = 0.65 + 0.35 * Math.sin(t * 0.006 + i * 1.7);
      const sc = star > 0.02 ? (0.55 + 0.45 * pulse) * star : 0.001;
      node.setAttribute('transform', 'translate(' + pos[0] + ' ' + pos[1] + ') scale(' + sc.toFixed(3) + ')');
      node.style.opacity = star > 0.02 ? clamp(0.45 + 0.55 * pulse, 0, 1).toFixed(3) : '0';
    }

    // Soft pink blush on the screen for shy / happy
    const blushOpacity = clamp(s.blush * 0.82, 0, 1).toFixed(3);
    el.blushL.setAttribute('opacity', blushOpacity);
    el.blushR.setAttribute('opacity', blushOpacity);

    // Tiny mouth (expression only; optional animated wobble during babble)
    let openH = s.mouthOpen;
    let w = s.mouthW;
    let curve = s.mouthCurve + Math.sin(t * 0.0019) * 1.0 * rm;
    let wave = s.mouthWave;
    const phase = t * 0.006;
    if (babble.active) {
      openH += 6 + 7 * Math.abs(Math.sin(t * 0.02));
      wave += 2.5;
    }
    if (s.wobble) {
      curve += Math.sin(t * 0.012) * 3;
      wave = Math.max(wave, 4);
    }
    const mo = openH * 0.62;
    const d = buildMouthPath(MINI.screenCx, MINI.mouthCy, w * 0.7, mo, curve * 0.58, wave * 0.5, phase);
    el.mouth.setAttribute('d', d);
    el.mouthHalo.setAttribute('d', d);
    if (mo >= 4) {
      el.mouth.setAttribute('fill', '#e6fbff');
      el.mouth.setAttribute('stroke', '#e6fbff');
      el.mouth.setAttribute('stroke-width', '4');
      el.mouthHalo.setAttribute('fill', '#67e8f9');
      el.mouthHalo.setAttribute('stroke', '#67e8f9');
      el.mouthHalo.setAttribute('stroke-width', '12');
      el.mouthHalo.setAttribute('opacity', '0.22');
    } else {
      el.mouth.setAttribute('fill', 'none');
      el.mouth.setAttribute('stroke', '#dcfaff');
      el.mouth.setAttribute('stroke-width', '7');
      el.mouthHalo.setAttribute('fill', 'none');
      el.mouthHalo.setAttribute('stroke', '#67e8f9');
      el.mouthHalo.setAttribute('stroke-width', '15');
      el.mouthHalo.setAttribute('opacity', '0.26');
    }

    // Desk shadow reacts to bounce
    el.deskShadow.setAttribute('rx', (196 - Math.abs(bounceY) * 1.4).toFixed(1));
    el.deskShadow.setAttribute('opacity', clamp(0.82 - Math.abs(bounceY) * 0.02, 0.35, 0.9).toFixed(3));
  }

  /* =====================================================================
     Main animation frame
     ===================================================================== */
  let lastFrameT = performance.now();
  let lastTimelineDraw = 0;

  function frame(t) {
    const dt = Math.min(0.05, Math.max(0.001, (t - lastFrameT) / 1000));
    lastFrameT = t;
    const nowMs = Date.now();

    // ---- Emotion hold expiry ----
    if (state.holdUntil && nowMs >= state.holdUntil) {
      const prev = state.emotion;
      state.emotion = 'idle';
      state.holdUntil = 0;
      state.holdSource = null;
      logEvent('EMOTION', prev + ' → idle (auto)');
      updateEmotionUI();
    }

    // ---- Idle mode scheduling ----
    const isIdle = (nowMs - lastDeliberateInput) >= 5000;
    if (isIdle !== idleMode) {
      idleMode = isIdle;
      if (idleMode) nextSelfAt = nowMs + rand(6000, 12000);
    }
    const busyCapturing = babble.active ||
      (mic.on && (mic.speechActive || mic.calibrating)) ||
      (cam.on && cam.motionActive);
    if (idleMode && state.emotion === 'idle' && !(nowMs < state.holdUntil) && !playbackActive && !helpOpen && !busyCapturing) {
      if (!nextSelfAt) nextSelfAt = nowMs + rand(6000, 12000);
      if (nowMs >= nextSelfAt) {
        const choices = KEY_ORDER.filter((e) => e !== 'idle' && e !== state.lastSelfEmotion);
        const pick = choices[Math.floor(Math.random() * choices.length)];
        state.lastSelfEmotion = pick;
        nextSelfAt = nowMs + rand(6000, 12000);
        triggerEmotion(pick, 'self', 3500, { babble: Math.random() < 0.65 });
      }
    }

    // ---- Blink scheduling (2–6 s, irregular) ----
    if (!blink.active && t >= nextBlinkAt) {
      blink.active = true;
      blink.start = t;
      blink.dur = 170;
      blink.depth = rand(0.88, 1);
      nextBlinkAt = t + rand(2000, 6000);
    }

    // ---- Slow saccades / gaze drift ----
    if (t >= nextDriftAt) {
      const amp = idleMode ? 0.55 : 0.38;
      drift.x = rand(-amp, amp);
      drift.y = rand(-amp * 0.65, amp * 0.65);
      nextDriftAt = t + rand(1600, 3800);
    }

    // ---- Ear/brow flicks ----
    if (idleMode && t >= nextFlickAt) {
      flick.start = t;
      nextFlickAt = t + rand(3800, 9000);
    }

    // ---- Interpolate emotion state (smooth ~150–350 ms transitions) ----
    const target = EMOTION_DEFS[state.emotion];
    const k = 1 - Math.exp(-dt * 9);
    for (const key in target) {
      if (typeof target[key] === 'number') state.cur[key] += (target[key] - state.cur[key]) * k;
    }

    // ---- Tilt spring physics ----
    const springK = 26, springD = 6.5;
    tiltSpring.vx += ((tiltSpring.targetX - tiltSpring.x) * springK - tiltSpring.vx * springD) * dt;
    tiltSpring.vy += ((tiltSpring.targetY - tiltSpring.y) * springK - tiltSpring.vy * springD) * dt;
    tiltSpring.x += tiltSpring.vx * dt;
    tiltSpring.y += tiltSpring.vy * dt;

    renderAvatar(t, dt);

    // ---- Timeline redraw (~5 Hz) ----
    if (t - lastTimelineDraw > 200) {
      lastTimelineDraw = t;
      drawTimeline(nowMs);
    }

    requestAnimationFrame(frame);
  }

  /* =====================================================================
     Timeline canvas
     ===================================================================== */
  const timelineCtx = timelineCanvas.getContext('2d');
  function drawTimeline(nowMs) {
    const cssW = timelineCanvas.clientWidth || 300;
    const cssH = 42;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const pw = Math.round(cssW * dpr), ph = Math.round(cssH * dpr);
    if (timelineCanvas.width !== pw || timelineCanvas.height !== ph) {
      timelineCanvas.width = pw; timelineCanvas.height = ph;
    }
    const ctx = timelineCtx;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cssW, cssH);
    const WINDOW = 60000;
    const t0 = nowMs - WINDOW;
    const xOf = (ts) => ((ts - t0) / WINDOW) * cssW;
    // background grid
    ctx.fillStyle = 'rgba(125,145,210,0.10)';
    for (let i = 1; i < 6; i++) ctx.fillRect(Math.round((cssW * i) / 6), 0, 1, cssH);

    const rows = { audio: { y: 6, h: 8, color: '#22d3ee' }, motion: { y: 17, h: 8, color: '#fbbf24' }, playback: { y: 28, h: 8, color: '#a78bfa' } };
    for (const iv of timeline.intervals) {
      const row = rows[iv.type];
      if (!row) continue;
      const start = Math.max(iv.start, t0);
      const end = Math.min(iv.end == null ? nowMs : iv.end, nowMs);
      if (end < t0 || start > nowMs) continue;
      const x = xOf(start);
      const w = Math.max(2, xOf(end) - x);
      ctx.fillStyle = row.color;
      ctx.globalAlpha = iv.end == null ? 0.95 : 0.8;
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(x, row.y, w, row.h, 4); else ctx.rect(x, row.y, w, row.h);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
    // event ticks
    ctx.fillStyle = 'rgba(229,231,235,0.85)';
    for (const ts of timeline.ticks) {
      if (ts < t0) continue;
      const x = xOf(ts);
      ctx.beginPath();
      ctx.arc(x, 40, 1.4, 0, Math.PI * 2);
      ctx.fill();
    }
    // "now" line
    ctx.fillStyle = 'rgba(255,255,255,0.35)';
    ctx.fillRect(cssW - 1, 0, 1, cssH);
  }

  /* =====================================================================
     Pointer gaze + gesture recognizer (stage only)
     ===================================================================== */
  const gesture = {
    pointers: new Map(),
    multi: false,
    consumed: false,
    longFired: false,
    startT: 0, startX: 0, startY: 0,
    longTimer: null,
    pinchStart: 0,
    pinchTriggered: false,
    circ: { lastAngle: null, samples: [] },
    center: { x: 0, y: 0 },
    minR: 40
  };
  let pendingTap = null;
  let gestureLockUntil = 0;
  let gestureCooldownUntil = 0;
  let lastGestureLabel = '—';

  function updatePointerGazeFromEvent(e) {
    const r = stageEl.getBoundingClientRect();
    const cx = r.left + r.width / 2;
    const cy = r.top + r.height / 2;
    pointerGaze.x = clamp((e.clientX - cx) / (r.width * 0.42), -1, 1);
    pointerGaze.y = clamp((e.clientY - cy) / (r.height * 0.42), -1, 1);
    pointerGaze.lastMove = performance.now();
    pointerGaze.active = true;
  }

  function cancelPendingTap() {
    if (pendingTap) {
      clearTimeout(pendingTap.timer);
      pendingTap = null;
    }
  }

  function resetGestureState() {
    gesture.multi = false;
    gesture.consumed = false;
    gesture.longFired = false;
    gesture.pinchTriggered = false;
    gesture.circ = { lastAngle: null, samples: [] };
    if (gesture.longTimer) { clearTimeout(gesture.longTimer); gesture.longTimer = null; }
  }

  function setLastGesture(label, emotion, ts) {
    const time = formatClock(ts);
    lastGestureLabel = label + ' → ' + emotion;
    lastGestureEl.textContent = 'Last gesture: ' + label + ' → ' + emotion + ' · ' + time;
    dGestureEl.textContent = label + ' → ' + emotion + ' @ ' + time;
    diagGestureEl.textContent = label + ' → ' + emotion + ' @ ' + time;
  }

  function fireGesture(label, emotion) {
    if (playbackActive || helpOpen) return;
    const ts = Date.now();
    if (ts < gestureCooldownUntil) return;
    gestureCooldownUntil = ts + 140;
    cancelPendingTap();
    setLastGesture(label, emotion, ts);
    logEvent('GESTURE', label + ' → ' + emotion);
    noteInput();
    triggerEmotion(emotion, 'gesture', 4000, { babble: true });
  }

  function onStagePointerDown(e) {
    if (playbackActive || helpOpen) return;
    if (e.target && e.target.closest && e.target.closest('button, a, input, #playbackOverlay')) return;
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    ensureMotionOnInteraction();
    ensureAudioCtxFromGesture();
    updatePointerGazeFromEvent(e);
    const r = stageEl.getBoundingClientRect();
    gesture.center = { x: r.left + r.width / 2, y: r.top + r.height / 2 };
    gesture.minR = Math.min(r.width, r.height) * 0.13;
    try { stageEl.setPointerCapture(e.pointerId); } catch (_) { /* ignore */ }
    const nowT = performance.now();
    gesture.pointers.set(e.pointerId, {
      x: e.clientX, y: e.clientY,
      startX: e.clientX, startY: e.clientY,
      startT: nowT, pointerType: e.pointerType
    });
    if (gesture.pointers.size === 1) {
      gesture.consumed = false;
      gesture.multi = false;
      gesture.longFired = false;
      gesture.startT = nowT;
      gesture.startX = e.clientX;
      gesture.startY = e.clientY;
      gesture.circ = { lastAngle: null, samples: [] };
      if (gesture.longTimer) clearTimeout(gesture.longTimer);
      const pointerId = e.pointerId;
      gesture.longTimer = setTimeout(() => onLongPress(pointerId), 600);
    } else {
      if (gesture.longTimer) { clearTimeout(gesture.longTimer); gesture.longTimer = null; }
      gesture.multi = true;
      gesture.consumed = true;
      if (gesture.pointers.size === 2) {
        const arr = Array.from(gesture.pointers.values());
        gesture.pinchStart = Math.hypot(arr[0].x - arr[1].x, arr[0].y - arr[1].y);
        gesture.pinchTriggered = false;
      }
    }
    if (e.cancelable) e.preventDefault();
  }

  function onLongPress(pointerId) {
    gesture.longTimer = null;
    if (playbackActive || helpOpen) return;
    if (gesture.pointers.size !== 1) return;
    const p = gesture.pointers.get(pointerId);
    if (!p) return;
    if (gesture.multi || gesture.consumed || gesture.longFired) return;
    if (Math.hypot(p.x - gesture.startX, p.y - gesture.startY) > 14) return;
    gesture.longFired = true;
    gesture.consumed = true;
    fireGesture('long-press', 'grumpy');
  }

  function onStagePointerMove(e) {
    if (playbackActive) return;
    updatePointerGazeFromEvent(e);
    const p = gesture.pointers.get(e.pointerId);
    if (!p) return;
    p.x = e.clientX;
    p.y = e.clientY;
    if (gesture.pointers.size === 2) {
      if (!gesture.pinchTriggered) {
        const arr = Array.from(gesture.pointers.values());
        const dist = Math.hypot(arr[0].x - arr[1].x, arr[0].y - arr[1].y);
        if (gesture.pinchStart > 24) {
          const ratio = dist / gesture.pinchStart;
          if (ratio > 1.3 || ratio < 0.77) {
            gesture.pinchTriggered = true;
            fireGesture(ratio > 1 ? 'pinch out' : 'pinch in', 'dizzy');
          }
        }
      }
      return;
    }
    if (gesture.pointers.size === 1 && !gesture.multi && !gesture.consumed) {
      const moved = Math.hypot(p.x - gesture.startX, p.y - gesture.startY);
      if (moved > 14 && gesture.longTimer) {
        clearTimeout(gesture.longTimer);
        gesture.longTimer = null;
      }
      // Circular drag around stage center (>=270° within a sliding ~1.55 s window)
      const dx = p.x - gesture.center.x;
      const dy = p.y - gesture.center.y;
      const radius = Math.hypot(dx, dy);
      const nowT = performance.now();
      const circ = gesture.circ;
      if (radius >= gesture.minR) {
        const ang = Math.atan2(dy, dx);
        if (circ.lastAngle !== null) {
          let d = ang - circ.lastAngle;
          while (d > Math.PI) d -= Math.PI * 2;
          while (d < -Math.PI) d += Math.PI * 2;
          if (Math.abs(d) < Math.PI * 0.75) circ.samples.push({ t: nowT, d: d });
        }
        circ.lastAngle = ang;
        while (circ.samples.length && nowT - circ.samples[0].t > 1700) circ.samples.shift();
        let sweep = 0;
        for (const sp of circ.samples) sweep += sp.d;
        if (Math.abs(sweep) >= Math.PI * 1.5) { // 270 degrees
          gesture.consumed = true;
          if (gesture.longTimer) { clearTimeout(gesture.longTimer); gesture.longTimer = null; }
          fireGesture('circle', 'curious');
          return;
        }
      } else {
        circ.lastAngle = null;
      }
    }
  }

  function onStagePointerUp(e, canceled) {
    const p = gesture.pointers.get(e.pointerId);
    if (!p) return;
    const nowT = performance.now();
    gesture.pointers.delete(e.pointerId);
    if (gesture.pointers.size === 0 && gesture.longTimer) {
      clearTimeout(gesture.longTimer);
      gesture.longTimer = null;
    }
    if (canceled) {
      if (gesture.pointers.size === 0) resetGestureState();
      return;
    }
    if (gesture.pointers.size > 0) {
      gesture.multi = true;
      gesture.consumed = true;
      return;
    }
    // Last pointer up
    const sx = gesture.startX, sy = gesture.startY, startT = gesture.startT;
    const wasConsumed = gesture.consumed || gesture.multi || gesture.longFired;
    resetGestureState();
    if (wasConsumed) return;
    if (playbackActive || helpOpen) return;
    const dt = nowT - startT;
    const dx = p.x - sx;
    const dy = p.y - sy;
    const dist = Math.hypot(dx, dy);

    if (dt < 360 && dist < 14) {
      // tap / double-tap (single tap delayed ~260 ms to avoid double firing)
      if (nowT < gestureLockUntil) return;
      if (pendingTap && nowT - pendingTap.t <= 340 &&
          Math.hypot(sx - pendingTap.x, sy - pendingTap.y) <= 48) {
        cancelPendingTap();
        gestureLockUntil = nowT + 320;
        fireGesture('double-tap', 'surprised');
      } else {
        cancelPendingTap();
        const tapObj = {
          t: nowT, x: sx, y: sy,
          timer: setTimeout(() => {
            if (pendingTap === tapObj) {
              pendingTap = null;
              fireGesture('tap', 'happy');
            }
          }, 260)
        };
        pendingTap = tapObj;
      }
      return;
    }
    if (dt <= 1500 && dist >= 56) {
      if (Math.abs(dx) >= Math.abs(dy) * 1.15) {
        if (dx > 0) fireGesture('swipe right', 'proud');
        else fireGesture('swipe left', 'shy');
      } else if (Math.abs(dy) > Math.abs(dx) * 1.15) {
        if (dy > 0) fireGesture('swipe down', 'sleepy');
        else fireGesture('swipe up', 'excited');
      }
    }
  }

  stageEl.addEventListener('pointerdown', onStagePointerDown);
  stageEl.addEventListener('pointermove', onStagePointerMove);
  stageEl.addEventListener('pointerup', (e) => onStagePointerUp(e, false));
  stageEl.addEventListener('pointercancel', (e) => onStagePointerUp(e, true));
  stageEl.addEventListener('pointerleave', (e) => {
    if (!gesture.pointers.has(e.pointerId)) pointerGaze.active = false;
  });

  /* =====================================================================
     DeviceMotion (accelerometer) — no synthetic motion ever
     ===================================================================== */
  const accel = {
    status: 'unavailable',
    detail: 'not requested — tap stage',
    requested: false,
    listening: false,
    lastEventAt: 0,
    timeoutId: null,
    last: { x: null, y: null, z: null },
    grav: { x: 0, y: 0, z: 0 },
    gravInit: false,
    base: { x: 0, y: 0 },
    baseSet: false,
    tiltX: 0, tiltY: 0
  };
  const SHAKE_THRESHOLD = 8; // m/s^2 linear acceleration
  const shake = { lastSign: 0, reversals: [], lastFire: 0 };

  function setAccelStatus(status, detail) {
    accel.status = status;
    accel.detail = detail || '';
    const text = status + (detail ? ' — ' + detail : '');
    const dStatus = $('dAccelStatus');
    dStatus.textContent = status;
    dStatus.title = detail || '';
    dStatus.className = status === 'live' ? 'live' : (status === 'denied' ? 'denied error' : '');
    $('diagAccel').textContent = text;
  }

  function updateAccelVals() {
    const L = accel.last;
    const fmt = (v) => (v == null || !isFinite(v) ? '—' : v.toFixed(2));
    const vals = 'x ' + fmt(L.x) + ' · y ' + fmt(L.y) + ' · z ' + fmt(L.z);
    $('dAccelVals').textContent = 'x ' + fmt(L.x) + ' y ' + fmt(L.y) + ' z ' + fmt(L.z);
    $('diagAccelVals').textContent = vals;
  }

  function ensureMotionOnInteraction() {
    if (accel.requested) return;
    accel.requested = true;
    if (typeof window.DeviceMotionEvent === 'undefined') {
      setAccelStatus('unavailable', 'DeviceMotion API not supported');
      return;
    }
    if (typeof window.DeviceMotionEvent.requestPermission === 'function') {
      setAccelStatus('unavailable', 'requesting permission…');
      Promise.resolve()
        .then(() => window.DeviceMotionEvent.requestPermission())
        .then((res) => {
          if (res === 'granted') {
            attachMotionListener();
          } else {
            setAccelStatus('denied', 'permission denied');
            logEvent('PERMISSION', 'accelerometer permission denied');
          }
        })
        .catch((err) => {
          setAccelStatus('denied', (err && err.name) ? err.name : 'permission request failed');
          logEvent('PERMISSION', 'accelerometer permission denied');
        });
    } else {
      attachMotionListener();
    }
  }

  function attachMotionListener() {
    if (accel.listening) return;
    accel.listening = true;
    window.addEventListener('devicemotion', onMotion, { passive: true });
    accel.timeoutId = setTimeout(() => {
      if (!accel.lastEventAt) {
        setAccelStatus('unavailable', 'no motion events from this device');
      }
    }, 1300);
  }

  function onMotion(e) {
    accel.lastEventAt = Date.now();
    if (accel.status !== 'live') {
      if (accel.timeoutId) { clearTimeout(accel.timeoutId); accel.timeoutId = null; }
      setAccelStatus('live', '');
    }
    const inc = e.accelerationIncludingGravity;
    const lin = e.acceleration;
    if (inc) {
      if (inc.x != null) accel.last.x = inc.x;
      if (inc.y != null) accel.last.y = inc.y;
      if (inc.z != null) accel.last.z = inc.z;
    } else if (lin) {
      if (lin.x != null) accel.last.x = lin.x;
      if (lin.y != null) accel.last.y = lin.y;
      if (lin.z != null) accel.last.z = lin.z;
    }
    updateAccelVals();

    const gx = inc && inc.x != null ? inc.x : (lin && lin.x != null ? lin.x : 0);
    const gy = inc && inc.y != null ? inc.y : (lin && lin.y != null ? lin.y : 0);
    const gz = inc && inc.z != null ? inc.z : (lin && lin.z != null ? lin.z : 0);
    if (!accel.gravInit) {
      accel.grav = { x: gx, y: gy, z: gz };
      accel.gravInit = true;
    } else {
      accel.grav.x = accel.grav.x * 0.86 + gx * 0.14;
      accel.grav.y = accel.grav.y * 0.86 + gy * 0.14;
      accel.grav.z = accel.grav.z * 0.86 + gz * 0.14;
    }

    // Tilt relative to the first sampled orientation
    if (!accel.baseSet) {
      accel.base.x = accel.grav.x;
      accel.base.y = accel.grav.y;
      accel.baseSet = true;
    }
    accel.tiltX = clamp((accel.grav.x - accel.base.x) / 4.5, -1, 1);
    accel.tiltY = clamp((accel.grav.y - accel.base.y) / 4.5, -1, 1);
    const springRange = reducedMotion ? 12 : 28;
    tiltSpring.targetX = accel.tiltX * springRange;
    tiltSpring.targetY = accel.tiltY * springRange;

    // Linear acceleration estimate (for bounce + shake)
    let lx, ly, lz;
    if (lin && (lin.x != null || lin.y != null || lin.z != null)) {
      lx = lin.x || 0; ly = lin.y || 0; lz = lin.z || 0;
    } else {
      lx = gx - accel.grav.x; ly = gy - accel.grav.y; lz = gz - accel.grav.z;
    }
    const mag = Math.sqrt(lx * lx + ly * ly + lz * lz);
    accelEnergy = Math.min(1.5, accelEnergy * 0.7 + Math.min(1.2, mag / 10) * 0.3);

    if (!playbackActive) {
      // Direction reversals above sustained acceleration threshold within ~600 ms
      const nowMs = Date.now();
      const comps = [lx, ly, lz];
      let dom = 0;
      for (let i = 1; i < 3; i++) if (Math.abs(comps[i]) > Math.abs(comps[dom])) dom = i;
      if (mag >= SHAKE_THRESHOLD) {
        const sign = comps[dom] >= 0 ? 1 : -1;
        if (shake.lastSign !== 0 && sign !== shake.lastSign) {
          shake.reversals.push(nowMs);
        }
        shake.lastSign = sign;
      } else if (mag < SHAKE_THRESHOLD * 0.35) {
        shake.lastSign = 0;
      }
      while (shake.reversals.length && nowMs - shake.reversals[0] > 650) shake.reversals.shift();
      if (shake.reversals.length >= 2 && nowMs - shake.lastFire > 2500) {
        shake.reversals = [];
        shake.lastSign = 0;
        shake.lastFire = nowMs;
        if (!playbackActive && !helpOpen) {
          const ts = Date.now();
          setLastGesture('shake', 'dizzy', ts);
          logEvent('GESTURE', 'shake → dizzy');
          noteInput();
          triggerEmotion('dizzy', 'shake', 4000, { babble: true });
        }
      }
    }
  }

  /* =====================================================================
     Web Audio babble (original nonsense syllables; no TTS, no samples)
     ===================================================================== */
  let audioCtx = null;
  let voiceMuted = false;
  const babble = { active: false, startAt: 0, endAt: 0, timeoutId: null, stoppables: [], master: null };

  function ensureAudioCtxFromGesture() {
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      if (!audioCtx) audioCtx = new AC();
      if (audioCtx.state === 'suspended') {
        const p = audioCtx.resume();
        if (p && p.catch) p.catch(() => {});
      }
      return audioCtx;
    } catch (err) {
      return null;
    }
  }

  function scheduleVowel(ctx, master, t, dur, f0, f1, form1, form2, peak, wave) {
    const osc = ctx.createOscillator();
    osc.type = wave || 'sawtooth';
    osc.frequency.setValueAtTime(Math.max(30, f0), t);
    osc.frequency.exponentialRampToValueAtTime(Math.max(30, f1), t + dur);
    const fn1 = ctx.createBiquadFilter();
    fn1.type = 'bandpass';
    fn1.frequency.setValueAtTime(form1, t);
    fn1.frequency.linearRampToValueAtTime(form1 * rand(1.1, 1.5), t + dur * 0.5);
    fn1.frequency.linearRampToValueAtTime(form1 * rand(0.75, 1.05), t + dur);
    fn1.Q.value = 7;
    const fn2 = ctx.createBiquadFilter();
    fn2.type = 'bandpass';
    fn2.frequency.setValueAtTime(form2, t);
    fn2.Q.value = 9;
    const env = ctx.createGain();
    env.gain.setValueAtTime(0.0001, t);
    env.gain.exponentialRampToValueAtTime(Math.max(0.01, peak), t + Math.min(0.018, dur * 0.3));
    env.gain.setValueAtTime(Math.max(0.01, peak), t + Math.max(0.02, dur * 0.72));
    env.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    osc.connect(fn1); fn1.connect(env);
    osc.connect(fn2); fn2.connect(env);
    env.connect(master);
    const stopAt = t + dur + 0.03;
    osc.start(t); osc.stop(stopAt);
    babble.stoppables.push(osc);
  }

  function scheduleNoise(ctx, master, t, dur, peak) {
    const len = Math.max(1, Math.floor(ctx.sampleRate * dur));
    const buffer = ctx.createBuffer(1, len, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < len; i++) data[i] = Math.random() * 2 - 1;
    const src = ctx.createBufferSource();
    src.buffer = buffer;
    const bp = ctx.createBiquadFilter();
    bp.type = 'bandpass';
    bp.frequency.setValueAtTime(rand(700, 1300), t);
    bp.frequency.linearRampToValueAtTime(rand(1200, 2400), t + dur);
    bp.Q.value = 3;
    const env = ctx.createGain();
    env.gain.setValueAtTime(0.0001, t);
    env.gain.exponentialRampToValueAtTime(Math.max(0.008, peak), t + 0.015);
    env.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    src.connect(bp); bp.connect(env); env.connect(master);
    src.start(t); src.stop(t + dur + 0.02);
    babble.stoppables.push(src);
  }

  function synthBabble(ctx, duration) {
    const t0 = ctx.currentTime + 0.03;
    const master = ctx.createGain();
    master.gain.setValueAtTime(0.0001, t0);
    master.gain.linearRampToValueAtTime(0.17, t0 + 0.025);
    master.gain.setValueAtTime(0.17, t0 + Math.max(0.05, duration - 0.12));
    master.gain.exponentialRampToValueAtTime(0.0001, t0 + duration);
    master.connect(ctx.destination);
    babble.master = master;
    babble.stoppables = [master];

    const pattern = Math.floor(Math.random() * 4); // 4 distinct syllable patterns
    const end = t0 + duration - 0.04;
    let t = t0;
    let first = true;
    while (t < end - 0.05) {
      const remain = end - t;
      let sd = Math.min(remain, rand(0.085, 0.19));
      if (remain - sd < 0.06) sd = remain;
      if (pattern === 0) {
        // "mumble": low saw vowels with formant sweeps
        const base = rand(150, 220) * (first ? 1 : rand(0.9, 1.18));
        scheduleVowel(ctx, master, t, sd, base, base * rand(0.85, 1.35), rand(550, 750), rand(1100, 1500), 0.75, 'sawtooth');
      } else if (pattern === 1) {
        // "chatter": quick high alternating syllables
        const hi = Math.random() < 0.5;
        const base = hi ? rand(290, 360) : rand(210, 270);
        scheduleVowel(ctx, master, t, sd * 0.85, base, base * rand(1.05, 1.5), rand(900, 1300), rand(1800, 2500), 0.6, 'square');
      } else if (pattern === 2) {
        // "raspberry": buzzy low grumble + breath noise
        const base = rand(105, 150) * (first ? 1.1 : 1);
        scheduleVowel(ctx, master, t, sd, base, base * rand(0.78, 1.12), rand(380, 520), rand(900, 1150), 0.7, 'square');
        if (first || Math.random() < 0.5) scheduleNoise(ctx, master, t, Math.min(0.09, sd), 0.35);
      } else {
        // "squeaky": high chirps + tiny tongue clicks
        const base = rand(440, 680);
        scheduleVowel(ctx, master, t, sd * 0.8, base, base * rand(0.6, 1.35), rand(1500, 2000), rand(2500, 3200), 0.45, 'triangle');
        if (Math.random() < 0.35) scheduleNoise(ctx, master, t + sd * 0.55, 0.035, 0.25);
      }
      first = false;
      t += sd + rand(0.005, 0.035);
    }
  }

  function triggerBabble(fromGesture) {
    if (voiceMuted || playbackActive) return;
    if (babble.active) return;
    if (!audioCtx) {
      if (!fromGesture) return; // AudioContext only created/resumed from user gestures
      if (!ensureAudioCtxFromGesture()) return;
    }
    if (audioCtx.state === 'suspended') {
      if (!fromGesture) return; // never force-resume outside a gesture
      const p = audioCtx.resume();
      if (p && p.catch) p.catch(() => {});
    }
    const duration = clamp(rand(0.45, 1.15), 0.4, 1.2);
    try {
      synthBabble(audioCtx, duration);
    } catch (err) {
      logEvent('ERROR', 'voice synth failed: ' + (err && err.name ? err.name : 'error'));
      cleanupBabbleNodes();
      return;
    }
    babble.active = true;
    babble.startAt = Date.now();
    babble.endAt = babble.startAt + duration * 1000;
    logEvent('VOICE', 'babble ' + duration.toFixed(1) + ' s');

    // Pause microphone VAD / clipping while babbling
    if (mic.on && !playbackActive) {
      mic.babblePaused = true;
      abortSpeechForPause('babble');
      if (mic.connected && mic.source) {
        try { mic.source.disconnect(); } catch (_) {}
        mic.connected = false;
      }
      logEvent('MIC', 'mic paused for babble');
      updateMicPauseUI('paused for babble');
    }
    babble.timeoutId = setTimeout(endBabble, duration * 1000 + 100);
  }

  function cleanupBabbleNodes() {
    if (babble.timeoutId) { clearTimeout(babble.timeoutId); babble.timeoutId = null; }
    for (const node of babble.stoppables) {
      try { if (node.stop) node.stop(); } catch (_) {}
      try { if (node.disconnect) node.disconnect(); } catch (_) {}
    }
    if (babble.master) {
      try { babble.master.disconnect(); } catch (_) {}
      babble.master = null;
    }
    babble.stoppables = [];
    babble.active = false;
  }

  function endBabble() {
    if (!babble.active && !babble.timeoutId) return;
    cleanupBabbleNodes();
    if (mic.on && mic.babblePaused && !playbackActive) {
      mic.babblePaused = false;
      resumeMicGraph();
      logEvent('MIC', 'mic resumed after babble');
      updateMicPauseUI('VAD active');
    }
  }

  function stopBabbleForPlayback() {
    if (!babble.active) return;
    cleanupBabbleNodes();
    // If mic was paused only for babble, keep it disconnected while playback is active
    if (mic.babblePaused) {
      mic.babblePaused = false;
    }
  }

  function setVoiceMuted(muted) {
    voiceMuted = !!muted;
    const btn = $('muteBtn');
    btn.setAttribute('aria-pressed', voiceMuted ? 'true' : 'false');
    btn.textContent = voiceMuted ? 'Voice: MUTED' : 'Voice: ON';
    btn.setAttribute('aria-label', voiceMuted ? 'Unmute avatar voice' : 'Mute avatar voice');
    $('dVoice').textContent = voiceMuted ? 'Muted' : 'On';
    if (voiceMuted && babble.active) {
      cleanupBabbleNodes();
      if (mic.on && mic.babblePaused && !playbackActive) {
        mic.babblePaused = false;
        resumeMicGraph();
        logEvent('MIC', 'mic resumed after babble');
        updateMicPauseUI('VAD active');
      }
    }
  }

  /* =====================================================================
     Clip library (in-memory only)
     ===================================================================== */
  const MAX_CLIPS = 50;
  const MAX_TOTAL_BYTES = 200 * 1024 * 1024;
  const clips = [];
  const clipSeq = { audio: 0, video: 0 };

  function totalClipBytes() {
    let sum = 0;
    for (const c of clips) sum += c.size;
    return sum;
  }

  function updateClipSummaryUI() {
    const txt = clips.length + (clips.length === 1 ? ' clip' : ' clips') + ' · ' + formatBytes(totalClipBytes());
    $('clipSummary').textContent = txt;
    $('dClips').textContent = clips.length + ' · ' + formatBytes(totalClipBytes());
    $('diagClips').textContent = txt;
    $('clipsEmpty').hidden = clips.length > 0;
  }

  function saveClip(info) {
    const kind = info.kind;
    const id = (kind === 'audio' ? 'audio-' : 'video-') + String(++clipSeq[kind]).padStart(3, '0');
    let blobUrl = '';
    try { blobUrl = URL.createObjectURL(info.blob); } catch (_) { blobUrl = ''; }
    const clip = {
      id: id,
      kind: kind,
      startedAt: info.startedAt,
      endedAt: info.endedAt,
      duration: info.duration,
      size: info.blob.size,
      blobUrl: blobUrl,
      mime: info.mime || info.blob.type || '',
      thumb: info.thumb || ''
    };
    clips.push(clip);
    enforceClipLimits();
    renderClipLibrary();
    logEvent(kind === 'audio' ? 'MIC' : 'CAM',
      'clip saved ' + id + ' (' + clip.duration.toFixed(1) + ' s, ' + formatBytes(clip.size) + ')');
    return clip;
  }

  function revokeClipUrl(clip) {
    if (clip && clip.blobUrl) {
      try { URL.revokeObjectURL(clip.blobUrl); } catch (_) {}
      clip.blobUrl = '';
    }
  }

  function enforceClipLimits() {
    let evictedAny = false;
    while (clips.length > 0 && (clips.length > MAX_CLIPS || totalClipBytes() > MAX_TOTAL_BYTES)) {
      const reason = clips.length > MAX_CLIPS ? '50-clip cap' : '200 MB cap';
      const old = clips.shift();
      if (player.clip === old) stopPlayback();
      revokeClipUrl(old);
      logEvent('CLIPS', 'evicted oldest ' + old.id + ' (' + reason + ')');
      evictedAny = true;
    }
    if (evictedAny) updateClipSummaryUI();
  }

  function renderClipLibrary() {
    updateClipSummaryUI();
    clipListEl.textContent = '';
    for (const clip of clips) {
      const row = document.createElement('div');
      row.className = 'clip-row';
      row.dataset.clipId = clip.id;

      if (clip.kind === 'video' && clip.thumb) {
        const img = document.createElement('img');
        img.className = 'clip-thumb';
        img.src = clip.thumb;
        img.alt = 'Thumbnail of ' + clip.id;
        row.appendChild(img);
      } else {
        const kind = document.createElement('div');
        kind.className = 'clip-kind ' + clip.kind;
        kind.textContent = clip.kind === 'audio' ? 'AUD' : 'VID';
        kind.setAttribute('aria-hidden', 'true');
        row.appendChild(kind);
      }

      const meta = document.createElement('div');
      meta.className = 'clip-meta';
      const title = document.createElement('div');
      title.className = 'clip-title';
      title.textContent = clip.id + ' · ' + clip.kind;
      const sub = document.createElement('div');
      sub.className = 'clip-sub';
      sub.textContent = clip.duration.toFixed(1) + ' s · ' + formatClock(clip.startedAt) + ' · ' + formatBytes(clip.size);
      meta.appendChild(title);
      meta.appendChild(sub);
      row.appendChild(meta);

      const actions = document.createElement('div');
      actions.className = 'clip-actions';
      const playBtn = document.createElement('button');
      playBtn.type = 'button';
      playBtn.className = 'btn primary';
      playBtn.textContent = 'Play';
      playBtn.setAttribute('aria-label', 'Play ' + clip.id);
      playBtn.addEventListener('click', () => openPlayback(clip));
      const delBtn = document.createElement('button');
      delBtn.type = 'button';
      delBtn.className = 'btn danger';
      delBtn.textContent = 'Delete';
      delBtn.setAttribute('aria-label', 'Delete ' + clip.id);
      delBtn.addEventListener('click', () => deleteClip(clip.id));
      actions.appendChild(playBtn);
      actions.appendChild(delBtn);
      row.appendChild(actions);
      clipListEl.appendChild(row);
    }
  }

  function deleteClip(id) {
    noteInput();
    const idx = clips.findIndex((c) => c.id === id);
    if (idx < 0) return;
    const clip = clips[idx];
    if (player.clip === clip) stopPlayback();
    clips.splice(idx, 1);
    revokeClipUrl(clip);
    renderClipLibrary();
    logEvent('CLIPS', 'deleted ' + id);
  }

  function clearAllClips() {
    noteInput();
    if (playbackActive) stopPlayback();
    const n = clips.length;
    if (!n) return;
    for (const c of clips) revokeClipUrl(c);
    clips.length = 0;
    renderClipLibrary();
    logEvent('CLIPS', 'cleared all (' + n + ' clip' + (n === 1 ? '' : 's') + ')');
  }

  /* =====================================================================
     Microphone: live meter, VAD, auto-clipping
     ===================================================================== */
  const AUDIO_MIMES = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus', 'audio/wav'];
  const VIDEO_MIMES = ['video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus', 'video/webm', 'video/mp4'];
  let mimeAudio = '';
  let mimeVideo = '';

  function pickSupportedMime(kind) {
    if (!window.MediaRecorder || typeof window.MediaRecorder.isTypeSupported !== 'function') return '';
    const list = kind === 'video' ? VIDEO_MIMES : AUDIO_MIMES;
    for (const m of list) {
      try { if (MediaRecorder.isTypeSupported(m)) return m; } catch (_) {}
    }
    return '';
  }

  function updateMimeDiag() {
    const a = window.MediaRecorder ? (mimeAudio || 'browser default') : 'MediaRecorder unsupported';
    const v = window.MediaRecorder ? (mimeVideo || 'browser default') : 'MediaRecorder unsupported';
    $('diagMime').textContent = 'audio: ' + a + ' · video: ' + v;
  }

  const MIN_CLIP_S = 0.4;
  const MAX_CLIP_MS = 15000;
  const VAD_START_DELTA = 8;   // dB above floor
  const VAD_END_DELTA = 4;     // dB above floor
  const VAD_START_HOLD_MS = 120;
  const VAD_END_HOLD_MS = 700;
  const VAD_HZ = 25;           // 25 Hz analysis / meter updates (20–30 Hz required)

  const mic = {
    on: false,
    reqId: 0,
    stream: null,
    ctx: null,
    source: null,
    analyser: null,
    buf: null,
    intervalId: null,
    connected: false,
    calibrating: false,
    calStart: 0,
    calSamples: [],
    floor: -55,
    levelDb: -90,
    startAboveSince: 0,
    endBelowSince: 0,
    speechActive: false,
    speechStartedAt: 0,
    babblePaused: false,
    currentRec: null,
    recStartedAt: 0,
    mime: ''
  };

  function updateMicUI() {
    const btn = $('micBtn');
    btn.setAttribute('aria-pressed', mic.on ? 'true' : 'false');
    $('micBtnState').textContent = mic.on ? 'On' : 'Off';
    const d = $('dMicState');
    d.textContent = mic.on ? 'On (live)' : 'Off';
    d.className = mic.on ? 'live' : '';
    if (mic.on) {
      $('diagMic').textContent = 'on · ' + (mic.mime || 'browser default') + ' · 1 track · visual only';
    } else {
      $('diagMic').textContent = 'off';
    }
  }

  function updateMicPauseUI(text) {
    $('dMicPause').textContent = text;
  }

  function updateMeter(db, paused) {
    const fill = $('micMeterFill');
    const meter = $('micMeter');
    if (paused || !mic.on) {
      fill.style.width = '0%';
      meter.setAttribute('aria-valuenow', '-80');
      $('dMicLevel').textContent = mic.on ? 'paused (visual only)' : 'RMS — dBFS';
      $('diagMicLevels').textContent = mic.on ? 'paused' : '— dBFS / floor — dB';
      return;
    }
    const pct = clamp((db + 80) / 80 * 100, 0, 100);
    fill.style.width = pct.toFixed(1) + '%';
    meter.setAttribute('aria-valuenow', String(Math.round(clamp(db, -80, 0))));
    $('dMicLevel').textContent = 'RMS ' + fmtDb(db) + ' dBFS';
    const floorTxt = mic.calibrating ? 'calibrating…' : (fmtDb(mic.floor) + ' dB');
    $('diagMicLevels').textContent = fmtDb(db) + ' dBFS / floor ' + floorTxt;
  }

  function updateVadDiag() {
    if (!mic.on) {
      $('diagVad').textContent = 'start −46 dB (+8 dB), end −50 dB (+4 dB)';
      return;
    }
    const st = mic.floor + VAD_START_DELTA;
    const en = mic.floor + VAD_END_DELTA;
    const floorTxt = mic.calibrating ? 'calibrating' : fmtDb(mic.floor) + ' dB';
    $('diagVad').textContent = 'floor ' + floorTxt + ' · start ' + fmtDb(st) + ' dB (+' + VAD_START_DELTA + ' dB, ' +
      VAD_START_HOLD_MS + ' ms) · end ' + fmtDb(en) + ' dB (+' + VAD_END_DELTA + ' dB, ' + VAD_END_HOLD_MS + ' ms)';
    const floorTxt2 = mic.calibrating ? 'calibrating…' : (fmtDb(mic.floor) + ' dB');
    $('diagMicLevels').textContent = fmtDb(mic.levelDb) + ' dBFS / floor ' + floorTxt2;
  }

  function describeMediaError(err, what) {
    const name = err && err.name ? err.name : '';
    if (name === 'NotAllowedError' || name === 'SecurityError' || name === 'PermissionDeniedError') {
      return 'Access to the ' + what + ' was denied or blocked. Allow ' + what + ' permission in your browser settings and try again.';
    }
    if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
      return 'No ' + what + ' was found on this device.';
    }
    if (name === 'NotReadableError' || name === 'TrackStartError') {
      return 'The ' + what + ' is in use by another app or could not be started. Close other apps using it and try again.';
    }
    if (name === 'OverconstrainedError') {
      return 'The ' + what + ' does not support the requested settings.';
    }
    if (name === 'AbortError') {
      return 'The ' + what + ' request was aborted. Please try again.';
    }
    if (name === 'TypeError' || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      return 'The ' + what + ' is not available here. Use HTTPS or localhost and a browser with getUserMedia support.';
    }
    return 'Could not start the ' + what + (name ? ' (' + name + ')' : '') + '.';
  }

  function micSupportProblem() {
    if (!window.isSecureContext) return 'Microphone needs a secure context (HTTPS or localhost). This page is not secure.';
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return 'This browser does not support getUserMedia, so the microphone is unavailable.';
    if (!(window.AudioContext || window.webkitAudioContext)) return 'This browser does not support Web Audio, so the microphone meter is unavailable.';
    return '';
  }

  function showMicError(msg) {
    const e = $('micError');
    e.textContent = '⚠ ' + msg;
    e.hidden = false;
  }
  function clearMicError() { $('micError').hidden = true; $('micError').textContent = ''; }

  async function toggleMicOn() {
    clearMicError();
    const problem = micSupportProblem();
    if (problem) {
      showMicError(problem);
      logEvent('ERROR', 'microphone: ' + problem);
      updateMicUI();
      return;
    }
    const reqId = ++mic.reqId;
    $('micBtnState').textContent = 'Requesting…';
    $('dMicState').textContent = 'Requesting…';
    let stream = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
      });
      if (reqId !== mic.reqId) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      const AC = window.AudioContext || window.webkitAudioContext;
      let ctx, source, analyser;
      try {
        ctx = new AC();
        if (ctx.state === 'suspended') { try { await ctx.resume(); } catch (_) {} }
        source = ctx.createMediaStreamSource(stream);
        analyser = ctx.createAnalyser();
        analyser.fftSize = 2048;
        analyser.smoothingTimeConstant = 0.35;
        // Visual monitoring only: analyser is NOT connected to ctx.destination.
        source.connect(analyser);
      } catch (setupErr) {
        try { stream.getTracks().forEach((t) => t.stop()); } catch (_) {}
        try { if (ctx) ctx.close(); } catch (_) {}
        throw setupErr;
      }
      mic.stream = stream;
      mic.ctx = ctx;
      mic.source = source;
      mic.analyser = analyser;
      mic.buf = new Float32Array(analyser.fftSize);
      mic.on = true;
      mic.stopping = false;
      mic.stream.getAudioTracks().forEach((track) => {
        track.addEventListener('ended', () => {
          if (!mic.on || mic.stopping) return;
          showMicError('The microphone device was disconnected or stopped.');
          logEvent('ERROR', 'microphone device removed or track ended');
          stopMic({ reason: 'device removed' });
        });
      });
      mic.connected = !playbackActive;
      mic.calibrating = true;
      mic.calStart = Date.now();
      mic.calSamples = [];
      mic.floor = -55;
      mic.levelDb = -90;
      mic.speechActive = false;
      mic.speechStartedAt = 0;
      mic.startAboveSince = 0;
      mic.endBelowSince = 0;
      mic.babblePaused = false;
      mic.currentRec = null;
      mic.mime = pickSupportedMime('audio');
      if (!window.MediaRecorder) logEvent('ERROR', 'MediaRecorder unavailable — audio clips cannot be saved');
      if (playbackActive) {
        try { source.disconnect(); } catch (_) {}
        mic.connected = false;
      }
      updateMicUI();
      updateVadDiag();
      updateMimeDiag();
      updateMicPauseUI(playbackActive ? 'VAD paused for playback' : 'calibrating noise floor…');
      if (playbackActive) {
        const dmOn = $('dMicState');
        dmOn.textContent = 'On (paused)';
        dmOn.className = '';
        $('diagMic').textContent = 'on · paused for playback · stream still live · visual only';
      }
      logEvent('MIC', 'on — live visual-only monitoring (' + shortMime(mic.mime) + ')');
      startMicAnalysis();
      if (playbackActive) updateMeter(-90, true);
    } catch (err) {
      if (stream) { try { stream.getTracks().forEach((t) => t.stop()); } catch (_) {} }
      if (reqId !== mic.reqId) return;
      const msg = describeMediaError(err, 'microphone');
      showMicError(msg);
      logEvent('ERROR', 'microphone: ' + msg + (err && err.name ? ' [' + err.name + ']' : ''));
      mic.on = false;
      updateMicUI();
      updateMeter(-90, true);
      updateMicPauseUI('VAD idle');
      updateVadDiag();
    }
  }

  function startMicAnalysis() {
    if (mic.intervalId) clearInterval(mic.intervalId);
    mic.intervalId = setInterval(analysisTick, Math.round(1000 / VAD_HZ));
  }

  function resumeMicGraph() {
    if (!mic.on || !mic.source || !mic.analyser) return;
    if (!mic.connected) {
      try { mic.source.connect(mic.analyser); mic.connected = true; } catch (_) {}
    }
  }

  function stopMic(opts) {
    opts = opts || {};
    mic.stopping = true;
    mic.reqId++;
    if (mic.intervalId) { clearInterval(mic.intervalId); mic.intervalId = null; }
    if (mic.currentRec) {
      stopMicRecorder(opts.silent ? 'mic off' : 'mic off');
    }
    if (mic.speechActive) {
      timeline.close('audio', Date.now());
      mic.speechActive = false;
    }
    const wasOn = mic.on || !!mic.stream || !!mic.ctx;
    if (mic.stream) { try { mic.stream.getTracks().forEach((t) => t.stop()); } catch (_) {} }
    if (mic.source) { try { mic.source.disconnect(); } catch (_) {} }
    if (mic.analyser) { try { mic.analyser.disconnect(); } catch (_) {} }
    if (mic.ctx) {
      const c = mic.ctx;
      try { const p = c.close(); if (p && p.catch) p.catch(() => {}); } catch (_) {}
    }
    mic.on = false;
    mic.stream = null;
    mic.ctx = null;
    mic.source = null;
    mic.analyser = null;
    mic.buf = null;
    mic.connected = false;
    mic.calibrating = false;
    mic.babblePaused = false;
    mic.levelDb = -90;
    mic.startAboveSince = 0;
    mic.endBelowSince = 0;
    mic.speechActive = false;
    if (wasOn && !opts.silent) {
      logEvent('MIC', 'off — device released' + (opts.reason ? ' (' + opts.reason + ')' : ''));
    }
    mic.stopping = false;
    updateMicUI();
    updateMeter(-90, true);
    updateMicPauseUI('VAD idle');
    updateVadDiag();
  }

  function analysisTick() {
    if (!mic.on || !mic.analyser) return;
    if (playbackActive || mic.babblePaused || babble.active) {
      updateMeter(-90, true);
      return;
    }
    if (!mic.connected) {
      updateMeter(-90, true);
      return;
    }
    mic.analyser.getFloatTimeDomainData(mic.buf);
    let sum = 0;
    const buf = mic.buf;
    for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
    const rms = Math.sqrt(sum / buf.length);
    const db = clamp(20 * Math.log10(Math.max(rms, 1e-7)), -100, 0);
    mic.levelDb = db;
    updateMeter(db, false);
    const nowMs = Date.now();

    if (mic.calibrating) {
      mic.calSamples.push(db);
      updateVadDiag();
      if (mic.calSamples.length >= 12 || nowMs - mic.calStart >= 500) {
        const sorted = mic.calSamples.slice().sort((a, b) => a - b);
        mic.floor = clamp(sorted[Math.floor(sorted.length / 2)], -72, -25);
        mic.calibrating = false;
        mic.startAboveSince = 0;
        mic.endBelowSince = 0;
        logEvent('MIC', 'noise floor calibrated at ' + fmtDb(mic.floor) + ' dB');
        updateMicPauseUI('VAD active');
        updateMicUI();
        updateVadDiag();
      }
      return;
    }

    // Adaptive noise floor (frozen while speech is active)
    if (!mic.speechActive) {
      if (db < mic.floor - 6) mic.floor += (db - mic.floor) * 0.06;
      else if (db < mic.floor + 3) mic.floor += (db - mic.floor) * 0.012;
      mic.floor = clamp(mic.floor, -72, -25);
    }
    // Ambient loudness for avatar (pupils/eyelids)
    const loudTarget = clamp((db - mic.floor) / 28, 0, 1);
    ambient.loudness += (loudTarget - ambient.loudness) * 0.25;

    if (mic.speechActive) {
      if (mic.currentRec && nowMs - mic.recStartedAt >= MAX_CLIP_MS) {
        // Split continuous speech at 15 s without touching the live stream
        logEvent('MIC', 'clip split at 15 s (stream stays live)');
        stopMicRecorder();
        mic.currentRec = createMicClipRecorder(nowMs);
        mic.recStartedAt = nowMs;
      }
      if (db <= mic.floor + VAD_END_DELTA) {
        if (!mic.endBelowSince) mic.endBelowSince = nowMs;
        if (nowMs - mic.endBelowSince >= VAD_END_HOLD_MS) endSpeech(nowMs);
      } else {
        mic.endBelowSince = 0;
      }
    } else {
      if (db >= mic.floor + VAD_START_DELTA) {
        if (!mic.startAboveSince) mic.startAboveSince = nowMs;
        if (nowMs - mic.startAboveSince >= VAD_START_HOLD_MS) {
          startSpeech(nowMs);
        }
      } else {
        mic.startAboveSince = 0;
      }
    }
    updateVadDiag();
  }

  function startSpeech(nowMs) {
    mic.speechActive = true;
    mic.speechStartedAt = nowMs;
    mic.startAboveSince = 0;
    mic.endBelowSince = 0;
    logEvent('MIC', 'speech start (level ' + fmtDb(mic.levelDb) + ' dB, floor ' + fmtDb(mic.floor) + ' dB)');
    timeline.open('audio', nowMs);
    mic.currentRec = createMicClipRecorder(nowMs);
    mic.recStartedAt = nowMs;
    // Ambient listening glance (~2 s), only when idle and not overriding an explicit emotion
    if (state.emotion === 'idle' && !(Date.now() < state.holdUntil) && !playbackActive) {
      triggerEmotion('curious', 'ambient', 2000, { babble: false });
    }
  }

  function endSpeech(nowMs) {
    mic.speechActive = false;
    const quietStart = mic.endBelowSince || nowMs;
    const voiced = Math.max(0, (quietStart - mic.speechStartedAt) / 1000);
    mic.endBelowSince = 0;
    const dur = Math.max(0, (nowMs - mic.speechStartedAt) / 1000);
    logEvent('MIC', 'speech end (' + dur.toFixed(1) + ' s)');
    timeline.close('audio', nowMs);
    if (voiced < 0.35) {
      stopMicRecorder('too short: ' + voiced.toFixed(1) + ' s voiced (< 0.4 s threshold)');
    } else {
      stopMicRecorder();
    }
  }

  function createMicClipRecorder(startedAt) {
    if (!window.MediaRecorder || !mic.stream) return null;
    const stream = mic.stream;
    let rec;
    try {
      rec = mic.mime ? new MediaRecorder(stream, { mimeType: mic.mime }) : new MediaRecorder(stream);
    } catch (err) {
      try { rec = new MediaRecorder(stream); }
      catch (err2) {
        logEvent('ERROR', 'audio recorder unavailable: ' + ((err2 && (err2.name || err2.message)) || 'error'));
        return null;
      }
    }
    const chunks = [];
    let discardReason = null;
    rec.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) chunks.push(ev.data);
    };
    rec.onerror = (ev) => {
      const nm = ev && ev.error && ev.error.name ? ev.error.name : 'unknown';
      logEvent('ERROR', 'audio recorder error: ' + nm);
    };
    rec.onstop = () => {
      const endedAt = Date.now();
      if (discardReason) {
        logEvent('MIC', 'discarded audio clip (' + discardReason + ')');
        return;
      }
      const duration = (endedAt - startedAt) / 1000;
      if (duration < MIN_CLIP_S) {
        logEvent('MIC', 'discarded audio clip (' + duration.toFixed(1) + ' s < ' + MIN_CLIP_S + ' s)');
        return;
      }
      const blob = new Blob(chunks, { type: rec.mimeType || mic.mime || 'audio/webm' });
      if (!blob.size) {
        logEvent('MIC', 'discarded audio clip (empty recording)');
        return;
      }
      saveClip({
        kind: 'audio',
        startedAt: startedAt,
        endedAt: endedAt,
        duration: duration,
        blob: blob,
        mime: rec.mimeType || blob.type
      });
    };
    try {
      rec.start(250);
    } catch (err) {
      logEvent('ERROR', 'audio recorder start failed: ' + ((err && err.name) || 'error'));
      return null;
    }
    return {
      rec: rec,
      startedAt: startedAt,
      markDiscard: (reason) => { discardReason = reason; }
    };
  }

  function stopMicRecorder(discardReason) {
    const r = mic.currentRec;
    if (!r) return;
    mic.currentRec = null;
    if (discardReason) r.markDiscard(discardReason);
    try { if (r.rec.state !== 'inactive') r.rec.stop(); } catch (_) {}
  }

  function abortSpeechForPause(reason) {
    const wasActive = mic.speechActive || !!mic.currentRec;
    mic.speechActive = false;
    mic.startAboveSince = 0;
    mic.endBelowSince = 0;
    if (wasActive) {
      timeline.close('audio', Date.now());
      stopMicRecorder(reason);
    }
  }

  /* =====================================================================
     Camera: live preview, motion detection, auto-clipping
     ===================================================================== */
  const MOTION_W = 160;
  const MOTION_H = 120;
  const MOTION_FPS = 13; // ~13 fps analysis (near 12–15 fps)
  const MOTION_START_THR = 0.02; // 2% changed pixels
  const MOTION_END_THR = 0.01;   // 1%
  const MOTION_START_FRAMES = 2;
  const MOTION_END_HOLD_MS = 600;
  const PIXEL_DELTA = 18; // luminance delta threshold (of 255)

  const cam = {
    on: false,
    reqId: 0,
    stream: null,
    timerId: null,
    workCanvas: null,
    workCtx: null,
    gray: null,
    prev: null,
    score: 0,
    motionActive: false,
    highs: 0,
    belowSince: 0,
    fps: 0,
    fpsWindowStart: 0,
    fpsFrames: 0,
    centroid: { x: 0.5, y: 0.5 },
    currentRec: null,
    recStartedAt: 0,
    mime: ''
  };

  function updateMotionUI(pausedLit) {
    const camOn = cam.on;
    $('camBtn').setAttribute('aria-pressed', camOn ? 'true' : 'false');
    $('camBtnState').textContent = camOn ? 'On' : 'Off';
    const dCam = $('dCamState');
    dCam.textContent = camOn ? (pausedLit ? 'On (paused)' : 'On (live)') : 'Off';
    dCam.className = camOn ? (pausedLit ? '' : 'live') : '';

    const mState = $('dMotionState');
    const stateTxt = camOn ? (cam.motionActive ? 'MOTION' : 'IDLE') : 'IDLE';
    mState.textContent = stateTxt;
    mState.style.color = stateTxt === 'MOTION' ? '#fca5a5' : (camOn ? '#bbf7d0' : '#aeb9d6');

    const scoreTxt = (cam.score * 100).toFixed(1) + '%';
    $('dMotionScore').textContent = scoreTxt;
    const hudMotion = $('hudMotion');
    hudMotion.hidden = !camOn;
    if (camOn) {
      $('hudMotionState').textContent = stateTxt;
      $('hudMotionState').style.color = stateTxt === 'MOTION' ? '#fca5a5' : '#bbf7d0';
      $('hudMotionScore').textContent = scoreTxt;
    }
    $('diagMotion').textContent = scoreTxt + ' / 2.0% start (2 frames) · 1.0% end (' + MOTION_END_HOLD_MS + ' ms)';
    $('diagFps').textContent = camOn ? (cam.fps ? cam.fps.toFixed(1) + ' fps (≤160×120 grayscale)' : 'warming up…') : '—';
    if (camOn) {
      $('diagCam').textContent = 'on' + (pausedLit ? ' · paused for playback' : '') + ' · 160×120 @ ' + (cam.fps ? cam.fps.toFixed(1) : '—') +
        ' fps · ' + shortMime(cam.mime);
    } else {
      $('diagCam').textContent = 'off';
    }
    const fill = $('motionMeterFill');
    fill.style.width = clamp(cam.score * 100 * 12, 0, 100).toFixed(1) + '%';
    const mm = $('motionMeter');
    mm.setAttribute('aria-valuenow', String(Math.round(clamp(cam.score * 100, 0, 100))));
  }

  function camSupportProblem() {
    if (!window.isSecureContext) return 'Camera needs a secure context (HTTPS or localhost). This page is not secure.';
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return 'This browser does not support getUserMedia, so the camera is unavailable.';
    if (typeof CanvasRenderingContext2D === 'undefined') return 'This browser does not support canvas analysis, so camera motion detection is unavailable.';
    return '';
  }

  function showCamError(msg) {
    const e = $('camError');
    e.textContent = '⚠ ' + msg;
    e.hidden = false;
  }
  function clearCamError() { $('camError').hidden = true; $('camError').textContent = ''; }

  function toggleCamOn() {
    clearCamError();
    const problem = camSupportProblem();
    if (problem) {
      showCamError(problem);
      logEvent('ERROR', 'camera: ' + problem);
      updateMotionUI(false);
      return;
    }
    const reqId = ++cam.reqId;
    $('camBtnState').textContent = 'Requesting…';
    $('dCamState').textContent = 'Requesting…';
    let stream = null;
    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: 'user' },
          audio: false
        });
        if (reqId !== cam.reqId) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        previewEl.srcObject = stream;
        try { await previewEl.play(); } catch (_) {}
        if (reqId !== cam.reqId) {
          stream.getTracks().forEach((t) => t.stop());
          previewEl.srcObject = null;
          return;
        }
        cam.stream = stream;
        cam.on = true;
        cam.stopping = false;
        stream.getVideoTracks().forEach((track) => {
          track.addEventListener('ended', () => {
            if (!cam.on || cam.stopping) return;
            showCamError('The camera device was disconnected or stopped.');
            logEvent('ERROR', 'camera device removed or track ended');
            stopCam({ reason: 'device removed' });
          });
        });
        cam.mime = pickSupportedMime('video');
        if (!window.MediaRecorder) logEvent('ERROR', 'MediaRecorder unavailable — video clips cannot be saved');
        cameraPanel.hidden = false;
        if (!cam.workCanvas) {
          cam.workCanvas = document.createElement('canvas');
          cam.workCanvas.width = MOTION_W;
          cam.workCanvas.height = MOTION_H;
          cam.workCtx = cam.workCanvas.getContext('2d', { willReadFrequently: true });
          cam.gray = new Float32Array(MOTION_W * MOTION_H);
        }
        cam.prev = null;
        cam.score = 0;
        cam.motionActive = false;
        cam.highs = 0;
        cam.belowSince = 0;
        cam.centroid = { x: 0.5, y: 0.5 };
        cam.fps = 0;
        cam.fpsWindowStart = 0;
        cam.fpsFrames = 0;
        cam.currentRec = null;
        if (playbackActive) previewEl.style.filter = '';
        startMotionLoop();
        updateMotionUI(playbackActive);
        logEvent('CAM', 'on — live mirrored preview · MIME ' + shortMime(cam.mime));
        if (playbackActive) {
          $('dCamState').textContent = 'On (paused)';
          $('diagCam').textContent = 'on · paused for playback · MIME ' + shortMime(cam.mime);
        }
      } catch (err) {
        if (stream) { try { stream.getTracks().forEach((t) => t.stop()); } catch (_) {} }
        if (reqId !== cam.reqId) return;
        try { previewEl.srcObject = null; } catch (_) {}
        const msg = describeMediaError(err, 'camera');
        showCamError(msg);
        logEvent('ERROR', 'camera: ' + msg + (err && err.name ? ' [' + err.name + ']' : ''));
        cam.on = false;
        cameraPanel.hidden = true;
        updateMotionUI(false);
      }
    })();
  }

  function startMotionLoop() {
    if (cam.timerId) clearInterval(cam.timerId);
    cam.timerId = setInterval(motionTick, Math.round(1000 / MOTION_FPS));
  }

  function stopCam(opts) {
    opts = opts || {};
    cam.stopping = true;
    cam.reqId++;
    if (cam.timerId) { clearInterval(cam.timerId); cam.timerId = null; }
    if (cam.currentRec) stopCamRecorder(opts.silent ? 'camera off' : 'camera off');
    if (cam.motionActive) {
      timeline.close('motion', Date.now());
      cam.motionActive = false;
    }
    const wasOn = cam.on || !!cam.stream;
    if (cam.stream) { try { cam.stream.getTracks().forEach((t) => t.stop()); } catch (_) {} }
    try { previewEl.pause(); } catch (_) {}
    try { previewEl.srcObject = null; } catch (_) {}
    cameraPanel.hidden = true;
    cam.on = false;
    cam.stream = null;
    cam.prev = null;
    cam.highs = 0;
    cam.belowSince = 0;
    cam.motionActive = false;
    cam.fps = 0;
    cam.currentRec = null;
    cam.stopping = false;
    if (wasOn && !opts.silent) {
      logEvent('CAM', 'off — device released' + (opts.reason ? ' (' + opts.reason + ')' : ''));
    }
    updateMotionUI(false);
  }

  function captureVideoThumb() {
    try {
      const v = previewEl;
      if (!v || v.readyState < 2 || !v.videoWidth) return '';
      const c = document.createElement('canvas');
      c.width = 160; c.height = 90;
      const cx = c.getContext('2d');
      cx.translate(160, 0);
      cx.scale(-1, 1); // match mirrored preview
      cx.drawImage(v, 0, 0, 160, 90);
      return c.toDataURL('image/jpeg', 0.55);
    } catch (_) { return ''; }
  }

  function createCamClipRecorder(startedAt) {
    if (!window.MediaRecorder || !cam.stream) return null;
    const stream = cam.stream;
    let rec;
    const mime = cam.mime || mimeVideo;
    try {
      rec = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
    } catch (err) {
      try { rec = new MediaRecorder(stream); }
      catch (err2) {
        logEvent('ERROR', 'video recorder unavailable: ' + ((err2 && (err2.name || err2.message)) || 'error'));
        return null;
      }
    }
    const chunks = [];
    let discardReason = null;
    rec.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) chunks.push(ev.data);
    };
    rec.onerror = (ev) => {
      const nm = ev && ev.error && ev.error.name ? ev.error.name : 'unknown';
      logEvent('ERROR', 'video recorder error: ' + nm);
    };
    rec.onstop = () => {
      const endedAt = Date.now();
      if (discardReason) {
        logEvent('CAM', 'discarded video clip (' + discardReason + ')');
        return;
      }
      const duration = (endedAt - startedAt) / 1000;
      if (duration < MIN_CLIP_S) {
        logEvent('CAM', 'discarded video clip (' + duration.toFixed(1) + ' s < ' + MIN_CLIP_S + ' s)');
        return;
      }
      const blob = new Blob(chunks, { type: rec.mimeType || mime || 'video/webm' });
      if (!blob.size) {
        logEvent('CAM', 'discarded video clip (empty recording)');
        return;
      }
      const thumb = captureVideoThumb();
      saveClip({
        kind: 'video',
        startedAt: startedAt,
        endedAt: endedAt,
        duration: duration,
        blob: blob,
        mime: rec.mimeType || blob.type,
        thumb: thumb
      });
    };
    try {
      rec.start(250);
    } catch (err) {
      logEvent('ERROR', 'video recorder start failed: ' + ((err && err.name) || 'error'));
      return null;
    }
    return {
      rec: rec,
      startedAt: startedAt,
      markDiscard: (reason) => { discardReason = reason; }
    };
  }

  function stopCamRecorder(discardReason) {
    const r = cam.currentRec;
    if (!r) return;
    cam.currentRec = null;
    if (discardReason) r.markDiscard(discardReason);
    try { if (r.rec.state !== 'inactive') r.rec.stop(); } catch (_) {}
  }

  function startCameraMotion(nowMs, score) {
    cam.motionActive = true;
    cam.motionStartedAt = nowMs;
    cam.highs = 0;
    cam.belowSince = 0;
    timeline.open('motion', nowMs);
    logEvent('CAM', 'motion start (score ' + (score * 100).toFixed(1) + '%)');
    cam.currentRec = createCamClipRecorder(nowMs);
    cam.recStartedAt = nowMs;
    // Ambient curious glance (~1.8 s), only when idle
    if (state.emotion === 'idle' && !(Date.now() < state.holdUntil) && !playbackActive) {
      triggerEmotion('curious', 'ambient', 1800, { babble: false });
    }
  }

  function endCameraMotion(nowMs) {
    cam.motionActive = false;
    cam.highs = 0;
    const quietStart = cam.belowSince || nowMs;
    const activeDur = Math.max(0, (quietStart - (cam.motionStartedAt || nowMs)) / 1000);
    cam.belowSince = 0;
    timeline.close('motion', nowMs);
    logEvent('CAM', 'motion end (score ' + (cam.score * 100).toFixed(1) + '%)');
    if (activeDur < 0.35) {
      stopCamRecorder('too short: ' + activeDur.toFixed(1) + ' s active (< 0.4 s threshold)');
    } else {
      stopCamRecorder();
    }
  }

  function abortMotionForPause(reason) {
    const wasActive = cam.motionActive || !!cam.currentRec;
    cam.motionActive = false;
    cam.highs = 0;
    cam.belowSince = 0;
    if (wasActive) {
      timeline.close('motion', Date.now());
      stopCamRecorder(reason);
    }
    cam.prev = null;
  }

  function motionTick() {
    if (!cam.on) return;
    if (playbackActive) {
      if (cam.motionActive || cam.currentRec) abortMotionForPause('playback');
      cam.prev = null;
      updateMotionUI(true);
      return;
    }
    const v = previewEl;
    if (!cam.workCtx || v.readyState < 2 || !v.videoWidth) return;
    try {
      cam.workCtx.drawImage(v, 0, 0, MOTION_W, MOTION_H);
    } catch (_) { return; }
    let img;
    try { img = cam.workCtx.getImageData(0, 0, MOTION_W, MOTION_H); } catch (_) { return; }
    const data = img.data;
    const gray = cam.gray;
    for (let i = 0, j = 0; i < gray.length; i++, j += 4) {
      gray[i] = 0.299 * data[j] + 0.587 * data[j + 1] + 0.114 * data[j + 2];
    }
    const nowMs = Date.now();
    cam.fpsFrames++;
    if (!cam.fpsWindowStart) cam.fpsWindowStart = nowMs;
    if (nowMs - cam.fpsWindowStart >= 1000) {
      cam.fps = cam.fpsFrames * 1000 / (nowMs - cam.fpsWindowStart);
      cam.fpsFrames = 0;
      cam.fpsWindowStart = nowMs;
    }
    if (!cam.prev) {
      cam.prev = gray.slice();
      cam.score = 0;
      updateMotionUI(false);
      return;
    }
    const prev = cam.prev;
    let changed = 0, sumX = 0, sumY = 0;
    for (let y = 0; y < MOTION_H; y++) {
      const row = y * MOTION_W;
      for (let x = 0; x < MOTION_W; x++) {
        const idx = row + x;
        if (Math.abs(gray[idx] - prev[idx]) > PIXEL_DELTA) {
          changed++;
          sumX += x;
          sumY += y;
        }
      }
    }
    prev.set(gray);
    const score = changed / (MOTION_W * MOTION_H);
    cam.score = score;
    if (changed > 0) {
      cam.centroid = { x: (sumX / changed) / MOTION_W, y: (sumY / changed) / MOTION_H };
    }
    // Gaze toward moving centroid (x mirrored to match mirrored preview)
    const gazeX = clamp((0.5 - cam.centroid.x) * 2, -1, 1);
    const gazeY = clamp((cam.centroid.y - 0.5) * 2, -1, 1);

    if (!cam.motionActive) {
      if (score > MOTION_START_THR) {
        cam.highs++;
        if (cam.highs >= MOTION_START_FRAMES) startCameraMotion(nowMs, score);
      } else {
        cam.highs = 0;
      }
    } else {
      ambient.motionGaze.x = gazeX;
      ambient.motionGaze.y = gazeY;
      ambient.motionGaze.until = nowMs + 400;
      if (cam.currentRec && nowMs - cam.recStartedAt >= MAX_CLIP_MS) {
        logEvent('CAM', 'clip split at 15 s (stream stays live)');
        stopCamRecorder();
        cam.currentRec = createCamClipRecorder(nowMs);
        cam.recStartedAt = nowMs;
      }
      if (score < MOTION_END_THR) {
        if (!cam.belowSince) cam.belowSince = nowMs;
        if (nowMs - cam.belowSince >= MOTION_END_HOLD_MS) endCameraMotion(nowMs);
      } else {
        cam.belowSince = 0;
      }
    }
    updateMotionUI(false);
  }

  /* =====================================================================
     Playback with "virtual pause" of live capture
     ===================================================================== */
  const player = {
    clip: null,
    active: false,
    playing: false,
    isVideo: false
  };
  let playbackActive = false;
  let helpOpen = false;
  let previousFocus = null;
  let drawerOpen = false;
  let drawerPreviousFocus = null;

  function openDrawer(showDiag) {
    const drawer = $('controlDrawer');
    if (!drawerOpen) {
      drawerPreviousFocus = document.activeElement;
      drawerOpen = true;
      drawer.hidden = false;
      $('drawerScrim').hidden = false;
      $('panelBtn').setAttribute('aria-expanded', 'true');
    }
    if (showDiag) {
      $('diagPanel').hidden = false;
      $('diagBtn').setAttribute('aria-pressed', 'true');
    }
    try { $('drawerClose').focus(); } catch (_) {}
  }

  function closeDrawer() {
    if (!drawerOpen) return;
    drawerOpen = false;
    $('controlDrawer').hidden = true;
    $('drawerScrim').hidden = true;
    $('panelBtn').setAttribute('aria-expanded', 'false');
    $('diagPanel').hidden = true;
    $('diagBtn').setAttribute('aria-pressed', 'false');
    const target = drawerPreviousFocus && drawerPreviousFocus.focus ? drawerPreviousFocus : $('panelBtn');
    try { target.focus(); } catch (_) {}
  }

  function currentMedia() {
    return player.clip && player.clip.kind === 'video' ? $('playerVideo') : $('playerAudio');
  }

  function openPlayback(clip) {
    if (!clip) return;
    if (!clip.blobUrl) {
      logEvent('ERROR', 'clip ' + clip.id + ' has no playable URL');
      return;
    }
    noteInput();
    if (drawerOpen) closeDrawer();
    if (playbackActive) stopPlayback();
    const isVideo = clip.kind === 'video';
    const media = isVideo ? $('playerVideo') : $('playerAudio');
    const other = isVideo ? $('playerAudio') : $('playerVideo');
    try { other.pause(); } catch (_) {}
    try { other.removeAttribute('src'); other.load(); } catch (_) {}

    player.clip = clip;
    player.isVideo = isVideo;
    player.active = true;
    player.playing = true;

    $('playerVideo').hidden = !isVideo;
    $('playerAudioArt').hidden = isVideo;
    media.src = clip.blobUrl;
    try { media.load(); } catch (_) {}

    $('playerTitle').textContent = clip.id + ' · ' + clip.kind + ' · ' + clip.duration.toFixed(1) + ' s';
    $('playerSeek').value = '0';
    $('playerSeek').max = String(Math.max(0.1, clip.duration || 1));
    $('playerCurrent').textContent = '0:00';
    $('playerTotal').textContent = formatDuration(clip.duration);
    $('playerPlayPause').textContent = 'Pause';
    $('playerNote').textContent = isVideo
      ? 'Tracks stay live behind this overlay; detection and clipping are paused. Live preview resumes on close.'
      : 'Audio goes only to the output device. The microphone is disconnected from analysis/recording so playback is never captured.';

    playbackActive = true;
    overlayEl.hidden = false;
    pausedBadge.hidden = false;
    stageEl.classList.add('playback-paused');
    $('playerClose').focus();

    enterVirtualPause(clip);
    logEvent('PLAYBACK', 'start ' + clip.id + ' — live capture paused');
    timeline.open('playback', Date.now());

    media.currentTime = 0;
    let p = null;
    try { p = media.play(); } catch (_) {}
    if (p && p.catch) {
      p.catch((err) => {
        if (!playbackActive) return;
        player.playing = false;
        $('playerPlayPause').textContent = 'Play';
        logEvent('ERROR', 'playback could not start: ' + ((err && err.name) || 'error'));
      });
    }
  }

  function enterVirtualPause() {
    stopBabbleForPlayback();
    // Microphone: keep stream live, abort in-progress clip, disconnect analysis graph
    if (mic.on) {
      if (mic.speechActive || mic.currentRec) abortSpeechForPause('playback');
      mic.startAboveSince = 0;
      mic.endBelowSince = 0;
      mic.babblePaused = false;
      if (mic.connected && mic.source) {
        try { mic.source.disconnect(); } catch (_) {}
      }
      mic.connected = false;
      updateMeter(-90, true);
      updateMicPauseUI('VAD paused for playback');
      const dm = $('dMicState');
      dm.textContent = 'On (paused)';
      dm.className = '';
      $('diagMic').textContent = 'on · paused for playback · stream still live · visual only';
    }
    // Camera: keep stream & preview live, abort in-progress clip, stop analysis
    if (cam.on) {
      if (cam.motionActive || cam.currentRec) abortMotionForPause('playback');
      cam.highs = 0;
      cam.belowSince = 0;
      cam.prev = null;
      cam.motionActive = false;
      updateMotionUI(true);
    }
  }

  function exitVirtualPause() {
    playbackActive = false;
    player.active = false;
    player.playing = false;
    player.clip = null;
    overlayEl.hidden = true;
    pausedBadge.hidden = true;
    stageEl.classList.remove('playback-paused');
    timeline.close('playback', Date.now());
    // Resume live capture on the same toggles (if still on)
    if (mic.on) {
      mic.babblePaused = false;
      mic.speechActive = false;
      mic.startAboveSince = 0;
      mic.endBelowSince = 0;
      if (mic.calibrating) { mic.calStart = Date.now(); mic.calSamples = []; }
      resumeMicGraph();
      updateMicUI();
      updateMicPauseUI(mic.calibrating ? 'calibrating noise floor…' : 'VAD active');
    }
    if (cam.on) {
      cam.prev = null;
      cam.highs = 0;
      cam.motionActive = false;
      cam.belowSince = 0;
      updateMotionUI(false);
    }
    logEvent('PLAYBACK', 'end — live capture resumed');
  }

  function resetPlayerElements() {
    const vid = $('playerVideo');
    const aud = $('playerAudio');
    try { vid.pause(); aud.pause(); } catch (_) {}
    try { vid.removeAttribute('src'); vid.load(); } catch (_) {}
    try { aud.removeAttribute('src'); aud.load(); } catch (_) {}
    $('playerSeek').value = '0';
    $('playerCurrent').textContent = '0:00';
  }

  function stopPlayback() {
    if (!playbackActive) return;
    resetPlayerElements();
    exitVirtualPause();
  }

  function togglePlayPause() {
    if (!playbackActive || !player.clip) return;
    const media = currentMedia();
    if (player.playing) {
      try { media.pause(); } catch (_) {}
      player.playing = false;
      $('playerPlayPause').textContent = 'Play';
      logEvent('PLAYBACK', 'pause ' + player.clip.id);
    } else {
      let p = null;
      try { p = media.play(); } catch (_) {}
      player.playing = true;
      $('playerPlayPause').textContent = 'Pause';
      logEvent('PLAYBACK', 'resume ' + player.clip.id);
      if (p && p.catch) {
        p.catch(() => {
          player.playing = false;
          $('playerPlayPause').textContent = 'Play';
        });
      }
    }
  }

  function updatePlayerTime() {
    const clip = player.clip;
    if (!clip) return;
    const media = currentMedia();
    const cur = media.currentTime || 0;
    const dur = (isFinite(media.duration) && media.duration > 0) ? media.duration : clip.duration;
    $('playerCurrent').textContent = formatDuration(cur);
    $('playerTotal').textContent = formatDuration(dur);
    const seek = $('playerSeek');
    if (document.activeElement !== seek) {
      seek.max = String(Math.max(0.1, dur || 1));
      seek.value = String(cur);
    }
  }

  $('playerPlayPause').addEventListener('click', togglePlayPause);
  $('playerStop').addEventListener('click', () => { noteInput(); stopPlayback(); });
  $('playerClose').addEventListener('click', () => { noteInput(); stopPlayback(); });
  $('playerSeek').addEventListener('input', (e) => {
    if (!playbackActive || !player.clip) return;
    const media = currentMedia();
    const val = parseFloat(e.target.value);
    if (isFinite(val)) {
      try { media.currentTime = val; } catch (_) {}
      $('playerCurrent').textContent = formatDuration(val);
    }
  });
  for (const mediaId of ['playerVideo', 'playerAudio']) {
    const m = $(mediaId);
    m.addEventListener('timeupdate', () => { if (playbackActive) updatePlayerTime(); });
    m.addEventListener('loadedmetadata', () => { if (playbackActive) updatePlayerTime(); });
    m.addEventListener('ended', () => {
      if (playbackActive && player.clip) {
        resetPlayerElements();
        exitVirtualPause();
      }
    });
    m.addEventListener('error', () => {
      if (playbackActive && player.clip) {
        logEvent('ERROR', 'playback error on ' + player.clip.id);
        stopPlayback();
      }
    });
  }

  /* =====================================================================
     UI wiring
     ===================================================================== */
  // Emotion picker
  for (const btn of emotionBtns) {
    btn.addEventListener('click', () => {
      ensureAudioCtxFromGesture();
      noteInput();
      const name = btn.dataset.emotion;
      if (name === 'idle') triggerEmotion('idle', 'manual-idle', 0);
      else triggerEmotion(name, 'manual', 4000, { babble: false });
    });
  }

  // Keyboard shortcuts
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      if (helpOpen) { closeHelp(); e.preventDefault(); return; }
      if (playbackActive) { stopPlayback(); e.preventDefault(); return; }
      if (drawerOpen) { closeDrawer(); e.preventDefault(); return; }
      const legend = $('gestureLegend');
      if (legend && !legend.hidden) { legend.hidden = true; $('legendBtn').setAttribute('aria-expanded', 'false'); }
      return;
    }
    const t = e.target;
    if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (helpOpen || playbackActive) return;
    let emo = null;
    if (e.key >= '1' && e.key <= '9') emo = KEY_ORDER[Number(e.key) - 1];
    else if (e.key === '0') emo = KEY_ORDER[9];
    if (!emo) return;
    e.preventDefault();
    ensureAudioCtxFromGesture();
    noteInput();
    if (emo === 'idle') triggerEmotion('idle', 'manual-idle', 0);
    else triggerEmotion(emo, 'manual', 4000, { babble: false });
  });

  // Toggles
  $('micBtn').addEventListener('click', () => {
    ensureAudioCtxFromGesture();
    noteInput();
    if (mic.on) stopMic({ reason: 'user' });
    else toggleMicOn();
  });
  $('camBtn').addEventListener('click', () => {
    ensureAudioCtxFromGesture();
    noteInput();
    if (cam.on) stopCam({ reason: 'user' });
    else toggleCamOn();
  });
  $('muteBtn').addEventListener('click', () => {
    ensureAudioCtxFromGesture();
    noteInput();
    setVoiceMuted(!voiceMuted);
    logEvent('VOICE', voiceMuted ? 'muted' : 'unmuted');
  });

  // Legend / diagnostics
  $('legendBtn').addEventListener('click', () => {
    noteInput();
    const p = $('gestureLegend');
    const open = p.hidden;
    p.hidden = !open;
    $('legendBtn').setAttribute('aria-expanded', open ? 'true' : 'false');
  });
  $('diagBtn').addEventListener('click', () => {
    noteInput();
    const p = $('diagPanel');
    if (p.hidden) {
      openDrawer(true);
    } else {
      p.hidden = true;
      $('diagBtn').setAttribute('aria-pressed', 'false');
    }
  });
  $('panelBtn').addEventListener('click', () => {
    noteInput();
    if (drawerOpen) closeDrawer();
    else openDrawer(false);
  });
  $('drawerClose').addEventListener('click', () => { noteInput(); closeDrawer(); });
  $('drawerScrim').addEventListener('click', () => { noteInput(); closeDrawer(); });

  // Help modal
  function openHelp() {
    if (helpOpen) return;
    if (drawerOpen) closeDrawer();
    helpOpen = true;
    previousFocus = document.activeElement;
    helpModal.hidden = false;
    $('helpClose').focus();
  }
  function closeHelp() {
    if (!helpOpen) return;
    helpOpen = false;
    helpModal.hidden = true;
    if (previousFocus && previousFocus.focus) {
      try { previousFocus.focus(); } catch (_) {}
    }
  }
  $('helpBtn').addEventListener('click', () => { noteInput(); openHelp(); });
  $('helpClose').addEventListener('click', closeHelp);
  helpModal.addEventListener('click', (e) => { if (e.target === helpModal) closeHelp(); });

  // Clip library actions
  $('clearClips').addEventListener('click', clearAllClips);

  // Unload / pagehide cleanup
  window.addEventListener('pagehide', () => {
    try { stopBabbleForPlayback(); } catch (_) {}
    try { stopMic({ silent: true }); } catch (_) {}
    try { stopCam({ silent: true }); } catch (_) {}
    try { for (const c of clips) revokeClipUrl(c); } catch (_) {}
  });
  window.addEventListener('beforeunload', () => {
    try { stopMic({ silent: true }); } catch (_) {}
    try { stopCam({ silent: true }); } catch (_) {}
  });

  // One-time user-gesture AudioContext unlock for buttons outside the stage
  document.addEventListener('pointerdown', (e) => {
    if (e.target && e.target.closest && e.target.closest('button')) {
      ensureAudioCtxFromGesture();
    }
  }, true);
  document.addEventListener('keydown', () => {
    if (audioCtx && audioCtx.state === 'suspended' && !document.hidden) {
      // Only called within a real keydown gesture
      audioCtx.resume().catch(() => {});
    }
  });

  /* =====================================================================
     Environment checks, capabilities, init
     ===================================================================== */
  function renderEnvWarning() {
    const notes = [];
    if (!window.isSecureContext) {
      notes.push('Camera, microphone and motion need a secure context (HTTPS or localhost). This page is not secure, so media and motion may be unavailable — the avatar and stage gestures still work.');
    } else if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      notes.push('This browser does not support getUserMedia, so Microphone and Camera are unavailable. The avatar and stage gestures still work.');
    }
    if (!window.MediaRecorder) notes.push('MediaRecorder is not available in this browser, so auto-clipping is disabled.');
    if (!(window.AudioContext || window.webkitAudioContext)) notes.push('Web Audio is not available, so synthesized babble is disabled.');
    if (notes.length) {
      const w = $('envWarning');
      w.textContent = '⚠ ' + notes.join(' ');
      w.hidden = false;
    }
  }

  function renderCapabilities() {
    const hasGUM = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
    const hasAC = !!(window.AudioContext || window.webkitAudioContext);
    const caps = [
      'secure:' + (window.isSecureContext ? 'yes' : 'NO'),
      'getUserMedia:' + (hasGUM ? 'yes' : 'NO'),
      'MediaRecorder:' + (window.MediaRecorder ? 'yes' : 'NO'),
      'WebAudio:' + (hasAC ? 'yes' : 'NO'),
      'DeviceMotion:' + (typeof window.DeviceMotionEvent !== 'undefined' ? 'yes' : 'NO'),
      'PointerEvents:' + (typeof window.PointerEvent !== 'undefined' ? 'yes' : 'NO'),
      'reducedMotion:' + (reducedMotion ? 'yes' : 'no')
    ];
    $('diagCaps').textContent = caps.join(' · ');
  }

  function init() {
    mimeAudio = pickSupportedMime('audio');
    mimeVideo = pickSupportedMime('video');
    updateMimeDiag();
    renderCapabilities();
    renderEnvWarning();
    setAccelStatus('unavailable', 'no motion events yet — tap stage to request');
    updateAccelVals();
    updateEmotionUI();
    updateMicUI();
    updateMeter(-90, true);
    updateVadDiag();
    updateMicPauseUI('VAD idle');
    updateMotionUI(false);
    setVoiceMuted(false);
    renderClipLibrary();
    lastGestureEl.textContent = 'Last gesture: —';
    dGestureEl.textContent = 'no gesture yet';
    diagGestureEl.textContent = '—';
    updateLogCountUI();
    // First idle self-trigger schedule is handled when idle mode begins (~5 s after load)
    logEvent('APP', 'ready — local only, no permissions requested');
    requestAnimationFrame((t) => { lastFrameT = t; requestAnimationFrame(frame); });
  }

  init();
})();
