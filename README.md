# contratos-pt — concursos e contratos públicos

Página para pesquisar **concursos abertos** (anúncios de procedimento) e **contratos adjudicados**
em Portugal, com filtros por área (prefixos CPV), preço, prazo e procedimento. Mostra também quem
ganha e quem compra em cada área.

Corre no LXC partilhado com outros projetos, como um serviço próprio (`contratos-pt`, porta **8082**). Só usa a
biblioteca padrão do Python: não há venv nem dependências.

## Dados

Os dados vêm dos **dados abertos do Portal BASE**, publicados pelo IMPIC em dados.gov.pt. O IMPIC
publica um `.xlsx` por ano e republica todos os ficheiros uma vez por semana.

| Conjunto | O que tem | Importado |
|---|---|---|
| Anúncios de 2012 a AAAA | Entidade, objeto, preço base, CPV, prazo e data-limite de propostas, link das peças na plataforma eletrónica e anúncio no DR | Todos os CPV, ano atual e anterior (~27 mil por ano) |
| Contratos de 2012 a AAAA | Adjudicante, adjudicatários (PME), concorrentes, preço contratual e preço base, procedimento, CPV, NUTS | Só os CPV das áreas, ano atual e 2 anteriores (~26 mil por ano) |

Os ficheiros encontram-se pela API do dados.gov.pt, porque o nome do conjunto muda todos os anos. De
6 em 6 horas o serviço vê se há versões novas. Os do ano atual são reimportados sempre que mudam; os
de anos anteriores, no máximo uma vez por mês. A importação de um ano de contratos demora cerca de
40 s e usa cerca de 250 MB de RAM. O serviço tem um limite de 900 MB, para não afetar os voos.

**Atualidade:** como o IMPIC publica uma vez por semana, um concurso pode aparecer até cerca de 7
dias depois de publicado no DR. Os prazos e as peças são os da plataforma eletrónica do procedimento
(Vortal, acinGov, anoGov…): confirma sempre lá.

**Alterações:** quando um anúncio tem um "Anúncio de Alteração" posterior, só aparece a versão mais
recente.

### Todas as áreas (divisões CPV)

O filtro de área tem "As minhas áreas", cada área configurada, as **45 divisões CPV**
oficiais (`app/cpv.py`, de 03 Agricultura a 98 Outros serviços) e "Todas". Os anúncios são
sempre todos importados. Os contratos só são todos importados com `all_contracts = true`
(~210 mil por ano, ~370 MB por ano em disco; com `contract_years = 2`). Quando este âmbito
muda, o serviço reimporta os contratos sozinho, e os anos que saem da janela são apagados.
A visão do ano com todos os contratos demora 4–5 s da primeira vez e fica em memória até à
importação seguinte.

## Página — `http://<ip>:8082/`

* **Concursos abertos** (com data-limite a partir de hoje): pesquisa sem acentos no objeto, na
  entidade e na descrição dos CPV. Filtros por área ou CPV livre, prazo ("fecha em ≤ 7 dias"),
  preço base e ordenação. Os cartões ficam a laranja a 10 dias do fim e a vermelho a 3 dias. Cada
  um tem links para as peças, para o anúncio no DR e para o histórico de contratos da entidade.
* **Visão do ano**: contratos celebrados no ano civil, com totais, valor por mês, âmbito do
  serviço (CPV principal), quem ganha, quem ganha em cada entidade adjudicante (clicar mostra
  todos os vencedores dela) e procedimentos. Daqui vai-se para a lista dos contratos.
* **Contratos adjudicados**: pesquisa no objeto, na entidade e no nome da empresa. Filtros por
  procedimento (concorrencial, ajuste direto, acordo-quadro), ano e preço. Os quadros "quem mais
  ganha", "quem mais compra" e "procedimentos" mostram os totais do filtro atual. Clicar numa
  entidade ou empresa filtra pelos contratos dela, e os concorrentes de cada contrato também
  aparecem.

## API (só leitura, JSON)

| Endpoint | Parâmetros |
|---|---|
| `/api/anuncios` | `q`, `area` (`minhas` por defeito, nome da área, ou `todas`), `cpv=72,48`, `estado=abertos\|fechados\|todos`, `fecha=7`, `min`, `max`, `tipo`, `nif`, `sort=prazo\|preco\|recentes`, `limit`, `offset` |
| `/api/contratos` | `q`, `area`, `cpv`, `proc=concorrencial\|direto\|acordo`, `ano`, `min`, `adj` (NIF da entidade), `win` (NIF do adjudicatário), `sort=recentes\|preco` |
| `/api/entidade/<nif>` | concursos abertos e contratos da entidade |
| `/api/empresa/<nif>` | contratos ganhos pela empresa |
| `/api/config` | áreas, contagens, última importação e último erro |

## Instalação (uma vez, como root)

```
pct exec 116 -- bash /home/dev/contratos-pt/deploy/install.sh
```

O script:
1. cria o utilizador `contratos`;
2. copia o código para `/opt/contratos-pt`;
3. cria `/etc/contratos-pt/config.toml` a partir de `config/config.example.toml`;
4. instala o serviço systemd e o `contratos-deploy`, e põe no sudoers do `dev`.

A 1.ª importação demora cerca de 5 minutos. Para a acompanhar: `journalctl -u contratos-pt -f`.

## Deploy (como dev)

```
sudo contratos-deploy            # testes + cópia + reinício; rollback automático se não arrancar
sudo contratos-deploy rollback
```

## Testes

```
python3 -m unittest discover -s tests -v
```

## Desenvolvimento

```
python3 -m app.main -c .dev/config.toml --once     # importar para uma BD local
python3 -m app.main -c .dev/config.toml --no-sync  # só a página
```
