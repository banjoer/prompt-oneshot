# Mo-Chan — Big-Eye Motion Buddy

**Difficulty:** Extreme  |  **Stack:** HTML/CSS/JS (standalone static page; vanilla recommended, optional framework build or pinned CDN library)  |  **Estimated time:** 10–16 h

## The Problem

A child's desk buddy should feel alive before it does anything "useful": enormous expressive eyes that follow your hand, react when you shake the phone, pull faces when you poke it, and babble nonsense when it gets bored. The same page must also prove a real local media pipeline: continuous camera and microphone streams, voice-activity and motion detection in the browser, automatic clipping without stopping either stream, and review playback that does not re-prompt for devices or feed its own audio back into the microphone. There is no backend, no agent harness, no AI service, and no cloud storage — the page is the whole product.

## Requirements

1. **Standalone static app.** Deliver `index.html` as the entry point at the root of the submission. CSS and JS may be inline or in local files; a framework build is allowed only if its final static output is already built and committed, with no build step required to run it. No server-side code, API calls, auth, telemetry, or uploads. Third-party frontend libraries are allowed (local or pinned CDN), but zero dependencies is preferred. Running `python3 -m http.server 8080` from the submission directory and opening `http://localhost:8080/` must load the complete app. No camera, microphone, or motion permission may be requested on load — only after the matching user action. If the browser lacks a required API or the page is opened in an insecure context where media APIs are unavailable, show a clear inline message instead of failing silently.

2. **Avatar that steals the show.** Build an original Mo-Chan-style character entirely from code (SVG, Canvas, CSS, or a combination) — no external image, sprite, or font assets. The character sits on a full-viewport stage with a dark, polished desk-toy composition. The pair of oversized eyes is the visual centerpiece: large sclera, irises, pupils, catchlights, eyelids, and brows, with a small optional mouth/body/ear details. The mouth may animate and change shape for expressions, but must never do speech lip-sync. The eyes must visibly track the pointer or finger anywhere over the stage, clamped naturally inside their sockets with smooth easing.

3. **Ten distinct emotions.** Implement exactly these ten named states: `idle`, `curious`, `happy`, `surprised`, `sleepy`, `grumpy`, `shy`, `excited`, `dizzy`, and `proud`. Each must be visibly distinct through eyes/eyelids/brows/mouth/body pose (for example, `dizzy` has swirling/spinning pupils; `shy` glances away with blush; `proud` lifts its chin with sparkle eyes). Show a visible emotion picker with ten labelled buttons and keyboard shortcuts `1`–`9`, `0` in the order listed above. The current emotion name must be displayed. Any triggered emotion holds for 3–5 seconds, overrides the current expression, and then eases back to `idle`; a new trigger during the hold replaces it immediately. Transitions must be smooth (roughly 150–400 ms), not abrupt sprite swaps.

4. **Idle life and self-animation.** When there has been no deliberate input (gesture, picker, toggle, shake, or clip action) for about 5 seconds, the avatar comes alive on its own: irregular blinks every 2–6 seconds, small slow saccades/gaze drift, breathing or gentle sway, and occasional ear/eye/brow flicks. Every 6–12 seconds while idle it may self-trigger one random non-idle emotion for 3–4 seconds (recorded in the activity feed as a self-trigger, e.g. `idle → curious (self)`), optionally accompanied by babble. Passive pointer tracking alone does not keep idle life switched off. The avatar must never sit frozen. With `prefers-reduced-motion: reduce`, lower bounce/blur intensity but keep every function usable.

5. **UI gestures on the stage.** Use pointer events so mouse, touch, and stylus share one recognizer scoped to the avatar stage (control-panel clicks and playback controls must not trigger avatar gestures). Implement these mappings with sensible dead zones and no double-firing:
   - tap → `happy`
   - double-tap → `surprised`
   - long-press (~600 ms, little movement) → `grumpy`
   - swipe up → `excited`
   - swipe down → `sleepy`
   - swipe left → `shy`
   - swipe right → `proud`
   - two-pointer pinch in or out → `dizzy`
   - circular drag around the stage center (at least a 270° sweep in about 1.5 s) → `curious`
   A visible HUD line shows the last recognized gesture and its timestamp; the unified activity feed logs it. Include a short gesture legend reachable from the UI so a first-time user can discover all mappings.

