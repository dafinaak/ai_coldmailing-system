# Plani i fazës 5: firmat dhe profilet (21.12.2026)

> **Gjendja: e miratuar nga Dafina më 21.12.2026 ("po vazhdo"), bashkë me
> V1. Kodi u ndërtua po atë ditë në Windows, me teste me të dhëna të
> shpikura. Vrapimet e vërteta presin Mac-un: shih "Radha te Mac-u".**
> Kjo është faza 5 e planit
> `docs/lead-engine-platform-plan-2026-12-15.md` (pjesët 5 dhe 6, dhe
> pjesa 14 "Phase 5"). Shenjat janë si te fazat e mëparshme:
> **[provuar]**, **[nga dokumenti]**, **[supozim]**, **[rekomandim]**.

## Ku jemi në tërë planin

Plani i platformës ka **9 faza**.

| Faza | Çka bën | Gjendja |
|---|---|---|
| 1 | Baza, Docker, punët në sfond, kopjet ruajtëse | e kryer (15.12), lokalisht. Serveri me qira pret vendimin. |
| 2 | Të dhënat e vjetra te baza e re | e kryer (16.12) |
| 3 | Indeksi i firmave: Common Crawl, OSM, Overture | kodi gati (20.12); vrapimet e vërteta presin Mac-un |
| 4 | Impressum-i: të dhënat e firmës dhe drejtuesit | kodi gati (21.12); vrapimet e vërteta presin Mac-un |
| **5** | **Bashkimi i firmave dhe gjykimi i profilit** | **ky plan: kodi gati (21.12); vrapimet e vërteta presin Mac-un** |
| 6 | Motori i email-it: formati, kontrolli i kutisë | |
| 7 | Kërkimi dhe ndërfaqja për ekipin | |
| 8 | Instantly dhe kthimi i rezultateve | |
| 9 | Përditësimi mujor dhe puna e rregullt | |

## Çka kuptova (për ta konfirmuar)

**Qëllimi**, sipas planit [nga dokumenti]:

1. Çdo firmë ka një identitet të besueshëm. Firmat e dyfishta bashkohen me
   prova, dhe asnjë `firma_uid` s'humbet.
2. Profilet e degëve (IT, Prozess, UB) ruhen si të dhëna te baza, jo si
   kod.
3. Gjykimi i profilit bëhet me dy shkallë: së pari rregulla dhe
   sentence-transformers, falas; pastaj Claude Haiku, vetëm për të
   pasigurtat.
4. Po kështu bëhet kontrolli i automatizimit: a e ofron firma vetë
   automatizimin?
5. Çdo gjykim ruhet sipas profilit dhe versionit, që AI-ja të mos pyetet
   dy herë për të njëjtën gjë.

Plani e quan fazën të kryer kur [nga dokumenti]:

- firmat e dyfishta bashkohen vetëm me prova;
- rastet e paqarta s'bashkohen vetvetiu;
- identitetet ekzistuese mbeten;
- rregullat e profileve ndryshohen pa ndryshuar kodin;
- gjykimet ripërdoren, pa thirrje të panevojshme te AI-ja.

Kjo fazë s'bën: email-at (faza 6), kërkimin dhe ndërfaqen (faza 7),
dërgimin (faza 8).

**Rregullat që vlejnë tashmë** (`AGENTS.md`):

- **Bashkimi te Lead Engine (Dafina, 15.12):**
  - vetvetiu vetëm me provë të fortë: i njëjti numër regjistri te e njëjta
    gjykatë, ose i njëjti domain;
  - çdo bashkim ruhet me arsyen dhe zhbëhet;
  - asnjë `firma_uid` s'humbet: i vjetri mbetet kryesor;
  - emri + kodi postar dhe Splink japin vetëm propozime, që i konfirmon
    njeriu.
- **Profili IT** (31.08 dhe 03.09):
  - jashtë mbeten firmat me softuer të vetin, edhe kur ofrojnë përkrahje;
    po ashtu ato me produkt për një degë të ngushtë, partnerët e
    produkteve të huaja dhe ato me sigurinë në thelb;
  - Microsoft 365 dhe vendet e punës në cloud mbeten brenda;
  - vendos faqja, jo kategoria e hartës.
- **Gjykimi** (23.09 dhe 16.12):
  - për fushatë vlen vetëm "po"; kush s'është gjykuar, s'hyn;
  - vlen gjykimi i fundit;
  - te IT-ja vlen vetëm gjykimi IT.
- **Automatizimi:** kush e ofron vetë automatizimin është konkurrent dhe
  mbetet jashtë, në të tri profilet. Për Prozess e konfirmoi Dafina më
  15.10.
