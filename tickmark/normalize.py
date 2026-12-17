"""Make two workbook files byte-comparable except where their cells really differ.

Without this a miner can find a planted error from file forensics alone (timestamps,
zip entry order, metadata), which takes no intelligence at all.
"""
from __future__ import annotations

import os
import re
import shutil
import tempfile
import zipfile

import openpyxl

FIXED_TIME = (2000, 1, 1, 0, 0, 0)
FIXED_ISO = "2000-01-01T00:00:00Z"


def save_normalized(wb: openpyxl.Workbook, path: str) -> None:
    wb.properties.creator = "tickmark"
    wb.properties.lastModifiedBy = "tickmark"
    wb.save(path)
    normalize_file(path)


def normalize_file(path: str) -> None:
    fd, tmp = tempfile.mkstemp(suffix=".xlsx")
    os.close(fd)
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for name in sorted(zin.namelist()):
            data = zin.read(name)
            if name == "docProps/core.xml":
                text = data.decode("utf8")
                text = re.sub(r"(<dcterms:(created|modified)[^>]*>)[^<]*(</dcterms:\2>)",
                              rf"\g<1>{FIXED_ISO}\g<3>", text)
                text = re.sub(r"<cp:lastModifiedBy>[^<]*</cp:lastModifiedBy>",
                              "<cp:lastModifiedBy>tickmark</cp:lastModifiedBy>", text)
                data = text.encode("utf8")
            info = zipfile.ZipInfo(name, date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            zout.writestr(info, data)
    shutil.move(tmp, path)


def differing_cells(a: str, b: str) -> dict[str, list[str]]:
    """Which zip parts differ, and which cell coordinates inside worksheet parts."""
    out: dict[str, list[str]] = {}
    with zipfile.ZipFile(a) as za, zipfile.ZipFile(b) as zb:
        names = sorted(set(za.namelist()) | set(zb.namelist()))
        for n in names:
            x = za.read(n).decode("utf8", "ignore") if n in za.namelist() else ""
            y = zb.read(n).decode("utf8", "ignore") if n in zb.namelist() else ""
            if x == y:
                continue
            ca = set(re.findall(r'<c r="[A-Z]+\d+"[^>]*?(?:/>|>.*?</c>)', x))
            cb = set(re.findall(r'<c r="[A-Z]+\d+"[^>]*?(?:/>|>.*?</c>)', y))
            out[n] = sorted({re.search(r'r="([A-Z]+\d+)"', c).group(1) for c in ca ^ cb})
    return out
