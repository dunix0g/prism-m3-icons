# Prism M3 Icons (`AD-2 · Blade Interlock`)

A cross-platform Material 3 dynamic icon system built from a single static-boolean vector compiler, targeting:

1. **Android (`local.y700.prismicons`)**: Zero-AndroidX ADW/Nova/ZUX-ZTool dynamic Monet icon pack (`<adaptive-icon>` with transparent background and 4-layer Material You vector foregrounds, dynamic `calendar_1`..`calendar_31` dates, and Day/Night morphing icons).
2. **Linux / Hyprland (`dist/linux-xdg/Prism-M3-AD2`)**: Freedesktop XDG `scalable/apps/*.svg` icon theme parameterized with CSS custom properties and paired with `matugen` templates (`matugen/prism-icons.toml`, `matugen/prism-colors.css.tmpl`).

## Design Specification (`AD-2`)

- **Unboxed Dual-Part Geometry**: Zero outer tile or squircle mask; icons stand directly on the wallpaper with clean silhouettes.
- **Static Pre-Compiled Knockout Seams**: Every interlocking seam (`3.2px` blade cutout, `2.5px` signal socket on Android; `2.8px` on Linux) is baked via `pyclipper` + `skia-pathops` boolean subtraction, avoiding runtime SVG mask or blend-mode overhead.
- **4 Dynamic Monet Layers**:
  1. `duo_cut`: Smoked Monet Quartz secondary body (`@color/prism_quartz_fill` @ 38% + specular rim `@color/prism_quartz_rim` @ 52%).
  2. `base_cut`: High-contrast solid primary blade (`@color/prism_blade`).
  3. `spark_halo`: Soft outer glow around the signal core (`@color/prism_core` @ 24%).
  4. `spark_core`: Single `<10%` pinpoint signal accent (`@color/prism_core`, mapped to `system_accent3_300` in Night / `system_accent3_500` in Day).

## Build Locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-build.txt
.venv/bin/python tools/compile_icons.py --target all
.venv/bin/python -I -B -m unittest discover -s tools/tests -v
python3 tools/check_public_safety.py
```

## License & Attributions

- Original compiler, tooling, Tier-1 geometry, and Android app: [MIT License](LICENSE).
- Upstream SVG glyphs (`upstream/simple_icons`, `upstream/lawnicons`): see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
