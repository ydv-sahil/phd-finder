"""
PhD Finder - collectors for REAL, live AI PhD openings.

Sources (all public pages, fetched politely with an honest user agent):
  * jobs.ac.uk        - UK & international studentships (keyword search, PhD facet)
  * AcademicTransfer  - every Dutch university/institute (keyword search)
  * Varbi RSS         - Swedish universities (KTH, Uppsala, Stockholm, Lund, Umea, ...)
  * EURAXESS          - the European Commission's research-jobs portal (all of Europe:
                        Germany, Switzerland, Denmark, Norway, Finland, France, Austria, ...)

Nothing here is invented: every record is parsed from the original posting and links back to it.
Fields we cannot find in a posting are left empty and shown as "not stated".
"""
from __future__ import annotations

import html
import os
import json
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "phd.db"
UA = "PhDFinder/1.0 (personal job-alert tool; low volume)"

# ----------------------------------------------------------------------------- http

_host_lock = threading.Lock()
_host_last: dict[str, float] = {}
HOST_DELAY = {"euraxess.ec.europa.eu": 2.0}
DEFAULT_DELAY = 1.0


def _reserve_slot(host: str, delay: float):
    with _host_lock:
        slot = max(time.time(), _host_last.get(host, 0) + delay)
        _host_last[host] = slot
    if slot > time.time():
        time.sleep(slot - time.time())


def fetch(url: str, retries: int = 4) -> str | None:
    """Polite GET: one request per host every HOST_DELAY seconds; backs off when told to slow down (429/503)."""
    host = urllib.parse.urlparse(url).netloc
    delay = HOST_DELAY.get(host, DEFAULT_DELAY)
    for attempt in range(retries + 1):
        _reserve_slot(host, delay)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code in (404, 410, 403):
                return None
            if e.code in (429, 503):
                try:
                    pause = float(e.headers.get("Retry-After", "")) + 0.5
                except ValueError:
                    pause = 15.0 * (attempt + 1)
                pause = min(max(pause, 2.0), 120.0)
                with _host_lock:  # pause the whole host and permanently slow down a little
                    _host_last[host] = max(_host_last.get(host, 0), time.time() + pause)
                    HOST_DELAY[host] = min(HOST_DELAY.get(host, DEFAULT_DELAY) + 0.3, 6.0)
                    delay = HOST_DELAY[host]
                if attempt == 0:
                    log(f"{host} asked us to slow down - pausing {pause:.1f}s, now {delay:.1f}s between requests")
                continue
        except Exception:
            pass
        time.sleep(2 * (attempt + 1))
    return None


# ----------------------------------------------------------------------------- text helpers

def html_to_text(s: str) -> str:
    s = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>|</div>|</tr>|</dd>|</dt>", "\n", s)
    s = re.sub(r"(?i)<li[^>]*>", "\n• ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ")
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n\s*", "\n", s)
    s = re.sub(r"\n{2,}", "\n", s)
    return s.strip()


def clip(s: str | None, n: int) -> str:
    if not s:
        return ""
    s = s.strip()
    return s if len(s) <= n else s[: n].rsplit(" ", 1)[0] + " …"


MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_date(s: str | None) -> str | None:
    """Return ISO yyyy-mm-dd from many human formats, else None."""
    if not s:
        return None
    s = s.strip()
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?[\s.\-/]+([A-Za-z]{3,9})\.?[\s.\-/,]+(\d{4})", s)
    if m and m.group(2)[:3].lower() in MONTHS:
        return f"{int(m.group(3)):04d}-{MONTHS[m.group(2)[:3].lower()]:02d}-{int(m.group(1)):02d}"
    m = re.search(r"([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})", s)
    if m and m.group(1)[:3].lower() in MONTHS:
        return f"{int(m.group(3)):04d}-{MONTHS[m.group(1)[:3].lower()]:02d}-{int(m.group(2)):02d}"
    m = re.search(r"(\d{1,2})[./](\d{1,2})[./](\d{4})", s)
    if m:
        return f"{int(m.group(3)):04d}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return None


# ----------------------------------------------------------------------------- AI relevance

AI_TERMS = [
    (r"artificial intelligence|artificiell intelligens|künstliche intelligenz|intelligence artificielle", 3, "AI"),
    (r"machine[- ]learning|maskininlärning|maschinelles lernen|apprentissage automatique", 3, "Machine learning"),
    (r"deep[- ]learning|neural network|neurala nätverk|neuronale netze", 3, "Deep learning"),
    (r"reinforcement learning", 3, "Reinforcement learning"),
    (r"large language model|\bLLMs?\b|natural language processing|\bNLP\b|language technolog|computational linguistics", 3, "NLP / LLMs"),
    (r"computer vision|image analysis|datorseende|visual recognition|3d vision", 3, "Computer vision"),
    (r"generative (?:ai|model)|diffusion model|foundation model|transformer model|multimodal", 3, "Generative AI"),
    (r"robot learning|autonomous (?:system|robot|vehicle)|robotics|robotik", 2, "Robotics"),
    (r"explainable|trustworthy ai|responsible ai|ai safety|fairness in|interpretab", 2, "Trustworthy AI"),
    (r"federated learning|graph neural|probabilistic (?:machine )?learning|bayesian (?:deep|machine)|statistical learning|learning theory", 3, "ML theory"),
    (r"physics[- ]informed|scientific machine learning|ai for science|data[- ]driven model", 2, "AI for science"),
    (r"medical imag|clinical ai|ai in health|healthcare ai|digital health|bioinformatic", 1, "AI for health"),
    (r"\bAI\b|\bAI-", 2, "AI"),
    (r"data science|datavetenskap|big data", 1, "Data science"),
]
AI_RES = [(re.compile(p, re.I if "AI\\b" not in p else 0), w, tag) for p, w, tag in AI_TERMS]

