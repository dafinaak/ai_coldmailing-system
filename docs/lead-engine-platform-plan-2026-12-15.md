> **Burimi:** plani që Dafina e dërgoi në bisedë më 15.12.2026 me fjalët
> "ky eshte plani i ri i perditesuar". Ruhet këtu fjalë për fjalë, pa asnjë
> ndryshim. Është versioni i përditësuar i dokumentit të dizajnit të 10.12
> (`docs/lead-engine-design-2026-12-10.md`).
>
> **Vendimet e Dafinës mbi këtë plan (15.12.2026, "po").** Aty ku plani
> thotë tjetër gjë, vlen kjo listë. Teksti i plotë i rregullave është te
> `AGENTS.md`.
>
> 1. Motori ynë bëhet themeli i email-it. Kufiri i email-ave të kthyer
>    caktohet para dërgimit të parë të vërtetë, dhe ai dërgim është i vogël.
> 2. Bashkim automatik vetëm me të njëjtin numër regjistri te e njëjta
>    gjykatë, ose me të njëjtin domain. Çdo bashkim ruhet me arsyen dhe
>    mund të zhbëhet, pa humbur asnjë `firma_uid`. Emri + kodi postar dhe
>    Splink japin vetëm propozime (ndryshe nga pjesa 5.1 dhe faza 5).
> 3. Prokuristët nuk merren (ndryshe nga pjesët 4.4 dhe 4.6).
> 4. Kodi postar i Impressum-it pranohet si burim i shënuar "Impressum".
>    Firmat që hyjnë në zonë vetëm me të dalin veç në raport.
> 5. Burimet si i thotë plani. Zinxhiri i vjetër punon si sot derisa ta
>    zëvendësojë Lead Engine.
> 6. Faza 1 nis lokalisht me Docker (ndryshe nga faza 1, që nis me
>    serverin). Serveri me qira zgjidhet gjatë fazës 1, dhe licenca e
>    Reacher-it sqarohet para përdorimit të vërtetë.

# Lead Engine – Complete Platform Design and Implementation Plan

**Updated: 15 December 2026**

## 1. Executive Summary

Lead Engine is an independent lead-generation platform designed to discover companies with websites across Germany, identify all relevant decision-makers within selected roles, and find their personal business email addresses.

The platform will replace the current Apify-based company discovery workflow and most of the recurring Dropcontact usage with free data sources, open-source tools, and an internally developed email intelligence engine.

The system will build one centralized index of German companies, people, and email addresses. The index will be refreshed monthly. New geographic regions, industries, and role combinations will be retrieved through database queries instead of launching a new scraping run for every zone.

The implementation starts directly with the new architecture. It does not require a comparison phase against the old system before development can proceed.

### Main objectives

In order of priority:

1. Use as few tools as possible.
2. Minimize recurring costs.
3. Discover as many relevant companies as possible.
4. Identify as many relevant decision-makers as possible.
5. Find as many personal business email addresses as possible.
6. Maintain high data quality and traceability.
7. Reuse historical data and useful existing code.

### Core principles

- Free and open-source sources are the default.
- Paid services are used only when they provide a necessary capability or clearly justified additional value.
- Common Crawl, OpenStreetMap, and Overture Maps are the main discovery sources.
- Google Places API is used only to fill identified coverage gaps.
- Impressum is the primary source for company and leadership information.
- Every relevant person in the selected roles should be collected, not just one manager per company.
- The internal email engine is the default email discovery and verification workflow.
- Dropcontact is an optional fallback for unresolved cases, not the default provider.
- Instantly feedback improves the email engine over time.
- All existing historical data must be preserved.

---

# 2. Target Architecture

Lead Engine consists of five main processing areas:

1. **Company Discovery** – discovers company websites and business records using free geographic and web data.
2. **Company and Person Extraction** – extracts company details, legal information, and decision-makers, primarily from Impressum pages.
3. **Industry Classification** – classifies companies using configurable industry profiles and AI only when rules cannot decide.
4. **Email Intelligence** – learns domain formats, generates personal email candidates, and verifies them.
5. **Lead Management and Outreach** – provides saved searches, filters, Excel exports, and controlled Instantly integration.

## 2.1 Architecture overview

The platform follows a monthly indexing workflow.

**Monthly data pipeline:**

Common Crawl + OpenStreetMap + Overture Maps + Historical Data  
↓  
Company Candidate Discovery  
↓  
Impressum Retrieval and Extraction  
↓  
Company Deduplication  
↓  
Industry Classification  
↓  
Decision-Maker and Email Index  
↓  
Central PostgreSQL Database

**Search and outreach workflow:**

Saved Search  
↓  
Geographic + Industry + Role + Exclusion Filters  
↓  
Retrieve Matching Companies and People  
↓  
Generate Missing Personal Email Addresses  
↓  
Reacher Verification  
↓  
Optional Dropcontact Fallback  
↓  
Excel Export / Instantly Paused Campaign  
↓  
Instantly Feedback  
↓  
Update Email Format Knowledge

The monthly pipeline and search workflow must remain independent. Searching a new region must not trigger a complete new company discovery process.

## 2.2 Technology stack

