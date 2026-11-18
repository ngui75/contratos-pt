"""Base de dados SQLite (WAL) com pesquisa de texto (FTS5, sem acentos)."""
from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS anuncios (
    id INTEGER PRIMARY KEY, n_anuncio TEXT, data_pub TEXT, nif TEXT, entidade TEXT,
    descricao TEXT, url_dr TEXT, tipo_acto TEXT, tipo_contrato TEXT, preco_base REAL,
    cpvs TEXT, cpv TEXT, cpv_all TEXT, modelo TEXT, prazo_dias INTEGER, data_limite TEXT,
    pecas_url TEXT, lotes INTEGER, acordo_quadro INTEGER, anterior INTEGER, ano INTEGER
);
CREATE INDEX IF NOT EXISTS ix_an_limite ON anuncios(data_limite);
CREATE INDEX IF NOT EXISTS ix_an_nif ON anuncios(nif);
CREATE INDEX IF NOT EXISTS ix_an_ant ON anuncios(anterior);
CREATE VIRTUAL TABLE IF NOT EXISTS anuncios_fts USING fts5(
    descricao, entidade, cpv_desc, tokenize="unicode61 remove_diacritics 2");

CREATE TABLE IF NOT EXISTS contratos (
    id INTEGER PRIMARY KEY, n_anuncio TEXT, tipo_contrato TEXT, tipo_proc TEXT, objeto TEXT,
    descricao TEXT, adj_nif TEXT, adjudicante TEXT, adjudicatarios TEXT, data_pub TEXT,
    data_celebracao TEXT, preco REAL, preco_base REAL, cpvs TEXT, cpv TEXT, cpv_all TEXT,
    prazo_dias INTEGER, local TEXT, nuts TEXT, concorrentes TEXT, n_concorrentes INTEGER,
    pecas_url TEXT, anuncio_id INTEGER, ano INTEGER
);
CREATE INDEX IF NOT EXISTS ix_ct_data ON contratos(data_celebracao);
CREATE INDEX IF NOT EXISTS ix_ct_adj ON contratos(adj_nif);
CREATE INDEX IF NOT EXISTS ix_ct_ano ON contratos(ano);
CREATE TABLE IF NOT EXISTS contrato_win (contrato_id INTEGER, nif TEXT, nome TEXT);
CREATE INDEX IF NOT EXISTS ix_win_nif ON contrato_win(nif);
CREATE INDEX IF NOT EXISTS ix_win_ct ON contrato_win(contrato_id);
CREATE VIRTUAL TABLE IF NOT EXISTS contratos_fts USING fts5(
    texto, entidade, empresas, tokenize="unicode61 remove_diacritics 2");

CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""

CONCORRENCIAIS = ("Concurso público", "Concurso limitado por prévia qualificação",
                  "Concurso público simplificado", "Consulta Prévia", "Consulta Prévia Simplificada",
                  "Procedimento de negociação", "Diálogo concorrencial", "Parceria para a inovação")


# adjudicatário: o NIF quando o há; o IMPIC põe "-" para pessoas singulares e empresas
# estrangeiras, e esses agrupam-se pelo nome (senão milhares de contratos parecem de um só)
WIN_KEY = "CASE WHEN w.nif GLOB '[0-9]*' THEN w.nif ELSE 'nome:' || w.nome END"
WIN_NIF = "CASE WHEN w.nif GLOB '[0-9]*' THEN w.nif END"


def connect(path: str, readonly: bool = False) -> sqlite3.Connection:
    if readonly:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False, timeout=30)
    else:
        db = sqlite3.connect(path, check_same_thread=False, timeout=30)
        db.executescript(SCHEMA)
        _migrate(db)
    db.row_factory = sqlite3.Row
    return db