NOT_PHD = re.compile(r"(?i)\b(post[- ]?doc|postdoctoral|post-doctoral|assistant professor|associate professor|"
                     r"full professor|lecturer|research fellow|research associate|technician|engineer \(|"
                     r"research assistant\b(?!.*phd)|tenure|professorship|data steward|manager|scientific programmer|"
                     r"forskare|biträdande lektor|universitetslektor|forskningsingenjör)")
IS_PHD = re.compile(r"(?i)\b(ph\.?\s?d|doctoral|doctorate|doktorand|promovend|predoctoral|pre-doctoral|"
                    r"stipendiat|doctoral researcher|early[- ]stage researcher|\bESR\b|\bDC\d*\b|studentship)")


MIN_AI_SCORE = 12   # below this a posting only mentions AI in passing
CORE_AI_SCORE = 25  # at/above: AI/ML is the core of the project


def ai_relevance(title: str, body: str) -> tuple[int, list[str]]:
    score, tags = 0, []
    for rx, w, tag in AI_RES:
        t_hit = bool(rx.search(title))
        b_hits = len(rx.findall(body[:12000]))
        if t_hit:
            score += w * 3
        score += min(b_hits, 4) * w
        if (t_hit or b_hits >= 2) and tag not in tags:
            tags.append(tag)
    if "AI" in tags and len(tags) > 1:
        tags.remove("AI")
        tags.append("AI")
    return score, tags[:5]


# ----------------------------------------------------------------------------- field extraction

TITLE_NAME = r"(?:Prof(?:essor)?\.?|Dr\.?|Associate Professor|Assistant Professor|Assoc\. Prof\.?|Univ\.-Prof\.)"
NAME = r"[A-ZÀ-ÖØ-Þ][\w\-'’À-ÿ]+(?:\s+(?:van der|van den|van|von|de|da|di|del|le|la|[A-ZÀ-ÖØ-Þ]\.)?\s*[A-ZÀ-ÖØ-Þ][\w\-'’À-ÿ]+){0,3}"
NAME_RE = re.compile(rf"{TITLE_NAME}\s+(?:dr\.?\s+|Dr\.?\s+)?({NAME})")
CONTACT_NAME_RE = re.compile(
    r"(?:[Cc]ontact(?:ing)?|[Ss]upervised by|[Ss]upervisors?(?: is| are|:)|[Ee]nquiries to|[Qq]uestions to|[Hh]andledare(?: är|:)?)"
    r"\s*:?\s+(?:the\s+|our\s+)?(?:(?:project leader|supervisor|PI|principal investigator|daily supervisor)\s*,?\s+)?"
    r"((?:Prof(?:essor)?\.?|Dr\.?|Associate Professor|Assistant Professor)\s+)?"
    rf"([A-ZÀ-ÖØ-Þ][a-zà-ÿ'’\-]+(?:\s+(?:van der|van den|van|von|de|da|di|del|le|[A-Z]\.)?\s*[A-ZÀ-ÖØ-Þ][a-zà-ÿ'’\-]+){{1,3}})"
    r"(?=\s*(?:,|\(|\.|via|at\b|by\b|on\b|\n|–|-|\(?[\w.+-]+@))")
SUP_CTX = re.compile(
    r"(?i)(supervis\w*|main supervisor|principal supervisor|principal investigator|\bPI\b|"
    r"project lead\w*|contact person|for (?:more|further) information|informal enquir\w*|"
    r"questions about the position|handledare|lead supervisor)")


