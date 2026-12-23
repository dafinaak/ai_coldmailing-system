# Raporti i fazës 3: indeksi i firmave për tërë Gjermaninë (23.12.2026)

> Plani: `docs/lead-engine-faza3-plan-2026-12-18.md`, pjesa "Hapi 6 te
> Mac-u". Vrapimet u bënë më 23.12.2026 te baza lokale e Lead Engine-it
> (Docker në këtë Mac), sipas urdhrit të Dafinës të po asaj dite. Po atë
> ditë puna e vërtetë e Lead Engine-it kaloi në Windows. Çka mbeti për
> atje është shkruar te leximi i dytë dhe te "Çka mbetet hapur".
>
> Këtu rrinë vetëm numrat e përgjithshëm. Emrat, adresat dhe domain-et e
> firmave rrinë vetëm te baza lokale, te raportet e
> `laeufe/lead-engine/phase3/` dhe te kopjet ruajtëse te
> `laeufe/lead-engine/backups/` (jashtë git-it, vetëm për pronarin).
> Shenjat: **[provuar]**, **[supozim]**, **[rekomandim]**.

## Shkurt

- Të tre burimet falas janë te baza, për tërë Gjermaninë: Overture
  (144.659 vende), OSM (6.852 objekte) dhe Common Crawl për shtatorin,
  tetorin dhe nëntorin (2.740.984 faqe interneti `.de`).
- S'u pagua asgjë dhe s'u dërgua asgjë. Common Crawl u lexua nga skedarët
  që i kishim në disk. Overture dhe OSM u shkarkuan falas.
- Asgjë tjetër s'ndryshoi. Para dhe pas çdo vrapimi, 30 tabelat e tjera
  dolën njësoj (45.304 firma, 104.351 burime të vjetra).
- Leximi i dytë i Overture-s s'shtoi dhe s'ndryshoi asnjë rresht, siç e
  pret plani.
- Leximet e dyta të OSM-së dhe të tre muajve të Common Crawl-it, si dhe
  raporti i boshllëqeve, mbetën për Windows-in. Më 23.12 puna e vërtetë e
  Lead Engine-it kaloi atje.
- Te zona 30, Impressum-i del rreth 1 pikë në muaj më poshtë se te faza
  0, sepse sot numërohet vetëm adresa e vetë firmës, jo nën-adresat e
  saj. Dafina vendosi që ky rregull të mbetet.
- Testet e Lead Engine-it kishin bërë 22 kopje ruajtëse të bazës së
  vërtetë. Tash i ndalon një rojë e re.

## Përgatitja [provuar]

| hapi | rezultati |
|---|---|
| `git pull` | "Already up to date": dega `feature/overture-maps`, te `cfe4616` |
| paketat | 98 të reja, asnjë e ndërruar. `pip check` pa gabime, 157 paketa gjithsej |
| Playwright | Chrome Headless Shell 161.0.8219.4 |
| baza | `werkzeuge/lead-engine-stack.sh up db`: imazhi u rindërtua, baza punon |
| kopja para migrimit | `lead_engine-20261223-103328.dump`, 27 MB: 14 tabela, 252.393 rreshta. U rikthye në një bazë prove dhe doli e njëjtë |
| migrimi | 6 hapa, nga `b26cd3e9939f` te `e6a9c3d17b52`. 35 tabela, asnjë rresht i ndryshuar |
| suita e plotë | 3.565 kaluan, 457 u kapërcyen, 0 dështuan (12,5 minuta) |

## Çka hyri [provuar]

| burimi | vrapimi | çka u lexua | kandidatë | të rinj | të ndryshuar | të lidhur me një firmë | koha |
|---|---|---|---|---|---|---|---|
| Overture | 3 | versioni 2026-12-16.0 | 144.659 | 144.659 | 0 | 18.226 | 29 min |
| OSM | 4 | `germany-20261223.osm.pbf` (4,9 GB, gjendja e 22.12) | 6.852 | 6.852 | 0 | 2.556 | 43 s |
| Common Crawl | 5 | shtatori (CC-MAIN-2026-39) | 2.197.731 | 2.197.720 | 11 | 16.529 | 10 min |
| Common Crawl | 6 | tetori (CC-MAIN-2026-43) | 2.226.834 | 338.095 | 1.888.739 | 16.528 | 20 min |
| Common Crawl | 7 | nëntori (CC-MAIN-2026-47) | 2.198.109 | 205.169 | 1.992.940 | 16.445 | 30 min |

