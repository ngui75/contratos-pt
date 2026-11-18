"""Configuração em TOML (tomllib, biblioteca padrão)."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field

DEFAULT_AREAS = {
    "Informática e software": ["48", "72", "302"],   # software, serviços TI, equipamento informático
    "Consultoria e serviços": ["791", "792", "793", "794", "796"],  # jurídico, contabilidade/auditoria, estudos, gestão, recrutamento
}


@dataclass
class Config:
    host: str = "0.0.0.0"
    port: int = 8082
    token: str = ""
    db_path: str = "/var/lib/contratos-pt/contratos.db"
    work_dir: str = "/var/lib/contratos-pt"
    areas: dict[str, list[str]] = field(default_factory=lambda: dict(DEFAULT_AREAS))
    notice_years: int = 2           # anúncios: ano atual + anterior
    contract_years: int = 3         # contratos: ano atual + 2 anteriores
    all_contracts: bool = False     # True = todos os CPV (≈ 200 mil contratos/ano)
    check_hours: float = 6          # de quanto em quanto tempo ver se há ficheiros novos
    past_years_days: float = 30     # anos anteriores: reimportar no máximo 1×/mês

    @property
    def prefixes(self) -> list[str]:
        return sorted({p for v in self.areas.values() for p in v})

    @classmethod
    def load(cls, path: str | None) -> "Config":
        raw = {}
        if path:
            with open(path, "rb") as f:
                raw = tomllib.load(f)
        web, data, sync = raw.get("web", {}), raw.get("data", {}), raw.get("sync", {})
        areas = raw.get("areas") or DEFAULT_AREAS
        return cls(host=web.get("host", "0.0.0.0"), port=int(web.get("port", 8082)),
                   token=str(web.get("token", "")),
                   db_path=data.get("db_path", cls.db_path), work_dir=data.get("work_dir", cls.work_dir),
                   areas={k: [str(p) for p in v] for k, v in areas.items()},
                   notice_years=int(sync.get("notice_years", 2)),
                   contract_years=int(sync.get("contract_years", 3)),
                   all_contracts=bool(sync.get("all_contracts", False)),
                   check_hours=float(sync.get("check_hours", 6)),
                   past_years_days=float(sync.get("past_years_days", 30)))
