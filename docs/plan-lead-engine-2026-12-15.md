# Plani: Lead Engine (15.12.2026)

> **Gjendja: zëvendësuar më 15.12.2026 pasdite** nga plani i përditësuar
> i Dafinës, `docs/lead-engine-platform-plan-2026-12-15.md`. Rezultatet e
> fazës 0 dhe pyetjet e pjesës 4 mbeten si njohuri. Hapat e hapur të këtij
> plani nuk nisen.
>
> Më parë: propozim, i miratuar nga Dafina në mëngjes ("po vazhdo").
>
> Dokumenti i dizajnit është te `docs/lead-engine-design-2026-12-10.md`
> (kopje e dokumentit të claude.ai). Ky plan e merr atë dokument dhe e
> përshtat me kodin tonë dhe me rregullat e `AGENTS.md`. Kur dokumenti bie
> ndesh me një rregull, plani nuk vendos vetë: e shënon si pyetje për
> Dafinën (pjesa 4).

## Shkurt

- **Çka:** një listë e madhe e firmave gjermane (indeks), e ndërtuar një
  herë në muaj nga burime falas. Çdo zonë e re bëhet kërkim në bazë, pa
  vrapim të ri me pagesë. Email-in e gjen dhe e kontrollon motori ynë;
  Dropcontact-i mbetet vetëm për ata që motori s'i gjen.
- **Fazat:** 0 testet që vendosin → 1 indeksi → 2 motori i email-it dhe
  kërkimi → 3 prova në zonën 30 → 4 kalimi.
- **Hapi i parë:** dy teste falas, pa server: shpejtësia e shkarkimit nga
  arkivi Common Crawl (0.1a) dhe testi i formatit të email-it mbi adresat
  që i kemi (0.3).
- **Vendimet e Dafinës:** tetë pika (V1–V8, pjesa 4). Faza 0 mund të
  niset pa to; ato vendosen me raportin e fazës 0.

## Si lexohen shenjat

- **[provuar]** — e kam matur ose lexuar vetë, me datë.
- **[nga dokumenti]** — e thotë dokumenti i dizajnit; s'e kam provuar.
- **[supozim]** — mendimi im, pa provë ende.
- **[rekomandim]** — propozimi im; vendos Dafina.

## 1. Çka bën Lead Engine dhe si matet suksesi

Sot çdo zonë është vrapim i ri me pagesë: Apify e kërkon Maps-in prapë,
faqet lexohen prapë, Dropcontact-i paguhet për çdo adresë. Lead Engine e
kthen këtë. Tri idetë kryesore [nga dokumenti]:

1. **Impressum-i së pari, jo Maps-i.** Çdo faqe firme gjermane duhet ta
   ketë Impressum-in, me emrin, adresën dhe drejtuesit. Common Crawl (një
   arkiv publik e falas i faqeve të internetit) i ka miliona prej tyre.
   Leximi nga arkivi e shmang edhe bllokimin e faqeve live.
2. **Ndërtohet një herë, kërkohet sa herë të duash.** Firmat, personat dhe
   email-at ruhen me burimin dhe datën.
3. **Motori i email-it mëson nga dërgimet.** Adresa ndërtohet nga emri dhe
   formati i domain-it, pastaj kontrollohet. Çdo email i kthyer në
   Instantly e korrigjon formatin.

| | Sot | Me Lead Engine |
|---|---|---|
| Gjetja e firmave | Apify (Google Maps) për çdo zonë, plus OSM dhe Overture | Common Crawl, OSM, Overture; Google Places API vetëm për boshllëqe |
| Email-i | Dropcontact për çdo person | Motori ynë; Dropcontact vetëm për mbetjet |
| Zona e re | Vrapim i ri me pagesë | Kërkim në bazë |
| Personat | Një drejtues për firmë | Të gjithë drejtuesit, nëse vendos Dafina (V6) |

**Suksesi:** te prova në zonën 30 (faza 3), Lead Engine jep **më shumë
kontakte të gatshme për dërgim**, me **kosto më të ulët për kontakt**, dhe
**email-at e kthyer (bounce) mbeten nën kufirin** që e cakton Dafina
(dokumenti propozon 2 %). Asnjë rregull i `AGENTS.md` nuk thyhet pa
vendimin e saj. Zinxhiri i vjetër punon i paprekur derisa kjo të provohet.

## 2. Çka dimë tash (15.12.2026, falas, vetëm lexim)

**Common Crawl** [provuar]:

- Arkivi më i ri është `CC-MAIN-2026-47` (nëntor 2026).
- Lista e faqeve të tij (indeksi) ka 300 skedarë me 2,21 miliardë rreshta.
  Faqet `.de` rrinë në 14 skedarë: 102.488.500 rreshta, rreth 9 GB (një
  skedar i matur te 0.1a: 621 MB).
- Kur leximi bëhet paralel, arkivi përgjigjet "503 SlowDown" (ngadalëso),
  edhe me vetëm dy lidhje njëherësh. Kërkesat e vetme punojnë (1 MB në 0,2
  sekonda).
