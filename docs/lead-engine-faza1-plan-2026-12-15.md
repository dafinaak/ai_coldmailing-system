# Plani i fazës 1: infrastruktura dhe baza, lokalisht (15.12.2026)

> **Gjendja: miratuar nga Dafina më 15.12.2026 ("po vazhdo"), ndërtuar dhe
> provuar lokalisht po atë ditë.** Kjo është faza 1 e planit
> `docs/lead-engine-platform-plan-2026-12-15.md`, me vendimin 6 të
> 15.12.2026: faza 1 nis lokalisht me Docker, dhe serveri me qira zgjidhet
> më vonë brenda kësaj faze. Çka ndryshoi gjatë ndërtimit dhe provat e çdo
> hapi janë në fund të dokumentit.

## Çka ndërtohet

Themeli i tërë platformës, në këtë Mac, brenda Docker-it:

- baza e të dhënave (Postgres me PostGIS, për kërkimet sipas vendit);
- Redis-i, radha e punëve në sfond;
- Reacher-i, kontrolli i email-it;
- API-ja (FastAPI);
- punëtori i punëve në sfond (Celery).

I njëjti skedar Docker Compose kalon më vonë te serveri me qira, pa u
shkruar prapë.

## Çka nuk bëhet në këtë fazë

- **Asnjë server me qira dhe asnjë pagesë.** Jashtë shkon vetëm shkarkimi
  i imazheve Docker dhe i paketave Python.
- **Asnjë kontroll i vërtetë email-i.** Reacher-i pyetet vetëm për një
  adresë në një domain që s'mund të ekzistojë (`test@example.invalid`).
  Kështu s'kontaktohet asnjë server poste. Licenca e lejon provën brenda
  firmës [nga kërkimi në internet]. Përdorimi i vërtetë pret sqarimin e
  licencës dhe serverin me portën 25.
- **Asnjë e dhënë e vjetër dhe asnjë njeri i vërtetë.** `stamm.db` dhe
  dosjet e vrapimeve importohen te faza 2. Testet përdorin vetëm të dhëna
  të shpikura.
- **Asgjë e vjetër s'preket.** Postgres-i ekzistues (`coldmail-postgres`,
  porta 5433) dhe zinxhiri i vjetër mbeten si janë. `.env` merr vetëm një
  rresht të ri, fjalëkalimin e bazës së re, që s'shfaqet kurrë në ekran.

## Hapat, secili me provën e vet

1. **Docker-i dhe paketat.**
   - Ndizet Docker Desktop.
   - Paketat e reja (SQLAlchemy, Alembic, GeoAlchemy2, Celery, klienti i
     Redis-it) shkruhen te `requirements-lead-engine.txt` dhe instalohen
     në `.venv`.
   - [supozim] Duhet të punojnë me Python 3.14. Nëse jo, imazhi përdor
     3.13.
   - *Prova:* importet punojnë, dhe versionet dalin në listë.
2. **Stack-u në Docker:** `deploy/docker-compose.lead-engine.yml`.
   - Është stack i veçantë, `lead-engine`, me pesë shërbime: `db`,
     `redis`, `reacher`, `api` dhe `worker` (plus hapi `migrate`, shih
     poshtë).
   - Portat hapen vetëm te `127.0.0.1`: 5435 për bazën dhe 8010 për
     API-në. Redis-i dhe Reacher-i s'hapen fare. *(Ndryshuar gjatë
     ndërtimit; plani kishte 5434, 6380, 8080 dhe 8010. Shih poshtë.)*
   - Pa fjalëkalimin te `.env`, stack-u s'niset fare.
   - *Prova:* të pesë shërbimet dalin "healthy", dhe PostGIS-i e tregon
     versionin e vet.
3. **Skema e parë, me Alembic.** Ka 13 tabela:
   - 11 tabelat e planit (pjesa 11.1);
   - `company_merge`: çdo bashkim firmash, me arsyen dhe me mundësinë për
     ta zhbërë (vendimi 2);
   - `job_item`: hapat e çdo pune në sfond, që një punë e ndërprerë të
     vazhdojë aty ku mbeti.

   Identiteti i firmës është `firma_uid`, jo numri i rreshtit. Indekset
   ndjekin pjesën 11.2: domain-i, kodi postar, emri, roli, statusi i
   email-it, plus indeksi gjeografik.
   - *Prova, me teste:*
     - skema ngrihet në një bazë bosh, hiqet, dhe ngrihet prapë;
     - dy firma s'mund ta kenë të njëjtin `firma_uid`;
     - e njëjta adresë email-i s'ruhet dy herë.
