"""archive: encode -> decode round trips."""

from indigo import archive
from indigo.synth_test import sample_archive


def test_archive_round_trip() -> None:
    arc = sample_archive()
    data = archive.encode(arc)
    assert archive.decode(data) == arc
    assert archive.encode(archive.decode(data)) == data


def test_archive_relocates_heap_pointers() -> None:
    arc = sample_archive()
    data = archive.encode(arc)
    heap_base = data.index(bytes([1, 2, 3, 4]))
    # The pointer word holds heap offset 4, stored rebased onto the archive.
    assert int.from_bytes(data[heap_base + 4 : heap_base + 8], "little") == heap_base + 4
