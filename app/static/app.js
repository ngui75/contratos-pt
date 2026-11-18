"use strict";
// Concursos públicos — página única, sem dependências.
const $ = (s, r = document) => r.querySelector(s);
const eur = new Intl.NumberFormat("pt-PT", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
const eurK = (v) => v == null ? "—" : v >= 1e6 ? `${(v / 1e6).toLocaleString("pt-PT", { maximumFractionDigits: 1 })} M€`
  : v >= 1e4 ? `${Math.round(v / 1e3).toLocaleString("pt-PT")} mil €` : eur.format(v);
const fmtDay = (iso) => iso ? new Date(iso + "T12:00:00").toLocaleDateString("pt-PT", { day: "numeric", month: "short", year: "numeric" }) : "—";
const PAGE = 60;
let CONFIG = null;

function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "dataset") Object.assign(e.dataset, v);
    else if (k === "style") e.style.cssText = v;          // o CSP bloqueia o atributo style, não o CSSOM
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat()) if (k != null && k !== "" && k !== false) e.append(k.nodeType ? k : String(k));
  return e;
}
const ext = (href, text, cls) => href ? el("a", { href, target: "_blank", rel: "noopener noreferrer", class: cls }, text) : "";

async function api(path, params = {}) {
  const u = new URL(path, location.origin);
  for (const [k, v] of Object.entries(params)) if (v !== "" && v != null) u.searchParams.set(k, v);
  let tok = "";
  try { tok = localStorage.getItem("ct_token") || ""; } catch { /* sem armazenamento */ }
  const r = await fetch(u, { headers: tok ? { "X-Token": tok } : {} });
  if (r.status === 401) { await askToken(); return api(path, params); }
  let data;
  try { data = await r.json(); } catch {
    throw new Error(`o servidor respondeu ${r.status} sem dados — pode estar a importar ou a reiniciar; tenta daqui a um minuto`);
  }
  if (!r.ok) throw new Error(data.error || r.statusText);
  return data;
}

function askToken() {
  return new Promise((res) => {
    const d = $("#token-dialog");
    $("#token-form").onsubmit = () => {
      try { localStorage.setItem("ct_token", new FormData($("#token-form")).get("token")); } catch { /* */ }
      res();
    };
    d.showModal();
  });
}

const params = (form) => Object.fromEntries([...new FormData(form)].filter(([, v]) => v !== ""));

// ------------------------------------------------------------ concursos abertos
function daysLeft(iso) {
  if (!iso) return null;
  const t = new Date(); t.setHours(0, 0, 0, 0);
  return Math.round((new Date(iso + "T00:00:00") - t) / 864e5);
}

function noticeCard(a) {
  const d = daysLeft(a.data_limite);
  const urg = d == null ? "" : d < 0 ? "closed" : d <= 3 ? "hot" : d <= 10 ? "warm" : "";
  const cpvs = a.cpvs || [];
  return el("li", { class: `card ${urg}` },
    el("div", { class: "row" },
      el("div", { class: "main" },
        el("p", { class: "entity" }, el("button", { type: "button", class: "link", title: "Contratos desta entidade",
          onclick: () => showEntity(a.nif, a.entidade) }, a.entidade)),
        el("h3", {}, a.descricao),
        el("p", { class: "tags" },
          el("span", { class: "tag" }, a.modelo || "—"),
          a.tipo_contrato ? el("span", { class: "tag" }, a.tipo_contrato) : "",
          a.tipo_acto && a.tipo_acto !== "Anúncio de procedimento" ? el("span", { class: "tag warn" }, a.tipo_acto) : "",
          a.acordo_quadro ? el("span", { class: "tag" }, "acordo-quadro") : "",
          a.lotes > 1 ? el("span", { class: "tag" }, `${a.lotes} lotes`) : "",
          ...cpvs.slice(0, 3).map((c) => el("span", { class: "tag cpv", title: c.desc }, `${c.code} ${c.desc}`)),
          cpvs.length > 3 ? el("span", { class: "tag cpv" }, `+${cpvs.length - 3} CPV`) : "")),
      el("div", { class: "side" },
        el("p", { class: "price" }, a.preco_base ? eurK(a.preco_base) : "sem preço base"),
        el("p", { class: "deadline" }, d == null ? "sem data-limite"
          : d < 0 ? `fechou a ${fmtDay(a.data_limite)}` : d === 0 ? "fecha hoje" : `${d} dia${d === 1 ? "" : "s"} · ${fmtDay(a.data_limite)}`),
        el("p", { class: "muted small" }, `publicado ${fmtDay(a.data_pub)}${a.prazo_dias ? ` · prazo ${a.prazo_dias} d` : ""}`))),
    el("p", { class: "links" }, ext(a.pecas_url, "Peças na plataforma →", "btn"), " ",
      ext(a.url_dr, "Anúncio no DR", "btn ghost"), " ",
      a.nif ? el("button", { type: "button", class: "btn ghost", onclick: () => showEntity(a.nif, a.entidade) }, "Histórico da entidade") : "",
      el("span", { class: "muted small" }, ` n.º ${a.n_anuncio || "—"}`)));
}