- **Zonat:** firma hyn në një zonë vetëm me një kod postar nga lista e
  zonës.
- **Zinxhiri i vjetër s'preket:** as `stamm.db`, as `master.db`.
- **Faza 3, V6 (20.12):** "Firma krijohet vetëm kur faqja tregon se është
  firmë (faza 4) dhe kur kalon profilin (faza 5)." Shih V1 më poshtë.
- **15.12:** të gjitha mjetet e planit hyjnë, secili në fazën e vet. Këtu
  hyjnë Splink dhe sentence-transformers.

## Çka kemi tashmë [provuar]

- **Skema e bazës** (faza 1):
  - `company_merge`: çdo bashkim ose propozim, me gjendjen (propozuar,
    bashkuar, refuzuar, zhbërë), llojin e provës dhe provën. Vetë baza
    s'lejon bashkim automatik pa provë regjistri ose domain-i, dhe një
    firmë mund të jetë e bashkuar vetëm një herë;
  - `company.merged_into`: firma e bashkuar tregon firmën kryesore;
  - `profile_result`: "po", "jo" ose "i pasigurt", me mënyrën, arsyen dhe
    versionin. Një gjykim për çdo firmë, profil dhe version.
- **Gjykimet e vjetra** (faza 2, 45.304 firma), të gjitha si version 1:

  | Profili | Po | Jo | I pasigurt |
  |---|---|---|---|
  | IT | 3.367 | 20.957 | – |
  | Prozess | 572 | 16.664 | – |
  | UB | 2.160 | 5.123 | – |
  | Automatizimi ("s'është vetë ofrues") | 26.662 | 2.951 | 15.686 |

- **Gjykimi i zinxhirit të vjetër:**
  - `pipeline/branchen_filter.py` ka rregullat e forta ("Niederlassung"
    në emër, degët e huaja si Zeitarbeit, Arzt, Restaurant), shënimin për
    softuerin, pyetjen IT dhe pyetjen e automatizimit;
  - `pipeline/zielgruppen.py` ka pyetjet Prozess dhe UB, etiketat e
    OSM-së dhe kategoritë e Overture-s;
  - gjykon me emrin, kategoritë dhe 3.500 shkronjat e para të faqes
    kryesore. Kur s'është e qartë, përgjigja është "jo".
- **`firma_uid`** = "f-" + 12 shenjat e para të SHA-256 të `kennung`-ut
  (`pipeline/stamm_db.py`).
- **Faza 3:**
  - lexon nga OSM dhe Overture vetëm kategoritë e profileve, kurse nga
    Common Crawl të gjitha domain-et `.de`;
  - nga arkivi ruan vetëm vendin e faqes Impressum dhe Kontakt. **Vendin e
    faqes kryesore s'e ruan.**
- **Faza 4:**
  - shkruan çdo lexim të Impressum-it si burim `impressum`, edhe për
    kandidatët pa firmë;
  - numrin e regjistrit e merr vetëm nga Impressum-i, sepse faza 2 s'kishte
    asnjë.
  - **Kujdes:** te një GmbH & Co. KG që shkruan vetëm regjistrin e
    Komplementärit (HRB), rregullat e marrin atë HRB si numrin e KG-së. Dy
    KG me të njëjtin Komplementär do të dukeshin si një firmë. Prandaj V3.
- Tabela `page` lejon vetëm faqet Impressum dhe Kontakt.
- **Paketat** (PyPI, 21.12): Splink 5.0.0 dhe sentence-transformers 6.3.0.
  sentence-transformers do edhe `torch`-in dhe një model. A kanë paketa
  gati për Python 3.14 kontrollohet te hapi 1 [supozim].
- Fazat 3 dhe 4 s'kanë vrapuar ende te Mac-u. Vrapimi i vërtetë i fazës 5
  vjen pas tyre.

## Vendimet që duhen, me rekomandimin tim

Plani ndërtohet sipas rekomandimeve, përveç aty ku Dafina thotë tjetër.

**V1. Kush bëhet firmë.**

- (a) [rekomandim] Çdo kandidat me domain, kur Impressum-i i tij më i ri
  tregon me siguri një firmë:
  - ka emër ligjor dhe kod postar gjerman;
  - faqja s'ka disa firma, ka tekst, duket si Impressum dhe s'ka emër
    shembulli (Max Mustermann).

  Shoqatat (e.V.) dhe institucionet publike mbeten kandidatë. Profili
  gjykohet pas krijimit. Firma me "jo" mbetet te indeksi, po s'hyn kurrë në
  listë.
- (b) Si e thotë V6 e fazës 3: firma krijohet vetëm pas një "po" te
  profili. Atëherë gjykimet "jo" ruhen veç, sipas domain-it.