- Serveri i kërkimit të shpejtë të arkivit (CDX) nuk u përgjigj (504).
- Pra skedarët duhen shkarkuar një nga një, ngadalë. **Sa zgjat leximi i
  të gjitha faqeve Impressum gjermane nuk e dimë.** E mat faza 0.
  (Pas 0.1c: tre muaj arkiv bashkë kanë 1,18 milionë domain-e `.de` me
  faqe Impressum. Me një faqe në sekondë, pak nën ritmin që sot kaloi pa
  refuzim, leximi i tyre do të zgjaste rreth 14 ditë. Hollësitë te
  `docs/lead-engine-faza0-raport.md`.)

**Historia jonë te Dropcontact-i** [provuar, nga regjistri]:

- 3.638 persona të pyetur, 2.515 me email, te 2.508 domain-e. Pra
  **pothuajse një adresë për firmë**, sepse e pyesim vetëm drejtuesin e
  parë.
- Testi "fshihe një adresë dhe gjeje nga të tjerat e së njëjtës firmë"
  punon vetëm te 7 domain-e. Prandaj testi i email-it bëhet ndryshe (0.3).
- 343 domain-e catch-all të njohura (domain që i pranon të gjitha adresat,
  pra adresa s'mund të kontrollohet).

**Grupi i provës, zona 30 (Hannover)** [provuar], listat më të reja të
01.12.2026:

| lista | Versandfertig | Zur Kontrolle | Bezahlt, nicht versandfähig |
|---|---|---|---|
| `IT-Liste-Emails-Zona30-FERTIG-20261201-1026.xlsx` | 29 | 23 | 1 |
| `Prozess-Liste-Emails-Zona30-FERTIG-20261201-0835.xlsx` | 5 | 5 | 2 |
| `Beratung-Liste-Emails-Zona30-FERTIG-20261201-0837.xlsx` | 21 | 21 | 1 |

Plus dosjet e zonës 30 te `laeufe/leadquellen/` (Maps, OSM, Overture,
Dropcontact).

**Serveri dhe kodi** [provuar]:

- Serveri ynë i vetëm është `prod-srv01-automations` te Hetzner. Aty punon
  ndërfaqja e ekipit, me Postgres 16 (pa PostGIS).
- A është e hapur porta 25 (i duhet kontrollit të kutive postare) nuk e
  dimë. [supozim] Hetzner-i zakonisht e mbyll për serverët cloud dhe e hap
  vetëm me kërkesë.
- `pipeline/senders/instantly.py` i krijon fushatat si **Draft** (të
  fjetura) dhe nuk i aktivizon pa leje.
- Paketat Python: `duckdb`, `psycopg`, `openpyxl` janë. Mungojnë `warcio`,
  `splink`, `spacy`, `sentence-transformers`, `libpostal`, `dnspython`,
  `scrapy`, `playwright`.

**Numrat e dokumentit që s'i gjej te shënimet tona** [nga dokumenti]:
"burimet falas arrijnë 60 % (IT) dhe 41 % (konsulentët)" dhe "rreth 1.660
firma IT humbin nga bllokimi". Faza 0 i mat prapë për zonën 30.

## 3. Çka propozoj ndryshe nga dokumenti, dhe pse [rekomandim]

Dokumenti vetë e vë në vend të parë "sa më pak mjete". Prandaj propozoj
të nisim pa disa mjete që ai i përmend, dhe t'i shtojmë vetëm kur një test
tregon se na duhen.

| mjeti te dokumenti | propozimi | pse |
|---|---|---|
| PostGIS | jo në fillim | Zonat tona janë lista kodesh postare. Rrethi rreth një pike llogaritet edhe pa të. Postgres-i që e kemi mjafton. |
| Splink (bashkim automatik) | jo | Rregulli ynë e ndalon bashkimin automatik (V2). |
| spaCy, libpostal | jo në fillim | Impressum-i ka rreshta të qartë ("Geschäftsführer:", "30159 Hannover"). Rregullat plus Haiku mjaftojnë. [supozim] libpostal është i rëndë, me rreth 2 GB të dhëna. |
| sentence-transformers | jo në fillim | Rregullat me fjalë kyçe plus Haiku për të pasigurtit, një herë për firmë. |
| Scrapy, Playwright | jo | E kemi `pipeline/website.py` me `host_limiter` dhe Chrome-in rezervë, të provuar. |
| kodi i CompanyScout | jo | S'është në këtë makinë, dhe rregulli i 10.12 thotë se nga CompanyScout merret vetëm Overture-i. Mësimin e formatit të email-it e shkruajmë vetë; është pjesë e vogël. |

**Ku punohet:**

- Kodi i ri në anglisht, në paketën e re `lead_engine/`, me teste te
  `tests/`.
- Të dhënat e provës te `laeufe/lead-engine/` (jashtë git-it).
- Gjatë fazave 0–3 baza është Postgres-i lokal (Docker,
  `coldmail-postgres`), me tabela të veta (skema `lead_engine`). Te serveri
  shkon vetëm në fazën 4, me fjalën e Dafinës.
- `master.db` dhe zinxhiri i vjetër nuk preken. `stamm.db` vetëm lexohet;
  firmat e reja shtohen aty vetëm në fazën 4, pa fshirë asgjë.
- Dega: `feature/lead-engine`, e hapur pasi Dafina t'i bëjë commit
  ndryshimet e sotme.

## 4. Vendimet e Dafinës

Faza 0 mund të niset pa to. Te secila shkruan kur duhet vendimi.

**V1. Besueshmëria apo kursimi** (para fazës 3)

- Dokumenti: kursimi së pari; motori ynë bëhet themeli i email-it.
- Rregulli ynë ("Zuverlässigkeit zuerst"): themeli janë shërbimet me
  pagesë që kontrollojnë vetë (Dropcontact). Pjesët e ndërtuara nga ne janë
  vetëm bonus i provuar.
- [rekomandim] Motori ynë mbetet bonus derisa faza 3 të provojë se është po
  aq i sigurt (bounce nën kufi). Vetëm atëherë Dafina e ndryshon rregullin,
  shprehimisht.

**V2. Bashkimi i firmave** (para fazës 1)

- Dokumenti: Splink; bashkim sipas numrit të regjistrit, domain-it, ose
  emrit plus kodit postar.
- Rregulli ynë (08.09): asgjë nuk bashkohet vetvetiu, as me emër plus kod
  postar. Bashkimi vetëm me dorë.
- [rekomandim] Mbetet rregulli. I njëjti domain = e njëjta firmë, si sot.
  Përputhjet sipas regjistrit ose emrit plus kodit postar dalin vetëm si
  propozime në një listë; njeriu i konfirmon me `set_alias()`.

**V3. Prokuristët** (para fazës 1)

- Dokumenti: Prokuristi është te lista e roleve.
- Rregulli ynë (26.11): Prokuristët nuk merren.
- [rekomandim] Mbetet rregulli ynë.

**V4. Kodi postar i Impressum-it si provë e zonës** (para fazës 1) —
vendimi më i madh

- Rregulli ynë (10.09): firma hyn në zonë vetëm me kod postar nga Maps,
  OSM, MailCom ose Overture.
- Problemi: firmat që i gjen vetëm Common Crawl (pa vend në hartë) kanë
  vetëm kodin e Impressum-it. Po s'u pranua ai, **Common Crawl nuk sjell
  asnjë firmë të re në zona**. Ndihmon vetëm te firmat që i kemi: Impressum-i
  lexohet pa bllokim.
- Kujdes: adresa e Impressum-it zakonisht është selia. Te firmat e vogla
  selia është zyra. Te firmat me degë, Impressum-i e tregon selinë, jo
  degën në zonë.
- [rekomandim] Pranohet si burim i ri, i shënuar "Impressum". Raporti i
  burimeve i tregon veç e veç firmat që hyjnë vetëm me të, që Dafina t'i
  shohë para dërgimit. Vendoset pas fazës 0, kur ta dimë sa firma të reja
  sjell.

**V5. Adresat catch-all** (para fazës 2)

- Sot paguhen e s'dërgohen (fleta "Bezahlt, nicht versandfähig").
- Dokumenti: mbahen, shënohen, dërgohen vetëm në fushatë të veçantë, nëse
  lejon Dafina.
- [rekomandim] Mbahen në bazë dhe dalin në fletë të veçantë. Nuk dërgohen
  derisa Dafina të vendosë ndryshe pas pilotit.

**V6. Një drejtues apo të gjithë** (para fazës 2)

- Sot: vetëm drejtuesi i parë sipas rolit, për t'i kursyer kreditet.
- Dokumenti: të gjithë drejtuesit në rolet e zgjedhura.
- [rekomandim] Baza i mban të gjithë. Kërkimi ka zgjedhjen "vetëm i pari"
  (si sot, e parazgjedhur) ose "të gjithë". A u shkruajmë dy-tre personave
  të së njëjtës firmë, vendos Dafina.

**V7. Instantly** (para fazës 2)

- Dokumenti: lista shkon drejt te Instantly si fushatë e fjetur, dhe
  rezultatet (dorëzuar / kthyer) lexohen mbrapsht.
- Te puna e Overture-s vlente "Instantly nuk preket fare".
- [rekomandim] Nuk shkruajmë kod të ri për Instantly. Lista del si Excel
  dhe kalon nëpër rrugën që ekziston sot (faqja e compaigns, fushatë Draft).
  Leximi i rezultateve, vetëm lexim, vjen në fazën 4 me fjalën e Dafinës.

**V8. Serveri për kontrollin e kutive postare** (para hapit 0.4)

Kontrolli "a ekziston kjo adresë" kërkon një server me portën 25 të hapur
dhe me emër të rregullt për IP-në (reverse DNS). Rrugët:

- a) Serveri ynë te Hetzner: pa kosto shtesë. Po aty punon ndërfaqja e
  ekipit: nëse IP-ja futet në ndonjë listë të zezë, e rrezikojmë serverin e
  punës. Porta 25 ndoshta duhet kërkuar.
