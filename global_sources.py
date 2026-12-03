"""
Worldwide sources for PhD Finder (added on top of the European collectors in scraper.py).

Every source here was checked to allow automated reading (sites that block bots are skipped):
  * Madgex job boards (RSS search feeds + schema.org JobPosting on each job page):
      Nature Careers, Science Careers, Times Higher Education Unijobs (global incl. Asia,
      Middle East, Australia), Chronicle of Higher Education and Inside Higher Ed (USA)
  * SAP SuccessFactors university career sites (RSS with full text):
      National University of Singapore, EPFL (Switzerland), University of Helsinki (Finland)
  * Workday university career sites (public JSON API):
      Aalto University (Finland), University of British Columbia (Canada)
  * ETH Zurich job portal (HTML)

Only PhD, pre-doc / research-assistant and internship posts with a clear AI/ML focus are kept;
faculty, postdoc and staff jobs are dropped by scraper.classify_kind().
"""
from __future__ import annotations

import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from scraper import (MIN_AI_SCORE, PROGRESS, SENIOR_RE, UA, already_seen, classify_kind, clip, db, fetch,
                     html_to_text, log, make_record, mark_seen, parse_date, save)

ISO2 = {
    "AE": "United Arab Emirates", "AR": "Argentina", "AT": "Austria", "AU": "Australia", "BD": "Bangladesh", "BE": "Belgium",
    "BG": "Bulgaria", "BR": "Brazil", "CA": "Canada", "CH": "Switzerland", "CL": "Chile", "CN": "China", "CY": "Cyprus",
    "CZ": "Czechia", "DE": "Germany", "DK": "Denmark", "EE": "Estonia", "EG": "Egypt", "ES": "Spain", "FI": "Finland",
    "FR": "France", "GB": "United Kingdom", "UK": "United Kingdom", "GR": "Greece", "HK": "Hong Kong", "HR": "Croatia",
    "HU": "Hungary", "ID": "Indonesia", "IE": "Ireland", "IL": "Israel", "IN": "India", "IS": "Iceland", "IT": "Italy",
    "JP": "Japan", "KR": "South Korea", "KZ": "Kazakhstan", "LT": "Lithuania", "LU": "Luxembourg", "LV": "Latvia",
    "MO": "Macau", "MT": "Malta", "MX": "Mexico", "MY": "Malaysia", "NL": "Netherlands", "NO": "Norway", "NZ": "New Zealand",
    "PH": "Philippines", "PK": "Pakistan", "PL": "Poland", "PT": "Portugal", "QA": "Qatar", "RO": "Romania", "RS": "Serbia",
    "SA": "Saudi Arabia", "SE": "Sweden", "SG": "Singapore", "SI": "Slovenia", "SK": "Slovakia", "TH": "Thailand",
    "TR": "Türkiye", "TW": "Taiwan", "US": "United States", "VN": "Vietnam", "ZA": "South Africa", "OM": "Oman",
    "KW": "Kuwait", "BH": "Bahrain", "JO": "Jordan", "MA": "Morocco",
}
COUNTRY_WORDS = {v.lower(): v for v in ISO2.values()}
COUNTRY_WORDS.update({"usa": "United States", "united states of america": "United States", "uk": "United Kingdom",
                      "korea": "South Korea", "republic of korea": "South Korea", "hong kong sar": "Hong Kong",
                      "uae": "United Arab Emirates", "the netherlands": "Netherlands", "turkey": "Türkiye"})


def country_name(code_or_name: str | None) -> str:
    if not code_or_name:
        return ""
    s = code_or_name.strip()
    if len(s) == 2 and s.upper() in ISO2:
        return ISO2[s.upper()]
    return COUNTRY_WORDS.get(s.lower(), s)


DEADLINE_RE = re.compile(
    r"(?i)(?:deadline|closing date|closes on|apply by|applications? (?:must|should) be (?:submitted|received) (?:by|before)|"
    r"application period ends?|last (?:date|day) (?:for|to|of) (?:applications?|apply)|review of applications (?:begins|starts))"
    r"[^\n.]{0,90}")


def deadline_from_text(text: str) -> str | None:
    for m in DEADLINE_RE.finditer(text):
        d = parse_date(m.group(0))
        if d:
            return d
    return None