def _migrate(db) -> None:
    """v2: o primeiro adjudicatário de cada contrato fica no próprio contrato (win_key, win_nif,
    win_nome), para as contas por adjudicatário não precisarem de juntar tabelas."""
    cols = {r[1] for r in db.execute("PRAGMA table_info(contratos)")}
    missing = [c for c in ("win_key", "win_nif", "win_nome") if c not in cols]
    if missing:
        for c in missing:
            db.execute(f"ALTER TABLE contratos ADD COLUMN {c} TEXT")
        db.execute(f"""UPDATE contratos SET (win_key, win_nif, win_nome) = (
            SELECT {WIN_KEY}, {WIN_NIF}, w.nome FROM contrato_win w
            WHERE w.contrato_id = contratos.id ORDER BY w.rowid LIMIT 1)""")
        db.commit()
    db.execute("CREATE INDEX IF NOT EXISTS ix_ct_win ON contratos(win_key)")
    db.execute("CREATE INDEX IF NOT EXISTS ix_ct_cpv ON contratos(cpv)")
    # índice "de cobertura" da visão do ano: as contas por ano leem só o índice, não as linhas
    # inteiras (que têm o JSON dos adjudicatários, concorrentes e CPV)
    db.execute("CREATE INDEX IF NOT EXISTS ix_ct_view ON contratos(data_celebracao, preco, tipo_proc,"
               " win_key, adj_nif, cpv, cpv_all)")
    db.commit()


def meta_get(db, k: str, default=None):
    r = db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return json.loads(r[0]) if r else default


def meta_set(db, k: str, v) -> None:
    db.execute("INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)", (k, json.dumps(v, ensure_ascii=False)))


def _cpv_all(cpvs: list[dict]) -> str:
    return " " + " ".join(c["code"] for c in cpvs) + " "


# ------------------------------------------------------------------ escrita
def upsert_notices(db, items, commit: bool = True) -> int:
    n = 0
    for a in items:
        db.execute("DELETE FROM anuncios_fts WHERE rowid=?", (a["id"],))
        db.execute("INSERT OR REPLACE INTO anuncios (id, n_anuncio, data_pub, nif, entidade, descricao, url_dr,"
                   " tipo_acto, tipo_contrato, preco_base, cpvs, cpv, cpv_all, modelo, prazo_dias, data_limite,"
                   " pecas_url, lotes, acordo_quadro, anterior, ano) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            a["id"], a["n_anuncio"], a["data_pub"], a["nif"], a["entidade"], a["descricao"], a["url_dr"],
            a["tipo_acto"], a["tipo_contrato"], a["preco_base"], json.dumps(a["cpvs"], ensure_ascii=False),
            a["cpv"], _cpv_all(a["cpvs"]), a["modelo"], a["prazo_dias"], a["data_limite"], a["pecas_url"],
            a["lotes"], int(a["acordo_quadro"]), a["anterior"], a["ano"]))
        db.execute("INSERT INTO anuncios_fts (rowid, descricao, entidade, cpv_desc) VALUES (?,?,?,?)",
                   (a["id"], a["descricao"], a["entidade"], " ".join(c["desc"] for c in a["cpvs"])))
        n += 1
        if commit and n % 5000 == 0:
            db.commit()
    if commit:
        db.commit()
    return n


def upsert_contracts(db, items, commit: bool = True) -> int:
    n = 0
    for c in items:
        db.execute("DELETE FROM contratos_fts WHERE rowid=?", (c["id"],))
        db.execute("DELETE FROM contrato_win WHERE contrato_id=?", (c["id"],))
        db.execute("INSERT OR REPLACE INTO contratos (id, n_anuncio, tipo_contrato, tipo_proc, objeto, descricao,"
                   " adj_nif, adjudicante, adjudicatarios, data_pub, data_celebracao, preco, preco_base, cpvs, cpv,"
                   " cpv_all, prazo_dias, local, nuts, concorrentes, n_concorrentes, pecas_url, anuncio_id, ano)"
                   " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            c["id"], c["n_anuncio"], c["tipo_contrato"], c["tipo_proc"], c["objeto"], c["descricao"],
            c["adj_nif"], c["adjudicante"], json.dumps(c["adjudicatarios"], ensure_ascii=False),
            c["data_pub"], c["data_celebracao"], c["preco"], c["preco_base"],
            json.dumps(c["cpvs"], ensure_ascii=False), c["cpv"], _cpv_all(c["cpvs"]), c["prazo_dias"],
            c["local"], c["nuts"], json.dumps(c["concorrentes"], ensure_ascii=False), len(c["concorrentes"]),
            c["pecas_url"], c["anuncio_id"], c["ano"]))
        for w in c["adjudicatarios"]:
            db.execute("INSERT INTO contrato_win VALUES (?,?,?)", (c["id"], w["nif"], w["nome"]))
        if c["adjudicatarios"]:
            w0 = c["adjudicatarios"][0]
            nif = w0["nif"] if (w0["nif"] or "").isdigit() else None
            db.execute("UPDATE contratos SET win_key=?, win_nif=?, win_nome=? WHERE id=?",
                       (nif or f'nome:{w0["nome"]}', nif, w0["nome"], c["id"]))
        texto = c["objeto"] if c["descricao"] in ("", c["objeto"]) else f'{c["objeto"]} {c["descricao"]}'
        db.execute("INSERT INTO contratos_fts (rowid, texto, entidade, empresas) VALUES (?,?,?,?)",
                   (c["id"], texto + " " + " ".join(x["desc"] for x in c["cpvs"]), c["adjudicante"],
                    " ".join(w["nome"] for w in c["adjudicatarios"])))
        n += 1
        if commit and n % 5000 == 0:
            db.commit()
    if commit:
        db.commit()
    return n


