"""Generate assets/readme/architecture.svg: the system on one page.
Four panels (audio plane, text plane, data plane, tenant platform), boxes,
and orthogonal arrows typed as audio / text / events / data."""
import sys

W, H = 1400, 880
BW, BH = 190, 72
INK, MUTED = "#17212B", "#5B6876"
BLUE, GREY, ORANGE, TEAL = "#2F6DB0", "#4B5868", "#B4591F", "#1E7570"
FONT = "Inter, Segoe UI, Helvetica, Arial, sans-serif"
MONO = "JetBrains Mono, SFMono-Regular, Menlo, Consolas, monospace"

out = []
def add(s): out.append(s)

def panel(x, y, w, h, fill, label, color):
    add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="18" fill="{fill}"/>')
    add(f'<text x="{x+20}" y="{y+h-18}" font-family="{MONO}" font-size="15" font-weight="600" fill="{color}" letter-spacing="1">{label}</text>')

def box(x, y, title, sub, stroke, dashed=False, w=BW):
    d = ' stroke-dasharray="7 5"' if dashed else ""
    add(f'<rect x="{x}" y="{y}" width="{w}" height="{BH}" rx="12" fill="#FFFFFF" stroke="{stroke}" stroke-width="2.5"{d}/>')
    add(f'<text x="{x+w/2}" y="{y+31}" text-anchor="middle" font-family="{FONT}" font-size="19" font-weight="700" fill="{INK}">{title}</text>')
    add(f'<text x="{x+w/2}" y="{y+54}" text-anchor="middle" font-family="{FONT}" font-size="15" fill="{MUTED}">{sub}</text>')

STYLE = {
    "audio": (BLUE, 5, ""),
    "text": (INK, 2.5, ""),
    "event": (ORANGE, 2.5, ' stroke-dasharray="8 6"'),
    "data": (ORANGE, 2.5, ""),
    "plat": (TEAL, 2.5, ""),
}
def path(points, kind, both=False):
    color, width, dash = STYLE[kind]
    d = "M " + " L ".join(f"{x} {y}" for x, y in points)
    ms = f' marker-start="url(#s-{kind})"' if both else ""
    add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linejoin="round"{dash} marker-end="url(#e-{kind})"{ms}/>')

