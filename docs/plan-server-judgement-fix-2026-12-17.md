# Plani: ndreqja e gjykimeve te serveri (17.12.2026)

## Pse

Te faqja e Oliverit kolona "gati" ka ende gabimin e `it_profil`: 195 firma
janë "gati" pa pasur "po" nga lista IT, dhe mungojnë 184 firma që e kanë
"po"-në nga lista IT (matja e 16.12). Te Mac-u gabimi u ndreq më 16.12 dhe
baza u rindërtua më 17.12. Serveri s'ndreqet vetë, sepse vegla
`werkzeuge/ne-server.py` vetëm shton firma që serveri s'i ka. Ato që janë
atje s'i ndryshon (rregulli i 06.11: "te dhenat ne server nuk duhet
prekur").

## Vendimet e Dafinës

- 17.12.2026: rruga B, pra një ndreqje e vetme te serveri.
- 17.12.2026: te personat që serveri i ka pa email, mbushen vetëm fushat
  bosh. Asgjë me vlerë s'mbishkruhet.
- 17.12.2026: shtohen edhe burimet që u mungojnë firmave që serveri i ka.
  (Ndryshim i planit: në fillim burimet s'ishin brenda. Prova e parë doli
  me paralajmërim për 605 burime që mungonin, dhe Dafina zgjodhi t'i
  shtojë.)
- 17.12.2026, pas hapit 4 ("po vazhdo"): burimi që serveri e ka s'shtohet
  prapë si kopje e dytë, edhe kur te Mac-u ka datë më të re. Për provë
  merret një kopje e serverit të vërtetë te Mac-u.
- 17.12.2026 ("Shtoji edhe 443"): shtohen edhe 443 burimet nga një
  vrapim tjetër i të njëjtit shërbim, që serveri s'i ka. (Ndryshim i
  vendimit "vetëm 609": te raporti i hapit 4 këto ishin futur gabimisht
  te "datë më të re".)
- 17.12.2026 ("Po, edhe automatizimin"): ndreqja merr nga Mac-u edhe
  gjykimin e automatizimit. Te serveri ai ishte më i vjetër për 2.254
  firma, dhe 11 firma "gati" do të tregonin "uncertain" pranë "gati".

## Çka ndryshon te serveri

Ndryshimet bëhen vetëm kur vegla niset me `--fix-judgements`. Pa këtë
shenjë, vegla punon si më parë, dhe rregulli i 06.11 vlen për çdo dërgim
tjetër.

1. **Firmat që serveri i ka.** Vetëm kolonat e gjykimit marrin vlerën e
   Mac-ut. Janë tetë:
   - gjykimi IT: `it_profil`, `it_profil_grund`;
   - "gati": `campaign_eligible`, `ineligibility_reason`;
   - gjykimi i automatizimit: `offers_automation_services`,
     `automation_check_reason`, `automation_checked_at`,
     `last_enriched_at`.

   Kolonat tjera mbeten si janë: emri, adresa, drejtuesi
   (`ceo_owner`), fjalët kyçe, sektori dhe plotësia.
2. **Personat që serveri i ka.** "I njëjti person" do të thotë e njëjta
   firmë dhe i njëjti emër, pa dallim shkronjash të mëdha e të vogla. Te
   këta persona, `email`, `email_art`, `status`, `telefon` dhe `linkedin`
   mbushen vetëm aty ku te serveri janë bosh.
3. **Personat që mungojnë.** Personi i një firme që serveri e ka, por që
   serveri s'e ka fare, shtohet.
4. **Burimet që mungojnë.** Burimi i një firme që serveri e ka shtohet
   vetëm kur serveri s'ka asnjë burim për të nga i njëjti shërbim dhe i
   njëjti vrapim. Vrapimi është kolona `herkunft`, p.sh.
   `sammlung:zona33-bielefeld-2026-08-25`. Burimi që serveri e ka mbetet
   siç është, edhe kur te Mac-u ka datë më të re ose fusha të
   rifreskuara. S'del asnjë kopje e dytë.
