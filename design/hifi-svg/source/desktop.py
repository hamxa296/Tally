from lib import *

MX, MW = 284, 1120   # main area


def desk(name, active):
    s = Svg(1440, 900, name, radius=16)
    sidebar(s, active)
    return s


def stat(s, x, y, w, lab, val, sub, ic, bg, fg):
    s.g(f'Stat / {lab}')
    card(s, x, y, w, 96)
    tile(s, x + 18, y + 18, ic, bg, fg)
    s.text(x + 70, y + 18, lab, 13, 500, 'muted')
    s.text(x + 70, y + 38, val, 22, 800)
    s.text(x + 70, y + 68, sub, 12, 400, 'muted')
    s.end()


# ---------- Desktop 03 Pots ----------
s = desk('Desktop 03 Pots', 'Pots')
page_head(s, 'Pots', 'PKR 48,250 across 5 pots', [('New pot', 'secondary', 'plus', 130), ('Move money', 'primary', 'transfer', 160)])
cw = (MW - 32) / 3
for i, a in enumerate([('In your pots', 'PKR 35,000', 'Mess, Transport, Savings', 'pots', 'psoft', 'primary'),
                       ('Ready to assign', 'PKR 12,000', 'Unallocated', 'plus', 'bg', 'ink'),
                       ('Protected', 'PKR 20,000', 'Asks before money leaves', 'lock', 'asoft', 'accent')]):
    stat(s, MX + i * (cw + 16), 116, cw, *a)


def pot_card(x, y, name, amt, sub, color, frac, foot, prot=False, system=False):
    s.g(f'Pot card / {name}')
    card(s, x, y, cw, 188, rx=20)
    swatch(s, x + 20, y + 20, color, 40)
    nw = s.text(x + 72, y + 22, name, 16, 700)
    if prot:
        s.icon('lock', x + 78 + nw, y + 24, 15, 'accent')
    s.text(x + 72, y + 43, 'System pot' if system else ('Protected' if prot else 'Spending pot'), 12, 400, 'muted')
    s.icon('more', x + cw - 40, y + 28, 20, 'muted')
    s.text(x + 20, y + 84, amt, 26, 800)
    s.text(x + 20, y + 118, sub, 12, 400, 'muted')
    s.rect(x + 20, y + 140, cw - 40, 8, 'bg', rx=4)
    s.rect(x + 20, y + 140, max(8, (cw - 40) * frac), 8, color, rx=4)
    s.text(x + 20, y + 160, foot, 12, 500, 'muted')
    s.end()


y = 236
s.text(MX, y, 'Your pots', 18, 700); y += 36
pot_card(MX, y, 'Mess', 'PKR 12,000', '80% of PKR 15,000 budget left', 'mess', 0.8, 'Spent PKR 3,000 this month · 2 rules')
pot_card(MX + cw + 16, y, 'Transport', 'PKR 3,000', '75% of PKR 4,000 budget left', 'transport', 0.75, 'Spent PKR 1,000 this month · 1 rule')
pot_card(MX + 2 * (cw + 16), y, 'Savings', 'PKR 20,000', '80% of PKR 25,000 goal', 'savings', 0.8, 'Added PKR 5,000 this month', prot=True)
y += 204
pot_card(MX, y, 'Pending', 'PKR 1,250', '3 transactions waiting for review', 'pending', 1, 'Clears when you review them', system=True)
pot_card(MX + cw + 16, y, 'Unallocated', 'PKR 12,000', 'Money not given a job yet', 'unalloc', 1, 'Move it into a pot any time', system=True)
s.g('New pot')
s.rect(MX + 2 * (cw + 16), y, cw, 188, 'bg', rx=20, stroke='#B9BDB5', sw=1.5, dash='6 5')
s.circle(MX + 2 * (cw + 16) + cw / 2, y + 74, 22, 'surface', stroke='line')
s.icon('plus', MX + 2 * (cw + 16) + cw / 2 - 10, y + 64, 20, 'primary')
s.text(MX + 2 * (cw + 16) + cw / 2, y + 110, 'New pot', 15, 700, 'primary', anchor='middle')
s.text(MX + 2 * (cw + 16) + cw / 2, y + 132, 'Books, Eid, trip home...', 12, 400, 'muted', anchor='middle')
s.end()
s.save('out/d03-pots.svg')

