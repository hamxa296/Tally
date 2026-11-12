from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures" / "alerts"


def load(name: str) -> tuple[str, str, str]:
    """Returns (sender, subject, body) from a redacted fixture file."""
    raw = (FIXTURES / f"{name}.txt").read_text(encoding="utf-8")
    head, body = raw.split("\n\n", 1)
    lines = dict(line.split(": ", 1) if ": " in line else (line.rstrip(":"), "") for line in head.splitlines())
    return lines["From"], lines.get("Subject", ""), body