def keep(rec: dict | None) -> bool:
    if rec and not rec.get("country"):  # e.g. "University of Luxembourg" with no address country
        hay = f"{rec.get('org', '')} {rec.get('city', '')}".lower()
        rec["country"] = next((v for k, v in COUNTRY_WORDS.items() if len(k) > 3 and k in hay), "")
    return bool(rec and rec.get("kind") and rec["ai_score"] >= MIN_AI_SCORE)


def run_items(prefix: str, items: dict, detail_fn) -> None:
    """Fetch/parse each new item once (re-checked after 6 days) and save the AI PhD / pre-doc / internship ones."""
    con = db()
    todo = {k: v for k, v in items.items() if not already_seen(con, f"{prefix}:{k}")}
    con.close()
    PROGRESS["total"] += len(todo)
    checked = []
    for k, v in todo.items():
        try:
            rec = detail_fn(v)
            if rec is not None:
                checked.append(f"{prefix}:{k}")
            if keep(rec):
                save(rec)
                PROGRESS["found"] += 1
        except Exception as e:  # one odd page must never stop the run
            log(f"{prefix}:{k} parse error: {e}")
        PROGRESS["done"] += 1
    mark_seen(checked)


def jsonld_jobposting(page: str) -> dict | None:
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            d = json.loads(m.group(1))
        except Exception:
            continue
        for x in (d if isinstance(d, list) else [d]):
            if isinstance(x, dict):
                if x.get("@type") == "JobPosting":
                    return x
                if isinstance(x.get("mainEntity"), dict) and x["mainEntity"].get("@type") == "JobPosting":
                    return x["mainEntity"]
    return None


def kind_for(title: str, employment: str = "") -> str | None:
    if re.search(r"(?i)intern", employment or "") and not SENIOR_RE.search(title):
        return "internship"
    return classify_kind(title, "")


# ----------------------------------------------------------------------------- Madgex boards (RSS + JSON-LD)

MADGEX = [  # (source name, base URL, pages per query)
    ("Nature Careers", "https://www.nature.com/naturecareers", 2),
    ("Science Careers", "https://jobs.sciencecareers.org", 2),
    ("THE Unijobs", "https://www.timeshighereducation.com/unijobs", 2),
    ("Chronicle Jobs", "https://jobs.chronicle.com", 1),
    ("Inside Higher Ed", "https://careers.insidehighered.com", 1),
]
MADGEX_QUERIES = ["phd machine learning", "phd artificial intelligence", "doctoral deep learning", "phd computer vision",
                  "phd natural language processing", "phd robotics", "research assistant machine learning",
                  "internship machine learning", "phd scholarship artificial intelligence"]


def madgex_detail(item: tuple) -> dict | None:
    source, url, rss_title, rss_desc = item
    page = fetch(url)
    if not page:
        return None
    ld = jsonld_jobposting(page)
    if not ld:
        return None
    title = html.unescape(ld.get("title") or rss_title)
    org = (ld.get("hiringOrganization") or {}).get("name", "") if isinstance(ld.get("hiringOrganization"), dict) else ""
    locs = ld.get("jobLocation") or []
    loc = (locs[0] if isinstance(locs, list) and locs else locs) or {}
    addr = loc.get("address", {}) if isinstance(loc, dict) else {}
    desc = html_to_text(ld.get("description", "")) or html_to_text(page)
    # Madgex RSS descriptions start with the advertised salary: "monthly salary: 22K-25K: Org: summary"
    cut = rss_desc.find(": " + org) if org else -1
    sal_hint = rss_desc[:cut].strip() if cut > 0 else rss_desc.split(": ", 1)[0].strip()
    if not re.search(r"\d", sal_hint) or len(sal_hint) > 160:
        sal_hint = ""
    jid = re.search(r"/(?:job|listing)/(\d+)", url).group(1)
    rec = make_record(
        id=f"mg:{jid}:{source[:3].lower()}", source=source, url=url,
        title=title, org=org, city=addr.get("addressLocality", ""), country=country_name(addr.get("addressCountry")),
        deadline=parse_date(ld.get("validThrough")) or deadline_from_text(desc), posted=parse_date(ld.get("datePosted")),
        salary_text=sal_hint or None, text=desc, description=desc, kind=kind_for(title, str(ld.get("employmentType", ""))),
    )
    if not rec["deadline"] or (ld.get("validThrough") or "")[:4] > "2028":  # far-future "valid until" = open until filled
        rec["deadline"] = deadline_from_text(desc)
    return rec


