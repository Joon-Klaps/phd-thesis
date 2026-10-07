"""Report which thesis paragraphs differ from what the literature-rag index holds, and exit 1 if any do.

It runs inside the literature-rag environment (see scripts/check-thesis-index.sh) so that it parses the chapters with the same code that built the index, and compares each paragraph's file, line range and hash with the chunk stored for it. A changed, moved, added or removed paragraph is stale; the fix is `literature-rag-chunk && literature-rag-build`, which takes seconds.
"""

import json
import sys
from collections import defaultdict

from literature_rag import config, thesis


def key(chunk: dict) -> tuple[str, int, int, str]:
    return chunk["file"], chunk["line_start"], chunk["line_end"], chunk["hash"]


def main() -> int:
    if not config.THESIS_CHUNKS_FILE.exists():
        print("thesis-index: no thesis chunks yet; run `literature-rag-chunk && literature-rag-build`.")
        return 1
    indexed = [json.loads(line) for line in config.THESIS_CHUNKS_FILE.read_text(encoding="utf-8").splitlines() if line]
    current, _ = thesis.read_thesis()
    old, new = {key(chunk) for chunk in indexed}, {key(chunk) for chunk in current}
    if old == new:
        print(f"thesis-index: {len(new)} paragraphs, all current.")
        return 0
    changed = defaultdict(list)
    for file, start, end, _ in sorted(new - old):
        changed[file].append(f"L{start}-{end}" if start != end else f"L{start}")
    removed = defaultdict(int)
    for file, *_ in old - new:
        removed[file] += 1
    print("thesis-index: the literature-rag index is behind the thesis.")
    for file in sorted(set(changed) | set(removed)):
        shown = ", ".join(changed[file][:8]) + (" ..." if len(changed[file]) > 8 else "")
        print(f"  {file}: {len(changed[file])} new or changed ({shown or 'none'}), {removed[file]} replaced or removed")
    print("Reindex, then commit again:  literature-rag-chunk && literature-rag-build")
    print("Skip once with:              SKIP=thesis-index git commit ...")
    return 1


if __name__ == "__main__":
    sys.exit(main())
