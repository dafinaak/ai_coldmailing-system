# Raporti i fazës 2: të dhënat e vjetra te baza e re (16.12.2026)

> Plani: `docs/lead-engine-faza2-plan-2026-12-16.md`, rruga A. Dafina e
> miratoi më 16.12.2026 ("po nise"). Importi u bë po atë ditë, te baza
> lokale e Lead Engine-it (Docker në këtë Mac).
>
> Këtu rrinë vetëm numrat e përgjithshëm. Emrat dhe adresat e personave
> rrinë vetëm te baza lokale dhe te kopjet ruajtëse te
> `laeufe/lead-engine/backups/` (jashtë git-it, vetëm për pronarin).
> Shenjat: **[provuar]**, **[rekomandim]**.

## Shkurt

- Të 45.304 firmat e zinxhirit të vjetër janë te baza e re, secila me
  `firma_uid`-in e vet. S'ka asnjë uid të ri dhe asnjë bashkim.
- Bashkë me to hynë 104.351 burime, 4.644 drejtues, 3.591 email-a, 343
  domain-e catch-all, 94.142 gjykime dhe 15 bllokime.
- Importi u përsërit dhe s'ndryshoi asnjë rresht.
- Asgjë e vjetër s'ndryshoi. Postgres-i i vjetër dhe 1.113 skedarët e
  lexuar janë bajt për bajt si para importit.
- S'u pagua asgjë dhe s'u pyet asnjë shërbim jashtë Mac-ut.

## Çka ndryshoi nga plani, pas leximit të të dhënave të vërteta

1. **Burimi është Postgres-i i Mac-ut, jo `master.db` dhe `stamm.db`.**
   - Që nga 05.11.2026 zinxhiri i vjetër shkruan te Postgres-i
     (`coldmail-postgres`). `master.db` u shkrua për herë të fundit më
     05.11, kurse `stamm.db` më 06.11. Që atëherë të dyja kanë mbetur të
     ngrira.
   - Postgres-i ka më shumë: 45.304 firma kundrejt 44.825, 59.047 burime
     kundrejt 58.118, dhe 4.688 drejtues kundrejt 3.808.
   - Të 44.825 firmat e `master.db` janë brenda (0 mungojnë).
   - U lexua vetëm me rolin `coldmail_read`, që s'mund të shkruajë, dhe në
     një transaksion vetëm për lexim.
2. **Çelësi i burimeve.**
   - Plani priste `place_id` të Maps-it ose id-në e OSM-së. Zinxhiri i
     vjetër s'i ka ruajtur ato.
   - Çelësi tash është dosja e mbledhjes bashkë me domain-in (ose emrin)
     e firmës, p.sh. `sammlung:zona30-hannover-2026-08-20|firma.de`. Ai
     s'lëviz kur zinxhiri i vjetër rindërtohet.
   - Dy firma kishin nga dy rreshta te e njëjta dosje. I dyti merr `#2`
     sipas përmbajtjes së vet, jo sipas numrit të rreshtit, që ndryshon
     me çdo ndërtim.
3. **Drejtuesit që s'hyjnë janë 44, jo 19.**
   - 17 kanë rol vetëm Prokura (Prokurist, Prokuristin, Prokura,
     Gesamtprokura).
   - 2 "Partner mit Prokura" hyjnë si partnerë. Ata janë në krye të
     firmës, kurse rregulli i 26.11.2026 e lë jashtë Prokuristin vetëm kur
     përmendet "vetëm ashtu".
   - 25 nga Aufsichtsrat-i ose Beirat-i dhe 2 persona kontakti s'hyjnë,
     sipas po atij rregulli.
   - Emrat e tyre s'humbin. Rreshti "history" i firmës e mban tërë
     rreshtin e vjetër, bashkë me drejtuesit.
   - 83 drejtues me rolin "Verantwortlich ..." hyjnë në një grup të vetin
     ("content_responsible"), jo si drejtues në krye. Kërkimi mund t'i
     marrë ose t'i lërë.
