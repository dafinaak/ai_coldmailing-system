# Plani i fazës 4: Impressum-i dhe drejtuesit (21.12.2026)

> **Gjendja: miratuar nga Dafina më 21.12.2026** ("po vazhdo"), me
> rekomandimet V1–V10 siç janë. **Kodi është gati (21.12, Windows)**;
> vrapimet e vërteta (hapi 9) presin Mac-un. Shih "Çka u ndërtua" dhe
> "Hapi 9 te Mac-u" në fund.
> Kjo është faza 4 e planit `docs/lead-engine-platform-plan-2026-12-15.md`
> (pjesët 4.3–4.6 dhe pjesa 14 "Phase 4"). Shenjat janë si te fazat e
> mëparshme: **[provuar]**, **[nga dokumenti]**, **[supozim]**,
> **[rekomandim]**.

## Ku jemi në tërë planin

Plani i platformës ka **9 faza**.

| Faza | Çka bën | Gjendja |
|---|---|---|
| 1 | Baza, Docker, punët në sfond, kopjet ruajtëse | e kryer (15.12), lokalisht. Serveri me qira pret vendimin. |
| 2 | Të dhënat e vjetra te baza e re | e kryer (16.12) |
| 3 | Indeksi i firmave: Common Crawl, OSM, Overture | kodi gati (20.12); vrapimet e vërteta presin Mac-un |
| **4** | **Impressum-i: të dhënat e firmës dhe drejtuesit** | **ky plan**: kodi gati (21.12); vrapimet e vërteta presin Mac-un |
| 5 | Bashkimi i firmave dhe gjykimi i profilit | |
| 6 | Motori i email-it: formati, kontrolli i kutisë | |
| 7 | Kërkimi dhe ndërfaqja për ekipin | |
| 8 | Instantly dhe kthimi i rezultateve | |
| 9 | Përditësimi mujor dhe puna e rregullt | |

## Çka kuptova (për ta konfirmuar)

**Qëllimi**, sipas planit [nga dokumenti]: të lexohet faqja Impressum e
çdo firme dhe të nxirren:

- të dhënat e firmës: emri ligjor, forma juridike, gjykata dhe numri i
  regjistrit, adresa, telefoni, email-at e publikuar;
- drejtuesit, secili veç, me rolin.

Faqja merret nga arkivi i Common Crawl-it. Faqja live vizitohet vetëm kur
arkivi s'e ka. AI (Claude Haiku) thirret vetëm kur rregullat s'e zgjidhin
faqen.

Plani e quan fazën të kryer kur [nga dokumenti]:

- çdo fushë e nxjerrë ka burimin: faqen, datën dhe mënyrën;
- personat ruhen veç e veç, dhe një firmë mund të ketë disa drejtues;
- rezultatet e pasigurta shënohen si të pasigurta;
- AI s'thirret pa nevojë.

Kjo fazë s'bën: bashkimin e firmave dhe gjykimin e profilit (faza 5),
ndërtimin dhe kontrollin e email-ave (faza 6), dërgimin (faza 8).

**Rregullat që vlejnë tashmë** (`AGENTS.md`):

- Merren vetëm drejtuesit në krye (rregulli i 26.11.2026): Inhaber,
  Mitinhaber, Geschäftsführer, geschäftsführende Gesellschafter,
  "vertreten durch", CEO, Managing Director, Vorstand, Geschäftsleitung,
  Gründer, Gesellschafter të një GbR, Partner të një
  Partnerschaftsgesellschaft.
- Te firma me një person, pronari i faqes merret si Inhaber, edhe pa këtë
  fjalë.
- S'merren Prokuristët (as te Lead Engine, Dafina 15.12), Aufsichtsrat-i,
  "Verantwortlich für den Inhalt" te firmat me formë juridike, përgjegjësi
  i privatësisë, webdizajni, fotografët, personat e kontaktit, support-i
  dhe shitja. Emrat e parë të shkurtuar ("G. Hellberg") s'merren.
- Faqet e Impressum-it ruhen te Lead Engine, që të mund të lexohen prapë pa
  u vizituar (Dafina 15.12).
