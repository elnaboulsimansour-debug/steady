# Steady Beta 1.0: the free, offline video, photo **and audio** editor for Windows

Stabilize (and **watch it work**), **39 one-click looks**, **28 effects** (star filter, light rays, HDR, glow, real
film grain...), **a title designer with 16 styles and real 3D in 90+ fonts**, **pin text to anything that moves**, **speed ramps**, a full
**audio studio**, **click to select / remove** any object, portrait blur, edit by text, **Ctrl+K search for
everything**, **updates from inside the app**. Free. 100 % offline. No account.
11 languages: English, العربية, Français, Español, Deutsch, Italiano, Português, Türkçe, Русский, हिन्दी, اردو.

## Install

**Download: <https://elnaboulsimansour-debug.github.io/steady/>** (always the newest installer).

**Windows 10/11: run the Setup.** Everything is inside it (a private Python, Qt, OpenCV, FFmpeg, ONNX Runtime with
DirectML, and most AI models), so **Setup downloads nothing**. It starts by itself after a 5-second
countdown (touch any option to stop it), installs for your user (no admin prompt), checks the install works, and
opens Steady when it finishes.
- **"Windows protected your PC"**: SmartScreen shows this for any unsigned download. Click **More info -> Run anyway**.
  Only a paid code-signing certificate removes it.
- Running Setup again repairs or updates. Uninstall from Settings -> Apps; your projects are not touched.
- Rebuild: `installer/build_payload.sh` then `installer/build.sh <payload>` (Linux/macOS, needs NSIS).

**Mac (macOS 14 or newer): open the .dmg and drag Steady into Applications.** Two downloads, both self-contained
like the Windows Setup (a private Python, Qt, OpenCV, FFmpeg, ONNX Runtime with Core ML, the AI models):
`Steady-Mac-Apple-Silicon.dmg` for M1 and newer, `Steady-Mac-Intel.dmg` for Intel Macs (Apple menu -> About This Mac
says which). The app is signed ad hoc but not notarized (that needs a paid Apple Developer ID), so the first time:
- Open Steady, click **Done** on the warning, then **System Settings -> Privacy & Security -> Open Anyway**.
- If it still won't open: `xattr -dr com.apple.quarantine /Applications/Steady.app` in Terminal.
- Updates arrive inside Steady exactly as on Windows: small app updates install by themselves, and an update that
  needs new components downloads the new .dmg, copies the new app next to the old one, and swaps them when Steady
  closes, then reopens it (one click, "Install now"). Only if Steady can't replace itself (for example it runs from
  the .dmg) does it open the .dmg for you to drag into Applications.
- Rebuild: `ARCH=arm64 installer/build_mac.sh` or `ARCH=x86_64 installer/build_mac.sh` (a .dmg on macOS, a .zip on
  Linux for checking). The release workflow builds both on a Mac runner, signs them ad hoc and runs the self-test.

The beta is for **Windows 10/11 only**.

Two AI models are fetched the first time you use them, and Steady shows the size before it starts: the speech model
(captions, transcript, cut the ums) and the 178 MB background model (remove the background). After that Steady
updates itself; nothing about you is ever sent.

## New in Beta 1.0 (third round)

