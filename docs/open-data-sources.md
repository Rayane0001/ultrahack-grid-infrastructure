# Catalogue des Sources Open Data & APIs (Vérifiées)

Référence technique prête à l'emploi pour le brainstorm et le prototypage. Les endpoints marqués **[Testé live]** ont été vérifiés le 29 novembre 2026 sans authentification.

---

## 1. Challenge 1 — Marché électrique, équilibrage & régulation

### Elia Open Data Portal (`opendata.elia.be`) — **[Testé live, sans clé API]**
Plateforme Opendatasoft Explore API **v2.1** (REST JSON, exports CSV/JSON/Parquet, **110 datasets publics**).

**Exemple vérifié (derniers prix de déséquilibre quart-horaires) :**
```bash
curl -s "https://opendata.elia.be/api/explore/v2.1/catalog/datasets/ods162/records?limit=5&order_by=datetime%20desc"
```
Champs retournés par `ods162` : `datetime`, `resolutioncode`, `qualitystatus`, `ace`, `systemimbalance`, `alpha`, `alpha_prime`, `marginalincrementalprice`, `marginaldecrementalprice`, `imbalanceprice`.

**Datasets clés 2026 vérifiés dans le catalogue :**

| Dataset ID | Titre | Usage C1 / C3 |
|---|---|---|
| `ods162` | Imbalance prices per quarter-hour (Near real-time) | Détection pics de prix / prix négatifs en live |
| `ods134` | Imbalance prices per quarter-hour (Historical as of 22/05/2024) | Comparaison historique (« est-ce déjà arrivé ? ») |
| `ods169` | Current system imbalance (Near real-time) | Déséquilibre instantané du système belge |
| `ods136` / `ods147` | System imbalance forecast current / next quarter-hour | Anticipation tension réseau |
| `ods155` / `ods153` | Available balancing energy prices per quarter-hour (NRT / Hist.) | Évolution des offres d'équilibrage (BSPs) |
| `ods154` / `ods167` | Available balancing energy volumes / components per QH (NRT) | Liquidité & activation des réserves |
| `ods207` / `ods206` | Individual aFRR / mFRR capacity bids (as of 20/05/2026) | Analyse des offres de capacité BSP récentes |
| `ods183` | Congestion Risk Indicator (CRI) per electrical zone | Zones à risque de congestion |
| `ods074` | Congestion management costs | Coûts de redispatching / congestion |
| `ods203` / `ods030` | Unavailability / Forced unavailability of grid components (380/220kV) | Corréler un pic de prix avec une panne de ligne/poste |
| `ods002` | Measured & forecasted total load on Belgian grid (NRT) | Charge réseau Belgique |
| `ods209` / `ods031` | Photovoltaic (as of 26/10/2026) & Wind production/forecast | Corréler prix négatifs avec surplus renouvelable |
| `ods211` / `ods212` | [Simulated] Imbalance prices — public consultation 18/05/2026 T&C BRP | Lien direct avec une vraie consultation publique Elia ! |

### Autres sources C1 (UE, régulateurs, acteurs)
- **ENTSO-E Transparency Platform** (`https://transparency.entsoe.eu/` — API REST/XML, clé gratuite) : prix day-ahead UE, charge, production, flux transfrontaliers, indisponibilités.
- **regelleistung.net** (`https://www.regelleistung.net/`) : résultats publics d'enchères de capacité d'équilibrage (DE/UE, 50Hertz).
- **Régulateurs & Institutions** (pages publications, consultations publiques & décisions) :
  - **CREG** (Belgique) : `https://www.creg.be/` (FR/NL/EN — contient les réponses publiques des acteurs aux consultations !)
  - **Elia Consultations** : `https://www.elia.be/en/public-consultation`
  - **ACER** (UE) : `https://www.acer.europa.eu/`
  - **ENTSO-E** : `https://www.entsoe.eu/`
  - **EUR-Lex / Commission européenne (DG ENER)** : législation & directives énergie.
- **Presse & communiqués** : communiqués des acteurs belges/UE (Engie, Eneco, Luminus, Fluvius, Tesla/BESS operators, agrégateurs BSP, Montel/energate publics, etc. — sans jamais contourner de paywall).

---

## 2. Challenge 2 — OSINT, Sécurité, Capteurs Physiques & Manifs

### Manifestations & Mobilité (Use Case 4 — Bruxelles & Berlin)
- **Polizei Berlin — Versammlungsdatenbank** — **[Testé live, sans clé API, 1 214 événements en JSON !]**
  ```bash
  curl -s "https://www.berlin.de/polizei/service/versammlungsbehoerde/versammlungen-aufzuege/index.php/index/all.json?q="
  ```
  Champs exacts retournés : `id`, `datum`, `von`, `bis`, `thema`, `plz`, `strasse_nr`, `aufzugsstrecke`.
  → Calcul direct de distance au bureau 50Hertz **Heidestraße 2, 10557 Berlin** (`52.5270, 13.3688`).
