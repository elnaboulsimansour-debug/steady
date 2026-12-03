# Steady — status

## Measured (synthetic data with exact ground truth)
| Feature | Result |
|---|---|
| Stabilization (video) | jitter 8.4 -> 1.2 px (86 % less) |
| **Gyro** (scrambled axes, noise, offset) | offset recovered 498 ms (true 500), focal 728 px (true 700); jitter 15.8 -> 1.2 px (**93 %** less) vs 76 % video-only on the same rotation footage |
| Subject tracking | median 0.96 px (textured), 0.85 px (flat) |
| Edge fill | error 13.3 (mirror) -> 3.4 |
| Clone Vibe | colours 62 % closer to reference, skin hue shift 4 deg (15.7 deg unprotected) |
| Auto-framing | subject found to 15 px; kept in 9:16 / 1:1 windows 93 % / 92 % of in-shot frames |
| **Auto-tune** | shaky clip -> smoothness 95 + wobble fix; near-steady clip -> smoothness 60, no wobble fix (chosen from measured leftover jitter inside a crop budget) |
| **Manifest** | export -> parse -> export identical; LLM-style edit (smoothness, trim, transition, title) applied; invalid manifests rejected atomically with precise messages |
| **Ghost-cut** | deleting 'um'/'uh' words ripple-deleted 0.7 s of video; purge removed fillers + dead air; undo restores both |
| **Dead air** | real audio: silence found at 1.5-3.5 s (true 1.5-3.5 s) |
| **Pacing** | static + silent clip 80 % red, lively cut clip 0 % red |
| **Multiverse** | fork / switch / range-merge verified; split-screen compare renders |
| **Transitions** | 3 clips with dissolve + cut: 5.47 s (expected 5.46 s), audio crossfaded |
| Neural fill | plumbing verified with a stand-in ONNX model (0-255 and 0-1 outputs); real LaMa weights not available in my sandbox |
| Whole app | headless run through split, undo, pacing, transcript, manifest, multiverse; 2-clip project -> final + 9:16 + 1:1 |


## v1.0 Beta (Windows)
- **Version** 1.0.0-beta.1 (`steady.version_label()` shows "1.0 Beta"); the 7.x numbers were never published.
- **Motion**: intro.py (dot logo assembles), DotHeading.reveal (page titles), widgets.crossfade (page switches), Toggle / Tile / Tabs springs, ProgressButton glide + sheen + finish flash, dialog fade-in (pop_in), palette / shortcut sheet fade-out, look thumbnails fade in, timeline shimmer, DropHint overlays. All gated by theme.motion().
- **Safety**: recovery.py (45 s copy, offer after an unclean exit, "Continue where you left off"), errors.CrashDialog + faulthandler crash.log, feedback.py (prefilled GitHub issue, paths redacted).
- **Updates**: pre-release ordering in updater.vtuple, /releases list instead of /releases/latest, update_source.txt, update_beta, tools/publish_release.py, RELEASING.md.
- **Next**: code signing (SmartScreen), video background removal, voice-over, macOS builds.

