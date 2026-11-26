/* einkauf-card – What does the household spend on which groceries, and where? (integration `einkauf`)
 *
 * Shipped and loaded by the integration itself – no Lovelace resource needed.
 *
 * type: custom:einkauf-card
 * entity: sensor.einkauf_month      # optional: found automatically (attribute integration: einkauf)
 * jahr: sensor.einkauf_year         # optional: year tile with previous year
 * coupons: sensor.einkauf_coupons   # optional: footer "n coupons active"
 * status: sensor.einkauf_status     # optional: hint when a login expired (`hinweise: false` hides it)
 * gruppen: 5                        # group rows on the card, the rest in the dialog "All groups"
 * kompakt: true                     # wall tablet: 4 groups, 6 month tiles
 *
 * Numbers (computed by the integration, analysis.py): month = all items without deposit, discounts deducted.
 * Ø = mean of the last 12 full months with receipts. The group rows add up to the month total.
 * Tap a month tile → that month (details via service einkauf.details), tap again → back.
 * Person chips (more than one person): the card asks einkauf.details for that person.
 * "n articles without category ›" → dialog to assign them (service einkauf.zuordnen).
 * Dialogs: ✕, tap outside, Esc; the page behind does not scroll. Never redraws while a finger is down.
 */
(() => {
const VERSION = "0.2.0";
const T = {
  de: {
    title: "Einkauf", notSetUp: "Integration Einkauf noch nicht eingerichtet", untilToday: "bis heute",
    wholeMonth: "ganzer Monat", loading: "lädt …", avgMonth: "Ø Monat", last12: "letzte 12 Monate", year: "Jahr",
    prevYear: "Vorjahr", what: "WOFÜR", back: "× zurück zu", moreGroups: "weitere Gruppen", lastMonths: "LETZTE {n} MONATE",
    tapToView: "ANTIPPEN ZUM ANSEHEN", sofar: "bisher", couponsActive: "Coupons aktiv", lastPurchase: "Zuletzt",
    purchases: "Einkäufe", footnote: "Strich = Ø der letzten 12 Monate · Vorjahr bis zum selben Monat · ohne Pfand",
    unassignedLink: "{n} Artikel ohne Kategorie ›", loginHint: "Zugang abgelaufen – unter Einstellungen → Reparaturen neu anmelden",
    errorHint: "Bons konnten zuletzt nicht abgeholt werden", allGroups: "Alle Gruppen", stores: "Läden",
    subgroups: "UNTERGRUPPEN", biggest: "GRÖSSTE POSTEN IM", months12: "12 MONATE", together: "zusammen",
    tapGroup: "tippe auf eine Gruppe für Details.", purchasesIn: "EINKÄUFE IM", lastPurchases: "LETZTE EINKÄUFE",
    noReceipts: "Keine Bons.", articles: "Artikel", perPurchase: "je Einkauf", saved: "gespart",
    detailsLater: "Untergruppen und Artikel dieses Monats werden geladen …", all: "Alle", unassigned: "Noch nicht zugeordnet",
    unassignedIntro: "Tippe einen Artikel an und wähle die Gruppe. Das gilt für alle künftigen Bons.",
    onlyGroup: "nur Gruppe", choose: "Gruppe wählen", assigned: "zugeordnet", none: "Alles zugeordnet.",
    perPerson: "JE PERSON", close: "Schließen", today: "heute", yesterday: "gestern", purchasesShort: "Einkäufe",
    otherwise: "ohne Untergruppe",
  },
  en: {
    title: "Groceries", notSetUp: "Integration Einkauf is not set up yet", untilToday: "so far",
    wholeMonth: "whole month", loading: "loading …", avgMonth: "Ø month", last12: "last 12 months", year: "Year",
    prevYear: "previous year", what: "WHAT FOR", back: "× back to", moreGroups: "more groups", lastMonths: "LAST {n} MONTHS",
    tapToView: "TAP TO VIEW", sofar: "so far", couponsActive: "coupons active", lastPurchase: "Last",
    purchases: "Purchases", footnote: "Line = Ø of the last 12 months · previous year up to the same month · without deposit",
    unassignedLink: "Without category: {n} ›", loginHint: "Login expired – log in again under Settings → Repairs",
    errorHint: "Receipts could not be fetched recently", allGroups: "All groups", stores: "Stores",
    subgroups: "SUB-GROUPS", biggest: "BIGGEST ITEMS IN", months12: "12 MONTHS", together: "together",
    tapGroup: "tap a group for details.", purchasesIn: "PURCHASES IN", lastPurchases: "LAST PURCHASES",
    noReceipts: "No receipts.", articles: "articles", perPurchase: "per purchase", saved: "saved",
    detailsLater: "Loading sub-groups and articles of this month …", all: "All", unassigned: "Not assigned yet",
    unassignedIntro: "Tap an article and choose its group. It applies to all future receipts as well.",
    onlyGroup: "group only", choose: "Choose group", assigned: "assigned", none: "Everything is assigned.",
    perPerson: "PER PERSON", close: "Close", today: "today", yesterday: "yesterday", purchasesShort: "purchases",
    otherwise: "no sub-group",
  },
};
const GROUP = {
  og: ["#43a047", "mdi:food-apple-outline"], bb: ["#a1887f", "mdi:baguette"], me: ["#42a5f5", "mdi:cheese"],
  fw: ["#e57373", "mdi:food-steak"], vr: ["#ffb300", "mdi:pasta"], tk: ["#26c6da", "mdi:snowflake"],
  fs: ["#ab47bc", "mdi:food-takeout-box-outline"], sk: ["#ec407a", "mdi:candy-outline"], gt: ["#5c6bc0", "mdi:bottle-wine-outline"],
  dh: ["#78909c", "mdi:spray-bottle"], nf: ["#8d6e63", "mdi:tshirt-crew-outline"], "?": ["#9e9e9e", "mdi:help-circle-outline"],
  neu: ["#9e9e9e", "mdi:new-box"],
};
const CHAIN = { Lidl: "#3f7fd0", Edeka: "#e0a800" };
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const color = (c) => (GROUP[c] || GROUP["?"])[0];
const icon = (c) => (GROUP[c] || GROUP["?"])[1];
const chainColor = (m) => CHAIN[m] || "#9e9e9e";
const pct = (t, g) => (g ? Math.round((t / g) * 100) : 0);

class EinkaufCard extends HTMLElement {
  static getConfigElement() { return document.createElement("einkauf-card-editor"); }
  static getStubConfig() { return {}; }

  setConfig(config) {
    this._config = { gruppen: 5, kompakt: false, hinweise: true, ...config };
    this._month = null;     // "2026-08" = earlier month tapped
    this._person = null;    // person chip
    this._details = {};     // answers of einkauf.details per "month|person"
    this._categories = null;
    this._pick = null;      // unassigned article being assigned
    this._done = new Set(); // assigned in this session (hidden until the sensor updates)
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `<style>${CSS}</style><ha-card class="${this._config.kompakt ? "kompakt" : ""}">
      <div class="inhalt"></div></ha-card><dialog class="pdlg"></dialog>`;
    const dlg = this.shadowRoot.querySelector("dialog");
    if (dlg && dlg.addEventListener) {
      dlg.addEventListener("click", (e) => { if (e.target === dlg) this._close(); });
      dlg.addEventListener("cancel", (e) => { e.preventDefault(); this._close(); });
      dlg.addEventListener("close", () => this._unlockScroll());
    }
    this._draw(); // skeleton with "…" before hass arrives
  }

  set hass(hass) {
    this._hass = hass;
    this._ids = this._findEntities(hass);
    const ids = this._ids;
    const s = (id) => id && hass.states[id];
    const key = [ids.entity, ids.jahr, ids.coupons, ids.status].map((id) => { const x = s(id); return x ? x.state + x.last_updated : "-"; }).join("|");
    if (key === this._key) return;
    this._key = key;
    this._details = {};
    this._done.clear();
    if (this._month || this._person) this._fetch();
    this._draw();
  }

  get _t() {
    const lang = ((this._hass && (this._hass.locale?.language || this._hass.language)) || "de").slice(0, 2);
    return T[lang] || T.en;
  }
  get _lang() { return ((this._hass && (this._hass.locale?.language || this._hass.language)) || "de"); }

  _euro(n, d = 0) {
    if (n == null || isNaN(n)) return "…";
    const cur = (this._hass && this._hass.config && this._hass.config.currency) || "EUR";
    return Number(n).toLocaleString(this._lang, { style: "currency", currency: cur, minimumFractionDigits: d, maximumFractionDigits: d });
  }
  _monthName(m, style = "long") {
    if (!m) return "";
    return new Date(Number(m.slice(0, 4)), Number(m.slice(5, 7)) - 1, 1).toLocaleDateString(this._lang, { month: style });
  }
  _day(iso) {
    if (!iso) return "";
    const d = new Date(iso.length === 19 ? iso : iso.replace("Z", "+00:00"));
    if (isNaN(d)) return "";
    const same = (a, b) => a.toDateString() === b.toDateString();
    if (same(d, new Date())) return this._t.today;
    if (same(d, new Date(Date.now() - 864e5))) return this._t.yesterday;
    return d.toLocaleDateString(this._lang, { weekday: "short", day: "numeric", month: "numeric" });
  }

  /** Configured entities, or the integration's own ones. */
  _findEntities(hass) {
    const c = this._config;
    const states = hass.states || {};
    const reg = hass.entities || {};
    const ours = Object.keys(reg).filter((e) => reg[e].platform === "einkauf");
    const byKey = (k) => ours.find((e) => reg[e].translation_key === k);
    const month = c.entity || Object.keys(states).find((e) => e.startsWith("sensor.") && states[e].attributes?.integration === "einkauf");
    return {
      entity: month,
      jahr: c.jahr || c.year || byKey("year") || Object.keys(states).find((e) => e !== month && e.startsWith("sensor.einkauf") && "previous_year_to_month" in (states[e].attributes || {})),
      coupons: c.coupons || byKey("coupons") || ["sensor.einkauf_coupons", "sensor.einkauf_lidl_coupons"].find((e) => states[e]),
      status: c.status || byKey("status") || ["sensor.einkauf_status"].find((e) => states[e]),
    };
  }

  /** Data of the running month (attributes of the month sensor). */
  get _d() {
    const id = this._ids && this._ids.entity;
    const st = this._hass && id && this._hass.states[id];
    return st && st.attributes && st.attributes.groups ? { total: Number(st.state), ...st.attributes } : null;
  }

  _detailKey(month = this._month, person = this._person) { return `${month || ""}|${person || ""}`; }

  /** What is shown: running month, fetched details, or provisional from `history` (main groups only). */
  _view() {
    const d = this._d;
    if (!d || (!this._month && !this._person)) return d;
    const det = this._details[this._detailKey()];
    if (det && det.groups) return { ...det, full: true };
    if (this._person) return { ...d, loading: true };
    const v = (d.history || []).find((x) => x.month === this._month);
    if (!v) return d;
    const avg = Object.fromEntries((d.groups || []).map((g) => [g.code, g.average]));
    const names = Object.fromEntries((d.groups || []).map((g) => [g.code, g.name]));
    return {
      month: v.month, total: v.euro, average: d.average, chains: v.chains || {}, items: [], receipts: [], provisional: true,
      groups: Object.entries(v.groups || {}).map(([code, e]) => ({ code, name: names[code] || code, euro: e, average: avg[code] || 0, subs: [] }))
        .sort((a, b) => b.euro - a.euro),
    };
  }

  async _call(data) {
    const r = await this._hass.callWS({ type: "call_service", domain: "einkauf", service: "details", service_data: data, return_response: true });
    return r && r.response;
  }

  async _fetch() {
    const key = this._detailKey();
    if (!this._hass || this._details[key]) return;
    this._details[key] = { loading: true };
    const data = {};
    if (this._month) data.monat = this._month;
    if (this._person) data.person = this._person;
    try {
      const r = await this._call(data);
      this._details[key] = r || { error: true };
      if (r && r.categories) this._categories = r.categories;
    } catch (e) {
      this._details[key] = { error: true }; // e.g. service not loaded yet – the provisional view stays
    }
    if (this._detailKey() === key) this._draw();
  }

  _chooseMonth(month) {
    const d = this._d;
    this._month = !d || month === d.month || month === this._month ? null : month;
    if (this._month || this._person) this._fetch();
    this._draw();
  }

  _choosePerson(person) {
    this._person = person || null;
    if (this._month || this._person) this._fetch();
    this._draw();
  }

  _draw() {
    const root = this.shadowRoot;
    const box = root && root.querySelector && root.querySelector(".inhalt");
    const html = this._cardHtml();
    if (box) box.innerHTML = html; else this._html = html; // node test without DOM
    if (!box) return;
    this._bind(box);
    const dlg = root.querySelector("dialog");
    if (dlg && dlg.open) this._dialogBody(dlg);
  }

  _bind(el) {
    el.querySelectorAll("[data-gruppe]").forEach((x) => x.addEventListener("click", () => this._open("group", x.dataset.gruppe)));
    el.querySelectorAll("[data-dialog]").forEach((x) => x.addEventListener("click", () => this._open(x.dataset.dialog)));
    el.querySelectorAll("[data-monat]").forEach((x) => x.addEventListener("click", () => this._chooseMonth(x.dataset.monat)));
    el.querySelectorAll("[data-person]").forEach((x) => x.addEventListener("click", () => this._choosePerson(x.dataset.person)));
  }

  _cardHtml() {
    const c = this._config;
    const t = this._t;
    const d = this._d;
    const a = this._view();
    const h = this._hass;
    const ids = this._ids || {};
    const yearSt = h && ids.jahr && h.states[ids.jahr];
    const earlier = !!(d && a && a.month !== d.month);
    const det = (earlier || this._person) ? this._details[this._detailKey()] : null;
    const mName = (a && this._monthName(a.month)) || "…";
    const chains = a ? Object.entries(a.chains || {}).sort((x, y) => y[1] - x[1]).map(([m, e]) => `${esc(m)} ${this._euro(e)}`).join(" · ") : "…";
    const year = this._person ? (a && !a.loading ? a.year : null) : (yearSt ? Number(yearSt.state) : null);
    const prev = this._person ? (a && a.previous_year_to_month) : (yearSt ? yearSt.attributes.previous_year_to_month : null);
    const missing = h && !ids.entity;

    const groups = a && !a.loading ? a.groups.filter((g) => g.euro > 0) : [];
    const max = Math.max(1, ...groups.map((g) => Math.max(g.euro, g.average || 0)));
    const shown = groups.slice(0, c.kompakt ? Math.min(4, c.gruppen) : c.gruppen);
    const rest = groups.slice(shown.length);
    const restSum = rest.reduce((s, g) => s + g.euro, 0);
    const empty = !a || a.loading ? Array.from({ length: c.kompakt ? 4 : c.gruppen }, () =>
      `<div class="gz leer"><ha-icon icon="mdi:cart-outline"></ha-icon><span class="gn">…</span><span class="gb"></span><span class="ge">…</span></div>`).join("") : "";

    const n = c.kompakt ? 6 : 12;
    const base = this._person && det && det.history ? det : d;
    const hist = base ? (base.history || []).slice(-n) : [];
    const vmax = Math.max(1, ...hist.map((v) => v.euro));
    const tiles = `<div class="unter">${t.lastMonths.replace("{n}", n)} · ${t.tapToView}</div><div class="tage">${
      (hist.length ? hist : Array.from({ length: n }, () => null)).map((v, i, arr) => !v
        ? `<div class="tag"><div class="tt">…</div><div class="tw">…</div></div>`
        : `<button class="tag ${i === arr.length - 1 ? "heute" : ""} ${a && v.month === a.month ? "gewaehlt" : ""}" data-monat="${esc(v.month)}">
            <div class="tt">${esc(this._monthName(v.month, "short"))}</div><div class="tw">${v.euro ? this._euro(v.euro) : "–"}</div>
            <div class="strich"><i style="width:${v.euro ? Math.max(8, (v.euro / vmax) * 100) : 0}%"></i></div>
            ${i === arr.length - 1 ? `<div class="tz">${t.sofar}</div>` : ""}</button>`).join("")}</div>`;

    const coupSt = h && ids.coupons && h.states[ids.coupons];
    const coupons = coupSt && !isNaN(Number(coupSt.state)) ? Number(coupSt.state) : null;
    const last = d && d.receipts && d.receipts[0];
    const foot = [
      coupons != null ? `<span><ha-icon icon="mdi:ticket-percent-outline"></ha-icon>${coupons} ${t.couponsActive}</span>` : "",
      last ? `<span>${t.lastPurchase} ${esc(this._day(last.date))} · ${esc(last.chain)} ${this._euro(last.total, 2)}</span>` : "",
    ].filter(Boolean).join("");

    const stSt = h && ids.status && h.states[ids.status];
    const problem = c.hinweise && stSt && ["login_required", "error"].includes(stSt.state)
      ? `<div class="hinweis"><ha-icon icon="mdi:alert-outline"></ha-icon>${stSt.state === "login_required" ? t.loginHint : t.errorHint}</div>` : "";
    const open = d ? (d.unassigned_items || []).filter((u) => !this._done.has(`${u.provider}|${u.key}`)) : [];
    const persons = (d && d.persons) || [];
    const chips = persons.length > 1 ? `<div class="chips">${[null, ...persons].map((p) =>
      `<button class="chip ${(p || null) === this._person ? "an" : ""}" data-person="${esc(p || "")}">${esc(p || t.all)}</button>`).join("")}</div>` : "";
    const k1sub = !earlier ? (det && det.loading ? t.loading : t.untilToday) : det && det.loading ? t.loading : a.provisional ? `${t.wholeMonth} ≈` : t.wholeMonth;

    return `
      <div class="kopf"><div class="kicon"><ha-icon icon="mdi:cart-outline"></ha-icon></div>
        <div class="ktext"><div class="titel">${esc(c.title || t.title)}</div>
          ${missing ? `<div class="sub">${t.notSetUp}</div>`
            : `<button class="sub laeden" data-dialog="stores">${esc(mName)} · ${chains} <span class="pfeil">›</span></button>`}</div></div>
      ${problem}${chips}
      <div class="kpis">
        <div class="kpi ${earlier ? "frueher" : ""}" style="--f:#43a047"><div class="kt">${esc(mName)}</div><div class="kw">${this._euro(a && !a.loading ? a.total : null)}</div><div class="ku">${k1sub}</div></div>
        <div class="kpi" style="--f:#5c6bc0"><div class="kt">${t.avgMonth}</div><div class="kw">${this._euro(a && !a.loading ? a.average : null)}</div><div class="ku">${t.last12}</div></div>
        <div class="kpi" style="--f:#ff9800"><div class="kt">${t.year} ${esc(((d && d.month) || "").slice(0, 4))}</div><div class="kw">${this._euro(year)}</div><div class="ku">${year != null && prev ? `${t.prevYear} ${this._euro(prev)}` : "&nbsp;"}</div></div>
      </div>
      <div class="unter zeile"><span>${t.what} · ${esc(mName.toUpperCase())}</span>${earlier ? `<button class="zurueck" data-monat="${esc(d.month)}">${t.back} ${esc(this._monthName(d.month))}</button>` : ""}</div>
      <div class="gruppen">${a && !a.loading ? shown.map((g) => this._row(g, max)).join("") : empty}
        ${rest.length ? `<button class="gz mehr" data-dialog="all"><ha-icon icon="mdi:dots-horizontal"></ha-icon><span class="gn">${rest.length} ${t.moreGroups}</span><span class="gb"></span><span class="ge">${this._euro(restSum)}</span></button>` : ""}
      </div>
      ${tiles}
      <div class="fuss">${foot}<button class="link" data-dialog="receipts">${t.purchases} ›</button></div>
      ${open.length && !c.kompakt ? `<button class="offen" data-dialog="unassigned"><ha-icon icon="mdi:new-box"></ha-icon>${t.unassignedLink.replace("{n}", open.length)}</button>` : ""}
      <div class="erkl">${t.footnote}</div>`;
  }

  _row(g, max) {
    return `<button class="gz" data-gruppe="${esc(g.code)}" style="--f:${color(g.code)}">
      <ha-icon icon="${icon(g.code)}"></ha-icon><span class="gn">${esc(g.name)}</span>
      <span class="gb"><i style="width:${(g.euro / max) * 100}%"></i>${g.average ? `<b style="left:${Math.min(100, (g.average / max) * 100)}%"></b>` : ""}</span>
      <span class="ge">${this._euro(g.euro)}</span></button>`;
  }

  _chainBadge(chain, logo) {
    return logo ? `<img class="logo" src="${esc(logo)}" alt="${esc(chain)}">`
      : `<b class="mk" style="--f:${chainColor(chain)}">${esc(chain)}</b>`;
  }

  // ---------------------------------------------------------------- dialogs

  _open(kind, group) {
    const dlg = this.shadowRoot.querySelector("dialog");
    const a = this._view();
    if (!dlg || !a) return;
    const t = this._t;
    this._dlg = { kind, group };
    this._pick = null;
    const g = group && (a.groups || []).find((x) => x.code === group);
    const title = { group: g ? g.name : "", all: t.allGroups, receipts: t.purchases, stores: t.stores, unassigned: t.unassigned }[kind];
    const ic = { group: icon(group), all: "mdi:format-list-bulleted", receipts: "mdi:receipt-text-outline", stores: "mdi:store-outline", unassigned: "mdi:new-box" }[kind];
    dlg.innerHTML = `<div class="pkopf" style="--f:${kind === "group" ? color(group) : "var(--primary-color)"}">
      <div class="picon"><ha-icon icon="${ic}"></ha-icon></div><div class="pt">${esc(title)}</div>
      <button class="pzu" aria-label="${t.close}"><ha-icon icon="mdi:close"></ha-icon></button></div><div class="pinhalt"></div>`;
    dlg.querySelector(".pzu").addEventListener("click", () => this._close());
    if (kind === "unassigned" && !this._categories) this._loadCategories();
    this._dialogBody(dlg);
    if (!dlg.open) {
      dlg.showModal();
      document.documentElement.style.overflow = "hidden"; // page behind must not scroll
    }
    dlg.querySelector(".pzu").blur();
  }

  async _loadCategories() {
    try {
      const r = await this._call({});
      if (r && r.categories) this._categories = r.categories;
    } catch (e) { /* stays without picker */ }
    const dlg = this.shadowRoot.querySelector("dialog");
    if (dlg && dlg.open) this._dialogBody(dlg);
  }

  _dialogBody(dlg) {
    const p = dlg.querySelector(".pinhalt");
    const a = this._view();
    if (!p || !a || !this._dlg) return;
    const { kind, group } = this._dlg;
    p.innerHTML = kind === "group" ? this._groupHtml(a, group) : kind === "all" ? this._allHtml(a)
      : kind === "stores" ? this._storesHtml(a) : kind === "unassigned" ? this._unassignedHtml() : this._receiptsHtml(a);
    this._bind(p);
    p.querySelectorAll("[data-artikel]").forEach((x) => x.addEventListener("click", () => {
      this._pick = this._pick && this._pick.i === x.dataset.artikel && !this._pick.main ? null : { i: x.dataset.artikel };
      this._dialogBody(dlg);
    }));
    p.querySelectorAll("[data-haupt]").forEach((x) => x.addEventListener("click", () => {
      const cat = (this._categories || []).find((g) => g.code === x.dataset.haupt);
      if (cat && cat.subs.length) { this._pick = { ...this._pick, main: cat.code }; this._dialogBody(dlg); } else this._assign(x.dataset.haupt);
    }));
    p.querySelectorAll("[data-code]").forEach((x) => x.addEventListener("click", () => this._assign(x.dataset.code)));
  }

  async _assign(code) {
    const d = this._d;
    const items = (d && d.unassigned_items) || [];
    const item = this._pick && items[Number(this._pick.i)];
    if (!item) return;
    this._pick = null;
    this._done.add(`${item.provider}|${item.key}`);
    const dlg = this.shadowRoot.querySelector("dialog");
    if (dlg && dlg.open) this._dialogBody(dlg);
    try {
      await this._hass.callService("einkauf", "zuordnen", { provider: item.provider, key: item.key, code, name: item.name });
    } catch (e) {
      this._done.delete(`${item.provider}|${item.key}`);
      if (dlg && dlg.open) this._dialogBody(dlg);
    }
  }

  _provisional(a) {
    if (!a.provisional) return "";
    return `<div class="leer klein">${this._t.detailsLater}</div>`;
  }

  _groupHtml(a, code) {
    const t = this._t;
    const d = this._person && this._details[this._detailKey(null, this._person)]?.history ? this._details[this._detailKey(null, this._person)] : this._d;
    const g = (a.groups || []).find((x) => x.code === code) || {
      code, name: ((d && d.groups) || []).find((x) => x.code === code)?.name || code, euro: 0, subs: [],
      average: ((d && d.groups) || []).find((x) => x.code === code)?.average || 0 };
    const name = this._monthName(a.month);
    const subs = g.subs || [];
    const umax = Math.max(1, ...subs.map((u) => u.euro));
    const items = (a.items || []).filter((x) => x.code === code).slice(0, 5);
    const hist = (d ? d.history || [] : []).map((v) => ({ month: v.month, euro: (v.groups || {})[code] || 0 }));
    const vmax = Math.max(1, ...hist.map((v) => v.euro));
    const diff = g.average ? Math.round(((g.euro - g.average) / g.average) * 100) : null;
    const sofar = this._d && a.month === this._d.month ? t.sofar : "";
    return `
      <div class="satz">${esc(name)} ${sofar} <b>${this._euro(g.euro, 2)}</b>${g.average ? ` · ${t.avgMonth} ${this._euro(g.average)}` : ""}${
        diff != null && Math.abs(diff) >= 10 ? ` <span class="pill" style="--f:${diff > 0 ? "#ff9800" : "#43a047"}">${diff > 0 ? "+" : ""}${diff} %</span>` : ""}</div>
      ${this._provisional(a)}
      ${subs.length ? `<div class="unter">${t.subgroups}</div><div class="gruppen">${subs.map((u) => `
        <div class="gz statisch" style="--f:${color(code)}"><span class="gn">${esc(u.name)}</span>
          <span class="gb"><i style="width:${(u.euro / umax) * 100}%"></i></span><span class="ge">${this._euro(u.euro, 2)}</span></div>`).join("")}</div>` : ""}
      ${items.length ? `<div class="unter">${t.biggest} ${esc(name.toUpperCase())}</div><div class="liste">${items.map((x) => `
        <div class="lz"><span>${esc(x.name)}${x.count > 1 ? ` <i>${x.count}×</i>` : ""}</span><b>${this._euro(x.euro, 2)}</b></div>`).join("")}</div>` : ""}
      <div class="unter zeile">${this._d && a.month !== this._d.month
        ? `<span>${t.months12}</span><button class="zurueck" data-monat="${esc(this._d.month)}">${t.back} ${esc(this._monthName(this._d.month))}</button>`
        : `<span>${t.months12} · ${t.tapToView}</span>`}</div>
      <div class="tage">${hist.map((v, i) => `<button class="tag ${i === hist.length - 1 ? "heute" : ""} ${v.month === a.month ? "gewaehlt" : ""}" style="--f:${color(code)}" data-monat="${esc(v.month)}">
        <div class="tt">${esc(this._monthName(v.month, "short"))}</div><div class="tw">${v.euro ? this._euro(v.euro) : "–"}</div>
        <div class="strich"><i style="width:${v.euro ? Math.max(8, (v.euro / vmax) * 100) : 0}%"></i></div></button>`).join("")}</div>`;
  }

  _allHtml(a) {
    const t = this._t;
    const groups = (a.groups || []).filter((g) => g.euro > 0);
    const max = Math.max(1, ...groups.map((g) => Math.max(g.euro, g.average || 0)));
    const sum = groups.reduce((s, g) => s + g.euro, 0);
    return `<div class="satz">${esc(this._monthName(a.month))} ${t.together} <b>${this._euro(sum, 2)}</b> – ${t.tapGroup}</div>
      <div class="gruppen">${groups.map((g) => this._row(g, max)).join("")}</div>`;
  }

  _receiptsHtml(a) {
    const t = this._t;
    const earlier = this._d && a.month !== this._d.month;
    const items = (a.items || []).slice(0, 8);
    const rows = a.receipts || [];
    const multi = ((this._d && this._d.persons) || []).length > 1;
    return `${this._provisional(a)}
      <div class="unter">${earlier ? `${t.purchasesIn} ${esc(this._monthName(a.month).toUpperCase())}` : t.lastPurchases}</div><div class="liste">${rows.map((b) => `
        <div class="lz"><span>${this._chainBadge(b.chain, b.logo)} ${esc(this._day(b.date))}
          <i>${b.items} ${t.articles}${multi ? ` · ${esc(b.person)}` : ""}</i></span><b>${this._euro(b.total, 2)}</b></div>`).join("") || `<div class="leer">${t.noReceipts}</div>`}</div>
      ${items.length ? `<div class="unter">${t.biggest} ${esc(this._monthName(a.month).toUpperCase())}</div><div class="liste">${items.map((x) => `
        <div class="lz"><span>${esc(x.name)}${x.count > 1 ? ` <i>${x.count}×</i>` : ""} <i>· ${esc(x.group)}</i></span><b>${this._euro(x.euro, 2)}</b></div>`).join("")}</div>` : ""}`;
  }

  _storesHtml(a) {
    const t = this._t;
    const base = this._person ? this._details[this._detailKey(null, this._person)] || {} : this._d;
    const stores = (base && base.stores) || [];
    const year = ((this._d && this._d.month) || "").slice(0, 4);
    const hist = (base && base.history) || [];
    const names = stores.length ? stores.map((l) => l.chain) : Object.keys((a && a.chains) || {});
    const logos = Object.fromEntries(stores.map((l) => [l.chain, l.logo]));
    const bar = (values) => {
      const all = values.reduce((s, [, e]) => s + e, 0);
      return `<div class="aufteilung">${values.filter(([, e]) => e > 0).map(([m, e]) => `<i style="flex:${e};--f:${chainColor(m)}"></i>`).join("")}</div>
        <div class="legende">${values.map(([m, e]) => `<span><b style="--f:${chainColor(m)}"></b>${esc(m)} ${this._euro(e)} · ${pct(e, all)} %</span>`).join("")}</div>`;
    };
    const monthValues = names.map((m) => [m, ((a && a.chains) || {})[m] || 0]);
    const yearValues = stores.map((l) => [l.chain, l.year]);
    const vmax = Math.max(1, ...hist.map((v) => v.euro));
    const multi = ((this._d && this._d.persons) || []).length > 1 && !this._person;
    return `
      <div class="unter">${esc(this._monthName(a.month).toUpperCase())}</div>${bar(monthValues)}
      ${stores.length ? `<div class="unter">${t.year.toUpperCase()} ${esc(year)}</div>${bar(yearValues)}
      <div class="laeden">${stores.map((l) => `
        <div class="laden" style="--f:${chainColor(l.chain)}">
          <div class="lk"><b>${logos[l.chain] ? `<img class="logo gross" src="${esc(logos[l.chain])}" alt="">` : ""}${esc(l.chain)}</b><span>${this._euro(l.year)}</span></div>
          <div class="lu">${l.receipts_year} ${t.purchasesShort} ${esc(year)} · Ø ${this._euro(l.per_receipt, 2)} ${t.perPurchase}${l.saved_year >= 1 ? ` · ${this._euro(l.saved_year)} ${t.saved}` : ""}</div>
          ${multi && Object.keys(l.persons || {}).length > 1 ? Object.entries(l.persons).map(([p, e]) => `<div class="fil"><span>${esc(p)}</span><i></i><b>${this._euro(e)}</b></div>`).join("") : ""}
          ${(l.branches || []).slice(0, 4).map((f) => `<div class="fil"><span>${esc(f.name)}</span><i>${f.receipts}×</i><b>${this._euro(f.year)}</b></div>`).join("")}
        </div>`).join("")}</div>` : ""}
      ${hist.some((v) => v.chains) ? `<div class="unter">${t.months12} · ${t.tapToView}</div>
      <div class="monate">${hist.slice().reverse().map((v) => `<button class="mz ${a && v.month === a.month ? "gewaehlt" : ""}" data-monat="${esc(v.month)}"><span class="mn">${esc(this._monthName(v.month, "short"))} ${v.month.slice(2, 4)}</span>
        <span class="mb">${names.map((m) => { const e = (v.chains || {})[m] || 0; return e ? `<i style="width:${(e / vmax) * 100}%;--f:${chainColor(m)}"></i>` : ""; }).join("")}</span>
        <span class="mw">${names.map((m) => `<em style="--f:${chainColor(m)}">${this._euro((v.chains || {})[m] || 0)}</em>`).join("")}</span></button>`).join("")}</div>` : ""}`;
  }

  _unassignedHtml() {
    const t = this._t;
    const d = this._d;
    const items = ((d && d.unassigned_items) || []).map((u, i) => ({ ...u, i })).filter((u) => !this._done.has(`${u.provider}|${u.key}`));
    if (!items.length) return `<div class="leer">${t.none}</div>`;
    const cats = (this._categories || []).filter((g) => g.code !== "?");
    const picker = (u) => {
      if (!this._pick || Number(this._pick.i) !== u.i) return "";
      if (!cats.length) return `<div class="leer klein">${t.loading}</div>`;
      const main = this._pick.main && cats.find((g) => g.code === this._pick.main);
      if (main) {
        return `<div class="wahl">${main.subs.map((s) => `<button class="wk" style="--f:${main.color}" data-code="${esc(s.code)}">${esc(s.name)}</button>`).join("")}
          <button class="wk nur" style="--f:${main.color}" data-code="${esc(main.code)}">${esc(main.name)} · ${t.onlyGroup}</button></div>`;
      }
      return `<div class="wahl">${cats.map((g) => `<button class="wk" style="--f:${g.color}" data-haupt="${esc(g.code)}"><ha-icon icon="${esc(g.icon)}"></ha-icon>${esc(g.name)}</button>`).join("")}</div>`;
    };
    return `<div class="satz klein">${t.unassignedIntro}</div><div class="liste">${items.map((u) => `
      <button class="lz art ${this._pick && Number(this._pick.i) === u.i ? "an" : ""}" data-artikel="${u.i}"><span>${this._chainBadge(u.chain, null)} ${esc(u.name)}${u.count > 1 ? ` <i>${u.count}×</i>` : ""}</span><b>${this._euro(u.euro, 2)}</b></button>
      ${picker(u)}`).join("")}</div>`;
  }

  _close() {
    const dlg = this.shadowRoot.querySelector("dialog");
    if (dlg && dlg.open) dlg.close();
    this._dlg = null;
    this._pick = null;
    this._unlockScroll();
  }

  disconnectedCallback() { this._unlockScroll(); }

  _unlockScroll() {
    // only if no popup-card is open (it locks scrolling itself)
    if (typeof document !== "undefined" && !document.documentElement.classList.contains("popup-offen")) document.documentElement.style.overflow = "";
  }

  getCardSize() { return 6; }
  getGridOptions() { return { columns: "full", min_columns: 6, rows: "auto" }; }
}

/** Visual editor. Everything is optional – the card finds the integration's sensors itself. */
class EinkaufCardEditor extends HTMLElement {
  setConfig(config) { this._config = { ...config }; this._render(); }
  set hass(hass) { this._hass = hass; if (this._form) this._form.hass = hass; else this._render(); }
  _render() {
    if (!this._hass || !this._config) return;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      const de = (this._hass.locale?.language || this._hass.language || "").startsWith("de");
      const labels = de
        ? { title: "Titel", entity: "Monats-Sensor", jahr: "Jahres-Sensor", coupons: "Coupon-Sensor", status: "Status-Sensor", gruppen: "Gruppen auf der Karte", kompakt: "Kompakt (Wand-Tablet)", hinweise: "Hinweise bei Problemen" }
        : { title: "Title", entity: "Month sensor", jahr: "Year sensor", coupons: "Coupon sensor", status: "Status sensor", gruppen: "Groups on the card", kompakt: "Compact (wall tablet)", hinweise: "Show problems" };
      const sensor = { entity: { domain: "sensor", integration: "einkauf" } };
      this._form.schema = [
        { name: "title", selector: { text: {} } },
        { name: "entity", selector: sensor }, { name: "jahr", selector: sensor },
        { name: "coupons", selector: sensor }, { name: "status", selector: sensor },
        { name: "gruppen", selector: { number: { min: 3, max: 12, mode: "box" } } },
        { name: "kompakt", selector: { boolean: {} } }, { name: "hinweise", selector: { boolean: {} } },
      ];
      this._form.computeLabel = (s) => labels[s.name] || s.name;
      this._form.addEventListener("value-changed", (e) => {
        this._config = e.detail.value;
        this.dispatchEvent(new CustomEvent("config-changed", { detail: { config: this._config }, bubbles: true, composed: true }));
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.data = { gruppen: 5, kompakt: false, hinweise: true, ...this._config };
  }
}

const CSS = `
  :host { display: block; }
  ha-card { padding: 16px; container-type: inline-size; }
  button { font: inherit; color: inherit; }
  .kopf { display: flex; align-items: center; gap: 12px; }
  .kicon { width: 42px; height: 42px; border-radius: 50%; display: grid; place-items: center; flex: none;
    background: color-mix(in srgb, #43a047 18%, transparent); color: #43a047; }
  .ktext { min-width: 0; flex: 1; }
  .titel { font-size: 18px; font-weight: 600; }
  .sub { font-size: 13px; color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; display: block; max-width: 100%; }
  .sub.laeden { all: unset; box-sizing: border-box; cursor: pointer; font-size: 13px; color: var(--secondary-text-color); display: block; max-width: 100%;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; padding: 4px 0; }
  .sub.laeden .pfeil { color: var(--primary-color); font-weight: 700; }
  .hinweis { display: flex; gap: 8px; align-items: center; margin-top: 10px; padding: 8px 10px; border-radius: 12px; font-size: 13px;
    background: color-mix(in srgb, #ff9800 14%, transparent); }
  .hinweis ha-icon { color: #ff9800; --mdc-icon-size: 20px; flex: none; }
  .chips { display: flex; gap: 6px; margin-top: 10px; overflow-x: auto; scrollbar-width: none; }
  .chip { all: unset; box-sizing: border-box; cursor: pointer; min-height: 36px; padding: 6px 14px; border-radius: 18px; font-size: 13.5px; white-space: nowrap;
    background: rgba(var(--rgb-disabled-color, 150,150,150), .14); }
  .chip.an { background: rgba(var(--rgb-primary-color), .18); color: var(--primary-color); font-weight: 600; }
  .chip:focus-visible { outline: 2px solid var(--primary-color); }
  .kpis { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-top: 12px; }
  .kpi { border-radius: 14px; padding: 10px; background: color-mix(in srgb, var(--f) 10%, transparent); min-width: 0; box-sizing: border-box; border: 1.5px solid transparent; }
  .kpi.frueher { border-color: color-mix(in srgb, var(--f) 45%, transparent); }
  .kt { font-size: 11.5px; text-transform: uppercase; color: var(--f); font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .kw { font-size: 20px; font-weight: 700; margin-top: 2px; white-space: nowrap; }
  .ku { font-size: 11.5px; color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .unter { font-size: 12px; text-transform: uppercase; color: var(--secondary-text-color); margin: 16px 0 6px; letter-spacing: .02em; }
  .unter.zeile { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  .zurueck { all: unset; cursor: pointer; text-transform: none; font-size: 12.5px; font-weight: 600; color: var(--primary-color); padding: 6px 0; white-space: nowrap; }
  .gruppen { display: flex; flex-direction: column; gap: 2px; }
  .gz { all: unset; box-sizing: border-box; display: grid; grid-template-columns: 24px minmax(0, 1fr) minmax(48px, 34%) 4.2em; align-items: center;
    gap: 8px; min-height: 40px; padding: 2px 6px; border-radius: 10px; cursor: pointer; font-size: 14px; }
  .gz.statisch { grid-template-columns: minmax(0, 1fr) minmax(48px, 34%) 5em; cursor: default; }
  .gz:hover:not(.statisch) { background: rgba(var(--rgb-disabled-color, 150,150,150), .1); }
  .gz:focus-visible, .tag:focus-visible { outline: 2px solid var(--primary-color); }
  .gz ha-icon { --mdc-icon-size: 20px; color: var(--f, var(--secondary-text-color)); }
  .gn { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .gb { position: relative; height: 10px; border-radius: 5px; background: rgba(var(--rgb-disabled-color, 150,150,150), .14); }
  .gb i { position: absolute; inset: 0 auto 0 0; border-radius: 5px; background: var(--f); }
  .gb b { position: absolute; top: -3px; width: 2px; height: 16px; margin-left: -1px; background: var(--primary-text-color); opacity: .55; border-radius: 1px; }
  .ge { text-align: right; font-weight: 600; white-space: nowrap; }
  .gz.leer, .gz.mehr { color: var(--secondary-text-color); }
  .tage { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 3px; row-gap: 6px; }
  .tag { all: unset; box-sizing: border-box; text-align: center; border-radius: 12px; padding: 6px 2px; min-width: 0; overflow: hidden; --f: #5c6bc0;
    border: 1.5px solid transparent; }
  button.tag { cursor: pointer; }
  .tag.heute { background: rgba(var(--rgb-primary-color), .1); }
  .tag.gewaehlt { border-color: var(--primary-color); background: rgba(var(--rgb-primary-color), .14); }
  .tt { font-size: 12px; color: var(--secondary-text-color); }
  .tw { font-size: 12px; font-weight: 700; white-space: nowrap; margin-top: 2px; }
  .tz { font-size: 10.5px; color: var(--secondary-text-color); }
  .strich { height: 3px; width: 80%; margin: 4px auto 0; }
  .strich i { display: block; height: 3px; border-radius: 2px; background: var(--f); margin: 0 auto; }
  .fuss { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 14px; margin-top: 14px; font-size: 13px; color: var(--secondary-text-color); }
  .fuss span { display: inline-flex; align-items: center; gap: 4px; }
  .fuss ha-icon { --mdc-icon-size: 18px; color: #ff9800; }
  .link { all: unset; cursor: pointer; margin-left: auto; color: var(--primary-color); font-weight: 600; padding: 10px 0; }
  .offen { all: unset; box-sizing: border-box; cursor: pointer; display: flex; align-items: center; gap: 6px; min-height: 40px; font-size: 13px; color: var(--primary-color); font-weight: 600; }
  .offen ha-icon { --mdc-icon-size: 18px; color: #9e9e9e; }
  .erkl { font-size: 11px; color: var(--secondary-text-color); margin-top: 2px; }
  .kompakt .erkl { display: none; }
  .satz { font-size: 15px; margin-bottom: 4px; }
  .satz.klein { font-size: 13.5px; color: var(--secondary-text-color); }
  .pill { display: inline-block; font-size: 12px; font-weight: 700; border-radius: 12px; padding: 2px 8px; color: var(--f);
    background: color-mix(in srgb, var(--f) 15%, transparent); }
  .liste { display: flex; flex-direction: column; }
  .lz { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 8px 2px; border-bottom: 1px solid var(--divider-color); font-size: 14px; }
  .lz:last-child { border-bottom: 0; }
  .lz span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .lz i { color: var(--secondary-text-color); font-style: normal; font-size: 12.5px; }
  .lz > b { white-space: nowrap; }
  button.lz.art { all: unset; box-sizing: border-box; display: flex; justify-content: space-between; align-items: center; gap: 12px; min-height: 44px; padding: 8px 6px;
    border-bottom: 1px solid var(--divider-color); font-size: 14px; cursor: pointer; border-radius: 8px; }
  button.lz.art.an { background: rgba(var(--rgb-primary-color), .12); }
  .wahl { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 6px; padding: 8px 2px 12px; }
  .wk { all: unset; box-sizing: border-box; cursor: pointer; display: flex; align-items: center; gap: 6px; min-height: 44px; padding: 6px 10px; border-radius: 12px;
    font-size: 13px; background: color-mix(in srgb, var(--f) 14%, transparent); }
  .wk ha-icon { --mdc-icon-size: 18px; color: var(--f); flex: none; }
  .wk.nur { font-weight: 600; }
  .mk { font-size: 11px; font-weight: 700; border-radius: 8px; padding: 1px 6px; margin-right: 4px; color: var(--f);
    background: color-mix(in srgb, var(--f) 16%, transparent); }
  .logo { height: 18px; width: auto; vertical-align: -4px; margin-right: 4px; border-radius: 3px; }
  .logo.gross { height: 22px; margin-right: 6px; }
  .leer { color: var(--secondary-text-color); font-size: 14px; }
  .leer.klein { font-size: 12.5px; margin: 4px 0 8px; }
  .aufteilung { display: flex; height: 14px; border-radius: 7px; overflow: hidden; gap: 2px; background: rgba(var(--rgb-disabled-color, 150,150,150), .14); }
  .aufteilung i { background: var(--f); min-width: 4px; }
  .legende { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 13px; margin-top: 6px; }
  .legende span { display: inline-flex; align-items: center; gap: 6px; }
  .legende b { width: 10px; height: 10px; border-radius: 3px; background: var(--f); }
  .laeden { display: flex; flex-direction: column; gap: 8px; margin-top: 12px; }
  .laden { border-radius: 14px; padding: 10px 12px; background: color-mix(in srgb, var(--f) 9%, transparent); }
  .lk { display: flex; justify-content: space-between; align-items: center; font-size: 15px; }
  .lk b { color: var(--f); display: inline-flex; align-items: center; }
  .lk span { font-weight: 700; }
  .lu { font-size: 12.5px; color: var(--secondary-text-color); margin: 2px 0 4px; }
  .fil { display: grid; grid-template-columns: minmax(0, 1fr) auto 4.5em; gap: 8px; font-size: 13px; padding: 3px 0; }
  .fil span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .fil i { color: var(--secondary-text-color); font-style: normal; }
  .fil b { text-align: right; }
  .monate { display: flex; flex-direction: column; }
  .mz { all: unset; box-sizing: border-box; display: grid; grid-template-columns: 3.6em minmax(0, 1fr) auto; gap: 8px; align-items: center;
    padding: 9px 6px; border-bottom: 1px solid var(--divider-color); font-size: 13px; cursor: pointer; border-radius: 8px; }
  .mz.gewaehlt { background: rgba(var(--rgb-primary-color), .14); }
  .mz:focus-visible { outline: 2px solid var(--primary-color); }
  .mz:last-child { border-bottom: 0; }
  .mn { color: var(--secondary-text-color); white-space: nowrap; }
  .mb { display: flex; height: 8px; gap: 2px; }
  .mb i { background: var(--f); border-radius: 3px; }
  .mw { display: flex; gap: 10px; justify-content: flex-end; white-space: nowrap; }
  .mw em { font-style: normal; font-weight: 600; color: var(--f); min-width: 3.4em; text-align: right; }
  dialog.pdlg { width: min(560px, calc(100vw - 24px)); max-height: calc(100dvh - 48px); padding: 0; border: 0; border-radius: 22px; overflow: hidden;
    display: flex; flex-direction: column; background: var(--ha-card-background, var(--card-background-color, #fff)); color: var(--primary-text-color);
    box-shadow: 0 12px 40px rgba(0,0,0,.35); overscroll-behavior: contain; }
  dialog.pdlg:not([open]) { display: none; }
  dialog.pdlg::backdrop { background: rgba(0,0,0,.45); }
  .pkopf { display: flex; align-items: center; gap: 10px; padding: 12px 12px 10px 16px; border-bottom: 1px solid var(--divider-color); flex: none; }
  .picon { color: var(--f); display: grid; }
  .pkopf .pt { flex: 1; min-width: 0; font-size: 17px; font-weight: 600; }
  .pzu { flex: none; width: 44px; height: 44px; border-radius: 50%; border: 0; display: grid; place-items: center; cursor: pointer;
    color: var(--primary-text-color); background: rgba(var(--rgb-disabled-color, 150,150,150), .14); }
  .pzu ha-icon { --mdc-icon-size: 22px; }
  .pzu:focus:not(:focus-visible) { outline: none; }
  .pinhalt { overflow-y: auto; padding: 12px 16px 16px; overscroll-behavior: contain; -webkit-overflow-scrolling: touch; }
  .pinhalt .unter:first-child { margin-top: 4px; }
  @container (max-width: 380px) {
    .gz { grid-template-columns: 22px minmax(0, 1fr) minmax(40px, 26%) 3.6em; gap: 6px; font-size: 13.5px; }
    .gz.statisch { grid-template-columns: minmax(0, 1fr) minmax(40px, 26%) 4.6em; }
    .kw { font-size: 18px; }
    .tw { font-size: 11px; }
  }
  @media (max-width: 420px) { ha-card { padding: 12px; } }
`;

// Loaded by the integration – an older copy (e.g. a manual Lovelace resource) must not break the page.
if (!customElements.get("einkauf-card")) {
  customElements.define("einkauf-card", EinkaufCard);
  customElements.define("einkauf-card-editor", EinkaufCardEditor);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: "einkauf-card", name: "Einkauf", preview: false, documentationURL: "https://github.com/herdtm/ha-einkauf",
    description: "Grocery spending by food group, store and person, from digital receipts (Lidl Plus, EDEKA)" });
  console.info(`%c einkauf-card ${VERSION} `, "background:#43a047;color:#fff;border-radius:3px");
}
globalThis.__EinkaufCard = EinkaufCard; // for tests
})();
