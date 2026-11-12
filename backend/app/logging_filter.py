"""Layer 3: every log line is scrubbed. Secret-looking lines are withheld entirely."""
import logging

from app.sensitive import looks_sensitive, redact


class ScrubSecrets(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # malformed record: drop args rather than risk printing them
            msg = str(record.msg)
        record.msg = "[log line withheld: may contain a secret]" if looks_sensitive(msg) else redact(msg)
        record.args = ()
        return True


def install() -> None:
    f = ScrubSecrets()
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access", "fastapi", "sqlalchemy"):
        lg = logging.getLogger(name)
        if not any(isinstance(x, ScrubSecrets) for x in lg.filters):
            lg.addFilter(f)
        for h in lg.handlers:
            if not any(isinstance(x, ScrubSecrets) for x in h.filters):
                h.addFilter(f)
