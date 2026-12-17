# Plan: Overture Maps si burim i përhershëm për çdo zonë (10.12.2026)

Miratuar nga Dafina më 10.12.2026 ("po pajtohem"), pas analizës A1.
Ky skedar mban planin dhe progresin. Kur ndryshon plani, ndryshon këtu,
me arsyen.

## Për çka bëhet fjalë

Overture Maps (Places) bëhet burimi i tretë, falas, për çdo zonë — edhe
për zonat që shtohen më vonë vetëm me konfigurim. Firmat e tij kalojnë
nëpër të njëjtat kontrolle si ato të Maps-it (profili, automatizimi,
Impressum-i, Dropcontact-i). Me numrat e pilotit vendoset sa na duhet
ende Maps-i. Rrugës ndreqet vizita e faqeve (Strato).

Suksesi: (1) Overture-a vrapon falas për çdo zonë, një zonë e re s'kërkon
kod të ri; (2) raportet tregojnë për çdo profil çka solli Overture-a dhe
nga cili burim vjen çdo kontakt final; (3) piloti i zonës 30 jep numra
afër atyre të Bajramit ose dallime me arsye të provuar; (4) asnjë thirrje
me pagesë pa fjalën e Dafinës; testet e vjetra mbeten të gjelbra.

## Vendimet e 10.12.2026 (Dafina)

Nga takimi për CompanyScout: një sistem i vetëm (ky repository); nga
CompanyScout merret vetëm burimi Overture; Google Maps (Apify) mbetet;
Dropcontact-i mbetet shërbimi i vetëm për email; pa crawler-in, pa
filtrin e formës juridike dhe pa rregullat e Impressum-it të CompanyScout.

Pas A1 (të gjitha sipas rekomandimit):

1. Leximi me **DuckDB** (`duckdb==2.0.1`), jo me paketën `overturemaps`.
2. Katrori i kërkimit: katrori rreth çdo rrethi të zonës, **i zgjeruar
   5 km**. Kodi postar vendos kush hyn.
3. Jashtë: vendet `permanently_closed` **dhe** `temporarily_closed`.
4. Facebook, Instagram e ngjashme si "faqe": **firma mbetet pa faqe**,
   adresa ruhet veç (ndryshe të gjitha do të merrnin identitetin
   "facebook.com").
5. Email-at e Overture-s **nuk merren** (email-in e ndërton vetëm
   Dropcontact-i). Telefoni merret.
6. Overture-a ndjek **rrugën e Maps-it**: pa `fusionieren`, pa bashkim me
   emër + kod postar, pa listën e fjalëve të Oliverit.
7. `duckdb==2.0.1` te `requirements.txt`.

## Hapat dhe provat

Shenjat: [ ] pa nisur, [~] në punë, [x] i kryer dhe i provuar.