def extract_supervisors(text: str, labeled: list[str] | None = None) -> tuple[list[str], str]:
    names: list[str] = []
    for n in labeled or []:
        n = n.strip(" :;,.")
        if n and n not in names and len(n) < 80:
            names.append(n)
    ctx_snips = []
    for m in SUP_CTX.finditer(text):
        start = max(0, m.start() - 40)
        snip = text[start: m.end() + 260].replace("\n", " ")
        found = NAME_RE.findall(snip)
        if found:
            ctx_snips.append(clip(snip, 300))
            for f in found:
                full = re.search(rf"{TITLE_NAME}\s+(?:dr\.?\s+)?{re.escape(f)}", snip)
                label = full.group(0) if full else f
                if label not in names and not re.search(r"(?i)university|institute|department|school", label):
                    names.append(label)
        if len(names) >= 4:
            break
    # untitled contact names: "please contact (the) Nevena Rankovic, n.rankovic@..." / "contact Jane Doe (j.doe@...)"
    for m in CONTACT_NAME_RE.finditer(text):
        label = (m.group(1) or "") + m.group(2)
        if (label not in names and not any(label in n or n in label for n in names)
                and not re.search(r"(?i)university|institute|department|school|office|team|faculty|hr\b|human|"
                                  r"secretar|recruit|support|centre|center|desk|division|group|lab\b|people|innovation|"
                                  r"admission|service|unit\b|staff|talent|career|hiring|jobs\b|international|graduate school", label)):
            names.append(label.strip())
            if not ctx_snips:
                ctx_snips.append(clip(text[max(0, m.start() - 40): m.end() + 120].replace("\n", " "), 300))
        if len(names) >= 4:
            break
    if not names:  # fallback: any titled name anywhere
        for m in NAME_RE.finditer(text[:15000]):
            label = m.group(0)
            if label not in names and not re.search(r"(?i)university|institute|department|degree|programme|program", label):
                names.append(label)
            if len(names) >= 3:
                break
    return names[:4], (ctx_snips[0] if ctx_snips else "")


SECTION_HEAD = re.compile(
    r"(?im)^\s*(?:•\s*)?(requirements?|eligibility(?: criteria)?|entry requirements|qualifications?|"
    r"admission requirements|your profile|candidate profile|profile|who (?:we are looking for|you are)|"
    r"what (?:we expect|you bring|do you bring)|we are looking for|job requirements|selection criteria|"
    r"specific requirements|required qualifications|person specification|desired skills|skills/qualifications|"
    r"applicant requirements|essential criteria|you have)\s*:?\s*$")
INLINE_REQ = re.compile(
    r"(?i)((?:candidates?|applicants?|you) (?:must|should|will) (?:have|hold|possess)[^\n]{20,400}|"
    r"(?:a |an )?(?:master'?s|msc|m\.sc|bachelor'?s|first[- ]class|2:1|upper second)[^\n]{0,300}(?:degree|equivalent)[^\n]{0,300})")


def extract_eligibility(text: str) -> str:
    m = SECTION_HEAD.search(text)
    if m:
        chunk = text[m.end(): m.end() + 1400]
        stop = re.search(r"(?im)^\s*(how to apply|application|we offer|what we offer|our offer|benefits|"
                         r"conditions of employment|terms of employment|salary|about us|about the|contact|"
                         r"additional information|where to apply|offer description)\b", chunk)
        if stop and stop.start() > 120:
            chunk = chunk[: stop.start()]
        return clip(chunk, 1100)
    m = INLINE_REQ.search(text)
    return clip(m.group(0), 700) if m else ""


SAL_RE = re.compile(
    # (?:[^.\n]|\.(?=\d)) lets "€ 47.000" (European thousands separator) pass without ending the sentence
    r"(?i)((?:[^.\n]|\.(?=\d)){0,160}(?:salary|stipend|remunerat|gross|per month|per annum|p\.a\.|monthly|yearly|annual|"
    r"tax[- ]free|tv-l|e ?13|lönen|lön)(?:[^.\n]|\.(?=\d)){0,220})")
MONEY_RE = re.compile(r"(?i)(€|eur\b|euro|£|gbp|chf|sek|kr\b|dkk|nok|usd|\$|tv-l|e ?13|p\d\b|scale)")


def extract_salary_text(text: str) -> str:
    best = ""
    for m in SAL_RE.finditer(text):
        s = m.group(1).strip()
        if MONEY_RE.search(s) and re.search(r"\d", s):
            return clip(s, 320)
        if not best and len(s) > 25:
            best = s
    return clip(best, 320)


RESTRICT_RE = re.compile(
    r"(?i)(uk (?:students|applicants|nationals) only|home (?:students|applicants|fee status) only|"
    r"only (?:available|open) to (?:uk|home|eu)|eligible for home fee|must (?:be|have) (?:a )?(?:uk|eu) (?:citizen|national)|"
    r"eu/eea nationals only|restricted to (?:uk|home|eu)|not (?:open|available) to international)")
OPEN_RE = re.compile(r"(?i)(international (?:students|applicants|candidates)(?: are)? (?:welcome|eligible|encouraged)|"
                     r"open to (?:all nationalities|international|applicants of any nationality|all applicants)|"
                     r"regardless of nationality|international fee)")
MASTERS_RE = re.compile(r"(?i)(master'?s?(?: degree)?|m\.?sc|\bMSc\b|second[- ]cycle|240 (?:higher education )?credits|"
                        r"diplom|master of science)")


