"""docs/manuals/*.md -> release-ready HTML pages (one file each, pictures and font inside). Usage: make_manual.py [out_dir]"""
import base64
import re
import sys
from pathlib import Path

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "docs" / "manuals"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else SRC / "html"
STYLE = """
@font-face{font-family:Vazirmatn;src:url(data:font/ttf;base64,%s)}
@font-face{font-family:Vazirmatn;font-weight:700;src:url(data:font/ttf;base64,%s)}
:root{color-scheme:dark}*{box-sizing:border-box}
body{margin:0;background:#0f0d18;color:#e9e7e4;font:17px/1.95 Vazirmatn,'Segoe UI',sans-serif}
main{max-width:860px;margin:0 auto;padding:56px 24px 96px}
h1{font-size:34px;line-height:1.5;margin:0 0 20px}h2{font-size:23px;margin:52px 0 10px;color:#b5a8ff}h3{font-size:18px;margin:32px 0 6px}
a{color:#a99bff}strong{color:#fff}code{direction:ltr;unicode-bidi:isolate;background:#221f33;border-radius:6px;padding:2px 7px;font:14px Consolas,monospace}
pre{direction:ltr;text-align:left;background:#191627;border-radius:12px;padding:16px;overflow:auto}pre code{background:none;padding:0}
table{width:100%%;border-collapse:collapse;margin:18px 0;font-size:15.5px;line-height:1.75}th,td{padding:10px 12px;border-bottom:1px solid #303034;text-align:start;vertical-align:top}th{color:#bdb8b2;font-weight:700}
img{max-width:100%%;border-radius:14px;margin:14px 0;display:block}
"""


def data(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    style = STYLE % (data(ROOT / "assets/fonts/Vazirmatn-Regular.ttf"), data(ROOT / "assets/fonts/Vazirmatn-Bold.ttf"))
    md = MarkdownIt("commonmark").enable("table")
    for f in sorted(SRC.glob("*.md")):
        text = f.read_text("utf-8")
        fa = bool(re.search("[\u0600-\u06ff]", text[:200]))
        body = md.render(text)

        def picture(m):
            p = (SRC / m[1]).resolve()
            return f'src="data:image/{"png" if p.suffix == ".png" else "jpeg"};base64,{data(p)}"'
        body = re.sub(r'src="([^":]+)"', picture, body)
        title = re.search(r"^# (.+)$", text, re.M)[1]
        page = (f'<!doctype html><html lang="{"fa" if fa else "en"}" dir="{"rtl" if fa else "ltr"}"><meta charset="utf-8">'
                f'<meta name="viewport" content="width=device-width"><title>{title}</title><style>{style}</style><main>{body}</main></html>')
        (OUT / (f.stem + ".html")).write_text(page, "utf-8")
        print(f.stem, len(page) // 1024, "KB")


main()