5. **Firmat e reja.** Si në çdo dërgim, shtohen firmat e reja me personat
   dhe burimet e tyre. Tabelat tjera marrin vetëm rreshtat që u mungojnë.
6. **Asgjë s'fshihet.** Tabelat e ekipit (përdoruesit, klientët, draftet,
   CRM-i) s'preken.
7. **Para ndreqjes: versioni 19 i skemës.** Vegla s'dërgon asgjë kur
   versionet e skemës ndryshojnë. Serveri është te 18, prandaj aty
   zbatohet më parë `deploy/postgres/19-berichte-rolle.sql`. Ai shton
   rolin e përdoruesit (llogaritë që janë marrin "team", pra çdo gjë si
   më parë) dhe pamjen `datawarehouse_kampagne`. Ky është hapi 1 i
   `deploy/DEPLOY.md` për versionin 19. Hapi 2 i tij, kodi i faqes së
   Oliverit, s'është pjesë e kësaj pune.

## Hapat dhe provat

| # | Hapi | Prova |
|---|------|-------|
| 1 | Testet e reja, të shkruara para kodit, te një bazë prove e veçantë (kontejner i përkohshëm, jo baza e vërtetë). | Testet dalin së pari të kuqe, për arsyen e duhur. |
| 2 | Kodi te `pipeline/server_sync.py` dhe `werkzeuge/ne-server.py`. | Testet e reja dalin të gjelbra. Edhe suita e plotë kalon. |
| 3 | Prova nga fillimi në fund te Mac-u. "Serveri" është kopja e bazës së 17.12 para rindërtimit, me gjykimet e vjetra. "Mac-u" është kopja e bazës së rindërtuar. Vegla e vërtetë punon kundër tyre, pa SSH. | Numrat e "vetëm shiko" përputhen me ato që ndryshojnë. Pas ndreqjes, "vetëm shiko" thotë 0. Asgjë s'fshihet. Kolonat tjera dhe tabelat e ekipit mbeten të paprekura. |
| 4 | Vetëm me fjalën e Dafinës: "vetëm shiko" te serveri i vërtetë, që vetëm lexon. | Numrat e vërtetë, para se të shkruhet ndonjë gjë. |
| 5 | Rregulli i burimeve sipas vrapimit (testet para kodit). Provë e plotë mbi një kopje të serverit të vërtetë: versioni 19, "vetëm shiko", ndreqja, vrapimi i dytë dhe kontrolli rresht për rresht. | Kopja e hapur del e njëjtë me serverin. Pas ndreqjes s'mbetet asgjë dhe s'ka kopje të dyta. |
| 6 | Vetëm me fjalën e Dafinës: versioni 19 te serveri i vërtetë (vetëm skema), pastaj "vetëm shiko" me veglën. | Numrat e veglës përputhen me ata të provës. |
| 7 | Vetëm me fjalën e Dafinës: shkrimi i vërtetë. Së pari merret një kopje e serverit te Mac-u dhe kontrollohet. Pastaj ndreqja bëhet në një transaksion të vetëm. Në fund vjen kontrolli. | Pas ndreqjes, "vetëm shiko" thotë 0. |

## Ku jemi (17.12.2026, pasdite)

**Hapat 1–3 janë kryer dhe provuar te Mac-u.** Serveri i vërtetë s'u
prek, dhe as baza e vërtetë e Mac-ut.

- **Hapi 1, testet.** 33 teste të reja:
  - 14 për numërimin, te `tests/test_server_fix_preview.py`;
  - 19 te `tests/postgres/test_server_fix_judgements.py`.

  Dolën së pari të kuqe, për arsyen e duhur: funksionet s'ekzistonin.
