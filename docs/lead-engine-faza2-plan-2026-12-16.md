# Plani i fazës 2: të dhënat e vjetra hyjnë te baza e re (16.12.2026)

> **Gjendja: rruga A u miratua nga Dafina më 16.12.2026 ("po nise") dhe u
> krye po atë ditë.** Çka ndryshoi pas leximit të të dhënave të vërteta
> (burimi është Postgres-i i Mac-ut, jo `master.db`), numrat dhe provat
> janë te `docs/lead-engine-faza2-raport.md`. Kjo është faza 2 e
> planit `docs/lead-engine-platform-plan-2026-12-15.md` ("Historical Data
> Migration"). Bëhet lokalisht, te baza e fazës 1. Kur të vijë serveri, baza
> kalon atje me kopjen ruajtëse.

## Çka kuptova (për ta konfirmuar)

**Qëllimi**, sipas planit: të dhënat e vjetra s'humbin dhe bëhen pjesë e
indeksit të ri. Kushtet:

- asnjë `firma_uid` s'ndërrohet;
- çdo rresht e mban burimin dhe datën e vet;
- skedarët origjinalë s'preken dhe kanë kopje;
- dublikatat dhe rastet e paqarta trajtohen me kujdes dhe dalin në raport.

**Çka kemi**, e numëruar më 16.12, vetëm me lexim:

| burimi | çka mban |
|---|---|
| `daten/stamm.db` | 44.825 `firma_uid`, 0 bashkime |
| `daten/master.db` | të njëjtat 44.825 firma (bashkësia e uid-ave është e njëjtë); 58.118 burime: Maps 52.207, Overpass 3.248, MailCom 951, Gelbe Seiten 893, vrapime 698, listë e vjetër 121 |
| | 3.808 drejtues nga Impressum-i; 1.723 prej tyre me email personal të kontrolluar nga Dropcontact-i |
| | profili IT: 4.467 po, 36.889 jo, 3.469 pa gjykim |
| | automatizimi: 2.618 po, 24.899 jo, 17.303 të pasigurt, 5 pa gjykim |
| | 1.888 email të përgjithshëm (info@ e të ngjashëm) |
| dosjet e vrapimeve (`laeufe/`, rreth 0,5 GB pa Lead Engine-in) | 3.638 përgjigje të Dropcontact-it me datën e kontrollit; 343 domain-e catch-all |
| listat e bllokimeve | `sperrliste-global.yaml` dhe dy skedarë te `laeufe/` |
| `historie.db`, `kontakte.db` | bosh, dhe 3 kontakte CRM |
| Instantly | asnjë e dhënë në disk; lidhet te faza 8 |

**Çka doli nga numërimi**, dhe si propozoj ta trajtoj:

- **19 drejtues kanë rolin "Prokurist".** Nuk hyjnë (rregulli i
  15.12.2026). Numërohen në raport.
- **697 drejtues s'kanë rol të shkruar.** Hyjnë me grupin "i panjohur", që
  kërkimi t'i dallojë.
- **Disa adresa u përkasin dy rreshtave:**
  - 9 adresa personale i kanë dy persona;
  - 7 adresa të përgjithshme i kanë dy firma;
  - 4 adresa janë njëherë personale e njëherë të përgjithshme.

  Rregulli i bazës është "një adresë = një rresht", që askujt të mos i
  shkruhet dy herë. Propozimi im:
  - adresa personale fiton mbi të përgjithshmen;
  - kur dy persona e kanë të njëjtën adresë, ajo lidhet me personin e firmës
    që e ka domain-in e adresës. Kur s'ka të tillë, lidhet me të parin.

  Të gjitha këto dalin në raport.
- **Gjykimet "pa gjykim" s'shkruhen.** Kush s'është gjykuar qartë s'hyn në
  fushatë, si te rregulli i 23.09.2026. "I pasigurt" shkruhet si "unsure".
- **0 domain-e të përbashkëta mes firmave.** Pra s'duhet asnjë bashkim
  automatik.
- **55 adresa të përgjithshme kanë shkronja të mëdha ose hapësira.** Ruhen
  me shkronja të vogla dhe pa hapësira, siç e kërkon baza.

## Rrugët

**A. Nga baza e konsoliduar (rekomandimi im).**

- `stamm.db` dhe `master.db` janë burimi kryesor.
- Datat e Dropcontact-it dhe domain-et catch-all vijnë nga regjistri
  ekzistues (`pipeline/dropcontact_register.py`), që i lexon dosjet e
  vrapimeve dhe është i testuar.
- Listat e bllokimeve vijnë nga skedarët e tyre.
- Importi mund të përsëritet sa kohë punon zinxhiri i vjetër. Kur s'ka gjë
  të re, s'ndryshon asgjë.

Çmimi i rrugës A:

| shpejt | besueshëm | lirë | thjeshtë |
|---|---|---|---|
| [supozim] 1–2 ditë punë | i lartë: ripërdor leximin e testuar, dhe numrat krahasohen me `master.db` që ekipi e njeh | 0 € | po |

**B. A, plus tekstet e faqeve.** Tekstet e faqeve dhe të Impressum-it nga
dosjet e vrapimeve (rreth 550 skedarë `webtext` dhe 390 `impressum`) ruhen
te baza si arkiv i papërpunuar, për fazën 4.

- Kushton [supozim] edhe gjysmë dite deri në një ditë.
- Sot s'na duhen: skedarët mbeten në disk të paprekur dhe mund të merren
  kur faza 4 ta dijë çka i duhet.

**C. Gjithçka nga dosjet e vrapimeve, pa `master.db`.** Rreth 6.500
skedarë JSON lexohen një nga një.

- Është më e plota, po [supozim] zgjat 4–5 ditë dhe është më e
  ndërlikuar.
- Rreziku: rezultati mund të dalë ndryshe nga `master.db`, që sot e
  përdorin ekipi dhe Oliveri.

**Rekomandimi:** rruga A tash. Tekstet e rrugës B merren te faza 4, po qe
se duhen.

## Hapat e rrugës A, secili me provën e vet

1. **Kopja para importit.**
   - Kopja ruajtëse e bazës së re bëhet me veglën e fazës 1.
   - Para dhe pas importit merret checksum-i i çdo skedari burim.
   - *Prova:* kopja rikthehet; skedarët burim janë bajt për bajt të
     njëjtë.
2. **Firmat dhe identiteti.**
   - Të 44.825 firmat hyjnë me `firma_uid`-in e `stamm.db`-së.
   - Të dhënat vijnë nga `master.db`: emri (si `trading_name`; emri
     ligjor vjen nga Impressum-i te faza 4), domain-i i pastruar, adresa,
     kodi postar, qyteti, telefoni.
   - *Prova:* bashkësia e uid-ave te baza e re është saktësisht ajo e
     `stamm.db`-së; asnjë uid i ri.
3. **Burimet.**
   - 58.118 rreshta te `source_record`, me burimin, prejardhjen, datën dhe
     fushat origjinale.
   - Çelësi i një burimi s'është numri i rreshtit te `master.db` (ai lëviz
     sa herë ndërtohet `master.db`). Është një çelës që s'ndryshon, p.sh.
     `place_id` i Maps-it ose id-ja e OSM-së.
   - *Prova:* numrat për çdo burim përputhen me `master.db`.
