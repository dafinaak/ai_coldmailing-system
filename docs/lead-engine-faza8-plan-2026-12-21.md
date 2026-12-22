# Plani i fazës 8: Instantly dhe kthimi i rezultateve (21.12.2026)

> **Gjendja: e miratuar nga Dafina më 22.12.2026 ("okay vazhdo") për hapat
> 1–10 në Windows, bashkë me V11, sipas rekomandimeve: kod dhe teste me një
> Instantly të shpikur, pa asnjë thirrje te Instantly i vërtetë, pa ngarkim
> dhe pa email.** Hapat 1–10 u ndërtuan më 22.12.2026 (shih "Çka u
> ndërtua" në fund). Hapi 11 bëhet te Mac-u. Kjo është faza 8 e planit
> `docs/lead-engine-platform-plan-2026-12-15.md`: pjesa 9 "Instantly
> Feedback Loop" dhe pjesa 14 "Phase 8". Shenjat janë si te fazat e
> mëparshme: **[provuar]**, **[nga dokumenti]**, **[supozim]**,
> **[rekomandim]**.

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
| **8** | **Instantly dhe kthimi i rezultateve** | **ky plan** |
| 9 | Përditësimi mujor dhe puna e rregullt | |

## Çka kuptova (për ta konfirmuar)

**Qëllimi** [nga dokumenti]: kontaktet e miratuara të një eksporti shkojnë
te një fushatë e fjetur te Instantly. Rezultatet e dërgimit (dërguar,
kthyer, përgjigje) kthehen te baza dhe e përmirësojnë motorin e email-it.

**Rregulli që s'preket** (AGENTS.md, 17.08.2026): asnjë fushatë s'niset
dhe asnjë email s'del pa fjalën tënde, çdo herë veç e veç. Ngarkimi i
kontakteve te një fushatë e fjetur s'është nisje.

**Kriteret e pranimit** [nga dokumenti], dhe si i plotësojmë:

| kriteri | si sigurohet |
|---|---|
| ngarkohen vetëm kontaktet e miratuara | vetëm rreshtat e një skedari të parë nga njeriu dhe të miratuar, që janë edhe në regjistrin e eksportit (V2) |
| dyfishat dhe të bllokuarit s'ngarkohen | kontrollet e fazës 7 përsëriten në çastin e ngarkimit (V5). Instantly kapërcen çdo kontakt që e ka tashmë (V6). |
| gabimet e ngarkimit gjurmohen | çdo ngarkim dhe çdo rresht ruhet, me përgjigjen e Instantly-t. Rinisja s'shton askënd dy herë. |
| rezultatet ruhen saktë | leximi i fazës 6 (`instantly-history`), plus lidhja e çdo ngjarjeje me ngarkimin e vet (V10) |
| mësimi s'e prish tërë domain-in | një kthim e prish vetëm adresën e vet. Kandidati tjetër provohet vetëm me provë (V9). |

**Çka s'mbaron dot pa Mac-un dhe pa serverin:**

- Çelësi i Instantly-t dhe fushatat e vërteta janë te Mac-u. Çdo ngarkim i
  vërtetë do fjalën tënde.
- Adresat e motorit hyjnë në listë vetëm pasi Reacher-i i ka konfirmuar.
  Kjo bëhet nga serveri me qira (6B). Deri atëherë, ngarkohen vetëm
  adresat e konfirmuara nga Dropcontact-i.

## Çka kemi tashmë [provuar]

- **Ngarkimi te Instantly** (`pipeline/senders/instantly.py`):
  - `import_leads_mit_anrede()` e bën ngarkimin "Weg B" të gushtit. Tekstet
    rrinë te fushata, dhe për çdo kontakt shkon vetëm email-i, emri,
    mbiemri, firma dhe `{{anrede}}`.
  - Tri roje e ndalin tërë ngarkimin:
    - një adresë ose domain nga lista e bllokimeve (edhe kur lista s'lexohet);
    - një adresë e përgjithshme (info@ …);
    - një kontakt pa "Anrede".
  - `aktiviere_kampagne()` e nis fushatën vetëm me një miratim të shkruar
    (`pipeline/versand_freigabe.py`): emri, koha dhe numri i fushatës.
  - Ngarkimi s'kthen asgjë: s'dihet sa kontakte i pranoi Instantly.
- **Rruga e gushtit** (`docs/bauplan-versandstart-it-dienstleister.md`):
  1. njeriu e krijon fushatën te Instantly, dhe ajo mbetet "Draft";
  2. ngarkohen kontaktet;
  3. 5 email shembull, plus një email i vërtetë prove te kutia jonë;
  4. roja e tekstit (`pipeline/kampagnen_pruefung.py`) e krahason tekstin
     me atë të miratuar;
  5. miratimi, pastaj nisja nga njeriu.
- **Faqja e vjetër "Kampagnen"** e nis fushatën vetëm pas konfirmimit, dhe
  e shënon kush e nisi dhe kur. Punon vetëm për fushatat e vrapimeve të
  vjetra.
- **Lead Engine, faza 6:**
  - `instantly_history` vetëm lexon: fushatat dhe kontaktet e tyre. Ruan
    te `send_event` "sent", "bounced", "replied" dhe "unsubscribed".
  - Adresa e kthyer bëhet "bounced" përgjithmonë.
  - `email_learn` e merr si provën më të fortë adresën e dërguar që s'u
    kthye brenda 7 ditëve ("delivered").
  - `email_candidates` i jep kandidatë të rinj drejtuesit, kur adresa e tij
    e vetme u kthye. Adresa e kthyer s'provohet më kurrë.
- **Lead Engine, faza 7:** eksportet, dhe regjistri `export_row` që thotë
  cili person në cilën fletë doli. Kur Instantly s'është lexuar prej më
  shumë se 7 ditësh, lista e thotë.
- **API-ja e Instantly-t** [nga përshkrimi publik, lexuar më 21.12.2026]:
  - `POST /api/v2/leads/add` shton deri në 1.000 kontakte në një thirrje.
  - Opsionet `skip_if_in_workspace` dhe `skip_if_in_campaign` e kapërcejnë
    kontaktin që është tashmë te Instantly.
  - `idempotency_key` e bën përsëritjen të sigurt: e njëjta thirrje s'shton
    dy herë.
  - Përgjigjja i numëron të shtuarit, dyfishat, të kapërcyerit, të
    bllokuarit dhe adresat e pavlefshme. I jep edhe numrin e Instantly-t
    për çdo kontakt të shtuar, dhe sa kontakte lejon ende plani
    (`remaining_in_plan`).
  - Lista e bllokimeve e Instantly-t kontrollohet gjithmonë.
  - Statusi i fushatës: 0 Draft, 1 Active, 2 Paused, 3 Completed,
    4 Running Subsequences, -1 Accounts Unhealthy, -2 Bounce Protect,
    -99 Account Suspended.
  - `GET /api/v2/campaigns/{id}` e lexon një fushatë.

## Vendimet që duhen, me rekomandimin tim

Plani ndërtohet sipas rekomandimeve, përveç aty ku thua tjetër.

**V1. Prej nga niset ngarkimi.**

- (a) [rekomandim] Vetëm nga komanda në terminal, gjithmonë së pari me
  `--dry-run`. Faqja e tregon gjendjen, por s'ka buton.
- (b) Buton në faqe. Kjo është faza 9, si te V10 e fazës 7.
- (c) Lead Engine e bën vetëm CSV-në, dhe njeriu e ngarkon vetë te
  Instantly. Atëherë asnjë kontroll s'bëhet në çastin e ngarkimit, dhe
  s'dihet çka u ngarkua.

**V2. Cilët kontakte janë "të miratuar".**

- (a) [rekomandim] Skedari Excel i eksportit, pasi e ka parë njeriu.
  1. Njeriu e hap skedarin. E ndreq "Anrede"-n ose e fshin rreshtin, dhe
     e ruan.
  2. Komanda `review` e lexon fletën "Versandfertig", e krahason me
     regjistrin e eksportit dhe e shënon miratimin: kush, kur, cili skedar
     (me shenjën e tij) dhe sa rreshta.
  3. Ngarkohen vetëm rreshtat që janë edhe në regjistër për atë eksport.
     "Anrede" merret nga skedari, me ndreqjen e njeriut.
  4. Rreshti i shtuar me dorë refuzohet.
  5. Rreshti që njeriu e kalon nga "Nur Impressum-PLZ" te "Versandfertig"
     pranohet: kjo do të thotë që e pe dhe e pranove (rregulli i 15.12).
     Miratimi i numëron veç. Që kalimi të bëhet me një kopjim, fleta "Nur
     Impressum-PLZ" merr të njëjtat 24 kolona si "Versandfertig", bashkë me
     "Anrede"-n.
  6. Rreshtat nga "Catch-all", "Schon angeschrieben", "Schon auf einer
     Liste" dhe "Prozess - hequr" refuzohen edhe kur kalohen me dorë.
     Arsyeja e tyre ndreqet aty ku lind, jo në skedar.
  7. Nëse skedari ndryshon pas miratimit, ngarkimi ndalet: shenja s'përputhet
     më.
- (b) Miratimi rresht për rresht në faqe. Mund të vijë më vonë.

**V3. Fushata.**

- (a) [rekomandim] Fushatën e krijon njeriu te Instantly, si në gusht:
  tekstet me `{{anrede}}`, kutitë dërguese dhe orari. Ajo mbetet "Draft".
  Lead Engine vetëm shton kontakte në të.
  - Para çdo grupi kontaktesh, Lead Engine e lexon statusin e fushatës.
    Shton vetëm kur statusi është 0 (Draft) ose 2 (Paused). Në çdo status
    tjetër ndalet. Te një fushatë aktive, kontakti i shtuar do të merrte
    email pa fjalën tënde.
  - Për ngarkimin, Lead Engine bën vetëm dy thirrje: leximin e fushatës dhe
    shtimin e kontakteve. Leximi i historisë (faza 6) mbetet vetëm lexim.
    Lead Engine s'krijon, s'nis, s'ndal dhe s'fshin asgjë te Instantly.
- (b) Lead Engine e krijon fushatën "Draft" nga tekstet e miratuara.

**V4. Nisja ("nise").**

- (a) [rekomandim] Fushatën e nis vetëm ti, vetë te Instantly. Lead
  Engine s'ka fare kod nisjeje.
  - Fjala jote shënohet me një komandë që s'nis asgjë:
    `send-approval --campaign <numri> --by Dafina`.
  - Çdo lexim i Instantly-t e krahason statusin. Kur një fushatë me
    kontakte të Lead Engine-it del aktive pa këtë shënim, faqja dhe raporti
    e thonë menjëherë (AGENTS.md, 17.08.2026). Ndalja mbetet vendimi yt.
- (b) Komandë nisjeje te Lead Engine, me emrin dhe numrin e fushatës të
  shtypur, si te faqja e vjetër.

**V5. Kontrollet në çastin e ngarkimit.** [rekomandim]

Kontrollet e fazës 7 përsëriten për çdo rresht, sepse nga eksporti deri te
ngarkimi kalojnë ditë.

- **S'ngarkohen**, me arsyen në raport:
  - kush është në listën e bllokimeve (e gjallë, bashkë me
    `suppression_list`);
  - adresat bounced dhe të çregjistruarit;
  - kush është kontaktuar më parë, ose është ngarkuar tashmë në një
    fushatë tjetër;
  - Prozess para Beratung-ut, edhe kundrejt ngarkimeve;
  - adresa që s'është "valid" ose që u kontrollua para më shumë se 90
    ditësh;
  - adresa e përgjithshme (info@ …) dhe rreshti pa "Anrede". Për to
    përdoren të njëjtat roje si te zinxhiri i vjetër.
- **Catch-all:**
  - (a) [rekomandim] S'ngarkohet fare në fazën 8.
  - (b) Ngarkohet veç, me miratim të veçantë, brenda kufirit të V7.

  Rregulli i 15.12 e lejon vetëm me fjalën tënde. Vendimi është më i lehtë
  kur t'i shohim numrat.
- **Instantly lexohet para çdo ngarkimi**, vetëm lexim. Kur leximi dështon,
  s'ngarkohet asgjë. Leximi i parë i Instantly-t (faza 6) do fjalën tënde,
  para ngarkimit të parë.
- **Ndalet tërë ngarkimi** kur:
  - lista e bllokimeve s'lexohet;
  - fushata s'është Draft ose Paused;
  - skedari ndryshoi pas miratimit;
  - kufiri i V7 s'e lejon.
- Rreshti që s'ngarkohet s'fshihet nga regjistri. Personi i ngarkuar del te
  eksporti i ardhshëm te "Schon auf einer Liste" deri sa t'i dërgohet
  email-i, pastaj te "Schon angeschrieben".

**V6. Dyfishat te Instantly.**

- (a) [rekomandim] `skip_if_in_workspace: true`. Instantly e kapërcen çdo
  kontakt që e ka ndokund, në çdo fushatë ose listë. Kjo është rrjeta e
  fundit, pas kontrolleve tona. Numri i të kapërcyerve del në raport.
- (b) Vetëm brenda së njëjtës fushatë: këtë Instantly e bën gjithsesi.

Në të dyja mënyrat:
- çdo grup ka `idempotency_key`-in e vet, që një përsëritje të mos shtojë
  dy herë;
- `verify_leads_on_import` mbetet i fikur, si te zinxhiri i vjetër.

**V7. Dërgimi i parë dhe kufiri i kthimeve.** Këtë e cakton ti (AGENTS.md,
15.12.2026). Rekomandimi im:

- **"Adresë e motorit"** është ajo që s'e ka konfirmuar Dropcontact-i: e
  ndërtuar nga ne, ose e marrë nga faqja e firmës, dhe e konfirmuar nga
  Reacher-i.
- **Ngarkimi i parë** me adresa të motorit ka **të shumtën 50** të tilla.
- **Ngarkimi tjetër** me adresa të motorit pret **7 ditë** nga email-i i parë
  i dërguar. Lejohet vetëm kur kthimet e tyre janë **të shumtën 2 %**
  (propozimi i 10.12). Me 50 adresa, 1 kthim kalon, 2 jo.
- **Pastaj kufiri vlen për çdo fushatë.** Kur kthimet e adresave të motorit
  kalojnë 2 %, ngarkimet e reja me to ndalen, derisa të vendosësh. Lead
  Engine s'e ndal fushatën: ta thotë ty.
- Adresat e Dropcontact-it s'kanë këtë kufi, si sot.
- Mbrojtja "Bounce Protect" e Instantly-t mbetet e ndezur.

**V8. "Anrede" te Lead Engine** (pika e hapur e fazës 7).

- (a) [rekomandim] "Herr" ose "Frau" vetëm kur jemi të sigurt. Përndryshe
  "Vorname Nachname", si te emrat e paqartë sot. Radha:
  1. Impressum-i ("Herr"/"Frau" para emrit);
  2. Dropcontact-i (gjinia që e kthen me adresën);
  3. dy lista emrash, të shkruara në kod: emrat e zakonshëm gjermanë të
     grave dhe të burrave, plus një listë emrash që vlejnë për të dyja
     (Andrea, Kim, Sascha …). Emri i dyfishtë shkon te neutralja;
  4. çdo emër tjetër merr formën neutrale, me shënim.

  Pse: "Frau" për një burrë ose "Herr" për një grua është gabimi më i
  rëndë. Forma neutrale s'është kurrë gabim. Listat publike të emrave (p.sh.
  të qyteteve) janë për foshnjat e lindura nga viti 2012, jo për moshën e
  drejtuesve. Prandaj listat i shkruajmë vetë, me teste për emrat e
  vështirë.
  Zinxhiri i vjetër mbetet si është.
- (b) Mbetet si tash: "Herr" i hamendësuar, me "bitte prüfen".
- (c) Gjininë e gjykon AI-ja (Claude Haiku). Kushton pak, por shkon kundër
  rregullit "pa AI kur s'duhet".

**V9. Pas një kthimi.**

- (a) [rekomandim]
  - Adresa mbetet "bounced" përgjithmonë, si te faza 6.
  - Personi merr kandidatin tjetër vetëm kur domain-i ka provë për atë
    format: një adresë tjetër e dorëzuar, ose e konfirmuar nga
    Dropcontact-i. Përndryshe pret rezervën e Dropcontact-it, me fjalën
    tënde.
  - Adresat e tjera "valid" të atij domain-i mbeten. Te lista e ardhshme
    marrin shënimin "Rückläufer auf dieser Domain" dhe dalin te "Zur
    Kontrolle". Domain-i s'bllokohet.

  Pse: kur një adresë që Reacher-i e quajti "valid" kthehet, Reacher-it
  s'i besohet më për atë domain. Plani thotë njësoj: një kthim s'e prish
  tërë domain-in, dhe kandidati tjetër provohet vetëm me provë.
- (b) Kandidati tjetër provohet lirisht, sipas kontrollit të Reacher-it.
- (c) Pas një kthimi, tërë domain-i s'merr më adresa të motorit.

**V10. Rezultatet nga Instantly.** [rekomandim]

- Leximi i fazës 6 (`instantly-history`) mbetet ai që i merr: sent,
  bounced, replied dhe unsubscribed. Vetëm lexim.
- Shtohen tri gjëra:
  - statusi i çdo fushate, me kohën kur ndryshoi;
  - lidhja e çdo ngjarjeje me ngarkimin që e çoi adresën atje;
  - kthimet për çdo ngarkim, për kufirin e V7.
- Pas çdo leximi niset mësimi i formatit (`learn`). Është falas dhe punon
  vetëm te baza, dhe kështu adresa e dorëzuar e forcon formatin e vet.
- Leximi niset me dorë. Faza 9 e bën të rregullt.

**V11. Vegla e vjetër e dyfishtave mes profileve.**

`werkzeuge/dublikata-mes-profileve.py` duhet të thotë "Pa perplasje" para
çdo dërgimi (AGENTS.md, 01.12.2026). Sot i lexon vetëm listat te dosja
kryesore, jo eksportet e Lead Engine-it.

- (a) [rekomandim] I shtohen edhe eksportet e Lead Engine-it
  (`laeufe/lead-engine/exports/`). Ndryshimi është vetëm shtesë, me test.
  Kjo është e vetmja prekje e zinxhirit të vjetër, prandaj e pyes veç.
- (b) Mbetet si është. Lead Engine kontrollon vetëm veten, dhe V6 e mbulon
  te Instantly. Por një listë e vjetër që ngarkohet pas një ngarkimi të
  Lead Engine-it s'e di kush është aty.

**V12. Prova para nisjes**, si në gusht. [rekomandim]

- Lead Engine i tregon 5 email shembull: tekstin e fushatës, të lexuar nga
  Instantly, me "Anrede"-n e 5 kontakteve të ngarkuar.
- Roja e tekstit e krahason tekstin me atë të miratuar, kur ka referencë.
- Email-i i vërtetë prove te kutia jonë bëhet me mjetin ekzistues, me fjalën
  tënde.

**V13. Çka i dërgohet Instantly-t për çdo kontakt.**

- (a) [rekomandim] Vetëm email-i, emri, mbiemri, firma dhe "anrede",
  njësoj si ngarkimi i gushtit. As telefoni, as pozita.
- (b) Edhe pozita dhe faqja e firmës.

## Hapat, secili me provën e vet

Hapat 1–10 bëhen në Windows, me kod dhe teste me të dhëna të shpikura dhe
me një Instantly të shpikur. Hapi 11 bëhet te Mac-u.

1. **Migrimi:** tabelat e reja:
   - miratimi i skedarit;
   - ngarkimet dhe rreshtat e tyre;
   - statusi i fushatave;
   - fjala "nise".

   *Prova:* testi i skemës, dhe migrimi lart e poshtë.
2. **"Anrede"** (V8): `lead_engine/salutation.py`, që e përdor eksporti.

   *Prova:*
   - Impressum-i dhe Dropcontact-i fitojnë mbi listën;
   - emrat e vështirë dalin neutralë;
   - asnjë emër s'është në të dyja listat.
3. **Miratimi i skedarit** (V2): `lead_engine/review.py`.

   *Prova:*
   - rreshti i fshirë s'ngarkohet;
   - rreshti i shtuar me dorë refuzohet;
   - "Anrede" e ndrequr merret nga skedari;
   - skedari i ndryshuar pas miratimit e ndal ngarkimin.
4. **Porta** (V5, V7, V9): `lead_engine/push_gate.py`.

   *Prova:*
   - çdo arsye ka rastin e vet;
   - kufiri prej 50 te ngarkimi i parë, 7 ditët dhe 2 %;
   - lista e bllokimeve që s'lexohet e ndal tërë ngarkimin.
5. **Ngarkimi** (V3, V6, V13): `lead_engine/instantly_push.py`.

   *Prova*, me Instantly të shpikur:
   - fushata aktive e ndal ngarkimin, edhe kur bëhet aktive mes dy grupeve;
   - grupet kanë të shumtën 100 kontakte [rekomandim];
   - rinisja pas një dështimi s'shton askënd dy herë;
   - ngarkimi s'bën asnjë thirrje tjetër përveç dy të lejuarave.
6. **Rezultatet** (V9, V10): zgjerimi i `instantly_history`, i
   `email_candidates` dhe i shënimeve të eksportit.

   *Prova:*
   - një kthim s'e prish domain-in;
   - kandidati tjetër del vetëm me provë;
   - kthimet numërohen për çdo ngarkim.
7. **Fjala "nise" dhe paralajmërimi** (V4).

   *Prova:* fushata aktive pa shënim të jep paralajmërim; me shënim, jo.
8. **Komanda** `werkzeuge/lead-engine-instantly.py`, me nënkomandat:
   - `review`: miratimi i skedarit;
   - `push`: ngarkimi, gjithmonë së pari me `--dry-run`;
   - `send-approval`: shënimi i fjalës "nise";
   - `status`: fushatat, ngarkimet dhe kthimet.
9. **Faqet**, vetëm lexim:
   - te eksporti: miratimi, ngarkimet dhe statusi i fushatës;
   - te pasqyra: fushatat, kthimet kundrejt kufirit dhe paralajmërimet.
10. **Vegla e vjetër e dyfishtave** (V11), nëse thua po.
11. **Te Mac-u**, secili hap me fjalën tënde:
    1. leximi i parë i Instantly-t;
    2. njeriu e krijon fushatën "Draft" te Instantly;
    3. `review`, pastaj `push --dry-run`;
    4. ngarkimi i parë, i vogël (V7);
    5. 5 shembujt dhe email-i prove (V12);
    6. nisja, nga ti;
    7. pas 7 ditëve, kontrolli i kthimeve;
    8. raporti `docs/lead-engine-faza8-raport.md`.

## Çka s'bëhet

- Lead Engine s'krijon, s'nis, s'ndal dhe s'fshin fushata, as kontakte te
  Instantly (V3, V4).
- Ky ndërtim s'dërgon asnjë email. Testet përdorin një Instantly të
  shpikur.
- Zinxhiri i vjetër s'ndryshon, përveç V11 nëse thua po.
- S'ka buton ngarkimi në faqe dhe s'ka orar automatik. Të dyja janë te faza
  9.
- `verify_leads_on_import` i Instantly-t mbetet i fikur.

## Ku punohet

- **Windows:** hapat 1–10, kod dhe teste me të dhëna të shpikura.
- **Mac:** hapi 11. Çdo veprim që del jashtë bëhet me fjalën tënde.
- **Serveri me qira (6B):** pa të, adresat e motorit s'konfirmohen dhe s'hyjnë
  në listë. Ngarkohen vetëm adresat e Dropcontact-it.

## Kosto, koha, rreziqet

- **Kosto:** 0 te ndërtimi. Te Instantly, çdo kontakt i ngarkuar e ul
  numrin e kontakteve që lejon plani. Raporti e tregon
  (`remaining_in_plan`) [nga dokumenti].
- **Koha:** rreth sa faza 7 [supozim].
- **Rreziqet:**
  - **Fushatë aktive.** Kontakti i shtuar në të merr email menjëherë.
    - Mbrojtja: statusi lexohet para çdo grupi, dhe ngarkohet vetëm te
      Draft ose Paused.
    - Mbetet një çast i shkurtër mes leximit dhe shtimit [supozim: rrallë].
      Mbrojtja e dytë janë shënimi i "nise" dhe paralajmërimi (V4).
  - **Dy zinxhirë te i njëjti Instantly** gjatë kalimit: V6 dhe V11.
  - **Gjinia e gabuar:** V8.
  - **Adresa "valid" që kthehet:** V7 dhe V9.
  - **Të dhënat personale:** Instantly-t i shkon vetëm sa duhet (V13).
    Çdo ngarkim ruan kush e bëri.

## Skedarët e rinj (të planifikuar)

- `lead_engine/migrations/versions/<nr>_instantly_pushes.py`
- `lead_engine/salutation.py`, `lead_engine/review.py`,
  `lead_engine/push_gate.py`, `lead_engine/instantly_push.py`,
  `lead_engine/push_command.py`
- `werkzeuge/lead-engine-instantly.py`
- Ndryshime:
  - `lead_engine/export.py` ("Anrede", dhe fleta "Nur Impressum-PLZ" me
    24 kolona);
  - `lead_engine/instantly_history.py` (statusi dhe lidhjet);
  - `lead_engine/email_candidates.py` (V9);
  - `lead_engine/exclusions.py` (ngarkimet);
  - `web/routen/lead_engine.py` dhe shabllonet e tij.
- V11: `werkzeuge/dublikata-mes-profileve.py` dhe testi i saj.
- Testet te `tests/` dhe `tests/web/`.

## Çka u ndërtua (22.12.2026, në Windows)

Hapat 1–10 janë ndërtuar, bashkë me V11 dhe me mjetin e 5 shembujve (V12).
Gjithçka u provua me të dhëna të shpikura dhe me një Instantly të shpikur:
- asnjë thirrje s'shkoi te Instantly i vërtetë;
- asnjë kontakt s'u ngarkua dhe asnjë email s'u dërgua;
- asgjë s'u shkarkua nga interneti, serveri s'u prek dhe faqja e Oliverit
  s'ndryshoi.

**Skedarët e rinj:**

- `lead_engine/migrations/versions/d4f81b6c2a37_reviews_and_uploads.py`
  (hapi 1): gjashtë tabela:
  - `export_review` dhe `export_review_row`: skedari i miratuar dhe
    rreshtat e tij, me "Anrede"-n e lënë në skedar;
  - `instantly_push` dhe `instantly_push_row`: çdo ngarkim dhe çka u bë
    me çdo kontakt;
  - `campaign_status`: statusi i fushatës sa herë ndryshon;
  - `send_approval`: fjala jote "nise".
- `lead_engine/salutation.py` (hapi 2, V8): "Herr"/"Frau" vetëm kur jemi
  të sigurt. Radha: Impressum-i, Dropcontact-i, listat e emrave (343 emra
  grash, 332 burrash, 44 që i kanë të dyja gjinitë), përndryshe neutral
  ("Kay Lang"), dhe rreshti del te "Zur Kontrolle".
- `lead_engine/review.py` (hapi 3, V2): miratimi i skedarit pasi e shikon
  njeriu.
- `lead_engine/push_gate.py` (hapi 4, V5, V7): kontrollet në çastin e
  ngarkimit dhe kufijtë e adresave të motorit.
- `lead_engine/instantly_push.py` (hapi 5, V3, V6, V13): ngarkimi. Ka
  vetëm dy pyetje: leximin e fushatës dhe shtimin e kontakteve.
- `lead_engine/push_status.py` (hapi 7, V4, V10): rezultatet e çdo
  ngarkimi, fushatat, fjala "nise" dhe paralajmërimi.
- `lead_engine/push_samples.py` (V12): 5 email shembull dhe roja e
  tekstit.
- `lead_engine/push_command.py` dhe `werkzeuge/lead-engine-instantly.py`
  (hapi 8), me pesë nënkomanda: `review`, `push` (me `--dry-run`),
  `samples`, `send-approval` dhe `status`.
- `web/templates/lead_engine/uploads.html` (hapi 9): faqja "Uploads".

**Ndryshime te skedarët që ekzistonin:**

- `lead_engine/models.py`: tabelat e reja.
- `lead_engine/export.py`: "Anrede" nga `salutation.py`. Fleta "Nur
  Impressum-PLZ" ka tash 24 kolonat, që rreshti të kopjohet te
  "Versandfertig".
- `lead_engine/exclusions.py`: kush është ngarkuar te Instantly del "Schon
  auf einer Liste" te çdo listë e mëvonshme, edhe te i njëjti kërkim i
  ruajtur. Pasi i shkon email-i, del "Schon angeschrieben".
- `lead_engine/instantly_history.py`: çdo lexim e shënon statusin e
  fushatës kur ndryshon.
- `lead_engine/emails_command.py`: pas çdo leximi të Instantly-t
  rillogariten formatet (V10) dhe dalin paralajmërimet.
- `lead_engine/email_candidates.py` (V9): pas një kthimi, kandidati tjetër
  ndërtohet vetëm në format të provuar te ai domain.
- `lead_engine/search.py` (V9): shënimi "Rückläufer auf dieser Domain";
  rreshti del te "Zur Kontrolle".
- `web/routen/lead_engine.py`, `web/nav.py` dhe dy shabllone: faqja
  "Uploads", kolona "Reviewed · uploaded" te Exports dhe paralajmërimet te
  Overview. Asnjë faqe s'ngarkon dhe s'nis gjë.
- `werkzeuge/dublikata-mes-profileve.py` (V11, me fjalën tënde): lexon
  edhe listat te `laeufe/lead-engine/exports/`. Shtesë e pastër: listat e
  vjetra lexohen si më parë.

**Si shkon një ngarkim, hap pas hapi:**

1. Lexohet lista e bllokimeve. Nëse s'lexohet, s'pyetet as Instantly.
2. Lexohet historia e Instantly-t dhe ruhet, me kopje ruajtëse para. Nëse
   s'lexohet, s'ngarkohet asgjë.
3. Kontrollohet që skedari është ende ai i miratuari.
4. Lexohet fushata: ngarkohet vetëm te Draft ose Paused.
5. Çdo rreshti i vendoset prapë, tash: shkon, hiqet (me arsyen), ose
   pret (kufiri i motorit). Ngarkimi shënohet me të gjitha rreshtat para se
   të dalë gjë.
6. Grup pas grupi, me të shumtën 100 kontakte: para çdo grupi kontrollohen
   prapë skedari dhe statusi i fushatës, pastaj porta e fundit e zinxhirit
   të vjetër (adresë firme, "Anrede" bosh, adresë e bllokuar). Pas çdo
   grupi shënohet çka mori Instantly dhe çka la jashtë.

**Vendime të vogla gjatë ndërtimit.** Secili ka arsyen e vet. E ndryshoj
nëse s'të pëlqen.

1. **Një rresht i gabuar e refuzon tërë skedarin.** Miratohet saktësisht
   ajo që është në skedar, ose asgjë. Mesazhi i tregon rreshtat që duhen
   ndrequr.
2. **Skedari kontrollohet në vend**, te `laeufe/lead-engine/exports/`.
   Ruhet "shenja e gishtit" (sha256); çdo ndryshim pas miratimit e ndal
   ngarkimin.
3. **"Adresë e motorit"** = e ndërtuar nga ne ose e gjetur në faqe, e pa
   konfirmuar nga Dropcontact-i.
4. **Ngarkimi i ndalur merret prapë aty ku mbeti,** kur e nis prapë për të
   njëjtën listë dhe fushatë:
   - grupi pa përgjigje të qartë dërgohet prapë me të njëjtin çelës, që
     Instantly të mos e marrë dy herë;
   - grupi që Instantly e refuzoi (p.sh. 402) merr çelës të ri;
   - rreshtat që s'kanë dalë ende kontrollohen prapë.
5. **Tri përpjekje** kur Instantly s'përgjigjet, ose thotë 429 apo 5xx: pas
   2 dhe 5 sekondash.
6. **Para se të dalë një grup, rreshtat e tij shënohen "dërguar pa
   përgjigje".** Nëse programi ndalet në mes, gjurma mbetet.
7. **Paralajmërimi** del për fushatën me kontakte të Lead Engine-it që
   shihet "Active" ose "Running Subsequences" pa fjalën tënde të shënuar
   **para** asaj kohe. Fjala e dhënë më vonë s'e fshin. Del pas çdo leximi
   të Instantly-t, te `status`, te faqja "Uploads" dhe te "Overview". S'ndal
   asgjë.
8. **Prova pas kthimit (V9)** = adresë e dorëzuar (e dërguar para të paktën
   7 ditëve, pa kthim) ose e konfirmuar nga Dropcontact-i. Adresa që e
   konfirmon vetëm serveri i postës s'mjafton.
9. **Shënimi "Rückläufer auf dieser Domain"** numëron kthimet e adresave të
   tjera të të njëjtit domain, nga çdo fushatë.
10. **Komanda kthen 2** kur një ngarkim ndalet në mes (p.sh. fushata u nis).
    Kur arsyeja ikën, e nis prapë.
11. **5 shembujt (V12)** lexojnë tekstin e fushatës nga Instantly dhe e
    mbushin me atë që shkoi me 5 kontakte. Ndryshoret që Instantly i mbush
    vetë nga kutia dërguese (`{{accountSignature}}`, `{{sendingAccount...}}`)
    s'quhen bosh. Me `--reference`, roja e vjetër e tekstit
    (`pipeline/kampagnen_pruefung.py`) tregon çdo ndryshim.
12. **Vegla e dyfishtave (V11)** e lexon çdo listë të Lead Engine-it veç e
    veç, dhe te gjetjet zona del "LE".

## Radha te Mac-u (8)

Çdo hap që del jashtë (Instantly, email) bëhet me fjalën tënde, veç e veç.
`--dry-run` vetëm lexon dhe numëron.

1. `git pull`, pastaj `.venv/bin/python -m lead_engine.migrate upgrade`.
2. Suita e plotë e testeve te Mac-u.
3. Leximi i Instantly-t (nëse s'u bë te faza 7), me fjalën tënde:
   `werkzeuge/lead-engine-emails.py instantly-history`. Shiko
   paralajmërimet që dalin.
4. Fushata: njeriu e krijon te Instantly si **Draft**, me tekstet dhe me
   `{{anrede}}`. Bounce Protect mbetet i ndezur. Pasi e miraton tekstin,
   ruaje si referencë:
   `python -m pipeline.kampagnen_pruefung --kampagne <id> --referenz
   laeufe/lead-engine/kampagne-referenz-<emri>.json --referenz-anlegen`.
5. Lista: eksporti i fazës 7. Ekipi e hap Excel-in, ndreq "Anrede"-n dhe
   fshin ose kopjon rreshtat. Pastaj:
   `werkzeuge/lead-engine-instantly.py review --export <nr> --by Dafina`.
6. `werkzeuge/dublikata-mes-profileve.py` duhet të thotë "Pa perplasje".
7. `werkzeuge/lead-engine-instantly.py push --review <nr> --campaign <id>
   --by Dafina --dry-run`: numrat, arsyet dhe kufiri i motorit.
8. **Kufiri:** para dërgimit të parë me adresa të motorit, ti e cakton
   kufirin. Kodi ka rekomandimin: 50 te i pari, 7 ditë pritje, 2 %
   (`ENGINE_FIRST`, `ENGINE_WAIT_DAYS`, `BOUNCE_LIMIT` te
   `lead_engine/push_gate.py`). Pa serverin me qira (6B), adresat e motorit
   s'konfirmohen. Deri atëherë shkojnë vetëm adresat e Dropcontact-it.
9. Ngarkimi i parë, i vogël, me fjalën tënde: e njëjta komandë pa
   `--dry-run`.
10. `werkzeuge/lead-engine-instantly.py samples --push <nr> --reference
    laeufe/lead-engine/kampagne-referenz-<emri>.json`: 5 shembujt dhe roja
    e tekstit.
11. Email-i i vërtetë prove te kutia jonë, me fjalën tënde. Mjeti
    ekzistues (`web/probe_versand.py`) ndërton fushatën e vet të provës nga
    një tekst. Te Mac-u duhet parë a e merr tekstin e një fushate të Lead
    Engine-it. Nëse jo, vendoset atëherë si bëhet, para nisjes.
12. `werkzeuge/lead-engine-instantly.py send-approval --campaign <id> --by
    Dafina --note "..."`. Pastaj e nis **ti** fushatën te Instantly.
13. Pas 7 ditëve: `instantly-history`, pastaj `status`. Kthimet e motorit
    krahasohen me kufirin.
14. Raporti `docs/lead-engine-faza8-raport.md`.

## Testet e fazës 8

Gjendja më 22.12.2026, në Windows.

**144 teste të reja, të gjitha kalojnë:**

| Skedari | Teste |
|---|---|
| `tests/test_lead_engine_salutation.py` | 28 |
| `tests/test_lead_engine_review.py` | 19 |
| `tests/test_lead_engine_push_gate.py` | 21 |
| `tests/test_lead_engine_instantly_push.py` | 35 |
| `tests/test_lead_engine_push_status.py` | 13 |
| `tests/test_lead_engine_push_command.py` | 15 |
| `tests/test_dublikata_mes_profileve_lead_engine.py` | 6 |
| `tests/test_lead_engine_email_candidates.py` (pas kthimit) | 4 |
| `tests/test_lead_engine_emails_command.py` (leximi mëson) | 1 |
| `tests/web/test_lead_engine_pages.py` (faqja "Uploads") | 2 |

- Firmat, personat dhe adresat janë të shpikura, me domain-e `.example`.
  Instantly është i shpikur (`FakeInstantly`): asnjë test s'del nga
  makina.
- Testet e ngarkimit provojnë edhe këto:
  - shkruesi s'ka asnjë pyetje tjetër përveç dy të lejuarave, dhe kodi
    s'ka fjalë për nisje, ndalje apo fshirje fushate;
  - fushata që niset mes dy grupeve e ndal ngarkimin;
  - përgjigjja e humbur: grupi dërgohet prapë me të njëjtin çelës dhe
    askush s'merret dy herë;
  - lista e bllokimeve që s'lexohet ndal gjithçka para se të pyetet
    Instantly.
- Disa teste të vjetra u përshtatën me rregullat e reja: "Anrede" (V8),
  fleta "Nur Impressum-PLZ" me 24 kolona, dhe grupi i menysë me
  "Uploads".

**Suita e plotë** në Windows (22.12, me fazën 8):

- 3.827 teste: 3.317 kaluan, 460 u kapërcyen, 50 ranë, dhe 1 skedar
  s'u lexua (`test_lead_engine_jobs.py`, sepse Windows-i s'ka
  `signal.SIGKILL`).
- Shtesa ndaj fazës 7 është saktë 144.
- Lista e rënieve është e njëjta me atë para fazës 8, emër për emër. Janë
  rëniet e njohura të Windows-it: lejet e skedarëve, proceset dhe testet
  e zonave që duan listat e vërteta.
