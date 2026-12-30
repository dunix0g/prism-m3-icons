#!/usr/bin/env python3
"""Static boolean AD-2 icon compiler for Android (ZUX-ZTool / Monet) and Linux (Matugen / XDG)."""

from __future__ import annotations

import argparse
import io
import json
import math
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterable

import pathops
import pyclipper
from svgelements import SVG, Arc, Close, CubicBezier, Line, Move, Path as SvgPath, QuadraticBezier

ROOT = Path(__file__).resolve().parent.parent
TIER1_PATH = ROOT / "registry" / "icons_tier1.json"
MANIFEST_PATH = ROOT / "registry" / "apps_manifest.json"
UPSTREAM_SI = ROOT / "upstream" / "simple_icons"
UPSTREAM_LAWN = ROOT / "upstream" / "lawnicons"
ANDROID_RES = ROOT / "android" / "app" / "src" / "main" / "res"
ANDROID_ASSETS = ROOT / "android" / "app" / "src" / "main" / "assets"
DIST_LINUX = ROOT / "dist" / "linux-xdg" / "Prism-M3-AD2"
DIST_PREVIEW = ROOT / "dist" / "preview"

CLIP_SCALE = 100.0
CANVAS = 108.0
TARGET_SIZE = 76.0
SEAM_BASE_PX = 3.2
SEAM_SPARK_PX = 2.5
HALO_PAD_PX = 2.2
LINUX_SEAM_PX = 2.8

# Clean geometric 0..9 digits in 0..42 x 0..56 local space for dynamic calendar_1..31
DIGITS: dict[str, str] = {
    "0": '<rect x="5" y="4" width="30" height="48" rx="15" fill="none" stroke="currentColor" stroke-width="13"/>',
    "1": '<path d="M12 14 L23 4 V52" fill="none" stroke="currentColor" stroke-width="13"/>',
    "2": '<path d="M7 16 C7 7 14 4 21 4 C29 4 35 9 35 16 C35 23 29 28 19 36 L6 52 H36" fill="none" stroke="currentColor" stroke-width="13"/>',
    "3": '<path d="M8 6 H34 L20 24 C30 24 36 30 36 39 C36 47 29 53 19 53 C12 53 8 50 5 46" fill="none" stroke="currentColor" stroke-width="13"/>',
    "4": '<path d="M31 52 V4 L5 36 H37" fill="none" stroke="currentColor" stroke-width="13"/>',
    "5": '<path d="M34 5 H10 L8 25 C12 22 17 21 22 21 C31 21 36 27 36 37 C36 47 29 53 19 53 C12 53 8 50 5 46" fill="none" stroke="currentColor" stroke-width="13"/>',
    "6": '<path d="M31 6 C18 8 6 20 6 35 C6 46 13 53 22 53 C31 53 36 46 36 37 C36 28 30 22 21 22 C13 22 8 27 6 34" fill="none" stroke="currentColor" stroke-width="13"/>',
    "7": '<path d="M6 6 H36 L16 52" fill="none" stroke="currentColor" stroke-width="13"/>',
    "8": '<circle cx="20" cy="16" r="12" fill="none" stroke="currentColor" stroke-width="12"/><circle cx="20" cy="40" r="13" fill="none" stroke="currentColor" stroke-width="12"/>',
    "9": '<path d="M10 51 C23 49 35 37 35 22 C35 11 28 4 19 4 C10 4 5 11 5 20 C5 29 11 35 20 35 C28 35 33 30 35 23" fill="none" stroke="currentColor" stroke-width="13"/>',
}


def _to_clip(pts: list[tuple[float, float]]) -> list[list[int]]:
    out: list[list[int]] = []
    for x, y in pts:
        ix, iy = int(round(x * CLIP_SCALE)), int(round(y * CLIP_SCALE))
        if not out or out[-1][0] != ix or out[-1][1] != iy:
            out.append([ix, iy])
    return out