def international_status(text: str, funding_for: str | None = None) -> tuple[str, str]:
    if funding_for:
        f = funding_for.lower()
        if "international" in f:
            return "open", f"Funding for: {funding_for}"
        if "uk students" in f or "eu students" in f:
            return "restricted", f"Funding for: {funding_for}"
    m = RESTRICT_RE.search(text)
    if m:
        return "restricted", clip(m.group(0), 160)
    m = OPEN_RE.search(text)
    if m:
        return "open", clip(m.group(0), 160)
    return "unknown", ""


EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
SKIP_EMAIL = re.compile(r"(?i)noreply|no-reply|jobs\.ac\.uk|academictransfer|euraxess|varbi|webmaster|privacy|gdpr|dpo@|cookie")


def extract_contact(text: str) -> str:
    for m in EMAIL_RE.finditer(text):
        e = m.group(0).rstrip(".")
        if not SKIP_EMAIL.search(e):
            return e
    return ""


# ----------------------------------------------------------------------------- record

def make_record(**kw) -> dict:
    text = kw.pop("text", "") or ""
    title = kw.get("title", "")
    score, tags = ai_relevance(title, text)
    sups, sup_ctx = extract_supervisors(text, kw.pop("labeled_supervisors", None))
    intl, intl_note = international_status(text, kw.pop("funding_for", None))
    elig = kw.pop("eligibility", None) or extract_eligibility(text)
    sal = kw.pop("salary_text", None) or extract_salary_text(text)
    rec = {
        "id": kw["id"], "source": kw["source"], "url": kw["url"], "title": clip(title, 300),
        "org": kw.get("org", ""), "dept": kw.get("dept", ""), "city": kw.get("city", ""),
        "country": kw.get("country", ""), "deadline": kw.get("deadline"), "posted": kw.get("posted"),
        "salary_text": sal, "salary_min": kw.get("salary_min"), "salary_max": kw.get("salary_max"),
        "salary_currency": kw.get("salary_currency"), "salary_period": kw.get("salary_period"),
        "supervisors": json.dumps(sups), "supervisor_context": sup_ctx,
        "eligibility": elig, "masters_required": 1 if MASTERS_RE.search(elig or "") else 0,
        "intl": intl, "intl_note": intl_note,
        "description": clip(kw.get("description") or text, 2200),
        "ai_score": score, "ai_tags": json.dumps(tags),
        "contact": extract_contact(text),
        "kind": kw.get("kind", "phd"),
    }
    return rec


STRONG_PHD = re.compile(r"(?i)\b(ph\.?\s?d|doctoral (?:candidate|student|researcher|position|fellow)|doctorate|doktorand|"
                        r"promovend|stipendiat|early[- ]stage researcher|doctoral network|\bDC\d*\b|studentship)")
INTERN_RE = re.compile(r"(?i)\b(internships?|intern\b|trainee(?:ship)?|summer (?:research|school|student)|"
                       r"master'?s? thesis|thesis (?:project|student|position)|visiting student|student assistant|"
                       r"student research(?:er)? position|praktikum|stage de (?:master|recherche)|research initiation)")
PREDOC_RE = re.compile(r"(?i)\b(research assistant|junior researcher|junior research|research engineer|"
                       r"project (?:associate|assistant)|research grant(?:ee)?|research scholarship|research fellowship \(?bi|"
                       r"bolsa|\bBI\b|non-phd|without (?:a )?phd|pre-?doc(?:toral)? (?:researcher|fellow|research|position)|"
                       r"predoctoral young investigator|research staff with a university degree|young investigator|"
                       r"research associate|research software engineer|ai engineer|machine learning engineer)")
SENIOR_RE = re.compile(r"(?i)\b(post[- ]?doc|postdoctoral|assistant professor|associate professor|full professor|"
                       r"professorship|lecturer|tenure|group leader|head of|director|senior (?:researcher|scientist)|"
                       r"principal (?:investigator|scientist)|team lead)")


def classify_kind(title: str, hint: str = "") -> str | None:
    """phd | predoc (research assistant / pre-doctoral job) | internship | None (senior or unclear)."""
    if SENIOR_RE.search(title):
        return None
    if STRONG_PHD.search(title) or re.search(r"(?i)contrat(?:o)? predoctoral|predoctoral contract", title):
        return "phd"
    if INTERN_RE.search(title) or re.search(r"Master Positions|Bachelor Positions", hint):
        return "internship"
    if PREDOC_RE.search(title) and ("First Stage" in hint or "Other Profession" in hint or not hint):
        return "predoc"
    if "PhD Positions" in hint or IS_PHD.search(title):
        return "phd"
    if "First Stage" in hint and re.search(r"(?i)researcher|scientist|engineer|assistant|fellow", title):
        return "predoc"
    return None


def is_ai_phd(rec: dict, require_phd_text: str = "") -> bool:
    if NOT_PHD.search(rec["title"]) and not IS_PHD.search(rec["title"]):
        return False
    if require_phd_text and not IS_PHD.search(rec["title"] + " " + require_phd_text):
        return False
    return rec["ai_score"] >= MIN_AI_SCORE


