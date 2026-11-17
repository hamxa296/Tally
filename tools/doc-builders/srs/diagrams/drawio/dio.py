"""Tiny helper for writing draw.io (.drawio) files with exact layout control.

Every helper returns the cell id so later edges can reference it. Coordinates are
absolute pixels; the result opens and stays fully editable in draw.io.
"""
from xml.sax.saxutils import escape

FILL = "#FCF3E3"      # beige, like the course's ATM examples
LINE = "#000000"
FONT = "fontFamily=Helvetica;fontSize=11;"


class Diagram:
    def __init__(self, name, page_w=1200, page_h=900):
        self.name, self.page_w, self.page_h = name, page_w, page_h
        self.cells, self.n = [], 2

    def _id(self):
        self.n += 1
        return f"c{self.n}"

    # ---------------------------------------------------------------- raw cells
    def vertex(self, label, x, y, w, h, style, parent="1"):
        i = self._id()
        self.cells.append(
            f'<mxCell id="{i}" value="{escape(label, {chr(34): "&quot;"})}" style="{style}{FONT}" vertex="1" parent="{parent}">'
            f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
        return i

    def edge(self, src, tgt, style, label="", points=None, src_pt=None, tgt_pt=None, labels=()):
        """Edge between cells (src/tgt ids) or free points (src_pt/tgt_pt)."""
        i = self._id()
        attrs = f' source="{src}"' if src else ""
        attrs += f' target="{tgt}"' if tgt else ""
        geo = '<mxGeometry relative="1" as="geometry">'
        if src_pt:
            geo += f'<mxPoint x="{src_pt[0]}" y="{src_pt[1]}" as="sourcePoint"/>'
        if tgt_pt:
            geo += f'<mxPoint x="{tgt_pt[0]}" y="{tgt_pt[1]}" as="targetPoint"/>'
        if points:
            geo += '<Array as="points">' + "".join(f'<mxPoint x="{px}" y="{py}"/>' for px, py in points) + "</Array>"
        geo += "</mxGeometry>"
        self.cells.append(f'<mxCell id="{i}" value="{escape(label, {chr(34): "&quot;"})}" style="{style}{FONT}" '
                          f'edge="1" parent="1"{attrs}>{geo}</mxCell>')
        # end labels, e.g. multiplicities: (position -1 = source end, 1 = target end, text, dx, dy)
        for pos, text, dx, dy in labels:
            j = self._id()
            self.cells.append(
                f'<mxCell id="{j}" value="{escape(text)}" style="edgeLabel;resizable=0;html=1;align=center;'
                f'verticalAlign=middle;labelBackgroundColor=#ffffff;{FONT}" connectable="0" vertex="1" parent="{i}">'
                f'<mxGeometry x="{pos}" relative="1" as="geometry"><mxPoint x="{dx}" y="{dy}" as="offset"/></mxGeometry></mxCell>')
        return i

    def text(self, label, x, y, w=120, h=20, align="center", extra=""):
        return self.vertex(label, x, y, w, h, f"text;html=1;strokeColor=none;fillColor=none;align={align};"
                                              f"verticalAlign=middle;whiteSpace=wrap;{extra}")

    # ---------------------------------------------------------------- UML pieces
    def frame(self, label, x, y, w, h, tab_w=200):
        return self.vertex(label, x, y, w, h, f"shape=umlFrame;whiteSpace=wrap;html=1;width={tab_w};height=24;"
                                              "boundedLbl=1;verticalAlign=middle;align=left;spacingLeft=6;fontStyle=1;"
                                              "fillColor=none;")

    def actor(self, label, x, y):
        return self.vertex(label, x, y, 30, 60, "shape=umlActor;verticalLabelPosition=bottom;verticalAlign=top;"
                                                "html=1;outlineConnect=0;fillColor=#ffffff;strokeColor=#000000;")

    def usecase(self, label, x, y, w=170, h=56):
        return self.vertex(label, x, y, w, h, f"ellipse;whiteSpace=wrap;html=1;fillColor={FILL};strokeColor={LINE};")

    def box(self, label, x, y, w, h, extra=""):
        return self.vertex(label, x, y, w, h, f"rounded=0;whiteSpace=wrap;html=1;fillColor=#ffffff;"
                                              f"strokeColor={LINE};{extra}")

    def lifeline(self, label, x, y, w, h):
        return self.vertex(label, x, y, w, h, "shape=umlLifeline;perimeter=lifelinePerimeter;whiteSpace=wrap;html=1;"
                                              "container=0;collapsible=0;recursiveResize=0;outlineConnect=0;size=40;"
                                              "fontStyle=1;fillColor=#ffffff;strokeColor=#000000;")

    def activation(self, cx, y1, y2):
        return self.vertex("", cx - 5, y1, 10, y2 - y1, "html=1;points=[];perimeter=orthogonalPerimeter;"
                                                        "outlineConnect=0;fillColor=#ffffff;strokeColor=#000000;")

    def msg(self, x1, x2, y, label, dashed=False, kind=None):
        """kind: 's' synchronous call (filled head), 'a' asynchronous message (open head),
        'r' return (dashed, open head). `dashed=True` is the old spelling of 'r'."""
        kind = kind or ("r" if dashed else "s")
        style = {
            "s": "html=1;verticalAlign=bottom;endArrow=block;endFill=1;rounded=0;",
            "a": "html=1;verticalAlign=bottom;endArrow=open;endFill=0;endSize=10;rounded=0;",
            "r": "html=1;verticalAlign=bottom;endArrow=open;dashed=1;endSize=8;rounded=0;",
        }[kind]
        return self.edge(None, None, style, label, src_pt=(x1, y), tgt_pt=(x2, y))

    def self_msg(self, x, y, label, depth=34, h=22):
        return self.edge(None, None, "html=1;align=left;spacingLeft=4;verticalAlign=middle;endArrow=block;endFill=1;"
                                     "rounded=0;edgeStyle=orthogonalEdgeStyle;", label,
                         src_pt=(x, y), tgt_pt=(x, y + h), points=[(x + depth, y), (x + depth, y + h)])

    def uml_class(self, name, attrs, ops, x, y, w=190, stereotype=None):
        title = (f"«{stereotype}»<br>" if stereotype else "") + f"<b>{escape(name)}</b>"
        head = 40 if stereotype else 26
        a_h, o_h = max(1, len(attrs)) * 16 + 8, max(1, len(ops)) * 16 + 8
        cid = self.vertex(title, x, y, w, head + a_h + o_h,
                          f"swimlane;fontStyle=0;align=center;verticalAlign=top;horizontal=1;startSize={head};"
                          "collapsible=0;html=1;fillColor=#ffffff;strokeColor=#000000;swimlaneFillColor=#ffffff;"
                          "container=1;")
        txt = "text;strokeColor=none;fillColor=none;align=left;verticalAlign=top;spacingLeft=6;spacingTop=2;html=1;"
        self.vertex("<br>".join(escape(a) for a in attrs), 0, head, w, a_h, txt, parent=cid)
        self.vertex("", 0, head + a_h, w, 1, "line;strokeWidth=1;fillColor=none;html=1;", parent=cid)
        self.vertex("<br>".join(escape(o) for o in ops), 0, head + a_h, w, o_h, txt, parent=cid)
        return cid

    # ---------------------------------------------------------------- state / activity
    def start(self, x, y):
        return self.vertex("", x, y, 22, 22, "ellipse;html=1;fillColor=#000000;strokeColor=#000000;")

    def final(self, x, y):
        return self.vertex("", x, y, 26, 26, "ellipse;html=1;shape=endState;fillColor=#000000;strokeColor=#000000;")

    def state(self, label, x, y, w=150, h=36):
        return self.vertex(label, x, y, w, h, "rounded=1;whiteSpace=wrap;html=1;arcSize=30;fontStyle=1;"
                                              "fillColor=#ffffff;strokeColor=#000000;")

    def action(self, label, x, y, w=130, h=44):
        return self.vertex(label, x, y, w, h, f"rounded=1;whiteSpace=wrap;html=1;arcSize=35;fontStyle=1;"
                                              f"fillColor={FILL};strokeColor={LINE};")

    def decision(self, x, y, label=""):
        return self.vertex(label, x, y, 34, 34, "rhombus;html=1;fillColor=#FCF3E3;strokeColor=#000000;"
                                                "labelPosition=left;verticalLabelPosition=top;align=right;"
                                                "verticalAlign=bottom;")

    def bar(self, x, y, w=120):
        return self.vertex("", x, y, w, 6, "rounded=0;html=1;fillColor=#333333;strokeColor=#333333;")

    def lane(self, label, x, y, w, h):
        return self.vertex(label, x, y, w, h, "swimlane;html=1;startSize=26;fillColor=none;strokeColor=#000000;"
                                              "fontStyle=1;collapsible=0;container=0;")

    def flow(self, a, b, label="", points=None, exit=None, entry=None):
        style = "edgeStyle=orthogonalEdgeStyle;html=1;endArrow=open;endSize=9;rounded=0;labelBackgroundColor=#ffffff;"
        if exit:
            style += f"exitX={exit[0]};exitY={exit[1]};exitDx=0;exitDy=0;"
        if entry:
            style += f"entryX={entry[0]};entryY={entry[1]};entryDx=0;entryDy=0;"
        return self.edge(a, b, style, label, points=points)

    # ---------------------------------------------------------------- output
    def xml(self):
        body = "".join(self.cells)
        return ('<mxfile host="tally-generator" type="device">'
                f'<diagram id="{self.name}" name="{escape(self.name)}">'
                f'<mxGraphModel dx="1200" dy="900" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" '
                f'arrows="1" fold="1" page="1" pageScale="1" pageWidth="{self.page_w}" pageHeight="{self.page_h}" '
                f'math="0" shadow="0"><root><mxCell id="0"/><mxCell id="1" parent="0"/>{body}</root>'
                '</mxGraphModel></diagram></mxfile>')

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.xml())