- b) Një server i vogël i ri: rreth 10–50 € në muaj [nga dokumenti]. I
  ndarë nga puna e ekipit.
- c) Pa kontroll të kutisë: vetëm formati plus Dropcontact. Më e lirë, po
  atëherë motori ynë s'e zëvendëson dot Dropcontact-in.
- [rekomandim] b), te një ofrues që e hap portën 25 me kërkesë. Konfirmohet
  para marrjes me qira. Kush e merr (llogaria, pagesa) e vendos Dafina.

**Pagesat tjera.** Secila niset vetëm me numrat para dhe me fjalën e
Dafinës:

- **Google Places API:** 1.000 kërkesa në muaj falas, pastaj rreth 35 $
  për 1.000 [nga dokumenti]. Vetëm nëse faza 0 tregon boshllëqe. Kërkon
  llogari Google Cloud me kartë. Kushtet e Google-it lejojnë të ruhet gjatë
  vetëm ID-ja e vendit [nga dokumenti].
- **Haiku (AI):** për Impressum-et që rregullat s'i zgjidhin dhe për
  profilin e firmave të reja. Pikë krahasimi [provuar]: filtri i 10.12
  kushtoi 0,70 $ për 1.286 firma.
- **Dropcontact për mbetjet:** vetëm nëse faza 0 tregon se ia vlen;
  gjithmonë përmes regjistrit.
