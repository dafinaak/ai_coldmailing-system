# Projekt-Regeln: AI Coldmailing System

> These rules apply on top of the globally installed Agentic Workflow
> core (four phases, the human decides, outward-impact brake). They
> override it only where they explicitly say so.

## Gjuha e punës: shqip (nga 11.08.2026)

Të gjitha shpjegimet, pyetjet dhe përgjigjet ndaj njeriut bëhen në shqip,
me fjalë të thjeshta të përditshme. Ky rregull tash vlen kudo, jo vetëm
këtu — është shënuar edhe te rregullat e përgjithshme. Përjashtim mbetet
Jira: aty shkruhet anglisht, që ta kuptojë tërë ekipi.

Kjo vlen për bisedën dhe për dokumentet e reja. Për gjuhën e vetë kodit
(emrat e funksioneve, komentet, tekstet në ekran) vlen ende vendimi i
mëparshëm: kodi i ri shkruhet në anglisht, kodi i vjetër gjerman
ndërrohet vetëm brenda fazave të rifreskimit — jo me një përkthim të
madh njëherësh.

## Asnjë fushatë nuk niset pa fjalën e Dafinës (nga 17.08.2026)

Asnjë fushatë nuk aktivizohet dhe asnjë email nuk niset pa e thënë
Dafina shprehimisht, çdo herë veç e veç. Kjo vlen për këdo dhe për çdo
mjet: mjetin tonë, Instantly-n drejtpërdrejt, skriptet, gjithçka.

Miratimi i teksteve te tabela nuk është leje për nisje. Dorëzimi i një
fushate te Instantly nuk është nisje — fushata mbetet e fjetur derisa
Dafina të thotë "nise".

Pse u shkrua: më 17.08.2026 doli se fushata "IT-Dienstleister –
Anschreiben" ishte **aktive** dhe kishte dërguar 25 email te firma të
vërteta që nga 14 gushti, pa e ditur askush se ishte nisur. 203 nga
kontaktet e saj ishin të njëjtat me fushatën tonë kryesore — pra ata
njerëz do të kishin marrë të njëjtën ofertë dy herë. U ndal me urdhër
të Dafinës.

Nëse gjendet një fushatë aktive që nuk e ka miratuar ajo: **thuaje
menjëherë** dhe pyet a duhet ndaluar. Mos e nis kurrë vetë; ndalja
bëhet vetëm me fjalën e saj, sepse mund ta ketë nisur dikush tjetër me
qëllim.

## Lead Engine-i punon në Windows, Mac-u pret (nga 23.12.2026)

Puna e vërtetë e Lead Engine-it kaloi në Windows më 23.12.2026. Pas
paketimit të asaj dite, **Mac-u s'bën më vrapime me pagesë, vrapime
zonash apo hapa të Lead Engine-it**, derisa Dafina ta thotë vetë.

Paketa e të dhënave për Windows-in dërgohet **vetëm përmes një share-i
privat të OneDrive/SharePoint ose me USB**, kurrë me email apo WhatsApp.
**Çelësat s'hyjnë në paketë.** Te skedari i `.env`-it çdo sekret
zëvendësohet me "<removed: stays on the Mac>".

Pse (urdhri i Dafinës, 23.12.2026): kopja e bazës që shkon në Windows
duhet të mbetet gjendja e fundit. Po të shkruante edhe Mac-u, dy bazat do
të ndaheshin pa u vënë re. Edhe regjistri i Dropcontact-it i sheh vetëm
vrapimet e makinës së vet, prandaj e njëjta pagesë mund të bëhej dy herë.

## Kush nuk hyn në listë: firmat me softuer të vetin (nga 31.08.2026)

Ne i shkruajmë vetëm firmave që **mirëmbajnë IT-në e firmave tjera si
shërbim** — rrjeta, server, kompjuterë, përkrahje, managed services.

Jashtë mbeten, edhe nëse në faqe shkruajnë se bëjnë përkrahje IT:

- firmat që zhvillojnë ose shesin **softuer të vetin** (zhvillues,
  prodhues, shitës softueri, edhe kur ofrojnë mirëmbajtje për produktin
  e vet)
- firmat me produkt për **një degë të ngushtë** (p.sh. softuer për
  kancelari tatimore, softuer për kisha, CAD)
- **partnerët e produkteve të huaja** (Salesforce, SAP, DATEV e të
  ngjashme) — aty puna është rreth produktit, jo mirëmbajtje e vazhdueshme
