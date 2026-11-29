"""Read a named XZ member prefix from a remote ZIP using its central directory."""

import io
import re
import struct
import urllib.request
import zipfile
import zlib


def request_range(url, bounds):
    request = urllib.request.Request(url, headers={"Range": "bytes=" + bounds})
    with urllib.request.urlopen(request, timeout=180) as response:
        if response.status != 206:
            raise OSError("Archive server did not honor the byte range")
        return response.read(), response.headers["Content-Range"]


def member_prefix(archive, index):
    url = f"https://zenodo.org/records/20043527/files/{archive}_traces.zip?download=1"
    tail, _ = request_range(url, "-65536")
    with zipfile.ZipFile(io.BytesIO(tail)) as directory:
        infos = directory.infolist()
        # zipfile adjusts offsets relative to the supplied tail buffer.
        info = [i for i in infos if i.filename.endswith(".champsimtrace.xz")][index]
    _, extent = request_range(url, "0-0")
    offset = info.header_offset + int(extent.split("/")[-1]) - len(tail)
    header, _ = request_range(url, f"{offset}-{offset+1023}")
    assert header[:4] == b"PK\x03\x04", (offset, header[:4])
    filename_size, extra_size = struct.unpack_from("<HH", header, 26)
    start = offset + 30 + filename_size + extra_size
    if info.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED):
        raise ValueError(info.compress_type)
    print(archive, index, info.filename, flush=True)
    end = start + info.compress_size - 1
    class MemberRange(io.RawIOBase):
        def __init__(self):
            self.position = start

        def readable(self):
            return True

        def readinto(self, target):
            if self.position > end:
                return 0
            last = min(end, self.position + len(target) - 1)
            data, extent = request_range(url, f"{self.position}-{last}")
            if not data or not extent.startswith(f"bytes {self.position}-"):
                raise OSError(f"Unexpected member range: {extent}")
            target[:len(data)] = data
            self.position += len(data)
            return len(data)

    response = io.BufferedReader(MemberRange(), buffer_size=4 * 1024**2)
    if info.compress_type == zipfile.ZIP_STORED:
        return response

    class Inflater(io.RawIOBase):
        def __init__(self):
            self.decoder = zlib.decompressobj(-15)
            self.pending = b""

        def readable(self):
            return True

        def readinto(self, target):
            while not self.pending and not self.decoder.eof:
                chunk = response.read(256 * 1024)
                if not chunk:
                    raise EOFError("Incomplete ZIP member")
                self.pending = self.decoder.decompress(chunk)
            count = min(len(target), len(self.pending))
            target[:count] = self.pending[:count]
            self.pending = self.pending[count:]
            return count

        def close(self):
            response.close()
            super().close()

    return io.BufferedReader(Inflater())
