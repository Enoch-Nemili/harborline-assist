"""Copy results/RESULTS.md into the README between the results markers."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

table = (ROOT / "results" / "RESULTS.md").read_text(encoding="utf-8").strip()
readme = ROOT / "README.md"
block = "<!-- results:start -->\n" + table + "\n<!-- results:end -->"
readme.write_text(
    re.sub(r"<!-- results:start -->.*?<!-- results:end -->", block, readme.read_text(encoding="utf-8"), flags=re.S),
    encoding="utf-8",
)
print("README updated.")