# ---------- Desktop 04 Accounts ----------
s = desk('Desktop 04 Accounts', 'Accounts')
page_head(s, 'Accounts', 'PKR 48,250 across 3 accounts', [('Import CSV', 'secondary', 'download', 150), ('Add account', 'primary', 'plus', 150)])
LW = 690
y = 116
s.g('Account table')
card(s, MX, y, LW, 300, rx=20)
s.text(MX + 24, y + 22, 'ACCOUNT', 12, 700, 'muted')
s.text(MX + 300, y + 22, 'HOW IT UPDATES', 12, 700, 'muted')
s.text(MX + LW - 24, y + 22, 'BALANCE', 12, 700, 'muted', anchor='end')
divider(s, MX, y + 52, LW)
rows = [('M', 'Meezan Bank', '..1234 · checked 3 days ago', 'Email alerts', 'green', 'PKR 30,100', 'psoft', 'primary'),
        ('N', 'NayaPay', '..5678 · checked today', 'Email alerts', 'green', 'PKR 15,650', 'asoft', 'accent'),
        ('C', 'Cash', 'Wallet', 'By hand', 'neutral', 'PKR 2,500', 'bg', 'muted')]
ry = y + 60
for i, (ini, nm, sub, src, tone, bal, bg, fg) in enumerate(rows):
    if i == 0:
        s.rect(MX + 8, ry, LW - 16, 72, 'bg', rx=12)
    avatar(s, MX + 24, ry + 16, ini, bg, fg)
    s.text(MX + 76, ry + 17, nm, 15, 600)
    s.text(MX + 76, ry + 38, sub, 12, 400, 'muted')
    chip(s, MX + 300, ry + 23, src, tone)
    s.text(MX + LW - 50, ry + 25, bal, 15, 700, anchor='end')
    s.icon('right', MX + LW - 40, ry + 27, 18, 'muted')
    ry += 78
s.end()
y += 324
s.text(MX, y, 'How money gets in', 18, 700); y += 36
for i, (ic, t, sub, chipl, tone) in enumerate([('mail', 'Bank alert emails', 'Last alert 2 hours ago · Meezan, NayaPay', 'Working', 'green'),
                                               ('download', 'CSV statements', 'Last import 1 Nov · 42 rows', 'Optional', 'neutral')]):
    cx = MX + i * (LW / 2 + 8)
    s.g(t)
    card(s, cx, y, LW / 2 - 8, 88)
    tile(s, cx + 18, y + 24, ic, 'psoft' if i == 0 else 'bg', 'primary' if i == 0 else 'ink')
    s.text(cx + 70, y + 24, t, 15, 600)
    s.text(cx + 70, y + 46, sub, 12, 400, 'muted')
    chip(s, cx + LW / 2 - 26, y + 14, chipl, tone, anchor='end')
    s.end()
# reconcile panel
RX, RW = MX + LW + 24, MW - LW - 24
y = 116
s.g('Check balance panel')
card(s, RX, y, RW, 560, rx=20)
s.text(RX + 24, y + 24, 'Check balance', 20, 800)
s.text(RX + 24, y + 52, 'Make sure Tally matches your bank app', 13, 400, 'muted')
yy = y + 88
s.text(RX + 24, yy, 'Account', 13, 600, 'muted'); yy += 24
s.rect(RX + 24, yy, RW - 48, 56, 'surface', rx=14, stroke='line')
avatar(s, RX + 36, yy + 10, 'M', 'psoft', 'primary', 36)
s.text(RX + 84, yy + 10, 'Meezan Bank', 14, 600); s.text(RX + 84, yy + 29, '..1234', 12, 400, 'muted')
s.icon('chevron', RX + RW - 56, yy + 19, 18, 'muted'); yy += 74
s.text(RX + 24, yy, 'What does your bank app show?', 13, 600, 'muted'); yy += 24
field(s, RX + 24, yy, RW - 48, 'PKR 29,750', big=True); yy += 78
s.rect(RX + 24, yy, RW - 48, 150, 'bg', rx=16)
s.text(RX + 42, yy + 18, 'Tally shows', 14, 500, 'muted'); s.text(RX + RW - 42, yy + 18, 'PKR 30,100', 14, 600, anchor='end')
s.text(RX + 42, yy + 46, 'Bank app shows', 14, 500, 'muted'); s.text(RX + RW - 42, yy + 46, 'PKR 29,750', 14, 600, anchor='end')
divider(s, RX + 42, yy + 78, RW - 84)
s.text(RX + 42, yy + 96, 'Difference', 15, 700)
chip(s, RX + RW - 42, yy + 93, 'PKR 350 less in bank', 'red', anchor='end')
yy += 168
btn(s, RX + 24, yy, RW - 48, 'Record PKR 350 adjustment'); yy += 58
btn(s, RX + 24, yy, RW - 48, 'Look into it first', 'secondary')
s.end()
s.save('out/d04-accounts.svg')