4. **Punët në sfond që vazhdojnë pas ndërprerjes.**
   - Celery + Redis.
   - Progresi rri te baza, jo te Redis-i, prandaj s'humbet kur ndalet
     diçka.
   - *Prova, me test:*
     - një punë prove ka 200 hapa;
     - punëtori ndalet me forcë në mes të punës dhe niset prapë;
     - në fund të 200 hapat janë kryer, secili saktësisht një herë.
5. **API-ja dhe Reacher-i.**
   - Faqja `/health` e tregon gjendjen e bazës, të Redis-it dhe të
     Reacher-it, si dhe versionin e skemës.
   - *Prova:* `/health` thotë "ok" për të katërt. Reacher-i i përgjigjet
     adresës `.invalid` me "invalid", pa pyetur asnjë server poste.
6. **Kopja ruajtëse dhe rikthimi.**
   - Vegla e kopjes e ruan bazën te `laeufe/lead-engine/backups/`, jashtë
     git-it.
   - Një kontroll e rikthen kopjen në një bazë të re.
   - *Prova:*
     - baza e provës mbushet me të dhëna të shpikura;
     - krijohet kopja dhe rikthehet;
     - numri i rreshtave në çdo tabelë del i njëjtë.
7. **Mbyllja.**
   - Gjithë suita e testeve.
   - Përditësohet `project-context.md`.
   - Një raport i shkurtër me provat e çdo hapi.

## Kur quhet "gati"

Kriteret vijnë nga plani (pjesa 14, faza 1):

- të gjitha shërbimet niset;
- migrimet e skemës punojnë;
- Reacher-i arrihet nga aplikacioni;
- punët në sfond vazhdojnë pas ndërprerjes;
- kopja ruajtëse krijohet dhe rikthehet.

Për më vonë brenda fazës 1 mbeten serveri me qira, porta 25 dhe reverse
DNS. Atje provohet edhe kontrolli i një kutie të vërtetë, me një adresë
prove tonën dhe me fjalën e Dafinës.

## Skedarët e rinj

- `deploy/docker-compose.lead-engine.yml` dhe `deploy/Dockerfile.lead-engine`
- `requirements-lead-engine.txt`
- te `lead_engine/`: `settings.py`, `db.py`, `models.py`, `migrations/`,
  `jobs.py`, `worker.py`, `api.py` dhe `reacher.py`
- `werkzeuge/lead-engine-backup.py`, me kontrollin e rikthimit (ishte
  menduar si `.sh`; shih poshtë)
- `tests/test_lead_engine_schema.py`, `tests/test_lead_engine_jobs.py`,
  `tests/test_lead_engine_api.py` dhe `tests/test_lead_engine_backup.py`.
  Kur Docker-i s'është i ndezur, kapërcehen, njësoj si testet e tjera të
  Postgres-it.

## Kosto, koha, rreziqet

- **Kosto:** 0.
- **Shkarkime:** [supozim] rreth 2 GB imazhe dhe paketa. Në disk janë rreth
  159 GB të lira.
- **Koha:** [supozim] rreth një ditë pune.
- **Rreziqet:**
  - Ndonjë paketë mund të mos punojë ende me Python 3.14. Atëherë
    përdoret 3.13.
  - Imazhi i Reacher-it mund të kërkojë cilësime të veçanta. Për këtë
    provohet vetëm me adresën `.invalid`.
  - Licenca e Reacher-it për përdorim komercial s'është sqaruar. Kjo s'e
    ndal fazën 1, po e ndal përdorimin e vërtetë.

## Çka ndryshoi gjatë ndërtimit (15.12.2026)

Asnjë nga këto s'ndryshon qëllimin e fazës. Janë zgjidhje të vogla që dolën
gjatë punës, dhe Dafina i sheh këtu:

- **Porta e bazës është 5435, jo 5434.** Porta 5434 e ka Postgres-i i një
  projekti tjetër në këtë Mac (`infra-postgres-1`). Nuk u prek.
- **Redis-i dhe Reacher-i s'hapen fare jashtë Docker-it** (plani kishte
  6380 dhe 8080). Asnjëri s'ka fjalëkalim, prandaj i arrijnë vetëm API-ja
  dhe punëtori, brenda rrjetit të stack-ut. Porta 8080 është edhe e
  Activepieces.
- **Një hap i gjashtë, `migrate`.** E sjell skemën te hapi i fundit dhe
  mbyllet. API-ja dhe punëtori nisen vetëm pasi ai të ketë mbaruar mirë, që
  të mos shohin kurrë një bazë gjysmë të ndërtuar.