def _rdp(pts: list[tuple[float, float]], eps: float) -> list[tuple[float, float]]:
    if len(pts) <= 3:
        return pts
    first, last = pts[0], pts[-1]
    dx, dy = last[0] - first[0], last[1] - first[1]
    denom = math.hypot(dx, dy)
    max_d = -1.0
    idx = 0
    for i in range(1, len(pts) - 1):
        px, py = pts[i]
        if denom < 1e-9:
            d = math.hypot(px - first[0], py - first[1])
        else:
            d = abs(dy * px - dx * py + last[0] * first[1] - last[1] * first[0]) / denom
        if d > max_d:
            max_d = d
            idx = i
    if max_d > eps:
        left = _rdp(pts[: idx + 1], eps)
        right = _rdp(pts[idx:], eps)
        return left[:-1] + right
    return [first, last]


def _simplify_ring(ring: list[list[int]], tol_px: float = 0.14) -> list[tuple[float, float]]:
    pts = [(p[0] / CLIP_SCALE, p[1] / CLIP_SCALE) for p in ring]
    if len(pts) < 3:
        return []
    # Split closed ring at farthest point from pts[0] so RDP preserves closed contour cleanly
    p0 = pts[0]
    far_idx = max(range(1, len(pts)), key=lambda i: (pts[i][0] - p0[0]) ** 2 + (pts[i][1] - p0[1]) ** 2)
    h1 = _rdp(pts[: far_idx + 1], tol_px)
    h2 = _rdp(pts[far_idx:] + [p0], tol_px)
    merged = h1[:-1] + h2[:-1]
    return merged if len(merged) >= 3 else pts


def _clip_union(polys: list[list[list[int]]], fill_rule: int = pyclipper.PFT_NONZERO) -> list[list[list[int]]]:
    clean = [p for p in polys if len(p) >= 3]
    if not clean:
        return []
    pc = pyclipper.Pyclipper()
    pc.AddPaths(clean, pyclipper.PT_SUBJECT, True)
    return pc.Execute(pyclipper.CT_UNION, fill_rule, fill_rule)


def _clip_diff(subj: list[list[list[int]]], clip: list[list[list[int]]]) -> list[list[list[int]]]:
    s_clean = [p for p in subj if len(p) >= 3]
    c_clean = [p for p in clip if len(p) >= 3]
    if not s_clean:
        return []
    if not c_clean:
        return s_clean
    pc = pyclipper.Pyclipper()
    pc.AddPaths(s_clean, pyclipper.PT_SUBJECT, True)
    pc.AddPaths(c_clean, pyclipper.PT_CLIP, True)
    return pc.Execute(pyclipper.CT_DIFFERENCE, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)


def _clip_dilate(polys: list[list[list[int]]], radius_px: float) -> list[list[list[int]]]:
    clean = [p for p in polys if len(p) >= 3]
    if not clean or radius_px <= 0:
        return clean
    pco = pyclipper.PyclipperOffset(miter_limit=2.0, arc_tolerance=0.18 * CLIP_SCALE)
    pco.AddPaths(clean, pyclipper.JT_ROUND, pyclipper.ET_CLOSEDPOLYGON)
    return pco.Execute(radius_px * CLIP_SCALE)


def _sample_subpaths(svg_path: SvgPath, chord_px: float = 0.55) -> list[tuple[list[tuple[float, float]], bool]]:
    """Sample an svgelements Path into (points, is_closed) polylines in 0..108 space."""
    results: list[tuple[list[tuple[float, float]], bool]] = []
    cur: list[tuple[float, float]] = []
    closed = False

    def flush():
        nonlocal cur, closed
        if len(cur) >= 2:
            if not closed and math.hypot(cur[0][0] - cur[-1][0], cur[0][1] - cur[-1][1]) < 0.08:
                closed = True
            results.append((cur, closed))
        cur = []
        closed = False

    for seg in svg_path:
        if isinstance(seg, Move):
            flush()
            cur = [(float(seg.end.x), float(seg.end.y))]
        elif isinstance(seg, Line):
            if not cur:
                cur = [(float(seg.start.x), float(seg.start.y))]
            cur.append((float(seg.end.x), float(seg.end.y)))
        elif isinstance(seg, (CubicBezier, QuadraticBezier, Arc)):
            if not cur:
                cur = [(float(seg.start.x), float(seg.start.y))]
            try:
                seg_len = float(seg.length(error=1e-2))
            except Exception:
                seg_len = 8.0
            steps = max(6, min(64, int(math.ceil(seg_len / chord_px))))
            for i in range(1, steps + 1):
                pt = seg.point(i / steps)
                cur.append((float(pt.x), float(pt.y)))
        elif isinstance(seg, Close):
            if cur and math.hypot(cur[0][0] - cur[-1][0], cur[0][1] - cur[-1][1]) > 0.05:
                cur.append(cur[0])
            closed = True
            flush()
    flush()
    return results


