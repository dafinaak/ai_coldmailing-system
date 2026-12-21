# Plani i fazës 6: motori i email-it (21.12.2026)

> **Gjendja: e miratuar nga Dafina më 21.12.2026 ("po vazhdo") për pjesën
> 6A: kod dhe teste në Windows, me të dhëna të shpikura, pa asnjë kontroll
> të vërtetë të kutive, pa Dropcontact dhe pa Instantly.** Pjesa 6B
> (serveri dhe kontrolli i vërtetë) pret fjalën e saj veç.
> **6A u ndërtua më 21.12.2026 në Windows.** Çka u ndërtua dhe radha për
> Mac-un janë në fund. Vrapimet e vërteta presin Mac-un. Kjo është faza 6 e planit
> `docs/lead-engine-platform-plan-2026-12-15.md` (pjesa 8 "Email
> Intelligence Engine" dhe pjesa 14 "Phase 6"). Shenjat janë si te fazat e
> mëparshme: **[provuar]**, **[nga dokumenti]**, **[supozim]**,
> **[rekomandim]**, plus **[verifikuar]** për atë që e kontrollova sot te
> një burim publik.

## Ku jemi në tërë planin

| Faza | Çka bën | Gjendja |
|---|---|---|
| 1 | Baza, Docker, punët në sfond, kopjet ruajtëse | e kryer (15.12), lokalisht. Serveri me qira pret vendimin. |
| 2 | Të dhënat e vjetra te baza e re | e kryer (16.12) |
| 3 | Indeksi i firmave: Common Crawl, OSM, Overture | kodi gati (20.12); vrapimet e vërteta presin Mac-un |
| 4 | Impressum-i: të dhënat e firmës dhe drejtuesit | kodi gati (21.12); vrapimet e vërteta presin Mac-un |
| 5 | Bashkimi i firmave dhe gjykimi i profilit | kodi gati (21.12), pa commit ende; vrapimet presin Mac-un |
| **6** | **Motori i email-it: formati, kontrolli i kutisë** | **ky plan** |
| 7 | Kërkimi dhe ndërfaqja për ekipin | |
| 8 | Instantly dhe kthimi i rezultateve | |
| 9 | Përditësimi mujor dhe puna e rregullt | |

## Çka kuptova (për ta konfirmuar)

**Qëllimi** [nga dokumenti]: për drejtuesit që i kemi, motori ynë e gjen
email-in personal të punës. E mëson formatin e domain-it, ndërton disa
adresa të mundshme dhe i kontrollon te serveri i postës, pa dërguar email.
Dropcontact-i mbetet vetëm rezervë (vendimi yt i 15.12.2026).

**Kriteret e pranimit** [nga dokumenti], dhe si i plotësojmë:

| kriteri | si sigurohet |
|---|---|
| email-at personalë dhe të përgjithshëm ndahen | `kind` personal / generic. Kandidati është gjithmonë personal, dhe ai që duket si kuti e firmës (`it@`, `hr@`) hiqet (V4). |
| të publikuarit dhe të ndërtuarit dallohen | `origin`: published / generated / dropcontact / history |
| çdo kandidat ka metodën | `method`: formati dhe prej nga u mësua (V5) |
| catch-all s'konfirmohet kurrë | statusi `catch_all` s'bëhet kurrë `valid` (V8) |
| invalid, risky, unknown dhe bounced trajtohen drejt | V6, V7, V8 |
| kontrolli vazhdon pas një rënieje | çdo kontroll është hap pune në bazë, si te fazat 3–5 |

**Çka s'mbaron dot pa serverin.** Kontrolli i vërtetë i kutive kërkon
serverin me qira (IP e fiksuar, reverse DNS, porta 25) dhe fjalën tënde.
Prandaj faza 6 ka dy pjesë:

- **6A, pa server:** i tërë motori ndërtohet dhe provohet me një Reacher të
  shpikur. Te Mac-u matet falas sa mirë e qëllon formati (V11). Jashtë
  pyetet vetëm DNS-i, asnjë server poste.
- **6B, me server:** matja e parë e vogël, pastaj kontrolli i vërtetë.
  Pret serverin dhe fjalën tënde.

## Çka kemi tashmë [provuar]

- **Formatet** (`lead_engine/email_format.py`, faza 0):
  - 19 formate (emri.mbiemri, e.mbiemri, mbiemri, emri, inicialet ...);
  - umlautet (ü → ue ose u), ß → ss, titujt (Dr., Prof. ...), emrat me vizë
    dhe emrat e dyfishtë;
  - e gjen formatin e një adrese të njohur dhe i rendit hamendjet.
- **Testi 0.3** (15.12), mbi 2.515 adresa të Dropcontact-it:

  | | hamendja e parë | brenda 3 | brenda 5 |
  |---|---|---|---|
  | mbi domain-in e faqes | 33,4 % | 61,8 % | 78,8 % |
  | mbi domain-in e postës | 36,8 % | 68,4 % | 87,3 % |

  - 10 % e personave e kanë postën në domain tjetër nga faqja;
  - 399 nga 401 persona me umlaut shkruajnë ue/oe/ae;
  - 45 % janë te Microsoft 365, të paktën 13,5 % pas filtrave të spamit;
  - renditja sipas ofruesit s'e përmirësoi hamendjen e parë.
- **Ofruesi i postës** (`lead_engine/mail_provider.py`): nga emri i
  serverit MX (Microsoft 365, Google, IONOS, Strato, All-Inkl, Hetzner,
  Hornetsecurity).
- **Reacher-i** (`lead_engine/reacher.py` dhe stack-u i fazës 1):
  - v0.11.11, licencë MIT;
  - sot refuzon çdo adresë që mund të ekzistojë, sepse çelësi
    `LEAD_ENGINE_REACHER_REAL_CHECKS` është i fikur;
  - kufiri i shërbimit: 60 kontrolle në minutë, 10.000 në ditë;
  - para kontrollit të parë të vërtetë duhen `RCH__HELLO_NAME` dhe
    `RCH__FROM_EMAIL`, me emrin e serverit.
- **Tabelat** (faza 1): `email`, `domain_mail` (MX, ofruesi, catch-all,
  formati i mësuar) dhe `send_event` (ngjarjet e Instantly-t).
  - Statuset e planit janë aty: unchecked, valid, catch_all, invalid,
    risky, unknown, bounced.
  - Baza s'lejon email personal pa person, as status të kontrolluar pa
    datë.
- **Historia** (faza 2, te Mac-u):
  - 4.644 drejtues;
  - 1.705 email-a personalë "valid" nga Dropcontact-i, me datën e vërtetë
    të kontrollit. 491 prej tyre janë më të vjetër se 90 ditë;
  - 7 personalë të pakontrolluar dhe 1.879 të përgjithshëm (info@ ...);
  - 343 domain-e catch-all, me ditën kur u gjetën.
- **Email-at e publikuar** (faza 4): adresat e Impressum-it ruhen me
  `origin = published`, të pakontrolluara. Adresa i jepet një personi vetëm
  kur i përshtatet emrit të tij. info@, kontakt@ e të ngjashme janë të
  firmës (`is_generic`, 97 fjalë).
- **Regjistri i Dropcontact-it** (`pipeline/dropcontact_register.py`):
  - lexon dosjet `laeufe/leadquellen/*-dropcontact-*/` (`request-id.json`,
    `ergebnisse.json`, `paid-not-sendable.json`);
  - për çdo person thotë: ripërdore, mos pyet ose pyet;
  - rregulli i 90 ditëve dhe domain-et catch-all janë brenda.
- **Instantly** [verifikuar sot te përshkrimi publik i API-së]:
  `POST /api/v2/leads/list` jep për çdo kontakt të një fushate:
  - statusin (-1 = u kthye, -2 = u çregjistrua);
  - datën e kontaktit të fundit dhe numrin e përgjigjeve;
  - ofruesin e postës.

  Pra historia e kthimeve lexohet pa ndryshuar asgjë.
- **Përgjigjja e Reacher-it** [verifikuar sot te README i v0.11.11]:
  - `is_reachable`: safe, risky, invalid ose unknown;
  - te `smtp`: `is_catch_all`, `is_deliverable`, `is_disabled` dhe
    `has_full_inbox`.
- **Punët në sfond** (`lead_engine/jobs.py`): çdo hap ruhet në bazë dhe
  vazhdon pas rënies. Mungon ende "provo më vonë" pa u numëruar si dështim.
  Na duhet për greylisting dhe për kufijtë (hapi 1).

## Vendimet që duhen, me rekomandimin tim

Plani ndërtohet sipas rekomandimeve, përveç aty ku thua tjetër.

**V1. Kush merr kandidatë.**

- (a) [rekomandim] Vetëm drejtuesit e firmave që janë gati për fushatë,
  përveç email-it:
  - profili "po" (me `--profile`, si te faza 5) dhe automatizimi "s'është
    vetë ofrues";
  - firma ka domain dhe s'është te bllokimet;
  - personi s'e ka lënë firmën dhe s'ka email personal "valid" më të ri se
    90 ditë.
- (b) Të gjithë drejtuesit e bazës.

Pse (a): çdo kandidat më vonë do kontroll te serveri i postës. Sa më pak
kontrolle, aq më pak rrezik që na bllokojnë.

**V2. Në cilin domain ndërtohet adresa.** [rekomandim]

Radha:

1. domain-i i email-ave personalë që i njohim te firma (nga historia ose
   Impressum-i);
2. domain-i i email-ave të përgjithshëm të publikuar (info@ ...), kur
   s'është ai i faqes;
3. domain-i i faqes.

Kandidatë marrin vetëm domain-et me server poste (MX). Posta falas
(gmail.com, web.de, gmx.de, t-online.de e të ngjashme) s'merret kurrë.
Aty s'ka format firme, dhe `hans.mueller@t-online.de` do të ishte kutia e
dikujt tjetër.

Pse: te 10 % e personave posta rri gjetiu (0.3). Me domain-in e duhur,
hamendja e parë rritet nga 33,4 % në 36,8 %, kurse brenda 5 nga 78,8 % në
87,3 %.

**V3. Mësimi i formatit.** [rekomandim]

- **Provat për një domain:**
  - email-at personalë "valid" të historisë (Dropcontact-i);
  - email-at personalë të publikuar te Impressum-i dhe te faqja kryesore;
  - më vonë, dërgimet pa kthim të Instantly-t (V10).

  Adresat invalid, bounced dhe catch-all s'janë provë.
- **Domain me prova:** formatet e para atje vijnë të parët, sipas sa herë u
  panë. Siguria (`format_confidence`) rritet me numrin e provave dhe bie kur
  provat s'pajtohen.
- **Domain pa prova:** renditja e përgjithshme nga të gjitha provat. Sot
  ajo është: emri.mbiemri, e.mbiemri, mbiemri, emri, inicialet.
- **Statistikat sipas ofruesit** llogariten dhe dalin te raporti. Hyjnë në
  renditje vetëm nëse prova pa server (V11) tregon se e përmirësojnë. Te
  testi 0.3 s'e përmirësuan.
- Çdo provë ruhet te `domain_mail.format_evidence`: adresa, burimi dhe
  data.
- **Faqja kryesore** (faza 5) lexohet me rregullat e fazës 4 për email-at
  personalë. Faqet "Team" dhe "Kontakt" s'merren në këtë fazë, sepse duan
  vizita të reja. I masim më vonë, nëse raporti tregon se mungojnë prova.

**V4. Kandidatët.** [rekomandim]

- Deri në **5 për person** (0.3: brenda 5 hamendjeve 78,8–87,3 %). Numri
  ndryshohet me një parametër.
- Umlautet vetëm si ue/oe/ae, përveç kur domain-i ka provë për formën
  tjetër (0.3: 399 nga 401).
- **Hiqet kandidati që duket si kuti e firmës.** Inicialet e "Ingo Tamm"
  japin `it@`, ato të "Hans Richter" `hr@`. Kontrollohet me të njëjtën
  listë si te faza 4.
- **Hiqet kandidati që e jep edhe një drejtues tjetër i së njëjtës firmë.**
  Dy "Thomas" japin `thomas@`, dhe një kuti e përbashkët s'është
  personale.
- Hiqen adresat dhe domain-et e bllokuara.
- Personi pa emër ose pa mbiemër s'merr kandidatë; del te raporti.
- Prokuristët s'kanë kandidatë: ata s'ruhen fare.

**V5. Ku ruhen kandidatët.**

- (a) [rekomandim] Kandidatët hyjnë te tabela `email`:
  - `origin = generated`, `status = unchecked`;
  - `method` = formati dhe prej nga u mësua, p.sh. "first.last, domain"
    ose "first.last, overall";
  - `confidence` = sa gjasë ka, sipas provës pa server;
  - data e krijimit është data e ndërtimit.

  Një tabelë e re, `email_check`, ruan çdo kontroll veç e veç: kur, kush
  (Reacher, Dropcontact, Instantly ose domain-i), përgjigjen e plotë dhe a
  duhet provuar prapë. Te `email` mbetet përgjigjja e fundit.
- (b) Një tabelë e veçantë për kandidatët. Te `email` hyn vetëm ai që del
  "valid".

Pse (a):
- skema e fazës 1 e ka parashikuar këtë (`origin = generated`);
- kandidati "invalid" mbetet si provë, që të mos kontrollohet prapë brenda
  90 ditëve;
- faza 7 i filtron të gjitha në një vend.

Kandidati i pakontrolluar s'del kurrë në listë dërgimi.

**V6. Kontrolli i kutisë.** [rekomandim]

- Pa serverin dhe pa fjalën tënde, asnjë kontroll i vërtetë. Çelësi mbetet
  i fikur, dhe kodi provohet me Reacher të shpikur.
- Kontrollohen të gjitha adresat personale të pakontrolluara: së pari ato
  të publikuara, pastaj kandidatët.
- Kandidatët e një personi kontrollohen me radhë. **Kontrolli ndalet te i
  pari "valid"**, që të mos pyetet më shumë se duhet.
- Kur domain-i del catch-all, ndalet për tërë domain-in (V8).
- Si e lexojmë përgjigjen (fushat janë verifikuar; leximi provohet te
  matja e parë):

  | Reacher | te ne |
  |---|---|
  | safe | valid |
  | risky, me `is_catch_all` | catch_all |
  | risky tjetër (kutia plot, kutia e çaktivizuar) | risky |
  | invalid | invalid |
  | unknown | unknown, provohet prapë sipas V7 |

- Një gabim i Reacher-it ose i rrjetit s'bëhet kurrë "invalid". Kështu
  punon edhe sot `reacher.py`.
- **Matja e parë e vërtetë**, e vogël, rreth 50 kontrolle:
  - kutia jonë e provës, dhe një adresë që s'ekziston te domain-i ynë;
  - adresa me përgjigje të njohur (Dropcontact "valid", më të reja se 90
    ditë) te Microsoft 365, Google, IONOS, Strato dhe të tjerë.

  Ajo tregon a japin Microsoft-i dhe filtrat e spamit përgjigje të qartë.
  Pret serverin dhe fjalën tënde veç.

**V7. Kufijtë dhe riprovimi.** [rekomandim; numrat janë supozim dhe
ndryshohen me parametër]

- Për çdo domain poste: më së shumti 3 kontrolle në orë dhe 10 në ditë.
- Për çdo ofrues të madh (Microsoft 365, Google, IONOS, Strato): më së
  shumti 30 në orë. Serverët e tyre i shohin bashkë kontrollet tona për të
  gjitha firmat.
- Kufiri i Reacher-it (60 në minutë, 10.000 në ditë) mbetet si rrjetë e
  dytë.
- **Përgjigje e përkohshme** (greylisting, kod 4xx, s'u përgjigj në kohë):
  provohet prapë pas 15 minutash, pastaj pas 1 ore, pastaj pas 4 orësh.
  Pas tri herësh mbetet "unknown", kurrë "invalid".
- Kufijtë dhe riprovimet ruhen në bazë, që një rinisje të mos i harrojë.
- **Ndalja vetë:** kur një ofrues jep më shumë se gjysmën "unknown" brenda
  një ore, ose s'na lejon lidhjen, vrapimi ndalet për atë ofrues dhe e
  shkruan te raporti. Kjo është shenja se po na bllokojnë.

**V8. Catch-all, 90 ditët, bounced.** [rekomandim]

- **Catch-all:**
  - 343 domain-et e historisë vlejnë catch-all për 90 ditë nga data e
    tyre. Gjatë asaj kohe aty s'bëhet asnjë kontroll;
  - adresa catch-all s'është kurrë "valid". Për çdo person ruhet vetëm
    hamendja e parë, si "catch_all", veç;
  - ato dalin vetëm në fushatë të veçantë dhe vetëm me fjalën tënde
    (fazat 7–8).
- **90 ditët:**
  - kontrolli më i vjetër se 90 ditë quhet i vjetruar. Adresa kontrollohet
    prapë para dërgimit, me të njëjtën rrugë. Kjo vlen edhe për 491
    email-at e historisë;
  - kandidati "invalid" s'kontrollohet prapë para 90 ditëve.
- **Bounced:**
  - është përfundimtar për atë adresë. Një kontroll i ri s'e bën "valid";
  - s'e prish domain-in. Formati i domain-it humb vetëm provën e asaj
    adrese.

**V9. Dropcontact-i si rezervë.**

- (a) [rekomandim] Ndërtohet në këtë fazë, **i fikur**. Çdo vrapim do
  fjalën tënde, me numrin e personave dhe kufirin e kredive para.
  - Pyeten vetëm personat që motori s'i zgjidhi: të gjithë kandidatët u
    kontrolluan, asnjë s'doli "valid", dhe domain-i s'është catch-all.
  - Gjithmonë përmes regjistrit. Kush u pyet brenda 90 ditëve s'pyetet
    prapë, dhe në domain catch-all s'pyetet askush.
  - Përgjigjet shkruhen në një dosje me formatin që e lexon regjistri
    (`laeufe/leadquellen/<data>-lead-engine-dropcontact/`). Kështu edhe
    zinxhiri i vjetër i sheh pagesat.
  - Klienti i Dropcontact-it i zinxhirit të vjetër përdoret ashtu si është,
    pa ndryshim.
  - Adresat e kthyera bëhen provë formati.
- (b) Pritet deri pas matjes së parë të vërtetë.

**V10. Historia e Instantly-t.**

- (a) [rekomandim] Në këtë fazë ndërtohet vetëm leximi i historisë: për
  fushatat tona, cili kontakt u dërgua, u kthye, u përgjigj ose u
  çregjistrua. Ruhet te `send_event`.
  - Klienti di vetëm të lexojë. S'ka asnjë funksion për të nisur,
    ndryshuar ose shtuar diçka.
  - Leximi i parë bëhet me fjalën tënde.
  - Adresa e kthyer bëhet "bounced".
  - Adresa e dërguar pa kthim pas 7 ditësh [supozim] bëhet provë e fortë
    formati.

  Lidhja e rregullt me Instantly-n, fushatat dhe dërgimi mbeten te faza 8.
- (b) E gjitha mbetet te faza 8.

**V11. Prova pa server, para matjes së vërtetë.** [rekomandim]

Te Mac-u, falas, pa pyetur asnjë server poste:

- Çdo email i njohur (Dropcontact "valid" dhe i publikuar) fshihet
  përkohësisht. Formati mësohet nga të tjerët, dhe matet sa larg del
  adresa e vërtetë: hamendja e parë, brenda 3, brenda 5.
- Krahasohet me testin 0.3, me dhe pa statistikat e ofruesve, dhe me dhe
  pa domain-in e postës nga email-at e publikuar.

Kjo tregon çka jep motori para çdo kontrolli. Pjesa e serverit matet
vetëm te matja e parë (V6).

## Hapat, secili me provën e vet

1. **Paketa dhe skema.**
   - `dnspython` 2.9.2, licenca ISC [verifikuar te PyPI sot].
   - Një hap migrimi: tabela `email_check`, dhe data e leximit të MX-it te
     `domain_mail`.
   - "Provo më vonë" te punët në sfond, pa u numëruar si dështim.
   - *Prova:* migrimi shkon para dhe prapa; testet e skemës dhe të punëve.
2. **MX dhe ofruesi** (`lead_engine/mail_dns.py`).
   - Pyet vetëm DNS-in. Përgjigjja vlen 30 ditë [supozim].
   - *Prova:* DNS i shpikur. Testet s'pyesin asnjë DNS të vërtetë.
3. **Provat dhe mësimi i formatit** (V3), bashkë me email-at e faqes
   kryesore.
   - *Prova:* të dhëna të shpikura; vrapimi i dytë s'ndryshon asgjë;
     adresat invalid, bounced dhe catch-all s'hyjnë si provë.
4. **Kandidatët** (V1, V2, V4, V5).
   - *Prova:*
     - emra me umlaut, ß, tituj, vizë, emra të dyfishtë dhe "von";
     - `it@` dhe `hr@` hiqen;
     - dy persona me të njëjtin kandidat;
     - bllokimet;
     - kush ka "valid" të ri s'merr kandidatë;
     - posta falas s'merret.
5. **Prova pa server** (V11), si nënkomandë `backtest`.
   - *Prova:* të dhëna të shpikura me përgjigje të njohur.
6. **Kontrolli** (V6, V7).
   - *Prova* me Reacher të shpikur:
     - valid, invalid, catch-all, greylisting, unknown, gabim rrjeti;
     - rinisja pas rënies vazhdon aty ku mbeti;
     - kufijtë për domain dhe për ofrues; ndalja vetë;
     - me çelësin e fikur s'del asgjë jashtë.
7. **90 ditët** (V8): rikontrolli i të vjetruarve.
   - *Prova:* data të shpikura.
8. **Dropcontact-i si rezervë** (V9), i fikur.
   - *Prova:*
     - Dropcontact i shpikur;
     - regjistri i vërtetë (`load_register`) i lexon dosjet tona;
     - askush s'pyetet dy herë, dhe domain-i catch-all s'pyetet;
     - pa kufi kredish, komanda refuzon.
9. **Historia e Instantly-t** (V10), vetëm lexim.
   - *Prova:* HTTP i shpikur. Klienti s'ka asnjë rrugë tjetër përveç
     leximit.
10. **Komanda dhe raporti:** `werkzeuge/lead-engine-emails.py`.
    - Nënkomandat: `mx`, `learn`, `candidates`, `backtest`, `verify`,
      `recheck`, `dropcontact`, `instantly-history`.
    - Me `--dry-run`, `--zone`, `--profile`, `--minutes` dhe `--again`.
      Kopja ruajtëse dhe kontrolli para e pas, si te fazat 3–5.
11. **Te Mac-u (6A)**:
    - importi i historisë prapë (pa pagesë), që të hyjnë edhe përgjigjet e
      Dropcontact-it pas 16.12;
    - `mx`, `learn`, `candidates` dhe `backtest`;
    - raporti te `docs/lead-engine-faza6-raport.md`.
12. **Me serverin (6B)**: matja e parë (V6), pastaj kontrolli. Secili me
    fjalën tënde.
13. **Mbyllja.** Vrapon gjithë suita e testeve dhe përditësohet
    `project-context.md`.

## Çka s'bëhet

- Asnjë email s'dërgohet dhe asnjë fushatë s'preket. Te Instantly vetëm
  lexim, me fjalën tënde.
- Asnjë server poste s'pyetet pa serverin tonë (IP, reverse DNS, porta 25)
  dhe pa fjalën tënde. Çelësi i kontrolleve të vërteta mbetet i fikur.
- Asnjë kredit i Dropcontact-it pa fjalën tënde dhe pa regjistrin.
- Catch-all s'është kurrë "valid". Email i përgjithshëm s'jepet kurrë si
  personal.
- Asgjë s'fshihet. Kandidatët "invalid" mbeten si provë.
- Zinxhiri i vjetër s'ndryshon. Prej tij përdoren, ashtu si janë, regjistri
  dhe klienti i Dropcontact-it.
- Kufirin e email-ave të kthyer e cakton ti para dërgimit të parë (faza 8).
- Faqet "Team" dhe "Kontakt" s'merren (V3).

## Ku punohet

- **Këtu (Windows): kodi dhe testet**, me të dhëna të shpikura.
- **Te Mac-u: hapi 11.** Jashtë pyetet vetëm DNS-i, falas. Leximi i
  Instantly-t dhe Dropcontact-i vetëm me fjalën tënde.
- **Te serveri me qira: hapi 12**, pas porosisë, reverse DNS-it dhe fjalës
  tënde.

## Kosto, koha, rreziqet

- **Kosto:**
  - DNS-i, mësimi, kandidatët dhe prova pa server: 0;
  - Reacher-i: 0 për licencën. Serveri kushton rreth 75 € në muaj (vendimi
    i serverit, i hapur që nga 16.12);
  - Dropcontact-i: një kredit për çdo adresë të kthyer, edhe për
    catch-all (rregulli i 29.09). Vetëm me fjalën tënde;
  - leximi i Instantly-t: 0;
  - proxy-ja e Reacher-it (nga 49 $ në muaj) vetëm nëse matja e parë
    tregon se Microsoft-i na bllokon.
- **Koha:**
  - ndërtimi: rreth 6–8 ditë pune [supozim];
  - kontrolli i vërtetë: me kufijtë e V7 dhe 2–3 kontrolle për person
    [supozim], rreth 2.000 persona zgjasin rreth 3 ditë. Ngadalë e mban
    Microsoft-i: 45 % e personave, 30 kontrolle në orë.
- **Rreziqet:**
  - **Microsoft 365** (45 % e personave) mund të mos japë përgjigje të
    qartë. Atëherë motori gjen pak atje. Matja e parë e tregon; pastaj
    zgjedh ti: proxy ose më shumë Dropcontact.
  - **IP-ja e serverit mund të bllokohet** nga shumë kontrolle. E mbrojnë
    kufijtë e ulët dhe ndalja vetë. Email-at dërgohen përmes Instantly-t,
    nga kutitë dërguese, jo nga kjo IP.
  - **"Valid" s'është garanci dërgimi.** Prandaj vlejnë kufiri i
    kthimeve dhe dërgimi i parë i vogël (rregulli i 15.12).
  - **Provë e gabuar formati**, p.sh. adresa e vjetër e dikujt që iku.
    Provë janë vetëm adresat "valid" dhe të publikuara, dhe siguria bie
    kur provat s'pajtohen.
  - **Mbrojtja e të dhënave:** plani (pjesa 16) kërkon burimin dhe datën
    për çdo të dhënë personale, dhe bllokimet para çdo hapi. Të dyja
    ruhen: `origin`, `method`, data e krijimit dhe `email_check`.

## Skedarët e rinj (të planifikuar)

- Një hap migrimi: `email_check`, dhe data e MX-it te `domain_mail`.
- `lead_engine/mail_dns.py`: MX-i dhe ofruesi.
- `lead_engine/email_learn.py`: provat dhe mësimi i formatit.
- `lead_engine/email_candidates.py`: kandidatët.
- `lead_engine/email_verify.py`: kontrolli, kufijtë, riprovimi.
- `lead_engine/dropcontact_fallback.py`: rezerva, përmes regjistrit.
- `lead_engine/instantly_history.py`: leximi i historisë.
- `lead_engine/emails_command.py` dhe `werkzeuge/lead-engine-emails.py`:
  komanda.
- Ndryshime të vogla:
  - `lead_engine/jobs.py`: "provo më vonë";
  - `lead_engine/reacher.py`: leximi i përgjigjes;
  - `lead_engine/mail_provider.py`: posta falas.
- Testet e tyre te `tests/`.
- `requirements-lead-engine.txt`: `dnspython`.

## Çka u ndërtua (21.12.2026, në Windows)

Pjesa 6A është ndërtuar. Gjithçka u provua me të dhëna të shpikura: asnjë
DNS, server poste, Dropcontact apo Instantly i vërtetë s'u pyet, dhe asnjë
email s'u dërgua.

**Skedarët:**

- `lead_engine/migrations/versions/9b3f6d2a8c41_the_checks_of_the_addresses.py`:
  tabela `email_check` dhe kolona `domain_mail.mx_checked_at`.
- `lead_engine/jobs.py`: "provo më vonë" (`Later`), që s'numërohet si
  dështim. `run_job(wait=True)` i pret hapat që presin, brenda kohës së
  dhënë.
- `lead_engine/home_emails.py` (hapi 3): adresat e faqeve kryesore të
  ruajtura që nga faza 5. S'vizitohet askush.
- `lead_engine/mail_dns.py`: MX-i dhe ofruesi.
- `lead_engine/email_learn.py`: provat, mësimi i formatit dhe prova pa
  server (`backtest`).
- `lead_engine/email_candidates.py`: kandidatët.
- `lead_engine/email_verify.py`: kontrolli, kufijtë, riprovimi dhe
  rikontrolli pas 90 ditëve.
- `lead_engine/dropcontact_fallback.py`: rezerva, përmes regjistrit të
  vjetër.
- `lead_engine/instantly_history.py`: leximi i historisë.
- `lead_engine/emails_command.py` dhe `werkzeuge/lead-engine-emails.py`:
  komanda me nëntë nënkomanda (`home-emails`, `mx`, `learn`, `backtest`,
  `candidates`, `verify`, `recheck`, `dropcontact`, `instantly-history`).
- Ndryshime të vogla:
  - `email_format.spell()`;
  - `mail_provider.py`: posta falas dhe ofruesit e mëdhenj;
  - `impressum_rules.page_addresses()`: adresat e tërë faqes;
  - `discovery.run_job(wait=...)`.
- `requirements-lead-engine.txt`: `dnspython==2.9.2`.
- `lead_engine/reacher.py` s'u desh të ndryshohej. Leximi i përgjigjes
  së Reacher-it rri te `email_verify.outcome_of()`.

**Vendime të vogla gjatë ndërtimit.** Secili ka arsyen e vet; e ndryshoj
nëse s'të pëlqen.

1. **Faqja kryesore, adresat e përgjithshme.** `info@` merret vetëm kur
   është në domain-in e vetë firmës. Faqja kryesore shpesh e tregon edhe
   adresën e dizajnerit. Po ta merrnim si të firmës, domain-i i tij do të
   bëhej domain-i postar i firmës (V2).
2. **Faqja kryesore, adresat personale.** I jepen drejtuesit vetëm kur
   janë qartë të tij, si te faza 4. P.sh. `anna@` te një firmë me dy
   drejtues s'i jepet askujt, vetëm numërohet.
3. **Emri me një shkronjë** ("X.") merret si inicial. Ai drejtues s'merr
   kandidatë.
4. **Kufijtë e kontrollit** (3 në orë dhe 10 në ditë për domain, 30 në orë
   për ofruesit e mëdhenj) i numërojnë edhe pyetjet "provo më vonë".
   Serveri i sheh edhe ato si pyetje.
5. **Vazhdimi i kontrollit.** Një nisje e re për të njëjtën zonë e vazhdon
   vrapimin e ndërprerë. `--max-checks` i numëron të gjitha nisjet bashkë.
6. **Personi me adresë catch-all** (brenda 90 ditëve) ka mbaruar. S'i
   shënohen adresa të tjera catch-all në nisjet e radhës.
7. **Koha e pritjes.** Pa `--minutes`, kontrolli pret më së shumti 60
   minuta për serverët që thonë "provo më vonë". Pastaj ndalet dhe
   vazhdon te nisja tjetër.
8. **Kë pyet Dropcontact-i.** Vetëm drejtuesit që motori i provoi dhe s'i
   zgjidhi:
   - së paku një kandidat doli "invalid" ose "unknown";
   - asnjë adresë "valid", "catch_all" ose "risky";
   - s'ka mbetur asgjë për t'u kontrolluar.
9. **Domain-i catch-all i gjetur nga motori.** Kur motori e ka gjetur vetë
   domain-in catch-all brenda 90 ditëve, Dropcontact-i s'pyetet për të.
   Do të paguhej kredit për adresë që s'e dërgojmë. Kjo vlen krahas
   regjistrit, që i njeh vetëm gjetjet e Dropcontact-it.
10. **Dosjet e Dropcontact-it.**
    - Rrinë te `laeufe/leadquellen/lead-engine-dropcontact-<koha>/`, në
      formën e veglës së zonave. Kështu regjistri i vjetër i lexon, dhe
      askush s'paguhet dy herë.
    - `request-id.json` shkruhet menjëherë pas pagesës.
    - Një grup i paguar që s'mbaroi merret prapë falas te nisja tjetër. Në
      atë nisje s'paguhet asgjë e re.
11. **Kur Dropcontact-i s'pajtohet me kontrollin tonë.** Nëse ai thotë
    "valid" për një adresë që kontrolli ynë e gjeti "invalid", adresa
    mbetet "invalid". Përgjigja e tij ruhet te historiku i kontrolleve dhe
    del te raporti.
12. **Leximi i Instantly-t.**
    - Koha e kthimit dhe e çregjistrimit merret nga kontakti i fundit.
      Kështu leximi i dytë s'shton asgjë.
    - Adresa që hyn në bazë pasi është lexuar kthimi i saj shënohet
      "bounced" te leximi i radhës.
13. **Domain pa MX, por me adresë (A)** merret si domain pa server poste
    [rekomandim, si në plan].

**Testet:** 135 të reja, të gjitha kalojnë. Shih "Testet e fazës 6" më
poshtë.

## Radha te Mac-u (6A)

Çdo hap që shkruan bën më parë kopje ruajtëse. `--dry-run` vetëm numëron.

1. `git pull`, pastaj
   `.venv/bin/pip install -r requirements-lead-engine.txt` (shton
   `dnspython`).
2. `.venv/bin/python -m lead_engine.migrate upgrade`.
3. Nëse prej 16.12 ka përgjigje të reja të Dropcontact-it: importi i
   historisë prapë, pa pagesë:
   `.venv/bin/python werkzeuge/lead-engine-import-history.py --dry-run`,
   pastaj pa `--dry-run`.
4. Hapat falas, në këtë radhë:
   1. `werkzeuge/lead-engine-emails.py home-emails --zone 30` (s'viziton
      askënd);
   2. `mx --zone 30` (pyet vetëm DNS-in);
   3. `learn`;
   4. `candidates --zone 30 --dry-run`, pastaj pa `--dry-run`;
   5. `backtest`.
5. Raporti: `docs/lead-engine-faza6-raport.md`, me numrat e hapit 4 dhe
   krahasimin me fazën 0.
6. Hapat që dalin jashtë, secili vetëm me fjalën tënde:
   - `verify` dhe `recheck`: vetëm nga serveri me qira (6B), me çelësin e
     kontrolleve të vërteta të ndezur dhe me `--max-checks`.
     `--dry-run` mund të niset kudo;
   - `dropcontact`: `--dry-run` është falas. Pagesa vetëm me
     `--max-credits`;
   - `instantly-history`: leximi i parë. Edhe `--dry-run` e lexon
     Instantly-n, pa shkruar asgjë.

## Testet e fazës 6

Gjendja më 21.12.2026, në Windows.

**135 teste të reja, të gjitha kalojnë:**

| Skedari | Teste |
|---|---|
| `tests/test_lead_engine_mail_dns.py` | 17 |
| `tests/test_lead_engine_email_learn.py` | 23 |
| `tests/test_lead_engine_email_candidates.py` | 22 |
| `tests/test_lead_engine_email_verify.py` | 27 |
| `tests/test_lead_engine_dropcontact_fallback.py` | 11 |
| `tests/test_lead_engine_instantly_history.py` | 14 |
| `tests/test_lead_engine_home_emails.py` | 6 |
| `tests/test_lead_engine_emails_command.py` | 7 |
| `tests/test_lead_engine_jobs_later.py` | 8 |

- Firmat, drejtuesit dhe adresat e testeve janë të shpikura. I krijon
  ndihmësi i përbashkët `tests/lead_engine_people.py`. Domain-et janë
  `.example`; `gmail.com` dhe `t-online.de` dalin vetëm me emra të
  shpikur, te testet që provojnë se posta falas s'merret si domain i
  firmës.
- Asnjë test s'pyet DNS, Reacher, Dropcontact apo Instantly të vërtetë.
  Secili merr një zëvendësues të shpikur.
- `tests/test_lead_engine_schema.py` e njeh tabelën e re `email_check`.

**Tërë suita e projektit** (21.12, me fazën 6A): 3.048 kaluan, 460 u
kapërcyen, 50 ranë, 1 skedar s'u lexua.

- Te faza 5 ishin 2.913 kaluan, me po aq rënie dhe kapërcime. Shtesa
  është saktë 135, testet e reja.
- Asnjë rënie s'është te skedarët e fazës 6.
  - 47 janë te zinxhiri i vjetër, si te fazat 3–5. Atyre u mungojnë në
    Windows të dhënat e zonave ose funksionet e Unix-it (`os.WNOHANG`).
  - 3 janë të Lead Engine-it, po ato të vjetrat: dy kontrolle të lejeve
    të skedarit (0o600) dhe një test i API-së që pret "127.0.0.1".

**Skedari i punëve** (`tests/test_lead_engine_jobs.py`) s'lexohet dot në
Windows, sepse i duhet `signal.SIGKILL`, që Windows-i s'e ka. I nisur me
një zëvendësues: 33 kaluan, 3 ranë. Të trija janë testet që e vrasin
procesin e punës. Punojnë vetëm në Mac/Linux, si te fazat 3–5.

Te Mac-u suita niset prapë e plotë. Aty duhet të kalojnë edhe testet e
lejeve të skedarëve dhe të vrasjes së procesit.