- **Skripta `werkzeuge/lead-engine-stack.sh`.** Stack-u niset dhe ndalet
  vetëm me të. Ajo e refuzon `down -v`, që do ta fshinte bazën.
- **Kopja ruajtëse është në Python** (`werkzeuge/lead-engine-backup.py`,
  `lead_engine/backup.py`), jo skriptë `.sh`: numrat e rreshtave numërohen
  në të njëjtin çast që e sheh kopja, edhe kur punët janë duke shkruar.
- **`/health` e shikon edhe punëtorin.** Punëtori lë një shenjë jete çdo 10
  sekonda; pa shenjë për 45 sekonda, `/health` thotë "failed".
- **Dy gabime të ndrequra gjatë ndërtimit:**
  - Tri shërbime e ndërtonin të njëjtin imazh njëkohësisht dhe përplaseshin
    te emri. Tash e ndërton vetëm `migrate`.
  - Çdo `up` e rindërtonte imazhin e bazës me numër të ri, dhe Docker-i e
    rinisëte bazën pa nevojë. Shkak ishin shënimet që Docker-i ua shton
    imazheve (provenance). Skripta i ndal ato, dhe tash një `up` pa
    ndryshime s'rinis asgjë (provuar).
- **Në disk janë rreth 3 GB imazhe** (plani thoshte rreth 2 GB): Reacher-i
  1,43 GB, baza 1,01 GB, aplikacioni 0,4 GB, Redis-i 0,06 GB.
- **Kur ndizet Docker Desktop, nisen edhe kontejnerët e projekteve të
  tjera** dhe stack-u i vjetër, sepse kanë "restart". S'janë tanët dhe
  s'u ndalën.

## Provat (15.12.2026)

| Hapi | Prova | Rezultati |
|---|---|---|
| 1. Docker-i dhe paketat | importet dhe `pip check` | Python 3.14; asnjë paketë e prishur; versionet e sistemit të vjetër të paprekura |
| 2. Stack-u | `werkzeuge/lead-engine-stack.sh up` | të gjashtë shërbimet nisen; pesë dalin "healthy", `migrate` mbyllet me 0 |
| 3. Skema | `tests/test_lead_engine_schema.py` (53 teste) | ngrihet, hiqet, ngrihet prapë; tabelat dhe hapat përputhen, edhe rregullat (CHECK) dhe vlerat fillestare; çdo rregull refuzon me emrin e vet |
| 4. Punët në sfond | `tests/test_lead_engine_jobs.py`, `tests/test_lead_engine_worker.py` (36 teste) dhe `werkzeuge/lead-engine-kill-test.py` | punëtori i vërtetë u vra me 41 nga 200 hapa; në fund 200 të kryer, 200 efekte, të gjitha të ndryshme, 0 të dështuar |
| 5. API-ja dhe Reacher-i | `tests/test_lead_engine_api.py`, `tests/test_lead_engine_reacher.py` (43 teste); `/health`; `python -m lead_engine.reacher selftest` brenda stack-ut | `/health` "ok" për bazën, skemën, Redis-in, Reacher-in dhe punëtorin; `test@example.invalid` → "invalid", pa asnjë server poste; pyetja e 61-të në minutë refuzohet |
| 6. Kopja ruajtëse | `tests/test_lead_engine_backup.py` (13 teste) dhe kopja e bazës së vërtetë | rikthimi jep të njëjtat rreshta, edhe kur dikush shkruan gjatë kopjes; kopja e dëmtuar dhe rreshtat që mungojnë kapen |
| 7. Mbyllja | suita e plotë | 2.192 kaluan, 434 u kapërcyen, 0 dështuan (185 teste të reja) |

Në pesë raste u provua edhe ana tjetër: kodi u prish me qëllim, dhe testi
e kapi çdo herë. Rastet ishin këto:

- te hapi i skemës mungon një rregull;
- te hapi i skemës mungon një vlerë fillestare;
- dy punëtorë mund ta marrin të njëjtin hap;
- hapi që e vret punëtorin s'hiqet kurrë nga radha;
- kopja s'e lexon çastin kur u numëruan rreshtat.

Pastaj kodi u kthye si ishte.

Mbeten brenda fazës 1, për më vonë:

- serveri me qira (porta 25, reverse DNS), me çmimin para. Krahasimi është
  te `docs/lead-engine-server-krahasim-2026-12-16.md`;
- vendi ku shkojnë kopjet ruajtëse jashtë këtij disku.

Licenca e Reacher-it u sqarua më 16.12.2026: kodi është nën licencën MIT,
edhe versioni ynë v0.11.11, pra s'kushton asgjë.