4. **Gjykimet merren sipas profilit të dosjes.**
   - Kolona e vjetër `it_profil` s'mbante vetëm IT. Zinxhiri i vjetër e
     mbushte me gjykimin e dosjes që vinte e fundit sipas alfabetit, pra
     edhe me gjykimet Prozess dhe UB.
   - Prandaj gjykimet u morën nga burimet: secili te profili i dosjes së
     vet, dhe fiton më i riu (rregulli i 23.09.2026).
   - Krahasimi me kolonën e vjetër:
     - 23.948 firma: e njëjta përgjigje IT;
     - 17.511 firma: kolona e vjetër ka "po/jo", por firma s'ka asnjë
       gjykim IT. 17.509 prej tyre kanë gjykim Prozess ose UB me të njëjtën
       përgjigje, pra kolona e vjetër mbante atë;
     - 376 firma: përgjigje tjetër, sepse një gjykim Prozess ose UB e
       kishte mbuluar atë IT.
   - Te "po" dallimi është i madh: kolona e vjetër thotë "po" për 5.570
     firma, kurse gjykim IT "po" kanë vetëm 3.367.
     - 2.426 prej tyre s'kanë fare gjykim IT, vetëm një "po" te Prozess ose
       UB;
     - 76 kanë gjykim IT "jo";
     - 1 s'ka asnjë gjykim IT.

     Anasjelltas, 300 firma me gjykim IT "po" kanë "jo" te kolona e
     vjetër.
   - **Ky është gabim i zinxhirit të vjetër**, dhe prek "kampagnenfähig" te
     DataWarehouse-i. S'u kontrollua a kanë hyrë këto firma edhe në listat
     e dërgimit. S'u ndreq: pret fjalën e Dafinës.
5. **Dosja `zonat40-45-nachtrag-2026-09-29`.**
   - Kjo ishte mbledhja shtesë për zonat 40–45 (IT, 29.09.2026).
   - Rregulli i parë i emrave s'e njihte, dhe 55 gjykime IT do të
     humbnin. U ndreq me test, dhe tash 53 firma e kanë gjykimin IT.
6. **Lista e Oliverit s'ishte te Postgres-i.**
   - Domain-i i saj u mor nga skedari `gesperrt-oliver.txt`.
   - Lista e bllokimeve te Postgres-i ka 14 hyrje (12 domain dhe 2
     email) dhe i përfshin të gjitha ato të `sperrliste-global.yaml`.
   - Kundërshtime (opt-out) te Mac-u s'ka asnjë.

## Çka hyri [provuar]

| tabela | rreshta | çka mban |
|---|---|---|
| `company` (firmat) | 45.304 | uid-at janë saktësisht ata të `stamm`-it, dhe çdo uid e ka të njëjtin `kennung` |
| `source_record` (burimet) | 104.351 | Maps 53.073, Overpass 3.261, MailCom 951, Gelbe Seiten 893, vrapime 748, listë e vjetër 121, plus 45.304 rreshta "history" (një për firmë) |
| `person` (drejtuesit) | 4.644 | Geschäftsführer 2.000, "vertreten durch" 696, Inhaber 452, Vorstand 185, partnerë 82, "Verantwortlich" 83, CEO 11, menaxhment 5, themelues 4, pa rol 1.126 |
| `email` | 3.591 | 1.705 personalë të kontrolluar nga Dropcontact-i, 7 personalë të pakontrolluar, 1.879 të përgjithshëm (info@ ...) të pakontrolluar |
| `domain_mail` | 343 | domain-et catch-all, me ditën kur u gjetën (28.09–30.11.2026) |
| `profile_result` (gjykimet) | 94.142 | IT: 3.367 po, 20.957 jo. Prozess: 572 po, 16.664 jo. UB: 2.160 po, 5.123 jo. Automatizimi ("s'është vetë ofrues"): 26.662 po, 2.951 jo, 15.686 të pasigurt |
| `suppression_list` (bllokimet) | 15 | lista e bllokimeve: 12 domain dhe 2 email; Oliveri: 1 domain |

Firmat pa gjykim s'kanë rresht te `profile_result`. Kështu s'hyjnë në
fushatë, si te rregulli i 23.09.2026.

**Email-at personalë:**

- 1.705 e mbajnë **datën e vërtetë të kontrollit** nga regjistri, nga
  21.07 deri më 20.10.2026. Asnjë s'e ka datën e importit.
- 1.214 prej tyre janë brenda 90 ditëve. 491 janë më të vjetër dhe duhen
  rikontrolluar para dërgimit, sipas rregullit të 90 ditëve.
- 7 mbeten "të pakontrolluar": 6 s'janë te regjistri, dhe 1 te regjistri
  ka adresë tjetër.
- 9 adresa i kishin dy persona. 8 shkuan te personi i firmës me të
  njëjtin domain, 1 te i pari.