Si lexohet:

- Koha përfshin edhe kopjen ruajtëse, që bëhet para çdo vrapimi dhe
  rikthehet një herë si provë. Nëntori zgjati më shumë, sepse njëkohësisht
  vraponte suita e plotë e testeve.
- "I lidhur me një firmë" do të thotë që domain-i është i njëjtë me atë të
  një firme që e kemi. Faza 3 s'krijon firma të reja.
- Te Common Crawl, kandidati është një faqe interneti `.de` me të paktën një
  faqe që u hap normalisht (përgjigje 200). Faqja që del në disa muaj është
  një rresht. Muaji tjetër e "ndryshon", sepse ia shton numrat e vet. Edhe
  11 rreshtat e ndryshuar të shtatorit janë kështu: faqe interneti që
  ndodhen në dy skedarë fqinjë të arkivit.
- Common Crawl, faqe interneti me faqe Impressum: shtatori 475.315, tetori
  477.404, nëntori 511.755.
- Overture: 84.243 vende për IT dhe 60.416 për Prozess e UB. 109.276 kanë
  faqe interneti, 144.263 kod postar. Mbetën jashtë 54.078 vende jashtë
  Gjermanisë, 9.461 të mbyllura përgjithmonë, 6 të mbyllura përkohësisht
  dhe 2.735 me kategori të përjashtuar.
- OSM: 5.148 objekte për IT dhe 1.704 për Prozess e UB. 5.271 kanë faqe
  interneti, 4.634 kod postar. Mbetën jashtë 81 pa emër dhe 9 të mbyllura.
  Shkarkimi i skedarit zgjati 14 minuta.
- Common Crawl, platformat që mbetën jashtë (Facebook e të ngjashme): 37,
  34 dhe 27.

## Zona 30 kundrejt të dhënave të vjetra [provuar]

### Overture: sot kundrejt leximit të 10.12

Plani priste të njëjtat vende me të njëjtin version. Leximi i 10.12 përdori
versionin 2026-11-18.0, kurse sot u lexua 2026-12-16.0, më i riu. Dallimet:

| profili | 10.12 | sot | te të dyja | vetëm 10.12 | vetëm sot |
|---|---|---|---|---|---|
| IT | 719 | 891 | 709 | 10 | 182 |
| Prozess dhe UB | 478 | 645 | 476 | 2 | 169 |

- Rregullat janë të njëjtat: kategoria kryesore dhe të njëjtat katër
  kategori IT.
- Nga 182 vendet e reja IT, 151 s'ishin fare te Overture në nëntor (144
  prej tyre vijnë nga Foursquare). 25 ishin edhe në nëntor me kategori IT,
  dhe 6 e ndërruan kategorinë. Ata 25 me shumë gjasa janë dyfishet që
  leximi i 10.12 i hoqi (27 të tilla) [supozim].
- Te Prozess dhe UB: 159 krejt të reja, 8 janë dyfishet e 10.12, 2 e
  ndërruan kategorinë.
- 10 vendet IT dhe 2 vendet UB që mungojnë sot s'janë më në versionin e ri.
- 180 nga 182 vendet e reja IT ndodhen brenda katrorit të kërkimit të
  10.12. Pra dallimin s'e bën katrori, e bëjnë të dhënat e reja.

### OSM: sot kundrejt Overpass-it të 21.10

| profili | Overpass 21.10 (objekte / domain-e) | sot | domain-et e vjetra të gjetura | domain-e të reja |
|---|---|---|---|---|
| IT | 48 / 40 | 51 / 42 | 40 nga 40 | 2 |
| Prozess dhe UB | 11 / 9 | 11 / 10 | 9 nga 9 | 1 |

### Common Crawl: faqja Impressum kundrejt fazës 0

U matën 1.173 firmat `.de` të zonës 30, të njëjtat që i mati faza 0
(`laeufe/lead-engine/phase0/coverage-crawls-20261215-1320.csv`).