const state = { abertos: 0, contratos: 0 };

async function loadAbertos(more = false) {
  const f = $("#f-abertos");
  state.abertos = more ? state.abertos + PAGE : 0;
  saveUrl();
  const data = await api("/api/anuncios", { ...params(f), limit: PAGE, offset: state.abertos });
  const list = $("#l-abertos");
  if (!more) list.replaceChildren();
  list.append(...data.items.map(noticeCard));
  $("#n-abertos").textContent = `${data.total.toLocaleString("pt-PT")} anúncios · ${eurK(data.valor)} em preço base`
    + (f.elements.estado.value === "abertos" ? " — ainda a aceitar propostas" : "");
  $("#m-abertos").hidden = list.children.length >= data.total;
}

// ------------------------------------------------------------ contratos
function contractCard(c) {
  const disc = c.preco && c.preco_base && c.preco_base > 0 ? Math.round((1 - c.preco / c.preco_base) * 100) : null;
  const direct = /^Ajuste/.test(c.tipo_proc || "");
  return el("li", { class: "card" },
    el("div", { class: "row" },
      el("div", { class: "main" },
        el("p", { class: "entity" }, el("button", { type: "button", class: "link", onclick: () => filterBy("adj", c.adj_nif, c.adjudicante) }, c.adjudicante)),
        el("h3", {}, c.objeto),
        el("p", { class: "winners" }, "→ ", ...c.adjudicatarios.flatMap((w, i) => [i ? ", " : "",
          el("button", { type: "button", class: "link strong", onclick: () => filterBy("win", w.nif, w.nome) }, w.nome),
          w.pme ? el("span", { class: "muted small" }, " PME") : ""])),
        el("p", { class: "tags" },
          el("span", { class: direct ? "tag warn" : "tag good" }, c.tipo_proc || "—"),
          c.tipo_contrato ? el("span", { class: "tag" }, c.tipo_contrato) : "",
          c.cpv ? el("span", { class: "tag cpv", title: (c.cpvs.find((x) => x.code === c.cpv) || {}).desc }, `${c.cpv} ${(c.cpvs.find((x) => x.code === c.cpv) || {}).desc || ""}`) : "",
          c.nuts ? el("span", { class: "tag" }, c.nuts.replace(/^PT\w+ - /, "")) : ""),
        c.n_concorrentes ? el("details", {}, el("summary", {}, `${c.n_concorrentes} concorrente${c.n_concorrentes === 1 ? "" : "s"}`),
          el("ul", { class: "bidders" }, c.concorrentes.map((b) => el("li", {},
            b.nif ? el("button", { type: "button", class: "link", onclick: () => filterBy("win", b.nif, b.nome) }, b.nome) : b.nome)))) : ""),
      el("div", { class: "side" },
        el("p", { class: "price" }, eurK(c.preco)),
        c.preco_base ? el("p", { class: "muted small" }, `base ${eurK(c.preco_base)}${disc != null && disc > 0 ? ` · −${disc}%` : ""}`) : "",
        el("p", { class: "muted small" }, `celebrado ${fmtDay(c.data_celebracao)}${c.prazo_dias ? ` · ${c.prazo_dias} d` : ""}`))),
    el("p", { class: "links" }, ext(c.pecas_url, "Peças do procedimento", "btn ghost"),
      ext(`https://www.base.gov.pt/Base4/pt/detalhe/?type=contratos&id=${c.id}`, "No portal BASE", "btn ghost")));
}

function rank(title, rows, key) {
  return el("div", { class: "rank" }, el("h3", {}, title),
    el("ol", {}, rows.slice(0, 8).map((r) => el("li", {},
      r.nif ? el("button", { type: "button", class: "link", onclick: () => filterBy(key, r.nif, r.nome) }, r.nome || r.nif) : (r.nome || r.tipo),
      el("span", { class: "muted small" }, ` ${eurK(r.valor)} · ${r.n}`)))));
}