6. **Real accelerometer reaction.** Use the browser `DeviceMotion` API on a real device. On the first stage interaction, request permission when the platform requires it (e.g. iOS), then attach the listener. Tilt must move the gaze/head/eye assembly with springy damping in the tilt direction (clamped so the face never leaves its sockets), and acceleration magnitude adds a small bounce. A rapid shake — at least two clear direction reversals above a sustained acceleration threshold within about 600 ms — triggers `dizzy` for roughly 4 seconds plus babble. The diagnostics panel must show live `x / y / z` accelerometer values and a status of `live`, `unavailable`, or `denied`. No desktop fallback or synthetic accelerometer is required; if the device or permission provides no motion events, show `accelerometer unavailable` (or `denied`) and keep everything else working. Never fake sensor movement.

7. **Synthesized Minion-style verbalization.** The avatar must be able to "speak" short bursts of original nonsense babble — no recognizable words, no copyrighted melody, no SpeechSynthesis, no TTS, and no external audio files. Generate it with Web Audio (oscillators/noise/filters/formant-like sweeps) as at least three distinct syllable patterns with randomized pitch and rhythm, lasting about 0.4–1.2 seconds. Trigger babble on emotion-changing gestures, shake, and occasionally while idle; never run it in a continuous loop. Provide a clearly labelled avatar-voice mute toggle, and resume the AudioContext only from a user gesture. While babble is sounding, suspend microphone VAD/clipping (and log `mic paused for babble`) so the page does not record its own voice; resume automatically afterward. The mouth may animate during babble as an expression, but there is no required lip-sync.

8. **Microphone toggle and live meter.** Provide an obvious `Microphone` on/off toggle, off by default. Toggling on calls `getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } })`. While on, keep the microphone stream live, update the toggle state and an accessible live level meter (RMS dBFS) at 20–30 Hz, and never route the live microphone to the speakers — visual monitoring only. Toggling off stops every audio track, closes/disconnects the audio nodes, releases the device, and updates the UI. Permission denial, no input device, or device-in-use must produce an inline error message, leave the toggle off, and never leave a stuck "on" state.

9. **Voice-activity detection and auto-clipping.** From the live microphone stream, compute RMS with an `AnalyserNode`. Track an adaptive noise floor (calibrate for the first ~0.5 s of monitoring) and show current level, noise floor, and thresholds in diagnostics. Speech starts when the level exceeds the noise floor by at least 8 dB for about 120 ms and ends when it stays within 4 dB of the floor for about 700 ms (hysteresis; parameters may be tuned but must be visible). On speech start, start a `MediaRecorder` clip on the already-live stream; on speech end, stop that recorder and save an independently playable audio clip with metadata `{ id, kind: "audio", startedAt, endedAt, duration, size, blobUrl }`. Clips shorter than about 0.4 s are discarded and logged; continuous speech longer than 15 s is split into consecutive clips while the stream stays live. The microphone stream must never be stopped or re-requested to cut a clip. Log `speech start`, `speech end`, `clip saved`, and `discarded` events. VAD must not trigger on the app's own babble or clip playback.

10. **Camera toggle and live preview.** Provide an obvious `Camera` on/off toggle, off by default. Toggling on calls `getUserMedia({ video: true })` (or a sensible resolution constraint) and displays a live, mirrored preview inside the stage/dashboard. Toggling off stops every video track, clears the preview, releases the camera, and updates the UI. Permission denial, no camera, or camera-in-use must show an inline error and leave the toggle off. No image uploads or external imagery.