# ----------------------------------------------------------------------------- database

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, source TEXT, url TEXT, title TEXT, org TEXT, dept TEXT, city TEXT, country TEXT,
  deadline TEXT, posted TEXT, salary_text TEXT, salary_min REAL, salary_max REAL, salary_currency TEXT,
  salary_period TEXT, supervisors TEXT, supervisor_context TEXT, eligibility TEXT, masters_required INTEGER,
  intl TEXT, intl_note TEXT, description TEXT, ai_score INTEGER, ai_tags TEXT,
  first_seen TEXT, last_seen TEXT, contact TEXT, kind TEXT DEFAULT 'phd'
);
CREATE TABLE IF NOT EXISTS seen (id TEXT PRIMARY KEY, checked TEXT);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


def db() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    cols = {r[1] for r in con.execute("PRAGMA table_info(jobs)")}
    if "contact" not in cols:
        con.execute("ALTER TABLE jobs ADD COLUMN contact TEXT")
    if "kind" not in cols:
        con.execute("ALTER TABLE jobs ADD COLUMN kind TEXT DEFAULT 'phd'")
    return con


def meta_get(con, key, default=None):
    r = con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def meta_set(con, key, value):
    con.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (key, str(value)))
    con.commit()


_write_lock = threading.Lock()


def save(rec: dict):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _write_lock:
        con = db()
        old = con.execute("SELECT first_seen FROM jobs WHERE id=?", (rec["id"],)).fetchone()
        rec = dict(rec, first_seen=old[0] if old else now, last_seen=now)
        cols = ",".join(rec)
        con.execute(f"INSERT OR REPLACE INTO jobs({cols}) VALUES({','.join('?' * len(rec))})", list(rec.values()))
        con.commit()
        con.close()


def mark_seen(ids: list[str]):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _write_lock:
        con = db()
        con.executemany("INSERT OR REPLACE INTO seen(id,checked) VALUES(?,?)", [(i, now) for i in ids])
        con.commit()
        con.close()


def already_seen(con, id_: str, max_age_days: int = 6) -> bool:
    r = con.execute("SELECT checked FROM seen WHERE id=?", (id_,)).fetchone()
    if not r:
        return False
    return datetime.fromisoformat(r[0]) > datetime.now(timezone.utc) - timedelta(days=max_age_days)


# ----------------------------------------------------------------------------- progress

PROGRESS = {"running": False, "stage": "", "done": 0, "total": 0, "found": 0, "log": []}


def log(msg: str):
    stamp = datetime.now().strftime("%H:%M:%S")
    PROGRESS["log"] = (PROGRESS["log"] + [f"{stamp} {msg}"])[-60:]
    print(f"[{stamp}] {msg}", flush=True)


# ----------------------------------------------------------------------------- source: jobs.ac.uk

JAC_QUERIES = ["machine learning", "artificial intelligence", "deep learning", "computer vision",
               "natural language processing", "reinforcement learning", "robotics", "large language models"]


def jac_detail(url: str) -> dict | None:
    page = fetch(url)
    if not page:
        return None
    m = re.search(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S)
    ld = {}
    if m:
        try:
            ld = json.loads(m.group(1))
        except Exception:
            ld = {}
    text = html_to_text(page)

    def field(label):
        mm = re.search(rf"\n{label}:\s*\n\s*([^\n]+)", text)
        return mm.group(1).strip() if mm else ""

    org = (ld.get("hiringOrganization") or {}).get("name", "")
    dept = ((ld.get("hiringOrganization") or {}).get("department") or {}).get("name", "")
    locs = ld.get("jobLocation") or []
    addr = (locs[0] if isinstance(locs, list) and locs else locs or {}).get("address", {}) if locs else {}
    desc_html = ld.get("description", "")
    desc = html_to_text(desc_html) if desc_html else text
    funding_amt = field("Funding amount")
    rec = make_record(
        id="jac:" + re.search(r"/job/([A-Z0-9]+)", url).group(1), source="jobs.ac.uk", url=url,
        title=html.unescape(ld.get("title", "")) or field("Title"), org=org, dept=dept,
        city=addr.get("addressLocality", "") or field("Location"),
        country=addr.get("addressCountry", "") or "United Kingdom",
        deadline=parse_date(ld.get("validThrough")) or parse_date(field("Closes")),
        posted=parse_date(ld.get("datePosted")) or parse_date(field("Placed On")),
        salary_text=(f"Funding amount: {funding_amt}" if funding_amt and "not specified" not in funding_amt.lower()
                     else None),
        funding_for=field("Funding for"), text=desc, description=desc,
    )
    return rec


def collect_jobs_ac_uk(max_pages: int = 3):
    PROGRESS["stage"] = "jobs.ac.uk (UK)"
    links: dict[str, str] = {}
    for q in JAC_QUERIES:
        for p in range(max_pages):
            url = ("https://www.jobs.ac.uk/search/?keywords=" + urllib.parse.quote_plus(q) +
                   f"&jobTypeFacet%5B0%5D=phds&pageSize=25&startIndex={1 + 25 * p}&sortOrder=1")
            page = fetch(url)
            if not page:
                break
            found = re.findall(r'href="(/job/([A-Z0-9]+)/[^"]*)"', page)
            for path, jid in found:
                links.setdefault(jid, "https://www.jobs.ac.uk" + html.unescape(path))
            if len(set(j for _, j in found)) < 25:
                break
    log(f"jobs.ac.uk: {len(links)} candidate studentships")
    _run_details("jac", links, jac_detail)


