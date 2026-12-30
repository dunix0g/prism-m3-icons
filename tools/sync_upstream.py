#!/usr/bin/env python3
"""Fetch and cache open-source upstream SVGs referenced by registry/apps_manifest.json."""

from __future__ import annotations

import concurrent.futures
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "registry" / "apps_manifest.json"
UPSTREAM_SI = ROOT / "upstream" / "simple_icons"
UPSTREAM_LAWN = ROOT / "upstream" / "lawnicons"


def _fetch_gh(api_path: str, dest: Path) -> tuple[str, bool, str]:
    if dest.exists() and dest.stat().st_size > 40:
        return (dest.name, True, "cached")
    dest.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["gh", "api", api_path, "-H", "Accept: application/vnd.github.raw"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 or "<svg" not in proc.stdout:
        return (dest.name, False, proc.stderr.strip()[:120] or "invalid svg")
    dest.write_text(proc.stdout, encoding="utf-8")
    return (dest.name, True, f"{len(proc.stdout)}B")


def main() -> int:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    jobs: list[tuple[str, Path]] = []
    seen: set[Path] = set()

    for icon_id, spec in data.get("upstream_icons", {}).items():
        source = spec["source"]
        slug = spec["slug"]
        if source == "simple_icons":
            dest = UPSTREAM_SI / f"{slug}.svg"
            api = f"repos/simple-icons/simple-icons/contents/icons/{slug}.svg"
        elif source == "lawnicons":
            dest = UPSTREAM_LAWN / f"{slug}.svg"
            api = f"repos/LawnchairLauncher/lawnicons/contents/svgs/{slug}.svg?ref=develop"
        else:
            raise ValueError(f"Unknown upstream source: {source} for {icon_id}")
        if dest not in seen:
            seen.add(dest)
            jobs.append((api, dest))

    ok = 0
    failed = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for name, success, msg in pool.map(lambda j: _fetch_gh(j[0], j[1]), jobs):
            if success:
                ok += 1
            else:
                failed.append((name, msg))
                print(f"[FAIL] {name}: {msg}", file=sys.stderr)

    print(f"[SYNC] {ok}/{len(jobs)} upstream SVGs ready.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