def delete_year(db, table: str, year: int, commit: bool = True) -> None:
    """Antes de reimportar um ano: some o que o IMPIC tirou (contratos anulados, etc.)."""
    assert table in ("anuncios", "contratos")
    ids = [r[0] for r in db.execute(f"SELECT id FROM {table} WHERE ano=?", (year,))]
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        q = ",".join("?" * len(chunk))
        db.execute(f"DELETE FROM {table}_fts WHERE rowid IN ({q})", chunk)
        if table == "contratos":
            db.execute(f"DELETE FROM contrato_win WHERE contrato_id IN ({q})", chunk)
    db.execute(f"DELETE FROM {table} WHERE ano=?", (year,))
    if commit:
        db.commit()


# ------------------------------------------------------------------ leitura
def fts_query(text: str) -> str | None:
    """Palavras do utilizador → consulta FTS5 segura (todas as palavras, prefixo)."""
    words = [w for w in "".join(ch if ch.isalnum() else " " for ch in (text or "")).split() if len(w) > 1]
    return " ".join(f'"{w}"*' for w in words[:12]) or None


def _cpv_clause(prefixes: list[str], col: str = "cpv_all") -> tuple[str, list]:
    if not prefixes:
        return "", []
    return "(" + " OR ".join(f"{col} LIKE ?" for _ in prefixes) + ")", [f"% {p}%" for p in prefixes]


def _notice_out(r) -> dict:
    d = dict(r)
    d["cpvs"] = json.loads(d["cpvs"] or "[]")
    d["acordo_quadro"] = bool(d["acordo_quadro"])
    d.pop("cpv_all", None)
    return d


def notices(db, q: str = "", prefixes: list[str] | None = None, estado: str = "abertos",
            min_price: float | None = None, max_price: float | None = None, closes_in: int | None = None,
            tipo: str = "", nif: str = "", sort: str = "prazo", limit: int = 200, offset: int = 0,
            today: date | None = None) -> dict:
    today = today or date.today()
    where, args = ["a.tipo_acto NOT LIKE 'Declaração de retificação%'",
                   "NOT EXISTS (SELECT 1 FROM anuncios b WHERE b.anterior = a.id)"], []
    if estado == "abertos":
        where.append("a.data_limite >= ?")
        args.append(today.isoformat())
    elif estado == "fechados":
        where.append("a.data_limite < ?")
        args.append(today.isoformat())
    fq = fts_query(q)
    if fq:
        where.append("a.id IN (SELECT rowid FROM anuncios_fts WHERE anuncios_fts MATCH ?)")
        args.append(fq)
    c, ca = _cpv_clause(prefixes or [], "a.cpv_all")
    if c:
        where.append(c)
        args += ca
    if min_price is not None:
        where.append("a.preco_base >= ?")
        args.append(min_price)
    if max_price is not None:
        where.append("a.preco_base <= ?")
        args.append(max_price)
    if closes_in:
        where.append("a.data_limite <= ?")
        args.append((today + timedelta(days=closes_in)).isoformat())
    if tipo:
        where.append("a.tipo_contrato LIKE ?")
        args.append(f"%{tipo}%")
    if nif:
        where.append("a.nif = ?")
        args.append(nif)
    order = {"prazo": "a.data_limite ASC, a.preco_base DESC",
             "preco": "a.preco_base IS NULL, a.preco_base DESC",
             "recentes": "a.data_pub DESC, a.id DESC"}.get(sort, "a.data_limite ASC")
    w = " AND ".join(where)
    total = db.execute(f"SELECT COUNT(*), SUM(a.preco_base) FROM anuncios a WHERE {w}", args).fetchone()
    items = [_notice_out(r) for r in db.execute(
        f"SELECT a.* FROM anuncios a WHERE {w} ORDER BY {order} LIMIT ? OFFSET ?", args + [limit, offset])]
    return {"total": total[0], "valor": total[1] or 0, "items": items}


