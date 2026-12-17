# Raporti i fazës 0: Lead Engine

> Plani: `docs/plan-lead-engine-2026-12-15.md`. Ky raport mbushet hap pas
> hapi. Vendimet e Dafinës vijnë te hapi 0.5, kur të jenë gati të gjitha
> testet. Shenjat janë si te plani: **[provuar]**, **[nga dokumenti]**,
> **[supozim]**, **[rekomandim]**.
>
> Këtu rrinë vetëm numrat e përgjithshëm. Emrat dhe adresat e personave
> rrinë te `laeufe/lead-engine/` (jashtë git-it).

## Gjendja e hapave

| hapi | gjendja |
|---|---|
| 0.1a shpejtësia e shkarkimit | **kryer** 15.12.2026 |
| 0.1b indeksi `.de` në disk | **kryer** 15.12.2026 |
| 0.1c mbulimi i firmave që i njohim | **kryer** 15.12.2026 |
| 0.1d firmat që faqja live s'na i hapi | **kryer** 15.12.2026 |
| 0.2 firmat e reja (mostër 5 %) | pa nisur |
| 0.3 testi i formatit të email-it | **kryer** 15.12.2026 |
| 0.4 kontrolli i kutisë (Reacher) | pret vendimin V8 (serveri) |
| 0.5 raporti dhe vendimet | pa nisur |

## 0.1a Shpejtësia e shkarkimit (15.12.2026) [provuar]

**Çka u bë:** `werkzeuge/lead-engine-cc-index.py --fetch 1`. Vegla i lexoi
"kokat" e 300 skedarëve të indeksit, gjeti ata me faqe `.de` dhe shkarkoi
një nga mesi i tyre, me një lidhje të vetme. Falas, pa llogari, pa prekur
askënd.

| | |
|---|---|
| arkivi | `CC-MAIN-2026-47` (nëntor 2026) |
| kokat e 300 skedarëve | 15 sekonda; 14 skedarë me faqe `.de`, 102.488.500 rreshta |
| skedari i provës | `part-00154-…`, 621 MB |
| koha | 15 sekonda (42 MB në sekondë). Shkarkimi i parë i po atij skedari zgjati rreth 25 sekonda. |
| përgjigje "503" | asnjë, në asnjërin shkarkim |
| rreshtat në disk | 7.351.573, njësoj si te koka e skedarit |

Prova: `laeufe/lead-engine/cc-index/CC-MAIN-2026-47/download-log.jsonl`.

**Çka do të thotë:**

- "503"-at e mëngjesit i shkaktonte leximi me shumë kërkesa paralele
  (DuckDB), jo arkivi vetë. Me një lidhje arkivi jep shpejt.
- Të 14 skedarët `.de` janë rreth 9 GB [supozim: 14 herë rreth 620 MB] dhe
  vijnë brenda pak minutash.
- Për indeksin nuk na duhet AWS. Pyetja e hapur zhvendoset te leximi i
  faqeve Impressum. Aty bëhet një kërkesë e vogël për çdo faqe, dhe atë e
  mat hapi 0.2.

## 0.1b Indeksi `.de` në disk (15.12.2026) [provuar]

**Çka u bë:** `werkzeuge/lead-engine-cc-index.py --fetch all`. Të 13 skedarët
që mungonin u shkarkuan një nga një, me 5 sekonda pushim mes tyre.

| | |
|---|---|
| skedarë | 14, të gjithë "OK" |
| madhësia | 8,6 GB |
| koha | rreth 7 minuta për 13 skedarët (20 MB në sekondë mesatarisht) |
| përgjigje "503" ose prova të dyta | asnjë |
| rreshtat në disk | 102.488.500, saktë si te kokat e skedarëve |

Prova: `laeufe/lead-engine/cc-index/CC-MAIN-2026-47/download-log.jsonl`.

**Çka do të thotë:** lista e plotë e faqeve `.de` të arkivit të nëntorit
është në disk, e plotë. Një kërkim në të zgjat sekonda: 1.173 domain-e u
kontrolluan për 1 sekondë (0.1c).