- **Hapi 2, kodi.** Ndryshuan [pipeline/server_sync.py](../pipeline/server_sync.py)
  dhe [werkzeuge/ne-server.py](../werkzeuge/ne-server.py).
  - Testet e reja kalojnë, bashkë me 15 testet e vjetra të sinkronizimit.
  - Kaluan edhe 241 testet e Postgres-it, te një bazë prove e veçantë.
  - Suita e plotë, me portën e mbyllur: 2.446 kaluan, 453 u kapërcyen
    (mes tyre 19 testet e reja të Postgres-it, që kaluan veç e veç), 0
    dështuan.
  - Baza e vërtetë e Mac-ut mbeti si pas rindërtimit: 46.018 firma, 1.294
    gati, ndërtimi i 17.12 11:55.
- **Hapi 3, prova nga fillimi në fund.** "Serveri" ishte kopja e 17.12
  para rindërtimit, "Mac-u" kopja e bazës së rindërtuar. Hyrja me SSH ishte
  e bllokuar.
  - "Vetëm shiko" e la "serverin" bajt për bajt njësoj. Numëroi këto:
    - 20.368 firma marrin gjykim tjetër. Te 370 ndryshon "gati": 1.356 →
      1.294 (hyjnë 154, dalin 216).
    - 650 persona marrin fusha të mbushura (648 me email).
    - Shtohen 13 persona dhe 605 burime.
    - 714 firma janë të reja.
  - Shkrimi ndryshoi vetëm 4 tabela (firmat, personat, burimet, numrat e
    firmave). 15 nga 19 mbetën njësoj.
  - Kontrolli i veglës pas shkrimit: asgjë s'mbeti për t'u ndryshuar, dhe
    çdo tabelë ka po aq rreshta sa Mac-u.
  - Kontrolli i pavarur, rresht për rresht kundër kopjes së mëngjesit:
    - asnjë firmë e vjetër s'mungon;
    - te firmat e vjetra s'ndryshoi asnjë kolonë tjetër përveç të katërave;
    - asnjë person i vjetër s'mungon, dhe asnjë fushë me vlerë s'ndryshoi;
    - të 59.047 burimet dhe 45.304 numrat e vjetër janë aty, bajt për
      bajt;
    - katër kolonat përputhen me Mac-un te të 46.018 firmat.
  - Te pamja e faqes së Oliverit: 1.294 "gati", dhe asnjëra pa email.
    Njësoj si te Mac-u.
  - Vrapimi i dytë s'ndryshoi asgjë.

**Hapi 4, "vetëm shiko" te serveri i vërtetë** (17.12, 14:56–15:03, me
fjalën e Dafinës: "po"). Serveri s'u ndryshua.

- Çelësi u ngarkua te agjenti SSH
  (`ssh-add --apple-use-keychain ~/Desktop/ViralLab/server/id_ed25519`).
  Vegla përdor `ssh -o BatchMode=yes` pa `-i`.
- Vegla u ndal vetë që në hapin e parë: **skema te Mac-u është 19, te
  serveri 18** (dalje 2, "NDALIM").
  - Versioni 19 (10.11.2026) shton rolin e përdoruesit dhe pamjen
    `datawarehouse_kampagne` për faqen e Oliverit. Te serveri s'ekziston
    asnjëra.
  - Firmat e serverit vijnë të gjitha nga ndërtimi i 05.11.2026. Çdo
    rindërtim i vulos të gjitha firmat me orën e vet, pra pas 05.11 s'ka
    shkuar atje asnjë firmë e re.
  - Me versione të ndryshme, çdo dërgim ndalet në hapin e parë.
    `zonen-komplett.sh` atëherë shkruan "KUJDES" dhe vazhdon.
- Numrat e vërtetë u lexuan me të njëjtat tri lexime si te vegla, pa
  kontrollin e versionit. Versioni 19 s'i prek tri tabelat që lexohen.
  - Te serveri: brenda transaksionit "vetëm lexim".
  - Te Mac-u: vetëm lexim, pa kopje të përkohshme.
- Kontrolli që serveri s'u ndryshua bëhet me një "fotografi" të katër
  tabelave: firmat, personat, burimet dhe numrat e firmave. Për secilën
  merret numri i rreshtave dhe një kod kontrolli i llogaritur nga çdo
  rresht. "Fotografia" doli e njëjtë para dhe pas.

