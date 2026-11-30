# contratos-pt — concursos e contratos públicos

Pesquisa de concursos abertos e contratos adjudicados em Portugal (dados abertos do Portal BASE / IMPIC),
com a "Visão do ano" (quem ganha, quem compra, âmbitos). O servidor, as portas, os deploys e as regras
de acesso partilhadas estão em `~/.claude/CLAUDE.md`.

- Só biblioteca padrão do Python (sem venv). Testes: `python3 -m unittest discover -s tests -v`
- Desenvolvimento: `python3 -m app.main -c .dev/config.toml --once` (importa para uma BD local; cuidado
  com o disco: todos os CPV são ~400 MB por ano) e `--no-sync` só para a página.
- A importação corre num processo filho (`sync.run_isolated`) para a memória do serviço ficar baixa.
- Áreas = prefixos CPV em `[areas]` da config; `app/cpv.py` tem as 45 divisões.
- Deploy: `sudo contratos-deploy` (o Claude não pode; ver notas do servidor).
- Remoto: `git@github-contratos:ngui75/contratos-pt.git`.