| Component | Technology |
|---|---|
| Backend | Python |
| API | FastAPI |
| Database | PostgreSQL |
| Geographic queries | PostGIS |
| Database migrations | Alembic |
| Common Crawl index | DuckDB + Parquet |
| Common Crawl archive reading | `warcio` |
| Overture Maps | `overturemaps` + DuckDB |
| OpenStreetMap | OSM data + `osmium` |
| Website crawling | Scrapy |
| JavaScript fallback | Playwright |
| German NLP | spaCy German model |
| Address parsing | libpostal |
| Company deduplication | Splink |
| Industry classification | Rules + sentence-transformers |
| AI fallback | Claude Haiku |
| Email verification | Reacher (`check-if-email-exists`) |
| Background jobs | Celery + Redis |
| Deployment | Docker + Docker Compose |
| Scheduling | Cron / scheduled background jobs |
| Outreach | Instantly API |
| Export | CSV / Excel |

The components should be modular. Data sources, parsers, classifiers, and email verification providers must be replaceable without redesigning the entire platform.

---

# 3. Company Discovery and Monthly Index

## 3.1 Main data sources

The platform prioritizes the following sources.

### Common Crawl – Primary website discovery source

Common Crawl is used to discover company websites and retrieve archived pages, especially Impressum pages.

Implementation:

- Query the Common Crawl URL index.
- Use its available Parquet index files.
- Read index data using DuckDB and byte-range requests.
- Identify relevant German websites and other German-language pages.
- Search for URL paths containing terms such as:
  - `impressum`
  - `imprint`
  - `kontakt`
  - `about`
- Retrieve individual archived WARC records using `warcio`.
- Store the source URL, crawl date, content digest, and relevant metadata.

The goal is to discover websites that may not appear in business map listings.

Common Crawl is an archive and discovery source, not a guarantee that every German company website is indexed. Other sources and live-site fallback crawling must complement it.

### OpenStreetMap – Free geographic discovery

Use OpenStreetMap to discover businesses with available:

- Names.
- Websites.
- Addresses.
- Coordinates.
- Business categories.

Use `osmium` and relevant OSM data extracts to retrieve and process records efficiently.

OSM supplements Common Crawl with geographic and category information, including businesses that may not have an archived Impressum.

### Overture Maps – Free business and place discovery

Use the official Overture Maps packages and datasets.

Implementation:

- Retrieve relevant place records.
- Filter by geographic region.
- Use available business categories.
- Extract names, addresses, coordinates, and websites.
- Process data through DuckDB.
- Normalize results into the common company format.

Existing CompanyScout discovery code should be reused where it provides value.

### Google Places API – Gap-filling source only

Google Places API is not the primary discovery engine.

Use it only when a specific geographic area or industry has insufficient coverage from the main free sources.

Implementation:

- Use Text Search for targeted cities, categories, or areas.
- Make requests only for identified gaps.
- Track request usage and costs.
- Store only the Google Place ID and website for long-term reference where required by Google Maps Platform terms.
- Obtain other company facts from the company's own Impressum or other independently collected sources.
- Review current API storage and attribution restrictions before implementation.

The free monthly allowance and paid pricing must be verified against the applicable Google Places SKU, field mask, and current pricing. Do not assume that every request or every returned place has the same cost.

### Historical data sources

Import existing data once:

- `stamm.db`
- MailCom files.
- All historical run folders.
- Existing company lists.
- Previously collected contact records.
- Historical Dropcontact results.
- Existing Instantly-related data where available.

Historical data is a valuable source of company coverage and known email formats. It must not be discarded.

---

# 4. Impressum-First Company and Person Extraction

## 4.1 Why Impressum is the primary source

German company websites commonly publish legally required provider information in an Impressum or equivalent legal disclosure page.

These pages can contain:

- Legal company name.
- Legal form.
- Registered address.
- Postal code and city.
- Managing directors.
- Owners or representatives.
- Board members.
- Register court and registration number.
- Tax identification information.
- Phone numbers.
- Published email addresses.

The extraction pipeline should prioritize Impressum because one page can provide several important company and leadership fields.

However, not every company has an accessible or complete Impressum page. The platform must support additional company pages and fallback sources.

## 4.2 Job 1 – Candidate domain collection

Run the following sources:

1. Common Crawl URL index.
2. OpenStreetMap.
3. Overture Maps.
4. Existing historical datasets.
5. Google Places API only for identified gaps.

Normalize all discovered websites and domains.

Store each candidate with:

- Domain.
- Website URL.
- Discovery source.
- Source identifier.
- Geographic information.
- Industry/category information.
- Discovery date.
- Raw source data.

The system must be able to resume interrupted jobs without processing all records again.

## 4.3 Job 2 – Impressum retrieval

For each candidate domain:

1. Check whether Common Crawl contains an archived Impressum page.
2. Retrieve the archived page when available.
3. Use the live website only when no suitable archive copy exists or when current information is required.
4. Identify relevant pages such as Impressum, Kontakt, About, Team, and Management.
5. Store the page URL, retrieval date, archive date, and content digest.

### Live website fallback

Use Scrapy as the primary crawler.

Use Playwright only when:

- The page requires JavaScript rendering.
- Important content cannot be retrieved through normal HTTP requests.
- A browser fallback is necessary.

Crawling must be polite:

- One request per host at a time.
- Configurable delays.
- Retry handling.
- Timeouts.
- Respect for applicable website restrictions.
- Concurrency limits.
- Clear user-agent identification.

The existing CompanyScout crawler should be reused where suitable.

## 4.4 Job 3 – Impressum parsing

Use a rules-first approach.

### Step 1: Rule-based extraction

Extract common German legal and contact patterns, including:

- `Geschäftsführer`
- `Geschäftsführerin`
- `Inhaber`
- `Vertreten durch`
- `Vorstand`
- `Prokurist`
- `Registergericht`
- `HRB`
- `HRA`
- `USt-IdNr.`
- Address and postcode patterns.
- Phone and email lines.

### Step 2: German NLP

Use:

- spaCy German model for person-name recognition.
- libpostal for address parsing and normalization.

Use these tools to improve extraction of names, organizations, and address components.

### Step 3: Claude Haiku fallback

Use Claude Haiku only when rules and NLP cannot confidently resolve the page.

Examples:

- No person was identified.
- Multiple legal entities appear on the page.
- The company representation is ambiguous.
- A complex legal description requires interpretation.

Reuse the existing prompt from:

`ai_coldmailing-system/pipeline/sources/impressum.py`

The AI result must be validated and stored with the source page and extraction method.

Do not call Haiku for every company.

## 4.5 Extracted company information

Store:

- Legal company name.
- Trading name, if available.
- Legal form.
- Register number.
- Register court.
- Address.
- Postal code.
- City.
- Country.
- Phone.
- Website.
- Domain.
- Every identified person.
- Every person's role.
- Every published email address.
- Source page URL.
- Extraction date.
- Extraction method.
- Confidence/evidence information.

## 4.6 Decision-maker discovery

The platform must identify every relevant person in the selected roles.

Initial role groups should include:

- Inhaber.
- Geschäftsführer.
- Geschäftsführerin.
- CEO.
- Vorstand.
- Prokurist.
- Founder.
- Managing Director.
- Other configurable management roles.

Reuse the existing role groups and priorities from:

`pipeline/decision_maker.py`

Support two search modes:

- **Priority mode:** return the highest-priority role found according to the configured order.
- **All roles mode:** return every identified person matching the selected roles.

Do not limit the database to one manager per company.

If additional people are found on About, Team, Management, or Leadership pages, store them with their source evidence and distinguish them from people extracted from the Impressum.

A person who disappears from a company's latest relevant page should be marked as potentially no longer associated with the company, not immediately deleted.

---

# 5. Company Deduplication and Database Identity

## 5.1 Job 4 – Merge company records

Records from different sources must be merged into one company where they refer to the same legal or business entity.

Use the following matching priority:

1. Register number, when available.
2. Normalized company domain.
3. Company name plus postal code.
4. Additional address and geographic evidence.

Use Splink for probabilistic matching where deterministic rules are insufficient.

Do not merge companies based only on similar names.

Ambiguous matches should be flagged for review.

## 5.2 Preserve `firma_uid`

The existing permanent company identifier from `stamm.db` must be preserved.

Requirements:

- Keep existing `firma_uid` values.
- Link historical records to the corresponding company.
- Do not generate a new identity for a company that already has one.
- Maintain mappings between external source IDs and internal company IDs.
- Preserve Instantly history and existing company relationships.

---

# 6. Industry Classification

## 6.1 Configurable industry profiles

Industry profiles must be stored as database data, not hardcoded into the application.

Each profile should contain:

- Profile name.
- Positive keywords.
- Negative keywords.
- Overture category keys.
- OSM category keys.
- Optional industry-specific exclusions.
- AI yes/no classification question.
- Classification version and timestamp.

Migrate the existing IT and Prozess/consultants profiles from:

- `AGENTS.md`
- `pipeline/automation_klassifikation.py`

Preserve the existing business rules, including relevant exclusions such as:

- Own-software companies.
- Product-partner companies.
- Security-first firms where excluded by the current IT profile.
- Other existing profile-specific rules.

## 6.2 Job 5 – Industry classification

Use a two-stage classification process.

### Stage 1: Free rules and semantic filtering

- Apply positive keywords.
- Apply negative keywords.
- Map OSM and Overture categories.
- Use sentence-transformers as a semantic pre-filter.
- Return `yes`, `no`, or `unsure`.

Clear cases should be resolved without AI.

### Stage 2: Claude Haiku for uncertain cases

Only companies classified as `unsure` should be sent to Haiku.

Provide relevant:

- Homepage content.
- Impressum text.
- Industry profile definition.
- Positive and negative criteria.

Store the answer so the same company does not require repeated AI classification for the same profile and profile version.

The AI classification should run only when a saved search needs that profile or when a new classification is required.

Apply the same principle to automation-provider classification.

---

# 7. Monthly Refresh and Company Index

The platform should build and maintain one index for Germany.

## 7.1 Monthly refresh

Run a scheduled monthly process:

1. Retrieve the latest available Common Crawl index.
2. Retrieve updated OSM and Overture data.
3. Identify new and changed domains.
4. Compare content digests where available.
5. Process new or changed company pages.
6. Update company and person information.
7. Re-run classification only when needed.
8. Update email information where appropriate.

Do not recrawl unchanged domains unnecessarily.

## 7.2 Person status

If a person is no longer present on the latest relevant company page:

- Update their last-seen date.
- Mark them as potentially departed.
- Preserve historical records.
- Exclude them from new lead exports where appropriate.

Do not delete historical people or their previous send history.

## 7.3 Saved searches

A new search should be a saved set of filters, not a new scraping run.

The result list should be retrieved from the existing index immediately.

Only missing email generation or verification checks should run in the background.

---

# 8. Email Intelligence Engine

The internal email engine replaces the default Dropcontact workflow.

It must learn from historical data, public addresses, provider statistics, and campaign feedback.

The objective is to generate personal business email addresses for identified decision-makers, verify them where possible, and improve accuracy over time.

## 8.1 Step 1 – Learn the domain's email format

The domain email format should be determined in this order.

### Source 1: Historical data

Use:

- Email addresses previously found by Dropcontact.
- Delivered email addresses from Instantly.
- Historical campaign results.
- Existing company email records.

These historical records provide valuable examples of known domain formats.

Do not treat every historical address as confirmed. Use its available delivery and verification evidence.

### Source 2: Published personal email addresses

Extract personal email addresses from:

- Impressum pages.
- Contact pages.
- Team pages.
- Management pages.
- Other public company pages.

Where possible, associate the published address with the named person.

### Source 3: Mail provider statistics

When the company has insufficient historical or published examples, use format statistics from domains using the same mail provider.

Initial providers:

- Strato.
- IONOS.
- Microsoft 365.
- Google Workspace.

Use these statistics to rank candidate formats, not to claim that a specific address exists.

### Existing implementation

Reuse:

`companyscout-main/.../email_suggestions.py`

The existing email format learning logic should be adapted to the new domain-based model.

## 8.2 Name normalization

Before generating candidates:

- Convert German umlauts, for example `ü` to `ue`.
- Convert `ß` to `ss`.
- Remove academic titles where appropriate.
- Normalize spaces.
- Handle hyphenated names.
- Handle double first names.
- Handle compound surnames.
- Preserve relevant name variants where necessary.

## 8.3 Step 2 – Generate personal email candidates

Generate candidates using learned domain formats.

Examples:

- `firstname.lastname@company.de`
- `f.lastname@company.de`
- `firstname@company.de`
- Other formats learned from actual company examples.

Every candidate must be associated with:

- Person.
- Company.
- Domain.
- Generation method.
- Learned format.
- Confidence score.
- Generation date.

Publicly discovered and generated addresses must remain distinguishable.

## 8.4 Personal email only

Never output generic role-based addresses as personal contacts.

Exclude addresses such as:

- `info@`
- `kontakt@`
- `office@`
- `support@`
- `sales@`
- `service@`
- Other generic role inboxes.

A generic company contact address may be stored separately as company contact information, but it must never be presented as a decision-maker's personal email.

## 8.5 Step 3 – Email verification

Use Reacher (`check-if-email-exists`) as the primary self-hosted verification component.

Deploy it as a Docker service.

Verification workflow:

### 1. Syntax validation

Check whether the address has a valid email structure.

### 2. MX lookup

Check whether the domain has mail exchange records.

If no usable mail server exists, classify the address accordingly.

### 3. Catch-all detection

Probe the domain with a random address.

If the server accepts arbitrary addresses, mark the domain as catch-all.

An accepted catch-all response does not prove that an individual mailbox exists.

### 4. SMTP mailbox check

Where supported, use Reacher's SMTP checks:

- Connect to the mail server.
- Perform the relevant SMTP recipient check.
- Do not send an actual email.
- Close the connection properly.

### 5. Greylisting and retry

Implement appropriate retry handling for temporary SMTP responses and greylisting.

### 6. Verification limits

Use conservative limits:

- Only a few checks per domain per hour.
- Configurable delays.
- Retry limits.
- Avoid aggressive probing.
- Respect provider restrictions and server responses.

SMTP verification is not a guarantee of future delivery.

## 8.6 Server requirements for Reacher

The server must support:

- Fixed public IP address.
- Correct reverse DNS/PTR record.
- Outgoing SMTP port 25 where required.
- Docker deployment.
- Stable network connectivity.

Check provider restrictions before choosing the server.

If outgoing port 25 is blocked, evaluate an alternative provider or verification approach before relying on SMTP-based checks.

## 8.7 Verification statuses

Store at least:

| Status | Meaning |
|---|---|
| Valid | Verification indicates the address is likely deliverable |
| Catch-all | The domain accepts arbitrary addresses; the individual mailbox is unconfirmed |
| Invalid | Address or domain is invalid |
| Risky | Verification indicates a potential delivery risk |
| Unknown | The check could not reach a reliable conclusion |
| Bounced | An actual delivery failure has been recorded |

Catch-all addresses must be kept separately and must never be presented as confirmed mailboxes.

They may be exported to a separate campaign only with Dafina's explicit approval.