def collect_madgex() -> None:
    for source, base, pages in MADGEX:
        PROGRESS["stage"] = source
        items: dict[str, tuple] = {}
        for q in MADGEX_QUERIES:
            for p in range(1, pages + 1):
                feed = fetch(f"{base}/jobsrss/?keywords={urllib.parse.quote_plus(q)}&page={p}")
                if not feed or "<rss" not in feed[:500]:
                    break
                try:
                    root = ET.fromstring(feed.encode("utf-8"))
                except ET.ParseError:
                    break
                got = 0
                for it in root.iter("item"):
                    link = (it.findtext("link") or "").split("?")[0]
                    m = re.search(r"/(?:job|listing)/(\d+)", link)
                    if not m:
                        continue
                    got += 1
                    full = html.unescape(it.findtext("title") or "")
                    title = full.split(": ", 1)[1] if ": " in full else full
                    if not kind_for(title):           # faculty / postdoc / staff → skip without visiting
                        continue
                    desc = html.unescape(re.sub("<[^>]+>", " ", it.findtext("description") or ""))
                    items.setdefault(m.group(1), (source, link, title, re.sub(r"\s+", " ", desc).strip()))
                if got < 20:
                    break
        log(f"{source}: {len(items)} candidate PhD / pre-doc / internship posts")
        run_items(f"mg-{source[:3].lower()}", items, madgex_detail)


# ----------------------------------------------------------------------------- SAP SuccessFactors (RSS)

SUCCESSFACTORS = [  # (source name, host, organisation, default country)
    ("NUS Careers", "careers.nus.edu.sg", "National University of Singapore", "Singapore"),
    ("EPFL Careers", "careers.epfl.ch", "EPFL", "Switzerland"),
    ("University of Helsinki", "jobs.helsinki.fi", "University of Helsinki", "Finland"),
]
SF_QUERIES = ["machine learning", "artificial intelligence", "doctoral", "PhD", "research assistant", "deep learning"]


def collect_successfactors() -> None:
    for source, host, org, default_country in SUCCESSFACTORS:
        PROGRESS["stage"] = source
        recs: dict[str, dict] = {}
        for q in SF_QUERIES:
            feed = fetch(f"https://{host}/services/rss/job/?locale=en_GB&keywords={urllib.parse.quote(q)}")
            if not feed or "<rss" not in feed[:500]:
                continue
            try:
                root = ET.fromstring(feed.encode("utf-8"))
            except ET.ParseError:
                continue
            for it in root.iter("item"):
                link = (it.findtext("link") or "").split("?")[0]
                m = re.search(r"/(\d{6,})/?$", link)
                full = html.unescape(it.findtext("title") or "")
                if not m or m.group(1) in recs:
                    continue
                lm = re.match(r"(.*)\s+\(([^()]*?),?\s*([A-Z]{2})\)\s*$", full)
                title, place, cc = (lm.group(1), lm.group(2), lm.group(3)) if lm else (full, "", "")
                kind = kind_for(title)
                if not kind:
                    continue
                text = html_to_text(it.findtext("description") or "")
                rec = make_record(
                    id=f"sf:{host.split('.')[1]}:{m.group(1)}", source=source, url=link, title=title, org=org,
                    city=place.split(",")[-1].strip() if place else "", country=country_name(cc) or default_country,
                    deadline=deadline_from_text(text), posted=parse_date(it.findtext("pubDate")),
                    text=text, description=text, kind=kind,
                )
                recs[m.group(1)] = rec
        con = db()
        fresh = {k: r for k, r in recs.items() if not already_seen(con, r["id"])}
        con.close()
        saved = 0
        for r in fresh.values():
            if keep(r):
                save(r)
                saved += 1
        mark_seen([r["id"] for r in fresh.values()])
        PROGRESS["found"] += saved
        log(f"{source}: {len(recs)} candidate posts, {saved} AI posts saved")


# ----------------------------------------------------------------------------- Workday (JSON API)