def _contract_out(r) -> dict:
    d = dict(r)
    for k in ("adjudicatarios", "cpvs", "concorrentes"):
        d[k] = json.loads(d[k] or "[]")
    d.pop("cpv_all", None)
    return d


def contracts(db, q: str = "", prefixes: list[str] | None = None, proc: str = "",
              min_price: float | None = None, year: int | None = None, adj_nif: str = "",
              win_nif: str = "", sort: str = "recentes", limit: int = 200, offset: int = 0,
              celebrado: int | None = None) -> dict:
    where, args = ["1=1"], []
    fq = fts_query(q)
    if fq:
        where.append("c.id IN (SELECT rowid FROM contratos_fts WHERE contratos_fts MATCH ?)")
        args.append(fq)
    cl, ca = _cpv_clause(prefixes or [], "c.cpv_all")
    if cl:
        where.append(cl)
        args += ca
    if proc == "concorrencial":
        where.append(f"c.tipo_proc IN ({','.join('?' * len(CONCORRENCIAIS))})")
        args += list(CONCORRENCIAIS)
    elif proc == "direto":
        where.append("c.tipo_proc LIKE 'Ajuste%'")
    elif proc == "acordo":
        where.append("c.tipo_proc LIKE '%acordo-quadro%'")
    if min_price is not None:
        where.append("c.preco >= ?")
        args.append(min_price)
    if year:
        where.append("c.ano = ?")
        args.append(year)
    if celebrado:
        where.append("c.data_celebracao >= ? AND c.data_celebracao < ?")
        args += [f"{celebrado}-01-01", f"{celebrado + 1}-01-01"]
    if adj_nif:
        where.append("c.adj_nif = ?")
        args.append(adj_nif)
    if win_nif:
        where.append("c.id IN (SELECT contrato_id FROM contrato_win WHERE nif = ?)")
        args.append(win_nif)
    w = " AND ".join(where)
    order = {"recentes": "c.data_celebracao DESC, c.id DESC", "preco": "c.preco DESC"}.get(sort, "c.data_celebracao DESC")
    tot = db.execute(f"SELECT COUNT(*), SUM(c.preco) FROM contratos c WHERE {w}", args).fetchone()
    items = [_contract_out(r) for r in db.execute(
        f"SELECT c.* FROM contratos c WHERE {w} ORDER BY {order} LIMIT ? OFFSET ?", args + [limit, offset])]
    winners = [dict(r) for r in db.execute(
        f"SELECT c.win_key AS chave, MAX(c.win_nif) AS nif, COUNT(*) AS n, SUM(c.preco) AS valor FROM contratos c"
        f" WHERE {w} AND c.win_key IS NOT NULL GROUP BY c.win_key ORDER BY valor DESC LIMIT 15", args)]
    for x in winners:
        x["nome"] = _top_name(db, w, args, x.pop("chave"))
    buyers = [dict(r) for r in db.execute(
        f"SELECT c.adj_nif AS nif, MAX(c.adjudicante) AS nome, COUNT(*) AS n, SUM(c.preco) AS valor"
        f" FROM contratos c WHERE {w} GROUP BY c.adj_nif ORDER BY valor DESC LIMIT 15", args)]
    procs = [dict(r) for r in db.execute(
        f"SELECT c.tipo_proc AS tipo, COUNT(*) AS n, SUM(c.preco) AS valor FROM contratos c WHERE {w}"
        f" GROUP BY c.tipo_proc ORDER BY valor DESC LIMIT 8", args)]
    return {"total": tot[0], "valor": tot[1] or 0, "items": items,
            "top_adjudicatarios": winners, "top_adjudicantes": buyers, "procedimentos": procs}


def _top_name(db, w: str, args: list, key: str, extra: str = "", extra_args=()) -> str:
    """A grafia mais frequente de um adjudicatário (o mesmo NIF aparece escrito de várias maneiras)."""
    r = db.execute(f"SELECT c.win_nome, COUNT(*) AS n FROM contratos c WHERE {w} AND c.win_key = ? {extra}"
                   f" GROUP BY c.win_nome ORDER BY n DESC, c.win_nome LIMIT 1", args + [key] + list(extra_args)).fetchone()
    return r[0] if r else ""


_CPV: dict[str, str] = {}