| | Serveri | Mac-u |
|---|---|---|
| Firma | 44.825 | 46.018 |
| Persona | 3.808 | 4.758 |
| Burime | 58.118 | 60.722 |
| "Gati" | 1.336 | 1.294 |

- **Gjykimi:** 19.890 firma marrin gjykim tjetër. Sipas kolonave:
  - `it_profil` 17.440;
  - `it_profil_grund` 19.802;
  - `campaign_eligible` 350;
  - `ineligibility_reason` 12.283.
- **"Gati":** 1.336 → 1.294. Dalin 196 (te matja e 16.12 ishin 195) dhe
  hyjnë 154. Asnjë nga 1.193 firmat e reja s'është "gati".
- **Fushat bosh:** 199 persona marrin fusha të mbushura, 197 prej tyre
  email. Asnjë status s'mbishkruhet.
- **Personat që shtohen:** 829, te 658 firma.
  - 828 janë te firma që te serveri s'kanë asnjë person.
  - 1 ka të njëjtin mbiemër me një person që serveri e ka.
  - 417 nga të 829 kanë email.
- **Burimet: rregulli s'vlen për serverin e vërtetë.** Vegla do të shtonte
  31.729 burime, por vërtet mungojnë vetëm **609**: 605 Overture, 3 Maps
  dhe 1 lauf. Te këto, firma s'ka asnjë burim nga ai shërbim te serveri.
  - 31.120 të tjerat janë burime që serveri i ka. Te Mac-u kanë datë
    mbledhjeje më të re (p.sh. Maps 27.11) dhe ndonjëherë fusha të
    rifreskuara.
  - Rregulli "i njëjti rresht krejt" do t'i fuste si kopje të dyta pranë
    të vjetrave.
  - Te hapi 3 kjo s'u pa. "Serveri" i provës ishte kopja e mëngjesit, me
    të njëjtat data si Mac-u.

Shënim: më vonë doli se nga këto 31.120 vetëm 30.677 janë burime që
serveri i ka. 443 janë nga një vrapim tjetër i të njëjtit shërbim (p.sh.
UB 21.10 pas Prozess 15.10), pra mungojnë vërtet.

**Hapi 5, provë e plotë mbi kopjen e serverit të vërtetë** (17.12,
15:20–16:30, fjala e Dafinës: "po vazhdo"). Serveri i vërtetë s'u
ndryshua: "fotografia" e tij doli e njëjtë edhe pas marrjes së kopjes.

- **Rregulli i burimeve** u ndryshua me teste të shkruara para kodit.
  Burimi shtohet vetëm kur serveri s'e ka atë vrapim nga ai shërbim
  (`SOURCE_KEY = ("provider", "herkunft")` te `pipeline/server_sync.py`).
- **Gjykimi i automatizimit** u shtua te kolonat e gjykimit, po ashtu me
  teste para kodit.
- **Kopja e serverit** u mor me pjesën e veglës që e merr para shkrimit:
  `laeufe/backups-server/coldmail-server-20261217-153237.dump`, 15,1 MB,
  19 nga 19 tabela. E hapur te një kontejner i përkohshëm, ajo jep të
  njëjtën "fotografi" si serveri i vërtetë.
- **Versioni 19 mbi kopjen** ndryshoi vetëm dy gjëra:
  - tabelën e përdoruesve, ku u shtua roli dhe të dy llogaritë morën
    "team";
  - tabelën e versioneve, ku u shtua 19.

  U shtua edhe pamja e Oliverit (1.336 rreshta). 17 tabelat tjera mbetën
  bajt për bajt njësoj.