def _svg_fragment_to_polys(
    fragment: str,
    bbox: list[float],
    target_size: float = TARGET_SIZE,
    force_stroke_min: float = 0.0,
) -> list[list[list[int]]]:
    """Parse an SVG fragment, normalize bbox into target_size centered at (54,54), return Clipper polygons."""
    if not fragment or not fragment.strip():
        return []
    bx, by, bw, bh = bbox
    scale = target_size / max(bw, bh, 1e-6)
    tx = CANVAS / 2.0 - (bx + bw / 2.0) * scale
    ty = CANVAS / 2.0 - (by + bh / 2.0) * scale

    wrapped = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="108" height="108" viewBox="0 0 108 108">'
        f'<g transform="translate({tx:.4f},{ty:.4f}) scale({scale:.6f})">{fragment}</g></svg>'
    )
    svg = SVG.parse(io.StringIO(wrapped))

    filled_nonzero: list[list[list[int]]] = []
    filled_evenodd: list[list[list[int]]] = []
    stroked_polys: list[list[list[int]]] = []

    for el in svg.elements():
        tag = getattr(el, "values", {}).get("tag")
        if tag in (None, "svg", "g", "defs", "title", "desc", "metadata"):
            continue
        try:
            sp = SvgPath(el)
            sp.reify()
        except Exception:
            continue
        if len(sp) == 0:
            continue

        vals = getattr(el, "values", {})
        fill_raw = str(vals.get("fill", "")).strip().lower()
        stroke_raw = str(vals.get("stroke", "")).strip().lower()
        fill_rule = str(vals.get("fill-rule", "")).strip().lower()

        has_fill = (fill_raw not in ("none", "transparent")) and (
            el.fill is not None and el.fill.value is not None
        )
        has_stroke = (stroke_raw not in ("", "none", "transparent")) and (
            el.stroke is not None and el.stroke.value is not None
        )
        if not has_fill and not has_stroke:
            has_fill = True

        subpaths = _sample_subpaths(sp, chord_px=0.55)

        if has_fill:
            bucket = filled_evenodd if fill_rule == "evenodd" else filled_nonzero
            for pts, _ in subpaths:
                cpts = _to_clip(pts)
                if len(cpts) >= 3:
                    bucket.append(cpts)

        if has_stroke:
            raw_sw = vals.get("stroke-width")
            try:
                sw_local = float(str(raw_sw).replace("px", "")) if raw_sw else 12.0
            except ValueError:
                sw_local = 12.0
            sw_108 = max(sw_local * scale, force_stroke_min)
            half_w = (sw_108 / 2.0) * CLIP_SCALE
            for pts, is_closed in subpaths:
                cpts = _to_clip(pts)
                if len(cpts) < 2:
                    continue
                pco = pyclipper.PyclipperOffset(miter_limit=2.0, arc_tolerance=0.16 * CLIP_SCALE)
                end_type = pyclipper.ET_CLOSEDLINE if (is_closed and len(cpts) >= 3) else pyclipper.ET_OPENROUND
                pco.AddPath(cpts, pyclipper.JT_ROUND, end_type)
                stroked_polys.extend(pco.Execute(half_w))

    combined: list[list[list[int]]] = []
    if filled_nonzero:
        combined.extend(_clip_union(filled_nonzero, pyclipper.PFT_NONZERO))
    if filled_evenodd:
        combined.extend(_clip_union(filled_evenodd, pyclipper.PFT_EVENODD))
    if stroked_polys:
        combined.extend(_clip_union(stroked_polys, pyclipper.PFT_NONZERO))
    return _clip_union(combined, pyclipper.PFT_NONZERO)


