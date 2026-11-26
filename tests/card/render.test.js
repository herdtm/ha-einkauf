// Node render test of einkauf-card without a browser (synthetic data). Usage: node tests/card/render.test.js [state.json]
// With a state.json (attributes of the month sensor, e.g. from your own installation – never commit it) the card is
// rendered with that data instead and the text is printed.
'use strict';
const fs = require('fs');
const path = require('path');
const assert = require('assert');

globalThis.HTMLElement = class {
  attachShadow() {
    const self = this;
    this.shadowRoot = { set innerHTML(v) { self._root = v; }, get innerHTML() { return self._root; },
      querySelectorAll: () => [], querySelector: () => null };
  }
};
const defined = {};
globalThis.customElements = { define: (n, c) => { defined[n] = c; }, get: (n) => defined[n] };
globalThis.window = {};
globalThis.document = { createElement: () => ({}), documentElement: { style: {}, classList: { contains: () => false } } };
globalThis.console.info = () => {};
eval(fs.readFileSync(path.join(__dirname, '../../custom_components/einkauf/frontend/einkauf-card.js'), 'utf8'));
const Card = defined['einkauf-card'];
assert(Card, 'card defined');

const synthetic = {
  month: '2026-03', previous_month: 210.5, average: 250.0, persons: ['Anna', 'Ben'], integration: 'einkauf',
  chains: { Lidl: 120.4, Edeka: 40.1 },
  groups: [
    { code: 'og', name: 'Obst & Gemüse', euro: 50.2, average: 45, subs: [{ code: 'og.obst', name: 'Obst', euro: 30.2 }] },
    { code: 'me', name: 'Milchprodukte & Eier', euro: 40.3, average: 52, subs: [] },
    { code: 'neu', name: 'Noch nicht zugeordnet', euro: 70.0, average: 10, subs: [] },
  ],
  history: Array.from({ length: 12 }, (_, i) => ({ month: `2025-${String(i + 4).padStart(2, '0')}`.replace('2025-13', '2026-01').replace('2025-14', '2026-02').replace('2025-15', '2026-03'),
    euro: 200 + i, groups: { og: 50 }, chains: { Lidl: 150, Edeka: 50 }, persons: { Anna: 120, Ben: 80 }, receipts: 9 })),
  items: [{ name: 'Bananen', euro: 5.1, count: 3, code: 'og', group: 'Obst & Gemüse' }],
  receipts: [{ date: '2026-03-14T10:15:00', chain: 'Lidl', person: 'Anna', total: 7.07, items: 6, net: 6.32, logo: null }],
  stores: [{ chain: 'Lidl', logo: null, month: 120.4, year: 800, receipts_year: 30, per_receipt: 26.6, saved_year: 12,
    persons: { Anna: 500, Ben: 300 }, branches: [{ name: 'Lidl Musterstadt', year: 800, receipts: 30 }] }],
  last_purchase: '2026-03-14T10:15:00', unassigned: 70,
  unassigned_items: [{ provider: 'lidl_plus', key: '9000101', name: 'Haferdrink Barista', chain: 'Lidl', euro: 7.14, count: 6 }],
};
const file = process.argv[2];
const attrs = file ? JSON.parse(fs.readFileSync(file, 'utf8')) : synthetic;
const states = {
  'sensor.einkauf_month': { state: String(attrs.total ?? 160.5), attributes: attrs, last_updated: '1' },
  'sensor.einkauf_year': { state: '828.97', attributes: { previous_year_to_month: 700.1 }, last_updated: '1' },
  'sensor.einkauf_coupons': { state: '17', attributes: {}, last_updated: '1' },
  'sensor.einkauf_status': { state: 'login_required', attributes: {}, last_updated: '1' },
};
const text = (c) => c._html.replace(/<[^>]+>/g, ' ').replace(/&amp;/g, '&').replace(/\s+/g, ' ').trim();

function render(language, config = {}) {
  const c = new Card();
  c.setConfig(config);
  const skeleton = text(c);
  c.hass = { states, language, locale: { language }, config: { currency: 'EUR' }, entities: {},
    callWS: async () => ({ response: null }), callService: async () => {} };
  return { skeleton, out: text(c), card: c };
}

const de = render('de');
if (file) { console.log(de.out); process.exit(0); }
assert(de.skeleton.includes('…'), 'skeleton with … before hass');
for (const s of ['Einkauf', 'März', 'Lidl', 'Obst & Gemüse', '17 Coupons aktiv', 'Alle', 'Anna', 'Ben',
  'Zugang abgelaufen', '1 Artikel ohne Kategorie', 'Vorjahr', 'LETZTE 12 MONATE']) {
  assert(de.out.includes(s), `de: "${s}" missing in: ${de.out}`);
}
const en = render('en');
for (const s of ['Groceries', 'March', '17 coupons active', 'Login expired', 'Without category: 1', 'All']) {
  assert(en.out.includes(s), `en: "${s}" missing in: ${en.out}`);
}
const wall = render('de', { kompakt: true, hinweise: false });
assert(!wall.out.includes('Zugang abgelaufen'), 'wall without technical hints');
assert(!wall.out.includes('ohne Kategorie'), 'wall without assignment link');
assert(wall.out.includes('LETZTE 6 MONATE'), 'wall shows 6 months');
// the groups add up to the month total in the synthetic data
assert.strictEqual(synthetic.groups.reduce((s, g) => s + g.euro, 0).toFixed(1), '160.5');
// dialogs render without DOM errors
const c = de.card;
for (const kind of ['_storesHtml', '_receiptsHtml', '_allHtml']) assert(c[kind](c._view()).length > 50, kind);
assert(c._groupHtml(c._view(), 'og').includes('Obst'), 'group dialog');
assert(c._unassignedHtml().includes('Haferdrink'), 'unassigned dialog');
console.log('einkauf-card render test: ok');