| | faza 0 | sot | vetëm te faza 0 | vetëm sot |
|---|---|---|---|---|
| shtatori | 235 (20,0 %) | 221 (18,8 %) | 14 | 0 |
| tetori | 230 (19,6 %) | 217 (18,5 %) | 13 | 0 |
| nëntori | 275 (23,4 %) | 264 (22,5 %) | 11 | 0 |
| të tre muajt bashkë | 516 (44,0 %) | 507 (43,2 %) | 9 | 0 |
| në arkiv (një faqe me përgjigje 200) | 791 (67,4 %) | 774 (66,0 %) | 17 | 0 |

- Plani priste të njëjtat numra si faza 0 (23,4 % në nëntor dhe 44,0 % në
  tre muaj). Dallimi vjen nga një rregull. Faza 0 i numëronte edhe
  nën-adresat e firmës (p.sh. `shop.firma.de`), kurse leximi i sotëm
  numëron vetëm adresën e vetë firmës (`firma.de`, me ose pa `www`).
- E provova te skedarët e arkivit. Te çdo firmë që mungon (14, 13, 11, 9
  dhe 17), faqja ndodhet vetëm te një nën-adresë. S'ka asnjë firmë që e
  gjen vetëm leximi i sotëm.
- Nën-adresat s'humbin. 172 nën-adresa me Impressum janë te baza si
  rreshta më vete, secila me faqen e muajit të vet.
- Një nën-adresë mund të jetë faqja e një firme tjetër. 5 prej tyre janë
  te baza si firma më vete. Dy firma kanë 90 dhe 41 nën-adresa me
  Impressum, me shumë gjasa faqe klientësh ose degësh [supozim].

**Vendimi i Dafinës (23.12.2026, "po"): rregulli mbetet.** Impressum-i
numërohet vetëm te adresa e vetë firmës. Pse: po ta merrnim Impressum-in e
një nën-adrese si të firmës, faza 4 mund ta nxirrte drejtuesin e një firme
tjetër, dhe oferta do t'i shkonte personit të gabuar. Rrugët e tjera ishin
që vetëm raporti të numëronte si faza 0, ose që faza 4 ta merrte edhe
Impressum-in e nën-adresës kur firma ka vetëm një të tillë. Të dyja kërkonin
ndryshim kodi dhe e linin rrezikun e personit të gabuar.

## Leximi i dytë (`--again`) [provuar]

| burimi | vrapimi | të lexuar | të rinj | të ndryshuar | të pandryshuar | 30 tabelat e tjera | koha |
|---|---|---|---|---|---|---|---|
| Overture 2026-12-16.0 | 8 | 144.659 | 0 | 0 | 144.659 | njësoj | 36 min |

Pjesa tjetër s'u bë te Mac-u, sepse më 23.12 Dafina e kaloi punën e
vërtetë në Windows. Mbetet atje, me komandat e hapit 6:

- **OSM:** `osm --again --file
  laeufe/lead-engine/osm/germany-20261223.osm.pbf`. Skedari (4,6 GB) s'është
  në zip-in e `laeufe/`. Pa të, Windows-i shkarkon një skedar të ri, që
  lexohet një herë dhe pastaj me `--again`.
- **Common Crawl:** tre muajt me `--again`. Duhen skedarët e indeksit,
  `laeufe/lead-engine/cc-index/` (25 GB), që shkojnë vetëm me USB.

## Raporti i boshllëqeve: zona 30

S'u bë te Mac-u. Mbetet për Windows-in, pas leximeve të dyta: komanda
`gap-report --zone 30` e `werkzeuge/lead-engine-discover.py`, edhe për zonat
e tjera që i do Dafina. Raporti vetëm lexon. Krahasimi i Impressum-it të
zonës 30 me fazën 0 është më sipër.

## Testet dhe roja e re [provuar]

- Gjatë suitës së parë të plotë (11:35–11:48) kaluan të gjitha testet. Por
  10 teste të `tests/test_lead_engine_impressum_ai.py` bënë 22 kopje
  ruajtëse të bazës së vërtetë (598 MB) te dosja e vërtetë e kopjeve.
  Atyre testeve u mungonte kopja e shpikur që e kanë testet e tjera.