- firmat ku **thelbi i ofertës është siguria** (pentest, ISO 27001,
  NIS-2, ISB/CISO i jashtëm), edhe kur përmendin "Managed IT" anash

Mbetet brenda: mirëmbajtja e Microsoft 365 dhe e vendeve të punës në
cloud — ajo është punë IT normale, jo produkt i huaj.

Rregulli vlen për **të gjitha zonat** — për ato që do t'i bëjmë dhe
njësoj për ato që i kemi bërë më herët. Kur rregulli ndryshon, listat e
gatshme rishikohen sipas tij; nuk mbetet asgjë e vjetër e pandryshuar
vetëm se ka dalë para se ta shkruanim rregullin.

Pse u shkrua: më 31.08.2026 Dafina gjeti gjashtë firma të tilla në
tabelat e zonave 33 dhe 34 (Mibema, GRAPHISOFT Kassel, elastify,
netgo tax, BLUVIT, kisocon). Katër prej tyre kishin hyrë nga hapi
"shansi i dytë" te `pipeline/branchen_filter.py`, që i kthen brenda
zhvilluesit e softuerit nëse ofrojnë edhe përkrahje — pikërisht ata që
nuk i duam. Të gjashtat janë në `sperrliste-global.yaml`.

**Plotësim (23.09.2026): gjykimi i profilit rri edhe te baza dhe vendos.**
`master.db` ka kolonën `it_profil` (yes/no/not_checked) me arsyen, dhe
kampanjefähig është vetëm kush ka "yes" — njësoj si te kontrolli i
automatizimit, kush nuk është gjykuar qartë nuk hyn. Gjykimi i fundit
fiton, që një rigjykim sipas rregullit të ri ta zëvendësojë të vjetrin.
Pse: deri më 23.09 gjykimi rrinte vetëm te dosjet e vrapimeve dhe te
listat e zonave; baza i mbante 110 firma si gati për fushatë, edhe pse
rregulli ynë i refuzonte, dhe 56 të tjera pa gjykim fare.

**Saktësim (Dafina, 16.12.2026): te `it_profil` hyn vetëm gjykimi IT.**
Kolona e merr gjykimin vetëm nga dosjet e IT-së. Dosjet e Prozess-it dhe
të UB-së (`zona8-prozess-...`, `zona8-ub-...`) kanë gjykimin e profilit
të vet dhe s'e prekin. "I fundit" do të thotë më i riu sipas kohës së
skedarit, jo dosja që lexohet e fundit sipas alfabetit. "Kampagnenfähig"
i bazës është ai i fushatës IT. Eksporti i zonës për Prozess/UB e gjykon
me profilin e vet. Ku zbatohet: `_it_urteil_uebernehmen()` te
`pipeline/master_db.py`, `profile_of_folder()` te
`pipeline/lauf_ordner.py` dhe `werkzeuge/zona32-export.py`. E ruajnë
`tests/test_master_db_it_profile.py`, `tests/test_folder_profile.py` dhe
`tests/test_export_profiles_overture.py`. Pse: më 16.12.2026 doli se
kolona thoshte "po" për 5.570 firma, kurse gjykim IT "po" kishin vetëm
3.367. Te faqja e Oliverit, 195 nga 1.336 firmat "gati" s'kishin IT "po",
kurse 184 me IT "po" mungonin.

**Saktësim (Dafina, 03.09.2026): faqja vendos, jo kategoria e hartës.**
Kategoria e Google Maps "Softwareentwickler/-hersteller" nuk e nxjerr
një firmë jashtë vetvetiu — Google u jep firmave 4–5 kategori dhe firma
IT klasike shpesh e kanë edhe atë. Vendos teksti i faqes, i gjykuar me
rregullin e mësipërm (softuer i vet = jashtë, edhe me përkrahje).
Kategoria mbetet vetëm si shenjë për gjykuesin. Kjo nuk është "shansi i
dytë" i vjetër — ai përdorte një prompt të butë; ky përdor rregullin e
rreptë. Pse: më 03.09.2026, te rigjykimi i zonave 32–34, kategoria e
hartës vetëm hidhte poshtë 61 firma; faqja e konfirmoi për 49 dhe i
ktheu brenda 12 firma IT të vërteta (Computer live, Deltatec, ELAAX,
IT-HAUS, Klanke, Wulf Systems ...).

