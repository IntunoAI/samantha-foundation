#!/usr/bin/env python3
"""Initialize ./entity/ from an example config.

Usage:
    python scripts/init_entity.py --from examples/samantha
    python scripts/init_entity.py --blank        # placeholder (default on fresh clone)

Overwrites ./entity/ — use with care if you've customized it.
"""

import argparse
import shutil
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
ENTITY_DIR = ROOT / "entity"


def copy_example(source: Path) -> None:
    if not source.is_dir():
        print(f"Source directory not found: {source}", file=sys.stderr)
        sys.exit(1)

    if ENTITY_DIR.exists():
        print(f"Removing existing {ENTITY_DIR}")
        shutil.rmtree(ENTITY_DIR)

    print(f"Copying {source} -> {ENTITY_DIR}")
    shutil.copytree(source, ENTITY_DIR)
    print("Done. Review entity/config.yaml before starting the service.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--from", dest="source", help="Directory to copy (e.g. examples/samantha)")
    g.add_argument("--blank", action="store_true", help="No-op: the default entity/ is already the blank template")
    args = ap.parse_args()

    if args.blank:
        print(
            "The default ./entity/ is already a blank placeholder.\n"
            "No changes made. Edit entity/config.yaml and entity/identity.md directly."
        )
        return

    source = Path(args.source).resolve()
    copy_example(source)


if __name__ == "__main__":
    main()
