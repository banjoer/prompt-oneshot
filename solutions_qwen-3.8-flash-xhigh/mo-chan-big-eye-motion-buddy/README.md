# Mo-Chan — Big-Eye Motion Buddy

<!--
  Built: 2026-12-28 19:42 CET (UTC+01:00)
  Author/model: Qwen 3.8 Flash (xhigh) via OpenCode
-->

A standalone, zero-dependency static page: just glowing rounded-square eyes and a tiny mouth floating on a dark black canvas, with pointer/touch gestures, device motion, synthesized babble, and a fully local microphone/camera analysis + clipping + playback pipeline.

## Run

```sh
cd mo-chan-big-eye-motion-buddy
python3 -m http.server 8080
# open http://localhost:8080/
```

No build step, no backend, no uploads, no external assets or network calls. For phone camera/microphone/accelerometer testing, serve the same folder from an HTTPS origin or localhost.

## Files

- `index.html` — entry point, minimal SVG floating eyes + mouth, quiet chrome, emotion picker sheet, dashboard drawer (Activity / Clips / Diagnostics / Help & Gestures), playback overlay.
- `styles.css` — dark minimal canvas theme, generous negative space, responsive desktop/mobile layouts (portrait sizing unchanged; landscape scales the eyes with the available viewport height/width while keeping clear of caption/corner controls), reduced-motion rules.
- `app.js` — avatar animation, emotions, gestures, Web Audio babble, VAD/MediaRecorder audio clips, camera motion analysis/video clips, virtual-pause playback, activity feed and diagnostics.

## Quiet UI map

- **Top-left**: wordmark + live current emotion pill.
- **Top-right**: `Mic`, `Cam`, `Voice` toggles, `Enable motion` (requests DeviceMotion permission synchronously on click; becomes `Motion on` / `Motion live` / `Retry motion`) and `☰` dashboard drawer.
  - Drawer tabs: **Activity** (feed + 60 s timeline), **Clips** (library, Play/Delete/Clear all), **Diagnostics** (live metrics + meter), **Help** (all 10 emotions, gesture legend, permission notes, try-this test).
- **Bottom-left**: `Emotions` opens the compact emotion picker sheet (keys `1`–`9`, `0` also work).
- **Bottom-right**: `Gestures ?` opens Help scrolled to the gesture legend.
- **Under the eyes**: HUD last-gesture line with local timestamp.
- **Footer**: production timestamp/timezone and author/model; 100% local note.

## Feature tour

- **Avatar / eyes**: pointer or finger gaze tracking anywhere on the stage, smooth easing, 10 named emotions, 3–5 s holds with easing back to `idle`, idle-life blinks/saccades/flicks/self-triggers after ~5 s without deliberate input.
- **Stage gestures**: tap, double-tap, long-press, 4 swipes, pinch, circular drag; pointer tracking alone never disables idle life.
- **Sensors**: tap the explicit **Enable motion** button to request DeviceMotion permission synchronously inside the click handler (iOS-friendly); failures show the real reason (`requestPermission() returned "denied"`, thrown error name/message, insecure context, or no motion events) in the banner and Diagnostics, and the button becomes **Retry motion** so permission can be requested again. On browsers without a permission API it simply attaches the listener. Device tilt moves the floating eyes/gaze with springy damping, and linear acceleration/tilt motion drives an anchored damped inertial wobble on the eyes (clamped, settles back to center, reduced under `prefers-reduced-motion`); shake triggers `dizzy` + babble; live x/y/z and status appear in Diagnostics (`live` / `unavailable` / `denied`, never faked). Tapping the stage while motion is off shows a subtle hint pointing to the Enable/Retry motion button.
- **Voice**: Web Audio synthesized nonsense babble (3 syllable patterns, randomized pitch/rhythm, 0.45–1.15 s), mute toggle, mic VAD automatically pauses during babble and resumes afterward.
- **Microphone**: explicit toggle only; echo cancellation/noise suppression/AGC; visual-only meter at 25 Hz; adaptive floor calibration (~0.5 s); VAD start floor+8 dB / 120 ms, end floor+4 dB / 700 ms; auto-clips speech via `MediaRecorder` on the live stream, discards short blips, splits every 15 s.
- **Camera**: explicit toggle only; mirrored live preview (small PiP, top right of stage); 160×120 grayscale motion analysis at ~14 fps; starts >2% ×2 frames, ends <1% for 600 ms; auto-clips motion without stopping the camera, splits at 15 s.
- **Playback**: dedicated overlay player with play/pause, seek, time, Stop/Close. While playing, tracks/toggles stay live, the live preview is dimmed with a "Live paused for playback" badge, VAD/motion/clipping are suspended, mic analysis is disconnected, babble is suppressed, and live capture resumes automatically on end/stop/close.
- **Clips**: session-only in memory, cap 50 clips / 200 MB with oldest-first eviction and Object URL revocation; Delete / Clear all; video thumbnails.
- **Activity feed**: one timestamped local-time feed (max 200 entries) plus a 60 s speech/motion/playback timeline.

## Privacy

Camera, microphone, motion and clips never leave the page. There is no server code, no analytics, no uploads — the static folder is the whole product.