- Me fjalën e Dafinës, 22 kopjet bashkë me skedarët e tyre `.json` u
  zhvendosën te `laeufe/lead-engine/backups/nga-testet-2026-12-23/`. S'u
  fshi asgjë.
- Roja e re (`tests/lead_engine_guard.py`) ka dy shtresa, si roja e
  Postgres-it të vjetër:
  - një test që s'ka bazë prove s'arrin te asnjë bazë, dhe as programi që
    e nis ai;
  - kopja ruajtëse brenda një testi lejohet vetëm për një bazë prove dhe
    vetëm në një dosje prove. Përndryshe testi bie dhe e thotë arsyen.
- 10 testet morën kopjen e shpikur. 6 teste të reja e provojnë rojën.
- Suita e dytë e plotë (13:13–13:37, gjatë leximit të nëntorit): 3.571
  kaluan, 457 u kapërcyen, 1 gabim. Dosja e kopjeve kishte 19 skedarë para
  dhe pas.
- Gabimi s'erdhi nga kodi. Pas testeve të një skedari, baza e provës
  duhej të fshihej, po lidhja me serverin zgjati mbi 3 sekonda, sepse
  serveri ishte i zënë me nëntorin. Vetë testi kaloi. Baza e provës që
  mbeti (18 MB, me të dhëna të shpikura) u fshi me dorë. Kur serveri ishte
  i lirë, ai skedar testesh kaloi i tëri (24 nga 24).

## Koha dhe disku [provuar]

- Koha e çdo vrapimi është te tabelat më sipër. Shkarkimi i skedarit të
  OSM-së zgjati 14 minuta.
- Baza e Lead Engine-it ka në fund 9.260 MB. Prej tyre 9.194 MB janë
  `source_record`, bashkë me indekset. Para fazës 3 baza kishte 252.393
  rreshta, në fund 3.145.135.
- Kopjet ruajtëse të 23.12, te `laeufe/lead-engine/backups/` (ora në emër
  është UTC, një orë para orës së Mac-ut):

  | kopja | para | madhësia |
  |---|---|---|
  | `lead_engine-20261223-103328` | migrimit | 27 MB |
  | `lead_engine-20261223-104814` | Overture-s | 27 MB |
  | `lead_engine-20261223-113634` | OSM-së | 46 MB |
  | `lead_engine-20261223-113739` | shtatorit | 47 MB |
  | `lead_engine-20261223-114944` | tetorit | 316 MB |
  | `lead_engine-20261223-121027` | nëntorit | 458 MB |
  | `lead_engine-20261223-124111` | leximit të dytë të Overture-s | 582 MB |
  | `lead_engine-20261223-131717` | paketës për Windows-in | 587 MB |

  Dosja e kopjeve ka gjithsej 2,7 GB, bashkë me 597 MB të kopjeve që i
  bënë testet.
- Skedarët e mëdhenj: `laeufe/lead-engine/cc-index/` 25 GB (indeksi i
  arkivit për tre muajt, nga faza 0) dhe `laeufe/lead-engine/osm/` 4,6 GB.
- Te Mac-u mbetën 120 GB të lira.

## Çka mbetet hapur

- Në Windows: leximet e dyta të OSM-së dhe të Common Crawl-it, pastaj
  raporti i boshllëqeve për zonën 30 dhe për zonat që i do Dafina.
- `laeufe/lead-engine/cc-index/` (25 GB) shkon me USB, kur të ketë një.
  Pa të, leximet e dyta të Common Crawl-it s'bëhen dot në Windows.
- 22 kopjet që i bënë testet (598 MB) rrinë te
  `nga-testet-2026-12-23/` derisa Dafina të vendosë çka bëhet me to.
- Çdo vrapim bën një kopje ruajtëse të bazës, dhe tash ajo ka rreth 0,5
  GB. [rekomandim] Një rregull se sa kopje mbahen, i vendosur nga Dafina,
  para se vrapimet e fazës 9 të nisin çdo muaj.
- [rekomandim] Testet e presin lidhjen me serverin vetëm 3 sekonda. Kur
  serveri punon rëndë, kjo mjafton që një bazë prove të mbetet pa u fshirë.
  Mund të zgjatet, me fjalën e Dafinës.
- Faza 4 (Impressum-i dhe drejtuesit) vjen pas këtij raporti, në Windows.
