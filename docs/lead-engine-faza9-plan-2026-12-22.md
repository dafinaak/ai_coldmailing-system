# Plani i fazës 9: rifreskimi mujor dhe puna e rregullt (22.12.2026)

> **Gjendja: e miratuar nga Dafina më 22.12.2026 ("po vazhdo") për hapat
> 1–11 në Windows, me V1–V11 sipas rekomandimeve: kod dhe teste me të
> dhëna të shpikura, pa internet, pa Instantly të vërtetë, pa pagesë dhe
> pa instaluar asgjë te Mac-u.** Hapat 1–11 u ndërtuan më 22.12.2026 (shih
> "Çka u ndërtua" në fund). Hapi 12 bëhet te Mac-u. Kjo është faza 9, e fundit,
> e planit `docs/lead-engine-platform-plan-2026-12-15.md`: pjesa 14 "Phase
> 9", bashkë me pjesën 15 (numrat e cilësisë) dhe pjesën 17 (rregullat e
> punës). Shenjat janë si te fazat e mëparshme: **[provuar]**, **[nga
> dokumenti]**, **[supozim]**, **[rekomandim]**.

## Ku jemi në tërë planin

| Faza | Çka bën | Gjendja |
|---|---|---|
| 1 | Baza, Docker, punët në sfond, kopjet ruajtëse | e kryer (15.12), lokalisht. Serveri me qira pret vendimin. |
| 2 | Të dhënat e vjetra te baza e re | e kryer (16.12) |
| 3 | Indeksi i firmave: Common Crawl, OSM, Overture | kodi gati (20.12); vrapimet presin Mac-un |
| 4 | Impressum-i: të dhënat e firmës dhe drejtuesit | kodi gati (21.12); vrapimet presin Mac-un |
| 5 | Bashkimi i firmave dhe gjykimi i profilit | kodi gati (21.12); vrapimet presin Mac-un |
| 6 | Motori i email-it | 6A gati (21.12); vrapimet presin Mac-un, kontrolli i vërtetë (6B) pret serverin |
| 7 | Kërkimi dhe ndërfaqja për ekipin | kodi gati (21.12); faqet me të dhëna të vërteta presin Mac-un |
| 8 | Instantly dhe kthimi i rezultateve | kodi gati (22.12); hapi 11 pret Mac-un dhe fjalën tënde |
| **9** | **Rifreskimi mujor dhe puna e rregullt** | **ky plan** |

Pas fazës 9 plani s'ka fazë tjetër. Mbeten vrapimet e vërteta te Mac-u
(fazat 3–9), secili me fjalën tënde, dhe kalimi te serveri.

## Çka kuptova (për ta konfirmuar)

**Qëllimi** [nga dokumenti]: platforma punon vetë çdo muaj, me një indeks
të vetëm për tërë Gjermaninë:

- lexon versionet e reja të burimeve;
- punon vetëm me të rejat dhe të ndryshuarat;
- ruan të dhënat dhe historinë;
- i tregon gabimet;
- bën kopje ruajtëse që provohen se kthehen;
- tregon kostot dhe cilësinë, muaj pas muaji.

**Rregullat që s'preken:**

- asnjë fushatë s'niset dhe asnjë email s'del pa fjalën tënde (AGENTS.md,
  17.08.2026);
- çdo pagesë pret fjalën tënde: AI-ja, Dropcontact-i, Google Places,
  serveri;
- faqja live vizitohet vetëm me fjalën tënde (faza 4);
- kutitë kontrollohen vërtet vetëm nga serveri, me fjalën tënde (faza 6);
- asgjë s'fshihet nga historia, dhe asnjë `firma_uid` s'humbet.

Prandaj "vetë" këtu do të thotë: **vetëm hapat falas, që s'prekin askënd
jashtë**. Çdo hap tjetër del në raportin e muajit si "pret fjalën tënde",
me numrat dhe me koston më të madhe.

**Kriteret e pranimit** [nga dokumenti], dhe si i plotësojmë:

| kriteri | si sigurohet |
|---|---|
| punët mujore punojnë pa mbledhje zonë për zonë | një rifreskim mujor për tërë Gjermaninë. Zona mbetet kërkim në bazë (faza 7). |
| punët e dështuara vazhdojnë | çdo hap vazhdon aty ku mbeti (fazat 1 dhe 3). Gjendja e muajit rri te baza, dhe hapi i dështuar provohet prapë (V1). |
| të dhënat dhe historia ruhen | asgjë s'fshihet. Firmat që s'shihen më vetëm shënohen (V4). |
| monitorimi i tregon gabimet | komanda `monitor`, kutia te faqja dhe njoftimi te Mac-u (V6) |
| kopjet kthehen | një kopje në ditë pune, me rikthim prove (V5) |
| kostot dhe cilësia duken | fotografia e numrave çdo muaj dhe faqja "Cilësia" (V8) |

**Çka s'mbaron dot pa Mac-un dhe pa serverin:**

- Orari i vërtetë punon te Mac-u, ose më vonë te serveri. Windows bën
  vetëm kodin dhe testet.
- Rifreskimi i parë ka kuptim vetëm pas vrapimeve të para të vërteta të
  fazave 3–8 te Mac-u. Para tyre baza ka vetëm të dhënat e vjetra të fazës
  2, dhe s'ka çka të rifreskohet.
- Rifreskimi i kontrolleve 90-ditore pret serverin me portën 25 (6B).

## Çka kemi tashmë [provuar]

- **Punët që vazhdojnë** (faza 1, `lead_engine/jobs.py`):
  - progresi rri te baza;
  - hapi i dështuar provohet deri 5 herë;
  - te prova e vrasjes, të 200 hapat u kryen secili saktësisht një herë.
- **Vrapimet me hapa** (faza 3, `discovery.run_job`):
  - kopja ruajtëse para shkrimit, dhe numërimi para e pas;
  - `--minutes` e ndal vrapimin, dhe nisja e dytë vazhdon aty ku mbeti.

  Mungesa: kopja bëhet në çdo nisje, edhe kur vrapimi vetëm vazhdon.
- **Kopja ruajtëse** (faza 1, `lead_engine/backup.py`):
  - `pg_dump` brenda kontejnerit të bazës;
  - rikthim prove në një bazë më vete, me numërim.

  Kopjet rrinë vetëm në këtë disk.
