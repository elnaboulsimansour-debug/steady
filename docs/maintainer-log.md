# Maintainer log

One line per report or decision. No contact details or personal data from reports.

## Reports
- 2026-12-04 · 1.0.0-beta.2 · owner: heal brush does nothing, lags, circle huge · fixed in beta.3 (ring followed the arming size, not the slider; every stroke re-healed all strokes, ~5 s each on 12 MP)
- 2026-12-04 · 1.0.0-beta.2 · crash: Audio studio, any key after opening a sound (`e.StandardKey`) · fixed in beta.3; Ctrl+Z there also undid the video project, fixed too
- 2026-12-04 · 1.0.0-beta.2 · from the same log: captions/transcript fail with `metadata_errors` (PyAV vs faster-whisper) · fixed in beta.3 (Whisper gets samples from Steady's ffmpeg)

## Owner decisions
- 2026-12-04 · beta.3 is app-only (no Setup); Beta 1.0 (1) users are not a priority
- 2026-12-06 · AI after the basics on the rail and Home; Simple shows fewer AI cards; AI stays in both modes
- 2026-12-06 · Download page on GitHub Pages; download counts from GitHub's per-file numbers only, never tracking in the app
- 2026-12-06 · macOS dropped
- 2026-12-06 · built-in AI assistant: later version, bring-your-own-key, off by default, show before sending; plan first
- 2026-12-06 · audio studio overhaul: plan first
- 2026-12-06 · security audit before every release
- 2026-12-06 · Steady for phones: an offline web app (not a store app), covering photo, video and sound; lives in site/app, source in tools/phone
- 2026-12-07 · Owner: delete the phone app completely; not wanted for now
- 2026-12-07 · Owner: Simple and Pro must differ more; new Max workspace for businesses and paid work (free for a limited time, maybe a one-time purchase later); delete the phone app; withdraw Beta 1.0 (1-3) and release as Beta 1.0 again
- 2026-12-07 · Max built: brand kit, platform exports with loudness, client review copies + shot list, templates, Max batch, hours; EPOCH = 2 so old beta.3 update copies and old releases are ignored
- 2026-12-07 · Owner: build all of the UX list into Beta 1.0 and write a Codex prompt to publish. Done: animated captions, 16 templates, own music + SFX, beat cuts, custom move, history, 3-step first run, plain names, advanced tools toggle, Mac scripts removed, signing hook, Max licence keys (off), site section + screenshots
- 2026-12-07 · Found and fixed: projects with a one-click look failed to reopen (manifest only knew grade presets) and lost the look's effects
- 2026-12-08 · Owner: Simple and Pro still too alike; more Max options; Back and Save and quit; more features; this build is "Beta 1.0" again (replaces the one published 2026-12-07); a link that always downloads the Setup
- 2026-12-08 · Owner picks: Simple = guided steps; Max = several brand kits, export queue, subtitle files, handover pack (+ notes, thumbnails); everyone = remove silences, voice-over, green screen, picture in picture; normal (Latest) release so /releases/latest/download/Steady-Setup.exe works
- 2026-12-08 · Green screen done without a new model download (classic keyer: chroma matte + guided filter + spill + light wrap). An AI matting model would be a new download: owner to decide later
- 2026-12-08 · Same version 1.0.0-beta.1 kept on purpose: anyone who installed the 2026-12-07 build is not offered this one automatically; the download link gives it to new people
- 2026-12-08 · Audit fix before release: the handover pack copies only media from media fields, never any path written in a project file
- 2026-12-12 · Owner: Mac version back, working like Windows. build_mac.sh restored and updated (same packages as Windows, .dmg, ad hoc signing, microphone permission, minimum macOS from the wheels: 14.0); release workflow builds both Mac apps on macos-14, self-tests them and publishes Steady-Mac-Apple-Silicon.dmg / Steady-Mac-Intel.dmg with permanent links; updater finds the Mac .dmg through steady-update.json; site has Mac buttons. Not notarized; not yet run by a person on a real Mac
- 2026-12-12 · Owner: Mac big updates must work like Windows. updater.prepare_mac copies Steady.app out of the checked .dmg next to the old one; swap_mac starts a helper that waits for Steady to close, swaps (puts the old one back if the move fails), opens the new one. Falls back to opening the .dmg when the app can't be replaced. tests_mac_update (required) + a real swap on the macOS runner. tests_v2 now checks the Mac build is there (it checked the opposite when Mac was dropped)
- 2026-12-12 · Intel Mac self-test failed: OpenCV 5.0.0.93's Intel-Mac wheel has no FFmpeg, so videos don't open. build_mac.sh pins opencv-contrib-python==4.12.0.88 for Intel (newest Intel wheel with FFmpeg; all 14 required tests and the self-test pass with it) and refuses to build when OpenCV has no FFmpeg