def label(x, y, text, color, anchor="middle"):
    add(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-family="{MONO}" font-size="14" fill="{color}">{text}</text>')

# ---- defs: arrow heads per kind (end and start)
add("<defs>")
for k, (c, w, _) in STYLE.items():
    sz = 4 if k != "audio" else 3
    add(f'<marker id="e-{k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="{sz}" markerHeight="{sz}" orient="auto"><path d="M0 0 L10 5 L0 10 z" fill="{c}"/></marker>')
    add(f'<marker id="s-{k}" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="{sz}" markerHeight="{sz}" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="{c}"/></marker>')
add("</defs>")
add(f'<rect width="{W}" height="{H}" rx="24" fill="#FBFAF7"/>')

# ---- panels
PY, PH = 24, 560
panel(24, PY, 440, PH, "#E7EFF8", "AUDIO PLANE · voice node, GPU", BLUE)
panel(480, PY, 440, PH, "#ECEDE8", "TEXT PLANE · voice node", GREY)
panel(936, PY, 440, PH, "#FAEDE2", "DATA PLANE · data node, GPU", ORANGE)
panel(24, 600, 1352, 230, "#E3F1EE", "TENANT PLATFORM · platform node", TEAL)

# ---- rows inside the planes
R1, R2, R3 = 96, 256, 416
C = lambda y: y + BH // 2

# audio plane
box(44, R2, "Caller", "browser + mic", INK, w=150)
box(250, R1, "Speech-to-text", "Simul-Whisper", BLUE)
box(250, R2, "Media edge", "WebRTC ↔ gRPC", BLUE)
box(250, R3, "Text-to-speech", "Magpie TTS", BLUE)
# text plane
box(500, R2, "Orchestrator", "flows · slots · barge-in", INK, w=200)
box(744, R1, "Knowledge", "bge-m3 · pgvector", INK, w=160)
box(744, R2, "LLM", "Qwen3 on Groq", INK, dashed=True, w=160)
box(744, R3, "Tools", "MCP per company", INK, w=160)
# data plane
box(956, R1, "Kafka", "Protobuf events", ORANGE, w=190)
box(1166, R1, "Sentiment", "XLM-R, 7 emotions", ORANGE, w=190)
box(956, R2, "Spark + Airflow", "every 15 min", ORANGE, w=190)
box(1166, R2, "Delta Lake", "bronze · silver · gold", ORANGE, w=190)
box(956, R3, "Postgres", "analytics tables", ORANGE, w=190)
box(1166, R3, "Insights API", "per-company, JWT", ORANGE, w=190)
# tenant platform
PR = 660
box(44, PR, "Web portal", "React · nginx", TEAL)
box(274, PR, "Auth service", "Django · JWT · 2FA", TEAL)
box(504, PR, "Documents", "Django · MongoDB", TEAL)
box(734, PR, "Ingestion", "chunk · embed", TEAL)

# ---- call path (audio)
path([(194, C(R2)), (250, C(R2))], "audio", both=True)
path([(345, R2), (345, R1 + BH)], "audio", both=True)
path([(345, R2 + BH), (345, R3)], "audio", both=True)
# edge <-> orchestrator: text only
path([(440, C(R2)), (500, C(R2))], "text", both=True)
label(470, C(R2) - 14, "text", INK)
# orchestrator -> knowledge / llm / tools
path([(600, R2), (600, C(R1)), (744, C(R1))], "text")
path([(700, C(R2)), (744, C(R2))], "text", both=True)
path([(600, R2 + BH), (600, C(R3)), (744, C(R3))], "text")
# events: orchestrator -> kafka (dashed, over the top of the text plane)
path([(660, R2), (660, 64), (1051, 64), (1051, R1)], "event")
label(860, 52, "call events", ORANGE)
# data plane flow
path([(1146, C(R1)), (1166, C(R1))], "data", both=True)
path([(1051, R1 + BH), (1051, R2)], "data")
path([(1146, C(R2)), (1166, C(R2))], "data")
path([(1261, R2 + BH), (1261, 376), (1051, 376), (1051, R3)], "data")
path([(1146, C(R3)), (1166, C(R3))], "data")
# insights back to the portal (under the platform boxes)
path([(1261, R3 + BH), (1261, 790), (139, 790), (139, PR + BH)], "plat")
label(700, 780, "each company sees its own numbers", TEAL)
# platform: portal -> auth, portal -> documents (bus), documents -> ingestion
path([(234, C(PR)), (274, C(PR))], "plat")
path([(464, C(PR)), (504, C(PR))], "plat")
path([(694, C(PR)), (734, C(PR))], "plat")
# ingestion -> knowledge, up the gap between text and data planes
path([(924, C(PR)), (928, C(PR)), (928, 132 - 0), (904, 132)], "plat")

# ---- legend
LY = 860
items = [(BLUE, 5, "", "audio"), (INK, 2.5, "", "text · gRPC / HTTP"), (ORANGE, 2.5, ' stroke-dasharray="8 6"', "events, after the call"), (TEAL, 2.5, "", "company platform")]
x = 44
for c, w, dash, text in items:
    add(f'<line x1="{x}" y1="{LY-5}" x2="{x+40}" y2="{LY-5}" stroke="{c}" stroke-width="{w}"{dash}/>')
    add(f'<text x="{x+50}" y="{LY}" font-family="{FONT}" font-size="15" fill="{MUTED}">{text}</text>')
    x += 70 + len(text) * 8.4

svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" '
       f'aria-label="AI Call Center architecture: an audio plane, a text plane and a data plane on two GPU machines, and a tenant platform on a third">'
       + "".join(out) + "</svg>")
open(sys.argv[1], "w").write(svg)
print("written", len(svg), "bytes")