- Kodi postar i Impressum-it vlen si burim "Impressum" për zonat. Firmat
  që hyjnë në zonë vetëm me të dalin veç në raport.

## Çka kemi tashmë [provuar]

- **Faza 3** ruan për çdo domain `.de` ku rri faqja Impressum dhe Kontakt
  në arkiv: skedarin, vendin dhe gjatësinë. Në tre muaj, 1.177.997
  domain-e kanë faqe Impressum. Te firmat e zonës 30, arkivi e ka
  Impressum-in për 44 %.
- **Leximi i një faqeje nga arkivi** (`lead_engine/warc.py`) zgjat 0,31
  sekonda. Common Crawl bllokon kur pyetet shpejt. Pa refuzim kaluan rreth
  1,5–2 kërkesa në sekondë. Me një faqe në sekondë, të gjitha faqet
  zgjasin rreth 14 ditë [supozim, nga faza 0].
- **Zinxhiri i vjetër** (`pipeline/sources/impressum.py`):
  - leximi live: adresat e zakonshme, pastaj lidhja "Impressum" te faqja
    kryesore, pastaj Chrome për faqet me JavaScript;
  - udhëzimi për AI (`SYSTEM_AUFTRAG`) me rregullin e 26.11;
  - rastet e vështira, me teste (`tests/test_impressum.py`): kundri që
    quhet "Geschäftsführer" te vlerësimet, emri i firmës në vend të
    personit, emri i parë i shkurtuar.
- **Radha e roleve** (`pipeline/decision_maker.py`): Inhaber, CEO,
  Geschäftsführer, Gründer, të tjerët.
- **Skema e bazës** (faza 1) i ka tabelat:
  - `company`: emri ligjor, forma, gjykata dhe numri i regjistrit,
    adresa, telefoni. Faza 2 mbushi domain-in, faqen, emrin, adresën dhe
    telefonin. Fushat ligjore janë bosh.
  - `person`: roli, grupi i rolit, faqja ku u gjet, `first_seen`,
    `last_seen` dhe `left_flag` ("ndoshta iku"). Vetë baza e refuzon
    Prokuristin.
  - `email`: personal ose i përgjithshëm, "i publikuar", me statusin
    "i pakontrolluar".
  - `crawl_job`: faqet live që presin.
- **Një drejtues ruhet vetëm te një firmë.** `person.firma_uid` s'mund të
  jetë bosh. Faza 3 s'krijon firma (V6 e saj), prandaj duhet V2 më poshtë.
- **CompanyScout** (`~/Downloads/companyscout-main.zip`), lexuar vetëm si
  tekst, pa u nisur:
  - `crawler.py`: Scrapy, me radhën e faqeve (Impressum, Kontakt, ekipi
    ...) dhe `robots.txt`;
  - `extraction.py` dhe `decision_makers.py`, rreth 135 KB rregulla:
    forma juridike, "Vertreten durch", rolet, telefonat, dallimi i
    webdizajnerit dhe i përgjegjësit të privatësisë, numrat privatë;
  - rolet e tyre janë më të gjera se rregulli ynë: marrin edhe shefat e
    departamenteve (shitja, IT, marketingu).
- **Paketat** (PyPI, 21.12):
  - spaCy, Scrapy dhe Playwright kanë paketa gati për Python 3.14 në Mac,
    Linux dhe Windows;
  - libpostal s'ka paketë gati. Ndërtohet nga kodi burimor, me rreth 2 GB
    të dhëna [supozim për madhësinë]. Në Windows praktikisht s'ndërtohet.

## Vendimet që duhen, me rekomandimin tim

Plani ndërtohet sipas rekomandimeve, përveç aty ku Dafina thotë tjetër.

**V1. Cilat domain-e lexohen tani.**

- (a) Të gjitha 1,18 milionë faqet Impressum të arkivit, rreth 14 ditë.
- (b) Vetëm ato që na duhen tani: 45.304 firmat e vjetra dhe kandidatët e
  OSM-së dhe Overture-s me kategori të profileve.
