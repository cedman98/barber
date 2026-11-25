"""M4 spec: the German catalogue is complete (no empty or fuzzy entries)."""

import ast
from pathlib import Path

from django.conf import settings

PO = Path(settings.BASE_DIR) / "locale" / "de" / "LC_MESSAGES" / "django.po"
MO = PO.with_suffix(".mo")


def parse_entries(text):
    """Yield (flags, msgid, msgstr) per entry; a tiny parser for our single-form messages."""
    for block in text.split("\n\n"):
        flags, current, fields = [], None, {}
        for line in block.splitlines():
            if line.startswith("#,"):
                flags += [f.strip() for f in line[2:].split(",")]
            elif line.startswith("msgid "):
                current = "msgid"
                fields[current] = ast.literal_eval(line[6:])
            elif line.startswith("msgstr "):
                current = "msgstr"
                fields[current] = ast.literal_eval(line[7:])
            elif line.startswith('"') and current:
                fields[current] += ast.literal_eval(line)
            elif line.startswith("msgid_plural") or line.startswith("msgstr["):
                current = None
        if "msgid" in fields:
            yield flags, fields["msgid"], fields.get("msgstr", "")


def test_german_catalogue_is_complete():
    """No untranslated or fuzzy entries (the header, msgid "", is exempt from the first)."""
    entries = list(parse_entries(PO.read_text(encoding="utf-8")))
    assert len(entries) > 10
    for flags, msgid, msgstr in entries:
        assert "fuzzy" not in flags, msgid
        if msgid:
            assert msgstr.strip(), f"untranslated: {msgid!r}"


def test_compiled_catalogue_exists_and_is_current():
    assert MO.is_file()
    assert MO.stat().st_size > 0
    assert b"Sie bearbeiten" in MO.read_bytes()
