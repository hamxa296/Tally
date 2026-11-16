# Document builders

The Word documents in `docs/` are generated from these scripts, so edit the content here and
regenerate rather than hand-editing the .docx (hand edits are lost on the next build).

| Script | Produces | Content lives in |
|---|---|---|
| `srs/build.js` | `docs/03-srs/SRS-v1.9.docx` (latest) | `srs/content.js` (features and REQs), `srs/usecases.js` (Appendix G), `srs/diagrams/` (Appendix B figures), `srs/build.js` (other sections) |
| `scope-change-log/build.js` | `docs/02-scope/Scope-Change-Log.docx` | `build.js` |
| `elicitation/gen.js` | Interview guide, questionnaire doc, Google Form script | `elicitation/elicit.js` (questions), `gen.js` |

```bash
cd tools/doc-builders/srs
npm install docx          # once
OUT=../../../docs/03-srs node build.js
```

When bumping a version, add a row to the revision history in the script and change the output file name.
The submitted Feasibility Report and Scope Document PDFs are frozen: never regenerate or edit them.
