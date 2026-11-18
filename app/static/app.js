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
  const data = await r.json();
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
  const chips = ["adj", "win"].filter((k) => f.elements[k].value).map((k) => el("span", { class: "chip" },
    k === "adj" ? "Entidade: " : "Empresa: ", el("strong", {}, NAMES[f.elements[k].value] || f.elements[k].value),
    el("button", { type: "button", "aria-label": "Tirar filtro", onclick: () => { f.elements[k].value = ""; whoChip(); loadContratos(); } }, "×")));
  box.replaceChildren(...chips);
  box.hidden = !chips.length;
}

function filterBy(key, nif, name) {
  if (!nif || nif === "-") return;
  const f = $("#f-contratos");
  NAMES[nif] = name;
  f.elements.adj.value = key === "adj" ? nif : "";
  f.elements.win.value = key === "win" ? nif : "";
  whoChip();
  selectTab("contratos");
  loadContratos().catch(showError);
}
const showEntity = (nif, name) => filterBy("adj", nif, name);

// ------------------------------------------------------------ separadores, URL, arranque
function selectTab(name) {
  for (const t of ["abertos", "contratos"]) {
    $(`#tab-${t}`).setAttribute("aria-selected", String(t === name));
    $(`#p-${t}`).hidden = t !== name;
  }
  saveUrl();
}

function saveUrl() {
  const tab = $("#tab-contratos").getAttribute("aria-selected") === "true" ? "contratos" : "abertos";
  const u = new URLSearchParams({ tab, ...params($(`#f-${tab}`)) });
  history.replaceState(null, "", `?${u}`);
}

function restoreUrl() {
  const u = new URLSearchParams(location.search);
  const tab = u.get("tab") === "contratos" ? "contratos" : "abertos";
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

async function init() {
  CONFIG = await api("/api/config");
  const opts = [["minhas", "As minhas áreas"], ...Object.entries(CONFIG.areas).map(([k, v]) => [k, `${k} (${v.join(", ")})`]), ["todas", "Todas"]];
  for (const s of document.querySelectorAll(".sel-area")) s.replaceChildren(...opts.map(([v, t]) => el("option", { value: v }, t)));
  $("#sel-ano").append(...CONFIG.counts.anos_contratos.map((y) => el("option", { value: y }, y)));
  const c = CONFIG.counts;
  $("#status").textContent = c.anuncios
    ? `${c.anuncios.toLocaleString("pt-PT")} anúncios · ${c.contratos.toLocaleString("pt-PT")} contratos`
      + (CONFIG.last_import ? ` · importado ${new Date(CONFIG.last_import).toLocaleString("pt-PT", { dateStyle: "short", timeStyle: "short" })}` : "")
    : "A primeira importação ainda está a decorrer (alguns minutos)…";
  const tab = restoreUrl();
  whoChip();
  for (const t of ["abertos", "contratos"]) {
    const load = t === "abertos" ? loadAbertos : loadContratos;
    $(`#tab-${t}`).addEventListener("click", () => { selectTab(t); load().catch(showError); });
    $(`#f-${t}`).addEventListener("input", debounce(() => load().catch(showError)));
    $(`#f-${t}`).addEventListener("submit", (e) => e.preventDefault());
    $(`#m-${t}`).addEventListener("click", () => load(true).catch(showError));
  }
  await (tab === "contratos" ? loadContratos() : loadAbertos());
}

init().catch(showError);
