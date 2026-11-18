"""Importação dos ficheiros do IMPIC: só os que mudaram desde a última vez."""
from __future__ import annotations

import logging
import os
from datetime import date, datetime, timedelta, timezone

from . import impic, store

log = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def scope(cfg) -> str:
    """O que se importa dos contratos: todos os CPV ou só os das áreas. Se mudar, reimporta-se."""
    return "todos" if cfg.all_contracts else ",".join(cfg.prefixes)


def purge_old_years(cfg, db, today: date | None = None) -> list[str]:
    """Apaga os anos que saíram da janela (por exemplo, ao passar de 3 para 2 anos de contratos)."""
    year = (today or date.today()).year
    gone = []
    for kind, span in (("anuncios", cfg.notice_years), ("contratos", cfg.contract_years)):
        for (y,) in db.execute(f"SELECT DISTINCT ano FROM {kind} WHERE ano IS NOT NULL").fetchall():
            if not (year - span < y <= year):
                store.delete_year(db, kind, y)
                db.execute("DELETE FROM meta WHERE k=?", (f"res:{kind}:{y}",))
                db.commit()
                gone.append(f"{kind} {y}")
    return gone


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
        rescope = r.kind == "contratos" and seen.get("imported") and seen.get("scope") != scope(cfg)
        if not rescope and seen.get("modified") == r.modified and seen.get("url") == r.url:
            continue
        if not rescope and r.year < year and seen.get("imported"):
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
    for g in purge_old_years(cfg, db):
        log.info("Apagado (fora da janela de anos): %s", g)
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
            # numa só transação: apaga o ano e insere à medida que lê (sem guardar tudo em
            # memória); se algo falhar ou parar a meio, fica o que estava
            store.delete_year(db, r.kind, r.year, commit=False)
            upsert = store.upsert_notices if r.kind == "anuncios" else store.upsert_contracts
            n = upsert(db, impic.read(path, r.kind, prefixes, stop=stop), commit=False)
            if stop():
                db.rollback()
                break
            store.meta_set(db, f"res:{r.kind}:{r.year}",
                           {"url": r.url, "modified": r.modified, "imported": _now(), "rows": n,
                            "scope": scope(cfg) if r.kind == "contratos" else "todos"})
            db.commit()
            done.append({"kind": r.kind, "year": r.year, "rows": n})
        except Exception as e:
            db.rollback()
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


def _child(cfg, q) -> None:
    import signal
    signal.signal(signal.SIGTERM, signal.SIG_DFL)   # parar o serviço mata a importação (rollback)
    db = store.connect(cfg.db_path)
    try:
        q.put(run(cfg, db))
    except Exception as e:                      # o resumo volta sempre ao pai
        q.put({"error": str(e)})
    finally:
        db.close()


def run_isolated(cfg, timeout: float = 3600) -> dict:
    """`run` num processo à parte: a memória da importação (~250–700 MB) volta ao sistema
    quando o processo acaba, e o servidor web fica leve."""
    import multiprocessing as mp
    ctx = mp.get_context("fork")
    q = ctx.Queue()
    p = ctx.Process(target=_child, args=(cfg, q), name="contratos-sync", daemon=True)
    p.start()
    try:
        res = q.get(timeout=timeout)
    except Exception:
        res = {"error": "importação sem resposta (tempo esgotado)"}
    p.join(30)
    if p.is_alive():
        p.terminate()
    return res