Pse (a):
- gjykimi duhet ruajtur gjithsesi, që AI-ja të mos pyetet dy herë;
- një firmë me "jo" sot mund t'i hyjë një profili të ri nesër;
- tabela e gjykimeve e do firmën.

Kjo ndryshon tekstin e V6 të fazës 3, prandaj e pyes. Në këtë fazë
kandidatët janë vetëm vendet e OSM-së dhe Overture-s në kategoritë e
profileve, sepse faza 4 lexon vetëm ata (V1(c) e saj). Domain-et që i ka
vetëm Common Crawl s'lexohen ende.

**V2. Identiteti dhe adresa e firmës së re.** [rekomandim]

- `firma_uid` llogaritet me të njëjtën formulë si te `stamm.db`, nga
  domain-i. Po ta gjejë më vonë zinxhiri i vjetër të njëjtin domain, merr
  të njëjtin uid. `stamm.db` s'preket.
- **Adresa:** nga vendi i OSM-së ose Overture-s, që është zyra dhe ka
  koordinata; përndryshe nga Impressum-i. Fushat ligjore vijnë nga
  Impressum-i, si V8 e fazës 4.
- Rreshtat e burimeve me të njëjtin domain lidhen me firmën. Si te faza 3,
  lidhja s'hiqet.

**V3. Bashkimi automatik, vetëm me provë të fortë.** [rekomandim]

- **Regjistri:**
  - i njëjti numër te e njëjta gjykatë, të dy të lexuar nga një Impressum
    i sigurt;
  - lloji i regjistrit duhet t'i shkojë formës juridike: HRB te GmbH, UG,
    AG dhe KGaA; HRA te KG (edhe GmbH & Co. KG), OHG dhe e.K.; PR te
    PartG; GnR te eG;
  - kur lloji s'i shkon formës (p.sh. HRB te një KG, që është regjistri i
    Komplementärit), bëhet vetëm propozim.
- **Domain-i:** i njëjti domain i pastruar. Dy firma aktive me të njëjtin
  domain s'mund të ketë: baza e ndalon. Rasti vlen kur një kandidat ose
  një firmë e bashkuar më parë e ka po atë domain.
- **Kryesore mbetet firma më e vjetër** (sipas `first_seen`).
- **Asgjë s'zhvendoset.** Firma e bashkuar merr `merged_into`, dhe
  `company_merge` ruan provën: gjykatën, numrin, rreshtat e Impressum-it
  dhe kohën. Zhbërja e kthen gjithçka siç ishte.
- **Degët** (Niederlassung) me domain të vetin dhe me të njëjtin regjistër
  bashkohen te selia. Kjo përputhet me rregullin e Oliverit "vetëm selia".

**V4. Propozimet: emri + kodi postar dhe Splink.** [rekomandim]

- **Emri + kodi postar:** i njëjti kod postar, dhe i njëjti emër pa
  formën juridike, me shkronja të vogla dhe me umlautet e shkruara (ä =
  ae).
- **Splink** (me DuckDB) krahason emrin, rrugën, qytetin dhe telefonin,
  vetëm te firmat me të njëjtin kod postar ose të njëjtin telefon. Bëhet
  propozim kur gjasa është të paktën 0,9 [supozim; matet te zona 30].
- **Propozimet presin njeriun.** Deri te ndërfaqja e fazës 7 konfirmohen
  ose refuzohen me komandë. Propozimi i refuzuar s'del më.
- Nëse s'i shikon askush, s'ndodh asgjë. Një firmë e dyfishtë kushton
  pak, sepse i njëjti email s'dërgohet dy herë.

**V5. Profilet si të dhëna te baza.** [rekomandim]

- Një tabelë e re, `industry_profile`, ruan për çdo profil:
  - emrin dhe versionin;
  - etiketat e OSM-së dhe kategoritë e Overture-s;
  - fjalët që e nxjerrin firmën jashtë;
  - fjalët e mira dhe të këqija;
  - pyetjen për AI-në;
  - a bëhet kontrolli i automatizimit.
- Tri profilet (IT, Prozess, UB) dhe kontrolli i automatizimit kopjohen
  nga zinxhiri i vjetër si **versioni 1**. Ky është versioni që faza 2 u
  dha gjykimeve të vjetra.
- **Asgjë s'ndryshon pa u vënë re.** Një test e krahason kopjen me tekstin
  e zinxhirit të vjetër. Kur ndryshon zinxhiri i vjetër, testi bie, dhe
  Dafina vendos për një version të ri.
- Një version i ri s'i fshin gjykimet e vjetra. Vlen gjykimi i versionit
  më të ri, sipas rregullit "vlen gjykimi i fundit".

