# Public Data Sources & APIs (Challenge 1)

All sources below are public (no login/paywall scraping). Endpoints marked **[Live-verified]** were tested on 2026-11-29.

## 1. Quantitative Market & Grid Data

### Elia Open Data Portal (`opendata.elia.be`) — **[Live-verified, no API key]**
Opendatasoft Explore API **v2.1** (REST JSON, CSV, Parquet — **110 public datasets**).

Sample endpoint (latest quarter-hour imbalance prices):
```text
GET https://opendata.elia.be/api/explore/v2.1/catalog/datasets/ods162/records?limit=5&order_by=datetime%20desc
```
`ods162` schema: `datetime`, `resolutioncode`, `qualitystatus`, `ace`, `systemimbalance`, `alpha`, `alpha_prime`, `marginalincrementalprice`, `marginaldecrementalprice`, `imbalanceprice`.

Key verified 2026 dataset IDs:
- **Imbalance & Balancing Prices**: `ods162` (QH imbalance prices NRT), `ods134` (QH historical since 05/2024), `ods133` (1-min historical), `ods155` / `ods153` (available balancing energy prices NRT / historical).
- **Imbalance & Balancing Volumes / Bids**: `ods169` (current system imbalance NRT), `ods136` / `ods147` (system imbalance forecast current / next QH), `ods154` / `ods167` (available balancing volumes / components NRT), `ods207` / `ods206` (individual aFRR / mFRR capacity bids as of 05/2026).
- **Congestion & Grid Unavailability**: `ods183` (Congestion Risk Indicator per zone), `ods074` (congestion management costs), `ods203` / `ods030` (380/220 kV grid component unavailability / forced unavailability).
- **Load & Renewables**: `ods002` (Belgian load NRT), `ods209` (solar production & forecast as of 10/2026), `ods031` (wind production & forecast).
- **Public Consultation Data**: `ods211` / `ods212` (simulated imbalance prices for the 18/05/2026 T&C BRP public consultation).

### European Market Data
- **ENTSO-E Transparency Platform** (`transparency.entsoe.eu`, free API key): EU day-ahead prices, cross-border physical flows, generation by type, load, unavailability notices (UMM/REMIT).
- **regelleistung.net**: Public balancing capacity auction results (Germany / 50Hertz / European cooperation).

## 2. Regulatory, Consultations & Market-Party Sources
- **Elia Public Consultations** (`elia.be/en/public-consultation`): Consultation papers, stakeholder feedback, and Elia consultation reports.
- **CREG** (`creg.be`, FR/NL/EN): Decisions, studies, tariff approvals, public consultations & market party responses.
- **ACER** (`acer.europa.eu`): EU energy market monitoring reports, decisions, consultations, REMIT guidance.
- **ENTSO-E** (`entsoe.eu`): Consultations, network codes, market reports, position papers.
- **European Commission / EUR-Lex**: Energy directives, regulations, legislative pipeline status.
- **Other European TSOs**: 50Hertz, TenneT, RTE, Amprion press releases and market updates.
- **Market Parties & News (EN/NL/FR/DE)**: Corporate press releases, annual reports, public position papers (e.g. Belgian/EU utilities, BSPs, BESS developers, aggregators), public energy news & GDELT 2.0 DOC API (`api.gdeltproject.org/api/v2/doc/doc` — **[Live-verified, no key]**).

## 3. Warnings and weather (for the outlook views; terms read by a person or in a browser before any call)

### Meteoalarm, EUMETNET (`feeds.meteoalarm.org`) — terms read 9 Dec 2026, in use (spec D13)
- **What**: Atom feed per country of the national services' weather warnings (Belgium: RMI; the Netherlands: KNMI; France: Météo-France; Germany: DWD; Luxembourg: MeteoLux). Per warning and area: level (green to red), type (wind, snow-ice, rain, fog...), time of issue, onset, expiry, a link to the area on meteoalarm.org and to the CAP message.
- **Terms** (meteoalarm.org, "Terms and Conditions", last updated 15/03/2024): use and redistribution under terms equivalent to **CC BY 4.0**, commercial use included, with additional requirements: the information is shown unchanged; the source shown is the national service (one country) or "EUMETNET – MeteoAlarm" (several countries); the time of issue is shown; a link to www.meteoalarm.org; their disclaimer about time delays is published; operational redistribution in real time, on average under 5 minutes and never over 10 minutes behind their site.
- **What this means for us**: collected every 5 minutes; a warning is shown as current only from a reading less than 10 minutes old, otherwise the answer says "not up to date since"; the title is the feed's own, never reworded.
- **Limits**: no key, no stated rate limit, no ETag (each call returns the whole feed: Germany 3.9 MB, Belgium 50 KB on 9 Dec). WebSub push is offered; not used. `robots.txt` bans nothing.
- **Languages**: feed titles in English; the national-language texts are in each CAP message, which we do not fetch.
- **History**: none. The feed lists active warnings only and drops cancelled ones, so there is no "what it did to prices" until our own record is long enough: collected since 9 Dec 2026.
- **People**: none named.

### Weather as a forecast input: three sources looked at on 9 Dec 2026, none used
Read by an automated page fetch, not by a person. None has an entry in `onrecord/sources.yaml`, so none is collected, and the backtests of spec P6 ran without weather.
- **Open-Meteo** (`open-meteo.com`): the free API is for non-commercial use only, under 10,000 calls a day, data under CC BY 4.0. Its pricing page and its terms did not agree on whether the historical API is free, and the licence page came back empty. Not used: the terms do not clearly cover us, and a paid plan is excluded.
- **RMI open data** (`opendata.meteo.be`): the page returned no content and the disclaimer address answered 404, so no licence was found. Not used.
- **GDACS** (`gdacs.org`): the feed states "European Union (CC BY 4.0)" with credit to GDACS, and its channel element says "public domain". Its own disclaimer: the alerts are automatic, not reviewed, and should not be used for decisions without other sources. Not built (first in the cut order).
