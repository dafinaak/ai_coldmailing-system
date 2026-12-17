# Lead Engine: platform design and build guide (copy)

> Copy of a claude.ai document, pasted by Dafina on 15.12.2026. The original
> (https://claude.ai/artifact/AbWkHKi9Jd16QQJkrJyeSg) cannot be read from a
> Claude Code session, so this copy keeps it for later sessions. The text
> below is as pasted; tables lost their grid when copied, so each cell stands
> on its own line. Nothing here is decided: see the comparison and Dafina's
> decisions in project-context.md.

---

Lead Engine: platform design and build guide
10 Dec 2026 · @Someone
Lead Engine finds every company with a website in a chosen region and industry, names the people in the chosen roles, and finds their personal email addresses. It replaces Apify and most of Dropcontact with free data, a few open-source tools and one small server. A paid tool stays only where it gives clearly better results for its price.
Start here
What we want, in order: as few tools as possible, as little cost as possible, as many companies as possible, as many personal emails as possible.
The rule for every tool choice: use the free or open-source option when its results are as good; use a paid tool only where the zone 30 test shows it adds clearly more sendable contacts for its price. Total running cost must stay well below today's (Apify about $157 in October, plus Dropcontact credits).
What changes for the team:
Today
Lead Engine
Apify scrapes Google Maps for every zone
Removed. Common Crawl, OSM and Overture are the main sources; Google's own Places API (free monthly allowance) fills gaps
Dropcontact for every person
Own email engine for everyone; Dropcontact only for people the engine cannot resolve, and only if the test shows it is worth it
A new paid run per zone
One index for Germany, refreshed monthly; a new zone is a query
One manager per company
Every manager in the chosen roles
About 7 tools to run
Own code on one server, Claude, Instantly; Google Places API and Dropcontact only as small extras
First two weeks, before the full build:
1.  Rent the server (see Tool choices) and set up Postgres with PostGIS.
2.  Coverage test, zone 30: build the Common Crawl + OSM + Overture list for Hannover and count how many companies on today's final IT and consultant lists it contains, and how many new ones it adds. Today's free sources reach 60% (IT) and 41% (consultants).
3.  Email test: run Reacher (see Tool choices) on people Dropcontact already answered and compare.
4.  Show both results to Dafina, who decides whether the build goes ahead as written and where a paid tool is still needed.
The rest of this document describes the full platform and how to build it.
Goal and requirements
Today each zone is a new paid run: Apify searches Maps again, live websites are fetched again, and Dropcontact is paid per address. Lead Engine turns this around. It builds one index of German companies once a month from free data, and every search after that is a database query that costs nothing and takes seconds.
Three ideas that make the difference
1.  Impressum first, not Maps first. German law (§ 5 DDG) obliges every business website to publish an Impressum with the company name, full address and the people who represent it. One Impressum page therefore gives company, postcode, leaders and often a published email that shows the domain's address format. Common Crawl, a free public web archive, already holds millions of these pages. Reading them from the archive also avoids the live-site blocking that loses ~1,660 IT companies today.
2.  Index once, query many times. Companies, people and emails are stored with their evidence and refreshed monthly. Choosing a new region, industry or role does not trigger a new scrape.
3.  The email engine learns from every send. Each delivered or bounced email in Instantly is written back to the domain's format record. Accuracy improves with each campaign instead of being bought again from Dropcontact.
Requirements and how they are met
Requirement
How Lead Engine meets it
All companies in the region, industry and filters I choose
Monthly index from Common Crawl Impressum pages, OSM and Overture; filters are queries
The responsible person, in roles I choose
Leaders parsed from the Impressum; role filter on top (Inhaber, Geschäftsführer, CEO, Vorstand, Prokurist and others)
Personal email only, never info@
Address built from the person's name and the domain's learned format, then verified; generic inboxes are never output
Much lower cost
No Apify; Dropcontact only for leftovers; free data and open-source tools; running cost is one server plus small AI and Google API costs
More contacts
Firms without a Maps listing are found; archive copies replace unreadable sites; every leader is used; catch-all domains are kept, labelled
Better quality
Every field keeps its source and date; bounces correct the format records
Architecture
Free sources feed four monthly jobs that fill one company index; searches, the email engine and Instantly read from that index, and send results flow back into it.
[widget]
Tool choices
One tool per job, chosen by results first and price second. "Switch if" says when the choice should be reviewed.
Job
Tool
Cost
Why this one
Switch if
Find companies (main)
Common Crawl, OSM, Overture
Free
Finds every company whose website has an Impressum, not only those on a map
Coverage test misses many firms that only Maps has
Fill gaps
Google Places API, Text Search
1,000 requests/month free (up to ~20 places each), then about $35 per 1,000 requests
Same Google Maps data as Apify, cheaper, directly from Google
Google's terms allow keeping only the place ID long term: store the place ID and website, take every other fact from the Impressum
Read Common Crawl
DuckDB, warcio
Free
Query the index and read single archived pages without downloading everything
—
Overture and OSM
overturemaps, DuckDB, osmium
Free
Official packages; CompanyScout already uses DuckDB and osmium
—
Read the Impressum
Rules, then Claude Haiku
Small, from the Claude credit
Best accuracy on messy pages; the team's prompt already works
Claude credit runs out: test a local open model
Names and addresses
spaCy German model, libpostal
Free
Proven for person names and German address parts
—
Live sites (fallback)
Scrapy, Playwright
Free
Polite crawling; JavaScript pages
—
Merge duplicates
Splink
Free
Matches companies across sources even with differently written names
—
Industry check
sentence-transformers pre-filter, then Claude Haiku
Mostly free
The free filter settles clear cases; the AI judges only unclear ones
—
Check email addresses
Reacher (check-if-email-exists), self-hosted
Free (server only)
Does the same mail-server check paid verifiers do, plus catch-all detection
Email test shows too many "unknown" results
Emails the engine cannot find
Dropcontact, pay per found address
Only for leftovers
Keeps its extra hits without paying for addresses we find ourselves
Email test shows it adds few addresses: drop it
Send
Instantly
Existing plan
Warm-up and mailbox rotation; open-source mailers are not built for cold email
—
Run it
One rented server with outgoing port 25 and reverse DNS, cron
About €10–50/month
Port 25 is needed for the mail-server check
—
No separate paid verification service and no Apify: Reacher and Google's API cover what they did.
Search input
A search is a saved set of filters, not a run. The user fills one form in the web interface; the result list appears from the index at once, and only the missing email checks run in the background.
Field
Values
Example
Region
Postcode list, Bundesland, Kreis, city, or circle around a point
Oliver's postcode list for zone 30
Industry
One or more profiles (see below); free keywords added or excluded
IT services, without own-software firms
Company size
Employees or revenue band, when known; legal form (GmbH, UG, e.K., GbR)
GmbH and UG only
Roles
Ordered list; the first found role wins, or all roles
Inhaber > Geschäftsführer > Vorstand
Email quality
Verified only, or verified plus catch-all (labelled)
Verified only
Exclusions
Domains or companies already contacted, blocked lists, automation providers
Instantly history, gesperrt-oliver.txt
Industry profiles are stored as data, not code: a name, positive and negative keywords, Overture and OSM category keys, and the yes/no question the AI asks when keywords cannot decide. The current profiles (IT, Prozess/consultants) move over with their existing rules from AGENTS.md, such as excluding own-software, product-partner and security-first firms from IT.
Output is the same Excel layout the team uses today, plus a direct push to Instantly as a paused campaign. Dafina's approval stays the gate before anything is sent.
Finding companies and people
The index is built by five jobs that run in order once a month, each writing to the database so a failed job resumes where it stopped.
Job 1: Collect candidate domains
• Common Crawl URL index (free Parquet files, read with DuckDB by byte range): all .de hosts, plus other TLDs whose pages are in German, that have a page whose path contains impressum, imprint, kontakt or about. One query per monthly crawl; no live requests.
• OSM and Overture (free): businesses with a website, address and category. They add category data and catch firms Common Crawl missed.
• Google Places API (Text Search), gaps only: for a city or category where the index finds far fewer companies than expected. The free monthly allowance covers most months. Store only the place ID and website; every other fact comes from the company's Impressum.
• Existing data: stamm.db, the MailCom files and all past run folders are imported once, so nothing already paid for is lost.
Job 2: Read the Impressum
1.  Fetch the archived Impressum page from Common Crawl by byte range (WARC record). The live site is fetched only when there is no archive copy, with one request per host at a time, a pause, retries and a Chrome fallback.
2.  Parse with rules first. Impressum text is semi-structured: "Geschäftsführer:", "Inhaber:", "Vertreten durch:", "Vorstand:", "Registergericht", "HRB", "USt-IdNr.", the postcode and city line, phone and email lines. Rules cover the usual cases at no cost.
3.  Claude Haiku only for the rest: pages where the rules find no person or more than one company. The existing prompt in pipeline/sources/impressum.py is the starting point.
4.  Store per company: legal name, legal form, register number, address, postcode, phone, every person with role, every published email, page URL and crawl date.
Job 3: Merge into companies
Merge records into one company per register number when present, otherwise per domain, otherwise per name plus postcode. Keep firma_uid from stamm.db so the history with Instantly stays linked.
Job 4: Classify the industry
1.  Keyword and category rules per profile give yes, no or unsure, at no cost.
2.  Unsure companies get one Haiku call on the homepage and Impressum text, only when a saved search needs that profile. The answer is stored, so each company is paid for once per profile.
3.  The automation-provider check works the same way and is stored the same way.
Job 5: Keep it fresh
Each month only new or changed domains are processed again (Common Crawl gives a content digest per page). A person who disappears from an Impressum is marked as left, so old leaders are not emailed.
Email engine
The engine replaces Dropcontact. For each person it builds candidate addresses from the domain's format, checks them, and keeps only a personal address.
Step 1: Know the domain's format
The format record per domain comes from, in this order:
1.  Own history: every address Dropcontact found in past runs and every delivered email in Instantly. These are thousands of confirmed examples, already paid for.
2.  Published addresses: personal addresses on the domain's own pages and Impressum (for example m.mueller@firma.de next to "Martin Müller").
3.  Statistics by mail provider: the most common format among known domains on the same mail host (Strato, IONOS, Microsoft 365, Google). When nothing else is known, candidates are tried in that order.
CompanyScout's email_suggestions.py already learns a format from named examples and is the starting code. Names are cleaned first: umlauts (ü → ue, ß → ss), titles, double and hyphenated names.
Step 2: Check the address
1.  MX lookup: no mail server means no email.
2.  Catch-all probe: ask the server about one random address. If it is accepted, the domain is catch-all: the best-format address is kept and labelled "catch-all".
3.  Mailbox check from Lead Engine's own server: a polite SMTP check (connect, RCPT TO, quit, no email sent), at most a few per domain per hour, with retry for greylisting. The server needs fixed reverse DNS and open outgoing port 25.
4.  Tool: steps 1–3 are what Reacher (check-if-email-exists) does; run it as a Docker service on the server. Leftovers: people whose domain gives no clear answer (often Microsoft 365) are sent to Dropcontact, which charges only for addresses it finds, if the email test shows it finds enough of them.
Step 3: Learn from sending
Instantly reports delivered and bounced emails. Each result updates the domain's format record and the provider statistics. A bounce marks that address bad, and the next candidate is tried in the next campaign. This loop is what Dropcontact cannot give: the engine gets better with every send.
Rules
• Never output info@, kontakt@, office@ or other role addresses, even when verified.
• A catch-all address is only sent in a separate campaign, if Dafina allows it.
• Every address stores how it was found and when it was last checked; checks older than 90 days are repeated before sending.
Data model and what to reuse
One Postgres database (the team already runs Postgres). Every fact keeps its source and date, so a list can always say why a contact is on it.
Table
Holds
Key fields
company
One row per company
firma_uid, legal name, legal form, register number, domain, address, postcode, size band
source_record
Every raw find (Common Crawl, OSM, Overture, Google place ID, MailCom)
source, source id, crawl date, raw JSON, firma_uid
person
Leaders from the Impressum
firma_uid, name, role, first and last seen, left flag
profile_result
Industry and automation answers
firma_uid, profile, yes/no/unsure, method (rule or AI), date
domain_mail
Mail setup per domain
MX host, provider, catch-all flag, learned format, confidence, last probe
email
Candidate and verified addresses
person, address, status (valid, catch-all, bounced, unknown), method, last check
send_event
Results from Instantly
email, campaign, delivered, bounced, replied, date
search
Saved filters
region, profiles, roles, email quality, exclusions
Reuse from the existing code
Take
From
Used for
Impressum prompt and Chrome fallback
ai_coldmailing-system/pipeline/sources/impressum.py
Job 2
Role groups and priority
pipeline/decision_maker.py
Role filter
Profile and automation rules
AGENTS.md, pipeline/automation_klassifikation.py
Job 4
Postcode zones and blocked lists
pipeline/zonen.py, laeufe/leadquellen/
Region filter, exclusions
Permanent company id
daten/stamm.db
Job 3
Instantly sender and CRM
pipeline/senders/instantly.py, web interface
Output
Overture discovery with DuckDB
companyscout-main/services/backend/app/discovery.py
Job 1
Polite Scrapy crawler
companyscout-main/.../crawler.py
Live fallback in Job 2
Email format learning
companyscout-main/.../email_suggestions.py
Email engine step 1
All past Dropcontact results
run folders
Format training data
Not carried over: the Apify chain, the Dropcontact rounds for every person, and the hand-kept zone folder lists.
Cost: today versus Lead Engine
Today's cost grows with every zone, because each one is paid for again. Lead Engine's cost is mostly a fixed server; one more zone costs almost nothing.
Cost item
Today
Lead Engine
Finding companies
Apify Starter $19/month plus usage; October cycle $157
$0 for the main sources; Google Places API within its free 1,000 requests a month, then about $35 per 1,000 requests
Finding emails
Dropcontact, 1 credit per address, catch-all included
$0 for own checks (Reacher); Dropcontact only for leftovers, paid per address found
AI
Haiku on every company in every run
Haiku only where rules cannot decide, and once per company and profile
Server
Existing
One rented server with open port 25, about €10–50/month, depending on provider
Example from the team's own log. The consultant run of 27 Nov produced 599 sendable contacts for about $4.40 Apify, about $2.80 AI and about 650 Dropcontact credits (roughly €12–38 at the published credit prices, which vary by plan). With Lead Engine the same zone uses no Apify and no Dropcontact; what remains is a share of the monthly server and a few dollars of AI and fallback checks.
These are estimates. The pilot in the build plan measures real cost per sendable contact before the old chain is switched off.
Build plan
About six weeks, because the open-source tools in Tool choices do the hardest parts. The old chain keeps running until phase 3 proves Lead Engine better on zone 30 (Hannover), where the team already has results to compare against.
Phase 0: Tests that decide (week 1–2)
[ ] Rent the server; set reverse DNS; confirm outgoing port 25 is open. Install Postgres with PostGIS and Reacher (Docker).
[ ] Coverage test: Common Crawl (DuckDB + warcio), OSM and Overture for zone 30; compare with today's final lists.
[ ] Email test: Reacher plus address generation on people Dropcontact already answered; count same, own-only, Dropcontact-only, conflicting and unknown.
Accepted when Dafina has both results and decides how to go on, including whether Google Places API and Dropcontact are needed for gaps.
Phase 1: The index (2 weeks)
[ ] Tables from the data model; import stamm.db, MailCom files and past run folders.
[ ] Job 1 for all of Germany; Google Places API only for gaps named in phase 0.
[ ] Job 2: rule parser (with spaCy and libpostal), Claude Haiku for the rest, Scrapy and Playwright for live sites without an archive copy.
[ ] Job 3: Splink merge, keeping firma_uid.
Accepted when zone 30 has a company count, a share with at least one named leader, and a list of firms the old chain did not have.
Phase 2: Email engine and search (2 weeks)
[ ] Format learning from past Dropcontact results and published addresses; address generation for every leader.
[ ] Reacher checks with the polite limits; catch-all labelling; Dropcontact for leftovers if phase 0 showed it pays.
[ ] Job 4: sentence-transformers pre-filter, Haiku for unclear firms, answers stored.
[ ] Search form in the existing web interface; Excel export in today's layout; Instantly push as paused campaign.
Phase 3: Pilot (1 week, plus 2 weeks watching bounces)
[ ] Lead Engine list versus the old list for zone 30: sendable contacts, cost per contact, and the bounce rate of a small send approved by Dafina.
Accepted when Lead Engine gives more sendable contacts at lower cost and the bounce rate stays under the limit Dafina sets (2% is a common ceiling).
Phase 4: Switch over and learn
[ ] Instantly results written back to send_event and format records.
[ ] Monthly refresh job (Job 5) by cron.
[ ] Cancel the Apify plan; Dropcontact only for leftovers or not at all; keep the old code read-only for one quarter.
Rules during the build
• Nothing is deleted from stamm.db or past run folders; back up before every import.
• Every paid call and every send needs Dafina's word, as today.
• Each job has tests; zone 30 is the fixed test set.
Risks and limits
Risk
What it means
How the design handles it
Common Crawl misses small sites
Some firms have no archived Impressum
OSM, Overture, MailCom files and the Google Places API fill gaps; the coverage test measures the share
Outgoing port 25 blocked
Many cloud hosts block it for new accounts
Choose a provider that opens it on request; confirm before renting
Microsoft 365 and other providers answer every check the same way
The SMTP check cannot decide
Format statistics; Dropcontact for those people only, if the email test shows it helps
Catch-all domains
No check can confirm an address
Labelled, sent only in a separate campaign if Dafina allows
Stale Impressum
A leader may have left
Monthly refresh; a person missing from the latest page is marked as left
Archive copies are old
Up to a few months
Crawl date stored; addresses checked again within 90 days of sending
Law
Cold email to businesses in Germany is restricted (UWG §7); data is personal (GDPR)
Unchanged from today; source and date stored for each contact so the team can answer access requests
Not yet proven: how many German company sites Common Crawl covers, and how close the own email engine gets to Dropcontact. Phases 1 and 2 measure both before anything is switched off. Prices for third-party services are from public sources in Dec 2026.