**V6. Teksti që gjykohet: faqja kryesore.** [rekomandim]

- Zinxhiri i vjetër gjykon me faqen kryesore, dhe faza 3 s'e ruan vendin e
  saj në arkiv.
- Leximi i Common Crawl-it (faza 3) ruan edhe vendin e faqes kryesore.
  Faza 3 s'ka vrapuar ende te Mac-u, prandaj s'duhet lexim i dytë.
- Faqja kryesore merret nga arkivi, falas, një faqe në sekondë.
- Faqja live merret vetëm kur arkivi s'e ka, dhe vetëm me fjalën e
  Dafinës, si V4 e fazës 4. Vizita live e fazës 4 e hap gjithsesi faqen
  kryesore.
- Faqja ruhet e plotë te `page`, si lloj i ri: "home".

**V7. Shkalla 1 e gjykimit, falas.** [rekomandim]

- **Rregullat e forta të zinxhirit të vjetër** japin "jo": "Niederlassung"
  ose "Filiale" në emër, dhe degët e huaja (Zeitarbeit, Arzt, Restaurant
  ...) në emër ose kategori.
- **Kategoritë e OSM-së dhe Overture-s** vendosin vetëm për cilin profil
  gjykohet firma, jo gjykimin (rregulli i 03.09).
- **sentence-transformers** e krahason tekstin e faqes me përshkrimin e
  profilit. Jep "jo" pa AI vetëm nën një prag. Pragu matet te zona 30 me
  gjykimet e vjetra: nën të mund të bien më së shumti 1 % e firmave që
  zinxhiri i vjetër i gjykoi "po". Mbi prag, firma shkon te AI-ja.
- **Shkalla 1 s'thotë kurrë "po".** "Po"-ja vjen vetëm nga AI-ja ose nga
  gjykimi i vjetër. Përjashtimet (softueri i vet, partnerët e produkteve,
  siguria, automatizimi) duan leximin e faqes, sipas rregullave të 31.08
  dhe 03.09.
- **Modeli** [supozim]: `paraphrase-multilingual-MiniLM-L12-v2`. E di
  gjermanishten, është rreth 470 MB dhe ka licencë Apache 2.0. Zgjedhja e
  fundit bëhet pas matjes te zona 30.

**V8. AI-ja (Claude Haiku 5.5) për të pasigurtat.** [rekomandim]

- Pyetja e profilit merret nga tabela (V5), me shënimin për softuerin si
  te zinxhiri i vjetër. Kontrolli i automatizimit bëhet vetëm për firmat
  me "po", po ashtu si atje.
- Përgjigja ruhet. E njëjta firmë s'pyetet dy herë për të njëjtin profil
  dhe version.
- Përgjigja e palexueshme ose e pasigurt ruhet si "e pasigurt", pra mbetet
  jashtë listave ("kur s'është e qartë, jo").
- **Kush gjykohet:** firmat pa gjykim për profilin në versionin e tanishëm,
  pra firmat e reja dhe ato të vjetra që s'u gjykuan kurrë. Gjykimet e
  vjetra mbeten. Rigjykimi i tyre bëhet vetëm me fjalën e Dafinës, si
  version i ri.
- **Si te faza 4:**
  - `--dry-run` numëron firmat dhe koston;
  - vrapimi kërkon `--budget-usd` dhe fjalën e Dafinës, çdo herë;
  - testet punojnë me një AI të shpikur.
- **Kostoja** [supozim]: rreth 0,001–0,002 $ për firmë, me të dyja
  pyetjet.

**V9. Prova e parë, te zona 30 (te Mac-u).** [rekomandim]

- Bashkimet automatike dalin të listuara firmë për firmë me `--dry-run`,
  para se të shkruhen.
- Pragu i sentence-transformers matet falas, mbi gjykimet e vjetra.
- Një mostër prej 200 firmash me gjykim të vjetër gjykohet prapë nga
  AI-ja: rreth 0,30 $, me fjalën e Dafinës. Kështu shihet a gjykon rruga e
  re si e vjetra.
  - Nëse gjykon njësoj te të paktën 90 % e firmave, vazhdohet me firmat e
    reja.
  - Nëse jo, dallimet shihen firmë për firmë para se të vazhdohet.

**Rregull, jo vendim** [rekomandim]: "gati për fushatë" (për fazën 7) do
të thotë profili "po" në versionin më të ri, dhe kontrolli i automatizimit
"po". Pa gjykim, firma mbetet jashtë. Firma e bashkuar numërohet si pjesë
e firmës kryesore. Kur gjykimet e tyre s'pajtohen, i liston raporti.

## Hapat, secili me provën e vet

