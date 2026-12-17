# Krahasimi i serverëve për Lead Engine (16.12.2026)

> **Gjendja: propozim, pret vendimin e Dafinës.** Ky është krahasimi që
> kërkon vendimi 6 i 15.12.2026: serveri me qira zgjidhet gjatë fazës 1,
> me çmimin para. Asgjë s'është porositur dhe asgjë s'është paguar.
>
> Çmimet janë **pa TVSH**, siç i japin ofruesit, dhe janë kontrolluar më
> 16.12.2026. Shenjat:
>
> - **[verifikuar]**: nga faqja e vetë ofruesit;
> - **[palë e tretë]**: nga një faqe tjetër, e pakontrolluar te ofruesi;
> - **[supozim]**: vlerësimi im.

## Çka duhet të bëjë serveri

- Ta mbajë stack-un e fazës 1 (bazën, punëtorin, API-në dhe Reacher-in).
  Kalon me të njëjtin skedar `deploy/docker-compose.lead-engine.yml`.
- Ta lexojë arkivin e Common Crawl. Indeksi `.de` është rreth 9 GB në
  muaj, dhe leximi i faqeve Impressum për tre muaj zgjat rreth 14 ditë
  (faza 0).
- Për Reacher-in (plani, pjesa 8.6): IP e fiksuar, reverse DNS (PTR) dhe
  dalja nga porta 25.
- Madhësia [supozim]:
  - **32 GB RAM dhe rreth 500 GB disk** e mbajnë punën e fazave 2–6 me
    rehati;
  - 16 GB dhe 256 GB janë minimumi, po disku mbushet shpejt me indekset e
    Common Crawl, me bazën dhe me kopjet ruajtëse.

## Tri gjetje që e ndryshojnë pamjen

1. **Reacher-i s'kushton licencë.** Kodi është nën licencën MIT, edhe
   versioni ynë v0.11.11, që doli më 30.10.2026 [verifikuar: `LICENSE.md`
   te GitHub-i, në etiketën v0.11.11]. Dokumentet e Reacher-it shkruajnë
   për serverin e vet: "Free (MIT License) + server costs + proxy costs
   (optional)" [verifikuar].
   - Pika e hapur e licencës mbyllet.
   - Shënimi i 15.12 për "licencë të dyfishtë me pagesë" vinte nga faqe të
     vjetra dhe s'vlen më.
   - E vetmja detyrë: shënimi i licencës MIT mbetet bashkë me programin.
2. **Hetzner Cloud u shtrenjtua shumë në 2026.** Një server me 8 vCPU të
   veta dhe 32 GB (CCX33) kushton 117,99 € në Helsinki ose 138,99 € në
   Nuremberg në muaj [verifikuar]. Vlerësimi i planit ishte 10–50 € në
   muaj, para këtyre rritjeve.
3. **Microsoft-i i bllokon shpesh IP-të e ofruesve të mëdhenj.** Dokumenti
   i Hetzner-it "Microsoft Blacklist" (ndryshuar më 10.06.2026) shkruan se
   listat e Microsoft-it kanë "a large amount of false positives, as
   Microsoft will often list larger ranges" [verifikuar].
   - Kjo e prek drejtpërdrejt kontrollin tonë: 45 % e personave tanë e
     kanë postën te Microsoft 365 (faza 0).
   - Kur IP-ja jonë është në listën e tyre, Reacher-i s'merr dot përgjigje
     për këta njerëz.

## Opsionet

| | **1. netcup Root Server RS 4000** | **2. netcup VPS 4000** | **3. Hetzner Cloud CCX33** |
|---|---|---|---|
| Fuqia | 12 bërthama të vetat, 32 GB, 512 GB NVMe | 12 bërthama të përbashkëta, 32 GB, 512 GB | 8 vCPU të vetat, 32 GB, 240 GB |
| Çmimi në muaj | 75,21 € me afat 1-mujor; 65,40 € me afat 12-mujor [palë e tretë] | 43,83 € me afat 1-mujor; 38,12 € me afat 12-mujor [palë e tretë] | 117,99 € (Helsinki) / 138,99 € (Nuremberg), me orë [verifikuar] |
| Tarifa e instalimit | 0 € [palë e tretë] | 0 € [palë e tretë] | 0 € |
| Disponueshmëria e garantuar | 99,9 % [verifikuar] | pa garanci [verifikuar] | sipas kushteve të Hetzner-it |
| Porta 25 | e mbyllur nga një rregull i firewall-it, që **e heqim vetë** kur të duam [verifikuar] | si te 1 [verifikuar] | e mbyllur; hapet vetëm me kërkesë, pas një muaji dhe faturës së parë, dhe Hetzner-i vendos **rast pas rasti** [verifikuar] |
| Reverse DNS | te paneli [palë e tretë] | te paneli [palë e tretë] | te paneli [verifikuar] |
| Llogaria | e re | e re | e kemi tashmë |

Disa gjëra që s'i futa në tabelë:

- **Hetzner, server fizik AX42:** nga 99 € në muaj plus 49 € instalim
  [verifikuar]. Është më shumë fuqi nga sa na duhet. Për portën 25 te
  serverët fizikë gjeta vetëm përvoja nga forumet (thonë se është e hapur)
  [palë e tretë].
