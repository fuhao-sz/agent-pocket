"""Localize only shipped UI literals. Never rewrite prompts, replies, filenames or paths."""
import json
import re
from pathlib import Path

WEB=Path(__file__).parent/"web"
LABELS=json.loads((WEB/"en.json").read_text("utf8"))
MESSAGES=json.loads((WEB/"messages.en.json").read_text("utf8"))
CHUNK=re.compile(r'[\u3400-\u9fff]+(?:[「」「」。，、？！…（）·＋， \w/→-]*[\u3400-\u9fff。？！…」）])?')
SCRIPTS={"app.js","compose.js","voice.js","workspace.js","reader.js","overview.js","push.js"}


def language(request):
    return "en" if request.cookies.get("pocket_lang")=="en" else "zh"


def script(name,lang):
    if name not in SCRIPTS:
        raise KeyError(name)
    source=(WEB/name).read_text("utf8")
    if lang!="en":
        return source
    def label(match):
        text=LABELS[match.group()]
        return json.dumps(text,ensure_ascii=False)[1:-1].replace("'","\\u0027")
    result=CHUNK.sub(label,source).replace("Goal Goal","Goal").replace("Plan Plan","Plan")
    if name=="app.js":
        result=result.replace("'zh-CN'","'en-US'")
    return result


def index(lang):
    html=(WEB/"index.html").read_text("utf8")
    if lang=="en":
        html=CHUNK.sub(lambda match:LABELS[match.group()],html).replace('lang="zh-CN"','lang="en"')
        html=html.replace('>EN</button>','>中文</button>')
    for name in SCRIPTS:
        html=html.replace('/web/'+name,'/ui/'+lang+'/'+name)
    return html
