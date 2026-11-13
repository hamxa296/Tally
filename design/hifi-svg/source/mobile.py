from lib import *

W = 350  # content width
X = 20


def phone(name):
    s = Svg(390, 844, name, radius=40)
    status(s)
    return s


# ---------- 04 Can I afford it ----------
s = phone('04 Can I afford it')
y = header(s, 56, 'Can I afford it?', 'Quick check. Nothing moves.', back=True)
y = label(s, X, y, 'How much?')
y = field(s, X, y, W, 'PKR 3,500', big=True) + 18
y = label(s, X, y, 'From which pot?')
y = picker(s, X, y, W, lambda a, b: swatch(s, a, b, 'mess', 40), 'Mess', 'PKR 12,000 right now') + 18
btn(s, X, y, W, 'Check'); y += 66
s.g('Result')
card(s, X, y, W, 138, name='Result card')
s.circle(X + 38, y + 38, 22, 'psoft'); s.icon('check', X + 27, y + 27, 22, 'primary')
s.text(X + 72, y + 18, 'Yes, it fits', 20, 800, 'primary')
s.text(X + 72, y + 44, 'Mess goes from PKR 12,000 to PKR 8,500', 12, 400, 'muted')
tw_ = W - 36
s.rect(X + 18, y + 80, tw_, 10, 'bg', rx=5)
s.rect(X + 18, y + 80, tw_ * 0.80, 10, 'mess', rx=5, op=0.3)
s.rect(X + 18, y + 80, tw_ * 0.567, 10, 'mess', rx=5)
s.text(X + 18, y + 102, 'After: PKR 8,500', 12, 600)
s.text(X + W - 18, y + 102, 'Budget: PKR 15,000', 12, 400, 'muted', anchor='end')
s.end(); y += 154
s.g('Free money')
card(s, X, y, W, 64, 'psoft', None, rx=16)
s.icon('lock', X + 16, y + 23, 18, 'primary')
s.text(X + 46, y + 13, 'Free outside protected pots', 13, 500, 'primary')
s.text(X + 46, y + 33, 'PKR 28,250', 16, 700, 'primary')
s.end()
tabbar(s, 'Home'); s.save('out/04-can-i-afford-it.svg')

# ---------- 05 Check balance ----------
s = phone('05 Check balance')
y = header(s, 56, 'Check balance', 'Make sure Tally matches your bank', back=True)
y = picker(s, X, y, W, lambda a, b: avatar(s, a, b, 'M', 'psoft', 'primary'), 'Meezan Bank',
           '..1234 · Tally shows PKR 30,100') + 18
y = label(s, X, y, 'What does your bank app show?')
y = field(s, X, y, W, 'PKR 29,750', big=True) + 18
y = label(s, X, y, 'When did you check?')
y = field(s, X, y, W, 'Today, 2:00 pm', icon='calendar') + 18
s.g('Comparison')
card(s, X, y, W, 164, rx=20)
s.text(X + 18, y + 18, 'Tally shows', 14, 500, 'muted'); s.text(X + W - 18, y + 18, 'PKR 30,100', 14, 600, anchor='end')
s.text(X + 18, y + 46, 'Bank app shows', 14, 500, 'muted'); s.text(X + W - 18, y + 46, 'PKR 29,750', 14, 600, anchor='end')
divider(s, X + 18, y + 78, W - 36)
s.text(X + 18, y + 96, 'Difference', 15, 700)
chip(s, X + W - 18, y + 93, 'PKR 350 less in bank', 'red', anchor='end')
s.lines(X + 18, y + 130, "Usually a bank fee or a cash spend that wasn't logged.", W - 36, 12)
s.end(); y += 180
btn(s, X, y, W, 'Record PKR 350 adjustment'); y += 58
btn(s, X, y, W, 'Look into it first', 'secondary')
tabbar(s, 'Accounts'); s.save('out/05-check-balance.svg')

# ---------- 06 Email forwarding ----------
s = phone('06 Email forwarding')
y = header(s, 56, 'Email forwarding', 'Settings', back=True)


def step(y, n, state, title, h):
    s.g(f'Step {n}')
    card(s, X, y, W, h, stroke='primary' if state == 'active' else 'line', sw=2 if state == 'active' else 1)
    cx, cy = X + 30, y + 30
    if state == 'done':
        s.circle(cx, cy, 14, 'primary'); s.icon('check', cx - 8, cy - 8, 16, 'onp')
    elif state == 'active':
        s.circle(cx, cy, 14, 'primary'); s.text(cx, cy - 7, str(n), 13, 700, 'onp', anchor='middle')
    else:
        s.circle(cx, cy, 14, 'bg'); s.text(cx, cy - 7, str(n), 13, 700, 'muted', anchor='middle')
    s.text(X + 56, y + 21, title, 15, 700, 'muted' if state == 'todo' else 'ink')


