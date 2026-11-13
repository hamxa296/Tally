# Tally hi-fi screens (SVG)

Remaining hi-fi screens, built outside Figma because the Figma connector hit the Starter plan limit.
Same style as the Figma file "Tally Wireframes" > page "Hi-fi design" (screens 01 to 03 and Desktop 01 to 02 live there).

| File | Screen |
|---|---|
| 04-can-i-afford-it.svg | Phone: Can I afford it? |
| 05-check-balance.svg | Phone: Check balance (reconcile) |
| 06-email-forwarding.svg | Phone: Email forwarding setup |
| 07-sign-in.svg | Phone: Sign in |
| 08-accounts.svg | Phone: Accounts |
| 09-more-settings.svg | Phone: More / settings |
| 10-review-all-caught-up.svg | Phone: Review empty state |
| d03-pots.svg | Desktop: Pots |
| d04-accounts.svg | Desktop: Accounts + check balance |
| d05-transactions.svg | Desktop: Transactions |
| d06-settings.svg | Desktop: Settings |

## Getting them into Figma
1. Open the Figma file, go to the "Hi-fi design" page.
2. Drag the .svg files onto the canvas (or File > Place image... does not work for SVG; use drag and drop or copy-paste the file contents).
3. Each screen arrives as a frame with editable text and vector layers, named by element.
4. Fonts used: Plus Jakarta Sans and JetBrains Mono (both available in Figma).

They are not linked to the Figma components, so colour changes there will not update these automatically.

## Colours
bg #F5F4EF · surface #FFFFFF · ink #16201C · muted #5F6964 · line #E4E2DA ·
primary #1E5C45 · primary-soft #E3EFE8 · accent #9A5F08 · accent-soft #FBF0DC ·
danger #B03A27 · danger-soft #F8E4DF · pots: mess #E07A5F, transport #3D7EA6, savings #E8A33D

## Regenerating
`source/` has the generator (`python3 mobile.py`, `python3 desktop.py`; needs fonttools, brotli and the
@fontsource packages for text measuring). `check.js` renders PNG previews with puppeteer.