## Kush merret nga Impressum-i: drejtuesit në krye (nga 26.11.2026)

Nga Impressum-i merren vetëm personat **në krye të firmës**: Inhaber,
Mitinhaber, Geschäftsführer, geschäftsführende Gesellschafter, "vertreten
durch", CEO, Managing Director, Vorstand, Geschäftsleitung, Gründer, si
dhe Gesellschafter të një GbR ose Partner të një Partnerschaftsgesellschaft.

Te **firma me një person** (pa formë juridike si GmbH, UG, AG, KG, GbR;
edhe "e.K."), personi që del si pronar i faqes, me adresën e firmës, merret
si Inhaber — edhe pa këtë fjalë, edhe kur faqja e quan vetëm "verantwortlich".

Nuk merren, kur përmenden vetëm ashtu: Prokuristët, Aufsichtsrat-i,
"Verantwortlich für den Inhalt" te firmat me formë juridike, përgjegjësi i
mbrojtjes së të dhënave, dizajneri i faqes, fotografët, personat e
kontaktit, support-i dhe shitja. Emrat e parë të shkurtuar ("G. Hellberg")
mbeten jashtë si më parë: me ta Dropcontact-i s'gjen gjë.

Ku zbatohet: `SYSTEM_AUFTRAG` te `pipeline/sources/impressum.py`; e ruan
`tests/test_impressum_prompt.py`. Dropcontact-it i shkon vetëm personi i
parë sipas rolit (`pipeline/decision_maker.py`: Inhaber, CEO,
Geschäftsführer ...), prandaj më shumë drejtues për firmë nuk do të thotë
më shumë kredite.

Pse u shkrua: Dafina, 26.11.2026 — *"duhet edhe ceo e ksi pozita dmth
menaxheriale qe jane ne krye"*. Me kalimin te Claude Haiku 5.5 doli se
udhëzimi i vjetër ("vetëm" Inhaber/Geschäftsführer) e bënte Haiku-n të mos
gjente askënd te 13 nga 96 firma me një person, ku gpt-4.1-mini e
hamendësonte pronarin drejt. Me udhëzimin e ri mbetën 3 (matja e dytë e
26.11); dy prej tyre i shkaktonte përjashtimi i "verantwortlich", që u
ndreq menjëherë.

**Plotësim (Dafina, 15.12.2026): vlen edhe për Lead Engine.** Plani i
përditësuar (`docs/lead-engine-platform-plan-2026-12-15.md`, pjesët 4.4
dhe 4.6) e ka Prokuristin te rolet. Dafina vendosi që ky rregull mbetet:
Prokuristët nuk merren as te Lead Engine. Faqet e Impressum-it ruhen
atje, prandaj po u deshën ndonjëherë, nxirren pa i lexuar faqet prapë.

## Një person në dy profile: e mban lista Prozess (nga 01.12.2026)

Kur i njëjti person është edhe te listat Prozess (konsulentët e procesit
dhe të organizimit) edhe te listat Beratung (konsulentët e firmave), **e
mban lista Prozess**. Te lista Beratung ai kalon nga "Versandfertig" te
fleta "Prozess - hequr" e të njëjtit skedar: lëvizet, nuk fshihet. "I
njëjti person" do të thotë i njëjti email, ose i njëjti njeri te e njëjta
firmë.

Ku zbatohet: `werkzeuge/profile-overlap-out.py --hiq`. E thërret çdo
`after-collection.sh lists`, për çdo grup, sepse rindërtimi i listave
Beratung i sjell këta njerëz prapë nga listat e zonave. E ruan
`tests/test_profile_overlap_out.py`. Para çdo dërgimi,
`werkzeuge/dublikata-mes-profileve.py` duhet të thotë "Pa perplasje".

Pse u shkrua: më 27.11.2026, kur dolën listat e para Beratung, 67 persona
ishin edhe te listat Prozess të tetorit, me të njëjtin email. Po të
dërgoheshin bashkë, të dyja fushatat do t'u shkruanin dy herë, si gabimi
i 17.08.2026, tash mes profileve. Dafina zgjodhi Prozess-in: lista më e
vjetër mbetet si është, kurse lista Beratung ishte e re dhe s'e kishte
parë askush.

## Gelbe Seiten nuk përdoret më (nga 04.09.2026)

Burimet për mbledhjen e firmave janë **Google Maps dhe Overpass/OSM**.
Gelbe Seiten doli nga zinxhiri me urdhër të Dafinës: "nuk na kryen punë".