def _polys_to_pathdata(polys: list[list[list[int]]], max_chars: int = 12000) -> str:
    """Convert Clipper polygons to clean Skia-validated SVG/Android pathData."""
    if not polys:
        return ""
    tol = 0.14
    while True:
        # Validate winding with skia-pathops Path -> simplify
        sk_path = pathops.Path()
        for ring in polys:
            pts = _simplify_ring(ring, tol_px=tol)
            if len(pts) < 3:
                continue
            sk_path.moveTo(pts[0][0], pts[0][1])
            for x, y in pts[1:]:
                sk_path.lineTo(x, y)
            sk_path.close()
        sk_path = pathops.simplify(sk_path, fix_winding=True)
        chunks: list[str] = []
        for verb, pts in sk_path:
            if verb == pathops.PathVerb.MOVE:
                chunks.append(f"M{pts[0][0]:.2f},{pts[0][1]:.2f}")
            elif verb == pathops.PathVerb.LINE:
                chunks.append(f"L{pts[0][0]:.2f},{pts[0][1]:.2f}")
            elif verb == pathops.PathVerb.QUAD:
                chunks.append(f"Q{pts[0][0]:.2f},{pts[0][1]:.2f} {pts[1][0]:.2f},{pts[1][1]:.2f}")
            elif verb == pathops.PathVerb.CUBIC:
                chunks.append(
                    f"C{pts[0][0]:.2f},{pts[0][1]:.2f} {pts[1][0]:.2f},{pts[1][1]:.2f} {pts[2][0]:.2f},{pts[2][1]:.2f}"
                )
            elif verb == pathops.PathVerb.CLOSE:
                chunks.append("Z")
        data = "".join(chunks)
        if len(data) <= max_chars or tol >= 0.9:
            return data
        tol += 0.12


def _extract_upstream_fragment(svg_path: Path, source: str) -> tuple[str, list[float]]:
    """Load an upstream Simple Icons or Lawnicons SVG into normalized (fragment, bbox)."""
    raw = svg_path.read_text(encoding="utf-8")
    root = ET.fromstring(raw)

    def strip_ns(tag: str) -> str:
        return tag.split("}", 1)[-1] if "}" in tag else tag

    if source == "simple_icons":
        paths = []
        for el in root.iter():
            if strip_ns(el.tag) == "path" and "d" in el.attrib:
                paths.append(f'<path d="{el.attrib["d"]}" fill="currentColor"/>')
        return "".join(paths), [0.0, 0.0, 24.0, 24.0]

    # Lawnicons (192x192 stroked/filled SVGs)
    inherited = {
        "fill": root.attrib.get("fill", "none"),
        "stroke": root.attrib.get("stroke", ""),
        "stroke-width": root.attrib.get("stroke-width", "12"),
    }
    blacks = {"#000", "#000000", "black", "rgb(0,0,0)"}

    def norm_c(val: str) -> str:
        return "currentColor" if val.strip().lower() in blacks else val

    def walk(el: ET.Element, inh: dict[str, str]) -> str:
        tag = strip_ns(el.tag)
        if tag in ("defs", "title", "desc", "metadata"):
            return ""
        cur = dict(inh)
        for k in ("fill", "stroke", "stroke-width"):
            if k in el.attrib:
                cur[k] = norm_c(el.attrib[k]) if k in ("fill", "stroke") else el.attrib[k]
        if tag == "g":
            inner = "".join(walk(c, cur) for c in el)
            tr = f' transform="{el.attrib["transform"]}"' if "transform" in el.attrib else ""
            return f"<g{tr}>{inner}</g>" if tr else inner
        if tag not in ("path", "circle", "rect", "line", "polyline", "polygon", "ellipse"):
            return ""
        out = {k: v for k, v in el.attrib.items() if "}" not in k}
        out["fill"] = norm_c(out.get("fill", cur["fill"]))
        if "stroke" in out or cur["stroke"]:
            out["stroke"] = norm_c(out.get("stroke", cur["stroke"]))
        if out.get("stroke") not in (None, "", "none"):
            out.setdefault("stroke-width", cur["stroke-width"])
        if out.get("fill") == "none" and out.get("stroke") in (None, "", "none"):
            out["stroke"] = "currentColor"
            out["stroke-width"] = cur["stroke-width"]
        attr_str = " ".join(f'{k}="{v}"' for k, v in out.items())
        return f"<{tag} {attr_str}/>"

    body = "".join(walk(c, inherited) for c in root)
    vb = root.attrib.get("viewBox", "0 0 192 192").replace(",", " ").split()
    bbox = [float(x) for x in vb[:4]] if len(vb) >= 4 else [0.0, 0.0, 192.0, 192.0]
    # Tight content bbox for Lawnicons (192x192 glyphs sit inside ~22..170)
    if bbox == [0.0, 0.0, 192.0, 192.0]:
        bbox = [22.0, 22.0, 148.0, 148.0]
    return body, bbox