- 4 adresa ishin edhe të përgjithshme; fitoi adresa personale.
- Asnjë email "valid" s'është te një domain catch-all. Atje janë vetëm 8
  adresa të pakontrolluara.

**Email-at e përgjithshëm:**

- 1.888 fusha me adresë. 3 prej tyre kishin më shumë se një adresë dhe u
  ndanë.
- 8 adresa i kishin dy firma; 6 shkuan te firma me të njëjtin domain.

**Domain-et e firmave:**

- 3 donin pastrim: njëri kishte portë (`:8808`), njëri hapësirë në fund,
  dhe njëri s'ishte domain ("htps:").
- I treti mbeti bosh. Firma s'humbet, sepse mbetet me `kennung`-un e vet.

## Provat [provuar]

| prova | rezultati |
|---|---|
| kopja para importit të parë | `lead_engine-20261216-124243.dump`, rikthyer në një bazë prove: 14 tabela, 1 rresht (baza ishte bosh) |
| kopja para importit të dytë | `lead_engine-20261216-124317.dump`, rikthyer: 252.392 rreshta, njësoj si baza |
| kontrolli brenda transaksionit | çdo rresht i planifikuar u gjet. Po të mungonte qoftë edhe një, s'do të mbetej asgjë e shkruar |
| importi i dytë | 0 rreshta të rinj dhe 0 të ndryshuar, te çdo tabelë |
| të dhënat e vjetra | 7 tabelat e Postgres-it të vjetër kanë të njëjtat numra dhe checksum para dhe pas. 1.113 skedarë (regjistri, lista e Oliverit, `master.db`, `stamm.db`) janë bajt për bajt njësoj |
| testet e reja | 204: 59 për planifikimin, 39 për shkrimin (me baza prove), 57 për rolet, 45 për pastrimin, 4 për regjistrin |
| prishjet e qëllimshme | 19 prishje të rregullave të shkrimit; të gjitha kapen tash, 2 prej tyre vetëm pasi i forcova testet. 5 të tjera te planifikimi; të gjitha u kapën |
| suita e plotë | 2.396 kaluan, 434 u kapërcyen, 0 dështuan (5 minuta). Të kapërcyerat janë testet e vjetra të Postgres-it, të drejtuara te një portë e mbyllur që `coldmail-postgres` të mos preket: po ato 434 si te faza 1. Prej fazës 1 shtuan 204 teste, pikërisht ato të kësaj faze |

Numrat e plotë janë te `laeufe/lead-engine/phase2/` dhe te tabela
`discovery_run` e bazës (rreshtat 1 dhe 2).

## Si sillet një import i përsëritur

Importi mund të përsëritet sa kohë punon zinxhiri i vjetër:

- Te një firmë mbushen vetëm fushat bosh. Një vlerë që e ka shkruar një
  punë tjetër mbetet.
- Burimet, drejtuesit, email-at dhe gjykimet ndjekin zinxhirin e vjetër
  vetëm te rreshtat që i ka shkruar vetë importi. Rreshtat e punëve të
  tjera s'preken.
- Një kontroll më i vjetër s'e zëvendëson kurrë një më të ri. E njëjta
  vlen për gjykimet dhe për gjetjet catch-all.
- Bllokimet vetëm shtohen. Importi s'heq dhe s'ndryshon asnjë.
- Nëse një firmë e vjetër ndeshet me një firmë tjetër te baza (i njëjti
  domain ose i njëjti `kennung`), importi ndalet para shkrimit. S'bashkohet
  asgjë vetvetiu.

## Ku zbatohet

- `lead_engine/history_import.py`: leximi, planifikimi, shkrimi, kontrolli
  dhe vrapimi.
- `lead_engine/roles.py`: grupet e roleve. Një test e lidh me
  `pipeline/decision_maker.py`.
- `lead_engine/clean.py`: pastrimi i domain-eve, i adresave dhe i emrave.
- `werkzeuge/lead-engine-import-history.py`: komanda. Me `--dry-run` vetëm
  lexon dhe planifikon.
- `pipeline/dropcontact_register.py`: dy funksione të reja vetëm për lexim
  (`answer`, `catch_all_domains`). Zinxhiri i vjetër s'ndryshon.

## Serveri i ekipit: s'ka gjë për të marrë [provuar]

