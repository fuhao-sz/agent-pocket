"""Collect the license documents distributed with installed wheels."""
from importlib.metadata import distributions
from pathlib import Path
import shutil
import sys

out=Path(sys.argv[1])
out.mkdir(parents=True,exist_ok=True)
for dist in distributions():
    for item in dist.files or ():
        if not item.name.lower().startswith(("license","notice","copying","authors")) or ".." in item.parts:
            continue
        original=Path(item.locate())
        if original.is_file():
            target=out/dist.name/Path(*item.parts)
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(original,target)
base=Path(sys.base_prefix)
shutil.copyfile(next(p for p in (base/"LICENSE_PYTHON.txt",base/"LICENSE.txt") if p.is_file()),out/"Python.txt")
