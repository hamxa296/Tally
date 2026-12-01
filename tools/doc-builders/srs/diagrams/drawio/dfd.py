"""Turn the Graphviz DFD sources (dfd0.dot, dfd1.dot) into editable draw.io files.
Graphviz does the layout; every node and arrow becomes a normal draw.io shape/edge, so the
result opens and edits in app.diagrams.net. usage: python3 dfd.py <dot_dir> <out_dir>"""
import json, subprocess, sys, re
from dio import Diagram

S = 1.3   # points -> pixels


def convert(dot_path, name, out_path):
    g = json.loads(subprocess.check_output(["dot", "-Tjson", dot_path]))
    x0, y0, x1, y1 = [float(v) for v in g["bb"].split(",")]
    H = y1
    d = Diagram(name, int((x1 + 40) * S), int((y1 + 40) * S))
    ids = {}
    for o in g.get("objects", []):
        if "pos" not in o:
            continue
        cx, cy = [float(v) for v in o["pos"].split(",")]
        w, h = float(o["width"]) * 72 * S, float(o["height"]) * 72 * S
        x, y = cx * S - w / 2 + 20, (H - cy) * S - h / 2 + 20
        fill = o.get("fillcolor", "#ffffff")
        shape = o.get("shape", "ellipse")
        label = o.get("label", "")
        if shape == "record":
            code, text = [t.strip() for t in label.split("|")]
            lab, style = f"{code}   {text}", f"shape=partialRectangle;left=0;right=0;whiteSpace=wrap;html=1;fillColor={fill};strokeColor=#000000;fontSize=11;"
        elif shape == "circle":
            lab = label.replace("\\n", "<br>")
            style = f"ellipse;whiteSpace=wrap;html=1;fillColor={fill};strokeColor=#000000;fontSize=11;"
        else:
            lab = label.replace("\\n", "<br>")
            dash = "dashed=1;" if "dashed" in o.get("style", "") else ""
            style = f"{dash}rounded=0;whiteSpace=wrap;html=1;fillColor={fill};strokeColor=#000000;fontSize=11;"
        ids[o["_gvid"]] = d.vertex(lab, round(x), round(y), round(w), round(h), style)
    names = {o["_gvid"]: o["name"] for o in g["objects"] if "pos" in o}
    for e in g.get("edges", []):
        pts = []
        for op in e.get("_draw_", []):
            if op.get("op") == "b":
                pts = [(p[0], p[1]) for p in op["points"]]
        way = [(round(px * S + 20), round((H - py) * S + 20)) for px, py in pts[3:-1:3]] if pts else []
        label = e.get("label", "").replace("\\n", "<br>")
        d.edge(ids[e["tail"]], ids[e["head"]],
               "endArrow=block;endFill=1;html=1;rounded=0;strokeColor=#444444;fontSize=10;labelBackgroundColor=#ffffff;",
               label=label, points=way)
    d.save(out_path)


if __name__ == "__main__":
    src, out = sys.argv[1], sys.argv[2]
    convert(f"{src}/dfd0.dot", "DFD Level 0 Context", f"{out}/14-dfd-context-level0.drawio")
    convert(f"{src}/dfd1.dot", "DFD Level 1", f"{out}/15-dfd-level1.drawio")
    # Level 2 (SE week 9-10): processes 2.0, 3.0, 4.0 and 6.0 broken into x.1, x.2, ...
    for n, slug in (("2", "verify-email"), ("3", "parse-alert"), ("4", "post-to-ledger"), ("6", "review-correct")):
        convert(f"{src}/dfd2-{n}.dot", f"DFD Level 2 Process {n}.0", f"{out}/{19 + int(n) if n != '6' else 24}-dfd-level2-{slug}.drawio")