- (c) (b) tani, (a) bashkë me fazën 5.

[rekomandim] (c). Me (b) zinxhiri provohet shpejt mbi firma që i njohim,
dhe krahasohet me zinxhirin e vjetër. Faqet e të gjitha domain-eve kanë
kuptim vetëm bashkë me gjykimin e profilit (faza 5). Pa të s'dihet cilat
nga 2,5 milionë domain-et janë firma IT. Edhe faqja kryesore e këtyre
domain-eve, që i duhet gjykimit të profilit, vendoset te plani i fazës 5.

**V2. Ku ruhet çka nxirret, kur domain-i s'është ende firmë.**

- (a) Faza 4 krijon firmë për çdo Impressum që tregon firmë gjermane.
- (b) Çdo lexim ruhet si burim `impressum` te `source_record`: fushat,
  personat, email-at, mënyra dhe provat, me kodin postar të Impressum-it.
  Te firmat që ekzistojnë (45.304), personat dhe fushat shkruhen edhe te
  tabelat e tyre. Firmat e reja krijohen te faza 5, vetëm kur kalojnë
  profilin.

[rekomandim] (b). Kështu e thotë edhe V6 e fazës 3, dhe baza s'mbushet me
qindra mijëra firma që s'na interesojnë. Lidhja me firmën bëhet si te faza
3: vetëm me një firmë aktive me të njëjtin domain.

**V3. Ruajtja e faqeve.** `AGENTS.md` (15.12) kërkon që faqet të ruhen.

[rekomandim] Ruhet HTML-ja e plotë, e ngjeshur, te një tabelë e re
`page`, me adresën, burimin (arkivi ose live), datën dhe statusin. Rregullat
e lexojnë edhe strukturën (tabelat, lidhjet `mailto:` dhe `tel:`), dhe çdo
rregull i ri provohet pa e vizituar faqen prapë. Për V1(b), rreth 1 GB
[supozim: rreth 15 KB për faqe të ngjeshur].

**V4. Faqja live.**

[rekomandim] Arkivi i pari. Faqja live vizitohet vetëm për domain-et e V1
që arkivi s'i ka, me rregullat e planit:

- një kërkesë njëherësh për çdo server, me pushim;
- `robots.txt` respektohet, dhe emri i veglës del i qartë;
- Playwright vetëm kur faqja s'ka tekst pa JavaScript.

Vrapimi i parë live është i vogël (zona 30) dhe nis me fjalën e Dafinës.

**V5. libpostal.** U vendos më 15.12 që të gjitha mjetet e planit hyjnë.

[rekomandim] Hyn, po punon vetëm te Mac-u dhe në Docker, ku ndërtohet një
herë. Në Windows testet e tij kapërcehen. Rregullat për adresat gjermane
punojnë të parat ("Rruga Nr, PLZ Qyteti"). libpostal pyetet vetëm kur
rregullat s'e ndajnë adresën.

**V6. AI (Claude Haiku).**

[rekomandim] AI vetëm për faqet që rregullat dhe spaCy s'i zgjidhin, me
udhëzimin e vjetër (`SYSTEM_AUFTRAG`). Para çdo vrapimi numërohet sa faqe
shkojnë te AI dhe sa kushtojnë. Çdo vrapim me AI pret fjalën e Dafinës.
Testet punojnë me një AI të shpikur.

**V7. Email-at e publikuar në Impressum.**

[rekomandim] Ruhen të gjithë, të ndarë:

- adresa që i takon qartë një drejtuesi (p.sh. emri.mbiemri@) bëhet
  personale, e lidhur me të;
- `info@`, `kontakt@` e të ngjashmet mbeten "të përgjithshme": kontakt i
  firmës, kurrë adresë e një personi;
- të gjitha mbeten "të pakontrolluara". Kontrolli i kutisë është faza 6,
  dhe pa kontroll s'dërgohet asgjë.

Telefoni i firmës ruhet. Numrat e shënuar "privat" s'merren.

**V8. Kur Impressum-i thotë tjetër nga të dhënat e vjetra.**

[rekomandim]