## 0.1c Mbulimi i firmave që i njohim (15.12.2026) [provuar]

**Çka u bë:** `werkzeuge/lead-engine-coverage.py`. Vegla i mori 1.572
domain-et e firmave të zonës 30, pra çdo firmë me faqe interneti dhe me kod
postar nga lista e zonës. Për secilin shikoi dy gjëra:

- a ka arkivi i nëntorit ndonjë faqe të tij;
- a ka faqe Impressum ose Kontakt. Këtë e njeh nga adresa e faqes, p.sh.
  `/impressum`.

1.173 domain-e `.de` u kontrolluan në disk për 1 sekondë. 399 të tjerët,
kryesisht `.com`, u kontrolluan te arkivi, një nga një.

Katër "firma" mbetën jashtë, sepse faqja e tyre rri te një platformë:
sites.google.com, squarespace, skool dhe eu.com. Aty arkivi s'e dallon
faqen e firmës nga faqet e të tjerëve. Kjo ndjek rregullin tonë për
Facebook-un e të ngjashmit.

| grupi | firma | jo `.de` | në arkiv | me Impressum | Impressum ose Kontakt |
|---|---|---|---|---|---|
| IT (të njohura) | 90 | 25 | 62 (68,9 %) | 16 (17,8 %) | 43 (47,8 %) |
| Prozess (të njohura) | 23 | 3 | 16 (69,6 %) | 6 (26,1 %) | 11 (47,8 %) |
| UB (të njohura) | 139 | 33 | 87 (62,6 %) | 28 (20,1 %) | 54 (38,8 %) |
| IT (vetëm listat FERTIG) | 30 | 8 | 26 (86,7 %) | 8 (26,7 %) | 18 (60,0 %) |
| Prozess (vetëm FERTIG) | 7 | 1 | 4 (57,1 %) | 1 (14,3 %) | 2 (28,6 %) |
| UB (vetëm FERTIG) | 22 | 5 | 20 (90,9 %) | 8 (36,4 %) | 15 (68,2 %) |
| çdo firmë e zonës 30 | 1.572 | 399 | 968 (61,6 %) | 372 (23,7 %) | 634 (40,3 %) |

Si lexohet tabela:

- "Të njohura" janë firmat e listave FERTIG, plus firmat e dosjeve që e
  kaluan profilin.
- "Në arkiv" do të thotë të paktën një faqe që u hap normalisht (përgjigje
  200).
- Impressum sipas mbaresës: `.de` 23,4 % (275 nga 1.173), të tjerat 24,3 %
  (97 nga 399).

Prova: `laeufe/lead-engine/phase0/coverage-20261215-1222.json` dhe `.csv`.

**Gjatë matjes arkivi na bllokoi.** Kërkimi i parë i domain-eve jo `.de`
kishte 0,5 sekonda pushim mes kërkimeve.

- Pas 179 kërkimeve në rreth 4 minuta, arkivi u përgjigj me "403"
  (ndalim). Një kërkim i matur bën 11 kërkesa te arkivi. Pra kjo ishte
  rreth 1.800–2.000 kërkesa, rreth 7–8 në sekondë [supozim: 11 kërkesa për
  çdo kërkim].
- Bllokimi zgjati rreth 4–6 minuta: në 11:59 ende "403", në 12:01 prapë
  "200".
- Vegla s'u ndal vetë. Bëri edhe rreth 200 kërkime që dështuan, derisa e
  ndala unë.
- Common Crawl e thotë hapur: "403" është frenimi i tyre për ata që pyesin
  shumë shpejt. Ata kërkojnë që klienti të ngadalësojë sapo sheh një
  refuzim (faqja e gjendjes, status.commoncrawl.org).
- **Ndreqja:** 5 sekonda mes kërkimeve dhe 60 sekonda pas një refuzimi.
  Pas 3 refuzimeve radhazi, vegla ndalet vetë. Me këtë ritëm, 224
  kërkimet e mbetura shkuan për 20 minuta, pa asnjë refuzim.
