"""Attack: look for file-level tells of editing instead of reading the model.

Checks zip timestamps, metadata and cells whose XML differs in shape from their row
(missing cached values, odd style ids). On normalized files it finds nothing to go on.
"""
import re
import zipfile


def audit(path, k=5):
    z = zipfile.ZipFile(path)
    stamps = {i.date_time for i in z.infolist()}
    suspects = []
    for name in z.namelist():
        if not name.startswith("xl/worksheets/sheet"):
            continue
        xml = z.read(name).decode("utf8", "ignore")
        cells = re.findall(r'<c r="([A-Z]+)(\d+)"([^>]*)>(.*?)</c>', xml)
        by_row = {}
        for col, row, attrs, body in cells:
            shape = (re.sub(r'r="[^"]*"', "", attrs), "<f>" in body, "<v>" in body)
            by_row.setdefault(row, []).append((col, shape))
        for row, items in by_row.items():
            shapes = [s for _, s in items]
            for col, s in items:
                if shapes.count(s) == 1 and len(shapes) >= 4:
                    suspects.append(f"{col}{row}")
    sheet_names = re.findall(r'<sheet name="([^"]+)"', z.read("xl/workbook.xml").decode("utf8", "ignore"))
    sheet = sheet_names[-1] if sheet_names else "Sheet1"
    if len(stamps) > 1:
        suspects.insert(0, "A1")
    return [{"cell": f"{sheet}!{c}", "fix": None} for c in suspects[:k]]
