# PhD Finder: live AI PhD openings + where to apply

It collects **real, current** AI / machine-learning PhD openings from official job portals, pulls out the key details, and helps you decide where to apply.

## Online version (updates itself every day)

GitHub Actions (`.github/workflows/update.yml`) runs every day at 07:00 India time:
1. it restores the database from the previous run (GitHub Actions cache),
2. collects new openings from all sources (`build_site.py` → `scraper.py`),
3. builds a static copy of the site in `site/` and publishes it on GitHub Pages.

Open the repository's **Actions** tab and press **Run workflow** to update immediately. A small keep-alive step stops GitHub from switching off the daily schedule after 60 quiet days.
**Password lock.** Every data file of the online copy (openings, pay, guides, roadmap) is encrypted with AES-256 using a key derived from your password (PBKDF2-SHA256, 200,000 rounds). The page shows a lock screen and decrypts inside your browser; the password is never sent anywhere. Set the password as the repository secret `SITE_PASSWORD` (Settings → Secrets and variables → Actions). The build refuses to publish if it's missing. To change the password, update the secret and run the workflow again. The 🔒 button forgets the password on that device.

Your profile, saved positions and roadmap ticks are stored in your browser only and are never uploaded.

## Run it on your own computer

A local version with a live server (and a **↻ Refresh now** button).

Double-click **`start_phd_finder.bat`** (or run `python app.py`). Your browser opens at <http://localhost:8765>.
Keep the black window open while you use it. Nothing to install: it only needs Python 3.

While the app is running it refreshes itself every 12 hours. The **↻ Refresh now** button updates immediately.
The first full update takes about 25–35 minutes because the European Commission's portal must be read slowly. Results appear while it runs.

**Daily updates even when the app is closed:** double-click `install_daily_update.bat` once. It adds a Windows scheduled task that runs `update_now.bat` every day at 09:00.

## What each tab does

| Tab | What you get |
|---|---|
| **My roadmap** | Your personal plan from now to an autumn-2028 PhD start: "do now" countdowns, a timeline with a tick-off checklist per phase (saved in your browser), the four biggest levers, the external-thesis shortcut, backup routes and do/don't rules. Edit `static/roadmap.json` to change it. |
| **Openings** | Every posting has a **✨ For you** panel: your fit score for that country (from your profile) plus personal next steps: timing against your M.Tech end date, which professor to email, how your grades will be read, and what to attach. Sort by "best fit for you". Each AI PhD position with university, department, city/country, deadline (days left), **pay** (from the posting where stated, plus the country's official scale, converted to ₹/month at today's ECB rate), **professor/supervisor** (named in the posting) and contact email, **eligibility** text, full project description, and a link to the original advert. Filters: country, topic (CV, NLP/LLMs, RL, robotics…), deadline, core-AI only, international-funding only, pay stated, master's-not-required. |
| **Where to go** | 28 countries in Europe, North America, Asia, the Middle East and Oceania, ranked by *your* weights (research exposure, pay, environment, career/visa, ease of entry) and filterable by region. Verified 2026 pay figures with source links, tuition, duration, entry requirement, post-PhD visa, main AI hubs. |
| **My chances** | Enter your profile once (saved in your browser only, never published). Add your M.Tech CGPA, papers and research as they improve: every score and every "For you" panel updates instantly. It's a heuristic, not a probability. |
| **Internships & pre-docs** | Research internships and pre-doc jobs, each marked by whether M.Tech students can apply, plus live research-assistant and internship posts from EURAXESS. |
| **Programmes & deadlines** | 31 yearly calls and scholarships: ELLIS, IMPRS-IS, CLS, ETH AI Center, EPFL EDIC, ISTA, US/Canada programmes, Mila, MSCA, WASP, DAAD, Inria, Italian National PhD in AI, FWO, Research Ireland, MBZUAI, KAUST, NUS/A*STAR, HKPFS, MEXT, GKS, KAIST, CSC, TIGP, Weizmann, Australian RTP and Auckland, plus a 12-month plan. |
| **My tracker** | Star positions and track status (emailed professor → applied → interview → offer) with notes. |

## Where the data comes from (15 live sources, checked daily)

| Source | Covers |
|---|---|
| [jobs.ac.uk](https://www.jobs.ac.uk) | UK studentships + international posts (shows whether funding covers **international** students) |
| [EURAXESS](https://euraxess.ec.europa.eu) (European Commission) | All of Europe + some worldwide hosts |
| [AcademicTransfer](https://www.academictransfer.com) | Every Dutch university, with the exact salary range |
| Varbi feeds | KTH, Uppsala, Stockholm, Lund, Umeå, Luleå, Karlstad, Mid Sweden, Halmstad |
| [Nature Careers](https://www.nature.com/naturecareers), [Science Careers](https://jobs.sciencecareers.org), [THE Unijobs](https://www.timeshighereducation.com/unijobs) | Worldwide: China, Hong Kong, Singapore, Middle East, Australia, Europe, Americas |
| [Chronicle Jobs](https://jobs.chronicle.com), [Inside Higher Ed](https://careers.insidehighered.com) | USA (and US campuses abroad) |
| ETH Zurich, EPFL | Switzerland |
| NUS | Singapore |
| University of Helsinki, Aalto University | Finland |
| University of British Columbia | Canada |

Sites that block automated reading (FindAPhD, AcademicPositions, ScholarshipDB, SEEK, AcademicJobs) are deliberately not used.
The same job posted on several boards is shown once.

The app only keeps PhD-level posts whose title or text is clearly about AI/ML. Fields are extracted automatically. If something isn't in the advert (for example the supervisor's name), the card says "not named" and never guesses. **Always confirm on the original posting before applying.**

The USA, Canada, Asia, the Middle East and Oceania mostly don't advertise PhD "positions": you apply to a programme, a scholarship or a supervisor. They're covered in *Where to go* and *Programmes & deadlines*.

## Files

- `app.py`: local web server and 12-hour auto-refresh
- `scraper.py`: collectors, AI-relevance filter and field extraction
- `static/`: the web interface, `countries.json` (pay/visa facts with sources, checked 3 Dec 2026) and `programs.json`
- `phd.db`: the collected openings (SQLite). Delete it to start fresh.