WORKDAY = [  # (source name, host, tenant, site, organisation, default country)
    ("Aalto University", "aalto.wd3.myworkdayjobs.com", "aalto", "aalto", "Aalto University", "Finland"),
    ("UBC Careers", "ubc.wd10.myworkdayjobs.com", "ubc", "ubcstaffjobs", "University of British Columbia", "Canada"),
    ("UBC Careers", "ubc.wd10.myworkdayjobs.com", "ubc", "ubcfacultyjobs", "University of British Columbia", "Canada"),
]
WD_QUERIES = ["doctoral", "PhD", "machine learning", "artificial intelligence", "research assistant"]


def _get_json(url: str) -> dict | None:
    for attempt in range(3):
        time.sleep(1.0 + 4 * attempt)  # polite pacing; back off after a 429
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", "Accept-Language": "en-US"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503):
                return None
        except Exception:
            pass
    return None


def _post_json(url: str, body: dict) -> dict | None:
    time.sleep(1.0)
    try:
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except Exception:
        return None


def workday_detail(item: tuple) -> dict | None:
    source, host, tenant, site, org, default_country, path = item
    data = _get_json(f"https://{host}/wday/cxs/{tenant}/{site}{path}")
    if not data:
        return None
    info = data.get("jobPostingInfo", {})
    title = info.get("title", "")
    text = html_to_text(info.get("jobDescription", ""))
    country = info.get("country")
    country = country.get("descriptor") if isinstance(country, dict) else country
    return make_record(
        id=f"wd:{tenant}:{info.get('jobReqId') or path.rsplit('_', 1)[-1]}", source=source,
        url=info.get("externalUrl") or f"https://{host}/{site}{path}", title=title, org=org,
        city=(info.get("location") or "").split(",")[0], country=country_name(country) or default_country,
        deadline=parse_date(info.get("endDate")) or deadline_from_text(text), posted=parse_date(info.get("startDate")),
        text=text, description=text, kind=kind_for(title, info.get("timeType", "")),
    )


def collect_workday() -> None:
    for source, host, tenant, site, org, country in WORKDAY:
        PROGRESS["stage"] = source
        items: dict[str, tuple] = {}
        for q in WD_QUERIES:
            d = _post_json(f"https://{host}/wday/cxs/{tenant}/{site}/jobs",
                           {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": q})
            for j in (d or {}).get("jobPostings", []):
                path = j.get("externalPath", "")
                if path and kind_for(j.get("title", "")):
                    items.setdefault(path, (source, host, tenant, site, org, country, path))
        log(f"{source} ({site}): {len(items)} candidate posts")
        run_items(f"wd-{tenant}", items, workday_detail)


# ----------------------------------------------------------------------------- ETH Zurich (HTML)

def eth_detail(path: str) -> dict | None:
    url = "https://jobs.ethz.ch" + path
    page = fetch(url)
    if not page:
        return None
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
    title = html_to_text(h1.group(1)) if h1 else ""
    text = html_to_text(page)
    i = text.find(title[:40]) if title else -1
    body = text[i:] if i >= 0 else text
    body = body.split("About ETH Zürich")[0] if "About ETH Zürich" in body else body
    return make_record(id="eth:" + path.rsplit("_", 1)[-1], source="ETH Zurich Jobs", url=url, title=title,
                       org="ETH Zurich", city="Zurich", country="Switzerland", deadline=deadline_from_text(body),
                       text=body, description=body, kind=kind_for(title))


def collect_eth() -> None:
    PROGRESS["stage"] = "ETH Zurich"
    page = fetch("https://jobs.ethz.ch/?lang=en")
    if not page:
        return
    items = {}
    for path, t in re.findall(r'<a[^>]+href="(/job/view/[^"]+)"[^>]*>(.*?)</a>', page, re.S):
        title = re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", " ", t))).strip()
        if kind_for(title):
            items.setdefault(path, path)
    log(f"ETH Zurich: {len(items)} candidate PhD / pre-doc posts")
    run_items("eth", items, eth_detail)


# ----------------------------------------------------------------------------- all

def collect_all() -> None:
    for fn in (collect_madgex, collect_successfactors, collect_workday, collect_eth):
        try:
            fn()
        except Exception as e:
            log(f"{fn.__name__} failed: {e}")
