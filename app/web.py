"""Servidor HTTP (biblioteca padrão): página estática + API JSON só de leitura."""
from __future__ import annotations

import gzip
import hmac
import json
import logging
import mimetypes
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import store
from .cpv import DIVISIONS

log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
NIF = re.compile(r"^\d{9}$")
PAGES = {"/": "index.html", "/index.html": "index.html"}


class BadRequest(ValueError):
    pass


class Api:
    def __init__(self, cfg):
        self.cfg = cfg
        self.local = threading.local()
        self.year_cache: dict = {}
        self.counts_cache: tuple = (None, None)

    def db(self):
        if getattr(self.local, "db", None) is None:
            self.local.db = store.connect(self.cfg.db_path)
        return self.local.db

    # parâmetros ------------------------------------------------------------
    def prefixes(self, one) -> list[str]:
        cpv = one("cpv")
        if cpv:
            ps = [p for p in re.split(r"[\s,;]+", cpv) if p]
            if not all(re.fullmatch(r"\d{2,8}", p) for p in ps):
                raise BadRequest("cpv: prefixos numéricos (2 a 8 dígitos), separados por vírgulas")
            return ps
        area = one("area")
        if area in ("", None, "minhas"):
            return self.cfg.prefixes
        if area == "todas":
            return []
        if area.startswith("cpv:") and area[4:] in DIVISIONS:      # uma divisão CPV (2 dígitos)
            return [area[4:]]
        if area not in self.cfg.areas:
            raise BadRequest(f"área desconhecida: {area}")
        return self.cfg.areas[area]

    @staticmethod
    def num(one, k) -> float | None:
        v = one(k)
        if v in (None, ""):
            return None
        try:
            return float(v)
        except ValueError:
            raise BadRequest(f"{k}: número inválido") from None

    @staticmethod
    def nif(v: str) -> str:
        if v and not NIF.match(v):
            raise BadRequest("NIF: 9 dígitos")
        return v or ""

    def handle(self, path: str, qs: dict) -> tuple[int, object]:
        one = lambda k, d="": (qs.get(k) or [d])[0]
        db = self.db()
        limit = max(1, min(int(self.num(one, "limit") or 100), 500))
        offset = max(0, int(self.num(one, "offset") or 0))
        if path == "/api/config":
            stamp = store.meta_get(db, "last_import")
            if self.counts_cache[0] != stamp or self.counts_cache[1] is None:
                self.counts_cache = (stamp, store.counts(db))
            return 200, {"areas": self.cfg.areas, "divisoes": DIVISIONS, "counts": self.counts_cache[1],
                         "last_check": store.meta_get(db, "last_check"),
                         "last_import": store.meta_get(db, "last_import"),
                         "last_error": store.meta_get(db, "last_error"),
                         "all_contracts": self.cfg.all_contracts}
        if path == "/api/anuncios":
            estado = one("estado", "abertos")
            if estado not in ("abertos", "fechados", "todos"):
                raise BadRequest("estado: abertos|fechados|todos")
            sort = one("sort", "prazo")
            closes = self.num(one, "fecha")
            return 200, store.notices(db, one("q"), self.prefixes(one), estado, self.num(one, "min"),
                                      self.num(one, "max"), int(closes) if closes else None,
                                      one("tipo")[:60], self.nif(one("nif")), sort, limit, offset)
        if path == "/api/contratos":
            proc = one("proc")
            if proc not in ("", "concorrencial", "direto", "acordo"):
                raise BadRequest("proc: concorrencial|direto|acordo")
            ano = self.num(one, "ano")
            cel = self.num(one, "celebrado")
            return 200, store.contracts(db, one("q"), self.prefixes(one), proc, self.num(one, "min"),
                                        int(ano) if ano else None, self.nif(one("adj")),
                                        self.nif(one("win")), one("sort", "recentes"), limit, offset,
                                        int(cel) if cel else None)
        if path == "/api/ano" or path.startswith("/api/ano/entidade/"):
            from datetime import date
            ano = int(self.num(one, "ano") or date.today().year)
            if not 2000 <= ano <= 2100:
                raise BadRequest("ano inválido")
            proc = one("proc")
            if proc not in ("", "concorrencial", "direto", "acordo"):
                raise BadRequest("proc: concorrencial|direto|acordo")
            if path == "/api/ano":
                # a visão do ano só muda com uma importação: fica em memória até lá
                key = (ano, tuple(self.prefixes(one)), proc, store.meta_get(db, "last_import"))
                if key not in self.year_cache:
                    if len(self.year_cache) > 64:
                        self.year_cache.clear()
                    self.year_cache[key] = store.year_view(db, ano, list(key[1]), proc)
                return 200, self.year_cache[key]
            nif = self.nif(path.rsplit("/", 1)[1])
            if not nif:
                raise BadRequest("NIF: 9 dígitos")
            return 200, store.entity_winners(db, nif, ano, self.prefixes(one), proc)
        m = re.fullmatch(r"/api/(entidade|empresa)/(\d{9})", path)
        if m:
            kind, nif = m.groups()
            pre = self.prefixes(one)
            if kind == "entidade":
                return 200, {"nif": nif, "nome": store.entity_name(db, nif),
                             "abertos": store.notices(db, nif=nif, prefixes=[], limit=50),
                             "contratos": store.contracts(db, adj_nif=nif, prefixes=pre, limit=50)}
            return 200, {"nif": nif, "nome": store.entity_name(db, nif),
                         "contratos": store.contracts(db, win_nif=nif, prefixes=pre, limit=50)}
        return 404, {"error": "não encontrado"}


def make_handler(api: Api):
    token = api.cfg.token

    class H(BaseHTTPRequestHandler):
        server_version = "contratos-pt"
        sys_version = ""

        def log_message(self, fmt, *a):
            log.debug("%s " + fmt, self.address_string(), *a)

        def _send(self, code: int, body: bytes, ctype: str, cache: str = "no-store"):
            if len(body) > 2048 and "gzip" in (self.headers.get("Accept-Encoding") or ""):
                body = gzip.compress(body, 5)
                gz = True
            else:
                gz = False
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if gz:
                self.send_header("Content-Encoding", "gzip")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _json(self, code: int, obj):
            self._send(code, json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode(),
                       "application/json; charset=utf-8")

        def do_GET(self):
            u = urlparse(self.path)
            p = u.path
            if p in PAGES or p.startswith("/static/"):
                name = PAGES.get(p) or p[len("/static/"):]
                f = (STATIC / name).resolve()
                if STATIC.resolve() not in f.parents or not f.is_file():
                    return self._json(404, {"error": "não encontrado"})
                ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
                if ctype.startswith("text/") or ctype.endswith("javascript"):
                    ctype += "; charset=utf-8"
                return self._send(200, f.read_bytes(), ctype, "no-cache")
            if not p.startswith("/api/"):
                return self._json(404, {"error": "não encontrado"})
            if token:
                given = self.headers.get("X-Token") or ""
                if not hmac.compare_digest(given.encode(), token.encode()):
                    return self._json(401, {"error": "token"})
            try:
                code, obj = api.handle(p, parse_qs(u.query))
            except BadRequest as e:
                code, obj = 400, {"error": str(e)}
            except Exception:
                log.exception("erro em %s", p)
                code, obj = 500, {"error": "erro interno"}
            self._json(code, obj)

    return H


def start(cfg) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((cfg.host, cfg.port), make_handler(Api(cfg)))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True, name="web").start()
    log.info("Página em http://%s:%d/", cfg.host, srv.server_address[1])
    return srv