# ---------- Desktop 05 Transactions ----------
s = desk('Desktop 05 Transactions', 'Transactions')
page_head(s, 'Transactions', 'November 2026', [('Export', 'secondary', 'download', 120)])
y = 116
fx = MX
for lab in ('All accounts', 'All pots', 'This month'):
    w = tw(lab, 14, 600) + 54
    s.g(f'Filter / {lab}')
    s.rect(fx, y, w, 40, 'surface', rx=12, stroke='line')
    s.text(fx + 14, y + 11, lab, 14, 600)
    s.icon('chevron', fx + w - 30, y + 11, 18, 'muted')
    s.end()
    fx += w + 10
s.text(MX + MW, y + 12, '24 transactions · PKR 12,450 out · PKR 6,500 in', 13, 500, 'muted', anchor='end')
y += 60
s.g('Transaction table')
card(s, MX, y, MW, 582, rx=20)
cols = [(24, 'DESCRIPTION'), (430, 'ACCOUNT'), (640, 'POT'), (880, 'SOURCE')]
for cx, lab in cols:
    s.text(MX + cx, y + 20, lab, 12, 700, 'muted')
s.text(MX + MW - 24, y + 20, 'AMOUNT', 12, 700, 'muted', anchor='end')
divider(s, MX, y + 50, MW)
data = [
    ('Today', [('AS', 'mess', 'Ali Store', '1:02 pm', 'Meezan ..1234', None, 'Needs review', 'mail', 'Email alert', '-PKR 450'),
               ('TR', None, 'Transfer to ..9012', '11:40 am', 'NayaPay ..5678', None, 'Needs review', 'mail', 'Email alert', '-PKR 2,000')]),
    ('Yesterday', [('GC', 'transport', 'GIKI Cafe', '8:15 pm', 'NayaPay ..5678', ('Mess', 'mess'), None, 'mail', 'Email alert', '-PKR 320'),
                   ('MN', None, 'Meezan to NayaPay', '4:30 pm', 'Meezan ..1234', ('Own transfer', None), None, 'mail', 'Email alert', 'PKR 5,000'),
                   ('DW', 'transport', 'Daewoo Express', '9:05 am', 'NayaPay ..5678', ('Transport', 'transport'), None, 'mail', 'Email alert', '-PKR 1,000')]),
    ('11 Nov', [('BK', 'books', 'Bilal (roommate)', '6:10 pm', 'NayaPay ..5678', ('Unallocated', 'unalloc'), None, 'mail', 'Email alert', '+PKR 1,500'),
                ('CS', None, 'Chai and samosa', '5:00 pm', 'Cash', ('Mess', 'mess'), None, 'plus', 'Added by hand', '-PKR 180'),
                ('SV', 'savings', 'Monthly savings', '10:00 am', 'Meezan ..1234', ('Savings', 'savings'), None, 'transfer', 'Pot move', 'PKR 5,000')])]
ry = y + 58
for day, items in data:
    s.text(MX + 24, ry + 6, day.upper(), 12, 700, 'muted')
    ry += 30
    for ini, avc, name, time, acct, pot, flag, sic, src, amt in items:
        if ini == 'TR':
            tile(s, MX + 24, ry + 8, 'transfer', 'bg', 'ink', 36, 18, 18)
        elif ini == 'MN':
            tile(s, MX + 24, ry + 8, 'transfer', 'psoft', 'primary', 36, 18, 18)
        elif avc:
            avatar(s, MX + 24, ry + 8, ini, avc, 'onp', 36)
        else:
            avatar(s, MX + 24, ry + 8, ini, 'bg', 'muted', 36)
        s.text(MX + 72, ry + 8, name, 14, 600)
        s.text(MX + 72, ry + 27, time, 12, 400, 'muted')
        s.text(MX + 430, ry + 17, acct, 13, 500)
        if flag:
            chip(s, MX + 640, ry + 13, flag, 'amber')
        elif pot[1]:
            swatch(s, MX + 640, ry + 18, pot[1], 14)
            s.text(MX + 662, ry + 17, pot[0], 13, 500)
        else:
            chip(s, MX + 640, ry + 13, pot[0], 'neutral')
        s.icon(sic, MX + 880, ry + 17, 16, 'muted')
        s.text(MX + 904, ry + 17, src, 13, 500, 'muted')
        col = 'primary' if amt.startswith('+') else 'ink'
        s.text(MX + MW - 24, ry + 16, amt, 15, 700, col, anchor='end')
        ry += 52
        divider(s, MX + 24, ry - 1, MW - 48)
