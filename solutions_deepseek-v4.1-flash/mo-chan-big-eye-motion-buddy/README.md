<!--
  Mo-Chan — Big-Eye Motion Buddy
  Produced: 2026-12-28 21:13:10 CET (UTC+01:00)
  Author / Model: DeepSeek V4.1 Flash 1214 (opencode-go / deepseek-v4.1-flash)
-->

# Mo-Chan — Big-Eye Motion Buddy

A standalone, local-only static app. A minimalist matte off-white rounded-cube desk toy with a
black inset screen face, glowing rounded-square LED eyes and a tiny mouth is the hero.
All gestures, synthesized babble, microphone VAD/clipping, camera motion detection/clipping,
clip library and virtual-pause playback run entirely in the browser with zero dependencies and
no network calls.

## Run

```sh
cd mo-chan-big-eye-motion-buddy
python3 -m http.server 8080
# open http://localhost:8080/
```

For camera, microphone, and accelerometer testing on a phone, serve the same folder from an
HTTPS origin or a localhost-reachable secure context.

## Files

- `index.html` — entry point, inline procedural rounded-cube SVG avatar, compact corner tools, controls drawer, overlays
- `styles.css` — minimal dark studio UI, responsive desktop/mobile layouts
- `app.js` — avatar emotions/idle life, gestures, DeviceMotion, Web Audio babble, media pipeline

## Quiet UI

The avatar owns the full-viewport stage. Small corner buttons open the Controls drawer (emotion
picker, live capture, clip library, timeline/activity feed), Gesture legend, Help and Diagnostics.
No permissions are requested on load. Microphone and camera start only from their own toggles in
Controls; motion permission is requested on the first stage interaction when the platform requires
it (e.g. iOS). All clips live in memory for the session and never leave the browser.

Produced 2026-12-28 21:13:10 CET (UTC+01:00) by DeepSeek V4.1 Flash 1214.
