"""Testes (unittest da biblioteca padrão; também correm com pytest).

    python3 -m unittest discover -s tests -v
"""
import json
import os
import tempfile
import unittest
import urllib.error
import urllib.request
import zipfile
from datetime import date, timedelta
from xml.sax.saxutils import escape

from app import impic, store, sync
from app.config import Config
from app.xlsx import excel_date, rows


def serial(d: date) -> str:
    return str((d - date(1899, 12, 30)).days)


def make_xlsx(path: str, header: list[str], data: list[list]) -> None:
    """xlsx mínimo com strings partilhadas (como os do IMPIC)."""
    strings: list[str] = []

    def cell(ref, v):
        if v is None:
            return ""
        if isinstance(v, (int, float)):
            return f'<c r="{ref}"><v>{v}</v></c>'
        strings.append(str(v))
        return f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>'

    cols = [chr(65 + i) if i < 26 else "A" + chr(65 + i - 26) for i in range(len(header))]
    xml_rows = []
    for n, r in enumerate([header] + data, 1):
        xml_rows.append(f'<row r="{n}">' + "".join(cell(f"{c}{n}", v) for c, v in zip(cols, r)) + "</row>")
    sheet = ('<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             f'<sheetData>{"".join(xml_rows)}</sheetData></worksheet>')
    sst = ('<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
           + "".join(f"<si><t>{escape(s)}</t></si>" for s in strings) + "</sst>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", sheet)
        z.writestr("xl/sharedStrings.xml", sst)


TODAY = date.today()
AN_HDR = ["nAnuncio", "IdIncm", "dataPublicacao", "nifEntidade", "designacaoEntidade", "descricaoAnuncio", "url",
          "numDR", "serie", "tipoActo", "tiposContrato", "PrecoBase", "CPVs", "modeloAnuncio", "Ano", "CriterAmbient",
          "PrazoPropostas", "PecasProcedimento", "DataLimitePropostas", "Lotes", "InfoLote", "AcordoQuadro",
          "sistemaAquisicaoDinamico", "anuncioAnterior", "IDAnuncio"]


def an_row(i, desc, cpvs, limite, preco="10000", acto="Anúncio de procedimento", anterior=None, nif="500000001"):
    return [f"{i}/2026", 1, serial(TODAY - timedelta(days=5)), nif, "Município de Teste", desc,
            f"https://files.diariodarepublica.pt/x{i}.pdf", 1, 2, acto, "Aquisição de serviços", preco, cpvs,
            "Concurso público", 2026, "Não", 20, f"https://www.acingov.pt/p{i}", serial(limite),
            "numLot=1|designacaoLote=Lote 1", None, "Não", "Não",
            f"antIDAnuncio={anterior}|antNAnuncio=1/2026" if anterior else None, i]


CT_HDR = ["idcontrato", "nAnuncio", "TipoAnuncio", "idINCM", "tipoContrato", "idprocedimento", "tipoprocedimento",
          "objectoContrato", "descContrato", "adjudicante", "adjudicatarios", "dataPublicacao", "dataCelebracaoContrato",
          "precoContratual", "CPV", "prazoExecucao", "LocalExecucao", "fundamentacao", "ProcedimentoCentralizado",
          "numAcordoQuadro", "DescrAcordoQuadro", "precoBaseProcedimento", "dataDecisaoAdjudicacao", "dataFechoContrato",
          "PrecoTotalEfetivo", "regime", "justifNReducEscrContrato", "tipoFimContrato", "CritMateriais", "concorrentes",
          "linkPecasProc", "Observacoes", "ContratEcologico", "Ano", "fundamentAjusteDireto", "ultActuliza", "NUTs",
          "Lotes", "compraConjunta", "TipoMEC", "EntidadesConvidadas", "CausasAlteraPrazo", "CausasAlteraPreco",
          "IDAnuncio", "estadoContrato", "precoEstimadoProc", "Ocorrencias", "Info"]


def ct_row(i, obj, cpv, proc, preco, win_nif="510000001", win="Empresa A, Lda", adj_nif="500000001"):
    row = {h: None for h in CT_HDR}
    row.update({
        "idcontrato": i, "tipoContrato": "Aquisição de serviços", "tipoprocedimento": proc, "objectoContrato": obj,
        "descContrato": obj, "adjudicante": f"nifEntContrato={adj_nif}|descEntContrato=Município de Teste",
        "adjudicatarios": f"nifEntContrato={win_nif}|descEntContrato={win}|codPaisEntContrato=PRT|adjudicatarioPME=Sim",
        "dataPublicacao": serial(TODAY - timedelta(days=30)), "dataCelebracaoContrato": serial(TODAY - timedelta(days=40)),
        "precoContratual": preco, "precoBaseProcedimento": preco * 1.25,
        "CPV": f"cpvID={cpv}-1|cpvdescricao=Serviço {cpv}|cpvValor={preco}|CPVObjeto=Principal",
        "prazoExecucao": 365, "LocalExecucao": "Portugal", "Ano": 2026, "NUTs": "PT11A - Área Metropolitana do Porto",
        "concorrentes": f"{win_nif}-{win}\n510000002-Empresa B, SA", "linkPecasProc": "https://www.acingov.pt/c",
    })
    return [row[h] for h in CT_HDR]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.cfg = Config(db_path=os.path.join(self.dir, "t.db"), work_dir=self.dir, host="127.0.0.1", port=0)
        self.db = store.connect(self.cfg.db_path)
        self.an = os.path.join(self.dir, "anuncios2026.xlsx")
        make_xlsx(self.an, AN_HDR, [
            an_row(1, "Aquisição de licenças de software de gestão documental",
                   "48311000-1 - Software de gestão documental\n72260000-5 - Serviços relacionados com software",
                   TODAY + timedelta(days=10), "150000"),
            an_row(2, "Empreitada de requalificação da escola", "45214200-2 - Construção de escolas",
                   TODAY + timedelta(days=20), "900000"),
            an_row(3, "Serviços de consultoria em gestão — versão antiga", "79411000-8 - Consultoria em gestão",
                   TODAY + timedelta(days=5), "Inexistente"),
            an_row(4, "Serviços de consultoria em gestão", "79411000-8 - Consultoria em gestão",
                   TODAY + timedelta(days=8), "Inexistente", acto="Anúncio de Alteração", anterior=3),
            an_row(5, "Formação em informática (fechado)", "80533100-0 - Formação informática",
                   TODAY - timedelta(days=2)),
        ])
        self.ct = os.path.join(self.dir, "contratos2026.xlsx")
        make_xlsx(self.ct, CT_HDR, [
            ct_row(101, "Manutenção do ERP municipal", "72267000", "Concurso público", 80000.0),
            ct_row(102, "Auditoria às contas", "79212000", "Ajuste Direto Regime Geral", 19000.0,
                   win_nif="510000003", win="Auditores & Associados"),
            ct_row(103, "Fornecimento de refeições", "55520000", "Concurso público", 500000.0),
        ])

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def load(self):
        store.upsert_notices(self.db, impic.read(self.an, "anuncios"))
        store.upsert_contracts(self.db, impic.read(self.ct, "contratos", self.cfg.prefixes))


class TestParse(Base):
    def test_xlsx_and_dates(self):
        r = list(rows(self.an))
        self.assertEqual(len(r), 5)
        self.assertEqual(r[0]["designacaoEntidade"], "Município de Teste")
        self.assertEqual(excel_date(serial(date(2026, 11, 18))), date(2026, 11, 18))
        self.assertEqual(excel_date("2026-03-01"), date(2026, 3, 1))
        self.assertIsNone(excel_date(""))

    def test_notice_and_contract_normalization(self):
        a = [impic.notice(x) for x in rows(self.an)]
        self.assertEqual(a[0]["cpvs"][0], {"code": "48311000", "desc": "Software de gestão documental"})
        self.assertEqual(a[0]["preco_base"], 150000.0)
        self.assertIsNone(a[2]["preco_base"])                       # "Inexistente"
        self.assertEqual(a[3]["anterior"], 3)
        self.assertEqual(a[0]["data_limite"], (TODAY + timedelta(days=10)).isoformat())
        c = impic.contract(next(rows(self.ct)))
        self.assertEqual((c["adj_nif"], c["cpv"], c["preco"]), ("500000001", "72267000", 80000.0))
        self.assertEqual(c["adjudicatarios"][0]["nome"], "Empresa A, Lda")
        self.assertTrue(c["adjudicatarios"][0]["pme"])
        self.assertEqual([b["nif"] for b in c["concorrentes"]], ["510000001", "510000002"])

    def test_contracts_filtered_by_area(self):
        self.load()
        self.assertEqual(store.counts(self.db)["contratos"], 2)     # refeições (CPV 55) fica de fora
        self.assertEqual(store.counts(self.db)["anuncios"], 5)      # anúncios: todos


class TestQueries(Base):
    def test_open_notices(self):
        self.load()
        r = store.notices(self.db, prefixes=self.cfg.prefixes)
        # abertos nas áreas: software (48/72) e a alteração (79) — a versão antiga e o fechado não
        self.assertEqual([a["id"] for a in r["items"]], [4, 1])     # por prazo
        self.assertEqual(store.notices(self.db, prefixes=[])["total"], 3)
        self.assertEqual(store.notices(self.db, prefixes=[], estado="fechados")["items"][0]["id"], 5)
        self.assertEqual(store.notices(self.db, q="gestao documental", prefixes=[])["items"][0]["id"], 1)  # sem acentos
        self.assertEqual(store.notices(self.db, prefixes=[], min_price=200000)["items"][0]["id"], 2)
        self.assertEqual(store.notices(self.db, prefixes=[], closes_in=9)["total"], 1)
        self.assertEqual(store.notices(self.db, prefixes=["45"])["items"][0]["id"], 2)

    def test_contracts_and_rankings(self):
        self.load()
        r = store.contracts(self.db, prefixes=self.cfg.prefixes)
        self.assertEqual((r["total"], r["valor"]), (2, 99000.0))
        self.assertEqual(r["top_adjudicatarios"][0]["nome"], "Empresa A, Lda")
        self.assertEqual(store.contracts(self.db, proc="direto")["items"][0]["id"], 102)
        self.assertEqual(store.contracts(self.db, proc="concorrencial")["items"][0]["id"], 101)
        self.assertEqual(store.contracts(self.db, win_nif="510000003")["total"], 1)
        self.assertEqual(store.contracts(self.db, q="auditores")["total"], 1)       # nome da empresa
        self.assertEqual(store.contracts(self.db, adj_nif="500000001")["total"], 2)
        self.assertEqual(store.entity_name(self.db, "510000003"), "Auditores & Associados")

    def test_reimport_replaces_year(self):
        self.load()
        store.delete_year(self.db, "contratos", 2026)
        self.assertEqual(store.counts(self.db)["contratos"], 0)
        self.assertEqual(store.contracts(self.db, q="auditoria")["total"], 0)       # FTS limpo também
        self.load()
        self.assertEqual(store.counts(self.db)["contratos"], 2)


class TestYearView(Base):
    def test_year_view_and_entity(self):
        self.load()
        # um contrato sem NIF de adjudicatário ("-") fica pelo nome, sem se juntar a outros
        c = impic.contract(next(rows(self.ct)))
        c.update(id=999, adjudicatarios=[{"nif": "-", "nome": "Fulano de Tal", "pais": "PRT", "pme": False}], preco=5000.0)
        store.upsert_contracts(self.db, [c])
        y = TODAY - timedelta(days=40)
        v = store.year_view(self.db, y.year, self.cfg.prefixes)
        self.assertEqual(v["resumo"]["contratos"], 3)
        self.assertEqual(v["resumo"]["valor"], 80000.0 + 19000.0 + 5000.0)
        self.assertEqual(v["resumo"]["adjudicatarios"], 3)
        self.assertAlmostEqual(v["resumo"]["pct_direto"], round(100 * 19000 / 104000, 1))
        self.assertEqual(v["resumo"]["mediana"], 19000.0)
        self.assertEqual([g["nome"] for g in v["adjudicatarios"]], ["Empresa A, Lda", "Auditores & Associados", "Fulano de Tal"])
        self.assertIsNone(v["adjudicatarios"][2]["nif"])
        self.assertEqual(v["adjudicatarios"][0]["ambito_principal"], "Serviço 72267000")
        e = v["entidades"][0]
        self.assertEqual((e["nif"], e["contratos"], e["adjudicatarios"], e["principal"]), ("500000001", 3, 3, "Empresa A, Lda"))
        self.assertEqual(e["pct_concurso"], round(100 * 85000 / 104000, 1))
        self.assertEqual([m["mes"] for m in v["por_mes"]], [y.strftime("%Y-%m")])
        self.assertEqual(store.year_view(self.db, y.year, self.cfg.prefixes, proc="direto")["resumo"]["contratos"], 1)
        self.assertEqual(store.year_view(self.db, y.year - 1, self.cfg.prefixes)["resumo"]["contratos"], 0)
        w = store.entity_winners(self.db, "500000001", y.year, self.cfg.prefixes)
        self.assertEqual((w["contratos"], len(w["vencedores"])), (3, 3))
        self.assertEqual(w["vencedores"][0]["n_concurso"], 1)
        self.assertEqual(w["vencedores"][1]["n_direto"], 1)
        self.assertEqual(sum(x["pct_valor"] for x in w["vencedores"]), 100.0)
        self.assertEqual(store.contracts(self.db, celebrado=y.year)["total"], 3)
        self.assertEqual(store.contracts(self.db, celebrado=y.year + 1)["total"], 0)

    def test_migration_fills_first_winner(self):
        self.load()
        self.db.execute("DROP INDEX ix_ct_win")
        self.db.execute("DROP INDEX ix_ct_view")
        for c in ("win_key", "win_nif", "win_nome"):              # base de dados da v1
            self.db.execute(f"ALTER TABLE contratos DROP COLUMN {c}")
        self.db.commit()
        db2 = store.connect(self.cfg.db_path)
        keys = sorted(r[0] for r in db2.execute("SELECT win_key FROM contratos"))
        self.assertEqual(keys, ["510000001", "510000003"])
        db2.close()

    def test_api(self):
        from app import web
        self.load()
        srv = web.start(self.cfg)
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        get = lambda p: json.loads(urllib.request.urlopen(base + p).read())
        y = (TODAY - timedelta(days=40)).year
        try:
            self.assertEqual(get(f"/api/ano?ano={y}")["resumo"]["contratos"], 2)
            self.assertEqual(get(f"/api/ano/entidade/500000001?ano={y}")["contratos"], 2)
            self.assertEqual(get(f"/api/contratos?celebrado={y}")["total"], 2)
            c = get("/api/config")
            self.assertEqual(len(c["divisoes"]), 45)
            self.assertEqual(c["divisoes"]["45"], "Obras de construção")
            self.assertEqual(get(f"/api/ano?ano={y}&area=cpv:79")["resumo"]["contratos"], 1)
            self.assertEqual(get(f"/api/ano?ano={y}&area=cpv:72")["resumo"]["contratos"], 1)
            self.assertEqual(get("/api/anuncios?area=cpv:45")["total"], 1)
            for bad in ("/api/ano?ano=1800", "/api/ano?proc=x", "/api/ano/entidade/123", "/api/ano?area=cpv:99"):
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    urllib.request.urlopen(base + bad)
                self.assertIn(cm.exception.code, (400, 404))
        finally:
            srv.shutdown()
            srv.server_close()


class TestSync(Base):
    def fake_fetch(self, url):
        def res(kind, year, mod="2026-11-15T10:00:00"):
            return {"title": f"{kind}{year}.xlsx", "url": f"https://x/{kind}{year}.xlsx", "last_modified": mod}
        return json.dumps({"data": [
            {"title": "Contratos Públicos - Portal Base - IMPIC - Anúncios de 2012 a 2026",
             "organization": {"name": "IMPIC - Instituto"}, "resources": [res("anuncios", 2026), res("anuncios", 2019)]},
            {"title": "Contratos Públicos - Portal Base - IMPIC - Contratos de 2012 a 2026",
             "organization": {"name": "IMPIC - Instituto"}, "resources": [res("contratos", 2026)]},
            {"title": "Contratos Públicos - Portal Base - IMPIC - Modificações Contratuais de 2012 a 2026",
             "organization": {"name": "IMPIC - Instituto"}, "resources": [res("modcontra", 2026)]},
            {"title": "Outra coisa", "organization": {"name": "INE"}, "resources": []},
        ]}).encode()

    def fake_download(self, url, dest):
        import shutil
        src = self.an if "anuncios" in url else self.ct
        out = os.path.join(dest, "dl.xlsx")
        shutil.copy(src, out)
        return out

    def test_run_imports_once(self):
        r = sync.run(self.cfg, self.db, fetch=self.fake_fetch, download=self.fake_download)
        self.assertEqual(sorted((x["kind"], x["year"]) for x in r["imported"]), [("anuncios", 2026), ("contratos", 2026)])
        self.assertFalse(os.path.exists(os.path.join(self.dir, "dl.xlsx")))   # ficheiro temporário apagado
        self.assertEqual(store.counts(self.db)["contratos"], 2)
        again = sync.run(self.cfg, self.db, fetch=self.fake_fetch, download=self.fake_download)
        self.assertEqual(again["imported"], [])                                  # nada mudou

    def test_failed_import_keeps_previous_data(self):
        sync.run(self.cfg, self.db, fetch=self.fake_fetch, download=self.fake_download)
        def bad_download(url, dest):
            out = os.path.join(dest, "dl.xlsx")
            with open(out, "wb") as f:
                f.write(b"isto nao e um xlsx")
            return out
        changed = lambda url: self.fake_fetch(url).replace(b"2026-11-15T10:00:00", b"2026-11-22T10:00:00")
        r = sync.run(self.cfg, self.db, fetch=changed, download=bad_download)
        self.assertEqual(r["imported"], [])
        self.assertEqual(store.counts(self.db)["contratos"], 2)              # o ano anterior ficou
        self.assertEqual(store.counts(self.db)["anuncios"], 5)
        self.assertTrue(store.meta_get(self.db, "last_error"))

    def test_run_isolated(self):
        import app.sync as S
        orig = S.impic.discover
        S.impic.discover = lambda fetch=None: []
        try:
            self.assertEqual(sync.run_isolated(self.cfg, timeout=30), {"imported": [], "pending": 0})
        finally:
            S.impic.discover = orig

    def test_scope_change_reimports_and_old_years_go(self):
        sync.run(self.cfg, self.db, fetch=self.fake_fetch, download=self.fake_download)
        self.assertEqual(store.counts(self.db)["contratos"], 2)              # só as áreas
        self.cfg.all_contracts = True
        r = sync.run(self.cfg, self.db, fetch=self.fake_fetch, download=self.fake_download)
        self.assertEqual([(x["kind"], x["year"]) for x in r["imported"]], [("contratos", 2026)])
        self.assertEqual(store.counts(self.db)["contratos"], 3)              # agora com as refeições (CPV 55)
        again = sync.run(self.cfg, self.db, fetch=self.fake_fetch, download=self.fake_download)
        self.assertEqual(again["imported"], [])
        # um ano fora da janela é apagado
        self.db.execute("UPDATE contratos SET ano = 2019 WHERE id = 103")
        self.db.commit()
        self.assertEqual(sync.purge_old_years(self.cfg, self.db, today=date(2026, 6, 1)), ["contratos 2019"])
        self.assertEqual(store.counts(self.db)["contratos"], 2)

    def test_discovery_error_is_reported(self):
        def boom(url):
            raise urllib.error.URLError("sem rede")
        self.assertIn("error", sync.run(self.cfg, self.db, fetch=boom))
        self.assertIn("sem rede", store.meta_get(self.db, "last_error"))


class TestWeb(Base):
    def test_api(self):
        from app import web
        self.load()
        srv = web.start(self.cfg)
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        get = lambda p: json.loads(urllib.request.urlopen(base + p).read())
        try:
            self.assertEqual(get("/api/config")["counts"]["anuncios"], 5)
            self.assertEqual(get("/api/anuncios")["total"], 2)
            self.assertEqual(get("/api/anuncios?area=todas&estado=todos")["total"], 4)
            self.assertEqual(get("/api/anuncios?cpv=45")["total"], 1)
            self.assertEqual(get("/api/contratos?proc=direto")["total"], 1)
            e = get("/api/entidade/500000001")
            self.assertEqual((e["nome"], e["contratos"]["total"]), ("Município de Teste", 2))
            self.assertEqual(get("/api/empresa/510000003")["contratos"]["total"], 1)
            r = urllib.request.urlopen(base + "/")
            self.assertIn("script-src 'self'", r.headers["Content-Security-Policy"])
            for bad in ("/api/anuncios?cpv=x1", "/api/contratos?win=123", "/api/anuncios?estado=z"):
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    urllib.request.urlopen(base + bad)
                self.assertEqual(cm.exception.code, 400)
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(base + "/static/../web.py")
            self.assertEqual(cm.exception.code, 404)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_token(self):
        from app import web
        self.cfg.token = "segredo"
        srv = web.start(self.cfg)
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(base + "/api/config")
            self.assertEqual(cm.exception.code, 401)
            req = urllib.request.Request(base + "/api/config", headers={"X-Token": "segredo"})
            self.assertEqual(urllib.request.urlopen(req).status, 200)
            self.assertEqual(urllib.request.urlopen(base + "/").status, 200)        # a página abre sem token
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