- **Bruxelles** (bureau Elia **Boulevard de l'Empereur 20, 1000 Bruxelles** — `50.8445, 4.3550`) :
  - Police de Bruxelles-Capitale Ixelles (ZP 5339) : communiqués & comptes publics
  - Ville de Bruxelles (fermetures de voiries / événements)
  - **STIB/MIVB** & **SNCB/NMBS** : pages perturbations/grèves
  - Syndicats (FGTB/ABVV, CSC/ACV) & médias locaux (BX1, BRUZZ, RTBF, VRT NWS, Belga).

### OSINT News & Capteurs Physiques Ouverts (Cross-vérification !)
- **GDELT 2.0 DOC API** — **[Testé live, sans clé API]** : veille presse mondiale temps réel multilingue (EN/FR/NL/DE). *(Entourer `OR` de parenthèses et respecter un léger rate-limit.)*
  ```bash
  curl -s "https://api.gdeltproject.org/api/v2/doc/doc?query=%28Elia+OR+50Hertz%29&mode=ArtList&maxrecords=5&format=json"
  ```
- **NASA FIRMS** (`https://firms.modaps.eosdis.nasa.gov/api/`) : anomalies thermiques & incendies actifs satellites MODIS/VIIRS (clé gratuite instantanée) → cross-check d'une rumeur d'incendie sur un poste électrique.
- **GPSJAM** (`https://gpsjam.org/`) : carte quotidienne des interférences GNSS/GPS (index H3, données ouvertes ADS-B) → cross-check brouillage hybride mer du Nord / Baltique / Allemagne de l'Est.
- **IODA API v2** (`https://api.ioda.inetintel.cc.gatech.edu/v2/`) & **Cloudflare Radar** : pannes internet / coupures télécom BGP & active probing.
- **Submarine Cable Map** (`https://www.submarinecablemap.com/`, données JSON GitHub TeleGeography) & **NGA Maritime Navigational Warnings** : infrastructures sous-marines.
- **Agences officielles** (RSS / pages presse) :
  - Belgique : **NCCN** (Centre de crise national), **CCB** (Centre pour la Cybersécurité Belgique), VSSE/OCAM.
  - Allemagne : **BfV** (*Energiesektor im Visier*), **BBK**, **BKA**, BSI.
  - France / Pays-Bas / UE / US : **CERT-FR**, **NCTV**, **CISA ICS Advisories**, **EUvsDisinfo**, **Hybrid CoE**, **VRT/EBU Spotlight** hybrid dataset.
- **Projets Elia** : pages officielles & presse locale **Ventilus** (Flandre-Occidentale) et **Boucle du Hainaut** (Wallonie).

### Cartographie Réseau Haute Tension (C2 & C3)
- **OpenStreetMap / Overpass API** (`https://overpass-api.de/api/interpreter`) & **OpenInfraMap** (`https://openinframap.org/`) :
  - Postes électriques (`power=substation`) et lignes HT (`power=line`, `voltage~"380000|220000|150000"`) en Belgique et en Allemagne (zone 50Hertz).
  - Utilisable directement en GeoJSON dans Leaflet / MapLibre GL pour afficher les vrais actifs Elia !

---

## 3. Challenge 3 — Blueprint du Dataset Synthétique

> **Règle stricte C3** : **100% synthétique** (aucune donnée réelle de crise ni donnée personnelle réelle), mais **ancré dans la vraie géographie du réseau Elia** (via OpenInfraMap/OSM).

Pour scorer au maximum sur les métriques C3, le dataset synthétique devrait contenir :
1. **Scénario réaliste** (ex. tempête hivernale majeure traversant la Belgique + incendie sur un poste 380 kV critique, impactant Flandre, Bruxelles et Wallonie sur ~4 heures de crise).
2. **Topologie réseau réelle + clients fictifs** : 6–10 vrais postes/lignes belges (ex. Mercator, Gramme, Courcelles, Stevin, Bruegel, Gouy...) avec leurs vraies coordonnées OSM, reliés à des clients industriels/DSO fictifs (*Fictional Chemical Plant Alpha*, *Fictional DSO North*).
3. **Multi-canaux & formats hétérogènes** (60–100 événements horodatés) :
   - Messages **Teams** (Main Crisis Room, Infra Room, Comms Room)
   - Messages **WhatsApp** (équipes maintenance terrain, courts, informels, fautes de frappe)
   - **Transcriptions d'appels téléphoniques** (centres régionaux ↔ salle de crise)
   - **Lignes Excel / CSV** (tableau d'actions et suivi des clients impactés)
   - **Brouillons d'emails / communiqués presse** (Comms Room)
   - **Multilingue naturel** : mélange **FR / NL / EN** (comme chez Elia en Belgique !)
4. **Answer Key (vérité terrain) — indispensable pour le jury** :
   - Lister explicitement les **10–15 anomalies plantées** :
     - Contradictions directes (ex. Infra dit « rétabli » à 14h05, Comms écrit « toujours hors service » à 14h20)
     - Infos périmées répétées par une équipe non informée (*Chinese whispers*)
     - Doublons reformulés en 2 langues (NL + FR pour le même incident)
     - Faits non confirmés (rumeur terrain vs confirmation centre régional)
     - Actions échues (*overdue*) ou sans propriétaire
   - Permet d'afficher en live un **scoreboard objectif** : *Rappel conflits (ex. 12/12), Faux positifs (0), Équipes désynchronisées rattrapées*.
