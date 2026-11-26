# Einkauf – grocery receipts in Home Assistant

What does the household spend on which kind of groceries, and where? **Einkauf** ("shopping" in German) fetches
the digital receipts of your supermarket apps, sorts every article into one of 12 food groups, activates
Lidl Plus coupons automatically and brings its own dashboard card.

* **Retailers:** Lidl Plus (all Lidl Plus countries) and EDEKA (Germany). More can be added as providers.
* **Several people:** one account per person and retailer ("Lidl Plus · Anna", "Lidl Plus · Ben", "EDEKA · Anna").
  The card shows the household or one person.
* **Categories:** fruit & vegetables, bakery, dairy & eggs, meat & fish, pantry, frozen, ready meals, sweets &
  snacks, drinks, toiletries & household, non-food – most with sub-groups. General keyword rules assign common
  articles; everything else is assigned once, right in the card, and stays assigned for future receipts.
* **Coupons:** all valid Lidl Plus coupons of every account are activated every 6 hours (online-shop coupons and
  special store openings are skipped).
* **Card:** month, Ø of the last 12 months, year vs. previous year, groups with Ø marker, 12 month tiles, stores
  and branches, purchases, "not assigned yet" dialog – German or English, follows the HA theme.

> The retailer APIs are **unofficial** and may change at any time. This project is not affiliated with Lidl,
> Schwarz Gruppe, EDEKA or GK Software.

## Privacy

Everything stays in your Home Assistant:

* receipts, items and your category assignments: `<config>/.storage/einkauf/` (SQLite + the retailers' raw answers),
* login data: in Home Assistant's config entries (like every other integration),
* no cloud service of this project, no telemetry. Diagnostics downloads contain no credentials, names or receipts.

Home Assistant backups include `.storage` – keep them encrypted.

## Installation

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=herdtm&repository=ha-einkauf&category=integration)

1. Click the button above (or HACS → ⋮ → *Custom repositories* → `https://github.com/herdtm/ha-einkauf`,
   type *Integration*), install **Einkauf** and restart Home Assistant.
