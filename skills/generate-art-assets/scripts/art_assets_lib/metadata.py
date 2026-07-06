import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def prompt_hash(prompt):
    return hashlib.sha256((prompt or "").encode("utf-8")).hexdigest()[:16]


def write_metadata(record, metadata_dir):
    target = Path(metadata_dir or ".") / "metadata.jsonl"
    target.parent.mkdir(parents=True, exist_ok=True)
    clean = dict(record)
    clean.setdefault("created_at", datetime.now(timezone.utc).isoformat())
    if "prompt" in clean:
        clean["prompt_hash"] = prompt_hash(clean.pop("prompt"))
    with target.open("a", encoding="utf-8") as file:
        file.write(json.dumps(clean, ensure_ascii=False, sort_keys=True) + "\n")
    return clean