### Pjesa A — moduli
- [x] A2: `pipeline/zonen.py` merr dy fusha opsionale (`land`, parazgjedhja
  `DE`; `plz_format`, parazgjedhja 5 shifra); `pipeline/sources/overture.py`
  i ri; `duckdb` te `requirements.txt`; testet pa internet (zonë e
  shpikur, fusha që mungojnë, vende të mbyllura, vend tjetër, Facebook-u,
  dublikata, katalogu që s'përgjigjet).
  Prova: testet e reja + gjithë suita; një lexim i vërtetë falas për zonën
  30 që vetëm numëron (asgjë te `laeufe/`).
  **Provuar 10.12.2026:** 45 teste të reja (5 zona + 40 Overture); 14
  prishje me qëllim, të gjitha të kapura nga testet; gjithë suita e
  gjelbër. Leximi i vërtetë i zonës 30: shih shënimet poshtë.
- [x] A3: kategoritë për profil te `pipeline/zielgruppen.py`. **PRIT**
  me listën përfundimtare para implementimit.
  **Miratuar 10.12.2026 ("ok vazhdo"):** IT — `information_technology_company`,
  `it_service_and_computer_repair`, `software_development`, `it_consultant`,
  pa `mobile_phone_repair`. Prozess dhe UB — `business_consulting`,
  `b2b_business_management_service`, pa `b2b_executive_search_consultants`
  dhe `b2b_secretarial_service`. Lista zyrtare:
  `daten/overture-taxonomy-2026-10-21.0.csv`. Provuar: 6 teste të reja +
  1 test për përjashtimet përmes zonës; 6 prishje me qëllim, të gjitha të
  kapura.
- [x] A4: teste që firmat e Overture-s kalojnë nëpër
  `zona32-lauf.py --firmen=` me të njëjtin identitet; asnjë bashkim me emër.
  **Provuar 10.12.2026:** `tests/test_overture_chain.py` (5 teste, njëri e
  vrapon tërë `main()`-in me AI dhe faqe të rreme); 6 prishje me qëllim, të
  gjitha të kapura.
- [x] A5: `AGENTS.md` — Overture-a te rregulli i zonës ("Vendim i Dafinës,
  10.12.2026"), plus vendimet e 10.12 nëse Dafina e do. **PRIT** me
  përmbledhjen e A-së.
  **Shkruar 10.12.2026** te rregulli "Në zonë hyn vetëm firma me kod postar
  nga lista". Pret fjalën e Dafinës për pjesën B.
  **Prova e tërë pjesës A (10.12.2026, 11:38):** gjithë suita — 1.759
  kaluan, 434 të kapërcyera, 0 dështuan (në mëngjes, para punës: 1.702 /
  434; dallimi janë 57 testet e reja: 5 zona + 41 moduli + 6 kategoritë +
  5 zinxhiri). Prishje me qëllim gjithsej 26 (A2 14, A3 6, A4 6): 23 u
  kapën menjëherë, 3 treguan një dobësi (dy teste u forcuan ose u shtuan,
  një prishje s'prishte asgjë dhe u bë sërish si duhet); në fund të gjitha
  26 të kapura.

### Pjesa B — vizitat e faqeve
Miratuar nga Dafina më 10.12.2026 ("nise").

- [x] B1–B3: `pipeline/host_limiter.py` (një kërkesë njëherësh për server,
  1,5 s pushim), riprovime për refuzim/429/503/timeout me `Retry-After`;
  lidhja te `website.py`, `impressum.py`, `listen-pruefung.py` (dhe
  kontrolli te `automation_klassifikation.py`). `listen-pruefung.py` sot
  ka 16 paralel, jo 8.

  **Prova (10.12.2026):** 77 teste të reja, të gjitha pa internet —
  `tests/test_host_limiter.py` (56) dhe `tests/test_page_visits_limited.py`
  (21). Grupi i plotë pas ndryshimit të fundit: 1.836 kaluan, 434 të
  kapërcyera (aq sa edhe para Pjesës B), 0 dështuan. Asnjë test i vjetër
  s'u ndryshua; `tests/conftest.py` mori një ndihmës dhe `tests/fakes.py`
  dy. 55 prishje me qëllim (39 te ndihmësi, 16 te lidhjet): të gjitha i
  kapën testet.

  Dy gabime të miat, të gjetura dhe të ndrequra me test (së pari i kuq,
  pastaj i gjelbër):
  - Biblioteka `urllib3` e quan "timeout" edhe lidhjen e refuzuar dhe
    emrin që s'ekziston, prandaj një faqe pa DNS do të ishte riprovuar tri
    herë. Tash arsyeja lexohet nga gabimi i vërtetë i sistemit, jo nga
    klasat e `urllib3`.
  - Numërimi (doli te B4): një kërkesë që pas riprovimit dështonte për
    arsye tjetër (diginet.de: heshtje, pastaj "s'ka rrugë") numërohej si
    e hapur pas riprovimit. Tash numërohet "pa sukses". Teksti te vegla
    thotë "moren pergjigje pas riprovimit" në vend të "u hapen", sepse
    edhe një 404 pas riprovimit është përgjigje, jo faqe e hapur. Vegla
    tash e thotë vetë edhe te cilët serverë dështuan tentimet ("Ku
    deshtuan tentimet") — më 01.12 kjo u desh të kërkohej me dorë.

  **Ndryshim i planit (10.12.2026), me arsyen: "serveri" është rrjeti i
  adresës, jo një adresë e vetme.** 76 faqet e Strato-s të 01.12 rrinë në
  37 adresa të ndryshme të të njëjtit rrjet (`81.169.145.x`); e matur sot
  vetëm me kërkim emrash, pa i vizituar faqet. Më 01.12 u refuzuan edhe
  adresat që kishin marrë vetëm 2–4 kërkesa, pra Strato e numëron tërë
  rrjetin bashkë. Me kufi për adresë do t'i shkonin prapë deri në 8
  kërkesa njëherësh. Prandaj: një kërkesë njëherësh për rrjet (tri numrat
  e parë të adresës IPv4; te IPv6 pjesa e parë /64; kur emri s'gjendet,
  vetë emri).

  Si punon:
  - Pushimi 1,5 s matet nga FUNDI i kërkesës së mëparshme te i njëjti
    server deri te fillimi i tjetrës.
  - Më së shumti 8 kërkesa aktive njëherësh gjithsej. `listen-pruefung.py`
    i mban 16 punëtorët e vet (rreshti s'preket), po ndihmësi lë 8 aktive;
    të tjerët presin radhën. Kush pret radhën e një serveri nuk zë vend
    nga të 8-tat.
  - Riprovimi: 3 tentime gjithsej (i pari + dy). Vetëm për: lidhje e
    refuzuar, 429, 503, timeout. Pritja para tentimit të dytë 5 s, para të
    tretit 15 s, dhe vlen për tërë serverin (kur na refuzon, s'i shkon
    askush tjetër ndërkohë). `Retry-After` respektohet deri në 60 s; kur
    serveri kërkon më shumë, nuk riprovohet fare (më herët s'guxojmë, aq
    gjatë s'presim).
  - Nuk riprovohen: emri që s'ekziston (DNS), gabimet SSL, 404 e të
    tjerat — s'janë të përkohshme.
  - Vendet tjera me të njëjtën logjikë (B2): `fetch_text` e mbulon
    `zona32-lauf.py`, `automation_klassifikation.py`, `offer.py`,
    `__main__.py` dhe faqet e interface-it; `ImpressumQuelle` e mbulon
    `grosslauf`, `schnelllauf`, `sourcing`; veç tyre lidhet
    `werkzeuge/audit-not-automation.py` (kërkesa të veta, 10 paralel) dhe
    shfletuesi i Impressum-it (vetëm radha, pa riprovime).
    `listen-nachpruefung.py` dhe `beschreibungen-fuellen.py` s'vizitojnë
    faqe.
  - Testet: ora dhe gjumi janë të rremë te testet e radhës; refuzimi,
    timeout-i dhe 429/503 provohen me një server të vërtetë te kompjuteri
    vetë (127.0.0.1), pa internet. Testet e vjetra marrin një ndihmës pa
    pritje dhe pa kërkim emrash (`tests/conftest.py`), që të mbeten pa
    internet dhe të shpejta.
- [x] B4: `listen-pruefung.py --zielgruppe=it` mbi listat e 01.12 (102
  lista, 1.289 rreshta, 1.288 faqe; të 97-tat ishin ende brenda). Dy
  vrapime të plota, falas, pa Apify dhe pa asnjë shërbim me pagesë:
  12:37–12:51 (`Listen-Pruefbericht-20261210-1251.xlsx`) dhe, pas ndreqjes
  së numërimit, 13:25–13:39 (`Listen-Pruefbericht-20261210-1339.xlsx`; çdo
  tentim u shënua veç e veç).

  | | vrapimi 1 | vrapimi 2 |
  |---|---|---|
  | nga 97 faqet, hapen tash | 81 | 81 |
  | ende s'hapen | 16 | 16 |
  | nga 76 faqet e Strato-s, hapen | 76 | 76 |
  | kërkesa të riprovuara | 50 nga 1.370 | 50 nga 1.370 |
  | tentime gjithsej | 1.468 | 1.467 |
  | morën përgjigje pas riprovimit | numërim i vjetër | 3 |
  | pa sukses edhe pas tentimit të fundit | numërim i vjetër | 47 |
  | zgjati (vetëm faqet) | 867 s | 859 s |
  | gjetje gjithsej (01.12: 236) | 164 | 161 |

  - Strato s'refuzoi asnjë kërkesë (132 në çdo vrapim); të 76-tat u hapën
    që me kërkesën e parë. Asnjë nga 97-tat s'pati nevojë për riprovim: i
    ndihmoi radha, jo riprovimi. Riprovimi i shpëtoi 3 kërkesa të tjera
    (të tria pas një timeout-i). **E paprovuar:** a do të hapeshin edhe pa
    radhë, meqë kanë kaluar 9 ditë. Kjo do të kërkonte vizitën e shpejtë
    të vjetër, që mund të na bllokonte prapë; s'u bë me qëllim.
  - 16 që s'hapen, me arsyen e vërtetë (nga shënimi i çdo tentimi): 3 emra
    s'ekzistojnë më (falkenstein.net, heilotech.de, link-m.de; më 01.12
    ishin shënuar 2); 5 serverë s'përgjigjen fare (biber-it.net,
    far-galaxy.de, glexi.de, sidl.de, softservice.de); 3 e mbyllin lidhjen
    menjëherë, të tria te i njëjti ofrues cloud 35.207.x.x (mightycare.de,
    moontek.de, ubr.de); 4 kanë lidhjen e sigurt të prishur — faqja
    ekziston, po certifikata s'vlen (abisztelecom.de, cebicon.de,
    nitton.de, updata-systems.de; vegla shkruan "pa pergjigje"); 1 pa
    rrugë nga kompjuteri ynë deri te adresa e saj (diginet.de), s'dihet a
    është gjallë.
  - Rregullat te vrapimi i vërtetë (vrapimi 2, të 1.467 tentimet):
    asnjëherë dy kërkesa njëherësh te i njëjti server; pushimi më i
    shkurtër mes dy kërkesave te një server 1,50 s; më së shumti 8 kërkesa
    njëherësh.
  - Ku shkon koha: radha e Strato-s (132 kërkesa, njëra pas tjetrës) mbaroi
    e fundit, në sekondën 859; IONOS (`217.160.0.x`, 217 kërkesa) në
    sekondën 666. Një faqe që s'përgjigjet fare merr rreth 3 minuta (4
    rrugë × 3 tentime × 8 s, plus pritjet). Sa zgjati më 01.12 s'është
    shënuar askund.
  - Të tjerat: 10 nga 11 gabimet HTTP të 01.12 janë ende aty (elster-it.de
    hapet tash). Te faqet që më 01.12 ishin mirë: 7 gjetje të reja te
    vrapimi 2 (10 te vrapimi 1); 5 janë në të dy vrapimet (bamboo-it.de,
    nxtgenit.de, scs-mg.de s'përgjigjen brenda 8 sekondave;
    dmsmart.solutions 404; n-comm.com 502), të tjerat ndërrojnë nga një
    vrapim në tjetrin. Gjetjet që s'kanë të bëjnë me faqet janë të njëjtat
    si më 01.12 (123 email me domain tjetër, 3 pa telefon, 1 numër shumë i
    gjatë, 1 Anrede).
  - **PRIT** (10.12.2026): përmbledhja iu dha Dafinës; Pjesa C pret fjalën
    e saj.

### Pjesa C — zinxhiri i zonës
Miratuar nga Dafina më 10.12.2026 ("po vazhdo"), pa asnjë thirrje me
pagesë dhe pa e nisur `zonen-komplett.sh`. Çdo hap provohet me teste pa
internet mbi një zonë të shpikur dhe dosje të përkohshme.

- [x] C1: `werkzeuge/zonen-overture.py`.
  - `--zone=N` ose `--alle` (zonat merren nga `pipeline/zonen.py`, edhe ato
    që shtohen më vonë); `--zielgruppe=` (pa të: çdo profil që ka kategori
    Overture); `--neu`; `--release=` (vetëm për ta përsëritur një lexim).
  - Dosja: `zona<N><pjesa e profilit>-overture-<data>` (IT
    `zona30-overture-…`, UB `zona30-ub-overture-…`, Prozess
    `zona30-prozess-overture-…`), me `firmen.json` dhe `overture-meta.json`
    (versioni, licencat siç i jep vetë burimi, nisja e mbarimi, zona,
    profili, numri i firmave, raporti i leximit).
  - Meta shkruhet e para, `firmen.json` e fundit dhe e plotë njëherësh
    (skedar i përkohshëm, pastaj emri i vërtetë). Pra "dosja ekziston" =
    ka `firmen.json`, dhe asnjë vegël s'sheh ndonjëherë gjysmë skedari.
  - Ekziston një dosje Overture e zonës dhe profilit (çfarëdo date) →
    anashkalohet. `--neu` → dosje me datën e sotme; nëse edhe ajo ekziston,
    nuk mbishkruhet. Ndërprerja → nisja e radhës i anashkalon zonat e
    kryera dhe vazhdon me të tjerat.
  - Në fund: përmbledhje për çdo zonë e profil (u lexua / anashkaluar /
    dështoi / pa kategori); kur dështon ndonjë, vegla mbyllet me gabim.
  Prova: testet (shkrimi, meta, anashkalimi, `--neu`, rinisja, profili pa
  kategori, burimi që dështon → asgjë s'shkruhet, `--alle` me një zonë të
  shtuar vetëm në test) + gjithë suita.
  **U krye (10.12.2026):** 21 teste (`tests/test_zonen_overture_tool.py`);
  15 nga 15 thyerje me qëllim u kapën. Rregulli "cila dosje është vrapim"
  rri te `pipeline/lauf_ordner.dated_runs`.
- [x] C2: zinxhiri.
  - `zona32-lauf.py --judged-in=<dosje>,<dosje>`: firma që është gjykuar
    tashmë te një nga këto dosje merr gjykimin gati (profili, automatizimi,
    Impressum-i, arsyeja e fushatës) me shënimin `judgement_from`, pa
    vizitë faqeje dhe pa AI. Kur e kanë disa dosje, fiton e fundit sipas
    emrit — i njëjti rend si te `master.db`, që baza të mos ndryshojë.
    Të tjerat kalojnë filtrin e zakonshëm; s'ka filtër të ri.
  - `pipeline/zone_chain.py`: vendimet e zinxhirit, që të testohen pa e
    nisur skriptin (kufiri i Maps-it, a janë të dhënat e paguara këtu, a
    është gjykuar një dosje, cilat dosje i jepen `--judged-in`).
  - `zonen-komplett.sh`: 1 Overpass, 2 Overture, 3 Maps — kapërcehet kur
    kufiri është 0, ose kur vrapimi i paguar është tashmë i shkarkuar këtu
    (atëherë s'thirret Apify fare); 4 filtri vetëm për dosjet që s'janë
    gjykuar ende, me `--judged-in`; 5 Excel; 6 raporti; 7 serveri.
    `DRY_RUN=1` i tregon komandat pa e nisur asnjërën.
  - `zona32-dropcontact.py` dhe `zona32-itliste-final.py`: e shtojnë vetë
    dosjen më të re të gjykuar të Overture-s për zonën dhe profilin (lista
    e IT-së edhe atë të "qosheve" 414/452 te zonat 41/45). Dosja e
    pagjykuar mbetet jashtë, me shënim. Overture-a shton vetëm firma që
    burimet e zonës s'i njohin; për firmat e njohura s'ndryshon asgjë.
  Prova: testet (zinxhiri në `DRY_RUN` mbi zonë të shpikur, gjykimi i
  kopjuar, dosjet e gjykuara s'rifiltrohen, Maps i fikur s'thirret,
  Dropcontact-i dhe lista me Overture-n) + një `DRY_RUN` i vërtetë për
  zonën 30 (vetëm lexim) + gjithë suita.
  **U krye (10.12.2026):**
  - `--judged-in`: 11 teste (`tests/test_judgement_reuse.py`), 12/12 thyerje.
  - `pipeline/zone_chain.py`: 23 teste (`tests/test_zone_chain.py`), 20/20.
  - `zonen-komplett.sh`: 7 teste në `DRY_RUN` mbi zonë të shpikur, nga një
    kopje në dosje të përkohshme (`tests/test_zonen_komplett_dry_run.py`);
    me skriptin e vjetër dështojnë të 7; 13/13 thyerje.
  - Dropcontact-i dhe lista: 12 teste (`tests/test_overture_in_lists.py`),
    14/14.
  - `DRY_RUN=1 ./werkzeuge/zonen-komplett.sh 30`, IT dhe UB, mbi dosjet e
    vërteta: Overture pas Overpass-it; Maps pa Apify (vrapimi i paguar
    është në disk); filtri vetëm për dosjen e Overture-s, me gjykimin gati
    nga dosjet e Maps-it dhe të Overpass-it; dosjet e gjykuara s'preken.
    `laeufe/leadquellen` dhe Excel-at mbetën të pandryshuar.
- [x] C3: kufiri i Maps-it.
  - `maps_kufi` te profili (`pipeline/zielgruppen.py`, parazgjedhja 110 si
    sot) dhe, kur duhet, te zona (`pipeline/zonen.py`,
    `"maps_kufi": {"it": 60}` — vlen vetëm për profilin e emëruar).
    0 = Maps s'përdoret për atë profil/zonë.
  - `zonen-maps.py`: pa `--kufi` merr vlerën e konfigurimit (sot thirrja
    direkte merrte 140); refuzon `--kufi=0` dhe konfigurimin 0, sepse s'dihet
    si e lexon Apify-u 0-n (mund të jetë "pa kufi").
  Prova: testet + gjithë suita.
  **U krye (10.12.2026):** 20 teste (`tests/test_maps_limit.py`), 12/12
  thyerje.
- [x] C4: raportet sipas profilit.
  - `pipeline/zone_sources.py`: çdo raport merr profilin dhe zgjedh dosjet
    me `pipeline/lauf_ordner.py` (sot raporti i IT-së lexon edhe dosjet UB
    e Prozess të zonës). Për çdo burim: sa solli, sa vetëm ai, sa të
    përbashkëta me secilin burim tjetër, sa me më shumë se një burim
    tjetër, plus tabela e kombinimeve. Për kontaktet finale (lista FERTIG
    më e re e zonës dhe profilit, fleta "Versandfertig"): sa kontakte vijnë
    nga cili kombinim burimesh, dhe sa s'u gjetën.
  - `werkzeuge/zone-source-report.py --zielgruppe=` (pa të: çdo profil që
    ka dosje në zonë).
  - `zona32-export.py --zielgruppe=`: lexon vetëm dosjet e profilit; kolonë
    e re në fund "Found By" (p.sh. "maps + overture"); fletë e dytë
    "Sources" me numrat e raportit. Identiteti dhe dyfishimet mbeten si te
    `master.db`.
  Prova: testet me zonë të shpikur, tre burime e dy profile (numrat
  llogariten me sy) + gjithë suita. Pa rindërtim të vërtetë të `master.db`.
  **U krye (10.12.2026):** 30 teste (`tests/test_zone_sources_profiles.py`
  21, `tests/test_export_profiles_overture.py` 9), 32/32 thyerje. Ndryshe
  nga plani, në tri vende:
  - ndarjet mes burimeve rrinë te çelësat e vet (`shared_with`,
    `with_two_or_more_others`, `combinations`), që testi i vjetër i
    raportit të mbetet i paprekur;
  - kombinimi shkruhet `maps+overture`;
  - eksporti lexon vetëm dosjen më të re të gjykuar të Overture-s, njësoj
    si Dropcontact-i e lista.

  Rreshti i listës përfundimtare e gjen firmën sipas faqes web, pastaj
  sipas emrit; rreshti pa firmë del me emër, s'humbet.

  Raporti i vërtetë i zonës 30 (vetëm lexim): IT 584 firma, Prozess 509,
  UB 117. Raporti i vjetër i numëronte të përzier si "zona 30": 1.086
  firma, 99 "të pranueshme" nga tri profile, kurse Dropcontact-in vetëm të
  IT-së. Kontaktet finale u lidhën me firmën e vet: IT 29 nga 29, Prozess
  5 nga 5, UB 21 nga 21.
- [x] C5: `project-context.md` — "Si shtohet një zonë e re", me komandat që
  ekzistojnë pas C1–C4. **PRIT**.
  **U krye (10.12.2026):** pjesa e re para "Vendimet". Çdo komandë dhe çdo
  opsion u kontrollua që ekziston te vegla. Gjithë suita: 1.960 kalojnë,
  434 kapërcehen, 0 dështojnë (para pjesës C: 1.836 kalojnë).
  **PRIT** (10.12.2026): përmbledhja iu dha Dafinës; Pjesa D pret fjalën e
  saj.

### Pjesa D — piloti (zona 30) dhe Pjesa E — të gjitha zonat
Si në porosinë e Dafinës: PRIT para filtrit me AI dhe para Dropcontact-it,
me numrat dhe koston.

**NDALUR (15.12.2026, Dafina):** pas D2 nuk bëhet asgjë më nga ky plan. Nuk
bëhen D3, D4, pjesa E dhe pyetjet e hapura të pjesës C. Puna vazhdon vetëm
me Lead Engine (`docs/lead-engine-design-2026-12-10.md`).

- [x] D1: `zonen-overture.py --zone=30` për të tria profilet (10.12.2026,
  falas, 54 s gjithsej, release 2026-11-18.0). Dosjet:
  `zona30-overture-2026-12-10` (IT, 719 firma),
  `zona30-prozess-overture-2026-12-10` (478) dhe
  `zona30-ub-overture-2026-12-10` (478).
  - Krahasimi me Bajramin (822 IT / 440 UB):
    - IT: 719, pra 103 më pak (−12,5 %). Me qëllim hoqëm 69 vende të
      mbyllura, 23 riparime celularësh dhe 27 dublikata, gjithsej 119. Pa
      to do të ishin rreth 838. Pjesa tjetër e dallimit është hamendje: ne
      e kufizojmë zonën me listën e kodeve postare, kurse si e kufizoi
      Bajrami s'e dimë. 277 vende IT janë brenda rrethit, por jashtë 35
      kodeve, prandaj dallimi mund të shkojë në të dy anët. Filtrat nuk u
      lirësuan.
    - UB: 478, pra 38 më shumë (+8,6 %). Te A2 ishin 422, sepse atëherë u
      lexua vetëm `business_consulting` (tash 420). A3 shtoi
      `b2b_business_management_service` (58). Hamendje: Bajrami s'e kishte
      këtë kategori.
    - Prozess dhe UB marrin të njëjtat dy kategori (A3), prandaj kanë të
      njëjtat 478 vende. I ndan filtri, që secilin vend e gjykon me pyetjen
      e profilit të vet.
  - Nga kush vjen regjistrimi bazë:
    - IT: BrightQuery 538, Microsoft 79, Meta 66, Foursquare 35, Uberall 1.
    - UB: BrightQuery 357, Foursquare 60, Microsoft 53, Meta 7,
      AllThePlaces 1.
    - Me faqe interneti: IT 591 nga 719, UB 364 nga 478.
- [x] D2: filtri me AI mbi firmat e reja. **PRIT** (10.12.2026): numrat iu
  dhanë Dafinës, të llogaritur pa asnjë thirrje me pagesë (skript vetëm
  për lexim, me të njëjtat hapa si `zona32-lauf.py --judged-in`).
  Dafina dha fjalën ("po vazhdo"). Vrapimi i vërtetë, i treguar më poshtë
  pas parashikimit, nisi po atë ditë.

  | | IT | Prozess | UB | gjithsej |
  |---|---|---|---|---|
  | firma Overture | 719 | 478 | 478 | 1.675 |
  | me gjykim të gatshëm (falas) | 248 | 80 | 61 | 389 |
  | të reja, shkojnë te filtri | 471 | 398 | 417 | 1.286 |
  | prej tyre me faqe interneti | 379 | 300 | 317 | 996 |
  | thirrje AI, pritet | 764 | 660 | 741 | 2.165 |
  | thirrje AI, kufiri i sipërm | 1.221 | 990 | 1.042 | 3.253 |
  | kosto, pritet | 0,30 $ | 0,26 $ | 0,29 $ | 0,85 $ |
  | kosto, kufiri i sipërm | 0,48 $ | 0,39 $ | 0,41 $ | 1,28 $ |

  - Modeli është Claude Haiku 5.5, me 0,10 $ për milion token hyrje dhe
    0,50 $ për milion token dalje (`pipeline/ki.py`). Një thirrje kushton
    mesatarisht 0,000393 $. Kjo është matur në 176 vrapime të vërteta me
    Haiku: 12.484 thirrje, 4,90 $, me 2.227 token hyrje dhe 340 dalje për
    thirrje. Të gjitha ishin vrapime UB, prandaj për IT dhe Prozess është
    supozim.
  - Profili kërkon 1 thirrje për çdo firmë të re, edhe pa faqe. Bëjnë
    përjashtim 25 firma që i nxjerr jashtë rregulli i fortë, falas.
  - Automatizimi:
    - Klasifikimi i vjetër përgjigjet falas. Ai rri te Postgres-i, i cili
      sot s'përgjigjej, sepse Docker-i ishte i fikur. Prandaj u përdor
      kopja e skedarit e 06.11 (4.964 gjykime). Ajo njeh 99, 12 dhe 14 nga
      firmat e reja.
    - Për të tjerat bëhet 1 thirrje kur faqja lexohet. Sipas vrapimeve të
      mëparshme lexohen 89–91 % e faqeve.
  - Impressum-i lexohet vetëm për firmat që kalojnë profilin, janë të
    pastra nga automatizimi dhe kanë faqe. Sipas vrapimeve të mëparshme,
    kjo ndodh te 10,7 % (IT), 2,2 % (Prozess) dhe 19,7 % (UB) e firmave
    me faqe.
  - Kufiri i sipërm supozon tri gjëra: klasifikimi i vjetër s'njeh asnjë
    firmë, çdo faqe lexohet dhe çdo firmë me faqe arrin te Impressum-i.
  - Koha është supozim: rreth 20–40 minuta për të tria.
    - AI-ja bën rreth 250 thirrje në minutë (matur më 26.11: 721 thirrje
      në 2,8 minuta).
    - Vizitat e faqeve shkojnë me radhën e serverëve (B4: 1.467 vizita në
      14 minuta).
  - Para filtrit duhet ndezur Docker-i. Pa të, filtri e paguan hapin e
    profilit dhe ndalet te hapi i automatizimit. Gjykimet mbeten të
    ruajtura, pra nuk paguhet dy herë, por vrapimi mbetet përgjysmë.
  - Prozess dhe UB kanë të njëjtat vende, prandaj automatizimi i së njëjtës
    firmë kontrollohet dy herë: rreth 270 thirrje, rreth 0,11 $. Nuk u
    ndryshua asgjë.

  **Vrapimi i vërtetë (10.12.2026, 15:32–15:50):**
  - Docker-i u ndez më parë. Postgres-i u përgjigj me 4.964 gjykime të
    automatizimit, sa kishte edhe kopja e 06.11.
  - Komanda ishte e njëjta si te zinxhiri (`zona32-lauf.py --lauf
    --plz --zielgruppe --firmen --judged-in`), me një profil pas tjetrit.
    Skripti: `laeufe/vrapime/d2-zona30-overture.sh`, regjistri
    `laeufe/vrapime/d2-zona30-overture-20261210-1532.log`. Skripti ndalej
    vetë mbi 1,30 $.
  - Para vrapimit, kopja e papërpunuar e çdo dosjeje u ruajt si
    `firmen.json.para-20261210-1531`.

  | | IT | Prozess | UB | gjithsej |
  |---|---|---|---|---|
  | firma të reja, të gjykuara tash | 471 | 398 | 417 | 1.286 |
  | faqe të lexuara | 298 nga 379 | 243 nga 300 | 258 nga 317 | 799 nga 996 |
  | kalojnë profilin | 13 | 4 | 120 | 137 |
  | automatizim: ofrues / i pasigurt / i pastër | 34 / 236 / 201 | 16 / 194 / 188 | 16 / 202 / 199 | |
  | profili po + automatizimi i pastër | 12 | 2 | 68 | 82 |
  | me drejtues nga Impressum-i | 10 | 2 | 55 | 67 |
  | thirrje AI | 694 | 624 | 711 | 2.029 |
  | kosto | 0,2397 $ | 0,2028 $ | 0,2608 $ | 0,7033 $ |
  | koha | 5,7 min | 5,0 min | 6,9 min | 17,7 min |

  - Prova (skript vetëm për lexim, për çdo dosje):
    - të gjitha firmat janë aty (719 / 478 / 478) dhe asnjë fushë e
      papërpunuar s'humbi;
    - çdo firmë ka gjykim;
    - gjykimet e kopjuara (248 / 80 / 61) janë fushë për fushë njësoj si
      te dosja nga erdhën;
    - zinxhiri i sheh të tria dosjet si të gjykuara dhe s'i prek më.
  - Krahasuar me parashikimin: 2.029 thirrje kundrejt 2.165 të pritura dhe
    0,70 $ kundrejt 0,85 $. Një thirrje kushtoi 0,000347 $; supozimi ishte
    0,000393 $. U lexuan 80 % e faqeve, kurse në vrapimet e mëparshme 89–91 %.
  - Profilin e kalon vetëm një pjesë e vogël e firmave të reja: IT 2,8 %,
    Prozess 1 %, UB 29 %. Te dosjet e vjetra të zonës 30 këto ishin
    15,8 %, 3,7 % dhe 45,8 %.

- [ ] D3: Dropcontact. **PRIT** (10.12.2026): numrat iu dhanë Dafinës. U
  llogaritën vetëm me lexim, me funksionet e vetë
  `zona32-dropcontact.py` (si me `--nur-zeigen --new-folder`). Asgjë s'iu
  dërgua Dropcontact-it.
  - Kontaktet e Overture-s sipas regjistrit:

    | | IT | Prozess | UB |
    |---|---|---|---|
    | kontakte nga Overture | 10 | 2 | 55 |
    | s'janë pyetur kurrë: pyeten | 4 | 2 | 50 |
    | të gjetur brenda 90 ditëve: falas | 1 | 0 | 2 |
    | të pyetur brenda 90 ditëve, pa rezultat: s'pyeten | 0 | 0 | 2 |
    | të pyetur para më shumë se 90 ditëve (kishin email) | 5 | 0 | 1 |

  - Dy persona janë edhe te Prozess edhe te UB. Nëse Prozess shkon para
    UB-së, UB i gjen te regjistri dhe s'paguan prapë. Kështu mbeten 54
    persona të ndryshëm për t'u pyetur.
  - Te IT, mjeti me parazgjedhje do të pyeste prapë edhe 37 persona nga
    dosjet e vjetra, sepse përgjigja e tyre ka kaluar 90 ditë (11.08–03.09).
    Kjo është rikontrolli para fushatës, jo pjesë e provës me Overture-n.
    `--no-refresh` (`NO_REFRESH=1`) e lë për më vonë.
  - Kreditet, sipas vrapimeve të mëparshme:
    - Kredit kushton çdo adresë e kthyer: IT 74 %, Prozess 78 %, UB 73 % e
      të pyeturve.
    - Adresë e dërgueshme kthehet te 64 %, 71 % dhe 65 % e tyre.
    - Për 54 persona: pritet rreth 40 kredite dhe rreth 35 adresa, me
      kufi 54 kredite. Me rikontrollin, për 97 persona: rreth 72 kredite,
      me kufi 97.
    - Çmimi i një krediti është supozim: rreth 0,058 €, sipas abonimit
      Starter (29 € për 500 kredite) te shënimet. Planin e tanishëm s'e kam
      kontrolluar.
    - Kreditet që mbeten: 4.746 më 01.12, sipas skedarit të kërkesës së
      fundit.

## Rreziqet e njohura (nga A1)

- Online janë vetëm dy versione të Overture-s; `--release=` punon vetëm sa
  versioni mbahet online.
- Skema 2.0.0: `categories` u hoq (shtator 2026); kategoria rri te
  `taxonomy`. `mobile_phone_repair` është "fëmijë" i
  `it_service_and_computer_repair` — duhet përjashtuar me emër.
- Sa vende gjermane e kanë kodin postar te Overture-a — matet te A2.
- Licencat: CDLA-Permissive-2.0, Apache-2.0 (Foursquare), CC0-1.0
  (AllThePlaces) — ruhet burimi i çdo rekordi.
- `zona32-export.py` rindërton `master.db` dhe shkruan te Postgres-i lokal:
  me të dhëna të vërteta vetëm me okay-n e Dafinës.
- Zona jashtë Gjermanisë: pjesa e Overture-s punon, pjesa tjetër e
  zinxhirit ende pret 5 shifra (jashtë kësaj detyre).

### Rreziqet e Pjesës C (10.12.2026)

- **Rifiltrimi fshin punë.** `zona32-lauf.py` e shkruan `firmen.json` nga
  e para me gjykimet e ruajtura në dosje. Rigjykimet e mëvonshme
  (`listen-nachpruefung.py`, `impressum-rilexo.py`) rrinë vetëm te
  `firmen.json`, pra një rinisje e zinxhirit mbi një zonë të vjetër do t'i
  fshinte pa zë. Prandaj zinxhiri s'e rifiltron më një dosje të gjykuar.
- **Kopja e gjykimit mbetet e saktë:** të dy veglat e rigjykimit i prekin
  të gjitha dosjet e zonës dhe profilit — edhe atë të Overture-s.
- **Pagesa e kotë te Dropcontact-i:** nëse Overture-a do ta ndryshonte
  gjykimin e një firme që e njohin burimet e vjetra, Dropcontact-i mund
  ta pyeste, kurse lista s'do ta merrte. Prandaj Overture-a te
  Dropcontact-i dhe te lista shton vetëm firma të reja.
- `zona32-export.py` (rindërton `master.db`, shkruan te Postgres-i lokal)
  dhe hapi i serverit shkruajnë jashtë dosjeve të vrapimit: testet s'i
  nisin; me të dhëna të vërteta vetëm me okay-n e Dafinës.
- Një zonë krejt e re ende do dy rreshta me dorë te tabelat e
  `zona32-dropcontact.py` dhe `zona32-itliste-final.py` (si deri sot).
  S'ndryshohet në C; mbetet propozim për Dafinën.

## Shënime gjatë punës

### 10.12.2026 — A2, leximi i vërtetë i zonës 30 (Hannover)

Versioni 2026-11-18.0, 35 kode postare, rrethi 15,4 km + 5 km. Falas,
vetëm numërim, asgjë te `laeufe/` (u kontrollua para dhe pas).

| | IT | Konsulentë (UB) |
|---|---|---|
| Vende në katror me kategoritë | 1.119 | 631 |
| Jashtë: kod postar jo i zonës | 277 | 179 |
| Jashtë: të mbyllura (përgjithmonë / përkohësisht) | 68 / 1 | 26 / 0 |
| Jashtë: `mobile_phone_repair` | 23 | — |
| Jashtë: pa kod postar | 4 | 0 |
| Bashkuar: i njëjti domain | 27 | 4 |
| **Firma që mbeten** | **719** | **422** |
| Me faqe interneti / me telefon | 591 / 669 | 313 / 388 |
| Të dhëna të shkarkuara, koha | 29 MB, 25 s | 28 MB, 21 s |

- Kodi postar: 1.023 nga 1.027 vende IT (të hapura, me emër) e kanë.
  Rreziku i A1-së ("sa vende e kanë kodin?") për zonën 30 s'është rrezik.
- Skedari i plotë ka 715 MB; DuckDB lexoi vetëm 29 MB prej tij.
- `gelbeseiten.de` del si "faqe" te 15 firma IT dhe 34 UB. Është te lista e
  platformave, pra firma mbetet pa faqe (vendimi 4).
- Çdo vend ka edhe burimin "Overture", por vetëm për fushën
  `confidence` (nota që e jep vetë Overture-a). Prandaj origjina
  (`herkunft_detail`) emëron vetëm atë që e solli vendin (p.sh.
  BrightQuery); burimet e fushave mbeten te metadata me fushën e tyre.
- Kush i solli vendet: IT — BrightQuery 538, Microsoft 79, Meta 66,
  Foursquare 35, Uberall 1; UB — BrightQuery 342, Foursquare 61,
  Microsoft 18, AllThePlaces 1. Licencat: CDLA-Permissive-2.0, Apache-2.0
  (Foursquare), CC0-1.0 (AllThePlaces). Leximi i dytë dha të njëjtat
  numra (719 / 422).
- Të gjitha 719 firmat IT u gjetën me kategorinë kryesore (`primary`);
  asnjë vetëm përmes "alternates" ose rrugës së kategorive.
- Bajrami kishte 822 IT / 440 UB për zonën 30. UB: 422 te ne. IT: 719;
  ajo që hoqëm me qëllim (69 të mbyllura, 23 riparim celularësh, 27
  dublikata) bën 119. Kjo është hamendje deri te D1, ku krahasohet saktë.
- DuckDB e shkarkoi një herë shtesën e vet për HTTPS te
  `~/.duckdb/extensions/v2.0.1/` (jashtë projektit, vetëm cache).

### 10.12.2026 — A3 dhe A4

- Në pemën zyrtare `it_consultant` dhe `mobile_phone_repair` janë të dyja
  nën `it_service_and_computer_repair`. Overture-a s'ka kategori për
  konsulentë procesi; si te OSM (`office=consulting`), vendos filtri i
  profilit.
- Domain-i: Maps-i e llogarit me `domain_von` (te `zona32-lauf.py`),
  Overture-a dhe Overpass-i me `_domain_aus_website`. Te të dhënat e
  vërteta janë njësoj: 956 lidhje të Overture-s (zona 30) pa asnjë dallim;
  70.800 faqe të Maps-it me 2 dallime, të dyja gabim i `domain_von`
  (`rws-www.de` → `rws-de`, `wwww.uber.com` → `wuber.com`, sepse heq
  "www." edhe nga mesi). S'u ndryshua: do t'ua ndryshonte identitetin
  firmave ekzistuese. Vendos Dafina.
- Bashkime në zonën 30: të gjitha me të njëjtin domain (IT 27, UB 4);
  asnjë vetëm me emër.

### 10.12.2026 — Jira

- Çelësi i Jira-s refuzohet: `jira-pp-cli myself` përgjigjet "401" si me
  çelësin e terminalit (`~/.jira-pp-cli.env`), si me atë të `.env`-it të
  projektit. Pse, s'dihet nga këtu (ndoshta ka skaduar). Prandaj për këtë
  punë s'u shkrua asgjë te Jira, dhe s'u kërkua dot as a ekziston një task
  — kërkimi kthehet bosh edhe për fjalë që janë aty me siguri. Pret
  Dafinën: çelës i ri, pastaj task-u për Overture-n.