- Fushat ligjore (emri ligjor, forma, regjistri) merren nga Impressum-i
  më i ri.
- Adresa dhe telefoni mbushen vetëm kur janë bosh, sepse adresa e
  Impressum-it shpesh është selia (`AGENTS.md`, 15.12).
- Vlera e Impressum-it ruhet gjithmonë te rreshti i tij, me faqen dhe
  datën, që të shihet nga erdhi.

**V9. Kodi i CompanyScout-it.**

- (a) Merret si është dhe përshtatet te rolet tona.
- (b) Nxjerrja shkruhet nga ne, sipas rregullit tonë. Nga CompanyScout
  merren shprehjet që punojnë dhe rastet e testeve.

[rekomandim] (b). Kodi i tyre është i dendur dhe i ndërtuar për rolet e
tyre, të cilat ne s'i duam. Crawler-i me Scrapy ripërdoret: radha e
faqeve, `robots.txt`, një kërkesë për server. Çdo rresht i marrë lexohet
dhe provohet nga ne. Asgjë s'niset nga zip-i ashtu siç është.

**V10. Faqet e ekipit ("Team", "Über uns", "Management").**

[rekomandim] Jo në këtë fazë. Ligji e detyron firmën me formë juridike ta
shkruajë drejtuesin në Impressum, dhe ne marrim vetëm drejtuesit në krye.
Te zona 30 matet sa firma s'kanë asnjë drejtues në Impressum. Nëse janë
shumë, faqet e ekipit shtohen më vonë.

**Rregull, jo vendim** [rekomandim]: askush s'fshihet. Shenja "ndoshta
iku" (`left_flag`) vihet vetëm kur Impressum-i më i ri i firmës s'e ka më
personin që e kishte një Impressum më i vjetër. Personat nga të dhënat e
vjetra s'marrin shenjë vetëm pse mungojnë, sepse shumë prej tyre erdhën nga
Dropcontact-i, jo nga faqja.

## Hapat, secili me provën e vet

1. **Ruajtja e faqeve** (V3): tabela `page`, me një hap migrimi.
   - *Prova:* faqja ruhet një herë. E njëjta faqe e lexuar prapë s'shton
     rresht. Faqja e ngjeshur kthehet bajt për bajt.

2. **Leximi nga arkivi.**
   - Për çdo domain të V1, faqja Impressum (ose Kontakt) lexohet nga
     vendi që e ruajti faza 3.
   - Punë me hapa që vazhdon pas ndërprerjes. Një faqe në sekondë, dhe
     ndalet vetë pas tri refuzimeve, si veglat e fazës 0.
   - *Prova:* teste me një arkiv të shpikur (faqe 200, 404, ridrejtim,
     faqe e prerë, refuzime "403" dhe "503").

3. **Leximi live** (V4).
   - Scrapy, me rregullat e V4. Playwright vetëm për faqet pa tekst.
   - Çdo faqe që pret rri te `crawl_job`.
   - *Prova:* teste me një server të vogël lokal. Asnjë faqe e vërtetë s'
     vizitohet nga testet.