11. **Bare-bones camera motion detection.** While the camera is on, continuously sample the live video into an offscreen canvas downscaled to at most 160×120 at about 12–15 fps, convert to grayscale, and compute the fraction of pixels whose luminance changed by more than about 18/255 versus the previous frame. Motion starts after the changed-pixel score exceeds about 2% for two consecutive analysis frames; motion ends after the score stays below about 1% for about 600 ms (hysteresis). Display the live motion score, threshold, and state (`MOTION` / `IDLE`) in the HUD/diagnostics and mark motion intervals on the activity timeline. A static scene with ordinary sensor noise must remain `IDLE` for at least 10 s; waving a hand in front of the lens must trigger `MOTION` within about 1 s. The camera stream and preview must keep running throughout — detection never stops the camera.

12. **Camera motion clipping without stopping the stream.** On motion start, create and start a `MediaRecorder` on the already-live video stream; on motion end, stop it and save an independently playable video clip with metadata `{ id, kind: "video", startedAt, endedAt, duration, size, blobUrl }`. Do not call `getUserMedia` again or stop/restart the camera tracks to cut a clip. Continuous motion longer than 15 s is split into consecutive clips while the stream stays live. Discard and log clips shorter than about 0.4 s. The live preview must not blank, freeze permanently, or renegotiate when clipping occurs. Select the first supported MIME type from a sensible fallback order (`video/webm;codecs=vp9,opus`, `video/webm;codecs=vp8,opus`, `video/webm`, `video/mp4`); log the chosen type. Log `motion start`, `motion end`, `clip saved`, and `discarded` events, and keep the last motion score visible until the next sample.

13. **Unified live activity feed.** Provide a persistent dashboard that works with either or both devices on: microphone and camera toggle chips, live input meter, motion score, accelerometer status, current emotion, clip count/size, and one timestamped activity feed (local `HH:MM:SS`) combining gestures, emotion changes (manual and self-triggered), shake, mic speech start/end, camera motion start/end, clip saved/discarded, permission errors, and playback pause/resume. When both devices are on, events interleave in real time with timestamps; audio and video clips do not need to be synchronized. Keep the feed bounded (e.g. the latest 200 entries) and readable without covering the avatar or controls.

14. **Playback mode with a "virtual pause".** The clip library lists audio and video clips with type, duration, start time, size, and a thumbnail for video where possible; each row has Play and Delete, plus a Clear all action. Playing a clip opens a dedicated playback overlay/player with play/pause, seek, current/total time, and Stop/Close. While any clip is playing, live capture must pause virtually:
   - Microphone and camera toggles stay in their current on/off state and the device tracks remain live — never stop the tracks and never ask the user to re-enable them afterward.
   - Suspend voice-activity detection, auto-clipping, camera motion detection, and camera motion clipping. Disconnect/mute the microphone from VAD/recording so playback audio can never enter the microphone path or create a clip; also suppress avatar babble while a clip plays.
   - Freeze or dim the live preview behind the overlay and show a clear `Live paused for playback` badge.
   - When playback ends, is stopped, or is closed, automatically resume live preview, VAD, motion detection, and clipping with the same toggles still on; if the user switched a device off during playback, it stays off after.
   Playback must produce zero new clips and zero speech/motion events from the interval containing the playback. Audio playback goes only to the audio output device. This behavior must also work when the microphone and camera are off, using stored clips.

15. **Clip library, retention, and cleanup.** Clips live in browser memory for the session and remain playable after microphone/camera toggles are turned off, after emotion changes, and after other clips play. Show a running count and total bytes. Enforce a cap of 50 clips or 200 MB, whichever comes first: evict the oldest clip, revoke its Object URL, update the list, and log the eviction. Delete and Clear all must revoke Object URLs and remove the rows. Reloading the page may clear the session (persistence is a stretch goal). No clip, frame, or audio sample may leave the browser.