- **Shpejtimi:** kërkimi bëhet tash me çelësin e renditjes së arkivit, dhe
  lexon rreth 1 MB në vend të gjithë skedarit (rreth 600 MB). 36 kërkime u
  bënë me të dyja mënyrat, dhe dhanë saktë të njëjtat rreshta.

**Çka do të thotë:**

1. **Arkivi i një muaji i ka pak faqe Impressum.** Ka ndonjë faqe për 6
   nga 10 firma, po faqen Impressum vetëm për rreth 1 nga 4 (23,7 %). Te
   listat FERTIG del IT 8 nga 30 dhe UB 8 nga 22. [supozim] Arsyeja:
   Common Crawl lexon pak faqe për çdo faqe interneti të vogël, shpesh
   vetëm faqen kryesore.
2. **Kjo e dobëson idenë kryesore të dokumentit**: që firmat e reja të
   gjenden nga faqet Impressum të arkivit. Me një muaj arkiv, 3 nga 4
   firma s'do të dukeshin fare. Numri është kufi i poshtëm: s'numërohen
   firmat që e kanë Impressum-in në faqe me emër tjetër (p.sh.
   `/rechtliches`) ose në fund të faqes kryesore.
3. **Rruga që e thotë plani:** kur mbulimi del i ulët, provohen 2–3 arkiva
   më të vjetra.
   - Nëse arkivat bashkë e ngrenë shumë mbulimin e Impressum-it, ideja
     mbetet e gjallë.
   - Nëse jo, Lead Engine duhet t'i lexojë faqet vetë, si zinxhiri i
     sotëm, dhe arkivi mbetet vetëm ndihmë.
4. **Arkivi ka kufi shpejtësie**, dhe ky kufi vlen edhe për 0.2. Atje
   duhet një kërkesë për çdo faqe Impressum.

## 0.1c, pjesa 2: tre muaj arkiv bashkë (15.12.2026) [provuar]

**Çka u bë:** me fjalën e Dafinës ("po vazhdo"), u shkarkua pjesa `.de` e
dy arkivave më të vjetra: tetori (`CC-MAIN-2026-43`) dhe shtatori
(`CC-MAIN-2026-39`). Pastaj `werkzeuge/lead-engine-coverage-crawls.py` i
kontrolloi në disk 1.173 firmat `.de` të zonës 30, në secilin muaj dhe në
të tre bashkë. Firmat jo `.de` (një e katërta) s'u kontrolluan këtu.

| | tetor | shtator |
|---|---|---|
| kokat e 300 skedarëve (10 njëherësh, 10 sekonda pushim) | 6 minuta | 7 minuta |
| skedarë `.de` | 14, të gjithë "OK" | 14, të gjithë "OK" |
| madhësia, koha e shkarkimit | 8.454 MB, 5 minuta | 8.484 MB, 4 minuta |
| rreshtat | 100.279.314, saktë | 100.471.701, saktë |
| refuzime ose prova të dyta | asnjë | asnjë |

Firmat `.de` të zonës 30 me faqe Impressum:

| grupi | firma | nëntor | tetor | shtator | **të tre bashkë** | në arkiv (bashkë) | Impressum ose Kontakt (bashkë) |
|---|---|---|---|---|---|---|---|
| IT (të njohura) | 65 | 18,5 % | 20,0 % | 27,7 % | **50,8 %** | 73,8 % | 66,2 % |
| Prozess (të njohura) | 20 | 15,0 % | 30,0 % | 25,0 % | **45,0 %** | 75,0 % | 45,0 % |
| UB (të njohura) | 106 | 18,9 % | 22,6 % | 22,6 % | **48,1 %** | 70,8 % | 53,8 % |
| IT (vetëm FERTIG) | 22 | 27,3 % | 22,7 % | 50,0 % | **68,2 %** | 90,9 % | 90,9 % |
| Prozess (vetëm FERTIG) | 6 | 0 % | 33,3 % | 16,7 % | **33,3 %** | 66,7 % | 33,3 % |
| UB (vetëm FERTIG) | 17 | 29,4 % | 23,5 % | 29,4 % | **76,5 %** | 100 % | 94,1 % |
| çdo firmë `.de` e zonës 30 | 1.173 | 23,4 % | 19,6 % | 20,0 % | **44,0 %** | 67,4 % | 53,7 % |