def _compile_ad2_layers(
    duo_polys: list[list[list[int]]],
    base_polys: list[list[list[int]]],
    spark_polys: list[list[list[int]]],
    seam_base: float = SEAM_BASE_PX,
    seam_spark: float = SEAM_SPARK_PX,
) -> dict[str, str]:
    spark_u = _clip_union(spark_polys)
    base_u = _clip_union(base_polys)
    duo_u = _clip_union(duo_polys)

    spark_cut_mask = _clip_dilate(spark_u, seam_spark)
    base_cut_mask = _clip_dilate(base_u, seam_base)

    base_final = _clip_diff(base_u, spark_cut_mask)
    duo_final = _clip_diff(_clip_diff(duo_u, base_cut_mask), spark_cut_mask)
    halo_final = _clip_diff(_clip_dilate(spark_u, HALO_PAD_PX), spark_u)

    return {
        "duo": _polys_to_pathdata(duo_final),
        "base": _polys_to_pathdata(base_final),
        "halo": _polys_to_pathdata(halo_final),
        "spark": _polys_to_pathdata(spark_u),
    }


def _build_calendar_spec(day: int) -> dict[str, object]:
    s = str(day)
    if len(s) == 1:
        digits_svg = f'<g transform="translate(76, 98)">{DIGITS[s]}</g>'
    else:
        digits_svg = (
            f'<g transform="translate(50, 98)">{DIGITS[s[0]]}</g>'
            f'<g transform="translate(98, 98)">{DIGITS[s[1]]}</g>'
        )
    return {
        "bbox": [24, 22, 144, 148],
        "duo": '<rect x="28" y="72" width="136" height="94" rx="28" fill="currentColor"/>',
        "base": (
            '<rect x="24" y="38" width="144" height="30" rx="15" fill="currentColor"/>'
            '<rect x="56" y="22" width="16" height="28" rx="8" fill="currentColor"/>'
            '<rect x="120" y="22" width="16" height="28" rx="8" fill="currentColor"/>'
        ),
        "spark": digits_svg,
        "day_spark": "",
    }


def _android_fg_xml(layers: dict[str, str]) -> str:
    paths: list[str] = []
    if layers["duo"]:
        paths.append(
            f'    <path\n'
            f'        android:fillColor="@color/prism_quartz_fill"\n'
            f'        android:fillAlpha="0.38"\n'
            f'        android:strokeColor="@color/prism_quartz_rim"\n'
            f'        android:strokeWidth="0.95"\n'
            f'        android:strokeAlpha="0.52"\n'
            f'        android:strokeLineJoin="round"\n'
            f'        android:pathData="{layers["duo"]}" />'
        )
    if layers["base"]:
        paths.append(
            f'    <path\n'
            f'        android:fillColor="@color/prism_blade"\n'
            f'        android:pathData="{layers["base"]}" />'
        )
    if layers["halo"]:
        paths.append(
            f'    <path\n'
            f'        android:fillColor="@color/prism_core"\n'
            f'        android:fillAlpha="0.24"\n'
            f'        android:pathData="{layers["halo"]}" />'
        )
    if layers["spark"]:
        paths.append(
            f'    <path\n'
            f'        android:fillColor="@color/prism_core"\n'
            f'        android:pathData="{layers["spark"]}" />'
        )
    body = "\n".join(paths)
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
        '    android:width="108dp"\n'
        '    android:height="108dp"\n'
        '    android:viewportWidth="108"\n'
        '    android:viewportHeight="108">\n'
        f"{body}\n"
        "</vector>\n"
    )


def _android_adaptive_xml(fg_name: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
        '    <background android:drawable="@android:color/transparent" />\n'
        f'    <foreground android:drawable="@drawable/{fg_name}" />\n'
        "</adaptive-icon>\n"
    )


