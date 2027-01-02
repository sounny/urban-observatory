# SPDX-FileCopyrightText: 2026 Mohamed Abdelrahman Ebrahim
# SPDX-License-Identifier: MIT

"""Package the Observatory app (ui/observatory) as a deployable static site.

Replaces hand-copying ui/observatory into a deploy folder. Copies everything the
site serves and leaves out what must not ship:
  - data/catalog.json   raw knowledge base (the app loads data/catalog.bin)
  - css/DESIGN.md       design notes for whoever edits the styles
  - OS / editor junk     .DS_Store, *.map, dotfiles

Usage:
  python3 tools/package_site.py                 # -> dist/observatory_site
  python3 tools/package_site.py --out <folder>  # any target folder (it is replaced)

Upload the output folder to Netlify as-is (no build step).
"""

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "ui" / "observatory"
DEFAULT_OUT = ROOT / "dist" / "observatory_site"

EXCLUDE_PATHS = {"data/catalog.json", "css/DESIGN.md"}
EXCLUDE_NAMES = {".DS_Store", "Thumbs.db"}
REQUIRED = [
    "index.html", "netlify.toml", "_redirects", "js/app.js", "data/catalog.bin", "data/seed_workspace.json",
    # the license, the notices the vendored code and fonts ask for, and where every figure comes from:
    # a copy of the site is not complete without them
    "LICENSE.txt", "THIRD-PARTY-NOTICES.txt", "data/sources.json", "data/sources_strasbourg-kehl.json", "data/sources_austin.json", "data/sources_houston.json", "data/sources_dfw.json", "data/sources_marrakech.json", "data/sources_gainesville.json", "data/sources_paris.json", "data/sources_casablanca.json", "data/sources_orlando.json", "data/sources_rabat.json", "data/SOURCES.txt",
    "assets/fonts/Cairo-OFL.txt", "assets/fonts/Inter-OFL.txt",
    "vendor/three/LICENSE", "vendor/maplibre-gl/LICENSE.txt",
]


def should_ship(rel: Path) -> bool:
    if rel.as_posix() in EXCLUDE_PATHS:
        return False
    if rel.name in EXCLUDE_NAMES or rel.suffix == ".map":
        return False
    # dotfiles / dot-folders never ship
    return not any(part.startswith(".") for part in rel.parts)


def package(out: Path) -> list[Path]:
    missing = [p for p in REQUIRED if not (SRC / p).is_file()]
    if missing:
        raise SystemExit(f"source is incomplete, missing: {', '.join(missing)}")
    if out.resolve() == SRC.resolve() or SRC.resolve() in out.resolve().parents:
        raise SystemExit("output folder must be outside ui/observatory")

    if out.exists():
        shutil.rmtree(out)
    shipped = []
    for path in sorted(SRC.rglob("*")):
        rel = path.relative_to(SRC)
        if path.is_dir() or not should_ship(rel):
            continue
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        shipped.append(rel)
    return shipped


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="target folder (replaced)")
    args = ap.parse_args()
    out = args.out if args.out.is_absolute() else (Path.cwd() / args.out)

    shipped = package(out)
    size = sum((out / rel).stat().st_size for rel in shipped)
    print(f"packaged {len(shipped)} files ({size / 1024:.0f} KB) -> {out}")


if __name__ == "__main__":
    main()