1. **Paketat dhe skema.**
   - Splink, sentence-transformers, `torch` dhe modeli. Kontrollohet që
     kanë paketa për Python 3.14 te Mac-u dhe te Linux-i.
   - Një hap migrimi: tabela `industry_profile`, dhe lloji "home" te
     `page`.
   - *Prova:* migrimi shkon para dhe prapa. Testet e skemës.
2. **Profilet** (V5).
   - Versioni 1 kopjohet nga zinxhiri i vjetër.
   - *Prova:* testi e krahason kopjen me tekstin e vjetër, fjalë për
     fjalë.
3. **Faqja kryesore** (V6).
   - Vendi i saj ruhet te leximi i Common Crawl-it.
   - Merret nga arkivi, dhe live për ato që arkivi s'i ka. Ripërdoren
     veglat e fazës 4.
   - *Prova:* arkiv i shpikur dhe server i vogël lokal. Asnjë faqe e
     vërtetë s'vizitohet nga testet.
4. **Krijimi i firmave** (V1, V2).
   - *Prova:*
     - vrapimi i dytë s'ndryshon asgjë;
     - një domain që ka firmë s'merr firmë të re;
     - asnjë `firma_uid` ekzistues s'ndryshon;
     - formula e uid-it jep të njëjtin uid si `pipeline/stamm_db.py`.
5. **Bashkimi automatik dhe zhbërja** (V3).
   - *Prova:*
     - dy KG me të njëjtin Komplementär s'bashkohen;
     - kryesore mbetet firma më e vjetër;
     - zhbërja e kthen bazën siç ishte (kontrolli para dhe pas);
     - asnjë rresht s'zhvendoset.
6. **Propozimet** (V4): emri + kodi postar, dhe Splink. Konfirmimi dhe
   refuzimi me komandë.
   - *Prova:*
     - çifte të shpikura firmash;
     - asgjë s'bashkohet pa konfirmim;
     - propozimi i refuzuar s'del më.
7. **Shkalla 1** (V7), dhe vegla që mat pragun.
   - *Prova:*
     - rregullat e forta japin të njëjtën përgjigje si zinxhiri i vjetër,
       me rastet e testeve të tij;
     - shkalla 1 s'thotë kurrë "po";
     - testet me një model të shpikur.
8. **AI-ja** (V8).
   - *Prova:* teste me AI të shpikur:
     - AI-ja s'pyetet kur shkalla 1 thotë "jo", as kur firma është gjykuar
       më parë;
     - buxheti e ndal vrapimin;
     - përgjigja e palexueshme del "e pasigurt";
     - automatizimi kontrollohet vetëm te "po"-të.
9. **Komanda dhe raporti:** `werkzeuge/lead-engine-companies.py`.
   - Nënkomandat: `home`, `create`, `merge`, `proposals`, `confirm`,
     `reject`, `undo`, `classify`, `compare`.
   - Me `--dry-run`, `--minutes` dhe `--again`. Kopja ruajtëse dhe
     kontrolli para e pas, si te fazat 3 dhe 4.
10. **Vrapimi i vërtetë te Mac-u** (V9).
    - Pas vrapimeve të fazave 3 dhe 4, së pari zona 30.
    - Raporti shkruhet te `docs/lead-engine-faza5-raport.md`.
11. **Mbyllja.** Vrapon gjithë suita e testeve dhe përditësohet
    `project-context.md`.

## Çka s'bëhet

- Asnjë thirrje me pagesë pa fjalën e Dafinës. AI-ja numërohet para çdo
  vrapimi.
- Asnjë vizitë live pa fjalën e saj.
- Asnjë bashkim me emër ose me Splink pa njeriun. Asgjë s'fshihet.
- Asnjë email s'ndërtohet, s'kontrollohet dhe s'dërgohet (fazat 6 dhe 8).
- Zinxhiri i vjetër s'preket: as `stamm.db`, as `master.db`, as
  `pipeline/`. Prej tij vetëm lexohen tekstet e profileve.
- Google Places s'thirret.

## Ku punohet

- **Këtu (Windows): kodi dhe testet**, me të dhëna të shpikura.
- **Te Mac-u: vrapimet e vërteta** (hapi 10), pas commit-it dhe push-it.
  Para tyre duhen vrapimet e fazave 3 dhe 4, sepse ato japin
  Impressum-et dhe vendet në arkiv.

## Kosto, koha, rreziqet

- **Kosto:**
  - arkivi dhe faqet live: 0;
  - Splink dhe sentence-transformers punojnë në makinë: 0;
  - AI-ja: rreth 0,001–0,002 $ për firmë [supozim], e numëruar para çdo
    vrapimi dhe vetëm me fjalën e Dafinës.