step(y, 1, 'done', 'Copy your Tally address', 112)
chip(s, X + W - 16, y + 17, 'Done', 'green', anchor='end')
s.rect(X + 16, y + 56, W - 32, 44, 'bg', rx=12)
s.text(X + 30, y + 70, 'u7k2-x9q4-m3pd@in.tally.app', 13, 600)
s.rect(X + W - 60, y + 60, 36, 36, 'surface', rx=10); s.icon('copy', X + W - 51, y + 69, 18)
s.end(); y += 124
step(y, 2, 'active', 'Add a Gmail filter', 222)
cx = X + 16
for lab, tone in (('Meezan', 'dark'), ('NayaPay', 'neutral'), ('Askari', 'neutral')):
    cx += chip(s, cx, y + 56, lab, tone) + 8
s.rect(X + 16, y + 94, W - 32, 60, 'ink', rx=12)
s.text(X + 30, y + 106, 'from:(meezan alert address)', 12, 400, 'onp', mono=True)
s.text(X + 30, y + 126, '-OTP -PIN -password', 12, 400, 'onp', mono=True)
btn(s, X + 16, y + 164, W - 32, 'Copy Meezan filter', 'soft', 'copy', h=44)
s.end(); y += 234
step(y, 3, 'todo', 'Confirm in Gmail', 84)
chip(s, X + W - 16, y + 17, 'Waiting', 'neutral', anchor='end')
s.text(X + 56, y + 50, "Gmail's confirmation code will show up here.", 12, 400, 'muted')
s.end(); y += 96
s.g('Privacy note')
card(s, X, y, W, 74, 'psoft', None, rx=16)
s.icon('lock', X + 16, y + 16, 20, 'primary')
s.text(X + 46, y + 14, 'We never keep OTP or password emails', 14, 700, 'primary')
s.lines(X + 46, y + 36, "They're thrown away unread, before anything is saved.", W - 62, 12, 400, 'primary')
s.end()
tabbar(s, 'More'); s.save('out/06-email-forwarding.svg')

# ---------- 07 Sign in ----------
s = phone('07 Sign in')
s.rect(163, 118, 64, 64, 'primary', rx=20)
s.text(195, 131, 'T', 32, 800, 'onp', anchor='middle')
s.text(195, 202, 'Tally', 30, 800, anchor='middle')
s.text(195, 244, 'Know where every rupee goes.', 15, 500, 'muted', anchor='middle')
y = 300
y = label(s, X, y, 'Email')
y = field(s, X, y, W, 'you@giki.edu.pk', icon='mail') + 16
y = label(s, X, y, 'Password')
field(s, X, y, W, '••••••••••', icon='lock'); s.icon('eye', X + W - 36, y + 16, 18, 'muted'); y += 50 + 24
btn(s, X, y, W, 'Log in', h=52); y += 76
divider(s, X, y + 9, 110); divider(s, X + W - 110, y + 9, 110)
s.text(195, y, 'New to Tally?', 13, 500, 'muted', anchor='middle'); y += 36
btn(s, X, y, W, 'Create an account', 'secondary', h=52)
s.g('Trust note')
s.icon('lock', 92, 760, 16, 'muted')
s.text(114, 760, 'We never ask for your bank password.', 12, 500, 'muted')
s.end()
s.save('out/07-sign-in.svg')

# ---------- 08 Accounts ----------
s = phone('08 Accounts')
y = header(s, 56, 'Accounts', 'PKR 48,250 across 3', right='plus')
s.g('Account list')
card(s, X, y, W, 196)
yy = y + 10
for i, (ini, nm, sub, amt, bg, fg) in enumerate([
        ('M', 'Meezan Bank', '..1234 · checked 3 days ago', 'PKR 30,100', 'psoft', 'primary'),
        ('N', 'NayaPay', '..5678 · checked today', 'PKR 15,650', 'asoft', 'accent'),
        ('C', 'Cash', 'Added by hand', 'PKR 2,500', 'bg', 'muted')]):
    acct_row(s, X + 14, yy, W - 28, ini, nm, sub, amt, bg, fg, chevron=True)
    yy += 60
    if i < 2:
        divider(s, X + 66, yy - 4, W - 80)
