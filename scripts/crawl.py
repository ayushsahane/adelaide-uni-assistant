"""Step 1: download Adelaide University's public pages listed in scope.yaml into data/raw/.

    python scripts/crawl.py              # resume (already-downloaded pages are kept)
    python scripts/crawl.py --refresh    # download everything again (e.g. each trimester)
    python scripts/crawl.py --max 50     # quick test run
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from unibot.config import RAW_DIR, load_scope  # noqa: E402
from unibot.crawl import crawl  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--refresh", action="store_true", help="re-download pages already saved")
ap.add_argument("--max", type=int, default=None, help="stop after this many pages")
args = ap.parse_args()

t0 = time.time()
print("Crawling Adelaide University public pages (this takes a while: ~1 page per second)")
stats = crawl(load_scope(), refresh=args.refresh, max_pages=args.max)
print(f"\nDone in {time.time() - t0:.0f}s: {stats}")
print(f"Pages saved in {RAW_DIR} ({len(list(RAW_DIR.glob('*.json')))} files). Next: python scripts/build_index.py")