- **Disku:** `torch` dhe modeli rreth 1–2 GB [supozim]. Faqet kryesore
  rreth 20–40 KB të ngjeshura secila [supozim].
- **Koha:** ndërtimi rreth 6–8 ditë pune [supozim]. Faqet kryesore nga
  arkivi merren një në sekondë.
- **Rreziqet:**
  - Bashkimi i gabuar. Rasti i KG-së me regjistrin e Komplementärit e
    ndalon V3; çdo bashkim zhbëhet.
  - Pragu i gabuar i sentence-transformers. Ai jep vetëm "jo", dhe matet
    para përdorimit.
  - AI-ja e re mund të gjykojë ndryshe nga e vjetra. Kjo matet te V9.
  - `torch` mund të mos ketë ende paketë për Python 3.14 [supozim].
    Kontrollohet te hapi 1. Nëse s'ka, e them para se të vazhdoj.
    *(21.12: ka. Shih "Çka u ndërtua".)*
  - Firma të bashkuara me gjykime që s'pajtohen. I liston raporti.

## Skedarët e rinj (të planifikuar)

- Një hap migrimi: `industry_profile` dhe faqja "home".
- `lead_engine/profiles.py`: profilet dhe versioni 1.
- `lead_engine/companies.py`: krijimi i firmave nga kandidatët.
- `lead_engine/merge.py`: bashkimi automatik dhe zhbërja.
- `lead_engine/merge_proposals.py`: emri + kodi postar, dhe Splink.
- `lead_engine/classify.py`: shkalla 1, me sentence-transformers.
- `lead_engine/classify_ai.py`: AI-ja për të pasigurtat dhe
  automatizimin.
- `lead_engine/companies_command.py` dhe
  `werkzeuge/lead-engine-companies.py`: komanda.
- Ndryshime të vogla te `lead_engine/discovery_cc.py` (vendi i faqes
  kryesore) dhe te veglat e faqeve të fazës 4 (lloji "home").
- Testet e tyre te `tests/`.
- `requirements-lead-engine.txt`: Splink, sentence-transformers, `torch`.
  *(21.12: sentence-transformers dhe `torch` shkuan te një listë e veçantë,
  `requirements-lead-engine-ml.txt`. Shih poshtë.)*

## Çka u ndërtua (21.12.2026, në Windows)

Çdo pjesë është provuar me teste me të dhëna të shpikura. S'u pagua
asgjë, s'u vizitua asnjë faqe e vërtetë, dhe s'u bë asnjë commit.

| Pjesa | Skedari | Testet |
|---|---|---|
| Profilet, versioni 1 (V5) | `lead_engine/profiles.py` | 9 |
| Krijimi i firmave (V1, V2) | `lead_engine/companies.py` | 19 |
| Bashkimi automatik dhe zhbërja (V3) | `lead_engine/merge.py` | 31 |
| Propozimet: emri + kodi postar, Splink (V4) | `lead_engine/merge_proposals.py` | 14 |
| Faqja kryesore: arkivi dhe live (V6) | `lead_engine/home_pages.py` | 8 |
| Gjykimi: rregullat, shkalla 1, AI-ja, matja (V7, V8, V9) | `lead_engine/classify.py`, `lead_engine/classify_ai.py` | 45 |
| Komanda | `lead_engine/companies_command.py`, `werkzeuge/lead-engine-companies.py` | 8 |

Gjithsej 134 teste të reja, dhe të gjitha kalojnë.

Të tjera:

- **Hapi i migrimit** `7e5a91c0d4f2`: tabela `industry_profile`, dhe lloji
  "home" te `page` dhe te `crawl_job`.
- **Ndryshime të vogla te veglat e fazave 3 dhe 4:**
  - Common Crawl-i ruan edhe vendin e faqes kryesore;
  - faqet e Impressum-it dhe faqja kryesore s'përzihen;
  - vizita live mund të marrë vetëm faqen kryesore.
- **Paketat:**
  - `requirements-lead-engine.txt` merr Splink 5.0.0, me pyarrow 26.0.1
    dhe sqlglot 30.41.0. Këto hyjnë edhe në imazhin e Docker-it.
  - `requirements-lead-engine-ml.txt` është listë e re, me
    sentence-transformers 6.3.0 dhe `torch` 2.16.0. Instalohet vetëm te
    makina që gjykon (Mac-u), jo në imazh. Në Linux, `torch` merret nga
    indeksi CPU, që të mos shkarkohen disa GB për kartat grafike.
  - Të gjitha kanë paketa për Python 3.14 te Mac-u (arm64) dhe te Linux-i
    (x86_64). Po ashtu edhe paketat që i tërheqin (tokenizers,
    safetensors, scikit-learn, scipy). U kontrollua te PyPI më 21.12.