4. **Nxjerrja me rregulla.**
   - Forma juridike, gjykata dhe numri i regjistrit, adresa, kodi postar,
     telefoni, email-at.
   - Drejtuesit sipas rregullit të 26.11, me radhën e roleve të
     `pipeline/decision_maker.py`.
   - Çdo vlerë mban rreshtin e faqes nga u mor.
   - *Prova:* faqe të shpikura për çdo rast të rregullit:
     - GmbH me Geschäftsführer; GmbH & Co. KG (merret drejtuesi i
       Verwaltungs-GmbH);
     - firmë me një person pa fjalën "Inhaber"; "e.K.";
     - "Verantwortlich für den Inhalt" te një GmbH (s'merret) dhe te firma
       me një person (merret);
     - Prokurist, Aufsichtsrat, privatësia, webdizajni (s'merren);
     - kundri te vlerësimet; emri i firmës në vend të personit; emri i
       parë i shkurtuar (s'merren);
     - GbR, Partnerschaftsgesellschaft, Vorstand i një AG (merren).

5. **spaCy dhe libpostal** (V5).
   - spaCy e konfirmon që emri është person, dhe gjen emrat kur faqja s'ka
     rresht të qartë me rolin.
   - libpostal vetëm për adresat që rregullat s'i ndajnë.
   - *Prova:* teste me emra dhe adresa të shpikura. libpostal provohet te
     Mac-u ose në Docker.

6. **AI vetëm për të pasigurtat** (V6).
   - Faqja shkon te AI vetëm kur rregullat s'gjejnë asnjë drejtues të
     sigurt, ose kur faqja ka disa firma.
   - Rezultati i AI-së kalon nëpër të njëjtat kontrolle si rregullat
     (person, jo firmë; emër i plotë; rol i lejuar).
   - *Prova:* teste me AI të shpikur. Testi numëron që AI s'thirret kur
     rregullat mjaftojnë.

7. **Shkrimi te baza** (V2, V7, V8).
   - Çdo lexim bëhet burim `impressum` te `source_record`, me kodin postar
     të Impressum-it.
   - Te firmat që ekzistojnë: personat (`last_seen`, `left_flag`),
     email-at e publikuar dhe fushat sipas V8.
   - Kontrolli para dhe pas, si te faza 3: çka s'guxon të ndryshojë,
     mbetet njësoj.
   - *Prova:* leximi i dytë s'ndryshon asgjë. Një Impressum më i vjetër s'e
     prek më të riun. Asnjë person s'fshihet. Asnjë Prokurist s'hyn.

8. **Komanda dhe raporti.**
   - `werkzeuge/lead-engine-impressum.py`, me `--dry-run`, `--minutes` dhe
     `--again`, si komanda e fazës 3.
   - Raporti: sa faqe nga arkivi, sa live, sa me drejtues, sa me AI,
     sa të pasigurta.

9. **Vrapimi i vërtetë te Mac-u.**
   - Së pari zona 30: drejtuesit tanë krahasohen me ata të zinxhirit të
     vjetër. Dallimet shpjegohen firmë për firmë.
   - [rekomandim] Pragu: nëse rregullat gjejnë të njëjtin drejtues te të
     paktën 90 % e firmave ku zinxhiri i vjetër gjeti një, AI mbetet vetëm
     për pjesën tjetër. Nëse jo, rregullat ndreqen para se të vazhdohet.
   - Pastaj pjesa tjetër e V1(b).
   - Raporti shkruhet te `docs/lead-engine-faza4-raport.md`.

10. **Mbyllja.** Vrapon gjithë suita e testeve. Përditësohet
    `project-context.md`.

## Çka s'bëhet

- Asnjë thirrje me pagesë pa fjalën e Dafinës. AI numërohet para çdo
  vrapimi.
- Asnjë email s'ndërtohet, s'kontrollohet dhe s'dërgohet (fazat 6 dhe 8).
- Asnjë firmë e re dhe asnjë bashkim (faza 5).
- Zinxhiri i vjetër s'preket: as `pipeline/sources/impressum.py`, as
  `coldmail-postgres`, as serveri.

## Ku punohet

- **Këtu (Windows): kodi dhe testet**, me faqe dhe të dhëna të shpikura.
  libpostal kapërcehet këtu.
- **Te Mac-u: vrapimet e vërteta** (hapi 9), pas commit-it dhe push-it.
  Aty kërkohen edhe faza 3 e vrapuar dhe baza me të dhënat e vjetra.

## Kosto, koha, rreziqet

- **Kosto:** arkivi dhe faqet live 0. AI: vetëm me fjalën e Dafinës, me
  numrat para.
- **Disku:** faqet e V1(b) rreth 1 GB; libpostal rreth 2 GB; modeli i
  spaCy-t dhe Chromium-i i Playwright-it disa qindra MB [supozim].
- **Koha:**
  - ndërtimi: rreth 5–7 ditë pune [supozim];
  - leximi nga arkivi i V1(b): disa orë me një faqe në sekondë; faqet
    live rreth një ditë [supozim; maten te hapi 9].
- **Rreziqet:**
  - Common Crawl bllokon kur shkojmë shpejt. Ritmi i fazës 0 dhe ndalja
    vetvetiu mbeten.
  - Disa faqe live i bllokojnë veglat. Ato mbeten pa Impressum dhe
    numërohen në raport.
  - Rregullat mund të marrin personin e gabuar (webdizajnerin, kundrin).
    Prandaj rastet e vjetra bëhen teste, dhe krahasimi me zinxhirin e
    vjetër bëhet para vrapimit të madh.
  - Të dhënat e drejtuesve janë të dhëna personale, edhe pse janë publike
    me ligj. Ruhen vetëm ato që i kërkon plani, me burimin [supozim: s'e
    ka parë jurist].

## Skedarët e rinj (të planifikuar)

- `lead_engine/pages.py` dhe një hap migrimi: ruajtja e faqeve.
- `lead_engine/impressum_fetch.py`: leximi nga arkivi.
- `lead_engine/live_crawl.py`: Scrapy dhe Playwright.
- `lead_engine/impressum_rules.py`: nxjerrja me rregulla.
- `lead_engine/impressum_nlp.py`: spaCy dhe libpostal.
- `lead_engine/impressum_ai.py`: AI për të pasigurtat.
- `lead_engine/impressum_store.py`: shkrimi te baza.
- `lead_engine/impressum_command.py` dhe
  `werkzeuge/lead-engine-impressum.py`: komanda.
- Testet e tyre te `tests/`.
- `requirements-lead-engine.txt`: spaCy me modelin gjerman, Scrapy,
  Playwright, BeautifulSoup; `postal` (libpostal) vetëm te Mac-u dhe në
  Docker.

## Çka u ndërtua (21.12.2026, Windows)

Hapat 1–8 janë ndërtuar dhe provuar me teste, me faqe dhe emra të shpikur.
S'u lexua asnjë faqe e vërtetë, s'u vizitua asnjë faqe interneti dhe s'u
pyet AI-ja. S'u shkrua asgjë te baza e vërtetë.

| Hapi | Skedari |
|---|---|
| 1. Ruajtja e faqeve | `lead_engine/pages.py`, migrimi `4c1d9e7a2b53` (tabela `page`) |
| 2. Faqet nga arkivi | `lead_engine/impressum_fetch.py` |
| 3. Faqet live | `lead_engine/live_crawl.py`, `lead_engine/live_spider.py` |
| 4. Rregullat | `lead_engine/impressum_rules.py` |
| 5. spaCy dhe libpostal | `lead_engine/impressum_nlp.py` |
| 6. AI për të pasigurtat | `lead_engine/impressum_ai.py` |
| 7. Shkrimi te baza | `lead_engine/impressum_store.py` |
| 8. Komanda | `lead_engine/impressum_command.py`, `werkzeuge/lead-engine-impressum.py` |

**Çka shtova gjatë ndërtimit**, sepse e kërkon besueshmëria:

- **Çdo vrapim që shkruan** e bën kopjen ruajtëse dhe e rikthen një herë
  si provë. Para dhe pas numëron çdo gjë që s'guxon ta prekë, si te faza
  3. Nëse ndryshon diçka, vrapimi del "failed".
- **Faqet live:**
  - një kërkesë njëherësh për çdo faqe interneti, me 1 sekondë pushim;
    `robots.txt` respektohet;
  - çdo faqe interneti që pret shënohet te `crawl_job`. Ajo që s'u
    përgjigj provohet prapë pas një dite, tri herë më së shumti;
  - pa `--zone` komanda refuzon, përveç me `--all`;
  - kur s'përgjigjet asnjë nga së paku 5 faqe, vrapimi ndalet: ndoshta
    makina s'ka internet. Atëherë s'shënohet asnjë faqe si e dështuar;
  - emri që e shohin faqet është `LeadEngine-Impressum/1.0 (reads only
    the Impressum; obeys robots.txt)`. Dafina e vendos emrin dhe kontaktin
    para vizitës së parë (shih hapin 9 më poshtë).
- **spaCy** jep mendimin e dytë për çdo drejtues. Kur sheh firmë ose vend
  aty ku rregullat lexuan emrin e një drejtuesi, faqja del e pasigurt. Te
  firma me një person e gjen pronarin kur rregullat s'e gjejnë. Versioni i
  spaCy-t hyn te çelësi i vrapimit: me version tjetër, faqet lexohen prapë.
- **AI-ja:**
  - pyetet vetëm për faqet e firmave që i kemi, kur rregullat s'gjetën
    drejtues të sigurt ose kur faqja ka disa firma;
  - merr vetëm pjesën ligjore të faqes, pa dizajnin e faqes e fotot. Një
    pjesë ligjore më e gjatë se 20.000 shkronja s'dërgohet fare (s'e
    presim pa u vënë re): mbetet për njeriun;
  - përgjigja kalon nëpër kontrollet e rregullave: faqja duhet ta shkruajë
    emrin, dhe rolin pranë emrit; emri duhet të jetë i plotë, person e jo
    firmë; roli duhet të jetë i një drejtuesi. Kush lexohet nga rregullat
    si Prokurist, Aufsichtsrat ose person kontakti s'bëhet drejtues;
  - përgjigja ruhet e plotë në rreshtin e vet (`...#ai`), pranë rreshtit
    të rregullave, që s'preket. Një faqe s'pyetet kurrë dy herë, as kur
    AI-ja refuzon;
  - vrapimi pa `--budget-usd` refuzon. Ndalet kur buxheti mbaron; me
    buxhet më të madh vazhdon aty ku mbeti;
  - ndalet menjëherë kur API-ja e refuzon çelësin, modelin ose kërkesën,
    dhe kur s'përgjigjet tri herë me radhë;
  - `--dry-run` tregon sa faqe shkojnë te AI-ja dhe sa kushtojnë më së
    shumti, pa pyetur asgjë.
- **Krahasimi i hapit 9** numëron vetëm leximet e rregullave, sepse ai
  vendos sa mbetet për AI-në.

**Çka doli ndryshe nga plani:**

- AI-ja pyetet vetëm për firmat që i kemi. Sipas V2 firma të reja s'ka
  para fazës 5; kandidatët e OSM-së dhe Overture-s pyeten kur të bëhen
  firma.
- Udhëzimi i AI-së (`SYSTEM_AUFTRAG`) merret nga zinxhiri i vjetër kur
  niset hapi, jo si kopje që mund të ndryshojë pa u vënë re. Imazhi Docker
  s'e ka `pipeline/`, prandaj AI-ja punon nga dosja e projektit (te
  Mac-u).
- libpostal s'u instalua këtu (V5); testi i tij kapërcehet në Windows.
  Pa të, adresat i ndajnë vetëm rregullat.
- Modeli i spaCy-t (`de_core_news_md`) u instalua me pip nga faqja e
  versioneve të spaCy-t, sepse `spacy download` dështoi këtu me gabim
  certifikate. Kontrolli i certifikatave s'u fik.
- `requirements-lead-engine.txt` merr BeautifulSoup, lxml, spaCy me
  modelin, Scrapy dhe Playwright. Secila ka versione gati për Python 3.14
  te Mac-u dhe te Linux-i (kontrolluar më 21.12). Imazhi Docker s'u
  rindërtua, dhe shfletuesi i Playwright-it s'është në imazh: vizita live
  punon me `.venv` të makinës.

**Testet:** 241 teste të reja te nëntë skedarë
(`tests/test_lead_engine_impressum_*.py`, `tests/test_lead_engine_pages.py`,
`tests/test_lead_engine_live_*.py`). 240 kaluan; 1 (libpostal i vërtetë)
vlen vetëm te Mac-u ose në Docker. AI-ja e testeve është e shpikur: s'u
pagua asgjë.

Suita e plotë në Windows (21.12, me fazën 4): 2.762 kaluan, 460 u
kapërcyen, 51 dështuan dhe 1 skedar s'u lexua. Asnjë s'vjen nga faza 4:

- 50 rënie dhe skedari që s'lexohet janë po ato të 20.12. Vijnë nga
  mjedisi i Windows-it (shih planin e fazës 3).
- Rënia e 51-të është te `tests/test_listen_pruefung_quellen.py`, testi i
  veglës së vjetër `werkzeuge/listen-pruefung.py`. Vegla e zgjedh listën
  më të re sipas orës së skedarit, dhe kur testi i shkruan dy skedarë në
  të njëjtin çast, ora del e njëjtë. I nisur vetëm, testi kaloi 3 herë nga
  3. Vegla s'u ndryshua: është pjesë e zinxhirit të vjetër.

Te Mac-u suita e plotë duhet të dalë pa rënie.

## Hapi 9 te Mac-u: komandat me radhë

Komandat nisen nga dosja e projektit. Raportet shkojnë te
`laeufe/lead-engine/phase4/`, të lexueshme vetëm nga pronari, sepse
krahasimi ka emra personash. Faza 3 duhet të jetë vrapuar më parë: arkivi
i Common Crawl-it gjendet nga rreshtat e saj.

1. **Përgatitja** (falas):
   - `git pull`;
   - `.venv/bin/python -m pip install -r requirements-lead-engine.txt`;
   - `.venv/bin/python -m playwright install chromium-headless-shell`;
   - baza: `werkzeuge/lead-engine-stack.sh up db`, pastaj skema:
     `.venv/bin/python -m lead_engine.migrate upgrade` (shton tabelën
     `page`). Pa `upgrade` komanda vetëm e tregon gjendjen e skemës.
2. **Faqet nga arkivi** (falas, një faqe në sekondë):
   `.venv/bin/python werkzeuge/lead-engine-impressum.py fetch --zone 30`.
   Me `--minutes 60` ndalet pas një ore; e njëjta komandë vazhdon aty ku
   mbeti. Kur arkivi refuzon tri herë me radhë, ndalet vetë: niset prapë
   pas një ore.
3. **Faqet live — vetëm me fjalën e Dafinës:**
   - Dafina e vendos emrin dhe kontaktin që i shohin faqet. Pa to vlen
     emri i mësipërm, pa kontakt;
   - `... live --zone 30 --dry-run` tregon sa faqe interneti vizitohen
     dhe emrin që e shohin;
   - pastaj, me emrin e zgjedhur:
     `LEAD_ENGINE_CRAWL_USER_AGENT="<emri dhe kontakti>" .venv/bin/python
     werkzeuge/lead-engine-impressum.py live --zone 30`.
4. **Leximi me rregulla** (falas): `... read --zone 30`. `--dry-run`
   tregon çka lexojnë rregullat, pa shkruar asgjë.
5. **Krahasimi me zinxhirin e vjetër:** `... compare --zone 30`. Dallimet
   dalin firmë për firmë te raporti. Nëse rregullat gjejnë të njëjtin
   drejtues te të paktën 90 % e firmave ku zinxhiri i vjetër gjeti një,
   vazhdohet me hapin 6. Nëse jo, rregullat ndreqen më parë.
6. **AI-ja — vetëm me fjalën e Dafinës dhe me buxhetin e saj:**
   - `... ai --zone 30 --dry-run` tregon sa faqe shkojnë te AI-ja dhe sa
     kushtojnë më së shumti;
   - pastaj `... ai --zone 30 --budget-usd <shuma>`. Çelësi merret nga
     `ANTHROPIC_API_KEY` te `.env`.
7. **Leximi i dytë:** `fetch`, `read` dhe `ai` edhe një herë, me
   `--again`. Duhet të mos ndryshojë asgjë, dhe AI-ja s'pyetet prapë.
8. **Raporti:** numrat shkruhen te `docs/lead-engine-faza4-raport.md`.
   Pastaj vjen pjesa tjetër e V1, me fjalën e Dafinës.

Komanda kthen 0 kur mbaron, 2 kur s'ka mbaruar ende (niset prapë), dhe 1
kur refuzon, kur API-ja e AI-së e refuzon çelësin, ose kur ka ndryshuar
diçka që vrapimi s'guxon ta prekë.