- **Serveri ekzistues i ekipit te Hetzner-i:** s'e rekomandoj [supozim].
  Aty punon ndërfaqja e ekipit, dhe puna e gjatë e Lead Engine-it (14 ditë
  lexim, Reacher-i) do t'ia hante burimet. Edhe aty porta 25 do të duhej
  kërkuar.
- **Shtesë për çdo opsion: proxy i Reacher-it.** Kushton nga 49 $ në muaj
  për deri 300.000 lidhje [verifikuar: reacher.email].
  - Kontrolli kalon nëpër IP-të e tyre, të mbajtura pastër për këtë punë,
    me rrugë të veçanta për Microsoft 365 dhe Google. Ne s'kemi nevojë as
    për portën 25.
  - Çmimi: adresat që kontrollojmë kalojnë nëpër një firmë të tretë
    (Proxy4Smtp, partneri i Reacher-it). Para përdorimit duhet sqaruar ku
    ndodhet ajo dhe a jep marrëveshje për përpunimin e të dhënave
    [supozim].

## Rekomandimi im

**Opsioni 1, netcup RS 4000, me afat 1-mujor.** Pastaj matja, dhe vetëm
nëse matja e tregon, proxy-ja.

Pse:

- **Besueshmëria vjen e para** (rregulli "Zuverlässigkeit zuerst"). RS 4000
  i ka bërthamat e veta dhe 99,9 % disponueshmëri të garantuar. Me 32 GB
  dhe 512 GB nuk mbetemi pa vend.
- **Porta 25 është në dorën tonë.** Te Hetzner Cloud mund të na thonë "jo",
  dhe atëherë do të na duhej prapë një ofrues tjetër.
- **Çmimi:** rreth gjysma e Hetzner Cloud-it për të njëjtën punë.
- **Afati 1-mujor** kushton rreth 10 € më shumë në muaj se ai 12-mujor, po
  na lë të lirë ta ndërrojmë serverin, po qe se matja e Microsoft-it del
  keq.

Kostoja: **rreth 75 € në muaj pa TVSH** (rreth 89,50 € me TVSH 19 %). Është
mbi vlerësimin e planit (10–50 €), sepse çmimet u rritën në 2026 dhe sepse
32 GB e 512 GB e mbajnë fazën 6 pa ndërrim serveri.

Alternativa më e lirë është **opsioni 2 (VPS 4000, rreth 44 €)**: e njëjta
memorie dhe i njëjti disk, po bërthamat ndahen me të tjerët dhe
disponueshmëria s'garantohet. Për punën tonë (shumë pritje, pak llogaritje)
[supozim] do të mjaftonte. Po e propozoj RS 4000 vetëm për shkak të
rregullit të besueshmërisë.

## Hapat pas vendimit

Secili hap me fjalën tënde:

1. Porosia te netcup. Llogarinë dhe pagesën i bën dikush nga ekipi; unë
   s'kam qasje dhe s'paguaj asgjë.
2. Marrëveshja për përpunimin e të dhënave (AV-Vertrag) me ofruesin, para
   se të hyjnë të dhëna personale te serveri.
3. Përgatitja e serverit: Docker, stack-u i fazës 1, kopjet ruajtëse dhe
   reverse DNS. Rregullin e portës 25 e heqim vetëm kur vjen matja.
4. **Matja e parë e vërtetë**, e vogël: adresa jonë e provës dhe disa adresa
   me përgjigje të njohur, te Microsoft 365, Google dhe të tjerë. Kjo e
   kontakton serverin e postës së të tjerëve, prandaj pret fjalën tënde
   veç.
5. Nëse Microsoft-i bllokon: proxy-ja (nga 49 $), pas sqarimit të
   marrëveshjes për të dhënat.

## Burimet

- Hetzner, porta 25 te serverët cloud:
  <https://docs.hetzner.com/cloud/servers/faq/>
- Hetzner, çmimet cloud: <https://www.hetzner.com/cloud/general-purpose/>,
  <https://www.hetzner.com/cloud/regular-performance/>
- Hetzner, serverët fizikë: <https://www.hetzner.com/dedicated-rootserver/matrix-ax/>
- Hetzner, Microsoft-i dhe listat e bllokimit:
  <https://docs.hetzner.com/robot/dedicated-server/troubleshooting/microsoft-blacklist/>
- netcup, firewall-i dhe porta 25:
  <https://www.netcup.com/en/blog/webhosting/new-netcup-firewall>
- netcup, root server (garancia 99,9 %): <https://www.netcup.com/en/server/root-server>
- netcup, VPS (pa bërthama të veta dhe pa garanci):
  <https://www.netcup.com/en/server/vps>
- netcup, çmimet [palë e tretë, kontrolluar 23.10.2026]:
  <https://serverfakt.com/guides/netcup-prices/>
- Reacher, licenca MIT:
  <https://github.com/reacherhq/check-if-email-exists/blob/v0.11.11/LICENSE.md>
  dhe <https://docs.reacher.email/self-hosting/saas-vs-self-host>
- Reacher, proxy-të: <https://reacher.email/llms.txt>,
  <https://docs.reacher.email/self-hosting/proxies>
