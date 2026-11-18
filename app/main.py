"""Arranque: servidor web + importação periódica dos dados abertos do IMPIC.

    python3 -m app.main -c /etc/contratos-pt/config.toml           # serviço
    python3 -m app.main -c config.toml --once                       # só importar e sair
"""
from __future__ import annotations

import argparse
import logging
import signal
import threading

from . import store, sync, web
from .config import Config

log = logging.getLogger("contratos")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Concursos e contratos públicos (Portal BASE / IMPIC)")
    ap.add_argument("-c", "--config", help="ficheiro TOML")
    ap.add_argument("--once", action="store_true", help="importar o que mudou e sair")
    ap.add_argument("--no-sync", action="store_true", help="só a página, sem importar")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = Config.load(a.config)
    db = store.connect(cfg.db_path)
    stop = threading.Event()
    if a.once:
        log.info("Resultado: %s", sync.run(cfg, db, stop=stop.is_set))
        return 0
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: stop.set())
    srv = web.start(cfg)
    log.info("Áreas: %s", "; ".join(f"{k} ({', '.join(v)})" for k, v in cfg.areas.items()))
    while not stop.is_set():
        if not a.no_sync:
            try:
                log.info("Verificação: %s", sync.run(cfg, db, stop=stop.is_set))
            except Exception:
                log.exception("Importação falhou")
        stop.wait(cfg.check_hours * 3600)
    srv.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