s.end(); y += 212
s.text(X, y, 'How money gets in', 17, 700); y += 32
s.g('Email alerts status')
card(s, X, y, W, 76)
tile(s, X + 16, y + 18, 'mail', 'psoft', 'primary')
s.text(X + 68, y + 18, 'Bank alert emails', 15, 600)
s.text(X + 68, y + 39, 'Last alert 2 hours ago', 12, 400, 'muted')
chip(s, X + W - 16, y + 25, 'Working', 'green', anchor='end')
s.end(); y += 88
s.g('CSV import')
card(s, X, y, W, 76)
tile(s, X + 16, y + 18, 'download', 'bg', 'ink')
s.text(X + 68, y + 18, 'Import a statement', 15, 600)
s.text(X + 68, y + 39, 'CSV from your bank, any time', 12, 400, 'muted')
s.icon('right', X + W - 34, y + 29, 18, 'muted')
s.end(); y += 92
btn(s, X, y, W, 'Check a balance', 'secondary', 'scale')
tabbar(s, 'Accounts'); s.save('out/08-accounts.svg')

# ---------- 09 More ----------
s = phone('09 More and settings')
y = header(s, 56, 'More')
s.g('Profile')
card(s, X, y, W, 72)
avatar(s, X + 16, y + 16, 'TU', 'psoft', 'primary')
s.text(X + 68, y + 17, 'Test User', 15, 600)
s.text(X + 68, y + 38, 'test.user@giki.edu.pk', 12, 400, 'muted')
s.icon('right', X + W - 34, y + 27, 18, 'muted')
s.end(); y += 88


def group(y, title, rows):
    s.text(X + 4, y, title, 13, 600, 'muted'); y += 24
    h = len(rows) * 56
    s.g(title)
    card(s, X, y, W, h)
    for i, (ic, lab, right, color) in enumerate(rows):
        ry = y + i * 56
        tile(s, X + 14, ry + 10, ic, 'dsoft' if color == 'danger' else 'bg', color, 36, 18, 10)
        s.text(X + 62, ry + 19, lab, 15, 600, color)
        if right == 'toggle':
            s.rect(X + W - 62, ry + 16, 46, 26, 'primary', rx=13); s.circle(X + W - 29, ry + 29, 10, 'onp')
        elif right:
            chip(s, X + W - 40, ry + 15, right, 'green' if right == 'On' else 'neutral', anchor='end')
            s.icon('right', X + W - 34, ry + 19, 18, 'muted')
        elif color != 'danger':
            s.icon('right', X + W - 34, ry + 19, 18, 'muted')
        if i < len(rows) - 1:
            divider(s, X + 62, ry + 56, W - 76)
    s.end()
    return y + h + 20


y = group(y, 'Money', [('list', 'Transactions', None, 'ink'), ('rule', 'Rules', '4 rules', 'ink'),
                       ('chart', 'Summaries', None, 'ink')])
y = group(y, 'Setup', [('mail', 'Email forwarding', 'On', 'ink'), ('sparkles', 'Smart suggestions', 'toggle', 'ink')])
y = group(y, 'Account', [('logout', 'Log out', None, 'ink'), ('trash', 'Delete my data', None, 'danger')])
tabbar(s, 'More'); s.save('out/09-more-settings.svg')

# ---------- 10 Review: all caught up ----------
s = phone('10 Review all caught up')
y = header(s, 56, 'Review', 'Nothing waiting')
s.g('Empty state')
s.circle(195, y + 90, 60, 'psoft')
s.icon('check', 171, y + 66, 48, 'primary', sw=2)
s.text(195, y + 172, 'All caught up', 24, 800, anchor='middle')
s.text(195, y + 210, 'Every transaction is in a pot.', 14, 400, 'muted', anchor='middle')
s.text(195, y + 230, 'New bank alerts show up here within a minute.', 14, 400, 'muted', anchor='middle')
s.end(); y += 272
btn(s, X + 40, y, W - 80, "See this month's spending", 'soft', 'chart'); y += 76
s.text(X, y, 'Recently sorted', 17, 700); y += 32
s.g('Recently sorted')
card(s, X, y, W, 146)
tx_row(s, X + 16, y + 16, W - 32, lambda a, b: avatar(s, a, b, 'AS', 'mess', 'onp'), 'Ali Store', 'Food · Mess pot', '-PKR 450')
divider(s, X + 68, y + 72, W - 84)
tx_row(s, X + 16, y + 88, W - 32, lambda a, b: tile(s, a, b, 'transfer', 'bg', 'ink', 40, 20, 20),
       'Bilal (roommate)', 'Loan given · confirmed', '-PKR 2,000')
s.end()
tabbar(s, 'Review'); s.save('out/10-review-all-caught-up.svg')
print('mobile ok')