Pse: u provua mbi të tetë zonat 32–39 më 03.09.2026, me rreth $2 te
Apify. Solli ~560 firma të reja që Maps e Overpass nuk i kishin — dhe
prej tyre **zero** arritën në listat përfundimtare. Thuajse asnjë nuk
kalon profilin IT (te zona 35: 9 nga 68), dhe ato pak që kalojnë,
Dropcontact-i nuk ua gjen email-in personal. Email-at që i kthen vetë
Gelbe Seiten janë kryesisht `info@` — pra jashtë rregullit tonë.

Vegla `werkzeuge/zonen-gelbeseiten.py` mbetet e ndërtuar nëse ndonjëherë
provohet në rajone të tjera, por nuk hyn në zinxhir. Të dhënat e
mbledhura rrijnë te `gelbeseiten-arkiv/`, jashtë `laeufe/`, që as
ndërtimi i `master.db` të mos i marrë.

**Plotësim (10.09.2026):** më 04.09 Gelbe Seiten doli vetëm nga vegla e
zonave. Komanda e përgjithshme `python -m pipeline sammeln` — ajo që e
nis edhe hapi 3 i formularit — e pyeste ende dhe e paguante te Apify.
Tash as ajo nuk e pyet më, dhe formulari shkruan "Google Maps und
OpenStreetMap". E ruan testi `tests/test_collect_without_gelbe_seiten.py`.

**Plotësim (Dafina, 15.12.2026): burimet e Lead Engine-it.** Lead Engine
i mbledh firmat nga Common Crawl, OSM, Overture dhe të dhënat tona të
vjetra (`stamm.db`, MailCom, vrapimet e mëparshme). Google Places API
përdoret vetëm për boshllëqe të provuara, me numrat dhe koston para dhe
me fjalën e Dafinës. Apify nuk hyn në Lead Engine, as Gelbe Seiten-i. Nga
CompanyScout (`~/Downloads/companyscout-main.zip`) ripërdoren, aty ku
vlejnë, edhe `discovery.py`, `crawler.py` dhe `email_suggestions.py`.
Burimet e zinxhirit të vjetër ndryshojnë vetëm kur Lead Engine ta
zëvendësojë atë; deri atëherë zinxhiri i vjetër punon si sot.
Pse: plani i përditësuar i 15.12.2026
(`docs/lead-engine-platform-plan-2026-12-15.md`): një indeks për tërë
Gjermaninë nga burime falas, ku zona e re është kërkim në bazë, jo vrapim
i ri me pagesë.

## Në zonë hyn vetëm firma me kod postar nga lista (nga 10.09.2026)

Një firmë i takon një zone vetëm nëse një nga burimet e zonës (Maps, OSM,
MailCom, Overture) ia jep kodin postar, dhe ai kod është në listën e
Oliverit për atë zonë. Firma pa kod postar nuk hyn — as në listë, as në raportin e
burimeve. Kodi i Handelsregister-it (Dropcontact) nuk vlen si provë:
ai është selia zyrtare, jo zyra që kërkuam.

Ku zbatohet: mbledhja me listë kodesh (`sammeln_bis_ziel` te
`pipeline/firmen_sammeln.py`), porta e zonës te
`werkzeuge/zona32-itliste-final.py` dhe raporti
`pipeline/zone_sources.py`.

Pse u shkrua (vendim i Dafinës, 10.09.2026): OSM kërkohet në katrorin e
tërë rajonit postar (te zona 35 rreze 120 km, kurse zona ka 48), dhe
firmat e tij pa kod postar mbaheshin si "brenda zonës". Te listat e
04.09 dolën kështu 23 rreshta që nuk ishin të provuar në zonën e vet,
disa me kod postar nga Wuppertal, Mainz e Frankfurti. Tre prej tyre
Maps i njeh në një zonë tjetër, dhe tash dalin aty. Çmimi që pranohet:
humbin edhe disa firma që ndoshta janë brenda zonës, po pa kod postar
nuk e dimë.