async function loadContratos(more = false) {
  const f = $("#f-contratos");
  state.contratos = more ? state.contratos + PAGE : 0;
  saveUrl();
  const data = await api("/api/contratos", { ...params(f), limit: PAGE, offset: state.contratos });
  const list = $("#l-contratos");
  if (!more) {
    list.replaceChildren();
    $("#sum").replaceChildren(rank("Quem mais ganha", data.top_adjudicatarios, "win"),
      rank("Quem mais compra", data.top_adjudicantes, "adj"),
      el("div", { class: "rank" }, el("h3", {}, "Procedimentos"), el("ol", {}, data.procedimentos.map((p) =>
        el("li", {}, p.tipo || "—", el("span", { class: "muted small" }, ` ${eurK(p.valor)} · ${p.n}`))))));
  }
  list.append(...data.items.map(contractCard));
  $("#n-contratos").textContent = `${data.total.toLocaleString("pt-PT")} contratos · ${eurK(data.valor)}`
    + (CONFIG && !CONFIG.all_contracts ? " (só os CPV das áreas configuradas são importados)" : "");
  $("#m-contratos").hidden = list.children.length >= data.total;
}

const NAMES = {};
function whoChip() {
  const f = $("#f-contratos"), box = $("#who");
  const chips = ["adj", "win", "celebrado"].filter((k) => f.elements[k].value).map((k) => el("span", { class: "chip" },
    k === "adj" ? "Entidade: " : k === "win" ? "Empresa: " : "Celebrados em ",
    el("strong", {}, NAMES[f.elements[k].value] || f.elements[k].value),
    el("button", { type: "button", "aria-label": "Tirar filtro", onclick: () => { f.elements[k].value = ""; whoChip(); loadContratos(); } }, "×")));
  box.replaceChildren(...chips);
  box.hidden = !chips.length;
}

function filterBy(key, nif, name, opts = {}) {
  const f = $("#f-contratos");
  if (!nif || nif === "-") {               // sem NIF: pesquisa pelo nome
    if (!name) return;
    f.elements.adj.value = f.elements.win.value = "";
    f.elements.q.value = `"${name}"`;
  } else {
    NAMES[nif] = name;
    f.elements.adj.value = key === "adj" ? nif : "";
    f.elements.win.value = key === "win" ? nif : "";
  }
  f.elements.celebrado.value = opts.celebrado || "";
  if (opts.area != null) f.elements.area.value = opts.area;
  if (opts.cpv != null) f.elements.cpv.value = opts.cpv;
  if (opts.proc != null) f.elements.proc.value = opts.proc;
  whoChip();
  selectTab("contratos");
  loadContratos().catch(showError);
}
const showEntity = (nif, name) => filterBy("adj", nif, name);

// ------------------------------------------------------------ visão do ano
function yearsForView() {
  const ys = new Set(CONFIG.counts.anos_contratos);
  const now = new Date().getFullYear();
  return [...ys].filter((y) => y <= now).sort((a, b) => b - a);
}
const pct = (v) => `${String(v ?? 0).replace(".", ",")} %`;
const MES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
let ANO = null;

function tile(label, value, note) {
  return el("div", { class: "tile" }, el("span", { class: "lbl" }, label), el("span", { class: "big" }, value),
    note ? el("span", { class: "lbl" }, note) : "");
}

function clickRow(tr, label, fn) {
  tr.classList.add("click");
  tr.tabIndex = 0;
  tr.setAttribute("aria-label", label);
  tr.addEventListener("click", fn);
  tr.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fn(); } });
  return tr;
}

