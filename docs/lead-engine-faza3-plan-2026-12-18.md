# Plani i fazës 3: indeksi i firmave për tërë Gjermaninë (18.12.2026)

> **Gjendja: miratuar nga Dafina më 20.12.2026** ("vazhdo ku kemi mbet ne
> windows qka mujm me kry me kry"), me rekomandimet V1–V7 siç janë. Ndërtimi
> nis në Windows; vrapimet e vërteta mbeten për Mac-un (V7).
>
> **Gjendja e ndërtimit (20.12.2026):** hapat 1–5 dhe komanda janë
> ndërtuar dhe provuar me teste në Windows. Hapat 6 dhe 7 presin Mac-un.
> Shih pjesët "Çka u ndërtua" dhe "Hapi 6 te Mac-u" në fund.
>
> Kjo është faza 3 e planit `docs/lead-engine-platform-plan-2026-12-15.md`
> (pjesa 14 "Phase 3", bashkë me pjesët 3.1 dhe 4.2). Shenjat janë si te
> fazat e mëparshme: **[provuar]**, **[nga dokumenti]**, **[supozim]**,
> **[rekomandim]**.

## Çka kuptova (për ta konfirmuar)

**Qëllimi**, sipas planit: një listë e përbashkët e firmave kandidate për
tërë Gjermaninë, nga burimet falas: Common Crawl, OpenStreetMap (OSM) dhe
Overture. Çdo burim shkruan në të njëjtën formë, me burimin dhe datën. Një
punë e ndërprerë vazhdon aty ku mbeti. [nga dokumenti]

Plani e quan fazën të kryer kur [nga dokumenti]:

- të gjitha burimet shkruajnë në një formë të përbashkët;
- rreshtat e dyfishtë të burimeve njihen;
- dihet nga vjen çdo rresht;
- punët e ndërprera vazhdojnë;
- Google Places përdoret vetëm i kontrolluar, me koston të numëruar.

Kjo fazë vetëm **gjen** firmat dhe faqet e tyre. Leximi i faqeve Impressum
dhe nxjerrja e drejtuesve janë faza 4. Bashkimi i firmave dhe gjykimi i
profilit janë faza 5.

## Çka kemi tashmë [provuar]

- **Baza e Lead Engine-it** (faza 1), me të dhënat e vjetra brenda (faza
  2): 45.304 firma dhe 104.351 burime. Rri te Mac-u.
- **Tabelat që i duhen kësaj faze ekzistojnë:**
  - `discovery_run`: një vrapim i një burimi: çka u kërkua dhe sa larg
    arriti;
  - `source_record`: çka tha një burim për një firmë. Ka id-në brenda
    burimit, domain-in, kodin postar, datën dhe të dhënat siç erdhën. I
    njëjti burim me të njëjtën id ruhet vetëm një herë. Rreshti mund të
    mbetet pa firmë (`firma_uid` bosh).
- **Punët që vazhdojnë pas ndërprerjes** (`lead_engine/jobs.py`): çdo punë
  është një listë hapash te baza, dhe çdo hap kryhet saktësisht një herë.
- **Common Crawl, nga faza 0:**
  - shkarkimi i kujdesshëm i indeksit (`lead_engine/cc_index.py`): një
    lidhje, pushime pas çdo "provo më vonë", vazhdim i skedarit të
    ndërprerë;
  - njohja e domain-it dhe e faqeve Impressum e Kontakt
    (`lead_engine/coverage.py`);
  - leximi i një faqeje nga arkivi (`lead_engine/warc.py`).
- **Indeksi `.de` i tre muajve** (shtator, tetor, nëntor 2026) është
  tashmë i shkarkuar te Mac-u: rreth 25,5 GB. Bashkë kanë 2.506.810
  domain-e `.de`, prej tyre 1.177.997 me faqe Impressum. Te firmat e zonës
  30, tre muaj e ngrenë mbulimin e Impressum-it nga 23 % (një muaj) në
  44 %.
- **Overture:** `pipeline/sources/overture.py` lexon falas me DuckDB. Sot
  lexon vetëm një zonë, me rregullat e 10.12: vendet e mbyllura mbeten
  jashtë, Facebook-u e të ngjashmit s'janë faqe, email-at s'merren dhe
  telefoni merret.
- **OSM:** sot lexohet vetëm përmes Overpass-it, zonë për zonë
  (`pipeline/sources/overpass.py`), me etiketat e profileve: IT
  `office=it`, UB dhe Prozess `office=consulting`. Leximi i skedarit të
  tërë Gjermanisë me `osmium`, siç e kërkon plani, s'ekziston ende.
- **Pastrimi i domain-it** (`lead_engine/clean.py`) është i njëjti për çdo
  burim.

## Vendimet që duhen, me rekomandimin tim

Plani ndërtohet sipas rekomandimeve, përveç aty ku Dafina thotë tjetër.

**V1. Sa muaj Common Crawl.** Një (nëntori) apo tre (shtator–nëntor).
[rekomandim] Tre. Mbulimi i Impressum-it te zona 30 ngrihet nga 23 % në
44 % [provuar], dhe skedarët janë tashmë te Mac-u. Kostoja është vetëm
koha e leximit.

**V2. Domain-et jo `.de`** (`.com`, `.eu` e të tjera, me faqe gjermane).
[rekomandim] Jo në këtë fazë. Për t'i gjetur duhet indeksi i tërë: 300
skedarë për muaj [provuar], rreth 186 GB [supozim: 300 herë rreth 620 MB].
Maten më vonë, nëse raporti tregon boshllëk.

**V3. Overture dhe OSM: vetëm kategoritë e profileve apo të gjitha?**
[rekomandim] Vetëm kategoritë e profileve (IT; UB dhe Prozess), si sot.
Kategoritë e tjera s'na duhen për profilet tona. Nëse vjen një profil i
ri, lexohet prapë falas. Common Crawl s'ka kategori, prandaj aty hyjnë të
gjitha domain-et `.de`.

**V4. Faqet Impressum nga arkivi: në këtë fazë apo te faza 4?** Plani i
përmend në të dyja. [rekomandim] Faza 3 ruan vetëm **ku** rri faqja në
arkiv (skedari, vendi, gjatësia). Faqja lexohet te faza 4, bashkë me
nxjerrjen e emrave. Leximi i të gjitha faqeve zgjat rreth 14 ditë
[supozim, nga matja e fazës 0: një faqe në sekondë], dhe ka kuptim vetëm
bashkë me përpunimin e tyre.

**V5. Google Places.** [rekomandim] Në këtë fazë s'ndërtohet klienti dhe
s'bëhet asnjë thirrje. Në vend të tyre bëhet një **raport i boshllëqeve**:
për çdo zonë dhe profil, sa firma i gjejnë burimet falas, krahasuar me ato
që i gjeti zinxhiri i vjetër me Maps-in. Klienti i Google Places ndërtohet
vetëm kur raporti tregon një boshllëk dhe Dafina vendos, me numrat dhe
koston para (rregulli i 15.12.2026). Po ta dojë Dafina, raporti jep edhe
shkallët e dokumentit të 11.12 për kufirin e Maps-it (mbi 80 %, 50–80 %,
nën 50 %).

**V6. Firmat e reja.** [rekomandim] Faza 3 s'krijon asnjë firmë dhe asnjë
`firma_uid`. Kandidati lidhet vetëm me një firmë që ekziston dhe e ka të
njëjtin domain, që sipas rregullit është provë e fortë. Të tjerët mbeten
kandidatë pa firmë. Pse: Common Crawl sjell edhe blogje, dyqane e
shoqata. Firma krijohet vetëm kur faqja tregon se është firmë (faza 4) dhe
kur kalon profilin (faza 5).

**V7. Ku punohet.** [rekomandim] Kodi dhe testet ndërtohen në Windows, me
të dhëna të shpikura. Vrapimet e vërteta bëhen te Mac-u, pas `git pull`,
sepse aty është baza me të dhënat e vjetra dhe indeksi i shkarkuar.
Kështu mbetet një bazë e vetme.

## Hapat, secili me provën e vet

1. **Forma e përbashkët e kandidatit.**
   - Një funksion e kthen rreshtin e çdo burimi në `source_record`:
     - burimi dhe id-ja brenda burimit;
     - domain-i i pastruar dhe faqja;
     - kodi postar, ashtu siç e jep burimi;
     - data;
     - pjesa tjetër (emri, adresa, kategoria, koordinatat) te të dhënat e
       papërpunuara.
   - Id-ja brenda burimit s'ndryshon me kohën: te Common Crawl është
     faqja (host-i), te OSM `node/123`, te Overture id-ja e vendit.
   - Kandidati i Common Crawl-it është faqja, p.sh. `firma.jimdo.de`, jo
     domain-i i regjistruar `jimdo.de`. Kështu dy firma te `jimdo.de`
     mbeten dy firma, si te `lead_engine/clean.py`.
   - Një lexim i përsëritur s'shton dhe s'ndryshon asgjë. Një lexim më i
     ri e përditëson rreshtin, kurse një më i vjetër s'e prek. Te Common
     Crawl çdo muaj shtohet te rreshti, dhe faqja Impressum merret nga muaji
     më i ri që e ka.
   - Lidhja me firmën bëhet vetëm kur një firmë aktive ka të njëjtin
     domain (V6).
   - *Prova, me teste:*
     - kandidatë të shpikur nga të tri burimet;
     - i njëjti domain nga dy burime jep dy rreshta, të lidhur me të
       njëjtën firmë;
     - domain-i i panjohur mbetet pa firmë;
     - Facebook-u s'bëhet domain;
     - leximi i dytë jep 0 rreshta të rinj;
     - leximi më i vjetër s'mbishkruan të riun.

2. **Common Crawl: kandidatët nga indeksi.**
   - DuckDB i lexon skedarët e indeksit në disk.
   - Për çdo faqe me të paktën një përgjigje 200 ruhet një kandidat.
     Bashkë me të ruhen faqja më e mirë Impressum dhe Kontakt dhe vendi i
     saj në arkiv (V4).
   - Çdo skedar i indeksit është një hap pune: 14 për muaj.
   - *Prova:*
     - testet mbi një skedar të vogël Parquet të shpikur, me faqe 200 e
       404, ridrejtime, Impressum, Kontakt dhe domain me shumë faqe;
     - vrapimi i vërtetë te Mac-u jep për zonën 30 të njëjtat numra si
       faza 0: 23,4 % me Impressum në nëntor dhe 44,0 % në tre muaj.

3. **OSM: e tërë Gjermania nga një skedar.**
   - Skedari i Gjermanisë nga Geofabrik, rreth 4,5 GB [supozim], lexohet
     falas me `osmium`.
   - Merren objektet me emër dhe me etiketat e profileve (V3). Faqja,
     adresa, kodi postar dhe koordinatat merren kur janë.
   - Mbeten jashtë objektet e mbyllura (`disused:`, `was:`). Facebook-u e
     të ngjashmit s'merren si faqe, njësoj si te Overture.
   - *Prova:*
     - testet mbi një skedar të vogël OSM të shpikur;
     - vrapimi i vërtetë: numrat për zonën 30 krahasohen me dosjet e
       Overpass-it të zinxhirit të vjetër.

4. **Overture: e tërë Gjermania.**
   - Rregullat e 10.12 mbeten si te `pipeline/sources/overture.py`.
   - E re është vetëm zona: Gjermania, e ndarë në copa, ku çdo copë është
     një hap pune.
   - Versioni i Overture-s ruhet te vrapimi.
   - *Prova:*
     - testet me copa të shpikura, edhe me ndërprerje në mes;
     - vrapimi i vërtetë: me të njëjtin version të Overture-s, firmat me
       kod postar të zonës 30 janë po ato si te leximi i 10.12 (IT 719, UB
       478). Nëse ai version s'është më online, dallimet shpjegohen.

5. **Raporti i boshllëqeve** (V5).
   - Për çdo zonë dhe profil, raporti tregon dy gjëra:
     - sa firma të zinxhirit të vjetër i gjen edhe një burim falas, sipas
       domain-it;
     - sa kandidatë të rinj sjellin burimet falas.
   - Kandidati hyn në zonë vetëm me kod postar nga lista e zonës, si
     gjithmonë. Common Crawl s'ka kod postar. Kandidati i tij hyn në zonë
     vetëm përmes firmës ekzistuese, ose më vonë me kodin e Impressum-it
     (faza 4, rregulli i 15.12.2026).
   - *Prova:*
     - testet me një zonë të shpikur, me numrat e llogaritur me sy;
     - raporti i vërtetë për zonën 30, te Mac-u.

6. **Vrapimi i vërtetë te Mac-u dhe raporti.**
   - Pas `git pull`, bëhet kopja ruajtëse e bazës. Pastaj vrapojnë burimet
     një nga një: Overture, OSM, Common Crawl.
   - Raporti shkruhet te `docs/lead-engine-faza3-raport.md`. Për çdo burim
     tregon:
     - sa kandidatë solli, dhe sa prej tyre kanë faqe Impressum;
     - sa u lidhën me firma ekzistuese dhe sa janë të rinj;
     - sa ndahen me burimet e tjera;
     - kohën dhe diskun.
   - *Prova:*
     - leximi i dytë i çdo burimi s'ndryshon asnjë rresht;
     - të dhënat e vjetra mbeten njësoj: 45.304 firmat dhe burimet e fazës
       2, me numra dhe checksum para dhe pas.

7. **Mbyllja.**
   - Vrapon gjithë suita e testeve.
   - Përditësohet `project-context.md`.

## Çka s'bëhet

- Asnjë thirrje me pagesë: as Google Places, as Apify, as AI, as
  Dropcontact. Kostoja është 0.
- Asnjë vizitë në faqet live dhe asnjë lexim i faqeve Impressum (faza 4).
- Asnjë firmë e re dhe asnjë bashkim (faza 5).
- Zinxhiri i vjetër s'preket: as `coldmail-postgres`, as `master.db`, as
  listat, as serveri.

## Ku punohet

- **Këtu (Windows): kodi dhe testet**, me të dhëna të shpikura.
  - Testet e bazës kërkojnë Postgres-in e Lead Engine-it
    (`werkzeuge/lead-engine-stack.sh up db`).
  - Për këtë, `.env` i këtij kompjuteri merr një fjalëkalim të ri, vetëm
    për bazën lokale. Fjalëkalimi s'shfaqet kurrë.
  - Docker-i e shkarkon imazhin e bazës, rreth 1 GB (te Mac-u 1,01 GB).
  - Pa to, këto teste kapërcehen këtu dhe provohen te Mac-u.
- **Te Mac-u: vrapimet e vërteta** (hapi 6), pasi kodi të dalë me commit
  dhe push.

## Kosto, koha, rreziqet

- **Kosto:** 0.
- **Disku te Mac-u:** indeksi i Common Crawl-it është tashmë aty. OSM
  shton rreth 4,5 GB [supozim]. Overture merr vetëm sa lexon DuckDB.
- **Koha:**
  - ndërtimi: rreth 3–4 ditë pune [supozim];
  - vrapimet e vërteta maten te hapi 6.
- **Rreziqet:**
  - Common Crawl na bllokon kur shkojmë shpejt ("403", "503"). Veglat e
    fazës 0 ecin ngadalë dhe ndalen vetë pas tri refuzimeve [provuar].
  - Overture-a mban online vetëm dy versione (nga analiza A1). Versioni
    ruhet te çdo vrapim.
  - Paketa `osmium` instalohet edhe në Windows (4.4.0, me Python 3.12),
    dhe testet e OSM-së vrapuan këtu [provuar, 20.12]. Supozimi i 18.12 se
    s'instalohet ishte gabim.
  - Licenca e OSM-së (ODbL) e lejon përdorimin brenda firmës, dhe burimi i
    çdo rreshti ruhet. [supozim: s'e ka parë jurist]
  - Tabela `source_record` rritet shumë: nga Common Crawl vetëm rreth 2,5
    milionë rreshta [supozim, sipas numrit të domain-eve; me nëndomain-et
    pak më shumë]. Madhësia matet te hapi 6.

## Skedarët e rinj

- `lead_engine/discovery.py`: forma e përbashkët, shkrimi dhe lidhja me
  firmën.
- `lead_engine/discovery_cc.py`, `lead_engine/discovery_osm.py` dhe
  `lead_engine/discovery_overture.py`: tri burimet, secili si punë me
  hapa.
- `lead_engine/gap_report.py`: raporti i boshllëqeve.
- `werkzeuge/lead-engine-discover.py` (kodi te
  `lead_engine/discover_command.py`): komanda. Me `--dry-run` vetëm lexon
  dhe numëron.
- Testet e tyre te `tests/`.
- `requirements-lead-engine.txt`: shtohen `duckdb` (është te
  `requirements.txt`, po jo te imazhi) dhe `osmium`.

## Çka u ndërtua (20.12.2026, Windows)

Hapat 1–5 janë ndërtuar dhe provuar me teste, me të dhëna të shpikura. S'u
lexua asnjë burim i vërtetë dhe s'u shkrua asgjë te baza e vërtetë.

| Hapi | Skedari | Një hap pune |
|---|---|---|
| 1. Forma e përbashkët | `lead_engine/discovery.py` | – |
| 2. Common Crawl | `lead_engine/discovery_cc.py` | një skedar i indeksit (14 për muaj) |
| 3. OSM | `lead_engine/discovery_osm.py` | një skedar `.osm.pbf` |
| 4. Overture | `lead_engine/discovery_overture.py` | një katror 1° × 1° që e mbulon një skedar i Overture-s |
| 5. Raporti i boshllëqeve | `lead_engine/gap_report.py` | – (vetëm lexon) |
| Komanda | `werkzeuge/lead-engine-discover.py` | – |

**Çka shtova gjatë ndërtimit**, sepse e kërkon besueshmëria:

- **Komanda e bën vetë provën se s'u prek asgjë tjetër.** Para dhe pas
  çdo vrapimi i numëron rreshtat dhe llogarit një checksum për çdo gjë që
  faza 3 s'guxon ta prekë: firmat, rreshtat e fazës 2 dhe tabelat e tjera.
  Nëse ndryshon diçka, vrapimi del "failed" dhe e thotë cila tabelë.
  Shënimi mbetet te vrapimi edhe kur ai vazhdon më vonë.
- **`--again`** e lexon prapë, si vrapim të ri, një burim që është lexuar.
  Kështu provohet që leximi i dytë s'ndryshon asnjë rresht.
- **Rreshtat e fazës 2 s'ndryshohen kurrë**, edhe kur kanë të njëjtin
  burim dhe të njëjtën id. Kjo duhet sepse zinxhiri i vjetër ka edhe
  burimin `overture` (1.675 rreshta).
- **Një burim lexohet nga një vrapim njëherësh.** Dy vrapime të të njëjtit
  burim s'shkruajnë dot bashkë.
- **Email-at s'lexohen fare**, as nga Overture, as nga OSM.
- **Te Common Crawl rreshti mbetet i vogël.** Për çdo muaj dhe skedar
  ruhen vetëm numrat: sa faqe, sa me përgjigje 200, a ka Impressum ose
  Kontakt. Faqja më e mirë Impressum dhe Kontakt ruhet një herë, nga muaji
  më i ri. Me faqet e plota, rreshti do të ishte rreth 2,7 KB, dhe
  rreshtat janë rreth 2,5 milionë.
- **Shkrimi bëhet me pjesë nga 1.000 rreshta**, që një skedar i madh të
  mos e mbushë kujtesën.

**Çka doli ndryshe nga plani:**

- `osmium` instalohet edhe në Windows, dhe testet e OSM-së vrapuan këtu.
- Raporti i boshllëqeve jep përqindjet. Shkallët 80 % / 50–80 % / nën
  50 % nuk i shtova: sipas V5 shtohen vetëm po t'i dojë Dafina.
- Overture: kur një vend s'është më në versionin e ri, rreshti i tij
  mbetet me leximin e vjetër. Raporti i boshllëqeve numëron vetëm leximin
  më të ri që ka mbaruar, prandaj ai vend s'hyn në numra.
- `requirements-lead-engine.txt` merr `duckdb==2.0.1` dhe `osmium==4.4.0`.
  Imazhi Docker s'u rindërtua: komanda punon me `.venv` të makinës, si
  komanda e fazës 2.

**Testet:** 156 teste të reja te gjashtë skedarë
(`tests/test_lead_engine_discovery*.py`, `tests/test_lead_engine_gap_report.py`,
`tests/test_lead_engine_discover_command.py`). 155 kaluan; 1 vlen vetëm te
Mac-u (leja "vetëm pronari" e skedarit të raportit).

Suita e plotë në Windows (21.12): 2.520 kaluan, 459 u kapërcyen, 50
dështuan dhe 1 skedar s'u lexua. Asnjë prej tyre s'vjen nga faza 3. Të
gjitha vijnë nga mjedisi i Windows-it:

- 28 duan të dhënat e vrapimeve (`laeufe/`), që rrinë vetëm te Mac-u;
- 18 duan gjëra që Windows-i s'i ka (`os.WNOHANG`, skriptet `bash`);
- 3 kontrollojnë lejen "vetëm pronari" (0o600) të skedarëve;
- 1 pret mesazhin që jep baza te Mac-u kur s'përgjigjet;
- 1 skedar s'lexohet, sepse Windows-i s'e ka `signal.SIGKILL`.

Te Mac-u suita e plotë duhet të dalë pa rënie (hapi 7).

## Hapi 6 te Mac-u: komandat me radhë

Asgjë s'paguhet dhe asgjë s'dërgohet. Çdo vrapim e bën vetë kopjen
ruajtëse dhe e rikthen një herë si provë. Raportet shkojnë te
`laeufe/lead-engine/phase3/`. Komandat nisen nga dosja e projektit.

1. **Përgatitja:**
   - `git pull`;
   - `.venv/bin/pip install osmium==4.4.0` (falas, nga PyPI);
   - baza: `werkzeuge/lead-engine-stack.sh up db`.
2. **Overture:** `.venv/bin/python werkzeuge/lead-engine-discover.py
   overture`.
   - Pa `--release` lexohet versioni më i ri.
   - Për krahasimin me leximin e 10.12 te zona 30 (hapi 4 më sipër), me
     `--release` lexohet versioni i atëhershëm, nëse është ende online.
3. **OSM:**
   - shkarko `germany-latest.osm.pbf` nga
     https://download.geofabrik.de/europe/ te `laeufe/lead-engine/osm/`
     (rreth 4,5 GB, falas);
   - `.venv/bin/python werkzeuge/lead-engine-discover.py osm --file
     laeufe/lead-engine/osm/germany-latest.osm.pbf`.
4. **Common Crawl**, tre muajt një nga një:
   - `.venv/bin/python werkzeuge/lead-engine-discover.py common-crawl
     --crawl CC-MAIN-2026-39`, pastaj `CC-MAIN-2026-43` dhe
     `CC-MAIN-2026-47`;
   - me `--minutes 60` ndalet pas një ore, dhe e njëjta komandë vazhdon
     aty ku mbeti.
5. **Leximi i dytë:** secila komandë e mësipërme edhe një herë, me
   `--again`. Duhet të dalë `inserted 0`, `updated 0` dhe rreshti "left
   alone, checked before and after".
6. **Raporti i boshllëqeve:** `.venv/bin/python
   werkzeuge/lead-engine-discover.py gap-report --zone 30`, edhe për zonat
   e tjera që i do Dafina. Numrat shkruhen te
   `docs/lead-engine-faza3-raport.md`, bashkë me kohën dhe diskun. Këto
   dy i jep raporti i çdo vrapimi (`seconds` dhe `source_record_bytes`).

Komanda kthen 0 kur mbaron dhe 2 kur s'ka mbaruar ende (niset prapë).
Kthen 1 kur refuzon, ose kur ka ndryshuar diçka që faza 3 s'guxon ta
prekë. `--dry-run` vetëm lexon dhe numëron, pa bazë. Te Overture kjo do
të thotë që të dhënat shkarkohen dy herë, prandaj s'është e domosdoshme.