4. **Gjykimet.**
   - Profili IT dhe automatizimi shkojnë te `profile_result`, me arsyen dhe
     datën.
   - *Prova:* numrat përputhen; "pa gjykim" s'ka rresht.
5. **Drejtuesit dhe email-at.**
   - Hyjnë 3.808 drejtues pa Prokuristët.
   - Email-i personal e mban **datën e vërtetë të kontrollit** nga
     regjistri, jo datën e importit. Kështu rregulli i 90 ditëve vazhdon të
     punojë.
   - Email-at e përgjithshëm hyjnë si "të pakontrolluar".
   - 343 domain-et catch-all shënohen te `domain_mail`, me datën.
   - *Prova:*
     - numrat përputhen;
     - një test me të dhëna të shpikura tregon se data e kontrollit mbetet
       ajo e vërteta.
6. **Listat e bllokimeve** hyjnë te `suppression_list`.
7. **Raporti i importit.**
   - Tregon çka hyri, çka s'hyri dhe pse (Prokuristët, adresat e
     përbashkëta ...).
   - Numrat ruhen te baza (`discovery_run`), dhe një raport vetëm me numra
     shkon te `docs/`.
8. **Përsëritja.**
   - *Prova:* një import i dytë s'ndryshon asnjë rresht.
9. **Mbyllja:** gjithë suita e testeve dhe `project-context.md`.

## Çka s'bëhet

- **Asnjë pagesë dhe asnjë pyetje jashtë.** Dropcontact-i, Reacher-i për
  adresa të vërteta, Instantly-a dhe Apify-ja s'preken.
- **Asgjë e vjetër s'ndryshon.** `stamm.db`, `master.db`, dosjet e
  vrapimeve, Postgres-i i vjetër dhe serveri i ekipit vetëm lexohen ose
  s'preken fare.
- **Të dhënat personale** (emrat dhe adresat) hyjnë vetëm te baza lokale e
  Lead Engine-it, në Docker në këtë Mac, dhe te kopjet ruajtëse te
  `laeufe/` (jashtë git-it, vetëm për pronarin). Te `docs/` shkojnë vetëm
  numra.

## Skedarët e rinj (të planifikuar)

- `lead_engine/history_import.py`: leximi dhe shkrimi;
- `werkzeuge/lead-engine-import-history.py`: komanda, me kopjen para
  importit;
- `tests/test_lead_engine_history_import.py`: testet me të dhëna të
  shpikura;
- `docs/lead-engine-faza2-raport.md`: raporti me numra, pas importit.