- **Vegla e vërtetë kundër kopjes**, pa SSH:
  - "Vetëm shiko" s'ndryshoi asgjë. Numëroi këto:
    - 20.010 firma me gjykim tjetër, nga të cilat automatizimi te 2.254;
    - "gati" 1.336 → 1.294;
    - 199 persona me fusha të mbushura (197 email);
    - 829 persona dhe 1.052 burime të shtuara (609 + 443);
    - 1.193 firma të reja.
  - Shkrimi doli me kodin 0. Kontrolli i veglës thotë 0 për gjithçka, dhe
    numrat janë të barabartë me Mac-un: 46.018 firma, 4.758 persona, 60.722
    burime.
    - Ndryshuan 5 tabela: firmat, personat, burimet, numrat e firmave dhe
      lista e bllokimeve (12 → 14, me dërgimin e zakonshëm).
    - 14 tabela mbetën njësoj.
  - Vrapimi i dytë s'ndryshoi asgjë.
- **Kontrolli i pavarur, rresht për rresht:**
  - asnjë firmë, person, burim apo numër firme i vjetër s'mungon;
  - te firmat s'ndryshoi asnjë kolonë përveç 8 kolonave të gjykimit, dhe
    ato përputhen me Mac-un te të 46.018 firmat;
  - te personat u mbushën vetëm fushat bosh;
  - për çdo firmë, shërbim dhe vrapim, "serveri" ka po aq burime sa Mac-u:
    0 kopje të dyta, 0 që mungojnë;
  - pamja e Oliverit ka 1.294 "gati", asnjëra pa email.
- **Testet:** kaluan 18 pa bazë dhe 244 të Postgres-it, te baza e provës.
  Suita e plotë, me portën e mbyllur: 2.450 kaluan, 456 u kapërcyen (mes
  tyre 22 testet e Postgres-it të ndreqjes, që kaluan veç e veç), 0
  dështuan.
- Gjatë kontrollit, një kontejner prove ngeci te `docker exec`, kur kopjes
  i kalohej përmes një tubi. E hoqa dhe e ngrita prapë, dhe kopja iu dha
  si skedar. Kontejnerët tjerë s'u prekën.

**Shkrimi te serveri i vërtetë s'bëhet ende.** Me fjalën e Dafinës, veç e
veç:
1. versioni 19 te serveri (vetëm skema), pastaj "vetëm shiko" me veglën;
2. shkrimi.

## Rreziqet dhe pyetjet e hapura

- **Prova mbi kopjet e Mac-ut s'e zëvendëson kopjen e serverit.** Te
  hapi 4 doli se të dhënat e serverit janë të 05.11. Rregulli i burimeve,
  i provuar mbi kopjen e mëngjesit, do të fuste atje 30.677 kopje të
  dyta. Prandaj hapi 5 u bë mbi një kopje të serverit të vërtetë.
- **Kolonat e automatizimit.** Te prova e mëngjesit dukeshin vetëm 4
  firma me gjykim tjetër automatizimi; te serveri i vërtetë ishin 2.254.
  Dafina vendosi që edhe ato të merren nga Mac-u.
- **Të dhënat tjera mbeten më të vjetra te serveri.** Matur mbi kopjen e
  serverit pas ndreqjes:
  - drejtuesi (`ceo_owner`) te 664 firma;
  - plotësia te 856;
  - fjalët kyçe dhe sektori te rreth 480;
  - adresa, telefoni dhe emri te disa dhjetëra.

  Këto s'janë gjykime dhe mbeten jashtë ndreqjes. Datat e ndërtimit
  (`created_at`, `updated_at`, `synced_at`) ndryshojnë në çdo ndërtim
  dhe s'kanë rëndësi.
- **Statusi i plotë mbetet.** Nëse te serveri një person ka email bosh,
  por status jo bosh, statusi s'mbishkruhet. "Vetëm shiko" i numëron këto
  raste para shkrimit.
- **Më vonë s'ndreqet më vetvetiu.** Pas kësaj ndreqjeje, dërgimet e
  zakonshme mbeten "vetëm të reja". Gjykimet që ndryshojnë më vonë te
  Mac-u s'shkojnë vetë te serveri.