**Tri gjëra që i ndreqa gjatë ndërtimit** [provuar]:

- **Faqet kryesore për matjen.** Hapi `home` e merrte faqen kryesore vetëm
  për firmat që presin gjykim. Por matja e pragut dhe krahasimi me AI-në
  (V9) punojnë mbi firmat që i gjykoi zinxhiri i vjetër, dhe ato s'presin
  gjykim. Pa faqet e tyre, të dyja do të dilnin bosh te Mac-u.
  - Tash `home` ua merr faqen edhe atyre, nga arkivi. Raporti i numëron
    veç: `for_judging` dhe `for_measuring`.
  - Faqet e tyre s'gjykohen prapë: vetëm maten.
  - Vizita live mbetet vetëm për firmat që presin gjykim.
- **Zona pa firma.** Kur një zonë s'kishte asnjë firmë, matja dhe
  krahasimi merrnin gjykimet e të gjitha zonave. Kështu `compare --zone`
  mund ta pyeste AI-në për firma jashtë zonës. Tash s'marrin asgjë, dhe e
  ruan një test.
- **Zona pa kode postare.** Nëse lista e kodeve të një zone është e
  zbrazët (p.sh. skedari ka vetëm komente), `--zone` vlente si "të gjitha
  zonat". Tash komanda e refuzon një zonë të tillë, para se të lexojë
  diçka. Ndreqja është te `_codes` e komandës së fazës 4, prandaj i mbron
  edhe komandat e Impressum-it. Edhe funksionet e fazës 5 e lexojnë tash
  zonën e zbrazët si "asnjë firmë". E ruajnë testet.

**Testet në Windows (21.12)** [provuar]:

- Testet e Lead Engine-it: 943 kaluan, 3 u kapërcyen dhe 3 dështuan.
  - Të tri rëniet ndodhin vetëm në Windows, dhe s'kanë lidhje me fazën 5.
    Këta skedarë s'u prekën.
  - Dy prej tyre presin lejen "vetëm pronari lexon" (0o600), që Windows-i
    s'e njeh: `test_lead_engine_backup.py` dhe
    `test_lead_engine_history_import_db.py`.
  - I treti pret adresën te teksti i gabimit kur baza s'përgjigjet, kurse
    Windows-i shkruan "timeout": `test_lead_engine_api.py`.
  - Të kapërcyerit: libpostal (vetëm te Mac-u dhe në Docker), shtesa
    httpfs e DuckDB-së, dhe leja "vetëm pronari" e Windows-it.
- `tests/test_lead_engine_jobs.py` s'lexohet në Windows, sepse sinjali
  `SIGKILL` s'ekziston aty. E nisa me një zëvendësim të përkohshëm, pa e
  ndryshuar skedarin, dhe kaluan 25 nga 28. Tre që mbetën e vrasin
  procesin me forcë, gjë që punon vetëm te Mac-u dhe Linux-i. Ky skedar
  e provon `run_job`-in, mbi të cilin rri tërë faza 5.