- **`/health`** (faza 1) tregon bazën, skemën, Redis-in, Reacher-in dhe
  punëtorin, secilin veç.
- **"Vetëm të rejat" ekziston pjesërisht:**
  - Overture: një release i lexuar s'lexohet prapë, dhe i riu e
    zëvendëson rreshtin. Vendi që s'është më (ose është mbyllur) mbetet me
    release-in e fundit që e kishte.
  - Common Crawl: çdo crawl shtohet te ajo që u pa më parë, dhe faqja më e
    re fiton.
  - Faqet e arkivit: i njëjti vend në arkiv s'merret dy herë.
  - Gjykimi: një firmë gjykohet një herë për çdo version të profilit.
  - MX: përgjigja e DNS-së vlen për një kohë, pastaj pyetet prapë.
  - Email-i: kontrolli më i vjetër se 90 ditë përsëritet (`recheck`), dhe
    porta e fazës 8 s'e ngarkon adresën me kontroll më të vjetër.
  - Personat: drejtuesi që s'është më te Impressum-i i ri merr shenjën
    "ndoshta iku" dhe s'fshihet.
- **Paralajmërimet e fazës 8:** fushata që dërgon pa shënimin "nise", dhe
  kthimet mbi 2 %.
- **Pasqyra e fazës 7:** numrat e pjesës 10.4, me koston e AI-së, të
  Dropcontact-it dhe të Instantly-t, dhe "çka mungon" me komandën që e bën.
- **Zinxhiri i vjetër:** kopjet kanë orar me launchd te Mac-u
  (`deploy/mac/de.polepositionautomation.coldmail-backup.plist`, i
  pa-instaluar, sepse instalimi është vendimi yt) dhe me cron te serveri.
  Mësimi i shkruar te `deploy/DEPLOY.md`: *një orar që dështon pa zë është
  më keq se asnjë orar, sepse të duket se ke kopje.* Prandaj monitorimi
  shikon edhe kur pati sukses hera e fundit, jo vetëm gabimet.

**Çka mungon:**

- s'ka orar: çdo komandë niset me dorë;
- s'ka "muaj": askush s'e di cili burim ka version të ri;
- faqja e re e arkivit merret prapë edhe kur teksti s'ka ndryshuar, sepse
  rri në një vend tjetër të arkivit;
- leximi me rregulla i lexon prapë të gjitha faqet, jo vetëm të rejat;
- s'dihet cila firmë s'shihet më te një burim;
- s'ka alarme, vetëm `/health` dhe paralajmërimet e faqes;
- kopjet s'kanë orar, as rregull se sa mbahen, as vend jashtë diskut;
- numrat e cilësisë janë vetëm të çastit: s'ka krahasim mes muajve, as
  kosto për firmë ose për kontakt.

## Vendimet që duhen, me rekomandimin tim

Plani ndërtohet sipas rekomandimeve, përveç aty ku thua tjetër.

**V1. Si niset puna e rregullt.**

- (a) [rekomandim] Një komandë e re, `werkzeuge/lead-engine-monthly.py`.
  Te Mac-u e nis launchd çdo 15 minuta, si kopjen e vjetër. Skedari i
  launchd-it s'instalohet pa fjalën tënde. Çdo nisje:
  1. shikon a ka punë: muaj i ri, hap i papërfunduar, kërkesë nga faqja.
     Kur s'ka, mbyllet menjëherë;
  2. e mban një bravë te baza, që dy nisje të mos punojnë njëherësh;
  3. punon hap pas hapi. Nisja tjetër vazhdon aty ku mbeti kjo.

  Gjendja e muajit rri te baza (tabelat e reja `refresh_run` dhe
  `refresh_step`), jo te launchd. Kur Mac-u fle, puna vetëm vonohet.

  Hapi i dështuar provohet prapë 3 herë, pas 1, 6 dhe 24 orësh. Pastaj
  rifreskimi ndalet, jep alarm dhe pret njeriun.

  Te serveri më vonë: e njëjta komandë, me një orar të systemd-it.
  Skedari shkruhet tash, por s'instalohet.
- (b) Ora e Celery-t brenda Docker-it (`worker --beat`). Aty s'ka `docker`
  për kopjen ruajtëse, dhe Celery e ndal një punë pas 15 minutash.
- (c) Pa orar: dikush e nis komandën mujore me dorë.

**V2. Çka bën orari vetë, dhe çka pret fjalën tënde.**

- (a) [rekomandim] **Vetë**, sepse janë falas dhe s'prekin askënd jashtë:
  - leximi i versioneve të reja: Common Crawl (indeksi `.de`), Overture,
    OSM (skedari i Geofabrik-ut);
  - faqet nga arkivi i Common Crawl-it, me ritmin e sotëm (një faqe në
    sekondë, dhe frena pas 3 refuzimeve);
  - leximi me rregulla, firmat e reja, bashkimet me provë të fortë, dhe
    propozimet (ato i konfirmon njeriu, si sot);
  - faqet kryesore nga arkivi, gjykimi me rregulla dhe me
    sentence-transformers;
  - adresat: `home-emails`, `mx`, `learn`, `candidates`;
  - leximi i Instantly-t (V10), kopja ruajtëse, cilësia, monitorimi.

  **Kurrë vetë**, gjithmonë me fjalën tënde, çdo herë:
  - AI-ja (Impressum-i dhe gjykimi);
  - Dropcontact-i;
  - vizita live e faqeve;
  - Google Places;
  - kontrolli i vërtetë me Reacher-in (V7);
  - ngarkimi te Instantly dhe çdo ndryshim i fushatave.

  Raporti i muajit i tregon këto si "pret fjalën tënde": sa firma, faqe
  dhe persona, dhe kostoja më e madhe.
- (b) Edhe AI-ja, me një buxhet mujor që e jep një herë. Është më shpejt,
  por pagesa niset pa fjalën tënde atë ditë, dhe kjo bie ndesh me rregullin.

**V3. Kur nis muaji, dhe çka merr.**