# ----------------------------------------------------------------------------- source: AcademicTransfer (NL)

AT_QUERIES = ["phd machine learning", "phd artificial intelligence", "phd deep learning", "phd computer vision",
              "phd natural language processing", "phd reinforcement learning", "phd robotics", "phd AI"]


def at_detail(url: str) -> dict | None:
    page = fetch(url)
    if not page:
        return None
    ld = None
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            d = json.loads(m.group(1))
        except Exception:
            continue
        if isinstance(d, dict):
            if d.get("@type") == "JobPosting":
                ld = d
            elif isinstance(d.get("mainEntity"), dict) and d["mainEntity"].get("@type") == "JobPosting":
                ld = d["mainEntity"]
    if not ld:
        return None
    desc = html_to_text(ld.get("description", ""))
    full = html_to_text(page)
    req = ""
    for key in ("qualifications", "experienceRequirements", "skills"):
        if ld.get(key):
            req = html_to_text(str(ld[key]))
            break
    sal = ld.get("baseSalary") or {}
    val = sal.get("value") or {}
    smin, smax = val.get("minValue"), val.get("maxValue")
    sal_text = None
    if smin or smax:
        sal_text = f"{sal.get('currency', 'EUR')} {smin:,.0f}–{smax:,.0f} gross per {str(val.get('unitText', 'month')).lower()} (from posting)"
    addr = (ld.get("jobLocation") or {}).get("address", {})
    jid = re.search(r"/jobs/(\d+)/", url).group(1)
    rec = make_record(
        id="at:" + jid, source="AcademicTransfer", url=url, title=html.unescape(ld.get("title", "")),
        org=(ld.get("hiringOrganization") or {}).get("name", ""), city=addr.get("addressLocality", ""),
        country="Netherlands", deadline=parse_date(ld.get("validThrough")), posted=parse_date(ld.get("datePosted")),
        salary_text=sal_text, salary_min=smin, salary_max=smax, salary_currency=sal.get("currency"),
        salary_period=str(val.get("unitText", "")).lower() or None,
        eligibility=clip(req, 1100) if req else extract_eligibility(full),
        text=desc + "\n" + req + "\n" + full.split("Employer information")[0][-8000:], description=desc,
    )
    return rec


def collect_academictransfer(max_pages: int = 3):
    PROGRESS["stage"] = "AcademicTransfer (Netherlands)"
    links: dict[str, str] = {}
    for q in AT_QUERIES:
        for p in range(1, max_pages + 1):
            page = fetch(f"https://www.academictransfer.com/en/jobs/?q={urllib.parse.quote_plus(q)}&page={p}")
            if not page:
                break
            found = re.findall(r'"(/en/jobs/(\d+)/[^"]+/)"', page)
            for path, jid in found:
                # title slug pre-filter: skip obvious non-PhD roles to save requests
                if re.search(r"postdoc|professor|lecturer|engineer|manager|developer|assistant-professor|"
                             r"fellow|technician|researcher-in-|research-associate", path) and not re.search(r"phd|doctoral|promovend", path):
                    continue
                links.setdefault(jid, "https://www.academictransfer.com" + path)
            if len(set(j for _, j in found)) < 10:
                break
    log(f"AcademicTransfer: {len(links)} candidate postings")
    _run_details("at", links, at_detail)


# ----------------------------------------------------------------------------- source: Varbi (Sweden)

VARBI = {
    "kth": "KTH Royal Institute of Technology", "uu": "Uppsala University", "su": "Stockholm University",
    "lu": "Lund University", "umu": "Umeå University", "ltu": "Luleå University of Technology",
    "kau": "Karlstad University", "miun": "Mid Sweden University", "hh": "Halmstad University",
}
SV_AI = re.compile(r"(?i)\bAI\b|AI-|maskininlärning|artificiell|neural|datorseende|robot|språkteknologi|"
                   r"machine learning|deep learning|data science|datadriven|computer vision|autonom|lärande")
SV_PHD = re.compile(r"(?i)doktorand|doctoral|phd|forskarstuderande")


def varbi_detail(url: str, org: str) -> dict | None:
    page = fetch(url)
    if not page:
        return None
    text = html_to_text(page)
    t = re.search(r"<title>(.*?)</title>", page, re.S)
    title = html.unescape(t.group(1)).split("|")[0].strip() if t else ""
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
    if h1:
        title = html_to_text(h1.group(1)) or title

    def field(label):
        mm = re.search(rf"\n{label}\s*\n\s*([^\n]+)", text)
        return mm.group(1).strip() if mm else ""

    body_start = text.find(title[:40]) if title else 0
    body = text[max(0, body_start):]
    cut = body.find("Last application date")
    body_main = body[:cut] if cut > 0 else body
    jid = re.search(r"jobID:(\d+)", url).group(1)
    rec = make_record(
        id=f"varbi:{jid}", source="Varbi (Sweden)", url=url, title=title, org=org,
        city=field("City"), country="Sweden",
        deadline=parse_date(field("Last application date")),
        salary_text=(field("Salary") + " (Swedish doctoral salary ladder)") if field("Salary") else None,
        text=body_main, description=body_main,
    )
    return rec