## 8.8 Dropcontact as optional fallback

Dropcontact is not part of the default email generation and verification workflow.

It may be used only for people whose addresses remain unresolved after the internal engine has completed its checks.

Requirements:

- Only send unresolved cases to Dropcontact.
- Pay only for addresses returned, according to the applicable plan and credit rules.
- Record the fallback provider and result.
- Store returned formats as historical learning evidence.
- Avoid repeating requests for already resolved addresses.

Whether this fallback is enabled is a configurable business decision.

## 8.9 Verification freshness

Every email must store its last verification date.

Addresses whose checks are older than 90 days should be checked again before sending, where technically possible.

---

# 9. Instantly Feedback Loop

Instantly is the existing outreach platform and must remain integrated with the Lead Engine.

## 9.1 Sending approved leads

Support:

- Sending selected contacts to Instantly.
- Mapping company and person fields.
- Mapping custom variables.
- Assigning contacts to the selected campaign.
- Tracking synchronization status.
- Handling API failures and retries.

Exported campaigns should be created as paused campaigns where supported.

Dafina's approval remains mandatory before sending or activating a campaign.

## 9.2 Feedback collection

Collect available Instantly results:

- Delivered.
- Bounced.
- Replied.
- Campaign.
- Date.
- Associated email.
- Associated company and domain.

Write these results to the `send_event` table.

## 9.3 Learning from feedback

Use campaign outcomes to improve domain format knowledge.

- Delivered emails increase confidence in the corresponding format.
- Bounced emails mark the individual address as bad.
- Repeated evidence updates domain-level format statistics.
- Replied status can be stored as campaign feedback, but must not automatically prove that a different candidate address is valid.

A bounce must not automatically invalidate every address on the domain.

The next campaign may try another candidate when sufficient evidence supports it.

---

# 10. Search Interface and Lead Management

A search is a saved set of filters, not a new scraping job.

## 10.1 Search input

The interface should support the following fields.

| Field | Supported values |
|---|---|
| Region | Postcode list, Bundesland, Kreis, city, geographic radius |
| Industry | One or more stored industry profiles |
| Keywords | Positive and negative keywords |
| Company size | Employee or revenue bands, when available |
| Legal form | GmbH, UG, e.K., GbR, etc. |
| Roles | Ordered role list or all matching roles |
| Email quality | Verified only, or verified plus catch-all |
| Exclusions | Domains, companies, contacted leads, blocked lists |
| Automation providers | Include or exclude according to saved rules |

Example:

- Region: Oliver's postcode list for zone 30.
- Industry: IT services.
- Exclusion: own-software companies.
- Roles: Inhaber → Geschäftsführer → Vorstand.
- Email quality: verified only.
- Exclusions: existing Instantly contacts and `gesperrt-oliver.txt`.

## 10.2 Role selection

Support:

- Priority mode: the first matching role wins.
- All roles mode: all people matching selected roles are returned.

## 10.3 Exclusion management

Integrate:

- Instantly history.
- Existing contacted-company records.
- Blocked domains.
- Blocked company lists.
- `gesperrt-oliver.txt`.
- Automation-provider exclusions.
- Suppression lists.

Exclusions must be applied before export or outreach synchronization.

## 10.4 Dashboard

Display:

- Total indexed companies.
- Companies with websites.
- Companies with identified leaders.
- People by role.
- Publicly discovered emails.
- Generated email candidates.
- Verification status distribution.
- Catch-all domains.
- Monthly processing status.
- Discovery source distribution.
- AI usage and costs.
- Google Places API usage.
- Optional Dropcontact usage.
- Instantly synchronization and campaign feedback.

## 10.5 Company details

Each company page should display:

- Legal company name.
- Trading name.
- Legal form.
- Register number.
- Domain and website.
- Address.
- Postcode and city.
- Industry profiles.
- Discovery sources.
- Source evidence.
- All identified people.
- Roles and person status.
- Published email addresses.
- Generated email candidates.
- Verification results.
- Processing history.

## 10.6 Export

Support:

- Excel export using the team's existing layout.
- CSV export.
- Company-only exports.
- Contact exports.
- Filtered exports.
- Export of source and email-quality metadata where appropriate.

Maintain compatibility with the team's current workflow.

---

# 11. Database Design

Use one PostgreSQL database with PostGIS.

Every fact must retain its source and collection date.

## 11.1 Main tables

| Table | Purpose | Important fields |
|---|---|---|
| `company` | One record per company | `firma_uid`, legal name, legal form, register number, domain, address, postcode, size band |
| `source_record` | Raw records from every source | source, source ID, crawl date, raw JSON, `firma_uid` |
| `person` | Identified people | `firma_uid`, name, role, first seen, last seen, left flag |
| `profile_result` | Industry and automation classifications | `firma_uid`, profile, result, method, date |
| `domain_mail` | Domain mail configuration | MX host, provider, catch-all flag, learned format, confidence, last probe |
| `email` | Email candidates and results | person, address, status, method, last check |
| `send_event` | Instantly feedback | email, campaign, delivered, bounced, replied, date |
| `search` | Saved search filters | region, profiles, roles, quality, exclusions |
| `discovery_run` | Processing runs | source, status, started, completed, errors |
| `crawl_job` | Website crawling jobs | domain, URL, status, retries, crawl date |
| `suppression_list` | Excluded contacts and companies | email, domain, company, reason, date |

