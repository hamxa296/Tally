"""Tiny SVG builder for Tally hi-fi screens (imports into Figma as editable layers)."""
from fontTools.ttLib import TTFont
from xml.sax.saxutils import escape

FD = 'node_modules/@fontsource/'
_fonts = {}
for w in (400, 500, 600, 700, 800):
    f = TTFont(f'{FD}plus-jakarta-sans/files/plus-jakarta-sans-latin-{w}-normal.woff2')
    _fonts[w] = (f.getBestCmap(), f['hmtx'], f['head'].unitsPerEm)
_mono = TTFont(f'{FD}jetbrains-mono/files/jetbrains-mono-latin-400-normal.woff2')
_fonts['mono'] = (_mono.getBestCmap(), _mono['hmtx'], _mono['head'].unitsPerEm)


def tw(s, size, weight=500):
    cmap, hmtx, upm = _fonts[weight]
    return sum(hmtx[cmap.get(ord(c), cmap[ord('n')])][0] for c in s) * size / upm


C = dict(bg='#F5F4EF', surface='#FFFFFF', ink='#16201C', muted='#5F6964', line='#E4E2DA',
         primary='#1E5C45', psoft='#E3EFE8', onp='#FFFFFF', accent='#9A5F08', asoft='#FBF0DC',
         danger='#B03A27', dsoft='#F8E4DF', mess='#E07A5F', transport='#3D7EA6', savings='#E8A33D',
         unalloc='#1E5C45', books='#7A5CC2', pending='#9AA19C')

ICONS = {
    'home': '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
    'inbox': '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
    'pots': '<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 17 10 5 10-5"/><path d="m2 12 10 5 10-5"/>',
    'wallet': '<path d="M3 7a2 2 0 0 1 2-2h13v4"/><rect x="3" y="7" width="18" height="13" rx="2"/><circle cx="16" cy="13.5" r="1.5"/>',
    'more': '<circle cx="5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="19" cy="12" r="1.2"/>',
    'lock': '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    'sparkle': '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>',
    'alert': '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
    'arrow': '<path d="M5 12h14M13 6l6 6-6 6"/>',
    'back': '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    'copy': '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/>',
    'search': '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
    'bell': '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.9 1.9 0 0 0 3.4 0"/>',
    'check': '<path d="M20 6 9 17l-5-5"/>',
    'transfer': '<path d="M7 7h13l-4-4M17 17H4l4 4"/>',
    'mail': '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-10 6L2 7"/>',
    'scale': '<path d="M12 3v18M5 21h14M3 7h18M6 7l-3 7a3 3 0 0 0 6 0zM18 7l-3 7a3 3 0 0 0 6 0z"/>',
    'chevron': '<path d="m6 9 6 6 6-6"/>',
    'right': '<path d="m9 6 6 6-6 6"/>',
    'plus': '<path d="M12 5v14M5 12h14"/>',
    'settings': '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.9 4.9 7 7M17 17l2.1 2.1M2 12h3M19 12h3M4.9 19.1 7 17M17 7l2.1-2.1"/>',
    'list': '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
    'chart': '<path d="M3 3v18h18"/><path d="M7 15l4-4 3 3 6-6"/>',
    'eye': '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    'sparkles': '<path d="M12 3l1.8 4.6L18.5 9l-4.7 1.6L12 15l-1.8-4.4L5.5 9l4.7-1.4z"/><path d="M19 15l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z"/>',
    'download': '<path d="M12 3v12M7 10l5 5 5-5M5 21h14"/>',
    'trash': '<path d="M3 6h18M8 6V4h8v2M6 6l1 15h10l1-15"/>',
    'logout': '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
    'filter': '<path d="M3 5h18M6 12h12M10 19h4"/>',
    'calendar': '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    'rule': '<path d="M4 6h16M4 12h10M4 18h6"/><path d="m17 15 2 2 3-4"/>',
}


