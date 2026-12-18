"""Generate the synthetic history and load it: ``python -m askops.datagen``."""

from __future__ import annotations

import argparse
import time
from dataclasses import replace
from datetime import datetime

from askops.datagen.generate import SMALL, Config, default_anchor, generate
from askops.datagen.load import load
from askops.settings import require_env


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=Config.seed)
    parser.add_argument(
        "--anchor",
        type=datetime.fromisoformat,
        help="end of the history, e.g. 2026-12-18T09:00:00+00:00 (default: this hour, UTC)",
    )
    parser.add_argument("--small", action="store_true", help="4 organisations, 60 subscriptions")
    parser.add_argument("--dry-run", action="store_true", help="generate and report, load nothing")
    args = parser.parse_args(argv)

    config = replace(SMALL if args.small else Config(), seed=args.seed)
    anchor = args.anchor or default_anchor()
    started = time.perf_counter()
    dataset = generate(config, anchor)
    print(f"generated seed={config.seed} anchor={dataset.anchor.isoformat()}")
    print(f"digest {dataset.digest()}")
    if not args.dry_run:
        load(require_env("DATABASE_URL"), dataset)
    for name, count in dataset.counts().items():
        print(f"  {name:<18} {count:>8}")
    action = "generated" if args.dry_run else "loaded"
    print(f"{action} in {time.perf_counter() - started:.1f}s")


if __name__ == "__main__":
    main()
