# SRS diagrams

Sources for the figures in Appendix B. Edit the source, re-render, then rebuild the SRS.

```bash
cd tools/doc-builders/srs/diagrams
for f in usecase dfd0 dfd1 dfd2-2 dfd2-3 dfd2-4 dfd2-6 er states; do dot -Tpng -Gdpi=170 $f.dot -o $f.png; done   # Graphviz
npx -y @mermaid-js/mermaid-cli -i sequence.mmd -o sequence.png -s 2 -b white          # Mermaid
```

`er.dot` mirrors `backend/app/models.py`; update both together.