def _linux_svg(layers: dict[str, str]) -> str:
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="108" height="108" viewBox="0 0 108 108">',
        '  <style>.prism-duo{fill:var(--prism-primary,#7FD8C2);fill-opacity:0.32}.prism-base{fill:var(--prism-primary,#7FD8C2)}.prism-core{fill:var(--prism-tertiary,#A8E8D8)}</style>',
    ]
    if layers["duo"]:
        parts.append(f'  <path class="prism-duo" d="{layers["duo"]}"/>')
    if layers["base"]:
        parts.append(f'  <path class="prism-base" d="{layers["base"]}"/>')
    if layers["spark"]:
        parts.append(f'  <path class="prism-core" d="{layers["spark"]}"/>')
    parts.append("</svg>\n")
    return "\n".join(parts)


def compile_all(targets: set[str]) -> dict[str, dict[str, str]]:
    tier1 = json.loads(TIER1_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    compiled_night: dict[str, dict[str, str]] = {}
    compiled_day: dict[str, dict[str, str]] = {}
    compiled_linux: dict[str, dict[str, str]] = {}

    # 1. Compile Tier-1 hand-crafted dual-part AD-2 specs
    for icon_id, spec in sorted(tier1.items()):
        bbox = [float(x) for x in spec["bbox"]]
        duo_p = _svg_fragment_to_polys(spec.get("duo", ""), bbox)
        base_p = _svg_fragment_to_polys(spec.get("base", ""), bbox, force_stroke_min=5.4)
        spark_p = _svg_fragment_to_polys(spec.get("spark", ""), bbox, force_stroke_min=4.8)

        compiled_night[icon_id] = _compile_ad2_layers(duo_p, base_p, spark_p)
        compiled_linux[icon_id] = _compile_ad2_layers(duo_p, base_p, spark_p, seam_base=LINUX_SEAM_PX, seam_spark=2.2)

        day_spark_raw = spec.get("day_spark", "")
        if day_spark_raw:
            day_spark_p = _svg_fragment_to_polys(day_spark_raw, bbox, force_stroke_min=4.2)
            compiled_day[icon_id] = _compile_ad2_layers(duo_p, base_p, day_spark_p)

    # 2. Compile Tier-2 upstream SVGs with automatic Smoked Quartz Prism + Pinpoint Signal Core!
    auto_duo_circle = _svg_fragment_to_polys('<circle cx="59" cy="59" r="28" fill="currentColor"/>', [0, 0, 108, 108], target_size=108.0)
    auto_duo_diamond = _svg_fragment_to_polys('<polygon points="54,24 84,54 54,84 24,54" fill="currentColor"/>', [0, 0, 108, 108], target_size=108.0)
    auto_spark = _svg_fragment_to_polys('<circle cx="83" cy="25" r="5.2" fill="currentColor"/>', [0, 0, 108, 108], target_size=108.0)

    for idx, (icon_id, spec) in enumerate(sorted(manifest.get("upstream_icons", {}).items())):
        src = spec["source"]
        slug = spec["slug"]
        svg_file = (UPSTREAM_SI if src == "simple_icons" else UPSTREAM_LAWN) / f"{slug}.svg"
        if not svg_file.exists():
            raise FileNotFoundError(f"Missing cached upstream SVG: {svg_file}. Run tools/sync_upstream.py first.")
        frag, bbox = _extract_upstream_fragment(svg_file, src)
        base_p = _svg_fragment_to_polys(frag, bbox, target_size=72.0, force_stroke_min=5.8)
        duo_p = auto_duo_circle if (idx % 2 == 0) else auto_duo_diamond
        compiled_night[icon_id] = _compile_ad2_layers(duo_p, base_p, auto_spark)
        compiled_linux[icon_id] = _compile_ad2_layers(duo_p, base_p, auto_spark, seam_base=LINUX_SEAM_PX, seam_spark=2.2)

    # 3. Compile 31 dynamic calendar icons (calendar_1 .. calendar_31)
    for day in range(1, 32):
        cid = f"calendar_{day}"
        cspec = _build_calendar_spec(day)
        bbox = [float(x) for x in cspec["bbox"]]
        duo_p = _svg_fragment_to_polys(str(cspec["duo"]), bbox)
        base_p = _svg_fragment_to_polys(str(cspec["base"]), bbox)
        spark_p = _svg_fragment_to_polys(str(cspec["spark"]), bbox, force_stroke_min=4.5)
        compiled_night[cid] = _compile_ad2_layers(duo_p, base_p, spark_p, seam_base=2.8, seam_spark=2.2)
        if day == 30:
            compiled_linux["calendar"] = _compile_ad2_layers(duo_p, base_p, spark_p, seam_base=2.4, seam_spark=2.0)

    # --- Emit Android resources ---
    if "android" in targets:
        d_fg = ANDROID_RES / "drawable"
        d_fg_night = ANDROID_RES / "drawable-night"
        d_adapt = ANDROID_RES / "drawable-anydpi-v26"
        d_xml = ANDROID_RES / "xml"
        d_v = ANDROID_RES / "values"
        d_v31 = ANDROID_RES / "values-v31"
        d_vn31 = ANDROID_RES / "values-night-v31"
        for p in (d_fg, d_fg_night, d_adapt):
            if p.exists():
                shutil.rmtree(p)
            p.mkdir(parents=True, exist_ok=True)
        for p in (d_xml, d_v, d_v31, d_vn31, ANDROID_ASSETS):
            p.mkdir(parents=True, exist_ok=True)

        (d_v / "strings.xml").write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            "<resources>\n"
            '    <string name="app_name">Prism M3 Icons</string>\n'
            "</resources>\n",
            encoding="utf-8",
        )
        (d_v31 / "colors.xml").write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            "<resources>\n"
            '    <color name="prism_blade">@android:color/system_accent1_800</color>\n'
            '    <color name="prism_quartz_fill">@android:color/system_neutral2_600</color>\n'
            '    <color name="prism_quartz_rim">@android:color/system_accent1_700</color>\n'
            '    <color name="prism_core">@android:color/system_accent3_500</color>\n'
            "</resources>\n",
            encoding="utf-8",
        )
        (d_vn31 / "colors.xml").write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            "<resources>\n"
            '    <color name="prism_blade">@android:color/system_accent1_50</color>\n'
            '    <color name="prism_quartz_fill">@android:color/system_neutral2_200</color>\n'
            '    <color name="prism_quartz_rim">@android:color/system_neutral1_50</color>\n'
            '    <color name="prism_core">@android:color/system_accent3_300</color>\n'
            "</resources>\n",
            encoding="utf-8",
        )

        drawable_names: list[str] = []
        for icon_id, night_layers in sorted(compiled_night.items()):
            is_cal = icon_id.startswith("calendar_")
            adapt_name = icon_id if is_cal else f"ic_{icon_id}"
            fg_name = f"fg_{icon_id}"

            if icon_id in compiled_day:
                # Day goes in drawable/, Night goes in drawable-night/
                (d_fg / f"{fg_name}.xml").write_text(_android_fg_xml(compiled_day[icon_id]), encoding="utf-8")
                (d_fg_night / f"{fg_name}.xml").write_text(_android_fg_xml(night_layers), encoding="utf-8")
            else:
                (d_fg / f"{fg_name}.xml").write_text(_android_fg_xml(night_layers), encoding="utf-8")

            (d_adapt / f"{adapt_name}.xml").write_text(_android_adaptive_xml(fg_name), encoding="utf-8")
            if not is_cal:
                drawable_names.append(adapt_name)

        # Write compiled res/xml/appfilter.xml (calendars FIRST so ZUX-ZTool package fallback registers calendar prefix!)
        af_lines = ['<?xml version="1.0" encoding="utf-8"?>', "<resources>"]
        for cal_pkg in manifest.get("calendars", []):
            af_lines.append(f'    <calendar component="ComponentInfo{{{cal_pkg}/.MainActivity}}" prefix="calendar_" />')
        for pkg, icon_id in sorted(manifest.get("packages", {}).items()):
            af_lines.append(f'    <item component="ComponentInfo{{{pkg}/.MainActivity}}" drawable="ic_{icon_id}" />')
        af_lines.append("</resources>\n")
        af_xml = "\n".join(af_lines)
        (d_xml / "appfilter.xml").write_text(af_xml, encoding="utf-8")
        (ANDROID_ASSETS / "appfilter.xml").write_text(af_xml, encoding="utf-8")

        dr_lines = ['<?xml version="1.0" encoding="utf-8"?>', "<resources>", '    <version>1</version>', '    <category title="Prism AD-2" />']
        for name in drawable_names:
            dr_lines.append(f'    <item drawable="{name}" />')
        dr_lines.append("</resources>\n")
        (d_xml / "drawable.xml").write_text("\n".join(dr_lines), encoding="utf-8")

    # --- Emit Linux XDG + Matugen bundle ---
    if "linux" in targets:
        apps_dir = DIST_LINUX / "scalable" / "apps"
        if DIST_LINUX.exists():
            shutil.rmtree(DIST_LINUX)
        apps_dir.mkdir(parents=True, exist_ok=True)
        (DIST_LINUX / "index.theme").write_text(
            "[Icon Theme]\n"
            "Name=Prism M3 AD-2\n"
            "Comment=Cross-platform Material 3 knockout-seam shapeless icons (Matugen ready)\n"
            "Inherits=Adwaita,hicolor\n"
            "Directories=scalable/apps\n\n"
            "[scalable/apps]\n"
            "Size=108\n"
            "MinSize=16\n"
            "MaxSize=512\n"
            "Type=Scalable\n",
            encoding="utf-8",
        )
        for icon_id, layers in sorted(compiled_linux.items()):
            (apps_dir / f"{icon_id}.svg").write_text(_linux_svg(layers), encoding="utf-8")
        shutil.copy2(ROOT / "matugen" / "prism-icons.toml", DIST_LINUX / "prism-icons.toml")
        shutil.copy2(ROOT / "matugen" / "prism-colors.css.tmpl", DIST_LINUX / "prism-colors.css.tmpl")

    # --- Emit Visual Contact Sheet for headless browser verification ---
    if "preview" in targets:
        DIST_PREVIEW.mkdir(parents=True, exist_ok=True)
        cards = []
        for icon_id, layers in sorted(compiled_night.items()):
            if icon_id.startswith("calendar_") and icon_id != "calendar_30":
                continue
            svg = (
                '<svg width="64" height="64" viewBox="0 0 108 108" xmlns="http://www.w3.org/2000/svg">'
                + (f'<path d="{layers["duo"]}" fill="rgba(218,210,235,0.38)" stroke="rgba(255,255,255,0.52)" stroke-width="0.95" stroke-linejoin="round"/>' if layers["duo"] else "")
                + (f'<path d="{layers["base"]}" fill="#F6EEFF"/>' if layers["base"] else "")
                + (f'<path d="{layers["halo"]}" fill="#FF79B0" fill-opacity="0.24"/>' if layers["halo"] else "")
                + (f'<path d="{layers["spark"]}" fill="#FF79B0"/>' if layers["spark"] else "")
                + "</svg>"
            )
            cards.append(f'<div class="card">{svg}<span>{icon_id}</span></div>')
        html = (
            "<!DOCTYPE html><html><head><meta charset='utf-8'><style>"
            "body{margin:0;padding:16px;background:linear-gradient(135deg,#1A112F,#432356,#22183B);color:#F5F0FF;font-family:system-ui,sans-serif}"
            "h1{font-size:15px;margin:0 0 12px;font-weight:600;opacity:.92}"
            ".grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(88px,1fr));gap:10px}"
            ".card{display:flex;flex-direction:column;align-items:center;gap:4px;padding:8px 4px;border-radius:12px;background:rgba(16,12,28,0.36);border:1px solid rgba(255,255,255,0.10)}"
            ".card span{font-size:10px;opacity:.82;max-width:82px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}"
            "</style></head><body>"
            f"<h1>Prism M3 AD-2 Compiled Static Boolean Contact Sheet ({len(cards)} icons)</h1>"
            f"<div class='grid'>{''.join(cards)}</div></body></html>"
        )
        (DIST_PREVIEW / "index.html").write_text(html, encoding="utf-8")

    print(
        f"[COMPILE OK] tier1={len(tier1)} upstream={len(manifest.get('upstream_icons', {}))} "
        f"calendars=31 day_morphs={len(compiled_day)} targets={sorted(targets)}"
    )
    return compiled_night


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Compile Prism M3 AD-2 icons.")
    parser.add_argument("--target", choices=("all", "android", "linux", "preview"), default="all")
    args = parser.parse_args(argv)
    targets = {"android", "linux", "preview"} if args.target == "all" else {args.target}
    compile_all(targets)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