def _cpv_desc(db, code: str) -> str:
    if code in _CPV:
        return _CPV[code]
    r = db.execute("SELECT json_extract(j.value, '$.desc') FROM contratos c, json_each(c.cpvs) j"
                   " WHERE c.cpv = ? AND json_extract(j.value, '$.code') = ? LIMIT 1", (code, code)).fetchone()
    _CPV[code] = (r[0] if r else "") or code
    return _CPV[code]


def _year_where(year: int, prefixes: list[str] | None, proc: str) -> tuple[str, list]:
    where = ["c.data_celebracao >= ?", "c.data_celebracao < ?"]
    args: list = [f"{year}-01-01", f"{year + 1}-01-01"]
    cl, ca = _cpv_clause(prefixes or [], "c.cpv_all")
    if cl:
        where.append(cl)
        args += ca
    if proc == "concorrencial":
        where.append(f"c.tipo_proc IN ({','.join('?' * len(CONCORRENCIAIS))})")
        args += list(CONCORRENCIAIS)
    elif proc == "direto":
        where.append("c.tipo_proc LIKE 'Ajuste%'")
    elif proc == "acordo":
        where.append("c.tipo_proc LIKE '%acordo-quadro%'")
    return " AND ".join(where), args


def year_view(db, year: int, prefixes: list[str] | None = None, proc: str = "", top: int = 25) -> dict:
    """Contratos celebrados no ano civil `year` (pela data de celebração): totais, por mês, por
    âmbito (CPV principal), quem ganha (1.º adjudicatário de cada contrato), quem compra e por
    procedimento."""
    w, args = _year_where(year, prefixes, proc)
    q = lambda sql, extra=(): [dict(r) for r in db.execute(sql, args + list(extra))]
    tot = q(f"SELECT COUNT(*) AS contratos, COALESCE(SUM(c.preco), 0) AS valor, MAX(c.data_celebracao) AS ultimo_dia,"
            f" COALESCE(SUM(CASE WHEN c.tipo_proc LIKE 'Ajuste%' THEN c.preco END), 0) AS valor_direto,"
            f" COUNT(DISTINCT c.win_key) AS adjudicatarios, COUNT(DISTINCT c.adj_nif) AS entidades"
            f" FROM contratos c WHERE {w}")[0]
    n = tot["contratos"]
    tot["mediana"] = db.execute(f"SELECT c.preco FROM contratos c WHERE {w} ORDER BY c.preco LIMIT 1 OFFSET ?",
                                args + [(n - 1) // 2]).fetchone()[0] if n else None
    tot["pct_direto"] = round(100 * tot["valor_direto"] / tot["valor"], 1) if tot["valor"] else 0
    por_mes = q(f"SELECT substr(c.data_celebracao, 1, 7) AS mes, COUNT(*) AS contratos, SUM(c.preco) AS valor"
                f" FROM contratos c WHERE {w} GROUP BY mes ORDER BY mes")
    ambitos = q(f"SELECT c.cpv, COUNT(*) AS contratos, SUM(c.preco) AS valor FROM contratos c WHERE {w}"
                f" GROUP BY c.cpv ORDER BY valor DESC LIMIT 12")
    for a in ambitos:
        a["ambito"] = _cpv_desc(db, a["cpv"])
    ganha = q(f"SELECT c.win_key AS chave, CASE WHEN c.win_key GLOB '[0-9]*' THEN c.win_key END AS nif,"
              f" COUNT(*) AS contratos, SUM(c.preco) AS valor,"
              f" COUNT(DISTINCT c.adj_nif) AS entidades FROM contratos c WHERE {w} AND c.win_key IS NOT NULL"
              f" GROUP BY c.win_key ORDER BY valor DESC LIMIT ?", [top])
    for g in ganha:
        g["nome"] = _top_name(db, w, args, g["chave"])
        r = db.execute(f"SELECT c.cpv FROM contratos c WHERE {w} AND c.win_key = ? GROUP BY c.cpv"
                       f" ORDER BY SUM(c.preco) DESC LIMIT 1", args + [g["chave"]]).fetchone()
        g["ambito_principal"] = _cpv_desc(db, r[0]) if r else ""
    compra = q(f"SELECT c.adj_nif AS nif, COUNT(*) AS contratos, SUM(c.preco) AS valor,"
               f" COUNT(DISTINCT c.win_key) AS adjudicatarios,"
               f" COALESCE(SUM(CASE WHEN c.tipo_proc LIKE 'Concurso público%' OR c.tipo_proc LIKE 'Concurso limitado%'"
               f"   THEN c.preco END), 0) AS valor_concurso"
               f" FROM contratos c WHERE {w} GROUP BY c.adj_nif ORDER BY valor DESC LIMIT 30")
    for e in compra:
        e["nome"] = entity_name(db, e["nif"]) or e["nif"]
        r = db.execute(f"SELECT c.win_key, SUM(c.preco) AS v FROM contratos c WHERE {w} AND c.adj_nif = ?"
                       f" AND c.win_key IS NOT NULL GROUP BY c.win_key ORDER BY v DESC LIMIT 1", args + [e["nif"]]).fetchone()
        e["principal"] = _top_name(db, w, args, r[0], "AND c.adj_nif = ?", [e["nif"]]) if r else ""
        e["pct_principal"] = round(100 * r[1] / e["valor"], 1) if r and e["valor"] else 0
        e["pct_concurso"] = round(100 * e["valor_concurso"] / e["valor"], 1) if e["valor"] else 0
    procs = q(f"SELECT c.tipo_proc AS procedimento, COUNT(*) AS contratos, SUM(c.preco) AS valor"
              f" FROM contratos c WHERE {w} GROUP BY c.tipo_proc ORDER BY valor DESC")
    for p in procs:
        p["pct_valor"] = round(100 * (p["valor"] or 0) / tot["valor"], 1) if tot["valor"] else 0
    return {"ano": year, "resumo": tot, "por_mes": por_mes, "ambitos": ambitos, "adjudicatarios": ganha,
            "entidades": compra, "procedimentos": procs}


def entity_winners(db, nif: str, year: int, prefixes: list[str] | None = None, proc: str = "") -> dict:
    """Todos os vencedores de uma entidade adjudicante no ano, com o mesmo filtro da visão do ano."""
    w, args = _year_where(year, prefixes, proc)
    rows = [dict(r) for r in db.execute(
        f"SELECT c.win_key AS chave, CASE WHEN c.win_key GLOB '[0-9]*' THEN c.win_key END AS nif,"
        f" COUNT(*) AS contratos, SUM(c.preco) AS valor,"
        f" SUM(c.tipo_proc LIKE 'Concurso%') AS n_concurso, SUM(c.tipo_proc LIKE 'Consulta%') AS n_consulta,"
        f" SUM(c.tipo_proc LIKE 'Ajuste%') AS n_direto, SUM(c.tipo_proc LIKE '%acordo-quadro%') AS n_acordo"
        f" FROM contratos c WHERE {w} AND c.adj_nif = ? AND c.win_key IS NOT NULL"
        f" GROUP BY c.win_key ORDER BY valor DESC", args + [nif])]
    total = sum(r["valor"] or 0 for r in rows)
    for r in rows:
        r["pct_valor"] = round(100 * (r["valor"] or 0) / total, 1) if total else 0
        r["nome"] = _top_name(db, w, args, r["chave"], "AND c.adj_nif = ?", [nif])
        top = db.execute(f"SELECT c.cpv FROM contratos c WHERE {w} AND c.adj_nif = ? AND c.win_key = ?"
                         f" GROUP BY c.cpv ORDER BY SUM(c.preco) DESC LIMIT 1", args + [nif, r["chave"]]).fetchone()
        r["ambito_principal"] = _cpv_desc(db, top[0]) if top else ""
    return {"nif": nif, "nome": entity_name(db, nif), "ano": year, "valor": total,
            "contratos": sum(r["contratos"] for r in rows), "vencedores": rows}


def entity_name(db, nif: str) -> str | None:
    r = db.execute("SELECT entidade FROM anuncios WHERE nif=? LIMIT 1", (nif,)).fetchone() \
        or db.execute("SELECT adjudicante FROM contratos WHERE adj_nif=? LIMIT 1", (nif,)).fetchone() \
        or db.execute("SELECT nome FROM contrato_win WHERE nif=? LIMIT 1", (nif,)).fetchone()
    return r[0] if r else None


def counts(db) -> dict:
    return {"anuncios": db.execute("SELECT COUNT(*) FROM anuncios").fetchone()[0],
            "contratos": db.execute("SELECT COUNT(*) FROM contratos").fetchone()[0],
            "anos_anuncios": [r[0] for r in db.execute("SELECT DISTINCT ano FROM anuncios ORDER BY ano DESC")],
            "anos_contratos": [r[0] for r in db.execute("SELECT DISTINCT ano FROM contratos ORDER BY ano DESC")]}