Me fjalën e Dafinës, më 16.12.2026 u lexua baza e serverit
(`prod-srv01-automations`). Lidhja ishte një sesion vetëm për lexim, që
s'mund të shkruajë. U morën vetëm numra dhe gjurmë (hash), pa emra.

| tabela te serveri | rreshta | krahasimi me Mac-un |
|---|---|---|
| `crm.kontakt` (përgjigjet) | 0 | s'ka asnjë përgjigje të ruajtur |
| `historie.opt_out`, `historie.kontakt`, `historie.uebergabe` | 0 | bosh |
| `betrieb.sperrliste` | 12 | të 12 janë edhe te Mac-u. Mac-u ka edhe 2 domain-e nga 27.11 |
| `betrieb.lauf_zustand` (gjendja e vrapimeve) | 5 | të gjitha të 06.11, të sjella nga Mac-u gjatë zhvendosjes (vrapimi demo dhe fushata e korrikut) |
| `betrieb.antwort_verbraucht` | 2 | vetëm gjurmë dhe datë, të 06.11 |
| `kern.firma` | 44.825 | gjendja e sinkronizimit të 05–06.11. Mac-u ka 45.304 |

Pra serveri s'ka asgjë që s'e ka Mac-u, dhe baza e re s'ka nevojë për
import nga serveri.

## Çka mbetet hapur

1. **Gabimi i `it_profil` te zinxhiri i vjetër** (pika 4 më sipër). Te
   serveri, pra te faqja e Oliverit, 1.336 firma janë "kampagnenfähig".
   195 prej tyre s'kanë gjykim IT "po": 144 kanë vetëm Prozess "po", 42
   Prozess dhe UB "po", 8 IT "jo" dhe 1 asnjë "po". Anasjelltas, 184 firma
   me IT "po" mungojnë nga lista.

   **U ndreq te kodi më 16.12** (rruga A, Dafina: "po bone IT njehere").
   Tash kolona merr vetëm gjykimet e dosjeve IT, dhe fiton gjykimi më i
   ri sipas kohës. Prova u bë mbi të dhënat e vërteta, pa shkruar asgjë
   [provuar]:
   - me rregullin e vjetër, llogaritja jep saktësisht bazën e sotme: 0
     dallime dhe 1.356 firma gati;
   - me ndreqjen, mbi të njëjtat dosje, gati mbeten 1.246. Hyjnë 106
     firma. Dalin 207 pa gjykim IT dhe 9 me IT "jo";
   - gjykimet IT të reja përputhen me ato të Lead Engine-it te 45.207 nga
     45.304 firma. Të 97 dallimet vijnë nga leximi Overture i zonës 30
     (10.12), që u shkrua pas ndërtimit të fundit të bazës (27.11);
   - 23 teste të reja; suita e plotë: 2.432 kaluan, 434 u kapërcyen, 0
     dështuan.

   **Baza e vjetër te Mac-u u rindërtua më 17.12** [provuar], pas
   kopjeve ruajtëse (njëra u kthye për provë):
   - 46.018 firma, prej tyre 714 të reja nga leximi Overture i zonës 30;
   - të gjitha firmat e vjetra e mbajtën `firma_uid`-in;
   - gjykimi IT përputhet me dosjet: 0 dallime;
   - gati: 1.356 → 1.294. Janë 46 më shumë se parashikimi, sepse hynë
     edhe email-at e kontrolluar të Dropcontact-it të 01.12. Ata s'kishin
     hyrë në bazë, sepse baza s'ishte rindërtuar pas 27.11.

   Faqja e Oliverit (serveri) s'u prek. Vegla e serverit vetëm shton
   firma që mungojnë atje dhe s'i ndryshon ato që janë, prandaj gjykimet
   e vjetra atje s'ndreqen me të. Dafina zgjodhi rrugën B më 17.12: një
   ndreqje e vetme e serverit (`ne-server.py --fix-judgements`). U
   ndërtua dhe u provua te Mac-u, mbi kopje. "Vetëm shiko" dhe shkrimi te
   serveri i vërtetë presin fjalën e saj. Plani dhe provat:
   `docs/plan-server-judgement-fix-2026-12-17.md`.
2. **Kopjet ruajtëse jashtë këtij disku.** Vendoset bashkë me serverin.
3. **491 email-a më të vjetër se 90 ditë.** Duhen rikontrolluar para çdo
   dërgimi. [rekomandim] Kjo bëhet te faza 5, me kontrollin e kutisë.
