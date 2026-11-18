"""Exporta os contratos celebrados num ano civil (CPV das áreas importadas) para JSON
{columns, data, meta}: os nomes das colunas uma vez e uma lista de valores por contrato
(metade do tamanho de uma lista de objetos).

Lê a API local do contratos-pt (dados abertos do Portal BASE / IMPIC) e escreve uma linha por
contrato com o adjudicatário, o valor e o âmbito do serviço (objeto e CPV principal).

    python3 tools/export_ano.py 2026 /caminho/contratos2026.json [http://127.0.0.1:8082]
"""
import json
import sys
import urllib.request
from datetime import date

ano = int(sys.argv[1])
out = sys.argv[2]
base = sys.argv[3] if len(sys.argv) > 3 else "http://127.0.0.1:8082"


def get(path):
    with urllib.request.urlopen(base + path, timeout=120) as r:
        return json.loads(r.read())


cfg = get("/api/config")
areas = cfg["areas"]


def area(cpv):
    for nome, prefixos in areas.items():
        if any((cpv or "").startswith(p) for p in prefixos):
            return nome
    return "Outra (CPV secundário na área)"


rows, offset = [], 0
# o ficheiro de um ano traz os contratos publicados nesse ano; fica só o que foi celebrado nele
for ficheiro in (ano, ano + 1):
    offset = 0
    while True:
        page = get(f"/api/contratos?area=todas&ano={ficheiro}&limit=500&offset={offset}&sort=recentes")
        for c in page["items"]:
            if not (c["data_celebracao"] or "").startswith(str(ano)):
                continue
            main = next((x for x in c["cpvs"] if x["code"] == c["cpv"]), {"desc": ""})
            wins = c["adjudicatarios"] or [{"nif": None, "nome": "—"}]
            rows.append({
                "id": str(c["id"]),
                "data": c["data_celebracao"],
                "adjudicatario": " + ".join(w["nome"] for w in wins),
                # o IMPIC põe "-" quando não há NIF (pessoas singulares, empresas estrangeiras)
                "adjudicatario_nif": wins[0]["nif"] if (wins[0]["nif"] or "").isdigit() else "",
                "pme": any(w.get("pme") for w in wins),
                "adjudicante": c["adjudicante"],
                "objeto": (c["objeto"] or "")[:160],
                "cpv": c["cpv"] or "",
                "ambito": main["desc"],
                "area": area(c["cpv"]),
                "valor": c["preco"],
                "preco_base": c["preco_base"],
                "procedimento": c["tipo_proc"] or "",
                "concorrentes": c["n_concorrentes"] or 0,
                "regiao": (c["nuts"] or "").split(" - ", 1)[-1],
            })
        offset += len(page["items"])
        if not page["items"] or offset >= page["total"]:
            break

rows.sort(key=lambda r: (r["data"], r["id"]), reverse=True)
meta = [
    {"label": "export_ano.py", "value": open(__file__, encoding="utf-8").read(), "type": "code", "lang": "python"},
    {"label": "Input", "value": f"API contratos-pt ({base}), ficheiros IMPIC contratos{ano}.xlsx e contratos{ano + 1}.xlsx"},
    {"label": "Áreas (prefixos CPV)", "value": "; ".join(f"{k}: {', '.join(v)}" for k, v in areas.items())},
    {"label": "Última importação IMPIC", "value": cfg.get("last_import") or ""},
    {"label": "Gerado em", "value": date.today().isoformat()},
]
columns = list(rows[0]) if rows else []
with open(out, "w", encoding="utf-8") as f:
    json.dump({"columns": columns, "data": [[r[c] for c in columns] for r in rows], "meta": meta},
              f, ensure_ascii=False, separators=(",", ":"))
print(len(rows), "contratos", sum(r["valor"] or 0 for r in rows))
