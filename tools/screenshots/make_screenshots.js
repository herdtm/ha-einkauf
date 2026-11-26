#!/usr/bin/env node
// Renders the README screenshots of einkauf-card (German UI) with INVENTED data only (people "Anna" and "Ben", made-up
// amounts, stores and articles). Never feed real receipts into this script – the images are published.
//
//   npm i --no-save playwright-core        (once; or set NODE_PATH to a folder that has it)
//   node tools/screenshots/make_screenshots.js [path to Chrome]
//
// Output: docs/images/*.png. The page loads the Material Design Icons font from jsDelivr at render time so the
// icons look like in Home Assistant; nothing else is fetched.
'use strict';
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright-core');

const ROOT = path.resolve(__dirname, '../..');
const OUT = path.join(ROOT, 'docs/images');
const CARD = fs.readFileSync(path.join(ROOT, 'custom_components/einkauf/frontend/einkauf-card.js'), 'utf8');
const CHROME = process.argv[2] || process.env.CHROME_PATH || {
  darwin: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  win32: 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
}[process.platform] || '/usr/bin/google-chrome';

// ---------------------------------------------------------------- invented demo data
const GROUPS = [
  ['og', 'Obst & Gemüse', '#43a047', 'mdi:food-apple-outline', [['og.obst', 'Obst'], ['og.gem', 'Gemüse'], ['og.sal', 'Salat & Kräuter']]],
  ['me', 'Milchprodukte & Eier', '#42a5f5', 'mdi:cheese', [['me.kaes', 'Käse'], ['me.jog', 'Joghurt & Quark'], ['me.milch', 'Milch'], ['me.eier', 'Eier']]],
  ['bb', 'Brot & Backwaren', '#a1887f', 'mdi:baguette', [['bb.brot', 'Brot'], ['bb.broe', 'Brötchen & Laugengebäck']]],
  ['fw', 'Fleisch, Wurst & Fisch', '#e57373', 'mdi:food-steak', [['fw.wurst', 'Wurst & Aufschnitt'], ['fw.fl', 'Fleisch & Geflügel']]],
  ['vr', 'Vorrat', '#ffb300', 'mdi:pasta', [['vr.nud', 'Nudeln, Reis & Getreide'], ['vr.fruest', 'Frühstück & Aufstriche']]],
  ['gt', 'Getränke', '#5c6bc0', 'mdi:bottle-wine-outline', [['gt.saft', 'Saft & Limo'], ['gt.kaffee', 'Kaffee & Tee']]],
  ['sk', 'Süßes & Knabbern', '#ec407a', 'mdi:candy-outline', [['sk.schoko', 'Schokolade & Süßwaren']]],
  ['tk', 'Tiefkühl', '#26c6da', 'mdi:snowflake', [['tk.fert', 'Pizza & Fertiggerichte']]],
  ['dh', 'Drogerie & Haushalt', '#78909c', 'mdi:spray-bottle', [['dh.putz', 'Putzen & Waschen']]],
];
const MONTH = [68.40, 61.25, 38.90, 44.10, 36.75, 29.80, 21.35, 17.60, 12.95];      // running month per group
const AVG = [72.10, 58.30, 41.00, 49.80, 33.20, 31.90, 19.70, 22.40, 15.10];
const SUBSHARE = [[0.55, 0.35, 0.10], [0.4, 0.3, 0.2, 0.1], [0.6, 0.4], [0.7, 0.3], [0.65, 0.35], [0.6, 0.4], [1], [1], [1]];
const r2 = (x) => Math.round(x * 100) / 100;
const groups = GROUPS.map(([code, name, color, icon, subs], i) => ({
  code, name, color, icon, euro: MONTH[i], average: AVG[i],
  subs: subs.map(([c, n], j) => ({ code: c, name: n, euro: r2(MONTH[i] * SUBSHARE[i][j]) })),
})).sort((a, b) => b.euro - a.euro); // the integration sorts groups by amount
const total = r2(MONTH.reduce((s, x) => s + x, 0));
const months = ['2025-12', '2026-01', '2026-02', '2026-03', '2026-04', '2026-05', '2026-06', '2026-07', '2026-08', '2026-09', '2026-10', '2026-11'];
const curve = [372, 318, 336, 351, 329, 344, 362, 381, 347, 339, 366, total];
const history = months.map((m, i) => ({
  month: m, euro: curve[i], receipts: 14 + (i % 4),
  groups: Object.fromEntries(GROUPS.map(([c], k) => [c, r2(curve[i] * (AVG[k] / AVG.reduce((s, x) => s + x, 0)))])),
  chains: { Lidl: r2(curve[i] * 0.68), Edeka: r2(curve[i] * 0.32) },
  persons: { Anna: r2(curve[i] * 0.57), Ben: r2(curve[i] * 0.43) },
}));
const data = {
  integration: 'einkauf', month: '2026-11', total, previous_month: 366, average: 348.70, persons: ['Anna', 'Ben'],
  chains: { Lidl: r2(total * 0.66), Edeka: r2(total * 0.34) },
  groups, history,
  items: [
    { name: 'Bio-Bananen', euro: 7.47, count: 3, code: 'og', group: 'Obst & Gemüse' },
    { name: 'Rispentomaten', euro: 6.98, count: 2, code: 'og', group: 'Obst & Gemüse' },
    { name: 'Äpfel Elstar', euro: 5.98, count: 2, code: 'og', group: 'Obst & Gemüse' },
    { name: 'Gouda in Scheiben', euro: 8.37, count: 3, code: 'me', group: 'Milchprodukte & Eier' },
    { name: 'Griechischer Joghurt', euro: 5.16, count: 4, code: 'me', group: 'Milchprodukte & Eier' },
    { name: 'Sauerteigbrot', euro: 7.80, count: 2, code: 'bb', group: 'Brot & Backwaren' },
  ],
  receipts: [
    { date: '2026-11-24T18:12:00', chain: 'Lidl', person: 'Anna', total: 41.37, items: 23, net: 40.12 },
    { date: '2026-11-22T10:05:00', chain: 'Edeka', person: 'Ben', total: 18.64, items: 9, net: 18.64 },
    { date: '2026-11-19T17:48:00', chain: 'Lidl', person: 'Ben', total: 27.90, items: 15, net: 27.15 },
    { date: '2026-11-16T09:31:00', chain: 'Lidl', person: 'Anna', total: 52.08, items: 31, net: 50.58 },
  ],
  stores: [
    { chain: 'Lidl', month: r2(total * 0.66), year: 2681.40, receipts_year: 118, per_receipt: 22.72, saved_year: 96.30,
      persons: { Anna: 1590.10, Ben: 1091.30 }, branches: [{ name: 'Lidl Musterstraße', year: 2104.20, receipts: 93 }, { name: 'Lidl Beispielstadt', year: 577.20, receipts: 25 }] },
    { chain: 'Edeka', month: r2(total * 0.34), year: 1219.80, receipts_year: 61, per_receipt: 20.00, saved_year: 14.85,
      persons: { Anna: 640.50, Ben: 579.30 }, branches: [{ name: 'EDEKA Beispielmarkt', year: 1219.80, receipts: 61 }] },
  ],
  last_purchase: '2026-11-24T18:12:00', unassigned: 9.86,
  unassigned_items: [
    { provider: 'lidl_plus', key: 'demo-1', name: 'Knabbermix Spezial', chain: 'Lidl', euro: 4.38, count: 2 },
    { provider: 'edeka', key: 'DEMO SOSSE', name: 'DEMO SOSSE', chain: 'Edeka', euro: 3.29, count: 1 },
    { provider: 'lidl_plus', key: 'demo-2', name: 'Saisonartikel', chain: 'Lidl', euro: 2.19, count: 1 },
  ],
};
const categories = GROUPS.map(([code, name, color, icon, subs]) => ({ code, name, color, icon, subs: subs.map(([c, n]) => ({ code: c, name: n })) }));
const states = {
  'sensor.einkauf_month': { state: String(total), attributes: data, last_updated: '1' },
  'sensor.einkauf_year': { state: '3901.20', attributes: { previous_year_to_month: 3755.85 }, last_updated: '1' },
  'sensor.einkauf_coupons': { state: '14', attributes: {}, last_updated: '1' },
  'sensor.einkauf_status': { state: 'ok', attributes: {}, last_updated: '1' },
};