16. **Ambient sensor-to-avatar life.** When not overridden by an explicit gesture or picker emotion, sensor state should subtly drive the avatar: microphone RMS gently dilates pupils and lifts an eyelid with loudness, speech start briefly turns the face toward `curious`/listening for about 2 seconds, and camera motion shifts the gaze toward the centroid of the moving region (computed from the same downscaled frame grid) with a short curious glance. Explicit gestures and picker emotions always take priority for facial expression during their 3–5 second hold; shake still triggers `dizzy`. Ambient reactions must be visible but never required for the core gesture/emotion tests.

17. **Built-in help and diagnostics.** Provide a Help overlay/panel reachable from a visible button, listing all ten emotions with keyboard shortcuts, all gestures, the microphone/camera/accelerometer permission notes, and a short "try this" test procedure. Provide a Diagnostics panel (toggleable) that shows browser/secure-context capabilities, microphone state + RMS dB + noise floor + thresholds, camera state + motion score + threshold + analysis FPS + chosen MIME types, accelerometer status and x/y/z, current emotion, last gesture, clip count/bytes, and activity-log count. Diagnostics must be observable without opening developer tools and must not block interaction when hidden.

18. **Responsive, accessible, and resource-bounded.** The layout must stay usable with no horizontal scroll at 390×844 portrait and 1440×900 desktop viewports, with controls reachable by thumb on mobile. Use real `<button>` elements with accessible names, visible focus outlines, at least 44 px touch targets, ARIA labels/pressed states for toggles, keyboard support for picker/player (`1`–`0`, Escape closes overlays), and adequate contrast. Respect `prefers-reduced-motion`. Run avatar animation with `requestAnimationFrame`; keep frame analysis near 12–15 fps and VAD near 20–30 Hz rather than spinning multiple 60 fps loops. No uncaught console errors during normal use, permission denial, or device removal.

19. **Device lifecycle and privacy.** Turn off a device immediately releases its tracks and related audio nodes; leaving or hiding the page (`pagehide`/unload) stops active tracks. Granting one device must not implicitly request the other. All media processing happens locally in the browser; no server, WebSocket, analytics, or third-party media upload is used. Never print or store secrets. Handle `NotAllowedError`, `NotFoundError`, `NotReadableError`, and unsupported APIs with human-readable inline messages and consistent toggle state.

20. **Sign-off.** The finished solution must display, somewhere easy to spot, the actual date and time it was produced (with timezone) and the model or author that produced it: show it in an always-visible footer in the UI and as a header comment in `index.html` and in each source file if the code is split. Use the real production timestamp and true identity; do not fabricate, and do not derive it from `new Date()` at runtime.

## Constraints

- **Stack:** HTML/CSS/JS only, using browser APIs such as `getUserMedia`, `MediaRecorder`, Web Audio, Canvas 2D/SVG, Pointer Events, and `DeviceMotion`. No backend, agent harness, speech recognition, TTS, AI service, or external media files. Third-party frontend libraries (including pinned CDN URLs) are allowed, but zero dependencies is preferred; all application behavior must be in the delivered static artifacts.
- **Media constraints:** Microphone and camera start only from explicit toggles. Use `echoCancellation`, `noiseSuppression`, and `autoGainControl` for audio. Never route the live mic to speakers. Camera preview is mirrored. Choose a supported `MediaRecorder` MIME type with fallback; show an explicit message if `MediaRecorder` is unavailable.
- **Clipping rule:** Cutting clips means starting/stopping a `MediaRecorder` on the existing live stream. Never stop, re-request, or replace the underlying camera/microphone tracks to produce a clip.
- **Playback rule:** Playback is a virtual pause of live capture: tracks and toggle states remain on, detection and clipping are suspended, microphone analysis is disconnected, and live capture resumes automatically when playback ends. Stored clips are session-only unless implementing a stretch goal.
- **Avatar assets:** All visuals are procedural (SVG/Canvas/CSS); all sounds are synthesized with Web Audio. No external images, icon packs, fonts, audio samples, or video assets are required.
- **Limits:** Keep at most 50 clips or 200 MB (oldest evicted, Object URLs revoked); keep the activity feed to at most ~200 rows; downsample motion-analysis frames to ≤160×120 at ~12–15 fps; VAD at ~20–30 Hz.
- **Interaction boundary:** Avatar gestures are recognized only on the avatar stage. Playback overlays swallow input and keep underlying stage gestures from firing. Keyboard shortcuts work when an input is not focused.
- **Privacy:** No network upload of camera/mic data or clips; no localStorage requirement for the core (in-memory is fine); no secrets in logs or source.
- **No sync requirement:** Audio and video clips are independent; timestamps are sufficient. Synced combined review is optional.
- **Secure context:** Camera, microphone, and motion APIs require HTTPS or localhost on mobile devices; the UI must tell the user when an insecure origin blocks them.