- (a) [rekomandim] Rifreskimi nis më 1 të muajit, ose në nisjen e parë pas
  asaj dite. Merr:
  - **Common Crawl:** çdo crawl që s'e kemi lexuar, zakonisht një. Del
    rreth çdo 4 javë [provuar: 2026-39, 2026-43, 2026-47].
  - **Overture:** vetëm release-in më të ri, sepse secili e ka tërë
    Gjermaninë. Del rreth një herë në muaj [supozim].
  - **OSM:** vetëm skedarin më të ri. Geofabrik-u e rifreskon çdo ditë
    [supozim].

  Burimi pa version të ri që nga muaji i kaluar kapërcehet, me shënimin
  "s'ka të re".
- (b) Çdo burim lexohet sapo del versioni i ri. Është më shpejt, por sjell
  më shumë vrapime dhe më shumë kopje.

**V4. Vetëm të rejat dhe të ndryshuarat.**

- (a) [rekomandim]
  1. **Faqja e arkivit:** Common Crawl i jep çdo faqeje një shenjë të
     tekstit (digest). Kur faqja më e re ka shenjën e një faqeje që e kemi
     marrë, s'merret prapë. Shenja ruhet te tabela `page`, në një kolonë të
     re.
  2. **Leximi me rregulla:** lexohen vetëm faqet që s'janë lexuar me
     versionin e sotëm të rregullave. Një version i ri i rregullave i
     lexon prapë të gjitha, si sot.
  3. **Gjykimi:** si sot, vetëm firmat pa gjykim në versionin e sotëm, pra
     firmat e reja dhe versionet e reja. Firmat që ua ndryshoi faqja pas
     gjykimit vetëm numërohen në raport. Rigjykimi i tyre është vendim yti
     më vonë.
  4. **Firmat dhe vendet që s'shihen më** te një burim: vetëm shënohen dhe
     numërohen. Shënimi është koha kur u panë për herë të fundit, në një
     kolonë të re te `source_record`. S'fshihet asgjë, dhe s'dalin vetë nga
     kërkimi.
  5. **Personat:** si sot.
- (b) Si (a), por firmat me faqe të ndryshuar rigjykohen vetë me rregulla
  (falas). Atëherë gjykimi i vjetër zëvendësohet dhe gjurma e tij humbet,
  sepse sot ruhet një gjykim për çdo version.

**V5. Kopjet ruajtëse dhe disku.**

