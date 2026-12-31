"""Self-contained dashboard served from packaged local assets."""
from base64 import b64encode
from pathlib import Path

UI = Path(__file__).with_name("ui")
DASHBOARD = (UI / "index.html").read_text(encoding="utf-8").replace(
    "/*STYLE*/", (UI / "dashboard.css").read_text(encoding="utf-8")
).replace("/*SCRIPT*/", "\n".join((UI / name).read_text(encoding="utf-8") for name in ("dashboard.js", "agent.js")))

SIDEBAR_LOGO = (UI / "sidebar.png").read_bytes()

# Frame the badge in the source artwork's 1248 × 1696 coordinate system.
# Browser icons cannot fetch external resources, so the SVG embeds its own PNG.
LOGO = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="210 198 852 852">
<title>HireQianLiMa</title>
<clipPath id="badge">
  <path d="M298 450 Q298 397 354 361 L584 216 Q630 187 678 214
           L922 362 Q973 394 973 450 V773 Q973 825 927 859
           L693 1030 Q649 1061 597 1031 L349 862 Q298 827 298 775Z"/>
</clipPath>
<image width="1248" height="1696" clip-path="url(#badge)"
       href="data:image/png;base64,{b64encode((UI / 'brand.png').read_bytes()).decode('ascii')}"/>
</svg>"""
