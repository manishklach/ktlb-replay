import io
import struct
import urllib.request
import zlib
from contextlib import contextmanager


@contextmanager
def trace_stream(name):
    if not name.startswith("gap-"):
        url = (
            "https://dpc3.compas.cs.stonybrook.edu/champsim-traces/speccpu/"
            + name
            + ".champsimtrace.xz"
        )
        with urllib.request.urlopen(url, timeout=90) as response:
            yield response
        return
    archive = name.removeprefix("gap-")
    from members import member_prefix

    archive, _, index = archive.partition("@")
    with member_prefix(archive, int(index or 0)) as member:
        yield member
