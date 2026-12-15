"""Group by normalized directory, including desktop-created projectless chats."""
import os
from pathlib import Path, PureWindowsPath
import re

import bridge
import controls


def normalized(raw):
    return os.path.normcase(os.path.normpath(str(raw or "").removeprefix("\\\\?\\")))


def group_rows(cache,projects):
    roots={normalized(project["path"]):project for project in projects.values()}
    home=normalized(Path.home())
    rows=[]
    names={}
    for session in cache.values():
        row={k:v for k,v in session.items() if k not in ("cwd","events","turn")}
        if controls.can_pause(row["id"]):
            row.update(canPause=True,goal="active",status="running")
        cwd=normalized(session.get("cwd"))
        path=Path(cwd)
        match=next((roots[str(p)] for p in (path,*path.parents) if str(p) in roots),None)
        generated=re.search(r"(?i)[\\/]Documents[\\/]Codex[\\/]\d{4}-\d\d-\d\d(?:[\\/]|$)",cwd)
        if match:
            row.update(group=match["id"],root=match["id"],project=match["name"])
        elif generated or not path.is_absolute() or cwd==home or path==path.parent:
            row.update(group="default",project="默认会话")
        else:
            row.update(group=bridge.opaque(cwd),project=PureWindowsPath(session["cwd"]).name or "本地会话")
        names.setdefault(row["project"].casefold(),{})[row["group"]]=match["path"] if match else cwd
        rows.append(row)
    for row in rows:
        paths=names[row["project"].casefold()]
        if len(paths)>1 and row["group"]!="default":
            row["groupPath"]=paths[row["group"]]
    return sorted(rows,key=lambda r:-r["updated"])