## v7.0
- **Design system** (theme.py): tokens BG / PANEL / PANEL2 / OVER (graphite steps), LINE / LINE2, TEXT / MUTED / FAINT, GREEN (+ GREEN_HI, GREEN_DIM, SEL), VIEW (the stage). Lucide icons through icons.paint_icon (QSvgRenderer, recoloured per call, cached).
- **Sentence case at the translation layer** (i18n.quiet): any ALL-CAPS string that reaches the screen through t() is turned into sentence case in every language, keeping acronyms and units. Measuring and painting hooks translate only (painted text may be the user's own).
- **Controls** (widgets.py): TickSlider redrawn (filled track, knob, centre mark, typed values), Segmented / Toggle / Tabs / Tile restyled, ProgressButton, chip buttons.
- **Media bin** (mediabin.py), **export sheet** (exportsheet.py), **track headers** (timeline.set_headers), **workspace cards** in the wizard (assets/onboard, made by tools/onboard_shots.py).
- **AI**: voice_ai.py (GTCRN streaming ONNX, verified identical to the authors' output), transcript.caption_lines + Main.make_captions, interp.py (DIS optical flow in-betweens in the export), bgremove.py (IS-Net + guided-filter edge). tests_ai.py covers all four.

## v6.2
- **Title designer** (textpanel.py, titles.py): every title has typography (weight 100-900, italic, tracking, line height, alignment, case), colour (fill, gradient, opacity), outline, soft shadow and glow (blurred off-screen layers), box / bar / underline backing, rotation and several lines. 16 built-in styles render their own thumbnails with the real title engine; user styles are stored in settings. Designs are saved in the project manifest (only the values that differ from the defaults) and round-trip exactly (tests_project).
- **Direct manipulation** (preview.py): move with snapping and guides, corner resize, rotation handle, nudging, double-click to edit. Every drag is one undo step. tests_text_ui drives it with real mouse and key events.
- **Complex scripts**: Arabic, Hebrew and Devanagari lines are never split into letters or letter-spaced; per-script font fallback through QFont.setFamilies.
- **Layout that survives translation**: FitButton / FitLabel / AdaptiveRow (widgets.py) - help buttons step aside first, then padding, then words shorten with an ellipsis; slider labels size to the language; captions wrap. Checked: no inspector page or the timeline toolbar is wider than the window in any of the 11 languages at 1280 x 720.

## v6.1
- **Live analysis view** (livescope.py): ~20 Hz snapshots from the analysis thread (frame, kept/rejected points, motion, raw vs smoothed path), drawn over the preview; the real analysis is not slowed down.
- **Pin** (pin.py): segment-mask tracker forward and backward from the clicked frame, through the stabilization matrices; title offset, rotation and scale per frame. Measured median error 0.2 px on a synthetic move.
- **Speed and ramps** (speed.py): float source position per output frame, frames blended between 8 % and 92 % of the way, sound retimed (atempo for constant speed, varispeed for ramps). Retimed lengths exact in tests_motion.
- **Audio studio** (audio_studio.py, audio_fx.py): 37 tools, 10 ms crossfades at selection edges, reverb/echo tails ring into the following audio, 12-step undo. Noise removal measures the recording's noise floor first (floor -26.8 -> -40.9 dB on the test take, where the old fixed setting made it worse). Hum removal finds 50 or 60 Hz and every harmonic up to 1 kHz that stands out (test take: 50 Hz line 44.5 -> 8.5 dB above its surroundings, 150 / 250 Hz lines gone; a clean recording is left untouched).
- **Updater** (updater.py, update_ui.py, run.py): GitHub Releases + `steady-update.json` (SHA-256, required modules); app updates in `~/.steady/app/<version>` with automatic rollback after two failed starts; Setup updates run silently and relaunch. tests_update runs the whole cycle against a local mock API.
- **Setup wizard** (onboard.py) and **11 languages** (1,395 strings each; RTL for Arabic and Urdu; per-script fonts).
- **3D text** (text3d.py), font picker with hover preview, 92 families.
- Launch film and 8-day campaign (tools/film/launch61.py, campaign61.py, music61.py): all pictures from the app; Kokoro-82M voices; captions aligned to the pauses in the recorded voice.
- Not done: code signing, real-hardware runs (Windows Setup, Mac apps, sound playback, the real GitHub API).

## v6.0.1
- Home rebuilt: LED drop panel (message drawn by the panel's own dots, cursor halo, lights on drag-over), recent files as a list, quiet links; redraws only during the 1 s opening reveal.
- Inspector shows one page per rail entry; photo rail opens LOOKS / EFFECTS tabs.
- Grade via 33^3 trilinear LUT (cv2.remap, two slices): 14 ms vs 70 ms per 960x540 frame, max 4 / mean 0.5 levels from exact.
- Grain: brightness response as a 256-entry table, wraparound window instead of roll + tile, rfft banks (scipy, all cores): 12 -> 6 ms per preview frame; bank cache capped (~100 MB).
- Look thumbnails on a worker thread: opening Looks went from a 550 ms freeze to ~60 ms.
- Adaptive playback resolution (480 px floor) in PreviewEngine; full size when paused.
- Segment Anything / LaMa: one session per model (locked), one encoder run at a time, CPU arena off. The full 41-step tour peaks at ~2.4 GB in the sandbox.
- Edits during a job are re-applied when it ends; preview errors shown in the status line.
- Setup: load check quoting fixed, CLOSE / Esc / X work on the last page.

## v6 beta
- **Looks** (28, six families) with live thumbnails and one strength slider; each look carries grade + effects.
- **Effects** (15) in one stack, applied after the grade in preview and export; video-only ones skip photos.
- **Grain** rebuilt. Measured on flat 50 % grey at amount 50: mean shift < 0.6, std 8.7, neighbour correlation at 4 px 0.10 (fine, not blotchy), different every frame, std < 3 in pure black, same strength in preview and export.
- **Grade**: film curve, greens, split-tone hues.
- **Portrait mode** (photo): Segment Anything subject + depth-like background blur. Measured: subject detail kept, background texture energy cut by over 40 %.
- **Motion**: 54 xfade transitions, 19 clip moves, 21 title animations; each one verified to move.
- **Ctrl+K search** over every command, look, effect and transition (fuzzy, ranked).
- Intro film and tutorial video removed; the guided tour (41 steps) covers the new features.
- **Interface size** (default 85 %).
- **Offline Windows Setup** (private Python + wheels + models inside) and **macOS apps** (Apple Silicon, Intel), both unsigned.
- Size: LaMa shipped with float16-stored weights via `installer/pack_lama.py` (max 0.87/255, mean 0.005/255 vs fp32 on a 512 px test, same speed); Mac binaries thinned per CPU (`installer/thin_macho.py`, ~91 MB less).
- Not done: Android (skipped for now), code signing / notarization, real-hardware runs of Setup and the Mac apps (CI workflows provided).

## v5 beta
- **Photo editor**: zoom and pan with full-detail re-render, background rendering (proxy while dragging), undo/redo
  history, a shortcut sheet (? / F1).
- **Masks**: click to select (Segment Anything ViT-B, int8 ONNX, CPU/DirectML), Softness and Strength on every mask,
  and a live mask glow in the theme accent.
  - Measured: sample disc inside 1.00 / outside 0.00.
  - Decoder output is post-processed by hand: the export's own resize shifted masks up and to the left.
- **Click to remove**: SAM mask, dilated, then LaMa (or shift-map with seamless clone as the fallback).
  - Measured: sample redness 208 -> 64.
- **Guided tour**: replaces the tutorial video. 37 live steps in 11 chapters, with resume.
- **i18n**: English, Arabic (RTL, IBM Plex Sans Arabic), French and Spanish. 834 strings. Qt setters and QPainter text
  are hooked, so painted widgets are translated too.
- **Themes**: Dark and Ember (light theme removed).
- **Installer**:
  - Express: starts by itself after a 5 s countdown.
  - Downloads the SAM and LaMa models.
  - Opens Steady when done.
  - SmartScreen can only be avoided by code signing.
- **Intro film**: rebuilt around ten footage slots, with a new score. 16:9 and 9:16 cuts, plus the story teaser.

## Next
- Real footage in the film slots (shot list: tools/film/SHOTLIST.md).
- A code-signing certificate, so SmartScreen trusts Setup.
- Replace the tour's sample files with your own footage.

## v4.1 (this build)
- **Home screen**: wordmark with shimmer, OPEN / TUTORIAL / BATCH cards, recent files, eco badge.
- **Performance profiles**: AUTO / QUALITY / BALANCED / ECO (Settings). ECO: preview <= 640 px, 24 fps preview cap,
  540 px analysis, 2 OpenCV threads, springs/glass/intro off, pacing on demand. AUTO picks ECO on <= 4 cores or < 8 GB RAM.
- **UI polish**: rounded flat controls, green hover states, circular play button, status LED, version chip, green-edged tooltips.
- **EXE pipeline**: build-exe.bat -> dist/Steady/Steady.exe + Steady-Windows.zip; GitHub Action "Build Steady.exe" uploads the same.
- **Editor flow**: home is full-bleed (no empty inspector/timeline around it); loading a video lands straight in the
  clip's controls; STEADY logo goes home, RESUME EDIT card returns; project panel redesigned.
- **Tutorial film v4**: ~125 s, 1080p30, music; rendered by tools/make_tutorial.py. REAL footage when tools/footage/
  holds the three CC clips (see its README): a 1080p construction-site clip given synthetic handheld shake and then
  stabilized by the real engine (cold open: RAW vs STEADY, full-bleed, graded), Big Buck Bunny and a macro flower as
  B-roll, a real flower frame as the Clone Vibe reference, and motion-diff subject detection for the lasso scene.
  Falls back to generated footage when the clips are absent. All UI shots are the real app driven headlessly.

## Version 5 (this build)
- **Photo editing**: stills become short clips internally so grade/mask/titles/Ken-Burns all apply; `SAVE PHOTO` re-renders from the
  ORIGINAL file at full resolution (tested: 2400x1350 in, 2400x1350 out, grade applied).
- **Colour + masks** (`steady/grade.py`): 15 controls, 12 looks, 3 mask shapes, 6 mask effects. `tests_grade.py` asserts the direction
  and magnitude of every control (exposure, contrast, saturation, temperature, highlights vs shadows, sharpen, vignette, neutral = bit-identical)
  and that masks do not leak outside their shape. Round-trips through the manifest (`tests_project.py`).
- **AI upscaler**: bundled ONNX Real-ESRGAN (compact x4 general + anime), converted from the official weights WITHOUT PyTorch by
  `tools/make_esrgan_onnx.py`. Runs on onnxruntime (DirectML / CUDA / CPU), tiles large frames. `tests_upscale.py`: 13x sharper than
  linear resizing, colour drift < 3/255, tiling verified. This replaces the fragile pip/Vulkan path (which is still used when present).
- **Themes**: `steady/theme.py` rebinds its colour names and bumps VERSION; `panel.py` replaced the glass renderer, which is deleted.
- **Onboarding**: `steady/onboard.py` - 4-pane setup wizard + a coach-mark tour with a cut-out spotlight over real widgets.
- **Titles/motion**: 15 title animations and 6 styles (`tests_titles.py` checks each one draws, animates and respects its time window),
  12 clip moves, 20 xfade transitions (all verified to exist in the bundled FFmpeg).
- **Films** (superseded - both films were rebuilt from scratch in a later build, see below): the 42 s intro and the rebuilt tutorial
  (which now also renders a separate cinematic intro track).

## This build
- **Opt-in stabilization**: `plan_from_settings` returns an identity geometry unless `stab` is set. Verified: with the
  toggle off the before/after preview frames are bit-identical; with it on they differ.
- **Tool rail** (`steady/rail.py`): 12 entries, hidden/relabelled for photos (DEVELOP / CROP / TEXT / EXPORT) and
  filtered by SIMPLE/PRO. Accordion numbering follows what is actually visible.
- **Photo develop engine** (`steady/photo.py`) + panel: white balance (+ eyedropper), parametric and spline tone
  curve, 8-band HSL mixer, detail, geometry, 12 presets, auto tone, histogram. `tests_photo.py` asserts each
  control's direction and that bands do not leak into each other; neutral develop is bit-identical.
- **Audio post** (`tools/post.py`): synthesised SFX bank, cut-synchronised bed, ducking, BS.1770 loudness and a
  4x-oversampled true-peak limiter. Measured on the intro: **+5.5 dBTP -> -0.9 dBTP, -14.0 LUFS**.
- **Pacing**: the tutorial's camera move used to finish at 45% of each shot and then hold - that single easing
  term caused most of the measured 53% static time. Moves now run the whole shot, and all holds are scaled by 0.64.

## Measured result of the film re-cut

| | intro before | intro after | tutorial before | tutorial after |
|---|---|---|---|---|
| Length | 42.0s | 30.2s | 154.2s | 98.5s |
| Cuts | 2 | 15 | 2 | 38 |
| Mean shot | 21.0s | 1.9s | 77.1s | 2.5s |
| Longest shot | 29.4s | 3.8s | 146.5s | 7.8s |
| Static time | 55% | 32% | 53% | 24% |
| True peak | **+5.5 dBTP** | -1.1 dBTP | -0.5 dBTP | -1.8 dBTP |
| Integrated | -12.2 LUFS | -12.7 LUFS | -10.5 LUFS | -14.0 LUFS |
| Loudness range | 10.0 LU | 11.9 LU | 3.2 LU (crushed) | 4.4 LU |

Note on measuring cuts: a global-threshold shot detector reports only 2 cuts in the new intro, because the many
hard cuts raise the median frame difference until the threshold outruns the signal. A local-threshold detector
finds all 15, at exactly the planned timestamps.


## This build — photo editor, motion, films from scratch

- **Photo engine part 2** (`steady/photo_fx.py`): texture, dehaze (dark-channel prior), three-way colour grading,
  lens corrections (corner light, distortion, colour fringe), perspective keystone, film grain with size,
  heal brush, red-eye, control points, five local-mask kinds with their own adjustments, lens blur, glow,
  HDR, Drama, frames. `tests_photo2.py` checks each tool's direction and that it is bit-identical at zero and
  outside its mask; a preview-vs-full-resolution test checks the export matches what you saw (0.1/255 apart).
- **Heal is a real content-aware fill**: diffusion inpainting smeared a stone into a grey blob, so heal now
  runs OpenCV's patch-based shift-map on a crop around each stroke (~2.5 s for a stone-sized fill), cached so
  later slider moves are instant. LaMa is still used first when its model is installed.
- **UI test of the whole Develop panel** (`tests_photo_ui.py`): drives the real window through all 8 tabs,
  every paint tool, history, snapshots and Sync, asserting each action reaches the stored edit AND changes the
  picture. It caught two real bugs, both fixed: the video engine was overwriting the Develop preview with an
  ungraded frame, and the shadows colour wheel only affected near-black pixels.
- **ORIGINAL button** replaces the before/after slider (hold or tap-to-lock, `\` key, 140 ms crossfade).
- **Motion**: gliding rail selection, eased hover, sliding status ticker, gliding segmented pills, tab fades.
  All gated by `theme.motion()` (off in ECO).
- **Films from scratch** (`tools/film/`): see the README's Films section for the measurements.
- **Windows build**: `realesrgan-ncnn-py` (no Python 3.14 wheel) is no longer installed anywhere.

### Film measurements (tools/film/measure.py)
| | old intro | new intro | old tutorial | new tutorial |
|---|---|---|---|---|
| Length | 42.0 s | 30.0 s | 154.2 s | 93.6 s |
| Cuts | 2 | 19 | 2 | 94 visual changes* |
| Static time | 55 % | 0 % | 53 % | 28 % |
| Integrated | -12.2 LUFS | -15.0 LUFS | -10.5 LUFS | -14.8 LUFS |
| True peak | **+5.5 dBTP** | -1.5 dBTP | -0.5 dBTP | -3.4 dBTP |

\* the detector counts chapter wipes, UI state changes and camera moves in the tutorial, not only edits.

## Not verified / limits
- AI upscaler: the bundled ONNX path is tested end to end on the CPU here. DirectML (Windows GPU) has NOT been exercised in this
  environment - it falls back to the CPU automatically if the provider is missing. The optional x4plus download still needs a Vulkan driver.
- The .exe build itself ran only in CI instructions, not on a real Windows PC here.
- The new films and the photo editor were checked frame by frame here, not watched on a real Windows PC.
- Heal on very large areas (a person) takes several seconds on a slow CPU and can repeat nearby texture.
- Real Windows PC (installer, PyInstaller .exe, audio in the in-app player): run the "Windows install test" workflow or Steady-SelfTest.bat
- Real footage tuning: use Tune-My-Footage.bat; send me the report
- Real Whisper, real LaMa model, real GoPro GPMF files (formats implemented per spec, tested on generated data)
- Transitions are applied on export, not in the live preview; one video track; clips preview one at a time
- Clone Vibe and AI fill are slow on CPU; Liquid glass is an approximation