def collect_varbi():
    PROGRESS["stage"] = "Swedish universities (Varbi)"
    links: dict[str, tuple] = {}
    for host, org in VARBI.items():
        feed = fetch(f"https://{host}.varbi.com/en/what:rssfeed/")
        if not feed:
            continue
        try:
            root = ET.fromstring(feed.encode("utf-8"))
        except ET.ParseError:
            continue
        for it in root.iter("item"):
            title = it.findtext("title") or ""
            desc = it.findtext("description") or ""
            link = it.findtext("link") or ""
            if SV_PHD.search(title) and SV_AI.search(title + " " + desc[:3000]):
                m = re.search(r"jobID:(\d+)", link)
                if m:
                    links[m.group(1)] = (link, org)
    log(f"Varbi (Sweden): {len(links)} candidate doctoral posts")
    _run_details("varbi", {k: v for k, v in links.items()}, lambda v: varbi_detail(*v), key_is_tuple=True)


# ----------------------------------------------------------------------------- source: EURAXESS (all Europe)

def euraxess_detail(jid: int) -> dict | None:
    url = f"https://euraxess.ec.europa.eu/jobs/{jid}"
    page = fetch(url)
    if not page or "Job Information" not in page:
        return None
    text = html_to_text(page)
    i = text.find("Job offer")
    text = text[i:] if i >= 0 else text

    def field(label, src=text):
        mm = re.search(rf"\n{re.escape(label)}\s*\n([^\n]+)", src)
        return mm.group(1).strip() if mm else ""

    mm = re.search(r"Posted on:[^\n]*\n([^\n]+)", text)  # the <h1> is just "Job offer"
    title = mm.group(1).strip() if mm else ""
    profile = field("Researcher Profile")
    positions = field("Positions")
    fieldname = field("Research Field")
    od = text.find("\nOffer Description")
    desc_end = text.find("\nWhere to apply")
    desc = text[od + 18: desc_end if desc_end > od else od + 6000] if od >= 0 else ""
    rq = text.find("\nRequirements")
    ai_ = text.find("\nAdditional Information")
    reqs = text[rq + 13: ai_ if ai_ > rq else rq + 2000] if rq >= 0 else ""
    addl = text[ai_: ai_ + 2500] if ai_ >= 0 else ""
    labeled = []
    for lab in ("Supervisor", "Co-Supervisor", "Main supervisor", "Thesis supervisor"):
        v = field(lab)
        if v and len(v) < 80:
            labeled.append(v)
    rec = make_record(
        id=f"eur:{jid}", source="EURAXESS", url=url, title=title,
        org=field("Organisation/Company"), city=field("City"), country=field("Country"),
        dept=field("Department"),
        deadline=parse_date(field("Application Deadline")),
        posted=parse_date(re.search(r"Posted on:\s*([^\n]+)", text).group(1)) if re.search(r"Posted on:", text) else None,
        eligibility=_eur_eligibility(reqs, desc),
        salary_text=extract_salary_text(desc + "\n" + addl) or None,
        labeled_supervisors=labeled,
        text=f"{fieldname}\n{desc}\n{reqs}\n{addl}", description=desc,
    )
    rec["_phd_hint"] = f"{profile} {positions}"
    return rec


def _eur_eligibility(reqs: str, desc: str) -> str | None:
    parts = []
    edu = re.search(r"Education Level\n([^\n]+)", reqs)
    if edu:
        parts.append(f"Education level: {edu.group(1).strip()}")
    spec = re.search(r"(?s)Specific Requirements\n(.*?)(?:\nInternal Application form|\nAdditional Information|$)", reqs)
    if spec and spec.group(1).strip():
        parts.append(clip(spec.group(1), 900))
    else:
        from_desc = extract_eligibility(desc)
        if from_desc:
            parts.append(from_desc)
    langs = re.search(r"Languages\n([^\n]+)\nLevel\n([^\n]+)", reqs)
    if langs:
        parts.append(f"Language: {langs.group(1).strip().title()} ({langs.group(2).strip().lower()})")
    return "\n".join(parts) or None


EURAXESS_HISTORY = 6500   # ~4 weeks of EURAXESS offers (~230 new ids/day)


