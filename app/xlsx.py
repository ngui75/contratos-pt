"""Leitor de .xlsx em streaming, só com a biblioteca padrão.

Os ficheiros do IMPIC têm uma folha e centenas de milhares de linhas: lê-se o XML linha a
linha (iterparse) e liberta-se cada elemento, por isso a memória fica nas strings partilhadas
(~200 MB para o ficheiro de contratos de um ano).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, timedelta
from typing import Iterator

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_COL = re.compile(r"[A-Z]+")
EXCEL_EPOCH = date(1899, 12, 30)


def _shared(z: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    out = []
    for _, el in ET.iterparse(z.open("xl/sharedStrings.xml")):
        if el.tag == NS + "si":
            out.append("".join(t.text or "" for t in el.iter(NS + "t")))
            el.clear()
    return out


def rows(path: str) -> Iterator[dict[str, str | None]]:
    """Linhas como {nome da coluna (1.ª linha): valor em texto}."""
    with zipfile.ZipFile(path) as z:
        ss = _shared(z)
        sheet = sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))[0]
        header: dict[str, str] | None = None
        for _, el in ET.iterparse(z.open(sheet)):
            if el.tag != NS + "row":
                continue
            cells: dict[str, str | None] = {}
            for c in el.iter(NS + "c"):
                col = _COL.match(c.get("r", "")).group(0)
                t, v = c.get("t"), c.find(NS + "v")
                if t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(NS + "t"))
                elif v is None or v.text is None:
                    val = None
                elif t == "s":
                    val = ss[int(v.text)]
                else:
                    val = v.text
                cells[col] = val
            el.clear()
            if header is None:
                header = {k: (v or k).strip() for k, v in cells.items()}
                continue
            yield {header[k]: v for k, v in cells.items() if k in header}


def excel_date(v) -> date | None:
    """Data do Excel (número de dias desde 1899-12-30) ou texto AAAA-MM-DD."""
    if v in (None, ""):
        return None
    s = str(v).strip()
    try:
        n = float(s)
    except ValueError:
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s) or re.match(r"(\d{2})[/-](\d{2})[/-](\d{4})", s)
        if not m:
            return None
        a, b, c = m.groups()
        return date(int(a), int(b), int(c)) if len(a) == 4 else date(int(c), int(b), int(a))
    if not 1 < n < 2958466:
        return None
    return EXCEL_EPOCH + timedelta(days=int(n))