**Plotësim (Dafina, 29.09.2026): për zonat 40–69 vlen lista e ndrequr.**
Lista që erdhi më 23.09 (`daten/plz-liste-oliver-40-69.csv`) kishte 2.096
kode, po 1.619 prej tyre nuk ekzistojnë fare, dhe mungonin 50 kode të
vërteta të po atyre qyteteve (Wuppertal-Vohwinkel, Köln-Porz,
Frankfurt-Höchst ...). Me rregullin e mësipërm firmat atje do të mbeteshin
jashtë pa u vënë re. Prandaj zonat 40–69 marrin kodet nga
`daten/plz-liste-oliver-40-69-corrected.csv` (527 kode, të njëjtat 35
qytete). Origjinali mbetet i paprekur. Ndreqja bëhet me
`werkzeuge/plz-list-correction.py`, dhe shënimi për Oliverin është te
`docs/postal-code-list-40-69-correction.md`.

**Plotësim (Vendim i Dafinës, 10.12.2026): Overture Maps.** Overture Maps
Places është burim i përhershëm dhe falas për çdo zonë, krahas Maps-it dhe
OSM-së. Edhe për të vlen rregulli i mësipërm: vendi hyn vetëm me një kod
postar nga lista e zonës. Katrori i kërkimit (rrethi i zonës, i zgjeruar 5
km) nuk vendos asgjë; vendos kodi. Jashtë mbeten edhe vendet e mbyllura
(përgjithmonë ose përkohësisht) dhe vendet nga një shtet tjetër. Facebook-u,
Instagram-i, Gelbe Seiten-i e të ngjashme nuk vlejnë si faqe e firmës. Email-at
e Overture-s nuk merren — email-in e jep vetëm Dropcontact-i (te Lead
Engine e jep motori ynë: shih "Zuverlässigkeit zuerst"). Firmat e
Overture-s ndjekin rrugën e Maps-it: pa `fusionieren`, pa bashkim me emër
apo me emër + kod postar, dhe kalojnë nëpër të njëjtat kontrolle (profili,
automatizimi, Impressum-i, Dropcontact-i).

Shteti dhe formati i kodit vijnë nga zona (`land`, `plz_format` te
`pipeline/zonen.py`; kur mungojnë: Gjermani, 5 shifra), kategoritë nga
profili (`overture_categories`, `overture_exclude` te
`pipeline/zielgruppen.py`). Ku zbatohet: `pipeline/sources/overture.py`. E
ruajnë `tests/test_overture.py`, `tests/test_overture_categories.py` dhe
`tests/test_overture_chain.py`.