## 11.2 Database requirements

- Stable internal identifiers.
- Preserve `firma_uid`.
- Geographic indexing with PostGIS.
- Unique constraints where appropriate.
- Historical source records.
- Versioned classification profiles.
- Audit timestamps.
- Processing status tracking.
- Retry-safe jobs.
- Indexes for domain, postcode, company name, roles, and email status.

---

# 12. Reuse from Existing Code

The new platform should reuse valuable existing code and data without carrying over unnecessary architectural dependencies.

| Reuse | Existing source | Purpose |
|---|---|---|
| Impressum prompt and Chrome fallback | `ai_coldmailing-system/pipeline/sources/impressum.py` | Impressum extraction |
| Role groups and priorities | `pipeline/decision_maker.py` | Decision-maker filtering |
| Industry and automation rules | `AGENTS.md`, `pipeline/automation_klassifikation.py` | Industry classification |
| Postcode zones and blocked lists | `pipeline/zonen.py`, `laeufe/leadquellen/` | Region filters and exclusions |
| Permanent company identity | `daten/stamm.db` | Preserve `firma_uid` |
| Instantly integration | `pipeline/senders/instantly.py` and web interface | Outreach |
| Overture discovery | `companyscout-main/services/backend/app/discovery.py` | Company discovery |
| Polite website crawler | `companyscout-main/.../crawler.py` | Live-site fallback |
| Email format learning | `companyscout-main/.../email_suggestions.py` | Email generation |
| Historical Dropcontact results | Existing run folders | Email format learning |
| Historical company data | MailCom files and previous runs | Company coverage |

### Components not carried over

- Apify scraping chain.
- Dropcontact rounds for every person.
- Repeated paid discovery runs for every geographic zone.
- Hand-maintained zone folder lists as the primary discovery mechanism.

---

# 13. Cost Strategy

The primary objective is to keep total running costs substantially below the current workflow.

## 13.1 Expected cost structure

| Cost item | Lead Engine approach |
|---|---|
| Company discovery | Free Common Crawl, OSM, and Overture |
| Google Places | Targeted gap-filling only |
| Common Crawl processing | DuckDB + `warcio`, open source |
| OSM and Overture processing | Open-source packages |
| Impressum extraction | Rules and NLP first; Haiku only for difficult cases |
| Company matching | Splink, open source |
| Industry classification | Rules and sentence-transformers first |
| Email verification | Self-hosted Reacher |
| Email fallback | Optional Dropcontact for unresolved cases |
| Outreach | Existing Instantly plan |
| Infrastructure | One rented server |

The original planning estimate for the server is approximately €10–50 per month, depending on provider and resources. A server suitable for the full workload must be selected based on storage, memory, processing requirements, network access, and SMTP restrictions.

Google Places API pricing and free allowances must be checked against the current pricing model and applicable SKUs.

Claude Haiku and any optional Dropcontact requests must be logged individually so actual cost per usable contact can be calculated.

## 13.2 Cost tracking

Track:

- Server cost.
- Google Places API usage.
- Claude Haiku usage.
- Optional Dropcontact credits.
- Processing time.
- Cost per discovered company.
- Cost per usable contact.

Paid services must remain configurable and disabled unless explicitly needed and approved.

---

# 14. Implementation Roadmap

The project starts directly with implementation of the new architecture.

There is no preliminary phase requiring a comparison against the old system before development can begin.

Testing is performed continuously within each implementation phase. Historical datasets, including zone 30, may be used as functional test data, but the new platform does not depend on passing an old-versus-new comparison before progressing.

## Phase 1 – Infrastructure and Database

**Objective:** Build the foundation for the complete platform.

Tasks:

- Prepare the Linux server.
- Confirm reverse DNS and outgoing port 25 requirements with the provider.
- Install Docker and Docker Compose.
- Configure PostgreSQL and PostGIS.
- Configure Redis.
- Deploy Reacher as a Docker service.
- Set up FastAPI.
- Configure database migrations.
- Create the initial database schema.
- Configure logging and environment secrets.
- Set up persistent storage and backups.

**Acceptance criteria:**

- All core services start successfully.
- Database migrations work.
- Reacher is reachable from the application.
- Background workers can process and resume jobs.
- Database backups can be created and restored.

## Phase 2 – Historical Data Migration

**Objective:** Preserve existing data and prepare it for the new index.

Tasks:

- Import `stamm.db`.
- Preserve all `firma_uid` values.
- Import MailCom files.
- Import historical run folders.
- Import previous company and contact records.
- Import historical Dropcontact results.
- Normalize company domains and names.
- Map old company records to new database identifiers.
- Deduplicate imported records.
- Preserve source information and timestamps.

**Acceptance criteria:**

- Existing company history remains available.
- No existing `firma_uid` is unnecessarily replaced.
- Imported records have migration status and source information.
- Duplicate and ambiguous matches are handled safely.
- Original files remain untouched and backed up.

## Phase 3 – Company Discovery Index