- **AWS**, vetëm nëse shkarkimi nga Common Crawl del shumë i ngadalshëm:
  leximi nga brenda AWS-it është shumë më i shpejtë. Kërkon llogari AWS.
  [supozim] Disa dollarë në muaj.
- **Anulimi i Apify-t:** vetëm në fazën 4.
- **Dërgimi i provës** në fazën 3: tekstet dhe "nise" nga Dafina.

## 5. Fazat dhe hapat

Çdo hap ka provën e vet. Hapi shënohet [x] vetëm kur prova është treguar.

### Faza 0 — Testet që vendosin (1–2 javë [nga dokumenti])

Qëllimi: ta dimë a ia vlen ndërtimi, para se të ndërtohet. Hapat 0.1–0.3
janë falas dhe nuk prekin askënd.

- [x] **0.1a Shpejtësia e shkarkimit.** Shkarkohet një nga 14 skedarët
  `.de` të indeksit, me një lidhje, ngadalë.
  Prova: MB në sekondë, sa herë "503", sa minuta për skedar. [supozim]
  Nëse një skedar zgjat më pak se rreth 15 minuta, të 14-tat bëhen brenda
  ditës.
  **Kryer 15.12.2026:** 621 MB për 15 sekonda, pa asnjë "503", rreshtat në
  disk njësoj si te koka e skedarit. Për indeksin s'na duhet AWS. Hollësitë
  te `docs/lead-engine-faza0-raport.md`.
- [x] **0.1b Indeksi `.de` në disk.** Të 14 skedarët te
  `laeufe/lead-engine/`, të plotë ose vetëm kolonat që na duhen (e tregon
  0.1a).
  Prova: numri i rreshtave = 102.488.500, si te matja e sotme.
  **Kryer 15.12.2026:** të 14 skedarët, të plotë, 8,6 GB për rreth 7
  minuta, pa asnjë "503". Rreshtat në disk: 102.488.500, saktë.
- [x] **0.1c Mbulimi i firmave që i njohim.** Për çdo firmë të zonës 30
  (tri listat FERTIG, plus firmat e dosjeve të Maps, OSM dhe Overture që e
  kaluan profilin): a ka faqe Impressum ose Kontakt në arkiv? Domain-et jo
  `.de` kontrollohen veç, me pak kërkesa.
  Prova: tabelë për profil: firma / me faqe në arkiv / %, dhe sa firma kanë
  domain jo `.de`. Nëse mbulimi del i ulët, provohen edhe 2–3 arkiva më të
  vjetra (falas, po më shumë shkarkim).
  **Kryer 15.12.2026:** nga 1.572 firmat e zonës 30, arkivi i nëntorit ka
  ndonjë faqe për 61,6 %, po faqen Impressum vetëm për 23,7 %. Te firmat e
  njohura IT del 17,8 %, Prozess 26,1 % dhe UB 20,1 %. Mbulimi është i ulët,
  prandaj sipas planit vjen prova me 2–3 arkiva më të vjetra. Ajo pret
  fjalën e Dafinës. Gjatë matjes arkivi na bllokoi me "403" për rreth 4–6
  minuta. Veglat tash ecin ngadalë dhe ndalen vetë pas tri refuzimeve.
  Hollësitë te `docs/lead-engine-faza0-raport.md`.
  **Prova me tre muaj, kryer 15.12.2026** (me fjalën e Dafinës, vetëm
  `.de`): nëntori, tetori dhe shtatori bashkë e ngrenë mbulimin e
  Impressum-it nga 23 % në 44 %. Te listat FERTIG del IT 68 % dhe UB 77 %.
  Çdo muaj i shtuar sjell më pak (+13, pastaj +10 pikë).
- [x] **0.1d Firmat që faqja live s'na i hapi.** Për firmat e zonës 30 ku
  leximi live dështoi, lexohet kopja e arkivit, një faqe në një kohë.
  Prova: sa prej tyre e kanë Impressum-in të lexueshëm në arkiv. Kjo e
  provon idenë e dokumentit për humbjet nga bllokimi.
  **Kryer 15.12.2026:** arkivi i shpëton pak. Te 21 firmat që e kaluan
  profilin po s'iu lexua Impressum-i, 2 kanë kopje të lexueshme. Te 263
  firmat pa tekst live, 21 kanë kopje të lexueshme. Një kopje lexohet për
  0,3 sekonda.
