# Visual gate

Holds BabyLink's Liquid Glass demo page (scene `glass_lab`) against the demos on
https://liquidglass.onemorethink.dev/docs, demo by demo, at rest and in motion.

1. `docs_capture.mjs` (Ubuntu job, headless Chrome) opens each docs page on an iPhone 16 Pro sized
   phone, freezes the page clock and records the hero stage frame by frame (1/60 s a frame) while it
   taps, drags and waits as `demos.mjs` says. It keeps the stage's size and where each touch fell.
   It loads its browser driver, frozen clock and PNG coder from a checkout of
   bilalgursen/liquid-glass (perf/, MIT).
2. `app_capture.py` (simulator job) opens `babylink://app/scene/glass_lab?demo=<slug>&w=&h=`, which
   shows that one demo on a stage of the same size in the middle of the screen, screenshots it,
   then records the screen while it makes the same touches at the same places, with the app's
   glass springs and the waits 4x slower so the simulator drops no frames.
3. `compare.mjs` finds the stage in the app's picture, then scores
   - at rest: SSIM on lightness (1 = the same picture) and the mean colour difference (0-255);
   - in motion: the moving frames of both, matched in order (dynamic time warping on SSIM), scored
     by the mean SSIM along the match, plus how long each motion takes; the docs frame furthest
     from rest (peak) and the one furthest from both ends of the motion (mid, the middle of a
     morph) must each have an app frame like it. A demo touched more than once (a popover opened,
     then closed) is split where each side stands still longest and scored motion by motion, so
     the close is compared too.
   Each demo is a match, close or off (limits in `LIMITS`); the run fails when any is off.
   It writes `report.md`, `report.json`, `<slug>_rest.png` (docs | app | difference) and
   `<slug>_motion.png` (docs moments over the app frames matched to them).

`screenshot-target.json`'s `gate` names the demos (`all`, or slugs separated by commas).
The release of each run carries the report as `gate_*`.
