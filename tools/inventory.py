"""Record the contents of a fresh distribution for private offline export."""
import hashlib
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
inventory = {}
for path in sorted(root.rglob("*")):
    if path.is_file() and path != root/"docs/distribution.json":
        with path.open("rb") as f:
            inventory[path.relative_to(root).as_posix()] = hashlib.file_digest(f, "sha256").hexdigest()
(root/"docs/distribution.json").write_text(json.dumps(inventory, indent=2), "utf8")