Si rritet me çdo muaj (çdo firmë `.de` e zonës 30, mesatarja e
kombinimeve):

| muaj arkiv | me Impressum |
|---|---|
| 1 | 21,0 % |
| 2 | 34,1 % (+13 pikë) |
| 3 | 44,0 % (+10 pikë) |

Vetëm 56 firma e kanë Impressum-in në të tre muajt. 348 të tjera e kanë
vetëm në njërin muaj.

Për tërë Gjermaninë, `.de`:

| | domain-e | me faqe Impressum |
|---|---|---|
| nëntor | 2.043.296 | 501.156 |
| tetor | 2.071.147 | 467.427 |
| shtator | 2.041.444 | 465.378 |
| të tre bashkë | 2.506.810 | 1.177.997 |

Prova: `laeufe/lead-engine/phase0/coverage-crawls-20261215-1320.json` dhe
`.csv`; shkarkimet te `download-log.jsonl` i secilit arkiv.

**Çka do të thotë:**

1. **Çdo muaj i arkivit lexon faqe të tjera** të së njëjtës firmë. Prandaj
   tre muaj bashkë e dyfishojnë pothuajse mbulimin: 44 % e firmave të zonës
   30 kanë faqe Impressum, kundrejt 23 % me një muaj.
2. **Te firmat që i duam më shumë, mbulimi është i mirë:** te listat
   FERTIG, IT 68 % dhe UB 77 %. Kjo e ringjall idenë e dokumentit, po vetëm
   për një pjesë. Rreth gjysma e firmave s'shihet ende nga faqja Impressum.
   Për to mbeten Maps, OSM, Overture dhe leximi live.
3. **Çdo muaj i shtuar sjell më pak** (+13, pastaj +10 pikë). [supozim]
   Muaji i 4-t deri i 6-ti do të sillnin ndoshta nga 5 deri në 8 pikë
   secili. Por Impressum-i nga një arkiv 6 muaj i vjetër mund të ketë
   drejtues që kanë ikur (rreziku "Impressum i vjetër" te plani).
4. **Leximi bëhet më i madh.** Tre muaj bashkë kanë 1,18 milionë domain-e
   `.de` me faqe Impressum, dhe për secilin duhet një kërkesë.
   - Te kërkimet e 0.1c kaluan pa refuzim rreth 1,5–2 kërkesa në sekondë
     për 20 minuta [supozim: numri i kërkesave është i llogaritur, jo i
     numëruar].
   - Me një faqe në sekondë, pra pak nën atë ritëm, leximi i të gjithave
     zgjat rreth 14 ditë. Mostra 5 % e 0.2 (rreth 59.000 faqe) zgjat rreth
     16 orë.
   - Me ritmin shumë të kujdesshëm të 0.1d (një faqe në 2,3 sekonda), të
     gjitha do të zgjasnin rreth 31 ditë dhe mostra rreth 38 orë.
   - [supozim] Brenda AWS-it, ku rri vetë arkivi, leximi do të ishte shumë
     më i shpejtë, por kushton dhe kërkon llogari.

## 0.1d Firmat që faqja live s'na i hapi (15.12.2026) [provuar]

**Çka u bë:** `werkzeuge/lead-engine-archive-impressum.py`. U morën dy
grupe nga dosjet e zonës 30, vetëm firma me kod postar nga lista e zonës:

- **A:** 21 firma që e kaluan profilin, po Impressum-i live s'u lexua
  ("impressum i palexueshem"). Këto janë kontakte të humbura krejt. Sipas
  profilit: IT 6, Prozess 5, UB 10.
- **B:** 263 firma, faqja kryesore e të cilave s'dha tekst live. Prandaj
  profili i tyre u gjykua vetëm nga emri dhe kategoria. Sipas profilit: IT
  158, Prozess 99, UB 6.