def collect_euraxess(backfill: int = 700):
    PROGRESS["stage"] = "EURAXESS (all of Europe)"
    page = fetch("https://euraxess.ec.europa.eu/jobs/search")
    if not page:
        log("EURAXESS: listing unavailable, skipped")
        return
    ids = [int(x) for x in re.findall(r'href="/jobs/(\d+)"', page)]
    if not ids:
        return
    newest = max(ids)
    con = db()
    last = int(meta_get(con, "euraxess_last_id", 0) or 0)
    oldest = int(meta_get(con, "euraxess_oldest_id", 0) or 0)
    con.close()
    # (a) everything posted since the last run (small overlap catches late edits)
    start = max(last - 20, newest - backfill) if last else newest - backfill
    todo = list(range(newest, start, -1))
    # (b) plus a slice of older offers each run, until ~4 weeks (EURAXESS_HISTORY ids) are covered
    oldest = oldest or start + 1
    floor = newest - EURAXESS_HISTORY
    if last and oldest > floor:  # first run: newest offers only, backlog comes in later runs
        older = list(range(oldest - 1, max(floor, oldest - 1 - backfill), -1))
        todo += older
    log(f"EURAXESS: scanning {len(todo)} offers (new since last run + older backlog)")
    PROGRESS["total"] += len(todo)
    lock = threading.Lock()

    def work(jid):
        try:
            rec = euraxess_detail(jid)
            if rec:
                hint = rec.pop("_phd_hint", "")
                kind = classify_kind(rec["title"], hint)
                # "Education level: PhD or equivalent" means the job needs a PhD already (postdoc level), not a PhD position
                if kind and re.search(r"Education level: PhD", rec.get("eligibility") or "") and not STRONG_PHD.search(rec["title"]):
                    kind = None
                if kind and rec["ai_score"] >= MIN_AI_SCORE:
                    rec["kind"] = kind
                    save(rec)
                    with lock:
                        PROGRESS["found"] += 1
        finally:
            with lock:
                PROGRESS["done"] += 1

    scanned_min = newest
    for jid in todo:  # sequential on purpose: EURAXESS rate-limits parallel clients
        work(jid)
        scanned_min = min(scanned_min, jid)
        if jid % 50 == 0:  # checkpoint so an interrupted run resumes where it stopped
            con = db()
            meta_set(con, "euraxess_oldest_id", min(scanned_min, oldest))
            con.close()
    con = db()
    meta_set(con, "euraxess_last_id", newest)
    meta_set(con, "euraxess_oldest_id", min(scanned_min, oldest))
    con.close()


# ----------------------------------------------------------------------------- shared detail runner

def _run_details(prefix: str, links: dict, detail_fn, key_is_tuple=False):
    con = db()
    todo = {k: v for k, v in links.items() if not already_seen(con, f"{prefix}:{k}")}
    con.close()
    PROGRESS["total"] += len(todo)
    checked = []
    for k, v in todo.items():
        try:
            rec = detail_fn(v)
            if rec:
                rec.pop("_phd_hint", None)
                if is_ai_phd(rec):
                    save(rec)
                    PROGRESS["found"] += 1
                checked.append(f"{prefix}:{k}")  # only remember pages we could actually read
            else:
                failed = PROGRESS.setdefault("failed", 0)
                PROGRESS["failed"] = failed + 1
        except Exception as e:  # one bad page must never stop the run
            log(f"{prefix}:{k} parse error: {e}")
        PROGRESS["done"] += 1
    mark_seen(checked)


# ----------------------------------------------------------------------------- orchestration

def refresh_all(euraxess_backfill: int = 700):
    if PROGRESS["running"]:
        return False
    lock = BASE / "refresh.lock"
    if lock.exists() and time.time() - lock.stat().st_mtime < 3 * 3600:
        log("Another update is already running (refresh.lock) - skipped")
        return False
    lock.write_text(str(os.getpid()))
    PROGRESS.update(running=True, done=0, total=0, found=0, failed=0, stage="starting")
    log("Refresh started")
    t0 = time.time()
    try:
        for fn in (collect_jobs_ac_uk, collect_academictransfer, collect_varbi):
            try:
                fn()
            except Exception as e:
                log(f"{fn.__name__} failed: {e}")
        try:  # worldwide boards and university portals (Asia, Americas, Middle East, Oceania, more Europe)
            import global_sources
            global_sources.collect_all()
        except Exception as e:
            log(f"global sources failed: {e}")
        try:
            collect_euraxess(euraxess_backfill)
        except Exception as e:
            log(f"collect_euraxess failed: {e}")
        con = db()
        # forget postings whose deadline passed more than 30 days ago
        con.execute("DELETE FROM jobs WHERE deadline IS NOT NULL AND deadline < ?",
                    ((date.today() - timedelta(days=30)).isoformat(),))
        con.commit()
        meta_set(con, "last_refresh", datetime.now(timezone.utc).isoformat(timespec="seconds"))
        n = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        con.close()
        log(f"Refresh finished in {int(time.time() - t0)}s - {PROGRESS['found']} AI PhD postings updated, {n} in database")
    finally:
        PROGRESS.update(running=False, stage="idle")
        lock.unlink(missing_ok=True)
    return True


if __name__ == "__main__":
    import sys
    refresh_all(int(sys.argv[1]) if len(sys.argv) > 1 else 700)