- [ ] **0.2 Firmat e reja (mostër 5 %).** Lexohen 5 % e faqeve Impressum
  gjermane të arkivit, ngadalë, dhe numërohen ato me kod postar të zonës 30
  që burimet tona s'i kanë. Profili gjykohet së pari me rregulla (falas).
  Gjykimi me AI kushton: numrat para, pastaj fjala e Dafinës.
  Prova: tabelë: faqe të lexuara, shpejtësia (faqe në orë), firma në zonën
  30, të reja / të njohura, dhe vlerësimi për 100 % (herë 20, me kufij).
  Shpejtësia tregon edhe sa do të zgjaste leximi i tërë Gjermanisë. Nëse
  mostra do të zgjaste më shumë se rreth një ditë, e zvogëlojmë dhe e themi.
- [x] **0.3 Testi i formatit të email-it** (pa server, pa kontaktuar
  askënd). Mbi 2.515 adresat që i ka gjetur Dropcontact-i: çdo adresë cilin
  format e ka (`emri.mbiemri@`, `e.mbiemri@`, `emri@` …), pasi
  emrat pastrohen (ü → ue, ß → ss, titujt, emrat e dyfishtë). Pastaj: sa
  herë do ta kishim qëlluar me hamendjen e parë, dhe sa herë brenda tri
  hamendjeve. Ndarë sipas ofruesit të postës (Microsoft 365, Google, IONOS,
  Strato …), që gjendet me pyetje DNS, falas.
  Prova: tabelë me përqindjet, plus 20 shembuj për t'i parë Dafina.
  Çka tregon: sa punë i mbetet kontrollit të kutisë. Nëse hamendja e parë
  qëllon, të themi, 60 %, pa kontroll do të ktheheshin 40 %.
  Kufiri i testit: mat vetëm personat ku Dropcontact-i gjeti adresë. Te
  1.123 të tjerët s'e dimë të vërtetën.
  **Kryer 15.12.2026:** mbi domain-in e faqes, hamendja e parë qëllon 33,4
  %, brenda 3 hamendjeve 61,8 %, brenda 5 hamendjeve 78,8 %. Te 10 % e
  personave posta rri në domain tjetër nga faqja. 45 % e personave janë te
  Microsoft 365, dhe të paktën 13,5 % pas filtrave të spamit. Pra pa
  kontrollin e kutisë (0.4) motori s'mjafton, dhe 0.4 është tash testi
  kryesor. Hollësitë te `docs/lead-engine-faza0-raport.md`.
- [ ] **0.4 Testi i kontrollit të kutisë (Reacher).** Pas vendimit V8 dhe
  me fjalën e Dafinës.
  - 0.4a Serveri: porta 25 e hapur dhe reverse DNS, të konfirmuara.
  - 0.4b Reacher (Docker) në server.
  - 0.4c Kontrolli i rreth 200 adresave që Dropcontact-i i gjeti, plus
    adresave tona të hamendësuara për po ata persona. Asnjë email nuk
    dërgohet; pak kontrolle për domain në orë.
  Prova: tabelë: njësoj / vetëm ne / vetëm Dropcontact / në kundërshtim /
  "s'dihet". Dhe: a i njeh Reacher-i si catch-all 343 domain-et që ne i
  dimë.
- [ ] **0.5 Raporti dhe vendimet.** Raporti te
  `docs/lead-engine-faza0-raport.md`, me çdo numër të shënuar si i provuar
  ose supozim.
  Pranohet kur: Dafina i ka rezultatet dhe ka vendosur: vazhdojmë si është
  shkruar, me ndryshime, apo ndalemi. Plus V1–V8 dhe pagesat e pjesës 4.

### Faza 1 — Indeksi (2 javë [nga dokumenti])

- [ ] **1.1 Tabelat** te Postgres-i lokal: `company`, `source_record`,
  `person`, `profile_result`, `domain_mail`, `email`, `send_event`,
  `search`. Çdo fakt me burimin dhe datën.
  Prova: testet i ngrenë tabelat në bazë prove; asnjë tabelë e vjetër s'preket.
- [ ] **1.2 Importi i të dhënave që i kemi:** `stamm.db` (`firma_uid`),
  skedarët MailCom, dosjet e vrapimeve (Maps, OSM, Overture, Impressum,
  Dropcontact). Kopje ruajtjeje para importit.
  Prova: numrat përputhen me burimet (p.sh. 2.515 email); importi i dytë
  s'ndryshon asgjë.
- [ ] **1.3 Puna 1: domain-et e Gjermanisë.** Common Crawl (`.de`, dhe jo
  `.de` nëse 0.1c tregoi se ia vlen), OSM dhe Overture për tërë
  Gjermaninë, MailCom. Google Places vetëm nëse u vendos.
  Prova: numri i domain-eve për burim dhe mbivendosja; zona 30 jep të
  njëjtat numra si te faza 0.