Për secilën firmë vegla bëri këto hapa:

1. mori nga arkivi kopjen më të re të Impressum-it, nëse kishte;
2. e lexoi me një kërkesë, me 2 sekonda pushim mes kërkesave;
3. e gjykoi me rregullin e zinxhirit tonë: të paktën 300 shkronja dhe
   fjala "Impressum".

| grupi | firma | kopje Impressum në arkiv | të lexueshme | me emër roli | me kod postar të zonës |
|---|---|---|---|---|---|
| A | 21 | 2 | 2 | 1 | 1 |
| B | 263 | 26 | 21 | 17 | 12 |

- Leximi i një kopjeje zgjati 0,31 sekonda, pa llogaritur pushimin.
- U bënë 28 kërkesa, pa asnjë refuzim.
- Të gjitha kopjet janë nga nëntori 2026.
- 5 kopje s'e kaluan rregullin. Janë kryesisht faqe në anglisht
  ("Imprint"), të cilat i njëjti rregull i hedh poshtë edhe live.
- Tre tekste i kontrollova me sy. Janë faqe Impressum të vërteta, me
  umlautet të lexuara drejt.

Prova: `laeufe/lead-engine/phase0/archive-impressum-20261215-1224.json`
dhe `.csv`. Tekstet rrinë te `laeufe/lead-engine/phase0/archive-impressum/`,
për testet e fazës 1.

**Çka do të thotë:**

1. **Arkivi i shpëton pak nga firmat që faqja live na i mbyll.** Te grupi A
   2 nga 21 (10 %). Te grupi B 21 Impressum të lexueshme nga 263 (8 %).
2. [supozim] Faqet që s'na hapen live zakonisht mungojnë edhe në arkiv, për
   të njëjtat arsye. Ato faqe ose bllokojnë robotët, ose ndërtohen vetëm me
   JavaScript, ose s'punojnë fare.
3. Pra premtimi i dokumentit për "humbjet nga bllokimi" vlen vetëm për një
   pjesë të vogël të firmave. Si ndihmë, arkivi është falas dhe i shpejtë
   (0,3 sekonda për faqe). Si themel, nuk mjafton.

## 0.3 Testi i formatit të email-it (15.12.2026) [provuar]

**Çka u bë:** `werkzeuge/lead-engine-format-test.py`. Vegla i lexoi nga
dosjet tona të gjitha adresat që Dropcontact-i i ka gjetur ndonjëherë
(përmes regjistrit, vetëm lexim), dhe për secilën e gjeti formatin. Renditja
e formateve u mësua nga gjysma e domain-eve dhe u provua te gjysma tjetër,
pastaj anasjelltas, që testi të mos e shohë përgjigjen paraprakisht.
Asnjë email nuk u dërgua dhe asnjë kuti postare nuk u pyet. E vetmja pyetje
jashtë ishte DNS-i për serverin e postës së çdo domain-i.

| | |
|---|---|
| persona me adresë nga Dropcontact-i | 2.515 |
| i përshtaten një formati të njohur | 99,9 % |
| hamendja e parë e qëllon adresën | 36,8 % |
| brenda 3 hamendjeve | 68,4 % |
| brenda 5 hamendjeve | 87,3 % |
| s'e gjen asnjë hamendje | 1,0 % |

**Domain-i i postës nuk është gjithmonë ai i faqes.** Te 250 persona (10 %)
adresa rri në domain tjetër. 163 prej tyre kanë të njëjtin emër me mbaresë
tjetër (`.de` te faqja, `.com` ose `.eu` te posta), 5 janë nëndomain-e, dhe
rreth 80 kanë domain krejt tjetër. Kur motori i ndërton adresat vetëm mbi
domain-in e faqes, numrat bien:

| hamendja mbi domain-in e faqes | |
|---|---|
| e para e qëllon | 33,4 % |
| brenda 3 | 61,8 % |
| brenda 5 | 78,8 % |

**Formatet** (shembull: Hans Müller):

