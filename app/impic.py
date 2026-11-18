"""Dados abertos do Portal BASE (IMPIC) em dados.gov.pt.

Dois conjuntos, um ficheiro .xlsx por ano, republicados todas as semanas:
  * "Anúncios de 2012 a AAAA"  — anúncios de procedimento (concursos), com prazo e peças;
  * "Contratos de 2012 a AAAA" — contratos celebrados (adjudicante, adjudicatário, preço).

Os conjuntos e os ficheiros encontram-se pela API do dados.gov.pt (o nome muda todos os anos).
"""
from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date

from .xlsx import excel_date, rows

log = logging.getLogger(__name__)

API = "https://dados.gov.pt/api/1/datasets/"
UA = "contratos-pt/1.0 (+dados abertos BASE)"
KINDS = {"anuncios": re.compile(r"(?i)an[uú]ncios de 20\d\d"),
         "contratos": re.compile(r"(?i)contratos de 20\d\d")}


@dataclass
class Resource:
    kind: str           # anuncios | contratos
    year: int
    url: str
    modified: str
    size: int | None


def _get(url: str, timeout: float = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def discover(fetch=_get) -> list[Resource]:
    """Os ficheiros anuaisYYYY.xlsx de anúncios e de contratos do IMPIC."""
    q = urllib.parse.urlencode({"q": "Contratos Públicos Portal Base IMPIC", "page_size": 50})
    data = json.loads(fetch(f"{API}?{q}"))
    out = []
    for ds in data.get("data", []):
        org = ((ds.get("organization") or {}).get("name") or "")
        if "IMPIC" not in org and "Mercados Públicos" not in org:
            continue
        kind = next((k for k, rx in KINDS.items() if rx.search(ds.get("title", ""))), None)
        if not kind:
            continue
        for r in ds.get("resources", []):
            m = re.match(rf"{kind}(20\d\d)\.xlsx$", (r.get("title") or "").strip(), re.I)
            if m and r.get("url"):
                out.append(Resource(kind, int(m.group(1)), r["url"],
                                    r.get("last_modified") or r.get("created_at") or "",
                                    r.get("filesize")))
    return sorted(out, key=lambda r: (r.kind, -r.year))


def download(url: str, dest_dir: str, timeout: float = 600) -> str:
    fd, path = tempfile.mkstemp(suffix=".xlsx", dir=dest_dir)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r, os.fdopen(fd, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
    except Exception:
        os.unlink(path)
        raise
    return path


# ------------------------------------------------------------------ normalização
def _num(v) -> float | None:
    if v in (None, "", "Inexistente", "-"):
        return None
    try:
        return round(float(str(v).replace(",", ".")), 2)
    except ValueError:
        return None


def _int(v) -> int | None:
    n = _num(v)
    return int(n) if n is not None else None


def _kv(block: str | None) -> list[dict[str, str]]:
    """'a=1|b=2\\na=3|b=4' → [{'a': '1', 'b': '2'}, {'a': '3', 'b': '4'}]"""
    out = []
    for line in (block or "").splitlines():
        d = {}
        for part in line.split("|"):
            k, sep, v = part.partition("=")
            if sep:
                d[k.strip()] = v.strip()
        if d:
            out.append(d)
    return out


def _iso(v) -> str | None:
    d = excel_date(v)
    return d.isoformat() if d else None


CPV_LINE = re.compile(r"^\s*(\d{8})(?:-\d)?\s*-\s*(.*)$")


def notice(r: dict) -> dict | None:
    """Uma linha do ficheiro de anúncios."""
    nid = _int(r.get("IDAnuncio"))
    if not nid:
        return None
    cpvs = []
    for line in (r.get("CPVs") or "").splitlines():
        m = CPV_LINE.match(line)
        if m:
            cpvs.append({"code": m.group(1), "desc": m.group(2).strip()})
    prev = _kv(r.get("anuncioAnterior"))
    return {
        "id": nid, "n_anuncio": r.get("nAnuncio"), "data_pub": _iso(r.get("dataPublicacao")),
        "nif": (r.get("nifEntidade") or "").strip() or None,
        "entidade": (r.get("designacaoEntidade") or "").strip(),
        "descricao": (r.get("descricaoAnuncio") or "").strip(),
        "url_dr": r.get("url"), "tipo_acto": r.get("tipoActo"),
        "tipo_contrato": r.get("tiposContrato"), "preco_base": _num(r.get("PrecoBase")),
        "cpvs": cpvs, "cpv": cpvs[0]["code"] if cpvs else None,
        "modelo": r.get("modeloAnuncio"), "prazo_dias": _int(r.get("PrazoPropostas")),
        "data_limite": _iso(r.get("DataLimitePropostas")),
        "pecas_url": (r.get("PecasProcedimento") or "").strip() or None,
        "lotes": len(_kv(r.get("Lotes"))) or None,
        "acordo_quadro": r.get("AcordoQuadro") == "Sim",
        "anterior": _int(prev[0].get("antIDAnuncio")) if prev else None,
        "ano": _int(r.get("Ano")),
    }


def contract(r: dict) -> dict | None:
    """Uma linha do ficheiro de contratos."""
    cid = _int(r.get("idcontrato"))
    if not cid:
        return None
    adj = _kv(r.get("adjudicante"))
    wins = _kv(r.get("adjudicatarios"))
    cpvs = [{"code": (c.get("cpvID") or "")[:8], "desc": c.get("cpvdescricao", ""),
             "main": c.get("CPVObjeto") == "Principal"} for c in _kv(r.get("CPV")) if c.get("cpvID")]
    main = next((c for c in cpvs if c["main"]), cpvs[0] if cpvs else None)
    bidders = []
    for line in (r.get("concorrentes") or "").splitlines():
        line = line.strip().lstrip("-").strip()
        if not line:
            continue
        nif, sep, name = line.partition("-")
        bidders.append({"nif": nif.strip(), "nome": name.strip()} if sep and nif.strip().isdigit()
                       else {"nif": None, "nome": line})
    return {
        "id": cid, "n_anuncio": r.get("nAnuncio"), "tipo_contrato": r.get("tipoContrato"),
        "tipo_proc": r.get("tipoprocedimento"),
        "objeto": (r.get("objectoContrato") or "").strip(), "descricao": (r.get("descContrato") or "").strip(),
        "adj_nif": adj[0].get("nifEntContrato") if adj else None,
        "adjudicante": adj[0].get("descEntContrato", "") if adj else "",
        "adjudicatarios": [{"nif": w.get("nifEntContrato"), "nome": re.sub(r"^\d+ - ", "", w.get("descEntContrato", "")),
                            "pais": w.get("codPaisEntContrato"), "pme": w.get("adjudicatarioPME") == "Sim"}
                           for w in wins],
        "data_pub": _iso(r.get("dataPublicacao")), "data_celebracao": _iso(r.get("dataCelebracaoContrato")),
        "preco": _num(r.get("precoContratual")), "preco_base": _num(r.get("precoBaseProcedimento")),
        "cpvs": cpvs, "cpv": main["code"] if main else None,
        "prazo_dias": _int(r.get("prazoExecucao")), "local": r.get("LocalExecucao"), "nuts": r.get("NUTs"),
        "concorrentes": bidders, "pecas_url": (r.get("linkPecasProc") or "").strip() or None,
        "anuncio_id": _int(r.get("IDAnuncio")), "ano": _int(r.get("Ano")),
    }


def cpv_match(cpvs: list[dict], prefixes: list[str]) -> bool:
    return not prefixes or any(c["code"].startswith(p) for c in cpvs for p in prefixes)


def read(path: str, kind: str, prefixes: list[str] | None = None, stop=lambda: False):
    """Linhas normalizadas; nos contratos fica só o que tem um CPV das áreas configuradas."""
    norm = notice if kind == "anuncios" else contract
    t, n, kept = time.monotonic(), 0, 0
    for r in rows(path):
        if stop():
            return
        n += 1
        d = norm(r)
        if d is None or (kind == "contratos" and not cpv_match(d["cpvs"], prefixes or [])):
            continue
        kept += 1
        yield d
    log.info("IMPIC %s: %d linhas, %d guardadas (%.0f s)", kind, n, kept, time.monotonic() - t)


def today() -> date:
    return date.today()
