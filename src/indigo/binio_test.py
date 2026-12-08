"""binio: span bookkeeping for error messages."""

from indigo.binio import Spans, first_diff


def test_spans_locate_names_the_innermost_section() -> None:
    spans = Spans()
    spans.add("bundle", 0x800, 0x1000)
    inner = spans.child("bundle", 0x800)
    inner.add("collision", 0x10, 0x40)
    assert spans.locate(0x820) == "bundle/collision +0x10"
    assert spans.locate(0x900) == "bundle +0x100"
    assert first_diff(b"abc", b"abd") == 2
    assert first_diff(b"ab", b"abc") == 2
    assert first_diff(b"ab", b"ab") is None