- [ ] **1.4 Puna 2: leximi i Impressum-it.** Kopja e arkivit së pari; faqja
  live vetëm kur s'ka kopje (me `host_limiter` dhe Chrome-in). Rregullat
  lexojnë emrin, formën juridike, regjistrin, adresën, email-at e publikuar
  dhe drejtuesit sipas rregullit të 26.11. Haiku vetëm për faqet që
  rregullat s'i zgjidhin, dhe vetëm për firmat që i duhen një kërkimi, që
  kostoja të mbetet e vogël.
  Prova: mbi 100 faqe të zonës 30 të kontrolluara me dorë: sa drejt i
  lexojnë rregullat emrat, rolet dhe kodin postar (tabela e saktësisë).
- [ ] **1.5 Puna 3: firmat.** I njëjti domain = e njëjta firmë, me
  `firma_uid` si sot. Përputhjet tjera dalin si listë propozimesh (V2).
  Prova: testi ekzistues "asnjë dy rreshta me të njëjtin `firma_uid` pa
  `set_alias`" mbetet i gjelbër; lista e propozimeve për zonën 30.
- [ ] **1.6 Zona si kërkim.** Zona = lista e kodeve postare (lista e
  Oliverit; për 40–69 lista e ndrequr), me provën e kodit sipas rregullit
  dhe sipas V4.
  Prova: raporti i burimeve për zonën 30, si `pipeline/zone_sources.py` sot.

Pranohet kur [nga dokumenti]: zona 30 ka numrin e firmave, pjesën me të
paktën një drejtues me emër, dhe listën e firmave që zinxhiri i vjetër s'i
kishte.

### Faza 2 — Motori i email-it dhe kërkimi (2 javë [nga dokumenti])

- [ ] **2.1 Mësimi i formatit** nga adresat e Dropcontact-it dhe adresat e
  publikuara në faqe. Ndarja sipas ofruesit të postës nuk bëhet: 0.3
  tregoi se s'e përmirëson hamendjen. Domain-i i postës merret nga email-i
  i publikuar te Impressum-i ose te faqja, kur ndryshon nga domain-i i
  faqes (0.3: 10 % e personave).
  Prova: testi 0.3, i përsëritur me kodin e ri, jep të njëjtat ose më mirë.
- [ ] **2.2 Adresat për çdo drejtues.** Kurrë `info@`, `kontakt@`,
  `office@` e të ngjashme.
  Prova: teste me emra të vështirë (umlaute, tituj, emra të dyfishtë) dhe
  me adresa të përgjithshme që duhet të refuzohen.
- [ ] **2.3 Kontrolli i adresave.** Serveri i postës i domain-it (MX) →
  prova catch-all → kontrolli i kutisë me Reacher, me kufij të sjellshëm.
  Gjendja: e vlefshme / catch-all / e kthyer / s'dihet, me metodën dhe
  datën. Kontrolli më i vjetër se 90 ditë përsëritet para dërgimit, si te
  regjistri.
  Prova: mostër e zonës 30, krahasuar me përgjigjet e Dropcontact-it.
- [ ] **2.4 Mbetjet te Dropcontact-i** (nëse u vendos): vetëm përmes
  regjistrit, me numrat para çdo vrapimi.
  Prova: vrapimi me `--nur-zeigen` para; asnjë person i paguar dy herë.
- [ ] **2.5 Puna 4: profili.** Rregullat e profilit ruhen si të dhëna
  (fjalë kyçe, kategoritë e Overture-s dhe OSM-së, pyetja për AI), me
  rregullat e `AGENTS.md` (softueri i vet jashtë etj.). Të pasigurtit marrin
  një thirrje Haiku, të ruajtur një herë për firmë dhe profil. Kontrolli i
  automatizimit njësoj.
  Prova: për zonën 30, gjykimi i ri kundrejt gjykimeve që i kemi; dallimet
  i sheh Dafina.
- [ ] **2.6 Formulari i kërkimit** te ndërfaqja (`web/`), në stilin e
  Wholix-it: rajoni (lista e kodeve, qyteti, Bundesland ose rreth), profili,
  forma juridike, rolet, cilësia e email-it, përjashtimet (firmat e
  kontaktuara, listat e bllokuara, ofruesit e automatizimit).
  Prova: foto ekrani, dhe kërkimi i zonës 30 që e jep listën.
- [ ] **2.7 Excel-i** në formatin e sotëm (Versandfertig / Zur Kontrolle /
  Bezahlt, nicht versandfähig, plus fleta catch-all sipas V5), me rregullat
  e sotme: listat e bllokuara, dhe personi në dy profile mbetet te Prozess.
  Prova: test që i krahason kolonat me listat FERTIG të sotme;
  `dublikata-mes-profileve.py` thotë "Pa perplasje".
- [ ] **2.8 Instantly** sipas V7.

Pranohet kur: kërkimi i zonës 30 jep një listë të plotë Excel, ku çdo email
është i kontrolluar dhe e ka burimin e vet.

### Faza 3 — Prova në zonën 30 (1 javë, plus 2 javë pritje [nga dokumenti])