Pse: Dafina, 10.12.2026, pas takimit për CompanyScout — një sistem i
vetëm, dhe nga CompanyScout merret vetëm burimi Overture (te Lead Engine
kjo u zgjerua më 15.12.2026: shih plotësimin te "Gelbe Seiten nuk
përdoret më"). Leximi i parë i zonës 30 (Hannover) dha falas 719 firma IT
dhe 422 UB, dhe pothuajse çdo vend kishte kod postar (1.023 nga 1.027).

**Plotësim (Dafina, 15.12.2026): te Lead Engine vlen edhe kodi postar i
Impressum-it.** Kodi postar nga Impressum-i i firmës (nga arkivi ose nga
faqja live) pranohet si burim i ri, i shënuar "Impressum". Lista e kodeve
të zonës mbetet porta: firma hyn vetëm me një kod nga lista. Firmat që
hyjnë në zonë **vetëm** me kodin e Impressum-it dalin veç në raportin e
burimeve, që Dafina t'i shohë para dërgimit. Kodi i Handelsregister-it nga
Dropcontact-i mbetet jashtë si më parë. Zinxhiri i vjetër s'ndryshon.
Pse: pa këtë, firmat që i gjen vetëm Common Crawl (pa vend në hartë) s'hyjnë
kurrë në asnjë zonë. Adresa e Impressum-it zakonisht është selia. Te firmat
e vogla selia është zyra, kurse te firmat me degë mund të jetë në qytet
tjetër, prandaj ato dalin veç.

## Te Jira shkruhet me llogarinë e Dafinës (nga 23.09.2026)

Çelësi i Dafinës rri në dy vende: te `~/.jira-pp-cli.env` (e lexon çdo
terminal i makinës, nga 23.09.2026) dhe te `.env` i projektit
(`JIRA_EMAIL`, `JIRA_API_TOKEN`).

**Para çdo shkrimi te Jira, kontrollo me cilën llogari je:**

```
jira-pp-cli myself          # duhet të thotë Dafina Keqmezi
```

Nëse thotë tjetër emër, seanca e ka trashëguar mjedisin e vjetër. Atëherë
merre çelësin nga `.env` i projektit:

```
( set -a; . ./.env; set +a; jira-pp-cli issue get AP-221 --agent )
```

Pse u shkrua: deri më 23.09.2026 makina kishte çelësin e Leonardit, dhe
çdo ndryshim te Jira dilte në emër të tij pa e vënë re askush — kështu
dolën ndryshimet e 10.09 dhe të 23.09. Jira nuk e lejon ndërrimin e
autorit më vonë, prandaj kontrolli bëhet para shkrimit, jo pas.

## Askush nuk paguhet dy herë te Dropcontact-i (nga 10.09.2026)

Para çdo pyetjeje te Dropcontact-i pyetet regjistri
(`pipeline/dropcontact_register.py`), në çdo rrugë: vegla e zonave,
fushata (`lauf`), motori i shpejtë dhe `grosslauf`. Regjistri nuk është
bazë e re — i lexon dosjet që vrapimet i shkruajnë gjithsesi.

Rregullat, të vendosura nga Dafina:

- **Email i gjetur më parë, jo më i vjetër se 90 ditë → ripërdoret**, pa
  pagesë, me shënimin nga cili vrapim dhe cilën ditë u kontrollua.
- **I pyetur më parë pa rezultat, brenda 90 ditëve → nuk pyetet prapë.**
- **Më i vjetër se 90 ditë → pyetet prapë**, që çdo adresë të jetë e
  kontrolluar brenda 90 ditëve para dërgimit.
- **Email-i i ripërdorur e mban datën e kontrollit të vërtetë.** Nuk
  "rinohet" nga vrapimi që e ripërdor — ndryshe afati 90-ditor do të
  zgjatej pa u vënë re.

Pse u shkrua: më 10.09.2026 doli se 19 persona ishin paguar në më shumë
se një zonë — 22 pagesa të tepërta — sepse çdo zonë shikonte vetëm
vrapimet e veta. Riluajtja e historisë tregoi se regjistri do të kishte
kursyer 31 pagesa (22 mes zonave + 9 të paguara tashmë te PLR 30-31 ose
te fushatat).

**Plotësim (Dafina, 29.09.2026): paguhet vetëm ajo që përdoret.**
Dropcontact-i nuk merr kredit për personin pa email — e kthen vetë. Merr
kredit për çdo adresë që kthen, edhe për adresën **catch-all** (domain që
i pranon të gjitha adresat, pra s'kontrollohet), të cilën ne s'e
dërgojmë. Rregullat:

- **Domain catch-all → aty s'pyetet më askush**, për po ato 90 ditë. E
  mban mend regjistri nga `paid-not-sendable.json` i vrapimeve.
- **I njëjti person te dy faqe të së njëjtës firmë pyetet një herë.** Faqja
  e dytë pyetet në raundin 2 vetëm kur e para s'dha email dhe s'është
  catch-all. Emri i njëjtë te dy firma të ndryshme nuk mjafton: aty
  pyeten të dy.
- **Çka paguhet e s'dërgohet, ruhet.** Te lista përfundimtare del në
  fletën "Bezahlt, nicht versandfähig", jo te fleta e dërgimit.

Pyetja e parë te një domain i ri catch-all kushton gjithmonë 1 kredit:
Dropcontact-i s'ka opsion për ta ndaluar. Rastin e parë e sheh vetëm pas
përgjigjes.

Pse u shkrua: te zona 40 (29.09.2026) u paguan 61 kredite për 53 email —
8 adresa catch-all dhe një person që u pyet dy herë.

## Identiteti i firmës: pa bashkim automatik (nga 08.09.2026)

Çdo firmë ka një numër që nuk ndërron kurrë — `firma_uid`. Ai rri te
`daten/stamm.db`, një bazë që nuk fshihet asnjëherë, si `historie.db`.

Rregullat, të vendosura nga Dafina:

- **një `kennung` = një `firma_uid`.** Asgjë nuk bashkohet vetvetiu.
- **Pa bashkim automatik me emër + PLZ.** As me emër, as me emër dhe
  kod postar bashkë.
- **Bashkimi bëhet vetëm me dorë**, përmes `stamm_db.set_alias()`, dhe
  zhbëhet me `stamm_db.alias_loesen()`.
- **`stamm.db` është e përhershme.** Pa `DROP`, pa fshirje — njësoj si
  `historie.db`. E ruan një test:
  `tests/test_stamm_db.py::test_schema_has_no_drop_and_no_delete`.
- **Dedupe i email-eve nuk preket** — ai mbetet aty ku ishte, te
  `pipeline/dedupe.py`. Kjo është punë tjetër.
- **`stamm_db` nuk pastron më shumë se `master_db`.** `master_db._kennung()`
  i bën shkronjat e vogla dhe nuk i heq hapësirat; prandaj `stamm_db` bën
  vetëm shkronjat e vogla. Nëse do t'i hiqte hapësirat, `'eq24pay.de '` dhe
  `'eq24pay.de'` — dy rreshta të ndarë te `companies` — do të merrnin një
  `firma_uid` të vetëm, dhe UPSERT-i i Fazës 6 do ta mbante atë që vjen i
  fundit, varësisht nga rendi i leximit. Oliveri do të shihte një rresht që
  ndryshon pa arsye mes sinkronizimeve. Hapësira mbetet pjesë e identitetit;
  bashkimi bëhet me `set_alias()` si çdo bashkim tjetër.

Rrjedh një premtim që Faza 6 mbështetet mbi të: **asnjë dy rreshta te
`companies` nuk kanë të njëjtin `firma_uid` pa e bashkuar dikush me dorë.**
E ruan `tests/test_master_db_firma_uid.py::test_no_two_rows_share_an_id_without_set_alias`.

**`stamm.db` duhet të ketë kopje ruajtjeje (backup). Kjo nuk është
zgjedhje.** `firma_uid` është hash i `kennung`-ut, prandaj për firmat e
**pabashkuara** ai do të dilte i njëjti edhe pa bazën. Për firmat e
**bashkuara** jo: pas `set_alias()`, "8thsense" mban uid-in e
`8thsense.de` — një lidhje që nuk rrjedh nga kennung-u i vet dhe nuk
llogaritet dot nga asgjë. Nëse `stamm.db` humbet dhe dikush i
"rikthen" uid-at duke rillogaritur hash-et, të gjitha bashkimet
zhbëhen pa u parë nga askush, kurse Postgres-i mbetet i lidhur me uid-e
që s'i prodhon më asnjë llogaritje. Pra humbja e `stamm.db` nuk është e
zhurmshme — është e qetë dhe pjesërisht e gabuar, që është më keq.
Lista e bashkimeve merret me `stamm_db.aliase()`; mbaje të shkruar.

Pse pa bashkim automatik: dy firma mund ta kenë të njëjtin emër dhe të
njëjtin kod postar e prapë të jenë dy firma. Një bashkim i gabuar i fut
njerëzit e një firme nën tjetrën pa u vënë re fare — dhe pastaj oferta
i shkon firmës së gabuar. Një bashkim i humbur kushton vetëm një rresht
të dyfishtë, që njeriu e sheh dhe e ndreq. Prandaj rregulli i rreptë.

`companies.id` te `master.db` **nuk është identitet** — është numër
rreshti dhe lëviz sa herë shtohet a hiqet një firmë. Asnjë sistem
jashtë nuk guxon ta ruajë atë. Ruhet `firma_uid`.

Provuar më 08.09.2026 mbi të dhënat e vërteta: te dy ndërtime me radhë,
të 10.183 `companies.id` ndryshuan dhe **0** `firma_uid` ndryshuan;
10.184 kennung të ndryshme dhanë 10.184 uid të ndryshme — pra zero
bashkime automatike.

**Plotësim (Dafina, 15.12.2026): bashkimi te Lead Engine.** Baza e Lead
Engine-it i bashkon burimet për tërë Gjermaninë, dhe aty bashkimi vetëm me
dorë s'përballohet. Prandaj te Lead Engine:

- **Bashkim automatik vetëm me provë të fortë:** i njëjti numër regjistri
  te e njëjta gjykatë regjistri (p.sh. HRB 12345, Amtsgericht Hannover),
  ose i njëjti domain. "I njëjti domain" do të thotë domain-i pas
  pastrimit (shkronja të vogla, pa hapësira, pa `www.`). Kjo s'bie ndesh
  me rregullin e `stamm_db` më sipër, sepse çdo bashkim ruhet me arsyen dhe
  s'është përplasje e heshtur.
- **Çdo bashkim ruhet me arsyen** (cila provë, nga cili burim, kur) **dhe
  mund të zhbëhet.**
- **Asnjë `firma_uid` s'humbet.** Firma që e ka një uid s'merr uid të ri.
  Kur bashkohen dy firma me uid, i vjetri mbetet kryesor dhe tjetri bëhet
  alias, si te `set_alias()`.
- **Emri + kodi postar dhe Splink japin vetëm propozime**, që i konfirmon
  njeriu. Asgjë s'bashkohet vetëm me emër të ngjashëm.

Pjesa tjetër e rregullit vlen edhe atje: `stamm.db` s'fshihet dhe ka kopje
ruajtjeje, dhe dedupe i email-eve s'preket. Zinxhiri i vjetër (`master.db`,
`stamm_db`) s'ndryshon: aty bashkimi mbetet vetëm me dorë.

Pse: plani i përditësuar i 15.12.2026 kërkon bashkim automatik sipas
regjistrit, domain-it, emrit + kodit postar dhe Splink-ut. Dafina e pranoi
vetëm për provat e forta, për arsyen e shkruar më sipër: një bashkim i
gabuar e çon ofertën te firma e gabuar, kurse një firmë e dyfishtë kushton
pak, sepse i njëjti email s'dërgohet dy herë.

## Zuverlässigkeit zuerst

Zuverlässigkeit hat in diesem Projekt höchste Priorität — vor
Sparsamkeit und vor Schnelligkeit. Plane und baue nichts, dessen
Zuverlässigkeit unsicher ist.

Das heißt konkret:

- Das Fundament der Datenbeschaffung sind stabile, bezahlte
  Schnittstellen (z. B. Dropcontact, Hunter), die selbst prüfen und
  verlässlich antworten. Auf die stützt sich das System.
- Selbst gebaute, brüchige Bausteine (z. B. ein Impressum-Scraper mit
  wechselnden Layouts und Wartung bei uns) sind KEIN Fundament. Sie
  dürfen höchstens ein geprüfter Bonus obendrauf sein, auf den sich das
  System nicht verlässt.
- Jede gefundene E-Mail wird vor dem Versand geprüft, damit keine
  Rückläufer den Ruf der Absender-Postfächer beschädigen. Die Prüfung
  ist Teil der Zuverlässigkeit, nicht optional.

**Plotësim (Dafina, 15.12.2026): te Lead Engine themeli i email-it është
motori ynë.** Plani i përditësuar
(`docs/lead-engine-platform-plan-2026-12-15.md`) e vë koston para
cilësisë. Email-in e gjen motori ynë: formati i domain-it dhe kontrolli i
kutisë (Reacher-i, nëse licenca e lejon). Dropcontact-i mbetet vetëm
rezervë për ata që motori s'i zgjidh, gjithmonë përmes regjistrit. Edhe
Impressum-i (nga arkivi ose nga faqja live) bëhet burimi kryesor për
firmën dhe drejtuesit. Dafina e pranoi me këto kushte:

- Çdo email kontrollohet para dërgimit, si më sipër. Kontrolli më i
  vjetër se 90 ditë përsëritet, dhe adresa catch-all s'merret kurrë si e
  konfirmuar.
- Para dërgimit të parë të vërtetë me email-a nga motori ynë, Dafina e
  cakton kufirin e email-ave të kthyer (dokumenti i 10.12 propozonte 2 %).
- Ai dërgim i parë është i vogël, që kufiri të provohet para se dërgimet
  të rriten.

Deri sa Lead Engine ta zëvendësojë zinxhirin e vjetër, zinxhiri i vjetër
punon me Dropcontact-in si sot. Pse: testi 0.3 i 15.12.2026 tregoi se
formati vetëm e qëllon adresën rreth një herë në tri
(`docs/lead-engine-faza0-raport.md`). Prandaj kontrolli i kutisë dhe
kufiri i email-ave të kthyer janë ato që e mbrojnë emrin e kutive
dërguese.

## Interface = Wholix-Nachbau

Die Oberfläche soll aussehen und sich bedienen wie Wholix (die 10
Bildschirmfotos im Ordner "wholix interface screenshots" sind die
Vorlage). Es ist ein internes Tool; Instantly bleibt der unsichtbare
Versand-Motor darunter.

Nachgebaut wird der Funktionsumfang laut Fahrplan
(docs/wholix-nachbau-roadmap.md), MINUS der am 22.07.2026 gestrichenen
Funktionen (dort im Abschnitt "Scope-Entscheidungen" gelistet). Nicht
jede Wholix-Funktion ist für ein internes Tool sinnvoll - was gestrichen
ist, wird nicht gebaut.