class Svg:
    def __init__(self, w, h, name, bg='bg', radius=0):
        self.w, self.h, self.name, self.out = w, h, name, []
        self.rect(0, 0, w, h, bg, rx=radius, id='Background')

    def add(self, s):
        self.out.append(s)

    def g(self, name):
        self.out.append(f'<g id="{escape(name)}">')
        return self

    def end(self):
        self.out.append('</g>')

    def rect(self, x, y, w, h, fill, rx=0, stroke=None, sw=1, op=None, id=None, dash=None):
        f = C.get(fill, fill) if fill else 'none'
        a = f' rx="{rx}"' if rx else ''
        if stroke:
            a += f' stroke="{C.get(stroke, stroke)}" stroke-width="{sw}"'
        if op is not None:
            a += f' fill-opacity="{op}"'
        if dash:
            a += f' stroke-dasharray="{dash}"'
        if id:
            a += f' id="{escape(id)}"'
        self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{f}"{a}/>')

    def circle(self, cx, cy, r, fill, stroke=None, sw=1):
        a = f' stroke="{C.get(stroke, stroke)}" stroke-width="{sw}"' if stroke else ''
        self.add(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{C.get(fill, fill)}"{a}/>')

    def text(self, x, y, s, size=14, weight=500, color='ink', anchor='start', op=None, mono=False):
        """y = top of the text line box."""
        fam = 'JetBrains Mono' if mono else 'Plus Jakarta Sans'
        base = y + size * 0.86
        a = f' fill-opacity="{op}"' if op is not None else ''
        an = f' text-anchor="{anchor}"' if anchor != 'start' else ''
        self.add(f'<text x="{x:.1f}" y="{base:.1f}" font-family="{fam}" font-size="{size}" '
                 f'font-weight="{weight}" fill="{C.get(color, color)}"{an}{a}>{escape(s)}</text>')
        return tw(s, size, 'mono' if mono else weight)

    def lines(self, x, y, txt, width, size=13, weight=400, color='muted', lh=1.45):
        words, line, ys = txt.split(), '', y
        for w in words:
            t = (line + ' ' + w).strip()
            if tw(t, size, weight) > width and line:
                self.text(x, ys, line, size, weight, color)
                ys += size * lh
                line = w
            else:
                line = t
        if line:
            self.text(x, ys, line, size, weight, color)
            ys += size * lh
        return ys

    def icon(self, name, x, y, size=20, color='ink', sw=1.8):
        k = size / 24
        self.add(f'<g transform="translate({x:.1f} {y:.1f}) scale({k:.4f})" fill="none" '
                 f'stroke="{C.get(color, color)}" stroke-width="{sw}" stroke-linecap="round" '
                 f'stroke-linejoin="round">{ICONS[name]}</g>')

    def save(self, path):
        body = '\n'.join(self.out)
        open(path, 'w').write(f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                              f'viewBox="0 0 {self.w} {self.h}">\n<g id="{escape(self.name)}">\n{body}\n</g>\n</svg>\n')


# ---------- components ----------
def btn(s, x, y, w, label, v='primary', icon=None, h=48):
    bg, fg, st = {'primary': ('primary', 'onp', None), 'secondary': ('surface', 'ink', 'line'),
                  'soft': ('psoft', 'primary', None), 'warning': ('accent', 'onp', None),
                  'danger': ('dsoft', 'danger', None)}[v]
    s.g(f'Button / {label}')
    s.rect(x, y, w, h, bg, rx=12, stroke=st)
    t = tw(label, 15, 600)
    total = t + (26 if icon else 0)
    sx = x + (w - total) / 2
    if icon:
        s.icon(icon, sx, y + (h - 18) / 2, 18, fg)
        sx += 26
    s.text(sx, y + (h - 15) / 2 - 1, label, 15, 600, fg)
    s.end()


def chip(s, x, y, label, tone='green', anchor='start'):
    bg, fg = {'green': ('psoft', 'primary'), 'amber': ('asoft', 'accent'), 'red': ('dsoft', 'danger'),
              'neutral': ('surface', 'muted'), 'dark': ('primary', 'onp')}[tone]
    w = tw(label, 12, 600) + 20
    if anchor == 'end':
        x -= w
    s.g(f'Chip / {label}')
    s.rect(x, y, w, 26, bg, rx=13, stroke='line' if tone == 'neutral' else None)
    s.text(x + 10, y + 6, label, 12, 600, fg)
    s.end()
    return w


def card(s, x, y, w, h, bg='surface', stroke='line', rx=18, name='Card', sw=1):
    s.rect(x, y, w, h, bg, rx=rx, stroke=stroke, sw=sw, id=name)


def tile(s, x, y, ic, bg, fg, size=40, isz=20, rx=12):
    s.rect(x, y, size, size, bg, rx=rx)
    s.icon(ic, x + (size - isz) / 2, y + (size - isz) / 2, isz, fg)


def avatar(s, x, y, txt, bg, fg, size=40):
    s.circle(x + size / 2, y + size / 2, size / 2, bg)
    s.text(x + size / 2, y + size / 2 - size * 0.18, txt, round(size * 0.36), 700, fg, anchor='middle')


def swatch(s, x, y, color, size=32):
    s.rect(x, y, size, size, color, rx=size * 0.3)


def divider(s, x, y, w):
    s.rect(x, y, w, 1, 'line')


def status(s):
    s.text(32, 16, '9:41', 15, 600)


def header(s, y, title, sub=None, back=False, right=None):
    x = 20
    if back:
        s.g('Back')
        s.circle(42, y + 22, 22, 'surface', stroke='line')
        s.icon('back', 32, y + 12, 20, 'ink')
        s.end()
        x = 76
    if sub:
        s.text(x, y, sub, 13, 500, 'muted')
        s.text(x, y + 18, title, 26, 800)
    else:
        s.text(x, y + 6, title, 26, 800)
    if right:
        s.circle(370 - 22 + 0, y + 22, 22, 'surface', stroke='line')
        s.icon(right, 338, y + 12, 20)
    return y + 64


def label(s, x, y, txt):
    s.text(x, y, txt, 13, 600, 'muted')
    return y + 24


def field(s, x, y, w, val, big=False, h=None, icon=None):
    h = h or (60 if big else 50)
    s.rect(x, y, w, h, 'surface', rx=14, stroke='primary' if big else 'line', sw=2 if big else 1)
    tx = x + 16
    if icon:
        s.icon(icon, tx, y + (h - 18) / 2, 18, 'muted')
        tx += 28
    sz = 24 if big else 15
    s.text(tx, y + (h - sz) / 2 - 1, val, sz, 800 if big else 500)
    return y + h


def picker(s, x, y, w, lead, title, sub):
    s.g(f'Picker / {title}')
    s.rect(x, y, w, 64, 'surface', rx=16, stroke='line')
    lead(x + 14, y + 12)
    s.text(x + 66, y + 14, title, 15, 600)
    s.text(x + 66, y + 35, sub, 12, 400, 'muted')
    s.icon('chevron', x + w - 32, y + 23, 18, 'muted')
    s.end()
    return y + 64


def tabbar(s, active):
    s.g('Tab bar')
    s.rect(0, 760, 390, 84, 'surface')
    s.rect(0, 760, 390, 1, 'line')
    items = [('Home', 'home'), ('Review', 'inbox'), ('Pots', 'pots'), ('Accounts', 'wallet'), ('More', 'more')]
    cw = (390 - 16) / 5
    for i, (lab, ic) in enumerate(items):
        cx = 8 + cw * i + cw / 2
        col = 'primary' if lab == active else 'muted'
        s.icon(ic, cx - 11, 772, 22, col)
        s.text(cx, 798, lab, 12, 700 if lab == active else 500, col, anchor='middle')
    s.end()


def pot_row(s, x, y, w, name, sub, amt, color, frac, prot=False):
    s.g(f'Pot / {name}')
    s.rect(x, y, w, 80, 'surface', rx=16, stroke='line')
    swatch(s, x + 16, y + 14, color)
    nw = s.text(x + 60, y + 14, name, 15, 600)
    if prot:
        s.icon('lock', x + 66 + nw, y + 16, 14, 'accent')
    s.text(x + 60, y + 34, sub, 12, 400, 'muted')
    s.text(x + w - 16, y + 22, amt, 15, 700, anchor='end')
    s.rect(x + 16, y + 60, w - 32, 6, 'bg', rx=3)
    s.rect(x + 16, y + 60, max(6, (w - 32) * frac), 6, color, rx=3)
    s.end()


def acct_row(s, x, y, w, init, name, digits, amt, bg='psoft', fg='primary', chevron=False):
    s.g(f'Account / {name}')
    avatar(s, x, y + 8, init, bg, fg)
    s.text(x + 52, y + 9, name, 14, 600)
    s.text(x + 52, y + 29, digits, 12, 400, 'muted')
    s.text(x + w - (28 if chevron else 0), y + 17, amt, 14, 700, anchor='end')
    if chevron:
        s.icon('right', x + w - 18, y + 19, 18, 'muted')
    s.end()
    return y + 56


def tx_row(s, x, y, w, lead, name, meta, amt, amt_color='ink'):
    s.g(f'Transaction / {name}')
    lead(x, y)
    s.text(x + 52, y + 2, name, 15, 600)
    s.text(x + 52, y + 23, meta, 12, 400, 'muted')
    s.text(x + w, y + 11, amt, 15, 700, amt_color, anchor='end')
    s.end()


# ---------- desktop shell ----------
def sidebar(s, active, badge=3):
    s.g('Sidebar')
    s.rect(0, 0, 248, 900, 'surface')
    s.rect(247, 0, 1, 900, 'line')
    s.rect(24, 24, 32, 32, 'primary', rx=10)
    s.text(40, 30, 'T', 17, 800, 'onp', anchor='middle')
    s.text(66, 28, 'Tally', 20, 800)
    items = [('Home', 'home'), ('Review', 'inbox'), ('Pots', 'pots'), ('Accounts', 'wallet'),
             ('Transactions', 'list'), ('Summaries', 'chart'), ('Settings', 'settings')]
    y = 84
    for lab, ic in items:
        on = lab == active
        if on:
            s.rect(16, y, 216, 44, 'psoft', rx=10)
        s.icon(ic, 30, y + 12, 20, 'primary' if on else 'muted')
        s.text(62, y + 13, lab, 14, 700 if on else 500, 'primary' if on else 'ink')
        if lab == 'Review' and badge:
            s.rect(196, y + 12, 24, 20, 'accent', rx=10)
            s.text(208, y + 15, str(badge), 12, 700, 'onp', anchor='middle')
        y += 48
    avatar(s, 24, 840, 'TU', 'psoft', 'primary', 36)
    s.text(70, 840, 'Test User', 13, 600)
    s.text(70, 858, 'GIKI student', 12, 400, 'muted')
    s.end()


def page_head(s, title, sub, actions=()):
    s.text(284, 32, sub, 13, 500, 'muted')
    s.text(284, 52, title, 30, 800)
    x = 1404
    for lab, v, ic, w in reversed(actions):
        x -= w
        btn(s, x, 40, w, lab, v, ic, h=44)
        x -= 12
    s.g('Search')
    s.rect(x - 260, 40, 260, 44, 'surface', rx=12, stroke='line')
    s.icon('search', x - 246, 53, 18, 'muted')
    s.text(x - 218, 54, 'Search transactions', 13, 500, 'muted')
    s.end()