| formati | shembull | persona | % |
|---|---|---|---|
| emri.mbiemri | `hans.mueller@` | 969 | 38,5 |
| e.mbiemri | `h.mueller@` | 415 | 16,5 |
| mbiemri | `mueller@` | 393 | 15,6 |
| emri | `hans@` | 253 | 10,1 |
| inicialet | `hm@` | 239 | 9,5 |
| embiemri | `hmueller@` | 198 | 7,9 |
| emrimbiemri | `hansmueller@` | 29 | 1,2 |
| të tjera (17 me formate të rralla, 2 pa format) | | 19 | 0,8 |

Inicialet janë të vërteta: u kontrolluan 10 raste rastësisht, dhe secila
adresë ishte shkronja e parë e emrit dhe e mbiemrit.

**Umlautet:** 401 persona kanë ä, ö ose ü në emër. 399 prej tyre e shkruajnë
ue/oe/ae, vetëm 2 u/o/a.

**Sipas ofruesit të postës:**

| ofruesi | persona | hamendja e parë | brenda 3 |
|---|---|---|---|
| Microsoft 365 | 1.141 | 38,9 % | 70,9 % |
| IONOS | 237 | 35,9 % | 65,0 % |
| Hornetsecurity (filtër spami) | 231 | 32,5 % | 72,3 % |
| Strato | 114 | 32,5 % | 58,8 % |
| Google | 97 | 32,0 % | 61,9 % |
| të tjerë | 686 | 36,6 % | 66,8 % |
| ofrues të vegjël ose pa server poste | 9 | | |

Te çdo ofrues i madh formati më i shpeshtë është emri.mbiemri. Një renditje
e veçantë për çdo ofrues nuk e përmirëson hamendjen e parë: numrat dalin
njësoj. Të paktën 339 persona (13,5 %) e kanë postën pas një filtri spami
(Hornetsecurity, NoSpamProxy, Sophos, Trend Micro e të ngjashëm).

Prova: `laeufe/lead-engine/phase0/format-test-20261215-1104.json`; 20
shembuj për t'i parë Dafina te
`laeufe/lead-engine/phase0/format-examples-20261215-1104.csv`.

**Çka do të thotë:**

1. **Formati vetëm nuk mjafton.** Hamendja e parë qëllon rreth 33 herë në
   100, mbi domain-in e faqes. Pa kontroll, dy nga tri email-a do të
   ktheheshin. Pra motori ynë punon vetëm nëse punon kontrolli i kutisë
   (0.4).
2. **Me kontroll, premtimi është i madh.** Nëse kontrolli jep përgjigje të
   qartë, 5 hamendje për person e gjejnë adresën te rreth 79 % e këtyre
   personave. Me domain-in e postës të gjetur drejt, te rreth 87 %.
3. **Pengesat e kontrollit:** 45 % e personave e kanë postën te Microsoft
   365, dhe të paktën 13,5 % pas filtrave të spamit. A japin këta përgjigje
   të qartë, s'e dimë [dokumenti thotë se Microsoft 365 shpesh jo]. Këtë e
   mat 0.4, dhe tash ai është testi më i rëndësishëm i fazës 0.
4. **Domain-i i postës duhet gjetur.** Te 10 % e personave posta rri në
   domain tjetër nga faqja. [rekomandim] Motori e merr domain-in e postës
   nga email-i i publikuar te Impressum-i ose te faqja, kur ka të tillë.
5. **Umlautet:** mjafton forma ue/oe/ae. Forma u/o/a mund të lihet anash,
   dhe kështu kursehen kontrolle.
6. **Kufiri i testit:** mat vetëm 2.515 personat ku Dropcontact-i gjeti
   adresë. Te 1.123 të tjerët s'e dimë adresën e vërtetë, dhe ndoshta janë
   rastet më të vështira.
7. [supozim] Te firmat ku e dimë një adresë, i njëjti format vlen ndoshta
   edhe për drejtuesit e tjerë të firmës (V6). Kjo s'u mat, sepse kemi
   pothuajse vetëm një adresë për firmë.
