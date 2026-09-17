"""Merge the Google-Drive split downloads into single dataset_a/ and dataset_b/ folders.

Google Drive split the Dataset A download into five zips (dataset_a-...-001 .. -005).
The important files are spread across them (e.g. three events.jsonl files exist only
in -002), so all five must be merged.  Files are *moved* (same drive => instant even
for ~10 GB of screenshots).  The script aborts before touching anything if the same
relative path exists in two split folders with different content.

Usage:  python scripts/merge_split_downloads.py [--dry-run]
"""
from __future__ import annotations

import argparse
import filecmp
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def plan_moves(dataset: str) -> tuple[list[tuple[Path, Path]], list[Path]]:
    target = ROOT / dataset
    splits = sorted(p for p in ROOT.glob(f"{dataset}-*") if (p / dataset).is_dir())
    moves: list[tuple[Path, Path]] = []
    seen: dict[Path, Path] = {}
    for split in splits:
        src_root = split / dataset
        for src in src_root.rglob("*"):
            if not src.is_file():
                continue
            rel = src.relative_to(src_root)
            if rel in seen:
                if not filecmp.cmp(seen[rel], src, shallow=False):
                    sys.exit(f"CONFLICT: {rel} differs between {seen[rel].parents[-3].name} "
                             f"and {split.name}; aborting")
                continue  # identical duplicate; keep the first
            seen[rel] = src
            moves.append((src, target / rel))
    return moves, splits


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    for dataset in ("dataset_a", "dataset_b"):
        moves, splits = plan_moves(dataset)
        if not moves:
            print(f"{dataset}: nothing to merge (already merged?)")
            continue
        print(f"{dataset}: {len(moves)} files from {len(splits)} split folder(s)")
        if args.dry_run:
            continue
        for src, dst in moves:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
        for split in splits:
            shutil.rmtree(split)  # only leftover empty dirs / identical duplicates remain
        print(f"{dataset}: merged into {ROOT / dataset}")


if __name__ == "__main__":
    main()
