"""Rename every record id, commit sha and scenario letter in a fixtures tree; shuffle record order.

Usage: python tools/perturb_fixtures.py <fixtures-dir>   (rewrites the files in place)
"""

import hashlib
import json
import random
import sys
from pathlib import Path


def token(prefix: str, old: str) -> str:
    return f"{prefix}-{hashlib.sha1(('salt' + old).encode()).hexdigest()[:6]}"


def main(root: Path) -> None:
    rnd = random.Random(99)
    for d in (root, root / "corrected"):
        index_path = d / "index.json"
        if not index_path.is_file():
            continue
        index = json.loads(index_path.read_text())
        for s in index["scenarios"]:
            path = d / s["file"]
            doc = json.loads(path.read_text())
            s["id"] = doc["scenario"] = "Z" + s["id"]
            for key, prefix in (("metric_series", "SER"), ("log_lines", "LN"), ("trace_spans", "SP"),
                                ("config_revisions", "REV")):
                for record in doc.get(key, []):
                    record["id"] = token(prefix, record["id"])
                rnd.shuffle(doc.get(key, []))
            shas: dict[str, str] = {}
            for record in doc.get("config_revisions", []):
                if record.get("commit_sha"):
                    old = record["commit_sha"]
                    record["commit_sha"] = shas.setdefault(old, hashlib.sha1(old.encode()).hexdigest()[:7])
            path.write_text(json.dumps(doc))
        index_path.write_text(json.dumps(index))
    print(f"perturbed {root}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