s.end()
s.save('out/d05-transactions.svg')

# ---------- Desktop 06 Settings ----------
s = desk('Desktop 06 Settings', 'Settings')
page_head(s, 'Settings', 'Account and privacy')
LW = 680
y = 116
s.g('Email forwarding')
card(s, MX, y, LW, 384, rx=20)
tile(s, MX + 24, y + 24, 'mail', 'psoft', 'primary', 44, 22)
s.text(MX + 82, y + 24, 'Email forwarding', 18, 700)
s.text(MX + 82, y + 48, 'Bank alerts reach Tally on their own', 13, 400, 'muted')
chip(s, MX + LW - 24, y + 32, 'Working', 'green', anchor='end')
yy = y + 96
s.text(MX + 24, yy, 'Your private Tally address', 13, 600, 'muted'); yy += 24
s.rect(MX + 24, yy, LW - 48, 48, 'bg', rx=12)
s.text(MX + 40, yy + 15, 'u7k2-x9q4-m3pd@in.tally.app', 14, 600)
btn(s, MX + LW - 140, yy + 6, 108, 'Copy', 'secondary', 'copy', h=36); yy += 70
s.text(MX + 24, yy, 'Gmail filters', 13, 600, 'muted'); yy += 24
for i, (bank, st, tone) in enumerate([('Meezan Bank', 'Forwarding', 'green'), ('NayaPay', 'Forwarding', 'green'), ('Askari Bank', 'Not set up', 'neutral')]):
    s.text(MX + 24, yy + 14, bank, 15, 600)
    chip(s, MX + 220, yy + 11, st, tone)
    btn(s, MX + LW - 196, yy + 4, 172, 'Copy filter' if tone == 'green' else 'Set up', 'secondary' if tone == 'green' else 'soft', 'copy' if tone == 'green' else 'plus', h=40)
    yy += 52
    if i < 2:
        divider(s, MX + 24, yy - 4, LW - 48)
s.end()
y += 404
s.g('Smart suggestions')
card(s, MX, y, LW, 112, rx=20)
tile(s, MX + 24, y + 24, 'sparkles', 'bg', 'ink', 44, 22)
s.text(MX + 82, y + 24, 'Smart suggestions', 18, 700)
s.lines(MX + 82, y + 50, 'Suggests a pot for new transactions. Sends only the amount, merchant and date, never account numbers.', LW - 200, 13)
s.rect(MX + LW - 70, y + 30, 46, 26, 'primary', rx=13); s.circle(MX + LW - 37, y + 43, 10, 'onp')
s.end()
# right column
RX, RW = MX + LW + 24, MW - LW - 24
y = 116
s.g('Profile')
card(s, RX, y, RW, 96, rx=20)
avatar(s, RX + 24, y + 24, 'TU', 'psoft', 'primary', 48)
s.text(RX + 86, y + 26, 'Test User', 16, 700)
s.text(RX + 86, y + 50, 'test.user@giki.edu.pk', 13, 400, 'muted')
s.end(); y += 112
s.g('What Tally keeps')
card(s, RX, y, RW, 300, rx=20)
s.text(RX + 24, y + 24, 'What Tally keeps', 17, 700)
yy = y + 60
for t in ('Amounts, dates and merchants', 'Last 4 to 6 digits of accounts', 'Your pots, rules and notes'):
    s.icon('check', RX + 24, yy, 18, 'primary'); s.text(RX + 52, yy + 1, t, 14, 500); yy += 30
s.text(RX + 24, yy + 8, 'Never kept', 17, 700); yy += 44
for t in ('OTP codes and passwords', 'Full account or card numbers', 'Your bank login'):
    s.circle(RX + 33, yy + 9, 9, 'dsoft'); s.rect(RX + 28, yy + 8, 10, 2, 'danger', rx=1)
    s.text(RX + 52, yy + 1, t, 14, 500); yy += 30
s.end(); y += 316
s.g('Danger zone')
card(s, RX, y, RW, 116, rx=20)
s.text(RX + 24, y + 24, 'Delete my data', 17, 700)
s.text(RX + 24, y + 50, 'Removes everything. This cannot be undone.', 13, 400, 'muted')
btn(s, RX + 24, y + 72, 150, 'Delete my data', 'danger', 'trash', h=36)
btn(s, RX + RW - 134, y + 72, 110, 'Log out', 'secondary', 'logout', h=36)
s.end()
s.save('out/d06-settings.svg')
print('desktop ok')