| Area | What changed |
|---|---|
| Simple | A guided path (steady/guide.py): Open, Fix, Style, Text, Music, Export, each with the buttons that matter and Back / Next; the tool rail is Pro and Max only |
| Top bar | Back (editor to Home, edit kept) and Save and quit (saves to the project's file, asks only the first time, then closes); More > Open project / Save project |
| Green screen | steady/chroma.py: auto key from the frame border, chroma-distance matte, guided-filter edges, spill removal, light wrap; behind = colour, picture, video or blur |
| Picture in picture | steady/pip.py: video or picture inset, corner, size, margin, round corners, border, shadow, optional keying |
| Silences | steady/silence.py: per-recording noise floor and speech level, cuts quiet gaps with air kept; one Undo |
| Voice-over | steady/voiceover.py: count-in, preview plays with its sound muted, WAV in Videos/Steady/Voice-overs, added as a sound at the playhead |
| Max | Several brand kits (picked per export), export queue, SRT/VTT subtitle files, handover pack (folder or zip, project pointed at the copies, only real media files), client notes with timecodes, thumbnails |
| Release | A normal (Latest) GitHub release with Steady-Setup.exe, so .../releases/latest/download/Steady-Setup.exe always downloads the newest installer |

## New in Beta 1.0 (second round of fixes)

| Area | What changed |
|---|---|
| Opening files | Home's import card (drag and drop, or Choose a file). Click, drop, recent files, the viewer and the timeline all use one path: videos and photos open in the editor, sound alone opens in the Audio studio, several files at once all come in (several sound files are joined in order; sound dropped with pictures goes to the media bin); unsupported files are named in a toast |
| Templates | 16 ready-made looks with titles, camera moves and music; apply to an open video or pick clips first |
| Captions | Animated word-by-word captions (Highlight, Box, Pop, One word, Word by word, Bounce), right to left in Arabic and Urdu |
| Music | 8 tracks and 12 sound effects made for Steady (free to use anywhere), lowered under speech, Cut to the beat |
| Workspaces | Simple (the essentials), Pro (every editing tool) and Max (Pro + brand kit, one export for many platforms at their loudness, client review copies with timecode and a shot list, templates, batch with the whole edit, hours for invoices; free for a limited time) |
| Audio studio | A box above the tools says whether effects change the selection or the whole track; Cut / Keep selection grey out without a selection; history entries say "selection" or "whole track"; drop sound files on the studio to join them |
| Recovery | Missing media: Locate... (finds the others in that folder too), Retry after reconnecting a drive, or Not now; the backup is deleted only after the project is open again |
| Captions | Caption language in Settings (for example Arabic speech with an English interface); the model and its size are shown before it downloads; the download shows progress and can be cancelled |
| Updates | The launcher ignored the beta number, so an in-app update from one beta to the next never started: fixed (the first test builds are sent the full Setup). Steady.exe, the Setup and the app carry the same version (tools/sync_version.py) |
| Release | dist/release/<version>/ holds Steady-Beta-1.0-Setup.exe, -Update.zip, -Source.zip, -Checksums.txt, -Release-Notes.md and steady-update.json; tools/verify_install.py and a GitHub workflow check an install on clean Windows |
| Removed | The LED drop panel (cursor spotlight, dot grid, trails, ripples); HEIC and RAW, which this build cannot open |

## New in Beta 1.0

| Area | What changed |
|---|---|
| Motion | Steady's LED letters assemble on start; page titles light up dot by dot; panels, switches, tabs, cards, dialogs and the search box glide and fade instead of snapping; the Export button fills smoothly and flashes when done; the timeline shimmers while it reads a clip. All of it follows Settings > Performance > UI spring physics (off in Eco) |
| Feedback | Toasts for finished exports (with **Show in folder**), update checks and recovery |
| Never lose work | A copy of the open project every 45 s; after a crash the next start offers it back; Home offers **Continue where you left off** after a normal close; changing the language keeps the open project |
| Errors | A calm error card (what happened, your work is saved, Copy / Report / Keep working) instead of a raw message box; hard crashes are written to crash.log |
| Beta | Version 1.0.0-beta.1, a Beta badge, **What's new** once per version, **More > Report a problem** (opens a filled-in GitHub issue, user names removed) |
| Updates | Pre-release aware (betas reach testers who opt in), the update source can be set in Settings or in `steady/update_source.txt`, a pasted GitHub link works, `tools/publish_release.py` publishes in one step. See RELEASING.md |
| Timeline | Real waveforms in the audio row (or "No sound" / "Silent"), filmstrip frames that match their moment in the clip, 1-based frame counter |
| Fixes | Save photo button no longer shows in the Audio studio; the search box closes when you leave the editor; photo projects no longer say "297 frames"; the transition length slider hides for a cut; seconds read "0.5 s"; NVIDIA / AMD spelled right; a thumbnail threading bug that could crash on Windows; animations that outlive their widget no longer error |

## 7.0 - the redesign

| Area | What changed |
|---|---|
| Look | A new design system: graphite surfaces in four steps, Steady green only for what is active (the Export button, the playhead, the selection), Inter in sentence case everywhere (no more ALL CAPS, in all 11 languages), one consistent icon set (Lucide, bundled offline), soft radii, a quiet stage behind the picture that takes on the picture's own colours |
| Dot-matrix | Steady's LED letters are now the signature: the logo, page titles, the timecode, value readouts that light green when you change them, Home's headings |
| Top bar | Simple / Pro / Max switch, Undo / Redo, a search box (Ctrl+K), Open, a More menu (tour, batch, shortcuts, updates, settings) and one Export button that fills with progress while it works |
| Editor | Media bin (Ctrl+B): every file as a picture, drag onto the timeline; Pro mode adds track headers with a sound mute; a calmer timeline; icon toolbar (Clip, Take, Title, Captions, Split, Pacing); sliders you can type into (right-click or just type), double-click resets |
| Export | An export sheet: YouTube, Reels / TikTok / Shorts (9:16, follows the subject), Instagram feed (1:1), WhatsApp (small file), Master (best quality), or every format at once - with the file size before you start |
| First run | Pick Simple, Pro or Max from real screenshots of each workspace |
| Settings | Sections (General, Performance, Preview and sound, Export, Updates and help), every option explained under it |
| Help | The (i) buttons are off by default; their explanations moved into the tooltips |
| AI | **AI voice clean-up** (GTCRN, 0.5 MB, ships with Steady, faster than real time); **auto captions** from speech (local Whisper; the multilingual model downloads once on first use); **smooth slow motion** (optical-flow in-between frames instead of cross-fades); **Cut out** for photos (IS-Net, a one-time 178 MB download, saves a transparent PNG) |

## New in 6.2

| Area | What changed |
|---|---|
| Titles | **A title designer.** 16 one-click styles drawn with the real title engine (Clean, Cinematic, Headline, Lower third, Subtitle, Editorial, Tag, Outline, Gradient, Neon, Signature, Poster, Gold 3D, Retro 3D, Kufi, Breaking); **save your own styles** and use them in any project; **Use on all titles**; a new title takes the look of the last one. Four tabs: **Text** (typeface, weight from Light to Black, size, italic, case, alignment, letter spacing, line height), **Colour** (fill, two-colour gradient, opacity, outline, soft shadow with distance / angle / colour, glow, box / bar / underline background), **Layout** (position, rotation, 3D, pin to a moving object) and **Motion**. Titles can have several lines |
| On the video | Click a title to select it; **drag to move** (snaps to the centre and thirds, Shift locks an axis), **drag a corner to resize**, **turn it with the round handle** (snaps to 0 / 90 / 180, Shift for 15° steps), arrow keys nudge, double-click to edit the words |
| Languages | Arabic, Urdu and Hindi titles are shaped correctly in every style and animation (no letter splitting or spacing), with a font that has the letters; every new string is in all 11 languages; long German, Russian or Portuguese words no longer push panels or toolbars off the screen (buttons give up padding first, then shorten with "…", the full words in the tooltip); "Light" and "Black" no longer mix up brightness, colour and font weight |
| Interface | Inter throughout the interface with tabular figures; calmer type sizes and spacing; help (i) buttons can be hidden (Settings -> Help buttons) and step aside by themselves on small screens; Ctrl+K finds every title style ("Title style: Neon") |

## New in 6.1

| Area | What changed |
|---|---|
| Stabilize | **Live analysis view**: while Steady analyses, the preview shows the frame with every tracked point (green = kept, amber = ignored because it moves on its own), the camera as filmed vs the steady frame, and the camera path drawn as it is found (Settings -> Show live analysis) |
| Looks & effects | **39 looks** and **28 effects** in one click each. The light effects run on a new engine (`light.py`) that works in linear light like a lens: real lights are found and given stars or streaks, bright surfaces are left alone, and highlights roll off instead of clipping. Including the hour-of-nodes ones: **star filter** (every light shines), streaks, lens flare, light rays, Orton glow, HDR, glamour glow, edge glow, day-to-night. Hover any thumbnail to preview it on your own frame |
| Titles | **92 font families** in a picker that previews each font as you hover it; **real 3D text** (depth, angle, gold / chrome / neon / candy / glass / block) that renders sharp at export size; **28 title animations**; **Pin**: click a moving object and the title follows it (position, rotation and scale) |
| Speed | 0.25x-4x per clip and **8 speed ramps** (speed up, slow down, bullet time, hero moment, montage, flash in, freeze frame). Slow motion blends frames instead of repeating them; the sound is retimed with it |
| Audio studio | A full editor (Home -> **Open audio**, or **Edit in Audio studio** on any clip): LED waveform / spectrogram, select-and-apply, undo, loop, zoom, a stereo meter, beat finder and loudness meter. **37 one-click tools**: clean voice, remove noise (adapts to the recording), remove hum (finds 50 or 60 Hz and every harmonic that stands out), clicks, clipping, de-ess, silence removal, YouTube / Instagram / podcast / broadcast loudness, voice effects, rooms and echoes, fades, cuts, speed and pitch. "Use in video" puts the result back on the clip |
| Updates | Steady checks GitHub Releases once a day (Settings -> Updates). App updates download (checked with SHA-256), install beside the current version and start on the next launch; if an update fails to start twice, Steady goes back to the previous version by itself. Updates that need new components run the new Setup silently and reopen Steady |
| First run | A setup wizard: language, welcome, look (theme, Simple / Pro, interface size), what is installed on this computer, sound and updates |
| Languages | **11 languages**, every string translated (German, Italian, Portuguese, Turkish, Russian, Hindi and Urdu are new); Arabic and Urdu mirror the whole interface; each script gets a font that has its letters |
| Interface | Section titles in Steady's dot-matrix type; Home fills the window (no empty band at the bottom); a livelier drop panel; the taskbar launcher opens on a single click |

## New in v6

| Area | What changed |
|---|---|
| Looks | **28 looks in 6 families** (Film, Cinema, Moody, Bright, Black & white, Retro), shown as live thumbnails of *your* frame or photo. Hover to zoom, one STRENGTH slider. A look sets the grade **and** its film effects together, for video and photos |
| Effects | **15 effects**: film grain + grain size, halation, bloom, mist, light leak, fringe, dust, letterbox, VHS, glitch, duotone, and for video flicker, gate weave and shake. Stack them; they render in preview and export |
| Grain | Rebuilt from scratch: fine, photographic grain (pre-computed noise tiles, two particle sizes, strongest in the midtones, almost none in blacks and whites, a hint of colour, new grain every frame). It no longer smears detail or blocks up the image |
| Colour | Film curve, greens, and split-toning with free shadow / highlight hues |
| Photo | **Portrait mode**: click the subject, Steady finds it (Segment Anything) and gives the background a lens-like blur. LOOKS is the first of nine tabs |
| Motion | **54 transitions** (was 20), **19 clip moves** (crash zoom, whip in, beat pulse, rotate in, dolly out...), **21 title animations** (neon flicker, mask rise, flip per letter, scatter...) |
| Search | **Ctrl+K** (or SEARCH in the header): type to find any tool, look, effect, transition or command and run it |
| Tour | The tutorial and intro videos are gone. The **guided tour** lives in the app: 41 steps that spotlight each control, say what it does and demonstrate it (looks, effects, search and portrait mode included) |
| Interface | **Interface size** in Settings and the first-run wizard (Compact 75 % / Default 85 % / 100 % / Large 115 %); the default is now more zoomed out. Tighter button padding so labels never clip |
| Install | Windows Setup is fully offline |
| Inspector (6.0.1) | **One page at a time**: the rail picks a section and the right panel shows only that page, with a big title and a one-line description (no more long list of numbered accordions). In the photo editor the rail opens LOOKS and EFFECTS directly |
| Home (6.0.1) | Rebuilt as a workbench: on the left an **LED panel** that writes "drop a video or photo" in its own dots (dots near the pointer light up, and the whole panel lights when you drag a file over Steady), with Open a video / Open a photo under it; on the right your recent files (a frame from each, where it lives, how long ago) and the tour, folder stabilizing and shortcuts. No idle animation, so Home costs nothing while it sits open. Fully mirrored in Arabic |
| Speed (6.0.1) | Colour grading runs through a cached **3D LUT** (about 5x faster, within a few levels of the exact maths); grain is 2-3x faster and uses far less memory; look thumbnails render in the background (opening Looks no longer freezes the window); **playback lowers its preview resolution by itself** when a heavy look can't keep up, and goes back to full size when paused; AI models no longer load twice or keep their working memory |
| Fixes (6.0.1) | An edit made while Steady was busy is now applied when the job ends (it used to be dropped); a preview error is shown on screen instead of only in the log; Setup's load check and its CLOSE button work |

## Everything else (from v4, all still here)
| Area | Feature |
|---|---|
| Editing | Split (S), ripple-delete, undo/redo (Ctrl+Z/Y), spatial timeline with stacked takes, one-cursor ripple/roll/gap-close, text titles, audio rack, 54 transitions, 19 clip moves, save/open `.steady.yaml` projects |
| Edit by text | **Transcript** panel (local Whisper). Select words, press Delete: the video under them is ripple-deleted. **Purge fillers** removes ums, ahs and dead air. **Find dead air** works without any speech model |
| Pacing | **Retention heatmap** on the timeline: red = slow/static (cut frequency + subject motion + audio dynamics), with "SLOW" flags |
| Multiverse | **Branch graph**: fork the edit, compare two branches **split-screen**, merge a time range or everything |
| Project-as-Code | **MANIFEST**: whole project as YAML + plain language, **AI instruction guide** prepended on generate/copy, paste an edited version back: strict, atomic parser with precise errors rebuilds the timeline |
| Stabilization | **Gyro** (GoPro GPMF, Gyroflow .gcsv, CSV) with automatic axis/time/focal calibration; **auto-tune**; video-based stabilization; subject lock (box/ellipse/lasso/brush); wobble fix; horizon lock |
| Edges | Crop / Keep / Fill (temporal, flow-aligned) + optional **neural fill** (LaMa via ONNX, DirectML GPU) |
| Look & formats | Clone Vibe (light + palette transfer, skin-protected), live 9:16 / 1:1 / 16:9 framing, one-pass multi-format export |
| Output | AI upscale 1.5x/2x (Real-ESRGAN), hardware encoders, batch, ETA, error log |
| UI | **Home screen** with recent files + big actions, flat black / signal-green identity with dot-matrix type, status light, (i) help on every control. Liquid-glass + spring toggles (glass OFF by default) |
| Performance | **AUTO / QUALITY / BALANCED / ECO** profiles; ECO = small preview, 24 fps preview cap, 540p analysis, 2 threads, no animations - for weak laptops |
| Distribution | **build-exe.bat** -> portable `Steady.exe` (PyInstaller, icon, assets bundled) + GitHub Action that builds it in the cloud |

## Promo
`tools/film/launch61.py` makes the narrated 6.1 launch film (16:9 for YouTube / LinkedIn, 9:16 for Reels / TikTok /
Shorts, each with a female and a male narrator) and `tools/film/campaign62.py` the 8-day teaser set. They are built
from the creator's own clips and photos (`tools/film/footage62.py`, media in `STEADY_MEDIA`), run through Steady's
real stabilizer, live analysis, looks, light effects, 3D titles and pin. The voices are Kokoro-82M (Apache-2.0), run
locally.

## Shortcuts
Press **?** or **F1** in the app to see every shortcut.
- **Video:** Space play · Left/Right frame (Shift = 10) · **S** split · Alt+Up/Down or `[` `]` swap takes · Delete removes the selection
- **Photo:** **O** select object · **X** remove object · **H** heal · **B** brush · **M** show mask · **W** white balance · **C** crop · **1-9** develop tabs
- **Everywhere:** **Ctrl+K** search · **Ctrl+Z / Ctrl+Y** undo/redo · Ctrl+E export · Ctrl+S / Ctrl+O save/open · Ctrl+, settings · Esc puts the tool away

## Tests (all in this folder)
`tests_audio` (audio studio, every one-click tool) · `tests_motion` (speed ramps, frame blending, live analysis, pin) · `tests_update` (updater against a mock GitHub: download, checksum, install, rollback) · `tests_fx` (looks, effects, grain, motion, portrait, search) · `tests_live` (the real window: looks, sliders and effects reach the preview, pages, no freezes) · `tests_photo` · `tests_photo2` (every Develop tool) · `tests_photo_ui` (the real window, every tab and tool) · `tests_optin` · `tests_grade` · `tests_titles` · `tests_upscale` · `tests_synthetic` (stabilize/tracking/fill) · `tests_gyro` · `tests_studio` (manifest, multiverse, ghost-cut, pacing) · `tests_look` · `tests_framing` ·
`tests_project` · `tests_neural` · `tests_export` · `tests_project_export` · `tests_pipeline` · `tools/smoke_studio.py` (real app, headless) · `tools/selftest.py` (your PC)

## Honest scope
Verified in a Linux sandbox, headless: every test suite, the tour, screenshots of every new screen in English, Arabic,
Urdu, Hindi, German and Russian, and Segment Anything and LaMa running on the CPU. Setup.exe and both Mac apps were
built here.

**Not verified:**
- **Setup.exe on real Windows.** Wine can unpack it but cannot run Qt 6.12 or NumPy 2.5 (missing Windows system
  DLL functions), so the final "does Steady start" check could not run here. The **Windows install test**
  workflow (`.github/workflows/setup-test.yml`) builds Setup, installs it silently on a real Windows runner and runs
  the self-test: run it once before you share the file.
- DirectML / Core ML on a real GPU, real Whisper transcription, real GoPro, phone or drone footage.
- Timing: in the 2-core sandbox, Segment Anything takes about 14 s per photo and LaMa about 16 s per removal.
- **Android** is not part of this release.
- **Sound playback** (the audio studio's play button, sound in the preview): the sandbox has no sound device. Editing,
  analysis and export were tested; playback uses PortAudio, which ships inside the Windows and Mac builds.
- **Updates against the real GitHub**: GitHub is blocked here, so the updater was tested against a local copy of the
  GitHub Releases API. Set the repository in Settings -> Updates (it says `steady-app/steady` until you do) and
  publish releases with `python tools/make_release.py`. The silent Setup update and relaunch were not run on Windows.

**To fit the 400 MB download limit**, the installers store LaMa's weights as 16-bit numbers (compute is still
32-bit; measured difference from the original: under 1/255 per pixel, same speed) and the Mac apps keep only their
own CPU's half of each universal binary. Nothing was removed from the app.

**Placeholders still in use:**
- The tour's sample files (`assets/samples`, Big Buck Bunny, Blender Foundation, CC-BY 3.0).

**Licences:**
- Fonts (SIL OFL): Space Mono, Archivo Black, Anton, Inter, IBM Plex Sans Arabic and others.
- AI models, all run locally: Real-ESRGAN, LaMa, Segment Anything (Apache-2.0, rembg ONNX export) and Whisper.

The score was synthesised for this project.
