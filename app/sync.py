"""Importação dos ficheiros do IMPIC: só os que mudaram desde a última vez."""
from __future__ import annotations

import logging
import os
from datetime import date, datetime, timedelta, timezone

from . import impic, store

log = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def plan(cfg, resources: list[impic.Resource], db, today: date | None = None) -> list[impic.Resource]:
    """Os ficheiros a (re)importar: dentro da janela de anos, que mudaram, e os anos anteriores
    no máximo de `past_years_days` em `past_years_days` dias."""
    year = (today or date.today()).year
    out = []
    for r in resources:
        span = cfg.notice_years if r.kind == "anuncios" else cfg.contract_years
        if not (year - span < r.year <= year):
            continue
        seen = store.meta_get(db, f"res:{r.kind}:{r.year}") or {}
        if seen.get("modified") == r.modified and seen.get("url") == r.url:
            continue
        if r.year < year and seen.get("imported"):
            last = datetime.fromisoformat(seen["imported"])
            if datetime.now(timezone.utc) - last < timedelta(days=cfg.past_years_days):
                continue
        out.append(r)
    # anúncios primeiro (são os que têm prazo), ano mais recente primeiro
    return sorted(out, key=lambda r: (r.kind != "anuncios", -r.year))


def run(cfg, db, fetch=impic._get, download=impic.download, stop=lambda: False) -> dict:
    """Uma passagem: descobre os ficheiros, importa os que mudaram. Devolve um resumo."""
    store.meta_set(db, "last_check", _now())
    db.commit()
    try:
        resources = impic.discover(fetch)
    except Exception as e:
        log.warning("dados.gov.pt indisponível: %s", e)
        store.meta_set(db, "last_error", f"{_now()} descoberta: {e}")
        db.commit()
        return {"error": str(e)}
    todo = plan(cfg, resources, db)
    done = []
    os.makedirs(cfg.work_dir, exist_ok=True)
    for r in todo:
        if stop():
            break
        log.info("A importar %s %d (%s)", r.kind, r.year, r.modified)
        path = None
        try:
            path = download(r.url, cfg.work_dir)
            prefixes = [] if (r.kind == "anuncios" or cfg.all_contracts) else cfg.prefixes
            items = list(impic.read(path, r.kind, prefixes, stop=stop))
            if stop():
                break
            store.delete_year(db, r.kind, r.year)
            n = (store.upsert_notices if r.kind == "anuncios" else store.upsert_contracts)(db, items)
            store.meta_set(db, f"res:{r.kind}:{r.year}",
                           {"url": r.url, "modified": r.modified, "imported": _now(), "rows": n})
            db.commit()
            done.append({"kind": r.kind, "year": r.year, "rows": n})
        except Exception as e:
            log.exception("Falhou %s %d", r.kind, r.year)
            store.meta_set(db, "last_error", f"{_now()} {r.kind} {r.year}: {e}")
            db.commit()
        finally:
            if path and os.path.exists(path):
                os.unlink(path)
    if done:
        store.meta_set(db, "last_import", _now())
        db.commit()
    return {"imported": done, "pending": len(todo) - len(done)}