- Pjesa tjetër e suitës: 1.970 kaluan, 457 u kapërcyen dhe 47 dështuan.
  - Rëniet janë në 13 skedarë të zinxhirit të vjetër, që s'e përdorin
    Lead Engine-in.
  - Arsyet janë po ato të fazave 3 dhe 4: mungojnë listat e kodeve
    postare dhe të dhënat e vrapimeve (`laeufe/` s'është në git),
    mungon `os.WNOHANG`, dhe `bash` i Windows-it dështon.
- **Suita e plotë:** 2.913 kaluan, 460 u kapërcyen, 50 dështuan, dhe 1
  skedar s'u lexua (`test_lead_engine_jobs.py`).
  - Te faza 4 ishin 51 rënie. E 51-ta ishte testi i ndryshueshëm i
    `listen-pruefung.py`, dhe këtë herë kaloi.
  - Te Mac-u suita duhet të dalë pa rënie.

**Çka s'u provua këtu, dhe provohet te Mac-u:**

- Modeli i vërtetë i sentence-transformers. Testet përdorin një model të
  shpikur. Provohet me `measure`.
- Peshat e Splink-ut mbi firma të vërteta. Provohen me
  `proposals --dry-run`.
- AI-ja e vërtetë. Vetëm me fjalën e Dafinës, së pari te `compare`.
- Leximi i vërtetë i arkivit dhe faqet live.

## Radha te Mac-u

Komandat nisen nga dosja e projektit. Te shembujt, `...` do të thotë
`.venv/bin/python werkzeuge/lead-engine-companies.py`. Raportet shkojnë te
`laeufe/lead-engine/phase5/`, të lexueshme vetëm nga pronari.

1. **Përgatitja** (falas):
   - `git pull`, pasi Dafina ta bëjë commit-in dhe push-in e fazës 5;
   - `.venv/bin/python -m pip install -r requirements-lead-engine.txt`
     (Splink);
   - `.venv/bin/python -m pip install -r requirements-lead-engine-ml.txt`
     (sentence-transformers dhe `torch`, rreth 1–2 GB [supozim]). Modeli
     (rreth 470 MB) shkarkohet vetë herën e parë që përdoret;
   - skema: `.venv/bin/python -m lead_engine.migrate upgrade` (shton
     `industry_profile` dhe llojin "home"). Pa `upgrade` komanda vetëm e
     tregon gjendjen e skemës.
2. **Fazat 3 dhe 4 para kësaj.** Leximi i Common Crawl-it te faza 3 duhet
   të niset **me këtë kod**, sepse vetëm ky e ruan vendin e faqes
   kryesore. Nëse është nisur para këtij kodi, më thuaj para se të
   vazhdosh: atëherë duhet një lexim i dytë.
3. **Profilet** (falas): `... profiles`.
4. **Firmat** (falas):
   - `... create --zone 30 --dry-run` tregon sa firma krijohen;
   - pastaj `... create --zone 30`;
   - me `--again` shihet që vrapimi i dytë s'ndryshon asgjë.
5. **Bashkimet** (falas):
   - `... merge --dry-run` i liston firmë për firmë, dhe Dafina i shikon;
   - pastaj `... merge`;
   - çdo bashkim zhbëhet me `... undo <nr> --by <emri> --reason <pse>`.
6. **Propozimet** (falas):
   - `... proposals --dry-run`, pastaj `... proposals`;
   - `... waiting` i tregon ata që presin;
   - njeriu vendos me `... confirm <nr> --by <emri>` ose
     `... reject <nr> --by <emri>`.
7. **Faqet kryesore nga arkivi** (falas, një faqe në sekondë):
   `... home --zone 30 --dry-run`, pastaj `... home --zone 30`. Merren
   edhe faqet e firmave që i gjykoi zinxhiri i vjetër, sepse hapat 9 dhe
   10 i duan.
8. **Faqet live — vetëm me fjalën e Dafinës:**
   `... home --zone 30 --live --dry-run`, pastaj pa `--dry-run`. Emri që e
   shohin faqet vendoset si te faza 4 (`LEAD_ENGINE_CRAWL_USER_AGENT`).
   Vizitohen vetëm firmat që presin gjykim.
9. **Matja e pragut** (falas, modeli punon në Mac): `... measure --zone 30`.
   - Për çdo profil duhen të paktën 100 "po" të vjetra me faqe. Nëse zona
     30 s'i ka, pragu s'del. Atëherë mund të matet në më shumë zona:
     `... home` dhe `... measure` pa `--zone`.
   - Pragu vendoset vetëm me fjalën e Dafinës:
     `... threshold it --value <pragu> --note "<ku dhe si u mat>"`.
   - Pa prag, shkalla 1 s'e përdor modelin fare, dhe të gjitha firmat e
     pasigurta shkojnë te AI-ja. Kushton më shumë, por s'gabon më shumë.
10. **Krahasimi me AI-në — vetëm me fjalën e Dafinës:**
    - `... compare --zone 30 --dry-run` tregon koston (për 200 firma rreth
      0,30 $ [supozim]);
    - pastaj `... compare --zone 30 --budget-usd <shuma>`;
    - nëse AI-ja gjykon si zinxhiri i vjetër te të paktën 90 % e firmave,
      vazhdohet. Nëse jo, dallimet shihen firmë për firmë te raporti.
11. **Gjykimi — vetëm me fjalën e Dafinës:**
    - `... classify --zone 30 --dry-run` tregon sa pyetje shkojnë te
      AI-ja dhe sa kushtojnë më së shumti;
    - pastaj `... classify --zone 30 --budget-usd <shuma>`. Çelësi merret
      nga `ANTHROPIC_API_KEY` te `.env`.
12. **Prova e dytë:** `create`, `home` dhe `classify` edhe një herë, me
    `--again`. S'duhet të ndryshojë asgjë, dhe AI-ja s'pyetet prapë.
13. **Raporti:** numrat shkruhen te `docs/lead-engine-faza5-raport.md`.

Komanda kthen 0 kur mbaron, 2 kur s'ka mbaruar ende (niset prapë), dhe 1
kur refuzon ose kur ka ndryshuar diçka që vrapimi s'guxon ta prekë.