- [ ] **3.1 Krahasimi.** Lista e Lead Engine kundrejt listës së vjetër të
  zonës 30: kontakte të gatshme, kosto për kontakt (AI, Dropcontact, pjesa
  e serverit), firma të reja.
  Prova: tabela e krahasimit dhe të dy skedarët Excel.
- [ ] **3.2 Dërgimi i vogël.** Rreth 100–200 adresa të kontrolluara nga
  Lead Engine, që s'u janë dërguar kurrë më parë, të pastruara nga
  dublikatat. Tekstet i miraton Dafina; nisja vetëm me "nise".
  [supozim] Me më pak se 100 adresa, një bounce e vetme e lëviz përqindjen
  më shumë se 1 %.
- [ ] **3.3 Dy javë pritje.** Bounce-et numërohen veç e veç sipas
  metodës: kontrolli i kutisë, Dropcontact, vetëm formati.

Pranohet kur [nga dokumenti]: më shumë kontakte të gatshme, kosto më e
ulët për kontakt, bounce nën kufirin e Dafinës.

### Faza 4 — Kalimi dhe mësimi

- [ ] **4.1 Rezultatet e Instantly-t mbrapsht** (vetëm lexim, me fjalën e
  Dafinës): dorëzuar / kthyer shkojnë te `send_event` dhe te formati i
  domain-it. Adresa e kthyer shënohet e keqe; herën tjetër provohet formati
  tjetër.
  Prova: pas pilotit, adresat e kthyera dalin të shënuara.
- [ ] **4.2 Puna 5: freskimi mujor.** Vetëm faqet e reja ose të ndryshuara
  (Common Crawl jep një shenjë për përmbajtjen e çdo faqeje). Drejtuesi që
  s'është më te Impressum-i shënohet "ka ikur".
  Prova: vrapimi i dytë mbi një arkiv më të ri ndryshon vetëm firmat e
  ndryshuara; test me një drejtues që ikën.
- [ ] **4.3 Te serveri, me cron** (me fjalën e Dafinës). Firmat e reja
  shtohen te `stamm.db`, pa fshirë asgjë.
  Prova: një cikël mujor i plotë pa punë dore, me log.
- [ ] **4.4 Kalimi.** Anulimi i Apify-t (vendim i Dafinës). Dropcontact-i
  vetëm për mbetjet ose aspak. Kodi i vjetër mbetet vetëm për lexim për një
  tremujor, pa u fshirë.

Pranohet kur: një cikël mujor i plotë kaloi, dhe lista e zonës 30 prej tij
ka cilësinë e pilotit.

## 6. Rregullat gjatë ndërtimit

- Asgjë nuk fshihet nga `stamm.db`, `historie.db` ose dosjet e vrapimeve.
  Kopje ruajtjeje para çdo importi.
- Çdo thirrje me pagesë dhe çdo dërgim: numrat para, pastaj fjala e
  Dafinës.
- Zinxhiri i vjetër punon i paprekur derisa faza 3 ta provojë Lead
  Engine-in. `zonen-komplett.sh` vetëm me `DRY_RUN=1`.
- Te Dropcontact-i shkohet vetëm përmes regjistrit.
- Çdo punë ka testet e veta; zona 30 është grupi fiks i provës.
- Asnjë fushatë nuk niset pa "nise" nga Dafina.
- Commit dhe push i bën vetëm Dafina.

## 7. Rreziqet

| rreziku | çka do të thotë | si e trajtojmë |
|---|---|---|
| Common Crawl na ngadalëson ("503") ose na bllokon ("403") | leximi i tërë Gjermanisë mund të zgjasë ditë | shkarkimi i skedarëve të mëdhenj me një lidhje punon: 0.1a dhe 0.1b pa asnjë "503". Por shumë kërkesa të vogla radhazi sjellin bllokim: më 15.12, 179 kërkime për rreth 4 minuta (rreth 1.800–2.000 kërkesa, 7–8 në sekondë [supozim]) sollën "403" për rreth 4–6 minuta. Tash veglat ecin rreth 10 herë më ngadalë, ngadalësojnë pas një refuzimi dhe ndalen vetë pas 3 refuzimeve radhazi. Te 0.2 (një kërkesë për çdo faqe) matet ritmi i sigurt para se të llogaritet koha; AWS si rrugë rezervë (me pagesë) |
| Arkivi s'i ka firmat e vogla | 0.1c: me një muaj arkiv, 23 % e firmave të zonës 30 kanë faqe Impressum; me tre muaj, 44 % | tre muaj arkiv bashkë; për pjesën tjetër OSM, Overture, MailCom dhe faqja live |
| Impressum = selia, jo dega | firmat me degë dalin në zonë tjetër ose mungojnë | V4; Maps, OSM dhe Overture mbeten burime |
| Porta 25, lista e zezë | kontrolli s'punon, ose IP-ja bllokohet | server i veçantë (V8); pak kontrolle për domain në orë |
| Microsoft 365 u përgjigjet të gjitha adresave njësoj | kontrolli s'vendos dot | statistika e formatit; Dropcontact për këta, nëse ia vlen |
| Catch-all | asnjë kontroll s'e konfirmon adresën | shënohet dhe s'dërgohet (V5) |
| Impressum i vjetër | drejtuesi mund të ketë ikur | freskim mujor; kontroll prapë brenda 90 ditëve |
| Rregullat e Impressum-it gabojnë | emra të gabuar në listë | Haiku për faqet e paqarta; saktësia matet te 1.4 |
| Ligji (UWG §7, GDPR) | dërgimi te firmat ka kufij; emrat janë të dhëna personale | si sot; çdo kontakt me burim dhe datë. Më shumë drejtues = më shumë të dhëna personale (V6) |
| Dy sisteme njëkohësisht | punë e dyfishtë për disa javë | zinxhiri i vjetër s'ndryshohet; Lead Engine ndërtohet veç |