async function loadAno() {
  saveUrl();
  const p = params($("#f-ano"));
  const d = await api("/api/ano", p);
  ANO = { ...d, params: p };
  const r = d.resumo;
  const lider = d.adjudicatarios[0];
  $("#ano-lead").replaceChildren(r.contratos
    ? el("span", {}, `De 1 de janeiro a `, el("b", {}, fmtDay(r.ultimo_dia)), ` de ${d.ano} foram celebrados `,
        el("b", {}, r.contratos.toLocaleString("pt-PT")), " contratos nestas áreas, no valor de ", el("b", {}, eurK(r.valor)), ".",
        lider ? [" Quem ganhou mais foi ", el("b", {}, lider.nome), ", com ", el("b", {}, eurK(lider.valor)),
          ` em ${lider.contratos.toLocaleString("pt-PT")} contratos.`] : "")
    : `Não há contratos celebrados em ${d.ano} com estes filtros.`);
  $("#ano-tiles").replaceChildren(
    tile("Contratos celebrados", r.contratos.toLocaleString("pt-PT"), `até ${fmtDay(r.ultimo_dia)}`),
    tile("Valor contratual", eurK(r.valor), "sem IVA"),
    tile("Adjudicatários diferentes", r.adjudicatarios.toLocaleString("pt-PT")),
    tile("Entidades adjudicantes", r.entidades.toLocaleString("pt-PT")),
    tile("Valor por ajuste direto", pct(r.pct_direto), "do valor total"),
    tile("Contrato mediano", eurK(r.mediana), "metade vale menos"));
  const maxM = Math.max(1, ...d.por_mes.map((m) => m.valor || 0));
  $("#ano-meses").replaceChildren(...d.por_mes.map((m) => el("div", { class: "m", title: `${MES[+m.mes.slice(5) - 1]} ${d.ano}: ${eurK(m.valor)} · ${m.contratos} contratos` },
    el("span", { class: "v" }, eurK(m.valor).replace(" mil €", "k").replace(" M€", "M")),
    el("div", { class: "bar", style: `height:${Math.round((m.valor / maxM) * 100)}%` }),
    el("span", { class: "k" }, MES[+m.mes.slice(5) - 1]))));
  const maxA = Math.max(1, ...d.ambitos.map((a) => a.valor || 0));
  $("#ano-ambitos").replaceChildren(...d.ambitos.map((a) => el("li", { title: `CPV ${a.cpv} · ${a.contratos} contratos` },
    el("span", { class: "name" }, a.ambito),
    el("span", { class: "track" }, el("span", { class: "fill", style: `width:${Math.round((a.valor / maxA) * 100)}%` }),
      el("span", { class: "val" }, eurK(a.valor))))));
  const maxG = Math.max(1, ...d.adjudicatarios.map((g) => g.valor || 0));
  $("#ano-ganha").replaceChildren(...d.adjudicatarios.map((g) => clickRow(el("tr", {},
    el("td", {}, g.nome), el("td", { class: "r" }, g.contratos.toLocaleString("pt-PT")),
    el("td", { class: "r" }, eurK(g.valor), el("span", { class: "minibar" }, el("i", { style: `width:${(g.valor / maxG) * 100}%` }))),
    el("td", { class: "r" }, g.entidades), el("td", {}, g.ambito_principal)),
    `Ver os contratos de ${g.nome} em ${d.ano}`,
    () => filterBy("win", g.nif, g.nome, { celebrado: String(d.ano), area: p.area || "minhas", cpv: p.cpv || "", proc: p.proc || "" }))));
  $("#ano-compra").replaceChildren(...d.entidades.map((e) => {
    const tr = clickRow(el("tr", { "data-nif": e.nif },
      el("td", {}, e.nome), el("td", { class: "r" }, e.contratos.toLocaleString("pt-PT")), el("td", { class: "r" }, eurK(e.valor)),
      el("td", { class: "r" }, e.adjudicatarios), el("td", {}, e.principal), el("td", { class: "r" }, pct(e.pct_principal)),
      el("td", { class: "r" }, pct(e.pct_concurso))), `Ver os vencedores de ${e.nome}`, () => showWinners(e.nif));
    return tr;
  }));
  $("#ano-procs").replaceChildren(...d.procedimentos.map((x) => el("tr", {},
    el("td", {}, el("span", { class: /^Ajuste/.test(x.procedimento) ? "tag warn" : /^(Concurso|Consulta)/.test(x.procedimento) ? "tag good" : "tag" }, x.procedimento || "—")),
    el("td", { class: "r" }, x.contratos.toLocaleString("pt-PT")), el("td", { class: "r" }, eurK(x.valor)), el("td", { class: "r" }, pct(x.pct_valor)))));
  $("#ano-entidade").hidden = true;
}