## Sample Data / Inputs

No fixture files are required: all media is live from the device. Use these canonical mappings while implementing and testing.

### Emotions and keyboard shortcuts

| Key | Emotion | Visual cue (minimum) |
|:---:|---------|----------------------|
| `1` | `idle` | relaxed eyelids, soft neutral mouth, slow blink |
| `2` | `curious` | one brow raised, unequal pupils, small "o" mouth |
| `3` | `happy` | bright catchlights, raised cheeks, broad smile |
| `4` | `surprised` | very wide eyes, small pupils, lifted brows, open mouth |
| `5` | `sleepy` | heavy half-lids, slow droop, yawn mouth |
| `6` | `grumpy` | furrowed brows, narrowed eyes, frown |
| `7` | `shy` | eyes glance sideways, blush, small wavy smile |
| `8` | `excited` | starry eyes, bounce, wide open smile |
| `9` | `dizzy` | spiral/spinning pupils, wobbling head/mouth |
| `0` | `proud` | chin/head raised, sparkle eyes, satisfied grin |

### Gestures

| Input | Emotion |
|-------|---------|
| tap | `happy` |
| double-tap | `surprised` |
| long-press ~600 ms | `grumpy` |
| swipe up / down / left / right | `excited` / `sleepy` / `shy` / `proud` |
| pinch in/out | `dizzy` |
| circular drag ≥270° in ~1.5 s | `curious` |
| device shake (two reversals in ~600 ms) | `dizzy` |
| pointer/touch move | gaze follows pointer (no emotion change) |

### Example activity-feed lines

```text
18:42:01  GESTURE   swipe up → excited
18:42:01  EMOTION   curious → excited
18:42:01  VOICE     babble 0.7 s
18:42:04  MIC       speech start (level -22 dB, floor -46 dB)
18:42:06  MIC       speech end → clip audio-003 saved (2.1 s, 24 KB)
18:42:10  CAM       motion start (score 7.3%)
18:42:12  CAM       motion end → clip video-002 saved (2.4 s, 412 KB)
18:42:15  PLAYBACK  start video-002 — live capture paused
18:42:17  PLAYBACK  end — live capture resumed
18:42:20  IDLE      self-trigger → curious
```

### Manual verification script

1. Load the page cold: no permission prompts appear; the avatar is visible and blinking; diagnostics shows accelerometer unavailable on a desktop; console has no errors.
2. Trigger every gesture on the stage and every keyboard shortcut; verify emotion names, distinct visuals, 3–5 s hold, return to `idle`, HUD last-gesture line, and feed rows.
3. On a phone over HTTPS/localhost, tap the stage to grant motion permission; tilt the device and confirm gaze/head offset; shake and confirm `dizzy` plus babble; deny/reset permission and confirm the status reads `unavailable`/`denied`.
4. Toggle Microphone on, speak a short phrase, then stay quiet: verify meter movement, speech start/end events, one saved audio clip, no clip while silent, and that the toggle stays on. Toggle off and confirm the track is released.
5. Toggle Camera on and wave a hand: verify live mirrored preview, motion score jumping, start/end markers, one saved video clip, and that the preview never stops or blanks. Turn off and confirm the track is released.
6. Turn both on, wave and speak: verify both event streams appear interleaved in the activity feed. Play an audio clip while both are on: verify the virtual-pause badge, unchanged toggle states, zero new clips during playback, and automatic live resume after playback. Repeat with a video clip.
7. Turn both devices off, play stored audio and video clips: both must still play. Clear all: list and byte counter return to zero and no errors occur.
8. Inspect the Help overlay and Diagnostics panel; confirm every metric and mapping is visible without DevTools.

