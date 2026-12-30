#!/usr/bin/env python3
"""Unit tests for the AD-2 static boolean icon compiler and generated assets."""

from __future__ import annotations

import json
import os
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
ANDROID_RES = ROOT / "android" / "app" / "src" / "main" / "res"
DIST_LINUX = ROOT / "dist" / "linux-xdg" / "Prism-M3-AD2"
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


class TestCompiledIcons(unittest.TestCase):
    def test_appfilter_resolution_and_calendar_order(self) -> None:
        appfilter = ANDROID_RES / "xml" / "appfilter.xml"
        self.assertTrue(appfilter.is_file(), "appfilter.xml must exist")
        root = ET.parse(appfilter).getroot()

        children = list(root)
        self.assertGreater(len(children), 90, "expected >= 90 appfilter entries")

        seen_non_calendar = False
        calendar_pkgs: set[str] = set()
        item_drawables: set[str] = set()
        mapped_pkgs: set[str] = set()
        comp_re = re.compile(r"^ComponentInfo\{([^/]+)/([^}]+)\}$")

        for elem in children:
            comp = elem.attrib.get("component", "")
            m = comp_re.match(comp)
            self.assertIsNotNone(m, f"invalid component syntax: {comp}")
            pkg = m.group(1)
            mapped_pkgs.add(pkg)

            if elem.tag == "calendar":
                self.assertFalse(
                    seen_non_calendar,
                    f"<calendar> for {pkg} must appear before any <item> entry",
                )
                prefix = elem.attrib.get("prefix", "")
                self.assertEqual(prefix, "calendar_")
                calendar_pkgs.add(pkg)
            elif elem.tag == "item":
                seen_non_calendar = True
                drawable = elem.attrib.get("drawable", "")
                self.assertTrue(drawable, f"missing drawable for {comp}")
                item_drawables.add(drawable)
                anydpi = ANDROID_RES / "drawable-anydpi-v26" / f"{drawable}.xml"
                self.assertTrue(anydpi.is_file(), f"missing adaptive icon: {anydpi.name}")
            else:
                self.fail(f"unexpected appfilter tag: {elem.tag}")

        self.assertIn("com.zui.calendar", calendar_pkgs)

        # Verify all 31 dynamic calendar drawables and foreground vectors exist
        for day in range(1, 32):
            anydpi = ANDROID_RES / "drawable-anydpi-v26" / f"calendar_{day}.xml"
            fg = ANDROID_RES / "drawable" / f"fg_calendar_{day}.xml"
            self.assertTrue(anydpi.is_file(), f"missing {anydpi.name}")
            self.assertTrue(fg.is_file(), f"missing {fg.name}")

        # Verify Day/Night morphing foregrounds exist
        for morph in ("fg_gallery.xml", "fg_termux.xml"):
            self.assertTrue((ANDROID_RES / "drawable" / morph).is_file(), f"missing day {morph}")
            self.assertTrue((ANDROID_RES / "drawable-night" / morph).is_file(), f"missing night {morph}")

        # Optional local launcher diagnostic coverage check (supplied via env var)
        diag_path = os.environ.get("LAUNCHER_DIAG_JSON", "").strip()
        if diag_path and Path(diag_path).is_file():
            data = json.loads(Path(diag_path).read_text(encoding="utf-8"))
            diag_pkgs: set[str] = set()
            for bucket in data.values():
                if isinstance(bucket, list):
                    for item in bucket:
                        if isinstance(item, dict) and item.get("package"):
                            diag_pkgs.add(item["package"])
            missing = sorted(diag_pkgs - mapped_pkgs)
            self.assertEqual(missing, [], f"unmapped launcher packages: {missing}")

    def test_adaptive_icons_transparent_bg_and_no_monochrome(self) -> None:
        anydpi_dir = ANDROID_RES / "drawable-anydpi-v26"
        files = sorted(anydpi_dir.glob("*.xml"))
        self.assertGreater(len(files), 110)

        for path in files:
            root = ET.parse(path).getroot()
            self.assertEqual(root.tag, "adaptive-icon", f"{path.name} root must be adaptive-icon")
            tags = [c.tag for c in root]
            self.assertIn("background", tags, f"{path.name} missing <background>")
            self.assertIn("foreground", tags, f"{path.name} missing <foreground>")
            self.assertNotIn(
                "monochrome",
                tags,
                f"{path.name} must NOT include <monochrome> (prevents flattening 3-layer Monet colors)",
            )
            bg = root.find("background")
            fg = root.find("foreground")
            assert bg is not None and fg is not None
            self.assertEqual(bg.attrib.get(f"{ANDROID_NS}drawable"), "@android:color/transparent")
            fg_ref = fg.attrib.get(f"{ANDROID_NS}drawable", "")
            self.assertTrue(fg_ref.startswith("@drawable/"), f"{path.name} invalid fg ref {fg_ref}")
            fg_name = fg_ref.split("/", 1)[1]
            fg_file = ANDROID_RES / "drawable" / f"{fg_name}.xml"
            self.assertTrue(fg_file.is_file(), f"{path.name} points to missing {fg_file.name}")

    def test_android_vector_path_lengths_and_non_empty(self) -> None:
        vector_dirs = [ANDROID_RES / "drawable", ANDROID_RES / "drawable-night"]
        checked = 0
        for d in vector_dirs:
            for path in sorted(d.glob("fg_*.xml")):
                root = ET.parse(path).getroot()
                self.assertEqual(root.tag, "vector", f"{path} must be <vector>")
                paths = root.findall("path")
                self.assertGreaterEqual(len(paths), 2, f"{path.name} expected >=2 layers")
                for idx, p in enumerate(paths):
                    pd = p.attrib.get(f"{ANDROID_NS}pathData", "")
                    self.assertTrue(pd.strip(), f"{path.name} layer {idx} has empty pathData")
                    self.assertLess(
                        len(pd),
                        16000,
                        f"{path.name} layer {idx} pathData too long ({len(pd)} chars)",
                    )
                checked += 1
        self.assertGreater(checked, 110)

    def test_linux_xdg_svgs_valid_xml(self) -> None:
        index_theme = DIST_LINUX / "index.theme"
        self.assertTrue(index_theme.is_file(), "index.theme must exist")
        apps_dir = DIST_LINUX / "scalable" / "apps"
        svgs = sorted(apps_dir.glob("*.svg"))
        self.assertGreater(len(svgs), 80, "expected >=80 Linux scalable SVGs")
        for svg_file in svgs:
            root = ET.parse(svg_file).getroot()
            self.assertTrue(root.tag.endswith("svg"), f"{svg_file.name} invalid root {root.tag}")
            text = svg_file.read_text(encoding="utf-8")
            self.assertIn("--prism-primary", text, f"{svg_file.name} missing Matugen primary var")
            self.assertIn("--prism-tertiary", text, f"{svg_file.name} missing Matugen tertiary var")


if __name__ == "__main__":
    unittest.main()
