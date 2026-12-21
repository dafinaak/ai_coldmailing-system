# Plani i fazës 7: kërkimi dhe ndërfaqja për ekipin (21.12.2026)

> **Gjendja: e miratuar nga Dafina më 21.12.2026 ("po vazhdo") për hapat
> 1–8 në Windows, sipas rekomandimeve: kod dhe teste me të dhëna të
> shpikura, pa shkarkim nga interneti, pa prekur serverin dhe pa ndryshuar
> faqen e Oliverit.** Hapi 9 bëhet te Mac-u. Kjo është faza 7 e planit
> `docs/lead-engine-platform-plan-2026-12-15.md`: pjesa 10 "Search
> Interface and Lead Management", pjesa 7.3 "Saved searches" dhe pjesa 14
> "Phase 7". Shenjat janë si te fazat e mëparshme: **[provuar]**, **[nga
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
| **7** | **Kërkimi dhe ndërfaqja për ekipin** | **ky plan** |
| 8 | Instantly dhe kthimi i rezultateve | |
| 9 | Përditësimi mujor dhe puna e rregullt | |

## Çka kuptova (për ta konfirmuar)

**Qëllimi** [nga dokumenti]: ekipi i gjen firmat dhe drejtuesit në indeks,
me filtra, pa nisur mbledhje të re. Një kërkim është një grup filtrash i
ruajtur. Rezultati del menjëherë nga baza dhe eksportohet në Excel, në
formën që ekipi e njeh.

**Kriteret e pranimit** [nga dokumenti], dhe si i plotësojmë:

| kriteri | si sigurohet |
|---|---|
| kërkimi i ri lexon indeksin, s'nis mbledhje | faqet vetëm lexojnë bazën. S'ka buton që nis mbledhje apo pagesë (V10). |
| filtrat japin rezultate të qëndrueshme | i njëjti kërkim jep të njëjtat rreshta, në të njëjtën radhë. Numri në faqe është sa rreshtat e eksportit; e ruajnë testet. |
| përjashtimet zbatohen para eksportit | eksporti i kalon të gjitha përjashtimet e V7. Kur s'e lexon dot listën e bllokimeve, ndalet. |
| burimi dhe statusi i email-it ruhen | kolonat "Quelle - …" dhe statusi me datën e kontrollit, në çdo rresht (V6, V8) |
| skedarët përshtaten me punën e ekipit | fleta "Versandfertig" ka të njëjtat 24 kolona si listat FERTIG. Testi i krahason me listën e kolonave te `werkzeuge/zona32-itliste-final.py`. |

**Çka s'mbaron dot pa Mac-un.** Në Windows baza e Lead Engine-it është
bosh, prandaj faqet ndërtohen dhe provohen me të dhëna të shpikura. Me të
dhëna të vërteta shihen vetëm te Mac-u, pasi fazat 3–6 të kenë punuar
atje. Edhe fotot e Wholix-it janë vetëm te Mac-u
(`~/Desktop/wholix interface screenshots`). Pamja krahasohet me to atje.

## Çka kemi tashmë [provuar]

- **Ndërfaqja e ekipit** (`web/`):
  - FastAPI me faqe Jinja2. Pamja Wholix është te `web/static/stil.css`,
    pa asnjë kornizë JavaScript.
  - Hyrja është me fjalëkalim, me dy role: "team" dhe "berichte". Shiriti
    anësor ndërtohet te `web/nav.py`.
  - Te Mac-u niset me `./start-web.sh`. Në server punon si `coldmail-web`,
    dhe aty Oliveri e hap `/berichte`.
  - Ndërfaqja s'e njeh ende Lead Engine-in.
- **Faqja e Oliverit** (`/berichte`) lexon të dhënat e zinxhirit të vjetër
  (`master.db`, përmes Postgres-it të vjetër), jo Lead Engine-in.
- **Tabelat e Lead Engine-it:**
  - `search`: emri dhe filtrat, ende bosh;
  - `suppression_list`: 15 rreshta nga faza 2 (lista e bllokimeve,
    opt-out-et, skedari i Oliverit);
  - `send_event`: ngjarjet e Instantly-t (faza 6);
  - `company`: vendndodhja (PostGIS), forma juridike dhe regjistri.
    `size_band` s'e mbush asnjë burim.
- **Lista e ekipit** (`werkzeuge/zona32-itliste-final.py`):
  - Emri i skedarit:
    `<IT|Prozess|Beratung>-Liste-Emails-Zona<NR>-FERTIG-<koha>.xlsx`.
  - Fleta "Versandfertig" ka 24 kolona: Nr, Firma, Person, Position,
    E-Mail, Anrede, Hinweis, Telefon (Person), Telefon (Firma), Webseite,
    PLZ, Ort, Quelle - Firma, Quelle - Person, Quelle - Position, Quelle -
    E-Mail, Quelle - Telefon, LinkedIn (Person), LinkedIn (Firma),
    Mitarbeiter, Adresse (Handelsregister), PLZ (HR), Ort (HR), Land.
  - Fleta "Zur Kontrolle" mban rreshtat që kanë "Hinweis".
  - Fleta "Bezahlt, nicht versandfähig" mban adresat catch-all, të
    përgjithshme dhe private.
  - Koka e tabelës është blu e errët. Rreshti i parë rri i ngrirë dhe ka
    filtër automatik.
- **Rruga deri te Instantly:**
  - `pipeline/liste_als_json.py` lexon fletën e parë dhe kolonën "Anrede".
  - Importi ndalet te çdo adresë e bllokuar, e përgjithshme ose pa
    "Anrede".
- **Lista e bllokimeve e gjallë:**
  - E lexon `pipeline/config.lade_globale_sperrlisten_eintraege()`: lista
    e `/domains` (Postgres-i i vjetër) dhe opt-out-et. Kur s'arrin ta
    lexojë, ndalet; s'kthen listë bosh.
  - Domain-i krahasohet bashkë me nëndomain-et dhe me `*.`
    (`pipeline/sperrliste_pruefung.py`). Email-i krahasohet saktë.
  - Lead Engine ka vetëm kopjen e 16.12, dhe domain-in e krahason vetëm
    saktë.
- **Të kontaktuarit:**
  - Zinxhiri i vjetër heq vetëm email-at e fushatave të mëparshme
    (`pipeline/dedupe.py`) dhe opt-out-et. Listat e zonave s'e pyesin fare
    Instantly-n.
  - Te Lead Engine `send_event` mbushet që nga faza 6, por ende s'e përdor
    askush për të përjashtuar.
- **Rolet** (`lead_engine/roles.py`):
  - Drejtues janë: owner, ceo, managing_director, founder, board, partner
    dhe representative.
  - Radha është ajo e zinxhirit të vjetër: Inhaber para CEO-s, CEO-ja para
    Geschäftsführer-it.
- **Anrede:** `pipeline/anrede_spalte.baue_anrede()`.
  - Merr "civility" të Dropcontact-it kur e kemi, përndryshe listën e
    emrave.
  - Kur del bosh, duhet ta shohë njeriu.
- **Kodet postare:**
  - `pipeline/daten/plz_koordinaten.csv` (GeoNames) ka 10.815 kode, me
    vendin dhe koordinatat, bashkë me kodet e firmave të mëdha. Mjafton për
    qytetin dhe rrezen.
  - Bundesland kemi vetëm për 1.614 kode (`daten/plz-bundesland.json`).
    Kreis s'kemi fare.

## Vendimet që duhen, me rekomandimin tim

Plani ndërtohet sipas rekomandimeve, përveç aty ku thua tjetër.

**V1. Ku rrinë faqet.**

- (a) [rekomandim] Te ndërfaqja ekzistuese (`web/`), si grup i ri "Lead
  Engine" në shiritin anësor:
  - me të njëjtën hyrje, të njëjtën pamje Wholix dhe të njëjtin shirit;
  - logjika (kërkimi, përjashtimet, eksporti, numrat) rri te `lead_engine/`,
    si funksione që i thërret edhe një komandë terminali;
  - faqet e lexojnë bazën e Lead Engine-it drejtpërdrejt;
  - grupi del vetëm aty ku ndërfaqja ka të dhënat e lidhjes me Lead
    Engine-in. Sot kjo është vetëm te Mac-u; serveri `mailingsystem`
    mbetet si është.
- (b) Një API e Lead Engine-it në mes (porta 8010), që ndërfaqja ta pyesë.
  Vlen kur ndërfaqja dhe Lead Engine rrinë në dy serverë të ndryshëm. Mund
  të shtohet më vonë pa e rishkruar logjikën.
- (c) Ndërfaqe e veçantë te Lead Engine-i: dy hyrje dhe dy pamje. Kjo bie
  ndesh me "Interface = Wholix-Nachbau".

Pse (a): një ndërfaqe për ekipin, siç e kërkon AGENTS.md. Ura (b) ndërtohet
kur ta dimë ku do të rrijë Lead Engine në server.

**V2. Gjuha e faqeve.** [rekomandim]

- Tekstet e faqeve të reja janë në anglisht, sipas rregullit "kodi i ri
  në anglisht, edhe tekstet në ekran".
- Kolonat e Excel-it mbeten gjermanisht, sepse ekipi dhe veglat i lexojnë
  me këta emra.
- Faqet e vjetra mbeten gjermanisht. Pra ndërfaqja do të jetë e përzier,
  derisa të rifreskohen edhe ato.

**V3. Rajoni.**

- Mënyrat e zgjedhjes:
  - zona, me listën e Oliverit nga `pipeline/zonen.py`;
  - një listë kodesh e ngjitur;
  - fillimi i kodit (p.sh. "30");
  - qyteti;
  - rrezja rreth një kodi ose qyteti;
  - Bundesland ose Kreis.
- [rekomandim] Çdo mënyrë kthehet në një listë kodesh postare, dhe pastaj
  vlen rregulli i vjetër: firma hyn vetëm me një kod nga lista, që ia jep
  një nga burimet e saj. Kodi i Handelsregister-it s'vlen. Rrethi i
  rrezes vetë s'vendos asgjë, si te Overture.
- Firmat që hyjnë **vetëm** me kodin e Impressum-it:
  - (a) [rekomandim] dalin në fletën e veçantë "Nur Impressum-PLZ", jo te
    "Versandfertig". Mbeten aty derisa t'i shohësh.
  - (b) Dalin te "Versandfertig", me shënim te "Hinweis" dhe edhe te "Zur
    Kontrolle".

  Pse (a): rregulli i 15.12 kërkon që t'i shohësh para dërgimit. Fleta e
  veçantë s'importohet dot pa dashje.
- Bundesland dhe Kreis:
  - (a) [rekomandim] Një shkarkim i vetëm, falas, i skedarit të kodeve
    postare të GeoNames për Gjermaninë (licenca CC BY 4.0; burimi
    shënohet). Bëhet te Mac-u, dhe skedari lexohet në një tabelë të re.
  - (b) Pa Bundesland e Kreis tash.

**V4. Filtrat e tjerë.**

- **Profili:** një ose më shumë nga it, prozess, unternehmensberater.
  - Merret vetëm "po" i versionit aktual.
  - Firma duhet të ketë gjithmonë edhe "s'është ofrues automatizimi", si
    te V1 e fazës 6. Ky kusht s'hiqet dot nga faqja.
- **Fjalët kyçe** (që duhen dhe që s'duhen):
  - (a) [rekomandim] Kërkohen te emri, te domain-i dhe te kategoritë e
    burimeve (Overture, OSM).
  - (b) Kërkohen edhe te teksti i faqeve. Kjo do një kolonë dhe një indeks
    të ri teksti; e masim më vonë nëse duhet.
- **Forma juridike:** zgjidhet nga lista e mbyllur e fazës 4 (GmbH, UG,
  e.K., GbR …).
- **Madhësia e firmës:** s'del në faqe, sepse s'e mbush asnjë burim. Shtohet
  kur të vijë një burim.

**V5. Rolet.** Ndërtohen të dyja mënyrat e planit.

- **Radhë** (parazgjedhja, si sot): një person për firmë.
  - [rekomandim] Merret drejtuesi më i lartë sipas radhës së roleve që ka
    email të gatshëm (V6).
  - Kur dikush më lart s'ka ende email, rreshti merr shënim te "Hinweis".
- **Të gjithë:** çdo drejtues i roleve të zgjedhura.
- Në të dyja mënyrat:
  - personi pa emër ose pa mbiemër s'del, sepse pa to s'ka "Anrede";
  - kush e ka lënë firmën s'del kurrë;
  - Prokuristët s'janë fare në bazë.
- "Anrede" llogaritet me `baue_anrede()`, si sot. Kur del bosh:
  - rreshti mbetet, me shënim, dhe del edhe te "Zur Kontrolle";
  - importi te Instantly ndalet derisa ta plotësojë njeriu.

**V6. Cilësia e email-it.** [rekomandim]

- Te "Versandfertig" hyn vetëm email personal "valid", i kontrolluar
  brenda 90 ditëve, nga Reacher-i ose nga Dropcontact-i.
- **Catch-all** s'hyn kurrë te "Versandfertig". Me opsionin "trego
  catch-all" dalin në fletën "Catch-all, nicht bestätigt", si fleta
  "Bezahlt, nicht versandfähig" sot.
- **S'eksportohen:**
  - adresat risky, unknown dhe të pakontrolluarat;
  - adresat e përgjithshme (info@ …).

  Numri i tyre del në faqe si "pa email të gatshëm".
- **"Quelle - E-Mail"** thotë prej nga erdhi adresa (faqja, motori,
  Dropcontact-i ose historia) dhe kur u kontrollua.
- **Fleta "Info"** i numëron veç email-at e motorit. Për ta vlen kufiri i
  kthimeve që e cakton ti para dërgimit të parë (faza 8).

**V7. Përjashtimet**, para çdo liste dhe çdo eksporti. [rekomandim]

Asgjë s'fshihet: ajo që hiqet kalon në një fletë më vete, me arsyen, si te
rregulli i 01.12.

1. **Lista e bllokimeve, e gjallë.**
   - Lexohet me të njëjtin funksion dhe krahasohet njësoj si te zinxhiri i
     vjetër: domain-i me nëndomain-et dhe `*.`, email-i saktë.
   - Bashkë me të merret edhe `suppression_list` e Lead Engine-it.
   - Kur s'lexohet dot, eksporti ndalet.
   - Kush është aty s'del fare, si sot.
2. **S'dalin fare:**
   - ata që e kanë lënë firmën;
   - adresat bounced;
   - ata që janë çregjistruar te Instantly.
3. **Të kontaktuarit më parë** kalojnë te fleta "Schon angeschrieben".
   - Kontakt quhet "sent" te `send_event` i Instantly-t, ose email-i në
     fushatat e vjetra.
   - [rekomandim] Pa afat kohor: të njëjtën ofertë s'ia dërgojmë askujt dy
     herë.
4. **Ata që janë tashmë në një listë** kalojnë te fleta "Schon auf einer
   Liste".
   - Lista quhet një eksport i mëparshëm i Lead Engine-it, ose një listë
     FERTIG e zinxhirit të vjetër.
   - Kur e njëjta listë eksportohet prapë, njerëzit e saj lejohen, me
     shënim.
5. **Prozess para Beratung:** personi që është në një listë Prozess, te
   lista Beratung kalon në fletën "Prozess - hequr".
6. **Freskia e Instantly-t:**
   - Faqja tregon kur është lexuar Instantly-ja për herë të fundit.
   - Kur s'është lexuar kurrë, ose leximi është më i vjetër se 7 ditë, e
     thonë qartë edhe faqja edhe fleta "Info".
   - Ndalesa e fortë vjen te faza 8, para dërgimit.

**V8. Eksporti.**

- **Excel** [rekomandim]:
  - fleta e parë është "Versandfertig", me saktësisht 24 kolonat dhe stilin
    e listave FERTIG;
  - pas saj vjen "Zur Kontrolle";
  - pastaj fletët e V3, V6 dhe V7, vetëm kur kanë rreshta;
  - në fund "Info": filtrat, koha, kush e bëri, numrat dhe sa të freskëta
    janë të dhënat.

  Kështu `liste_als_json.py` dhe ekipi e lexojnë skedarin si sot.
- **Emri dhe vendi:**
  - `<IT|Prozess|Beratung>-Liste-Emails-<emri i kërkimit>-LE-<koha>.xlsx`;
  - ruhet te `laeufe/lead-engine/exports/`, jo te dosja kryesore, dhe pa
    fjalën "FERTIG".

  Pse: veglat e vjetra (bashkimi i zonave, kontrolli i dyfishtave) i marrin
  vetë skedarët FERTIG të dosjes kryesore. Një skedar i Lead Engine-it aty
  do t'u përzihej pa e vënë re askush.
- **CSV:** të njëjtat kolona si "Versandfertig", UTF-8, me presje.
- **Regjistri i eksporteve:** çdo eksport ruhet në dy tabela të reja,
  `export` dhe `export_row`:
  - kush e bëri dhe kur;
  - me cilat filtra;
  - cili person, cila adresë dhe në cilën fletë.

  Pa to s'dihet kush është tashmë në një listë (V7.4), dhe faza 8 s'ka nga
  ta marrë listën.
- **Kush i shkarkon:** vetëm roli "team". Skedarët s'hyjnë në git.

**V9. Faqet.**

1. **Kërkimi:**
   - formulari me filtrat;
   - numrat menjëherë: firmat, drejtuesit, sa kanë email të gatshëm, sa
     s'kanë, sa janë përjashtuar dhe pse;
   - lista me 50 rreshta për faqe;
   - butonat "Ruaje kërkimin" dhe "Eksporto" (Excel ose CSV).
2. **Kërkimet e ruajtura:**
   - emri, filtrat, kush e bëri dhe eksportet e tij;
   - kërkimi s'fshihet, por arkivohet, sepse eksportet i referohen.
3. **Faqja e firmës:** gjithçka e pjesës 10.5 të planit.
   - emrat, forma juridike, regjistri, domain-i dhe adresa;
   - profilet me arsyen, dhe burimet;
   - drejtuesit me rolin dhe statusin;
   - email-at me prejardhjen dhe çdo kontroll;
   - bashkimet, historiku i përpunimit dhe ai i Instantly-t.

   Firma e bashkuar del një herë, me të dhënat e të gjitha rreshtave të
   saj. Personat dalin te faqja e firmës, pa faqe të veçantë.
4. **Pasqyra** (dashboard): numrat e pjesës 10.4.
   - firmat, sa kanë faqe dhe sa kanë drejtues;
   - personat sipas rolit;
   - email-at sipas prejardhjes dhe statusit;
   - domain-et catch-all;
   - vrapimet e fundit dhe burimet;
   - AI-ja me koston, Google Places (sot 0), Dropcontact-i dhe Instantly-ja.

   Llogariten në çast. Nëse te Mac-u dalin të ngadalta, ruhen për 10
   minuta.
5. **Përjashtimet:**
   - të gjitha listat bashkë, me burimin e secilës;
   - këtu shtohet dhe hiqet vetëm te lista e Lead Engine-it (burimi
     "manual", me arsyen dhe emrin e atij që e bëri);
   - lista globale e domain-eve mbetet te `/domains`.

**V10. Asnjë punë s'niset nga faqja.** [rekomandim]

- Faqja tregon çka mungon, p.sh. "120 drejtues pa email të kontrolluar",
  dhe komandën që e bën.
- Nisja nga faqja vjen me fazën 9.

Pse: disa hapa paguhen ose pyesin jashtë dhe duan fjalën tënde çdo herë,
kurse një buton mund ta shtypë kushdo i ekipit.

**V11. Faqja e Oliverit mbetet si është.** [rekomandim]

- Ajo vazhdon me të dhënat e vjetra.
- Kalon te Lead Engine kur Lead Engine të ketë të dhëna të vërteta në
  server, me fjalën tënde.
- Oliveri s'i sheh faqet e reja në këtë fazë: roli "berichte" mbetet vetëm
  te `/berichte`.

**V12. Leximi i sigurt.** [rekomandim]

- Çdo faqe lexon brenda një transaksioni "vetëm lexim". Aty vetë Postgres-i
  e ndalon çdo shkrim.
- Çdo kërkim ka kufi kohe (p.sh. 15 sekonda), që një kërkim i rëndë të mos
  e zërë bazën.
- Shkruajnë vetëm tri gjëra: ruajtja e kërkimit, përjashtimet manuale dhe
  regjistri i eksporteve.

## Hapat, secili me provën e vet

Hapat 1–8 bëhen në Windows, me kod dhe teste me të dhëna të shpikura. Hapi
9 bëhet te Mac-u, me të dhënat e vërteta.

1. **Migrimi:**
   - tabelat e reja `export`, `export_row` dhe `postcode_area` (kodi,
     vendi, Bundesland, Kreis, koordinatat);
   - kolona `search.archived_at`;
   - indekset që i duhen kërkimit.

   *Prova:* testi i skemës, dhe migrimi lart e poshtë mbi bazën e testit.
2. **Rajonet** (`lead_engine/regions.py`):
   - çdo mënyrë e V3 kthehet në listë kodesh;
   - skedari i GeoNames lexohet në tabelë me një komandë, pa internet.
     Skedari shkarkohet te Mac-u.

   *Prova:* kode të shpikura, rrezja me koordinata të njohura, dhe zona me
   listën e saj.
3. **Kërkimi** (`lead_engine/search.py`): nga filtrat te firmat dhe
   personat, me numrat.

   *Prova:*
   - i njëjti kërkim dy herë jep të njëjtën gjë;
   - numri është sa rreshtat;
   - çdo filtër ka testin e vet;
   - firma që hyn vetëm me kodin e Impressum-it del veç.
4. **Përjashtimet** (`lead_engine/exclusions.py`): V7.

   *Prova:*
   - çdo burim përjashtimi ka rastin e vet;
   - nëndomain-i dhe `*.` sillen si te zinxhiri i vjetër, sepse përdoret i
     njëjti funksion;
   - kur lista e bllokimeve s'lexohet, eksporti ndalet.
5. **Eksporti** (`lead_engine/export.py`): Excel, CSV dhe regjistri.

   *Prova:*
   - kolonat e "Versandfertig" krahasohen me listën `KOPF` te
     `werkzeuge/zona32-itliste-final.py`. Skedari lexohet si tekst, pa u
     nisur;
   - `liste_als_json.py` e lexon skedarin;
   - çdo person del vetëm një herë;
   - te "Versandfertig" s'ka asnjë catch-all.
6. **Pasqyra** (`lead_engine/dashboard.py`).

   *Prova:* numrat mbi të dhëna të shpikura që i dimë përpara.
7. **Faqet** te `web/`: grupi "Lead Engine", me pesë faqet e V9.

   *Prova:*
   - testet e faqeve, me hyrje testimi dhe bazë testimi;
   - roli "berichte" s'i sheh;
   - pa lidhje me Lead Engine-in grupi s'del, dhe faqet e vjetra s'ndryshojnë.
8. **Komanda** `werkzeuge/lead-engine-search.py`: kërkimet e ruajtura dhe
   eksporti nga terminali.
9. **Te Mac-u**, pas vrapimeve të fazave 3–6 atje:
   1. shkarkimi falas i GeoNames dhe leximi i tij;
   2. faqet me të dhëna të vërteta, dhe krahasimi i pamjes me fotot e
      Wholix-it;
   3. eksporti i zonës 30, dhe krahasimi me listën e vjetër të zonës 30;
   4. raporti `docs/lead-engine-faza7-raport.md`.

## Çka s'bëhet

- S'dërgohet asgjë dhe s'krijohet asnjë fushatë te Instantly (kjo është
  faza 8).
- S'niset asnjë punë nga faqja (V10).
- Faqja e Oliverit s'ndryshon (V11).
- Veglat e zinxhirit të vjetër s'ndryshojnë. Vetëm lexohen dhe përdoren.
- Serveri `mailingsystem` s'preket. Faqet e reja shkojnë atje kur Lead
  Engine të jetë në server, me fjalën tënde.
- S'ka filtër për madhësinë e firmës, as kërkim në tekstin e faqeve (V4).

## Ku punohet

- **Windows:** hapat 1–8, kod dhe teste me të dhëna të shpikura.
- **Mac:** hapi 9.
- S'ka asnjë thirrje me pagesë. E vetmja gjë që merret nga jashtë është
  shkarkimi falas i GeoNames te Mac-u, nëse thua po te V3.

## Kosto, koha, rreziqet

- **Kosto:** 0.
- **Koha:** ndërtimi në Windows zgjat rreth sa faza 6A [supozim].
- **Rreziqet:**
  - **Shpejtësia** me firmat e tërë Gjermanisë s'dihet pa Mac-un.
    Mbrojtja: indekset, kufiri i kohës dhe 50 rreshta për faqe. E masim te
    hapi 9.
  - **Skedarët e vjetër:** listat FERTIG dhe fushatat e vjetra rrinë te
    Mac-u dhe në server. Në Windows provohen me skedarë të shpikur.
  - **Pamja:** fotot e Wholix-it s'janë këtu. Faqet ndërtohen me pjesët e
    pamjes që ndërfaqja i ka tashmë, dhe krahasohen me fotot te Mac-u.
  - **Të dhënat personale** në eksporte rrinë jashtë git-it dhe i shkarkon
    vetëm roli "team". Çdo eksport ruan kush e bëri.
  - **Gjuha:** ndërfaqja do të jetë përzier gjermanisht dhe anglisht (V2).

## Skedarët e rinj (të planifikuar)

- `lead_engine/migrations/versions/<nr>_searches_and_exports.py`
- `lead_engine/regions.py`, `lead_engine/search.py`,
  `lead_engine/exclusions.py`, `lead_engine/export.py`,
  `lead_engine/dashboard.py`
- `web/routen/lead_engine.py` dhe faqet te `web/templates/lead_engine/`
- `web/nav.py`: grupi "Lead Engine", vetëm kur ka lidhje me Lead
  Engine-in
- `werkzeuge/lead-engine-search.py`
- testet te `tests/` dhe `tests/web/`

## Çka u ndërtua (21.12.2026, në Windows)

Hapat 1–8 janë ndërtuar. Gjithçka u provua me të dhëna të shpikura:
- asgjë s'u shkarkua nga interneti;
- serveri s'u prek dhe faqja e Oliverit s'ndryshoi;
- asnjë email s'u dërgua dhe asnjë fushatë s'u krijua.

**Skedarët e rinj:**

- `lead_engine/migrations/versions/c7d2e8f41a90_searches_and_exports.py`:
  - tabelat `postcode_area`, `export` dhe `export_row`;
  - kolonat `search.archived_at` dhe `suppression_list.added_by`.
- `lead_engine/regions.py` (hapi 2):
  - shtatë mënyrat e rajonit kthehen në listë kodesh: zona, kodet,
    fillimi i kodit, qyteti, rrezja, Bundesland-i dhe Kreis-i;
  - lexon skedarin e GeoNames dhe tabelën e vjetër
    `pipeline/daten/plz_koordinaten.csv`.
- `lead_engine/search.py` (hapi 3): filtrat dhe kërkimi.
- `lead_engine/exclusions.py` (hapi 4): përjashtimet e V7.
- `lead_engine/export.py` (hapi 5): Excel-i, CSV-ja dhe regjistri i
  eksporteve.
- `lead_engine/dashboard.py` (hapi 6):
  - pasqyra dhe faqja e firmës;
  - leximi i faqeve, në transaksion që s'shkruan dot dhe ndalet pas 15
    sekondash.
- `lead_engine/saved.py`: kërkimet e ruajtura, përjashtimet me dorë dhe
  lista e eksporteve.
- `web/routen/lead_engine.py`, me shtatë shabllone te
  `web/templates/lead_engine/` (hapi 7).
- `lead_engine/search_command.py` dhe `werkzeuge/lead-engine-search.py`
  (hapi 8), me katër nënkomanda: `postcodes`, `find`, `export` dhe
  `searches`.

**Ndryshime të vogla te skedarët që ekzistonin:**

- `lead_engine/models.py`: tabelat e reja.
- `lead_engine/email_candidates.py`: rregulli "gati sipas profilit" u nda
  në funksionin `industry_ready()`. Tash e përdorin njësoj faza 6 dhe
  faza 7.
- `lead_engine/instantly_history.py` dhe `lead_engine/emails_command.py`:
  leximi i Instantly-t, kur ruhet, shënohet si vrapim. Kështu lista e di
  kur u lexua historia për herë të fundit (V7.6). Prova me `--dry-run`
  s'shënohet.
- `lead_engine/regions.py`: zona jashtë Gjermanisë refuzohet me mesazh të
  qartë, jo me gabim.
- `web/app.py`: përfshin rrugët e reja dhe `app.state.lead_engine`.
- `web/nav.py`: grupi "Lead Engine" në menu.
- `web/static/stil.css`: vetëm klasa të reja `le-*`, në fund të skedarit.
  Asgjë ekzistuese s'ndryshoi.

**Ku dalin faqet.** Grupi "Lead Engine" del vetëm kur `.env` ka
`LEAD_ENGINE_PAGES=1`. Faqet punojnë kur aty janë edhe cilësimet e bazës
së Lead Engine-it; pa to, faqja thotë se baza s'është e lidhur. Kjo vlen
vetëm për Mac-un. Serveri s'e ka këtë, prandaj atje s'ndryshon asgjë.
Kontejneri i serverit s'ka SQLAlchemy. Aplikacioni s'e ngarkon Lead
Engine-in kur niset, dhe një test e ruan këtë.

**Një gjetje që duhet ta dish: "Anrede"-ja.**

Rregulli i vjetër (`pipeline/anrede_spalte.py`) njeh vetëm 16 emra femrash,
dhe çdo emër tjetër e lexon si mashkull. Te listat e vjetra kjo ndreqej me
gjininë që e kthen Dropcontact-i bashkë me adresën. Pa të, më 03.09.2026
katërmbëdhjetë gra dolën "Herr".

Te motori ynë, adresa shpesh s'vjen nga Dropcontact-i, pra gjinia mungon.
Prandaj "Anna Muster" do të dilte "Herr Muster". Tash eksporti e merr
gjininë kështu, me këtë radhë:

1. nga Impressum-i ("Herr"/"Frau"), kur është ruajtur;
2. nga përgjigjja e Dropcontact-it, kur adresa u kontrollua atje;
3. përndryshe "Herr" mbetet si te rregulli i vjetër, por rreshti merr
   shënimin "Anrede nur aus dem Vornamen geraten - bitte prüfen" dhe del
   te "Zur Kontrolle". Fleta "Info" i numëron.

Kjo s'e zgjidh plotësisht. Para dërgimit të parë me adresa të motorit
(faza 8), duhet vendosur si caktohet gjinia. P.sh.: një listë më e madhe
emrash, ose "Anrede" bosh, që e plotëson njeriu.

**Vendime të vogla gjatë ndërtimit.** Secili ka arsyen e vet. E ndryshoj
nëse s'të pëlqen.

1. **Kodi postar i firmës** numërohet si burim, si te zinxhiri i vjetër.
   - Përjashtim: kur është i njëjti me kodin e Impressum-it të saj. Atëherë
     firma hyn "vetëm me Impressum" dhe del veç.
   - Kodi i Handelsregister-it (Dropcontact) s'numërohet kurrë.
2. **Zona me disa profile** merr listat e kodeve të të gjithë profileve
   të zgjedhur. Eksporti është gjithmonë i një profili, prandaj merr vetëm
   listën e vet.
3. **"I kontaktuar" dhe "i ç'regjistruar"** shikohen për të gjitha adresat
   e personit, jo vetëm për atë që del në listë. Kush u ç'regjistrua me një
   adresë, s'i shkruhet as me tjetrën. "Bounced" vlen vetëm për adresën e
   vet.
4. **Adresa në listën e bllokimeve** e heq personin, edhe kur ai ka adresë
   tjetër.
5. **Listat e vjetra** lexohen nga fleta "Versandfertig", e nëse s'ka, nga
   fleta e parë.
   - Personi njihet me email, ose me emër (pa tituj) bashkë me domain-in.
   - Nëse një listë s'lexohet, eksporti ndalet. Nuk vazhdon pa e ditur
     kush është aty.
6. **Prozess para Beratung-ut.**
   - Te lista Beratung, personi i një liste Prozess kalon te "Prozess -
     hequr".
   - Te lista Prozess, personi mbetet, me shënimin që te lista Beratung
     duhet lëvizur.
7. **Rreshti vetëm me kodin e Impressum-it që ka edhe adresë catch-all**
   shkon te "Nur Impressum-PLZ", me shënimin "Catch-all".
8. **Faqja e kërkimit** e mban 2 minuta atë që lexon jashtë Lead
   Engine-it: listën e bllokimeve, listat FERTIG dhe fushatat e vjetra.
   Eksporti i lexon gjithmonë rishtas.
9. **Excel-i:** kolonat e Handelsregister-it dhe të LinkedIn-it mbeten
   bosh. "Quelle - Telefon" thotë "Firma (Index)" kur ka numër.
10. **Përjashtimi me dorë** ruan kush e shtoi. Mund të hiqet vetëm ai që
    është shtuar me dorë. Listat e tjera ndryshohen te vendi i tyre.
11. **Eksporti i dytë i të njëjtit kërkim të ruajtur** i mban njerëzit e
    vet, me shënimin "Schon im Export Nr. … derselben Suche". Eksporti i
    një kërkimi tjetër i çon ata te "Schon auf einer Liste".
12. **Teksti mbetet tekst në Excel.** Emri i një firme vjen nga faqet e
    internetit dhe nga hartat. Po të fillonte me "=", Excel-i do ta
    lexonte si formulë. Tash një qelizë e tillë ruhet si tekst. Kjo vlen
    edhe për emrin e listës, që e shkruan njeriu. CSV-ja s'ndryshon, sepse ajo
    shkon te Instantly, jo te Excel-i.

**Çka mbetet për fazën 8:** `werkzeuge/dublikata-mes-profileve.py` i
lexon vetëm listat te rrënja e projektit. Eksportet e Lead Engine-it rrinë
te `laeufe/lead-engine/exports/`. Para dërgimit duhet t'i lexojë edhe
ato.

## Radha te Mac-u (7)

Çdo hap që shkruan në bazë bën më parë kopje ruajtëse. `--dry-run` vetëm
numëron. Asnjë hap s'dërgon email.

1. `git pull`, pastaj `.venv/bin/python -m lead_engine.migrate upgrade`.
2. Kodet postare:
   1. `.venv/bin/python werkzeuge/lead-engine-search.py postcodes
      --plz-koordinaten --dry-run`, pastaj pa `--dry-run`;
   2. GeoNames: shkarko falas `DE.zip` nga
      `https://download.geonames.org/export/zip/` dhe hape. Pastaj
      `postcodes --geonames DE.txt --dry-run`.
   3. Shiko numrat: duhet të dalin 16 Bundesland dhe rreth 400 Kreis.
      Nëse Kreis-at dalin gabim, ndreqet kolona e supozuar te
      `regions.read_geonames()`, para se të ruhet. Vetëm pastaj niset pa
      `--dry-run`.
3. Faqet:
   - shto `LEAD_ENGINE_PAGES=1` te `.env` i Mac-ut;
   - nis `./start-web.sh` dhe hap `/lead-engine/search`;
   - krahaso pamjen me fotot e Wholix-it.
4. Historia e Instantly-t, leximi i parë, me fjalën tënde:
   `werkzeuge/lead-engine-emails.py instantly-history`. Pa të, çdo listë del
   me paralajmërimin "never read".
5. Zona 30:
   1. `werkzeuge/lead-engine-search.py find --profile it --zone 30 --show
      20`;
   2. pastaj `export --profile it --zone 30 --name "Zona 30 LE"`;
   3. krahasimi me listën e vjetër `IT-Liste-Emails-Zona30-FERTIG-*.xlsx`:
      kush është te të dyja, kush vetëm te njëra, dhe pse.
6. Suita e plotë e testeve. Te Mac-u duhet të kalojnë edhe testet e lejeve
   të skedarëve dhe të vrasjes së procesit.
7. Raporti `docs/lead-engine-faza7-raport.md`.

## Testet e fazës 7

Gjendja më 21.12.2026, në Windows.

**125 teste të reja, të gjitha kalojnë:**

| Skedari | Teste |
|---|---|
| `tests/test_lead_engine_regions.py` | 33 |
| `tests/test_lead_engine_search.py` | 20 |
| `tests/test_lead_engine_exclusions.py` | 16 |
| `tests/test_lead_engine_export.py` | 23 |
| `tests/test_lead_engine_dashboard.py` | 14 |
| `tests/test_lead_engine_search_command.py` | 6 |
| `tests/web/test_lead_engine_pages.py` | 13 |

- Firmat, personat, adresat, listat e vjetra dhe fushatat e vjetra janë
  të shpikura, me domain-e `.example`. Asnjë test s'pyet internetin,
  Instantly-n apo Dropcontact-in.
- Testi i eksportit krahason 24 kolonat me `KOPF` te
  `werkzeuge/zona32-itliste-final.py`. Skedarin e vjetër e lexon si tekst
  dhe s'e nis. Pastaj e lexon eksportin me `pipeline/liste_als_json.py`.
- Testi i faqeve provon edhe dy gjëra:
  - ndërfaqja niset pa SQLAlchemy, si në server;
  - roli "berichte" s'i sheh faqet e reja.
- Dy skedarë testesh që ekzistonin u plotësuan:
  - `tests/test_lead_engine_schema.py` i njeh tri tabelat e reja;
  - `tests/test_lead_engine_emails_command.py` provon që leximi i
    Instantly-t shënohet, por prova me `--dry-run` jo.

**Tërë suita e projektit** (21.12, me fazën 7): 3.173 kaluan, 460 u
kapërcyen, 50 ranë, 1 skedar s'u lexua.

- Te faza 6 ishin 3.048 kaluan, me po aq rënie dhe kapërcime. Shtesa
  është saktë 125, testet e reja.
- Lista e rënieve është e njëjta, emër për emër, me atë të fazës 6. Asnjë
  s'është te skedarët e fazës 7.
- Suita u nis në dy pjesë njëherësh: njëra me Lead Engine-in dhe faqet,
  tjetra me pjesën tjetër. Dy testet e fundit të eksportit u shtuan pasi
  ishte nisur e para, prandaj u nisën veç, bashkë me testet e faqeve dhe
  të komandës, që e përdorin eksportin: 42 kaluan.
- Pas testeve s'mbeti asnjë bazë testimi te kontejneri `lead-engine-db`.

Te Mac-u suita niset prapë e plotë. Aty duhet të kalojnë edhe testet e
lejeve të skedarëve dhe të vrasjes së procesit, si te faza 6.