## Deliverable

```text
mo-chan-big-eye-motion-buddy/
├── index.html          # complete static entry point; CSS/JS inline or referenced locally
└── (optional) local CSS/JS/assets or prebuilt static framework output
```

Run it from the submission directory:

```sh
python3 -m http.server 8080
# open http://localhost:8080/
```

For phone accelerometer/camera/mic testing, serve the same static folder from an HTTPS origin or a localhost-accessible secure context. There is no install step, backend, or build step at run time.

## Done When

- [ ] Cold load shows the avatar with no permission prompts; all behavior is client-side; `python3 -m http.server` serves the complete app; no console errors; insecure/unsupported browsers get a clear message.
- [ ] The avatar's oversized eyes dominate the stage, react to pointer/touch gaze tracking with smooth motion, and are clearly original and programmatic.
- [ ] All ten emotions are visibly distinct, selectable by mouse/touch and keys `1`–`0`, hold 3–5 s, and return to `idle`; self-triggered and gesture-triggered emotions plus babble appear in the activity feed.
- [ ] Tap, double-tap, long-press, four swipes, pinch, and circular drag trigger their mapped emotions without double-firing; pointer tracking and idle life continue normally.
- [ ] On a motion-capable device, tilt moves the face/gaze, shake triggers `dizzy`, live x/y/z appear in diagnostics, and denial/unavailable is reported without faking motion.
- [ ] Avatar babble is synthesized, non-verbal, varies per utterance, can be muted, and automatically pauses mic VAD so it never records itself.
- [ ] Microphone toggle requests permission only on click, shows a live visual-only meter, handles denial, and releases the track on off/pagehide.
- [ ] Speech starts a clip, silence ends it, quiet periods create no clips, short blips are discarded, long speech splits at 15 s, and the mic stream remains live between clips.
- [ ] Camera toggle requests permission only on click, previews mirrored live video, handles denial, and releases the track on off/pagehide.
- [ ] Motion detection shows a live score, respects start/stop hysteresis, stays idle on a static scene, and triggers on a hand wave while the preview keeps streaming.
- [ ] Motion intervals create independently playable video clips without stopping/re-requesting the camera; long motion splits at 15 s; clip metadata and feed entries appear.
- [ ] The unified activity feed interleaves gestures, emotions, mic, camera, playback, and errors with timestamps and stays bounded.
- [ ] Playing a clip keeps mic/camera toggles on and tracks live, shows the virtual-pause state, suspends VAD/motion/clipping, creates zero new clips during playback, suppresses babble, and auto-resumes live capture afterward.
- [ ] Clips remain playable after toggling devices off, playback handles seek/stop/close, 50-clip/200 MB eviction works with URL revocation, and Clear all empties the library.
- [ ] Ambient avatar reactions (pupil dilation, listening glance, motion-centroid gaze) are visible and yield to explicit gesture emotions.
- [ ] Help and Diagnostics panels expose every mapping and live metric; layout works at 390×844 and 1440×900 without horizontal scroll; keyboard, focus, touch sizes, reduced-motion, and contrast are handled.
- [ ] Device lifecycle is clean: no stuck toggles, tracks stopped on off/pagehide, no uploads or backend calls, no Object URL leaks.
- [ ] The visible footer and source header show the real production date/time with timezone and the real model/author identity.

## Stretch Goals (optional)

- Persist clips in IndexedDB across reloads with quota-aware eviction and restore them into the library.
- Add clip Download buttons and an exportable session manifest JSON with timestamps, durations, and sizes.
- Add synchronized combined audio/video review: align clips by start timestamp on one timeline without changing the independent clip pipeline.
- Render waveform previews for audio clips, first-frame thumbnails for video clips, and a zoomable activity timeline.