// ---------------------------------------------------------------- page
const THEMES = {
  light: '--primary-color:#03a9f4;--rgb-primary-color:3,169,244;--primary-text-color:#212121;--secondary-text-color:#727272;' +
    '--divider-color:rgba(0,0,0,.12);--card-background-color:#fff;--rgb-disabled-color:189,189,189;--page:#fafafa',
  dark: '--primary-color:#03a9f4;--rgb-primary-color:3,169,244;--primary-text-color:#e1e1e1;--secondary-text-color:#9b9b9b;' +
    '--divider-color:rgba(225,225,225,.12);--card-background-color:#1c1c1c;--rgb-disabled-color:111,111,111;--page:#111',
};
function page(theme, config) {
  return `<!doctype html><html style="${THEMES[theme]}"><head><meta charset="utf-8">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@mdi/font@7.4.47/css/materialdesignicons.min.css">
<style>body{margin:0;padding:12px;background:var(--page);color:var(--primary-text-color);font-family:Roboto,"Segoe UI",system-ui,sans-serif}
ha-card{display:block;background:var(--card-background-color);border-radius:12px;box-shadow:0 1px 3px rgba(0,0,0,.2)}
ha-icon{display:inline-flex;align-items:center;justify-content:center;width:var(--mdc-icon-size,24px);height:var(--mdc-icon-size,24px)}
ha-icon i{font-size:var(--mdc-icon-size,24px);line-height:1}</style></head><body><div id="wrap"></div><script>
customElements.define('ha-card', class extends HTMLElement {});
const MDI = 'https://cdn.jsdelivr.net/npm/@mdi/font@7.4.47/css/materialdesignicons.min.css';
customElements.define('ha-icon', class extends HTMLElement {
  static get observedAttributes() { return ['icon']; }
  attributeChangedCallback() {
    // the icon classes must live inside this shadow root; the font itself is loaded once by the document
    if (!this.shadowRoot) this.attachShadow({ mode: 'open' });
    this.shadowRoot.innerHTML = '<link rel="stylesheet" href="' + MDI + '"><style>:host{display:inline-flex;align-items:center;' +
      'justify-content:center;width:var(--mdc-icon-size,24px);height:var(--mdc-icon-size,24px)}i{font-size:var(--mdc-icon-size,24px);' +
      'line-height:1}</style><i class="mdi ' + (this.getAttribute('icon') || '').replace(':', '-') + '"></i>';
  }
});
${CARD}
const card = document.createElement('einkauf-card');
card.setConfig(${JSON.stringify(config)});
document.getElementById('wrap').appendChild(card);
card.hass = { language: 'de', locale: { language: 'de' }, config: { currency: 'EUR' }, entities: {}, states: ${JSON.stringify(states)},
  callWS: async () => ({ response: { ...${JSON.stringify(data)}, categories: ${JSON.stringify(categories)} } }), callService: async () => {} };
</script></body></html>`;
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch({ executablePath: CHROME });
  const shoot = async (name, theme, config, width, height, action) => {
    const p = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: 2 });
    await p.setContent(page(theme, config), { waitUntil: 'networkidle' });
    await p.waitForTimeout(400);
    await p.evaluate(() => document.fonts.ready);
    const root = (sel) => p.evaluateHandle((s) => document.querySelector('einkauf-card').shadowRoot.querySelector(s), sel);
    if (action) await action(root, p);
    await p.waitForTimeout(250);
    if (action) await p.screenshot({ path: path.join(OUT, name) });
    else await (await p.$('einkauf-card')).screenshot({ path: path.join(OUT, name) });
    await p.close();
    console.log('written', path.relative(ROOT, path.join(OUT, name)));
  };
  await shoot('card.png', 'light', {}, 440, 900);
  await shoot('card-dark.png', 'dark', {}, 440, 900);
  await shoot('card-wall.png', 'light', { kompakt: true, hinweise: false }, 520, 700);
  await shoot('dialog-group.png', 'light', {}, 420, 860, async (root) => { await (await root('[data-gruppe="og"]')).click(); });
  await shoot('dialog-stores.png', 'light', {}, 420, 860, async (root) => { await (await root('[data-dialog="stores"]')).click(); });
  await shoot('dialog-assign.png', 'light', {}, 420, 860, async (root, p) => {
    await (await root('button.offen')).click(); await p.waitForTimeout(150);
    await (await root('[data-artikel="0"]')).click(); await p.waitForTimeout(100);
    await (await root('[data-haupt="sk"]')).click();
  });
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