## 8. Koha dhe kostoja (vlerësime)

Koha: dokumenti thotë rreth 6 javë. [supozim] Vlerësimi im është 8–11 javë,
sepse shkarkimi nga arkivi është i ngadalshëm, marrja e serverit varet nga
ofruesi, dhe disa vendime (V1–V8) vijnë në mes të punës.

| zëri | sot | me Lead Engine |
|---|---|---|
| gjetja e firmave | Apify, rreth 157 $ në tetor [nga dokumenti] | 0 $ për burimet kryesore; Google Places vetëm për boshllëqe |
| email-i | Dropcontact, 1 kredit për adresë, edhe për catch-all | 0 $ për kontrollet tona; Dropcontact vetëm për mbetjet |
| AI | Haiku për çdo firmë në çdo vrapim | Haiku vetëm aty ku rregullat s'vendosin, një herë për firmë |
| serveri | ekziston | plus 10–50 € në muaj [nga dokumenti] |

Kostoja e vërtetë për kontakt matet te faza 3.

## 9. Hapat e parë pas miratimit

1. Dega `feature/lead-engine`, pasi Dafina t'i bëjë commit ndryshimet e
   sotme.
2. Një task te Jira (projekti AP, në anglisht, me llogarinë e Dafinës),
   pasi të kontrollohet a ekziston ndonjë.
3. Hapat 0.1a dhe 0.3: falas, pa server.

## Ndryshimet e planit

- 15.12.2026 — plani i parë, për miratim.
- 15.12.2026 — Dafina e miratoi planin ("po vazhdo"). U kryen 0.1a dhe 0.3.
  Dy ndryshime nga rezultatet:
  - Indeksi `.de` është rreth 9 GB, jo 7, dhe shkarkohet shpejt me një
    lidhje. AWS nuk duhet për indeksin; mbetet rrugë rezervë vetëm për
    leximin e faqeve (0.2).
  - Testi i formatit tregoi se motori pa kontrollin e kutisë s'mjafton.
    Prandaj 0.4 (serveri, vendimi V8) është tash testi kryesor. Te hapi 2.1
    shtohet një pikë: domain-i i postës merret nga email-i i publikuar kur
    ndryshon nga faqja (10 % e rasteve). Dhe hiqet ndarja sipas ofruesit të
    postës, sepse s'e përmirëson hamendjen.
  - Taski te Jira s'u hap: çelësi i Jira-s nuk pranohet më (gabim 401).
    Pret një çelës të ri nga Dafina.
- 15.12.2026 — U kryen 0.1b, 0.1c dhe 0.1d, me fjalën e Dafinës ("po
  vazhdo"). Tre gjëra dolën:
  - Arkivi i një muaji ka faqen Impressum vetëm për rreth 1 nga 4 firma të
    zonës 30. Kjo e dobëson idenë që firmat e reja të gjenden nga arkivi.
    Para 0.2 vjen prova me 2–3 arkiva më të vjetra, që plani e kishte si
    rrugë për këtë rast. Kjo pret fjalën e Dafinës.
  - Arkivi bllokon kur pyetet shpejt ("403"). Rreziku te pjesa 7 u
    plotësua, dhe veglat tash ecin ngadalë dhe ndalen vetë.
  - Arkivi i shpëton vetëm rreth 1 nga 10 firma që faqja live s'na i hap.
    Si ndihmë është i lirë; si themel s'mjafton.
- 15.12.2026 — Prova me tre muaj arkiv (fjala e Dafinës: "po vazhdo"),
  vetëm `.de`. Me tetorin dhe shtatorin, mbulimi i Impressum-it u rrit nga
  23 % në 44 %, dhe te listat FERTIG në 68 % (IT) e 77 % (UB). Pra ideja
  e dokumentit vlen për rreth gjysmën e firmave, jo për të gjitha. Dy
  ndryshime:
  - 0.2 punon mbi tre muajt bashkë: 1,18 milionë domain-e `.de` me faqe
    Impressum. Mostra 5 % (rreth 59.000 faqe) zgjat rreth 16 orë me një
    faqe në sekondë, pak nën ritmin që sot kaloi pa refuzim. Para 0.2
    vendoset madhësia e mostrës.
  - Kokat e skedarëve lexohen tash ngadalë (10 njëherësh, 10 sekonda
    pushim), sepse skedarët `.de` mund të jenë kudo mes 300 skedarëve.