**Objective:** Build the Germany-wide company discovery pipeline.

Tasks:

- Implement Common Crawl URL index querying with DuckDB.
- Read relevant Parquet index data efficiently.
- Identify German websites and relevant Impressum URLs.
- Retrieve archived pages through `warcio`.
- Implement OSM discovery with `osmium`.
- Implement Overture discovery with `overturemaps` and DuckDB.
- Normalize records from all sources.
- Integrate Google Places API as a configurable gap-filling source.
- Implement source tracking and resumable discovery jobs.

**Acceptance criteria:**

- All sources write into one common company candidate structure.
- Duplicate source records can be identified.
- Source provenance is preserved.
- Interrupted jobs can resume.
- Google Places requests are controlled and cost-tracked.

## Phase 4 – Impressum and Website Extraction

**Objective:** Extract company information and all relevant decision-makers.

Tasks:

- Implement archived Impressum retrieval.
- Implement live-site fallback using Scrapy.
- Implement Playwright fallback for JavaScript pages.
- Build rule-based Impressum parsing.
- Integrate spaCy German.
- Integrate libpostal.
- Reuse the existing Impressum prompt.
- Use Claude Haiku only for unresolved cases.
- Extract legal names, addresses, legal forms, register numbers, phones, and emails.
- Extract all relevant people and roles.
- Store source evidence and extraction dates.
- Implement person status and last-seen tracking.

**Acceptance criteria:**

- Extracted fields have traceable source information.
- Publicly found people are stored individually.
- Multiple leaders can be associated with one company.
- Uncertain extraction results are identified.
- AI fallback is not called unnecessarily.

## Phase 5 – Deduplication and Industry Classification

**Objective:** Create reliable company identities and industry profiles.

Tasks:

- Implement register-number matching.
- Implement normalized-domain matching.
- Implement name and postcode matching.
- Integrate Splink.
- Preserve `firma_uid`.
- Migrate IT and consultant industry profiles.
- Implement positive and negative keyword rules.
- Map OSM and Overture categories.
- Integrate sentence-transformers.
- Integrate Haiku for `unsure` cases only.
- Implement automation-provider classification.
- Store classification results by profile and version.

**Acceptance criteria:**

- Duplicate companies are merged using evidence-based matching.
- Ambiguous matches are not automatically merged.
- Existing company identities are preserved.
- Industry rules are configurable.
- Classification results are reusable and do not trigger repeated unnecessary AI calls.

## Phase 6 – Email Intelligence Engine

**Objective:** Generate and verify personal business emails.

Tasks:

- Import historical Dropcontact email results.
- Import available Instantly delivery and bounce history.
- Implement domain-level email format learning.
- Extract published personal addresses.
- Implement mail provider statistics.
- Implement name normalization.
- Generate candidate personal email addresses.
- Integrate Reacher.
- Implement MX and catch-all handling.
- Implement SMTP retry and greylisting handling.
- Enforce per-domain checking limits.
- Implement optional Dropcontact fallback.
- Store verification status and timestamps.
- Implement the 90-day verification freshness rule.

**Acceptance criteria:**

- Personal and generic addresses are separated.
- Public and generated addresses are distinguishable.
- Every candidate has a discovery or generation method.
- Catch-all addresses are never classified as confirmed individual mailboxes.
- Invalid, risky, unknown, and bounced states are handled correctly.
- Verification jobs can resume after failure.

## Phase 7 – Search Interface and Lead Management

**Objective:** Make the indexed data searchable and usable by the team.

Tasks:

- Build the search form.
- Implement geographic filters.
- Implement industry profiles and keywords.
- Implement company size and legal form filters where data exists.
- Implement role priority and all-roles modes.
- Implement email-quality filters.
- Implement exclusions and suppression lists.
- Integrate Instantly history.
- Implement saved searches.
- Build company and person detail pages.
- Implement dashboard metrics.
- Implement Excel export using the existing team layout.
- Implement CSV export.

**Acceptance criteria:**

- New searches query the index instead of starting a full scrape.
- Filters return consistent results.
- Exclusions are applied before export.
- Source and email status information are retained.
- Exported files match the expected team workflow.

## Phase 8 – Instantly Integration and Feedback

**Objective:** Connect approved leads to outreach and use results to improve the email engine.

Tasks:

- Reuse the existing Instantly integration.
- Implement contact field mapping.
- Implement campaign selection.
- Create paused campaigns where supported.
- Require Dafina's approval before activation or sending.
- Synchronize delivered, bounced, and replied events.
- Store events in `send_event`.
- Update domain format confidence from reliable delivery evidence.
- Mark bounced addresses as bad.
- Support alternative candidates where appropriate.

**Acceptance criteria:**

- Only approved contacts can be synchronized.
- Duplicate and suppressed contacts are excluded.
- Campaign synchronization errors are traceable.
- Instantly feedback is stored correctly.
- Feedback improves the email format records without incorrectly invalidating entire domains.

## Phase 9 – Monthly Automation and Production Readiness

**Objective:** Operate the platform reliably with one centralized monthly index.

Tasks:

- Schedule monthly Common Crawl updates.
- Schedule OSM and Overture refreshes.
- Detect new and changed domains.
- Process only new or changed records where possible.
- Refresh company and person information.
- Update classification where necessary.
- Refresh email checks before sending when older than 90 days.
- Implement monitoring and alerts.
- Implement retry and job recovery.
- Implement database backups.
- Monitor infrastructure and API usage.
- Track costs and processing quality.

**Acceptance criteria:**

- Monthly jobs run without requiring manual zone-by-zone scraping.
- Failed jobs can resume.
- Existing records and history are preserved.
- Monitoring exposes processing errors.
- Backups can be restored.
- Costs and quality metrics are visible.

---

# 15. Testing and Quality Assurance

Testing is part of every phase. It is not a preliminary comparison gate.

Use representative datasets, including existing historical records and zone 30, for functional validation.

### Required tests

| Component | Tests |
|---|---|
| Common Crawl | Index queries, Parquet reading, WARC retrieval, missing pages |
| OSM | Geographic filters, website extraction, category mapping |
| Overture | Place extraction, category mapping, deduplication |
| Google Places | API errors, field masks, usage and cost tracking |
| Impressum | German legal patterns, missing fields, multiple entities |
| NLP | Names, roles, addresses, umlauts, compound names |
| Splink | Exact matches, ambiguous matches, false merges |
| Industry | Positive/negative rules, unsure cases, AI classification |
| Email generation | Name variants, domain formats, duplicate candidates |
| Reacher | MX, SMTP, catch-all, greylisting, unknown results |
| Instantly | Delivered, bounced, replied, synchronization errors |
| Database | Migration, constraints, backups, restoration |
| Search | Filters, exclusions, saved searches, export consistency |

### Quality metrics

Track from the beginning:

- Number of discovered companies.
- Companies with websites.
- Companies with accessible Impressum pages.
- Companies with extracted legal details.
- Companies with identified decision-makers.
- Number of decision-makers per company.
- Percentage of decision-makers with personal email candidates.
- Public versus generated email distribution.
- Valid, catch-all, invalid, risky, unknown, and bounced email distribution.
- Company duplicate rate.
- Extraction success rate.
- Website crawling success rate.
- Average processing time.
- AI calls per company.
- Google Places requests.
- Cost per discovered company.
- Cost per usable contact.

Quality thresholds should be defined for individual modules and agreed before production activation. Do not treat a technical verification result as a guarantee of deliverability.

---

# 16. Privacy, Compliance, and Security

The system must account for GDPR and applicable German UWG requirements.

Implementation requirements:

- Collect only information necessary for the defined business purpose.
- Record the source and collection date for personal information.
- Respect applicable website crawling restrictions.
- Implement suppression lists.
- Support deletion and retention procedures.
- Restrict access to personal contact information.
- Store API keys and credentials securely.
- Maintain audit logs.
- Protect exported files.
- Apply appropriate access controls.
- Review legal requirements before using collected contacts for outreach.

The fact that an email address is publicly accessible does not automatically make it lawful to use for marketing.

Every sending workflow must remain subject to the team's approval process and applicable legal requirements.

---

# 17. Operational Rules

1. No Apify chain in the new architecture.
2. No Dropcontact request for every person.
3. No Google Places scraping for every zone.
4. No unnecessary AI calls for companies that rules can classify.
5. No generic inboxes in personal contact exports.
6. No automatic campaign activation or sending.
7. No deletion of historical company and contact data.
8. Preserve `firma_uid`.
9. Preserve source URLs, dates, and processing evidence.
10. Keep every job resumable and traceable.
11. Track paid API and AI usage.
12. Keep paid services configurable.
13. Run technical and data-quality tests continuously.
14. Build one Germany-wide index and use saved searches for geographic queries.

---

# 18. Final Expected Workflow

The completed platform should support the following end-to-end workflow:

**1. Monthly Discovery**

Common Crawl + OSM + Overture + Historical Data  
↓  
Google Places API only for identified gaps

**2. Company and Person Extraction**

Archived Impressum → Live Website Fallback → Rules → spaCy / libpostal → Claude Haiku when necessary

**3. Company Index**

Deduplication with Splink → Preserve `firma_uid` → Industry Classification → Monthly Refresh

**4. Email Intelligence**

Historical Data → Published Personal Emails → Provider Statistics → Candidate Generation → Reacher Verification → Optional Dropcontact Fallback

**5. Lead Search**

Region + Industry + Company Filters + Roles + Email Quality + Exclusions

**6. Lead Output**

Existing Excel Layout / CSV / Instantly Paused Campaign

**7. Continuous Learning**

Instantly Delivered / Bounced / Replied → Update Email History and Domain Format Knowledge

## Final Objective

Lead Engine will provide one centralized, continuously updated index of German companies, their relevant decision-makers, and their personal business email addresses.

The platform will minimize paid external services by prioritizing free data sources and open-source tools, while retaining optional paid fallbacks only where technically and economically justified.

A new geographic region or industry should be a database query, not a new paid scraping run.

The result should be a maintainable, scalable, and cost-efficient lead-generation platform that gradually replaces the old Apify and recurring Dropcontact workflows while preserving all valuable historical company, contact, and campaign data.