2. Add the integration – it creates the household:

   [![Open your Home Assistant instance and start setting up Einkauf.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=einkauf)

3. On the Einkauf entry: **Add account** → retailer → name of the person → (country) → log in.

The card is served by the integration – no Lovelace resource needed. Add it with the card picker ("Einkauf")
or in YAML:

```yaml
type: custom:einkauf-card
# all optional – the card finds the integration's sensors itself
gruppen: 5        # group rows on the card
kompakt: false    # true for wall tablets: 4 groups, 6 months, no hints
hinweise: true    # show "login expired" hints
```

## Logging in

The retailers' apps log in through a web page and end with an address the browser cannot open itself
(`com.lidlplus.app://callback?code=…`, `edeka://main/auth/redirect?code=…`). Home Assistant needs that address
(or just the code) once:

1. In the setup step, open the login link – **on a computer**, not on a phone that has the retailer's app
   (the app would grab the code).
2. Log in (Lidl: phone/e-mail, password, SMS code; EDEKA: e-mail link – open it in the same browser).
3. Copy the final address and paste it into Home Assistant. Home Assistant exchanges it and checks it right away.

**Where is that address?** In Chrome/Edge open the developer tools (F12) *before* logging in → *Network* →
tick *Preserve log*; after the login type `code=` in the filter and copy the URL of the failed request.
Firefox shows it on its error page.

**Easier – the login helper** (Node.js 22+, Chrome/Chromium/Edge, Windows/macOS/Linux, no packages):

```sh
node tools/login_helper/login_helper.js "<login link copied from the Home Assistant step>"
```

It opens a normal browser window with an empty, temporary profile, only *listens* to the network traffic,
prints the address and copies it to the clipboard. It does not remote-control the page (retailers block that) and
sends nothing anywhere.

A code works once and only for a few minutes. When a login stops working, Home Assistant raises a repair issue
("please log in again") – fix it from there, or use *Reconfigure* on the account. Receipts are kept.

**Lidl Plus renews its login on every use.** Use an account only in one place (not in this integration and another
Lidl Plus integration at the same time), otherwise they log each other out.

**EDEKA:** the integration logs in like the app and stores the app's credentials. Do not set up payment in the
EDEKA app for the account you connect.

## Entities

| Entity | Meaning |
|---|---|
| `sensor.einkauf_month` (`…_monat`) | spending in the running month, without deposit; attributes feed the card |
| `sensor.einkauf_year` (`…_jahr`) | spending this year; attribute `previous_year_to_month` |
| `sensor.einkauf_coupons` | active coupons of all accounts |
| `sensor.einkauf_status` | ok / waiting / error / login required (diagnostic) |
| `sensor.einkauf_<person>_<retailer>_status / _last_purchase / _coupons` | per account |

Entity ids depend on your HA language.

## Services

| Service | |
|---|---|
| `einkauf.aktualisieren` | fetch all accounts now |
| `einkauf.details` | returns everything for `monat: "2026-08"` and/or `person: "Anna"` (used by the card) |
| `einkauf.zuordnen` | assign an article: `provider`, `key`, `code` (e.g. `me.kaes`, or only the group `me`) |

## Categories

Category of an article: your household's assignment → general keyword rule → "not assigned yet".
The rules (`categories/rules.py`) are deliberately cautious ("rather coarse than wrong"): receipt names often read
"brand + flavour", so a flavour word (orange, paprika, salami on a pizza) never decides the group.

You can import assignments from a tab-separated file: place it at `<config>/einkauf_daten/zuordnung.tsv`
(format: `retailer<TAB>key<TAB>code<TAB>name`, see `categories/assignments.example.tsv`) and reload the integration.
It is imported whenever the file changes; assignments made in the card are kept.

## Adding a retailer

Create `providers/<name>/` with a `Provider` subclass (`providers/base.py`): login (`start_login`,
`finish_login`, `verify`), `fetch_new` (raw answers), `parse` (pure function → `Receipt`) and optionally
`activate_coupons`. Register it in `providers/__init__.py`, add translations for its login step, and add parser tests
with **synthetic** receipts.

## Development

```sh
uv venv --python 3.13 .venv && uv pip install --python .venv/bin/python -r requirements_test.txt
.venv/bin/pytest -q && node tests/card/render.test.js
sh scripts/install_hooks.sh    # privacy hooks: refuse commits/pushes with personal data
```

`scripts/check_private.py` runs as pre-commit, commit-msg and pre-push hook and in CI. Put your own names, places
and IDs into `.private-patterns` (git-ignored). Never commit real receipts, databases or screenshots with real data.

## Credits

* Lidl Plus login, token handling and coupon calls follow
  [klassm/homeassistant-lidl-plus](https://github.com/klassm/homeassistant-lidl-plus) (MIT).
* The EDEKA protocol was written from the description in
  [ByteSizedMarius/edekompile](https://github.com/ByteSizedMarius/edekompile) – no code was copied.

## Deutsch – kurz

**Einkauf** holt die digitalen Kassenbons aus Lidl Plus und der EDEKA-App, ordnet jeden Artikel einer von
12 Warengruppen zu, aktiviert Lidl-Plus-Coupons und bringt eine eigene Dashboard-Karte mit (Monat, Ø, Jahr,
Gruppen, Läden, Personen). Mehrere Personen mit je eigenem Konto sind möglich. Alle Daten bleiben in Home
Assistant (`.storage/einkauf/`). Einrichtung: oben auf die Knöpfe „Open your Home Assistant instance“ tippen
(Repository öffnen → installieren → Neustart, dann Integration hinzufügen) → *Konto hinzufügen*. Beim Login am Ende die Adresse mit `code=` kopieren und
einfügen – am einfachsten mit dem Login-Helfer (siehe oben). Die Schnittstellen der Händler sind inoffiziell.

## License

MIT – see [LICENSE](LICENSE).
