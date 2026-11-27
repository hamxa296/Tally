# UML diagrams (draw.io)

Course-style UML for SRS Appendix B. Every `.drawio` file opens and edits in
[app.diagrams.net](https://app.diagrams.net) or draw.io Desktop. The PNGs in `../uml/` are what the SRS embeds.

| File | Diagram | SRS figure |
|---|---|---|
| 01-use-case-diagram | Use case model, «include» / «extend» | B.1 |
| 02-class-diagram | Ledger and alert parsing classes, multiplicities, composition, realization | B.2a |
| 02b-class-diagram-planning | Planning, loans, linked inboxes and notifications | B.2b |
| 03-sequence-ingest-alert | SD-01 Ingest Alert Email (alt fragment, asynchronous) | B.3 |
| 04-sequence-review-assign | SD-02 Review and Assign (synchronous) | B.4 |
| 05-sequence-protected-pot | SD-03 Protected pot (opt fragment, synchronous) | B.5 |
| 13-sequence-loan-sync | SD-04 Repayment reaches a paired friend (sync + async) | B.6 |
| 06-communication-affordability | CD-01 Check Affordability | B.7 |
| 07-communication-reconcile | CD-02 Reconcile Account | B.8 |
| 08-state-transaction | Transaction lifecycle | B.9 |
| 09-activity-ingest | AD-01 with swimlanes | B.10 |
| 10-activity-pair-transfer | AD-02 with swimlanes | B.11 |
| 11-wireframes-home-review-pots | WF-01 to WF-03 mobile wireframes | 3.1 |
| 12-wireframes-afford-reconcile-forwarding | WF-04 to WF-06 mobile wireframes | 3.2 |
| 14-dfd-context-level0 | Context DFD (Level 0) | B.12 |
| 15-dfd-level1 | Level-1 DFD, processes 1.0 to 8.0, stores D1 to D6 | B.13 |

## Two ways to change a diagram

**By hand (quickest).** Open the `.drawio` file, edit, then File > Export as > PNG (zoom 200%, border 10)
and save it over the matching PNG in `../uml/`. Rebuild the SRS with `node build.js` in `tools/doc-builders/srs`.
Note: re-running the generators below overwrites hand edits.

**From the generators.** `dio.py` holds the shape helpers; `usecase.py`, `sequence.py`, `structure.py`,
`activity.py` and `wireframes.py` write the `.drawio` files into `out/`. `dfd.py` turns the Graphviz
sources `../dfd0.dot` and `../dfd1.dot` into the two DFD files (`python3 dfd.py .. out`; Graphviz does the layout,
the result is ordinary draw.io shapes and arrows).

```bash
python3 usecase.py && python3 sequence.py && python3 structure.py && python3 activity.py
# headless PNG export (needs puppeteer and draw.io's viewer-static.min.js next to render.js,
# from github.com/jgraph/drawio src/main/webapp/js/viewer-static.min.js)
node render.js out out/*.drawio
```

Conventions follow the course material (SE-08, UML-ATM handout): stick-figure actors outside the
system boundary, rectangle lifeline heads with dotted lifelines and activation bars, numbered
messages (`1 : name()`); in sequence diagrams a filled arrowhead is a synchronous call, an open
arrowhead an asynchronous message, and a dashed open arrow a return labelled with its value (`alert : ParsedAlert`), with a legend on each diagram; filled start dot and bullseye end, guards in
`[brackets]`, fork/join bars, and a named frame on every diagram (`uc`, `class`, `interaction`,
`communication`, `state`, `act`).