- (a) [rekomandim]
  - Rifreskimi bën **një kopje të provuar në ditë**, para hapit të parë që
    shkruan atë ditë. Hapat e asaj dite mbështeten te ajo kopje, jo secili
    te kopja e vet. Kjo e ndryshon rregullin e fazave 3–8 ("kopje para
    çdo vrapimi që shkruan") vetëm për orarin. Komandat me dorë vazhdojnë
    si sot.
  - **Sa mbahen:** 7 kopjet e fundit ditore të orarit, dhe kopja e parë e
    çdo muaji për 3 muajt e fundit. Orari fshin vetëm kopjet që i ka bërë
    vetë, dhe vetëm kur ka të paktën 7 më të reja që kanë kaluar provën.
    Kopjet me dorë s'i prek askush përveç teje.
  - **Indekset e Common Crawl-it:** mbahen 3 crawl-et e fundit (rreth 26
    GB). Më të vjetrit fshihen pasi të jenë lexuar, sepse rishkarkohen kur
    duhen. Nga skedari i OSM-së mbahet vetëm i fundit.
  - **Alarmi:** kur kopja më e re është më e vjetër se 2 ditë, kur prova e
    rikthimit dështon, ose kur disku ka më pak se 15 % të lirë.
  - **Kopja jashtë këtij disku** mbetet e hapur deri te serveri. Atëherë
    [rekomandim] si te zinxhiri i vjetër: serveri e bën kopjen, dhe Mac-u e
    merr çdo ditë.
- (b) Si sot: kopje para çdo nisjeje të çdo hapi. Me faqet e plota në bazë,
  kjo do të thotë shumë kopje në ditë, orë kopjimi dhe disk që mbushet
  shpejt.

**V6. Alarmet.**

- (a) [rekomandim] Komanda `monitor` vetëm lexon dhe kontrollon:
  - punëtori s'jep shenjë jete; ka hapa të dështuar; një vrapim s'ka ecur
    përpara mbi 2 ditë;
  - rifreskimi i muajit s'ka mbaruar deri më 20; ka burim me version të ri
    të palexuar;
  - kopjet dhe disku (V5);
  - Instantly: fushatë që dërgon pa "nise", kthime mbi kufi (faza 8);
  - kostoja e muajit mbi buxhet (V8);
  - adresa në eksporte që presin, me kontroll më të vjetër se 90 ditë;
  - frena e Common Crawl-it e ndali vrapimin.

  **Ku dalin:**
  - në kutinë në krye të pasqyrës, si paralajmërimet e fazës 8;
  - me njoftim te Mac-u. launchd e nis `monitor` çdo mëngjes në 09:30, si
    kopjen e vjetër, dhe rifreskimi e nis pas çdo hapi të dështuar.

  Njoftimi ka vetëm numra, asnjë emër. Çdo alarm ruhet një herë, me kohën
  kur u pa për herë të parë dhe të fundit. Kështu njoftimi s'përsëritet çdo
  mëngjes për të njëjtën gjë.

  Te serveri më vonë: email ose Slack, me vendimin tënd atëherë.
- (b) Email që tash. Duhet një kuti dhe një çelës SMTP që s'i kemi.
- (c) Vetëm faqja. Askush s'e sheh alarmin nëse s'e hap faqen.

**V7. Kontrollet më të vjetra se 90 ditë.**

- (a) [rekomandim] Rifreskohen vetë vetëm adresat që do të përdoren: ato
  në një eksport që s'është ngarkuar ende, me kontroll më të vjetër se 80
  ditë (10 ditë rezervë para kufirit). Kjo punon vetëm kur çelësi i
  kontrolleve të vërteta është i ndezur, pra nga serveri me portën 25, dhe
  me një kufi mujor kontrollesh që e cakton ti. Deri atëherë `monitor`
  vetëm i numëron.
- (b) Të gjitha adresat "valid" më të vjetra se 90 ditë, çdo muaj. Kjo
  sjell shumë pyetje te serverët e postës dhe rrezik që IP-ja e serverit
  të bllokohet.

**V8. Kostot dhe cilësia.**

- (a) [rekomandim]
  - Në fund të çdo rifreskimi ruhet **një fotografi e numrave**: 17 numrat
    e pjesës 15 (firmat, faqet, drejtuesit, adresat sipas prejardhjes dhe
    statusit, dyfishat, koha, thirrjet e AI-së ...), kostot e muajit dhe
    përdorimi i API-ve (sa pyetje te Common Crawl, DNS, Instantly, AI,
    Dropcontact, Google Places).
  - **Kostot:**
    - AI-ja: nga përgjigjet e ruajtura, në $;
    - Dropcontact-i: kreditet × çmimi për kredit, që e jep ti;
    - Google Places: 0;
    - serveri: çmimi mujor që e jep ti, kur të merret.

    Prej tyre llogariten kostoja për firmë të gjetur dhe për kontakt të
    përdorshëm.
  - Faqja e re **"Cilësia"** i tregon muajt krah për krah, dhe shënon çdo
    ndryshim prej 20 % ose më shumë.
  - **Pragjet e cilësisë** (pjesa 15 i do "para nisjes në prodhim") i
    cakton ti, pas dy muajve me të dhëna të vërteta. Deri atëherë s'ka
    alarm për cilësinë, vetëm shënimi i ndryshimeve.
  - **Buxhetin mujor** (p.sh. për AI-në dhe Dropcontact-in) e cakton ti.
    Kalimi i tij jep alarm. Çdo pagesë pret prapë fjalën tënde.
- (b) Pa fotografi mujore, vetëm numrat e çastit si sot. Atëherë s'shihet
  a po përmirësohet apo po prishet diçka.

**V9. Butonat në faqe** (të lëna nga fazat 7 dhe 8).

- (a) [rekomandim] Butona vetëm për punë falas dhe të brendshme:
  - "Nise rifreskimin tash", p.sh. pas një versioni të ri;
  - "Lexo Instantly-n tash" (vetëm lexim);
  - "Bëj kopjen tash";
  - "Kontrollo tash" (monitorimi).

  Butoni vetëm e shënon kërkesën, me emrin e atij që e shtypi. E kryen
  nisja e ardhshme e orarit, brenda 15 minutave. Butonat i përdor vetëm
  roli "team".

  Mbeten te terminali, me fjalën tënde: AI-ja, Dropcontact-i, vizita
  live, Reacher-i i vërtetë dhe ngarkimi te Instantly.
- (b) Edhe ngarkimi te Instantly me buton, vetëm për llogarinë tënde, pas
  provës (dry run) në faqe.
- (c) Pa butona. Faqja vetëm tregon dhe e jep komandën, si sot.

**V10. Leximi i rregullt i Instantly-t.**

- (a) [rekomandim] Niset vetëm pasi ta bësh ti leximin e parë me dorë (hapi
  11 i fazës 8). Pastaj:
  - **çdo orë:** vetëm lista e fushatave me statusin e tyre (një pyetje),
    që fushata që dërgon pa "nise" të dalë shpejt;
  - **një herë në ditë:** leximi i plotë i ngjarjeve, pastaj mësimi i
    formatit dhe paralajmërimet e fazës 8.

  Vetëm lexim. Asnjë fushatë s'ndalet pa fjalën tënde.
- (b) Vetëm një herë në ditë. Pyetjet janë më pak, por fushata që dërgon
  pa leje mund të dalë deri 24 orë vonë.

**V11. Serveri.**

- (a) [rekomandim] Faza 9 e ndërton dhe e provon gjithçka që s'e do
  serverin. I shkruan skedarët e orarit për Mac-un (launchd) dhe për
  serverin (systemd), pa i instaluar. Kalimi te serveri është hap më vete,
  me fjalën tënde:
  1. qiraja;
  2. porta 25 dhe reverse DNS;
  3. kopja jashtë diskut;
  4. kalimi i bazës: kopje, rikthim, numërim;
  5. ndezja e Reacher-it.
- (b) Faza 9 pret serverin.

## Hapat, secili me provën e vet

Hapat 1–11 bëhen në Windows, me kod dhe teste me të dhëna të shpikura,
pa internet dhe pa Instantly të vërtetë. Hapi 12 bëhet te Mac-u.

1. **Migrimi:**
   - tabelat e reja: `refresh_run`, `refresh_step`, `run_request`
     (kërkesat nga butonat), `alert`, `quality_snapshot`;
   - kolonat e reja: `page.archive_digest` dhe
     `source_record.last_seen_at`.

   *Prova:* testi i skemës, dhe migrimi lart e poshtë.
2. **Versionet e reja** (V3): `lead_engine/releases.py`. Çka ka të re te
   Common Crawl, Overture dhe OSM, dhe shkarkimi: indeksi `.de` dhe
   skedari i OSM-së, me kontrollin md5.

   *Prova*, me burime të shpikura:
   - crawl-i i ri gjendet, dhe i lexuari kapërcehet;
   - shkarkimi i ndërprerë vazhdon;
   - skedari me md5 të gabuar refuzohet.
3. **Vetëm të rejat** (V4): ndryshime te `impressum_fetch`,
   `impressum_store` dhe `discovery`.

   *Prova*, me dy "muaj" të shpikur:
   - faqja me të njëjtën shenjë s'merret prapë; e ndryshuara merret;
   - leximi prek vetëm faqet e reja;
   - vendi që s'shihet më shënohet dhe s'fshihet;
   - firma me faqe të ndryshuar numërohet dhe s'rigjykohet.
4. **Rifreskimi mujor** (V1, V2): `lead_engine/refresh.py` dhe komanda.

   *Prova:*
   - hapat shkojnë me radhë, dhe nisja e dytë vazhdon aty ku mbeti;
   - nga dy nisje njëherësh, punon vetëm njëra;
   - hapi i dështuar provohet prapë 3 herë, pastaj ndalet dhe jep alarm;
   - lista e hapave s'ka asnjë hap me pagesë ose që del jashtë, dhe
     komanda s'ka si t'i thërrasë;
   - kopja bëhet një herë në ditë.
5. **Kopjet dhe disku** (V5).

   *Prova:*
   - fshihen vetëm kopjet e orarit, dhe vetëm kur ka 7 më të reja të
     provuara;
   - kopja që s'e kaloi provën s'numërohet;
   - indekset e vjetra fshihen vetëm pasi janë lexuar.
6. **Kontrollet 90-ditore** (V7).

   *Prova:*
   - zgjidhen vetëm adresat e eksporteve që presin;
   - me çelësin e fikur s'pyetet askush;
   - kufiri mujor e ndal.
7. **Instantly i rregullt** (V10), me Instantly të shpikur.

   *Prova:*
   - pa leximin e parë me dorë s'niset;
   - statusi çdo orë, leximi i plotë një herë në ditë;
   - fushata që dërgon pa "nise" jep alarm.
8. **Monitorimi** (V6): `lead_engine/monitor.py` dhe njoftimi i Mac-ut.

   *Prova:*
   - çdo kontroll ka rastin e vet;
   - i njëjti alarm njoftohet një herë;
   - njoftimi s'ka emra.
9. **Cilësia dhe kostot** (V8): `lead_engine/quality.py`.

   *Prova*, me të dhëna të shpikura:
   - 17 numrat dalin saktë;
   - kostoja për firmë dhe për kontakt;
   - ndryshimi prej 20 % shënohet.
10. **Faqet** (V9):
    - "Rifreskimi": muajt, hapat dhe kërkesat;
    - "Cilësia";
    - alarmet te pasqyra, dhe butonat.

    *Prova:*
    - butoni vetëm e shënon kërkesën;
    - një rol tjetër s'mund ta shtypë;
    - asnjë hap me pagesë s'ka buton.
11. **Skedarët e orarit:** launchd për Mac-un (rifreskimi çdo 15 minuta,
    monitorimi në 09:30) dhe systemd për serverin. Shkruhen, s'instalohen.

    *Prova:* skedarët lexohen dhe tregojnë komandën e duhur.
12. **Te Mac-u**, secili hap me fjalën tënde:
    1. vrapimet e para të vërteta të fazave 3–8, para çdo orari;
    2. `lead-engine-monthly.py plan`: vetëm shikon çka do të bënte;
    3. rifreskimi i parë, i nisur me dorë dhe i ndjekur;
    4. instalimi i launchd-it;
    5. pas muajit të dytë: pragjet e cilësisë (V8);
    6. raporti `docs/lead-engine-faza9-raport.md`.

## Çka s'bëhet

- Orari s'paguan asgjë. Jashtë del vetëm për të lexuar burimet publike,
  DNS-në dhe Instantly-n.
- S'krijohet, s'niset dhe s'ndalet asnjë fushatë, dhe s'ngarkohet asnjë
  kontakt vetë.
- S'fshihet asnjë firmë, person, burim apo gjykim. Fshihen vetëm skedarët
  që rishkarkohen (indekset e vjetra, OSM-ja e vjetër) dhe kopjet e vjetra
  të orarit (V5).
- Firmat me faqe të ndryshuar s'rigjykohen vetë (V4).
- S'merret serveri dhe s'instalohet asgjë te Mac-u gjatë këtij ndërtimi.
- S'ka email ose Slack për alarmet deri te serveri.
- Zinxhiri i vjetër s'ndryshon, dhe faqja e Oliverit mbetet si është.

## Ku punohet

- **Windows:** hapat 1–11, kod dhe teste me të dhëna të shpikura.
- **Mac:** hapi 12. Çdo veprim që del jashtë bëhet me fjalën tënde.
- **Serveri me qira:** më vonë, si hap më vete (V11).

## Kosto, koha, rreziqet

- **Kosto:** 0, te ndërtimi dhe te orari.
- **Disku:**
  - indeksi `.de` i një crawl-i, rreth 8,6 GB; tre crawl-e, rreth 26 GB
    [provuar, faza 0];
  - skedari i OSM-së për Gjermaninë, disa GB [supozim];
  - kopjet: rreth 10 herë madhësia e bazës (V5).
- **Koha e ndërtimit:** rreth sa faza 8 [supozim].
- **Koha e vrapimeve:**
  - Leximi i parë i plotë i faqeve të arkivit (1,18 milionë domain-e, një
    faqe në sekondë) zgjat rreth 14 ditë pa ndalim [nga faza 0]. Te Mac-u,
    që fle natën, zgjat më shumë.
  - Muajt pas tij lexojnë vetëm faqet e reja dhe të ndryshuara. Sa janë,
    e tregon muaji i parë [supozim].
- **Rreziqet:**
  - **Mac-u fle ose Docker-i s'punon.** Puna vonohet, s'humbet, dhe
    `monitor` e tregon vonesën.
  - **Orari që dështon pa zë.** Monitorimi shikon kur pati sukses hera e
    fundit, jo vetëm gabimet.
  - **Common Crawl na bllokon.** Frena e sotme e ndal, dhe vrapimi vazhdon
    nesër.
  - **Disku mbushet.** V5 dhe alarmi i 15 %.
  - **Kopja vetëm në këtë disk.** Humbja e diskut i humb të gjitha. Mbetet
    e hapur deri te serveri (V5).
  - **Një burim e ndryshon formatin.** Hapi dështon me alarm, dhe asgjë
    s'shkruhet përgjysmë, sepse çdo hap shkruan në një transaksion.

## Skedarët e rinj (të planifikuar)

- `lead_engine/migrations/versions/<nr>_refresh_and_quality.py`
- `lead_engine/releases.py`, `lead_engine/refresh.py`,
  `lead_engine/monitor.py`, `lead_engine/quality.py`,
  `lead_engine/monthly_command.py`
- `werkzeuge/lead-engine-monthly.py`
- `deploy/mac/de.polepositionautomation.lead-engine-refresh.plist` dhe
  `de.polepositionautomation.lead-engine-monitor.plist`
- `deploy/server/` (`lead-engine-refresh` dhe `lead-engine-monitor`, secili
  me `.service` dhe `.timer`)
- Ndryshime:
  - `lead_engine/models.py`, `impressum_fetch.py`, `impressum_store.py`,
    `discovery.py`, `backup.py`, `email_verify.py`, `instantly_history.py`,
    `dashboard.py`;
  - `web/routen/lead_engine.py`, `web/nav.py` dhe shabllonet.
- Testet te `tests/` dhe `tests/web/`.

## Çka u ndërtua (22.12.2026, në Windows)

Hapat 1–11 janë ndërtuar, me V1–V11 sipas rekomandimeve. Gjithçka u
provua me të dhëna të shpikura:
- asnjë pyetje s'shkoi te Common Crawl, Overture, Geofabrik, Instantly apo
  DNS i vërtetë;
- asgjë s'u pagua dhe asgjë s'u instalua te Mac-u; serveri s'u prek;
- zinxhiri i vjetër dhe faqja e Oliverit s'ndryshuan.

**Skedarët e rinj:**

- `lead_engine/migrations/versions/e6a9c3d17b52_refresh_and_quality.py`
  (hapi 1):
  - gjashtë tabela: `refresh_run` dhe `refresh_step` (rifreskimi dhe
    hapat e tij), `run_request` (kërkesat e butonave), `routine_run` (puna
    e rregullt: kopja e ditës, Instantly, rikontrolli, monitorimi), `alert`
    (çdo alarm një herë) dhe `quality_snapshot` (numrat e muajit);
  - dy kolona: `source_record.last_seen_at` (kur e pa burimi firmën herën
    e fundit) dhe `page.archive_digest` (shenja e tekstit nga Common
    Crawl);
  - `campaign_status` pranon edhe burimin `status` (shikimi i çdo ore).
- `lead_engine/releases.py` (hapi 2, V3): çka ka të re te Common Crawl,
  Overture dhe OSM, dhe shkarkimi i skedarit të OSM-së me kontrollin md5.
- `lead_engine/refresh.py` (hapat 4–7; V1, V2, V3, V5, V7, V9, V10):
  orari. Nisja çdo 15 minuta, hapat me radhë, provat e përsëritura,
  puna e rregullt, kopja e ditës, pastrimi dhe kërkesat e butonave.
- `lead_engine/monitor.py` (hapi 8, V6): 23 lloje alarmesh. Çdo alarm
  ruhet një herë dhe mbyllet vetë kur problemi ikën. Njoftimi te Mac-u ka
  vetëm numra dhe llojin, asnjë emër.
- `lead_engine/quality.py` (hapi 9, V8): 17 numrat e pjesës 15, kostot,
  përdorimi i shërbimeve, ndryshimet prej 20 % dhe lista "pret fjalën
  tënde". Numëron edhe dy gjërat që V4 vetëm i numëron: firmat që ua
  ndryshoi faqja kryesore pas gjykimit (s'rigjykohen vetë), dhe për çdo
  burim vendet që leximi i tij më i ri s'i ka më (mbeten, me kohën kur u
  panë herën e fundit).
- `lead_engine/monthly_command.py` dhe `werkzeuge/lead-engine-monthly.py`,
  me tetë nënkomanda:
  - `tick`: një nisje e orarit;
  - `plan` (me `--offline`): çka do të bënte nisja e ardhshme, pa shkruar
    gjë;
  - `status`: rifreskimet, kërkesat, puna e rregullt dhe alarmet;
  - `resume --by <emri>` (me `--skip`): rifreskimi i ndalur vazhdon;
  - `monitor` (me `--notify`): alarmet, dhe njoftimi te Mac-u;
  - `quality` (me `--snapshot`): numrat e muajit;
  - `backup`: kopja e orarit tash, e bërë dhe e provuar;
  - `fetch-osm`: skedari më i ri i Gjermanisë nga Geofabrik.
- `web/templates/lead_engine/refresh.html` dhe `quality.html` (hapi 10):
  faqet "Refresh" dhe "Quality".
- Skedarët e orarit (hapi 11), të shkruar dhe **të painstaluar**:
  - `deploy/mac/de.polepositionautomation.lead-engine-refresh.plist`
    (çdo 15 minuta) dhe `...-lead-engine-monitor.plist` (çdo mëngjes në
    09:30);
  - `deploy/server/lead-engine-refresh.service` dhe `.timer`,
    `lead-engine-monitor.service` dhe `.timer`.

**Ndryshime te skedarët që ekzistonin.** Të gjitha janë shtesë: çdo
komandë punon si më parë pa opsionet e reja.

- `lead_engine/models.py`: tabelat dhe kolonat e reja.
- `lead_engine/settings.py`: `optional_number()`, për buxhetet, çmimet
  dhe kufirin që i cakton ti.
- `lead_engine/pages.py`, `impressum_fetch.py` dhe `home_pages.py` (V4):
  faqja e arkivit me të njëjtën shenjë teksti si një faqe që e kemi
  s'merret prapë.
- `lead_engine/impressum_store.py` dhe `impressum_command.py` (V4): `read
  --only-new` lexon vetëm faqet e reja, dhe ato të lexuara me rregulla ose
  me NLP më të vjetër.
- `lead_engine/discovery.py` (V4): `last_seen_at`.
- `lead_engine/classify.py` dhe `companies_command.py` (V2): `classify
  --free-only` përdor vetëm shkallët falas dhe s'do buxhet. Firma që do
  AI-në mbetet "waiting: for the AI (Dafina's word)".
- `lead_engine/email_verify.py` dhe `emails_command.py` (V7): `recheck
  --waiting-lists` merr vetëm adresat e listave që presin ngarkimin, me
  kontroll më të vjetër se 80 ditë.
- `lead_engine/backup.py` dhe `discover_command.py` (V5): kopjet e orarit
  te `laeufe/lead-engine/backups/schedule/`, prova e ruajtur një herë
  (`.checked.json`), dhe zgjedhja e kopjeve që hiqen.
- `lead_engine/instantly_history.py` (V10): `note_statuses()` lexon vetëm
  listën e fushatave dhe statusin e tyre, pa asnjë kontakt.
- `lead_engine/dashboard.py`: vetëm teksti i shpjegimit (faqja shkruan
  tash edhe kërkesën e butonit).
- `web/routen/lead_engine.py`, `web/nav.py` dhe `overview.html`: faqet e
  reja, dy hyrje në fund të menysë dhe kutia e alarmeve në krye të
  "Overview".

**Si shkon një nisje e orarit (`tick`):**

1. Merr bllokun te baza. Nëse e mban një nisje tjetër, thotë "busy" dhe
   del (kodi 2).
2. Merr kërkesat e butonave.
3. Kopja e ditës: nisja e parë e çdo dite bën dhe provon një kopje. Pa
   kopje të provuar s'niset asnjë hap që shkruan.
4. Puna e rregullt që i ka ardhur koha:
   - Instantly, vetëm pas leximit tënd të parë me dorë: fushatat çdo orë,
     leximi i plotë një herë në ditë;
   - rikontrolli i V7, vetëm me çelësin e kontrolleve të vërteta të ndezur
     dhe brenda kufirit mujor.
5. Rifreskimi, hap pas hapi, deri në 50 minuta. Nisja tjetër vazhdon aty
   ku mbeti.
6. Pas një hapi të dështuar niset `monitor`. Në fund shënohet koha e
   nisjes, që `monitor` ta shohë kur orari hesht.

Hapat e rifreskimit, me radhë: `releases`, `cc_index`, `cc_read`,
`overture`, `osm_download`, `osm_read`, `impressum_fetch`,
`impressum_read` (`--only-new`), `companies_create`, `companies_merge`,
`companies_proposals`, `home_pages`, `classify_free` (`--free-only`),
`home_emails`, `mx`, `learn`, `candidates`, `tidy` dhe `quality`. Hapi i
një burimi pa gjë të re kapërcehet. Para çdo komande, `check()` e refuzon
çdo fjalë të ndaluar (AI, Dropcontact, live, verify, push ...), çfarëdo që
të thotë lista e hapave.

**Vendime të vogla gjatë ndërtimit.** Secili ka arsyen e vet. E ndryshoj
nëse s'të pëlqen.

1. **Kopja e ditës bëhet në nisjen e parë të çdo dite,** edhe në ditët pa
   hap që shkruan. Ndryshe, pasi mbaron rifreskimi i muajit, `monitor` do
   ta jepte çdo ditë alarmin "kopja më e vjetër se 2 ditë", pa qenë gjë
   gabim.
2. **Kopja e ditës ripërdoret.** Hapat ia japin emrin e saj komandës
   (`LEAD_ENGINE_BACKUP_OF_THE_DAY`). Komanda s'bën kopje të re kur ajo
   është e provuar dhe më e re se 24 orë.
3. **Hapi që vetëm s'mbaroi s'numërohet si provë e dështuar:** kodi 2,
   minutat e `--minutes` të mbaruara, ose shkarkimi që s'mbaroi. Frena e
   arkivit të Common Crawl-it e shtyn hapin 24 orë, po ashtu pa e
   numëruar.
4. **Koha e një hapi:** minutat e `--minutes` dhe 15 minuta; hapi pa
   `--minutes` deri në 6 orë. Kur kalon koha, shkarkimi quhet "s'mbaroi",
   kurse çdo hap tjetër quhet provë e dështuar.
5. **Kopja e dështuar provohet prapë pas 6 orësh,** dhe puna tjetër e
   rregullt pas 1 ore.
6. **Hapi `releases` që dështon numërohet si provë** (pas 1, 6, 24 orësh),
   si çdo hap tjetër.
7. **Pastrimi (`tidy`) heq vetëm skedarët `.parquet`** të indekseve të
   crawl-eve më të vjetra se tri të lexuarat e fundit. Skedarët e vegjël
   JSON mbeten. Skedari i vjetër i OSM-së hiqet vetëm pasi rifreskimi e
   lexoi më të riun.
8. **`osm_read` lexon skedarin më të ri** të dosjes së OSM-së.
9. **Muaji i ri pret** rifreskimin që punon ose që është ndalur. Ai i
   ndaluari pret `resume`.
10. **Butonat që s'shtypen dot, me arsyen në faqe:** "Read Instantly"
    para leximit tënd të parë me dorë, dhe "Start the refresh" kur një
    rifreskim punon ose është ndalur.
11. **Butoni i shtypur dy herë** para se ta marrë orari s'shënon kërkesë të
    dytë.
12. **Numrat e çdo hapi merren nga rreshti `report:`** që komandat e
    shtypin tashmë. Ruhen te `refresh_step` vetëm numrat, asnjë emër.
13. **Rregullime të reja te `.env`,** të gjitha me dëshirë. Pa to s'ka
    alarm buxheti dhe kostot në EUR s'llogariten:
    `LEAD_ENGINE_BUDGET_AI_USD`, `LEAD_ENGINE_BUDGET_DROPCONTACT_CREDITS`,
    `LEAD_ENGINE_RECHECK_PER_MONTH`,
    `LEAD_ENGINE_DROPCONTACT_EUR_PER_CREDIT` dhe
    `LEAD_ENGINE_SERVER_EUR_PER_MONTH`. Një vlerë që s'është numër jep
    alarmin `setting_wrong`.
14. **V7 merr vetëm listat më të reja se 90 ditë** që s'janë ngarkuar ende.
15. **`monitor --notify` të njofton edhe kur baza s'përgjigjet**
    (Docker-i i ndalur).
16. **Faqja "Quality" i numëron shenjat e 20 % mes muajve që i tregon,**
    jo nga fotografia e ruajtur: një muaj mund të jetë ruajtur dy herë, dhe
    atëherë shenja do të ishte kundrejt vetvetes.
17. **Muajt e kopjeve llogariten sipas UTC** (kopja e parë e muajit, që
    mbahet 3 muaj). Nga ora e Berlinit ndryshon vetëm në orët e para të
    muajit.
18. **"S'shihet më" numërohet kundrejt leximit më të ri të mbaruar** të
    çdo burimi. Leximi që s'ka shënuar asgjë (ai para fazës 9) s'numërohet,
    sepse s'dihet çka pa. Rifreskimi i lexon burimet për tërë Gjermaninë;
    një lexim vetëm i një pjese do t'i numëronte të tjerat si "s'shihen
    më".
19. **"Faqja u ndryshua pas gjykimit"** = një faqe kryesore e re (tekst i
    ri) e ruajtur pas gjykimit të versionit më të ri të profilit.

**Gabime që testet i gjetën gjatë ndërtimit, të ndrequra:**

- `quality.py`: leximet e Instantly-t kërkoheshin me emër të gabuar
  burimi; koha "tash" merrej nga baza në vend të kohës së dhënë; faqet
  kryesore s'numëroheshin te faqet e marra; "websites visited" numëronte
  faqe në vend të faqeve web; ndryshimi prej saktë 20 % humbte nga
  rrumbullakimi.
- Plist-i i monitorit kishte `--notify` brenda komentit XML. XML-ja s'e
  lejon "--" në koment, dhe launchd do ta kishte refuzuar skedarin.

## Radha te Mac-u (9)

Çdo hap që del jashtë bëhet me fjalën tënde, veç e veç. `plan` dhe
`status` vetëm lexojnë.

1. `git pull`, pastaj `.venv/bin/python -m lead_engine.migrate upgrade`
   (migrimi `e6a9c3d17b52`).
2. Suita e plotë e testeve te Mac-u. Aty provohen edhe testet që Windows-i
   s'i bën (lejet e skedarëve, `SIGKILL`).
3. Vrapimet e para të vërteta të fazave 3–8, secili me fjalën tënde, para
   çdo orari. Rifreskimi merr vetëm çka është e re, prandaj mbi një bazë
   bosh s'ka kuptim.
4. Leximi i parë i Instantly-t me dorë (hapi 11 i fazës 8), me fjalën
   tënde. Pa të, orari s'e lexon Instantly-n kurrë.
5. `.venv/bin/python werkzeuge/lead-engine-monthly.py plan`: i pyet
   burimet (vetëm lexim) dhe tregon çka do të bënte nisja e ardhshme, me
   komandat. S'shkruan asgjë.
6. `werkzeuge/lead-engine-monthly.py backup`: kopja e parë e orarit, e
   bërë dhe e provuar. Shiko edhe vendin e lirë në disk: indekset e tri
   crawl-eve zënë rreth 26 GB.
7. Rifreskimi i parë, i nisur me dorë dhe i ndjekur: disa herë
   `werkzeuge/lead-engine-monthly.py tick`, dhe `status` pas secilës.
   Logjet janë te `laeufe/lead-engine/phase9/`.
8. `werkzeuge/lead-engine-monthly.py monitor --notify`: a del njoftimi te
   Mac-u. macOS mund të kërkojë leje për njoftimet herën e parë.
9. Instalimi i launchd-it, me fjalën tënde. Komandat (`cp` dhe `launchctl
   load`) janë në krye të secilit plist.
10. Rregullimet te `.env`, kur t'i caktosh: buxhetet mujore, çmimi i
    kreditit të Dropcontact-it dhe, me serverin, kufiri i rikontrollit
    (pika 13 më sipër).
11. Pas muajit të dytë: pragjet e cilësisë (V8), nga faqja "Quality".
12. Raporti `docs/lead-engine-faza9-raport.md`.

## Testet e fazës 9

Gjendja më 22.12.2026, në Windows.

**167 teste të reja, të gjitha kalojnë:**

| Skedari | Teste |
|---|---|
| `tests/test_lead_engine_refresh.py` | 45 |
| `tests/test_lead_engine_monitor.py` | 25 |
| `tests/test_lead_engine_backup_schedule.py` | 17 |
| `tests/test_lead_engine_releases.py` | 13 |
| `tests/test_lead_engine_quality.py` | 11 |
| `tests/test_lead_engine_monthly_command.py` | 10 |
| `tests/test_lead_engine_refresh_reads.py` | 9 |
| `tests/test_lead_engine_schedule_files.py` | 6 |
| `tests/test_lead_engine_recheck_waiting.py` | 5 |
| `tests/test_lead_engine_settings.py` (`optional_number`) | 10 |
| `tests/test_lead_engine_instantly_history.py` (shikimi i çdo ore) | 1 |
| `tests/web/test_lead_engine_pages.py` (faqet "Refresh" dhe "Quality") | 15 |

- Firmat, personat dhe adresat janë të shpikura, me domain-e `.example`.
  Burimet, Instantly, kopjet dhe ora janë të shpikura: asnjë test s'del
  nga makina.
- Testet provojnë edhe këto:
  - orari s'nis asnjë komandë me pagesë ose që del jashtë: `check()`
    refuzon çdo fjalë të ndaluar, dhe çdo komandë e orarit lexohet me
    parser-in e vërtetë të mjetit të vet;
  - pa kopje të provuar s'niset asnjë hap që shkruan;
  - faqja me të njëjtën shenjë s'merret prapë, dhe leximi prek vetëm
    faqet e reja; vendi që s'shihet më shënohet, numërohet dhe s'fshihet;
    firma me faqe të ndryshuar numërohet dhe s'rigjykohet;
  - hapi i dështuar provohet pas 1, 6 dhe 24 orësh, pastaj rifreskimi
    ndalet, jep alarm dhe pret njeriun;
  - butoni vetëm e shënon kërkesën; një rol tjetër s'e shtyp dot; asnjë
    hap me pagesë s'ka buton;
  - çdo nga 23 llojet e alarmeve ka rastin e vet;
  - i njëjti alarm ruhet dhe njoftohet një herë, edhe kur dy monitorime
    nisen njëherësh; njoftimi s'ka emra;
  - 17 numrat dalin saktë, dhe kostot s'përzihen mes valutave;
  - skedarët e orarit lexohen me `plistlib` dhe `configparser` dhe
    tregojnë komandën e duhur.
- Dy teste të vjetra u përshtatën: `tests/test_lead_engine_schema.py` (6
  tabelat e reja) dhe testi i menysë te `tests/web/test_lead_engine_pages.py`
  ("Refresh" dhe "Quality" në fund).

**Suita e plotë** në Windows (22.12, me fazën 9):

- 3.994 teste: 3.484 kaluan, 460 u kapërcyen, 50 ranë, dhe 1 skedar
  s'u lexua (`test_lead_engine_jobs.py`, sepse Windows-i s'ka
  `signal.SIGKILL`).
- Shtesa ndaj fazës 8 është saktë 167.
- Lista e rënieve është e njëjta me atë para fazës 9, emër për emër. Janë
  rëniet e njohura të Windows-it: lejet e skedarëve, proceset dhe testet
  e zonave që duan listat e vërteta.
- Pas suitës s'mbeti asnjë bazë testi (`lead_engine_test_*`).