async function showWinners(nif) {
  const box = $("#ano-entidade");
  for (const tr of document.querySelectorAll("#ano-compra tr")) tr.classList.toggle("on", tr.dataset.nif === nif);
  if (!box.hidden && box.dataset.nif === nif) { box.hidden = true; return; }
  const p = ANO?.params || params($("#f-ano"));
  const e = await api(`/api/ano/entidade/${nif}`, p);
  box.dataset.nif = nif;
  $("#ent-nome").textContent = e.nome || nif;
  $("#ent-resumo").textContent = `${e.contratos.toLocaleString("pt-PT")} contratos · ${eurK(e.valor)} · ${e.vencedores.length} adjudicatários`
    + (e.vencedores[0] ? `. O primeiro ficou com ${pct(e.vencedores[0].pct_valor)} do valor.` : ".");
  const procs = (v) => [[v.n_concurso, "concurso"], [v.n_consulta, "consulta prévia"], [v.n_direto, "ajuste direto"], [v.n_acordo, "acordo-quadro"]]
    .filter(([n]) => n).map(([n, t]) => `${n} ${t}`).join(" · ") || "outro";
  $("#ent-vencedores").replaceChildren(...e.vencedores.map((v) => clickRow(el("tr", {},
    el("td", {}, v.nome), el("td", { class: "r" }, v.contratos), el("td", { class: "r" }, eurK(v.valor)),
    el("td", { class: "r" }, pct(v.pct_valor)), el("td", {}, procs(v)), el("td", {}, v.ambito_principal)),
    `Ver os contratos de ${v.nome}`,
    () => filterBy("win", v.nif, v.nome, { celebrado: String(e.ano), area: p.area || "minhas", cpv: p.cpv || "", proc: p.proc || "" }))));
  $("#ent-contratos").onclick = () => filterBy("adj", nif, e.nome, { celebrado: String(e.ano), area: p.area || "minhas", cpv: p.cpv || "", proc: p.proc || "" });
  box.hidden = false;
  box.scrollIntoView({ block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
}

// ------------------------------------------------------------ separadores, URL, arranque
const TABS = ["abertos", "contratos", "ano"];
function selectTab(name) {
  for (const t of TABS) {
    $(`#tab-${t}`).setAttribute("aria-selected", String(t === name));
    $(`#p-${t}`).hidden = t !== name;
  }
  saveUrl();
}

function saveUrl() {
  const tab = TABS.find((t) => $(`#tab-${t}`).getAttribute("aria-selected") === "true") || "abertos";
  const u = new URLSearchParams({ tab, ...params($(`#f-${tab}`)) });
  history.replaceState(null, "", `?${u}`);
}

function restoreUrl() {
  const u = new URLSearchParams(location.search);
  const tab = TABS.includes(u.get("tab")) ? u.get("tab") : "abertos";
  const f = $(`#f-${tab}`);
  for (const [k, v] of u) if (f.elements[k]) f.elements[k].value = v;
  selectTab(tab);
  return tab;
}

function showError(e) {
  $("#status").textContent = `Erro: ${e.message}`;
}

function debounce(fn, ms = 300) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

const LOADERS = { abertos: () => loadAbertos(), contratos: () => loadContratos(), ano: () => loadAno() };

// os separadores ligam-se antes de qualquer pedido: abrem mesmo que a API demore ou falhe
for (const t of TABS) {
  $(`#tab-${t}`)?.addEventListener("click", () => {
    selectTab(t);
    if (CONFIG) LOADERS[t]().catch(showError);
  });
}

async function init() {
  CONFIG = await api("/api/config");
  const opts = [["minhas", "As minhas áreas"], ...Object.entries(CONFIG.areas).map(([k, v]) => [k, `${k} (${v.join(", ")})`]), ["todas", "Todas"]];
  const divs = Object.entries(CONFIG.divisoes || {});
  for (const s of document.querySelectorAll(".sel-area")) {
    s.replaceChildren(...opts.map(([v, t]) => el("option", { value: v }, t)),
      divs.length ? el("optgroup", { label: "Divisões CPV" }, divs.map(([k, n]) => el("option", { value: `cpv:${k}` }, `${k} · ${n}`))) : "");
  }
  $("#sel-ano")?.append(...CONFIG.counts.anos_contratos.map((y) => el("option", { value: y }, y)));
  $("#ano-sel")?.append(...yearsForView().map((y) => el("option", { value: y }, y)));
  const c = CONFIG.counts;
  $("#status").textContent = c.anuncios
    ? `${c.anuncios.toLocaleString("pt-PT")} anúncios · ${c.contratos.toLocaleString("pt-PT")} contratos`
      + (CONFIG.last_import ? ` · importado ${new Date(CONFIG.last_import).toLocaleString("pt-PT", { dateStyle: "short", timeStyle: "short" })}` : "")
    : "A primeira importação ainda está a decorrer (alguns minutos)…";
  const tab = restoreUrl();
  whoChip();
  for (const t of TABS) {
    $(`#f-${t}`)?.addEventListener("input", debounce(() => LOADERS[t]().catch(showError)));
    $(`#f-${t}`)?.addEventListener("submit", (e) => e.preventDefault());
    $(`#m-${t}`)?.addEventListener("click", () => ({ abertos: loadAbertos, contratos: loadContratos }[t])?.(true).catch(showError));
  }
  await LOADERS[tab]();
}

$("#ent-fechar")?.addEventListener("click", () => {
  $("#ano-entidade").hidden = true;
  for (const tr of document.querySelectorAll("#ano-compra tr")) tr.classList.remove("on");
});

init().catch(showError);
