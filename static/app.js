/* PhD Finder front-end. Plain JS, no build step. */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
function load(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } }
function store(k, v) { localStorage.setItem(k, JSON.stringify(v)); }

const PROFILE_KEY = "phd_profile_v2";
const state = { jobs: [], countries: [], programs: null, interns: null, roadmap: null, rates: {}, ratesDate: null,
  tags: new Set(), saved: load("phd_saved", {}), done: load("phd_roadmap", {}), fits: {}, profile: null };

/* ---------------------------------------------------------------- flags & countries */
const FLAGS = { "United Kingdom": "🇬🇧", Netherlands: "🇳🇱", Sweden: "🇸🇪", Germany: "🇩🇪", Switzerland: "🇨🇭", Denmark: "🇩🇰", Norway: "🇳🇴",
  Finland: "🇫🇮", France: "🇫🇷", Spain: "🇪🇸", Italy: "🇮🇹", Austria: "🇦🇹", Belgium: "🇧🇪", Ireland: "🇮🇪", Portugal: "🇵🇹", Poland: "🇵🇱",
  "Czech Republic": "🇨🇿", Czechia: "🇨🇿", Luxembourg: "🇱🇺", Estonia: "🇪🇪", Greece: "🇬🇷", Slovenia: "🇸🇮", Hungary: "🇭🇺", Iceland: "🇮🇸",
  Cyprus: "🇨🇾", Croatia: "🇭🇷", Lithuania: "🇱🇹", Latvia: "🇱🇻", Slovakia: "🇸🇰", Romania: "🇷🇴", Bulgaria: "🇧🇬", Israel: "🇮🇱", Turkey: "🇹🇷", Türkiye: "🇹🇷",
  "United States": "🇺🇸", Canada: "🇨🇦", Australia: "🇦🇺", Singapore: "🇸🇬", Japan: "🇯🇵", China: "🇨🇳", "Hong Kong": "🇭🇰", Malta: "🇲🇹", Serbia: "🇷🇸",
  "South Korea": "🇰🇷", Korea: "🇰🇷", "Korea, Republic of": "🇰🇷", Taiwan: "🇹🇼", "United Arab Emirates": "🇦🇪", "UAE (MBZUAI)": "🇦🇪",
  "Saudi Arabia": "🇸🇦", "Saudi Arabia (KAUST)": "🇸🇦", "New Zealand": "🇳🇿", India: "🇮🇳", Qatar: "🇶🇦", "Hong Kong SAR": "🇭🇰" };
const flag = (c) => FLAGS[c] || "🌍";
const COUNTRY_ALIASES = { UK: "United Kingdom", GB: "United Kingdom", England: "United Kingdom", Scotland: "United Kingdom", Wales: "United Kingdom", NL: "Netherlands", "The Netherlands": "Netherlands" };
const normCountry = (c) => COUNTRY_ALIASES[c?.trim()] || (c || "").trim() || "Unknown";
// posting country -> chances-model code
const COUNTRY_CODE = { Germany: "DE", Netherlands: "NL", Switzerland: "CH", Sweden: "SE", Denmark: "DK", Norway: "NO", Finland: "FI",
  "United Kingdom": "GB", France: "FR", Italy: "IT", Spain: "ES", Belgium: "BE", Ireland: "IE", Luxembourg: "LU", Austria: "ATU",
  "United States": "US2", Canada: "CA", Australia: "AU", "New Zealand": "NZ", Singapore: "SG", "Hong Kong": "HK", Japan: "JP",
  "South Korea": "KR", China: "CN", Taiwan: "TW", "United Arab Emirates": "AE", "Saudi Arabia": "SA", Israel: "IL" };
// salaried PhD jobs at these (European) sources are normally open to any nationality
const EU_EMPLOYMENT = new Set(["EURAXESS", "AcademicTransfer", "Varbi (Sweden)", "ETH Zurich Jobs", "EPFL Careers", "University of Helsinki", "Aalto University"]);
const GRADE_HEAVY = new Set(["DE", "ATU", "CH", "NL", "SE", "DK", "NO", "FI", "BE", "LU", "FR", "EU"]);

/* ---------------------------------------------------------------- money */
function toINR(amount, cur) { const r = state.rates; if (!amount || !cur || !r.INR || !r[cur]) return null; return amount * (r.INR / r[cur]); }
function fmtINR(x) {
  if (x == null) return "";
  if (x >= 1e5) return "₹" + (x / 1e5).toLocaleString("en-IN", { maximumFractionDigits: 2 }) + " lakh";
  return "₹" + Math.round(x).toLocaleString("en-IN");
}
function countryRef(name) { return state.countries.find((c) => c.name === name); }
function monthlyINRRange(low, high, cur, period) {
  const div = period === "year" ? 12 : 1;
  const a = toINR(low / div, cur), b = toINR(high / div, cur);
  if (a == null) return "";
  return a === b || !b ? `${fmtINR(a)}/month` : `${fmtINR(a)} – ${fmtINR(b)}/month`;
}
function payScore(j) {
  const r = state.rates;
  if (j.salary_min && j.salary_currency && r[j.salary_currency]) return (j.salary_max || j.salary_min) / r[j.salary_currency] / (j.salary_period === "year" ? 12 : 1);
  const c = countryRef(j.country);
  if (c && r[c.pay.currency]) return c.pay.high / r[c.pay.currency] / 12 * 0.9;
  return 0;
}

/* ---------------------------------------------------------------- dates */
const today = () => { const d = new Date(); d.setHours(0, 0, 0, 0); return d; };
const parseISO = (iso) => new Date(iso + "T00:00:00");
function daysLeft(iso) { if (!iso) return null; return Math.round((parseISO(iso) - today()) / 864e5); }
function fmtDate(iso) { if (!iso) return ""; return parseISO(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }); }
const fmtMonth = (d) => d.toLocaleDateString("en-GB", { month: "short", year: "numeric" });
const addMonths = (d, n) => { const x = new Date(d); x.setMonth(x.getMonth() + n); return x; };
function ago(iso) {
  if (!iso) return "not yet";
  const m = Math.round((Date.now() - new Date(iso)) / 6e4);
  if (m < 60) return `${m} min ago`; if (m < 1440) return `${Math.round(m / 60)} h ago`; return `${Math.round(m / 1440)} days ago`;
}
const daysWord = (d) => d === 0 ? "today" : d === 1 ? "1 day left" : `${d} days left`;

/* ---------------------------------------------------------------- small UI helpers */
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.classList.add("show"); clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove("show"), 1800); }
function countUp(el, to) {
  if (!el) return;
  const from = +el.dataset.v || 0; el.dataset.v = to;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches || from === to) { el.textContent = to; return; }
  const t0 = performance.now(), dur = 900;
  const step = (t) => { const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3); el.textContent = Math.round(from + (to - from) * e); if (k < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
}
function moveInk() {
  const a = $(".tab.active"), ink = $("#tabInk"); if (!a || !ink) return;
  ink.style.left = a.offsetLeft + "px"; ink.style.width = a.offsetWidth + "px";
}
const reveal = (i) => `reveal" style="--i:${Math.min(i, 10)}`;

/* ---------------------------------------------------------------- mode: local server or static (GitHub Pages) */
let STATIC = false;            // true on the hosted (GitHub Pages) copy
let SITE = { encrypted: false, iter: 200000 };
let PASSWORD = null;
async function detectMode() {
  try {  // the hosted site ships data/site.json; the local server answers it with {"local": true}
    const r = await fetch(`data/site.json?v=${Date.now()}`, { cache: "no-store" });
    const j = r.ok ? await r.json() : { local: true };
    STATIC = !j.local; if (STATIC) SITE = j;
  } catch { STATIC = false; }
  document.body.classList.toggle("static", STATIC);
}

/* ---------- decryption (OpenSSL "enc -aes-256-ctr -pbkdf2 -md sha256" format) ---------- */
async function decryptBin(buf, password) {
  const bytes = new Uint8Array(buf);
  if (new TextDecoder().decode(bytes.slice(0, 8)) !== "Salted__") throw new Error("bad format");
  const salt = bytes.slice(8, 16), ct = bytes.slice(16);
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2", false, ["deriveBits"]);
  const bits = new Uint8Array(await crypto.subtle.deriveBits({ name: "PBKDF2", salt, iterations: SITE.iter, hash: "SHA-256" }, base, 384));
  const key = await crypto.subtle.importKey("raw", bits.slice(0, 32), "AES-CTR", false, ["decrypt"]);
  const pt = await crypto.subtle.decrypt({ name: "AES-CTR", counter: bits.slice(32, 48), length: 128 }, key, ct);
  return JSON.parse(new TextDecoder().decode(pt));   // a wrong password gives garbage → JSON error
}
const LIVE = new Set(["jobs", "status", "rates"]);
async function getData(name) {
  if (!STATIC) return fetch(LIVE.has(name) ? `/api/${name}` : `${name}.json`).then((r) => r.json());
  const v = `?v=${Math.floor(Date.now() / 6e4)}`;
  if (!SITE.encrypted) return fetch(`data/${name}.json${v}`).then((r) => r.json());
  const buf = await fetch(`data/${name}.bin${v}`).then((r) => { if (!r.ok) throw new Error("missing " + name); return r.arrayBuffer(); });
  return decryptBin(buf, PASSWORD);
}

/* ---------- lock screen ---------- */
const PW_KEY = "phd_site_pw";
async function tryPassword(pw) {
  try { PASSWORD = pw; await getData("status"); return true; } catch { PASSWORD = null; return false; }
}
async function unlock() {
  if (!STATIC || !SITE.encrypted) return;
  $("#lockBtn").hidden = false;
  const remembered = localStorage.getItem(PW_KEY) || sessionStorage.getItem(PW_KEY);
  if (remembered && await tryPassword(remembered)) return;
  localStorage.removeItem(PW_KEY);
  document.body.classList.add("locked");
  $("#lock").hidden = false; $("#pw").focus();
  await new Promise((resolve) => {
    $("#lockForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = $("#lockForm button"); btn.disabled = true; btn.textContent = "Unlocking…"; $("#lockErr").textContent = "";
      const pw = $("#pw").value;
      if (await tryPassword(pw)) {
        ($("#pwRemember").checked ? localStorage : sessionStorage).setItem(PW_KEY, pw);
        $("#lock").classList.add("open");
        setTimeout(() => { $("#lock").hidden = true; document.body.classList.remove("locked"); }, 450);
        resolve();
      } else {
        $("#lockErr").textContent = "Wrong password. Try again.";
        const card = $(".lock-card"); card.classList.remove("shake"); void card.offsetWidth; card.classList.add("shake");
        btn.disabled = false; btn.textContent = "🔓 Unlock"; $("#pw").select();
      }
    });
  });
}

/* ---------------------------------------------------------------- loading */
async function loadAll() {
  const [jobs, countries, programs, interns, roadmap, rates] = await Promise.all([
    getData("jobs"), getData("countries"), getData("programs"), getData("internships"), getData("roadmap"),
    getData("rates").catch(() => ({ rates: {} })),
  ]);
  state.jobs = jobs.map((j) => ({ ...j, country: normCountry(j.country) }));
  state.countries = countries.countries; state.countryNote = countries.note;
  state.programs = programs; state.interns = interns; state.roadmap = roadmap;
  state.rates = rates.rates || {}; state.ratesDate = rates.date;
  readProfile();
  buildFilters(); renderJobs(); renderRoadmap(); renderInterns(); renderCountries(); renderChances(); renderPrograms(); renderTracker(); renderStats();
  moveInk();
}
async function reloadJobs() {
  const jobs = await getData("jobs");
  state.jobs = jobs.map((j) => ({ ...j, country: normCountry(j.country) }));
  buildFilters(); renderJobs(); renderInterns(); renderStats();
}
async function pollStatus() {
  if (STATIC) {  // hosted copy: updated once a day by GitHub Actions, nothing to poll
    $("#refreshBtn").hidden = true;
    try {
      const s = await getData("status");
      $("#statusText").textContent = `${s.count} posts · updated ${ago(s.last_refresh)} · updates daily automatically`;
    } catch { $("#statusText").textContent = "Data file missing. The first automatic update may still be running."; }
    return;
  }
  try {
    const s = await fetch("/api/status").then((r) => r.json());
    const bar = $("#bar"), btn = $("#refreshBtn");
    $("#status").classList.toggle("running", s.running);
    if (s.running) {
      bar.hidden = false; btn.disabled = true;
      $("#barFill").style.width = s.total ? Math.min(100, (100 * s.done) / s.total) + "%" : "5%";
      $("#statusText").textContent = `Updating ${s.stage}… ${s.done}/${s.total} checked · ${s.found} found`;
      state.wasRunning = true;
    } else {
      bar.hidden = true; btn.disabled = false;
      $("#statusText").textContent = `${s.count} posts · updated ${ago(s.last_refresh)} · auto every ${s.next_auto_hours} h`;
      if (state.wasRunning) { state.wasRunning = false; reloadJobs(); toast("✨ Openings updated"); }
    }
    if (s.running && Date.now() - (state.lastReload || 0) > 30000) { state.lastReload = Date.now(); reloadJobs(); }
  } catch { $("#statusText").textContent = "Server not reachable. Is app.py running?"; }
  setTimeout(pollStatus, 3000);
}

/* ---------------------------------------------------------------- profile & fit model */
const CH = [
  { code: "AU", name: "Australia", m: "soft", wg: .25, wr: .5, wl: .25, d: .40, note: "Find a supervisor first. A 4-year B.Tech with a research thesis or publication is often accepted." },
  { code: "FI", name: "Finland", m: "hard", wg: .35, wr: .4, wl: .25, d: .42, note: "Fewer applicants than NL/CH; FCAI and Aalto calls are friendly to internationals." },
  { code: "DE", name: "Germany", m: "hard", wg: .4, wr: .35, wl: .25, d: .45, note: "Largest number of funded posts. Project fit and your master's thesis topic matter most." },
  { code: "NO", name: "Norway", m: "hard", wg: .4, wr: .35, wl: .25, d: .45, note: "Strict master's requirement (often with good grades), but fewer applicants." },
  { code: "SE", name: "Sweden", m: "hard", wg: .35, wr: .4, wl: .25, d: .5, note: "The law requires second-cycle (master's) credits. WASP posts get many applicants." },
  { code: "DK", name: "Denmark", m: "hard", wg: .35, wr: .4, wl: .25, d: .52, note: "3-year PhDs. Bachelor-only applicants need a 4+4 scheme, which is rare for internationals." },
  { code: "US2", name: "USA (other funded programmes)", m: "none", wg: .25, wr: .4, wl: .35, d: .5, note: "Many strong R1 universities admit with a good degree plus some research. Apply to 8–12." },
  { code: "GB", name: "United Kingdom", m: "soft", wg: .35, wr: .4, wl: .25, d: .55, intl: .12, note: "Many studentships fund UK 'home' fees only. Use the international filter and look for university-wide international scholarships." },
  { code: "NL", name: "Netherlands", m: "hard", wg: .35, wr: .4, wl: .25, d: .6, note: "Each post often gets 100+ applicants. A strongly tailored motivation letter is essential." },
  { code: "CA", name: "Canada", m: "soft", wg: .3, wr: .4, wl: .3, d: .6, note: "A supervisor must want you. Email professors at Mila/Vector/Amii before December." },
  { code: "CH", name: "Switzerland", m: "soft", wg: .25, wr: .45, wl: .3, d: .8, note: "ETH/EPFL are among the most selective in the world. Publications and strong letters are needed." },
  { code: "IT", name: "Italy", m: "hard", wg: .4, wr: .35, wl: .25, d: .35, note: "Yearly calls (bandi) with written project proposals; the National PhD in AI has many seats." },
  { code: "TW", name: "Taiwan", m: "soft", wg: .4, wr: .35, wl: .25, d: .35, note: "Taiwan Scholarship via the Taipei centre in India; TIGP/NTU accept strong bachelor's for some tracks." },
  { code: "ES", name: "Spain", m: "hard", wg: .4, wr: .35, wl: .25, d: .4, note: "Predoctoral contracts tied to projects; a 60-ECTS master's is required for doctoral admission." },
  { code: "KR", name: "South Korea", m: "soft", wg: .4, wr: .35, wl: .25, d: .4, note: "KAIST/SNU take integrated MS-PhD students; GKS adds funding via the embassy." },
  { code: "CN", name: "China", m: "hard", wg: .4, wr: .35, wl: .25, d: .4, note: "CSC scholarship needs a master's for PhD; think about visa and long-term career limits." },
  { code: "NZ", name: "New Zealand", m: "soft", wg: .3, wr: .45, wl: .25, d: .45, note: "Like Australia: supervisor first; honours/research thesis counts." },
  { code: "JP", name: "Japan (MEXT)", m: "soft", wg: .4, wr: .35, wl: .25, d: .45, note: "MEXT doctoral track needs a master's; with a bachelor's you can enter as a research/master's student." },
  { code: "IE", name: "Ireland", m: "soft", wg: .35, wr: .4, wl: .25, d: .5, note: "Studentships often accept a first-class bachelor's; check that international fees are covered." },
  { code: "BE", name: "Belgium", m: "hard", wg: .35, wr: .4, wl: .25, d: .5, note: "Master's required; FWO fellowships need a strong supervisor-backed proposal." },
  { code: "LU", name: "Luxembourg", m: "hard", wg: .35, wr: .4, wl: .25, d: .5, note: "Few but very well-paid posts; apply to each SnT/uni.lu advert." },
  { code: "FR", name: "France", m: "hard", wg: .4, wr: .35, wl: .25, d: .5, note: "A master's is legally required; Inria posts reward a strong master's thesis." },
  { code: "AE", name: "UAE (MBZUAI)", m: "soft", wg: .3, wr: .4, wl: .3, d: .6, note: "One central application (deadline mid-Dec); research experience and maths matter." },
  { code: "SA", name: "Saudi Arabia (KAUST)", m: "none", wg: .35, wr: .35, wl: .3, d: .6, note: "Bachelor's graduates enter the MS/PhD track; fellowship comes with admission." },
  { code: "IL", name: "Israel", m: "soft", wg: .3, wr: .4, wl: .3, d: .6, note: "Direct-PhD tracks exist at Weizmann/Technion for excellent graduates." },
  { code: "SG", name: "Singapore", m: "soft", wg: .35, wr: .4, wl: .25, d: .65, note: "NUS/NTU admit strong bachelor's graduates directly; the scholarship is competitive for internationals." },
  { code: "HK", name: "Hong Kong", m: "soft", wg: .3, wr: .4, wl: .3, d: .7, note: "HKPFS is very selective; regular studentships are easier. Contact a professor first." },
  { code: "AT", name: "Austria (ISTA)", m: "none", wg: .25, wr: .45, wl: .3, d: .8, note: "ISTA takes bachelor's graduates but is highly selective; Austrian universities need a master's." },
  { code: "US1", name: "USA (top-20 AI programmes)", m: "none", wg: .2, wr: .45, wl: .35, d: 1.0, note: "Typically needs first-author papers at top venues and letters from well-known researchers." },
];
// used only for postings (not shown in the chances list)
const HIDDEN = [
  { code: "ATU", name: "Austria (universities)", m: "hard", wg: .4, wr: .35, wl: .25, d: .5 },
  { code: "EU", name: "Europe (other)", m: "hard", wg: .4, wr: .35, wl: .25, d: .45 },
];

function readProfile() {
  const saved = load(PROFILE_KEY, null);
  if (saved && !state.profileLoaded) Object.entries(saved).forEach(([k, v]) => { const el = $(`#profile [name=${k}]`); if (el) el.value = v; });
  state.profileLoaded = true;
  const v = Object.fromEntries(new FormData($("#profile")).entries());
  const p = { degree: v.degree, cgpa: +v.cgpa || 0, mcgpa: +v.mcgpa || 0, mend: v.mend || "2028-06", tier: v.tier, pubs: +v.pubs,
    research: +v.research || 0, lors: +v.lors, english: v.english, industry: +v.industry || 0 };
  store(PROFILE_KEY, p); state.profile = p; state.fits = computeFits(p);
  return p;
}
function computeFits(p) {
  const hasM = (p.degree === "masters" || p.degree === "mres") && p.mcgpa > 0;
  const effCgpa = hasM ? .65 * p.mcgpa + .35 * p.cgpa : p.cgpa;
  const g = Math.max(0, Math.min(1, (effCgpa - 6) / 3.5 + ({ t1: .15, t2: .05, t3: 0 }[p.tier] || 0)));
  const r = Math.min(1, [0, .25, .5, .8, 1][p.pubs] * .6 + Math.min(p.research / 24, 1) * .3 + Math.min(p.industry / 24, 1) * .1);
  const l = [0, .4, .75, 1][p.lors];
  const hasMasters = p.degree === "masters" || p.degree === "mres";
  const out = {};
  [...CH, ...HIDDEN].forEach((c) => {
    let fit = c.wg * g + c.wr * r + c.wl * l - c.d * .6;
    const why = [];
    if (p.degree === "mres") fit += .05;
    if (!hasMasters) {
      if (c.m === "hard") { fit -= .35; why.push("needs a master's: apply in your final master's semester"); }
      if (c.m === "soft") fit -= p.degree === "bsc3" ? .3 : (c.code === "AU" && p.research >= 6 ? .02 : .1);
      if (p.degree === "bsc3" && c.m === "none") { fit -= .3; why.push("most US programmes need a 4-year degree or a master's"); }
    }
    if (c.intl) { fit -= c.intl; why.push("limited funding for international students"); }
    if (p.english === "no") fit -= .05;
    const idx = Math.round(100 / (1 + Math.exp(-6 * (fit - .1))));
    out[c.code] = { ...c, idx, why, band: band(idx) };
  });
  return out;
}
function band(x) { return x >= 70 ? ["Strong", "var(--good)"] : x >= 50 ? ["Realistic", "var(--a2)"] : x >= 30 ? ["Reach", "var(--warn)"] : ["Long shot", "var(--bad)"]; }
const fitForCountry = (country) => state.fits[COUNTRY_CODE[country] || "EU"];
const germanGrade = (c) => Math.max(1, Math.min(4, 1 + 3 * (10 - c) / (10 - 4)));

/* ---------------------------------------------------------------- "For you" advice */
function adviceFor(j) {
  const p = state.profile, items = [];
  const code = COUNTRY_CODE[j.country] || "EU";
  const mend = new Date(p.mend + "-28");
  const stillStudying = today() < mend && (p.degree === "masters" || p.degree === "mres");
  if (j.intl === "restricted") items.push(["⛔", "Funding is for UK/home students only. Skip it unless you can pay international fees."]);
  if (j.kind && j.kind !== "phd") {
    items.push(["🧪", stillStudying ? `Research job/internship: ideal before your PhD. Your roadmap targets summer 2027 or the year after your M.Tech (${fmtMonth(mend)}).` : "Research job/internship: a strong step to strengthen your PhD profile."]);
  } else if (stillStudying) {
    if (j.deadline) {
      const start = addMonths(parseISO(j.deadline), 4);
      if (start < addMonths(mend, -1)) items.push(["⏳", `This round likely starts ~${fmtMonth(start)}, but your M.Tech ends ${fmtMonth(mend)}. Use it anyway: email the group now, because labs often re-advertise similar projects.`]);
      else items.push(["✅", `Timing fits: the start date should fall after your M.Tech ends (${fmtMonth(mend)}). Apply!`]);
    } else items.push(["🗓️", `No deadline listed. Ask whether they hire students starting after ${fmtMonth(mend)}.`]);
  } else if (j.deadline && daysLeft(j.deadline) >= 0) items.push(["✅", "You can apply in this round."]);
  if (j.supervisors.length) items.push(["✉️", `Email ${j.supervisors[0]} first: 6–8 lines on why their work interests you, your best project (GitHub link) and your CV.`]);
  else if (j.contact) items.push(["✉️", `No supervisor named. Write to ${j.contact} and ask who leads the project.`]);
  if (p.cgpa < 7 && GRADE_HEAVY.has(code)) {
    const gb = germanGrade(p.cgpa).toFixed(1);
    items.push(["📊", p.mcgpa ? `Grades matter here. Your B.Tech is ≈ German ${gb}; lead with your M.Tech CGPA (${p.mcgpa}) and your research.` : `Grades matter here. Your B.Tech is ≈ German ${gb}; lead with your M.Tech (aim for 8.5+) and your research.`]);
  }
  if (!j.core_ai && (j.kind || "phd") === "phd") items.push(["🔬", "Applied-AI project: show real interest in the application field, not just ML."]);
  if (p.pubs === 0 && items.length < 4) items.push(["📄", "Attach your GitHub paper reproduction. Without a paper, it's your strongest evidence."]);
  return items.slice(0, 4);
}
function forYou(j) {
  const f = fitForCountry(j.country);
  const [b, col] = f.band;
  return `<aside class="foryou">
    <h4>✨ For you</h4>
    <div class="fit"><div class="ring" style="--p:${f.idx};--c:${col}"><b>${f.idx}</b></div>
      <div class="fit-label"><b style="color:${col}">${b}</b><span>your fit in ${esc(j.country)}</span></div></div>
    <ul class="advice">${adviceFor(j).map(([i, t]) => `<li><i>${i}</i><span>${esc(t)}</span></li>`).join("")}</ul>
  </aside>`;
}

/* ---------------------------------------------------------------- openings */
const isClosed = (j) => j.deadline && daysLeft(j.deadline) < 0;
const isPhD = (j) => (j.kind || "phd") === "phd";
function buildFilters() {
  const sel = $("#country"), cur = sel.value, counts = {};
  state.jobs.forEach((j) => { if (!isClosed(j) && isPhD(j)) counts[j.country] = (counts[j.country] || 0) + 1; });
  sel.innerHTML = `<option value="">🌍 All countries</option>` +
    Object.entries(counts).sort((a, b) => b[1] - a[1]).map(([c, n]) => `<option value="${esc(c)}">${flag(c)} ${esc(c)} (${n})</option>`).join("");
  sel.value = cur;
  const tagCounts = {};
  state.jobs.filter(isPhD).forEach((j) => j.ai_tags.forEach((t) => (tagCounts[t] = (tagCounts[t] || 0) + 1)));
  $("#tagbar").innerHTML = Object.entries(tagCounts).sort((a, b) => b[1] - a[1])
    .map(([t, n]) => `<button class="chip ${state.tags.has(t) ? "on" : ""}" data-tag="${esc(t)}">${esc(t)} · ${n}</button>`).join("");
}
function filtered() {
  const q = $("#q").value.trim().toLowerCase(), country = $("#country").value, dl = $("#deadline").value;
  const coreOnly = $("#coreOnly").checked, intlOnly = $("#intlOnly").checked, payOnly = $("#payOnly").checked, noMasters = $("#noMasters").checked, showExpired = $("#showExpired").checked;
  const out = state.jobs.filter((j) => {
    if (!isPhD(j)) return false;
    if (!showExpired && isClosed(j)) return false;
    if (country && j.country !== country) return false;
    if (coreOnly && !j.core_ai) return false;
    if (intlOnly && j.intl === "restricted") return false;
    if (payOnly && !j.salary_text) return false;
    if (noMasters && j.masters_required) return false;
    if (state.tags.size && !j.ai_tags.some((t) => state.tags.has(t))) return false;
    if (dl) { const d = daysLeft(j.deadline); if (dl === "later") { if (d != null && d <= 30) return false; } else if (d == null || d > +dl) return false; }
    if (q) { const hay = [j.title, j.org, j.dept, j.city, j.country, j.description, j.supervisors.join(" "), j.ai_tags.join(" ")].join(" ").toLowerCase(); if (!q.split(/\s+/).every((w) => hay.includes(w))) return false; }
    return true;
  });
  const s = $("#sort").value, dkey = (j) => j.deadline || "9999-12-31";
  if (s === "fit") out.sort((a, b) => (fitForCountry(b.country).idx - fitForCountry(a.country).idx) || (b.core_ai - a.core_ai) || dkey(a).localeCompare(dkey(b)));
  if (s === "deadline") out.sort((a, b) => dkey(a).localeCompare(dkey(b)));
  if (s === "new") out.sort((a, b) => (b.posted || b.first_seen || "").localeCompare(a.posted || a.first_seen || ""));
  if (s === "ai") out.sort((a, b) => b.ai_score - a.ai_score);
  if (s === "pay") out.sort((a, b) => payScore(b) - payScore(a));
  return out;
}
function deadlineBadge(j) {
  const d = daysLeft(j.deadline);
  if (d == null) return `<span class="badge grey">Deadline: see posting</span>`;
  if (d < 0) return `<span class="badge bad">Closed ${fmtDate(j.deadline)}</span>`;
  const cls = d <= 7 ? "bad urgent" : d <= 21 ? "warn" : "good";
  return `<span class="badge ${cls}">⏰ ${fmtDate(j.deadline)} · ${daysWord(d)}</span>`;
}
function intlBadge(j) {
  if (j.intl === "open") return `<span class="badge good" title="${esc(j.intl_note)}">✓ International funded</span>`;
  if (j.intl === "restricted") return `<span class="badge bad" title="${esc(j.intl_note)}">✗ Home/UK funding only</span>`;
  if (EU_EMPLOYMENT.has(j.source)) return `<span class="badge grey" title="Salaried positions in continental Europe are normally open to any nationality">Open to all nationalities</span>`;
  return `<span class="badge warn">Check international eligibility</span>`;
}
function payBlock(j) {
  let html = "";
  if (j.salary_text) html += `<div>${esc(j.salary_text)}</div>`;
  if (j.salary_min && j.salary_currency) html += `<div class="inr">≈ ${monthlyINRRange(j.salary_min, j.salary_max || j.salary_min, j.salary_currency, j.salary_period === "year" ? "year" : "month")} (gross)</div>`;
  const c = countryRef(j.country);
  if (c) html += `<div class="fine">${j.salary_text ? "Country reference" : "Not stated. Typical for " + esc(c.name)}: ${esc(c.pay.label)} · <span class="inr">≈ ${monthlyINRRange(c.pay.low, c.pay.high, c.pay.currency, "year")}</span></div>`;
  else if (!j.salary_text) html += `<span class="fine">Not stated in the posting. Check the original link.</span>`;
  return html;
}
function jobCard(j, i = 0, extraBadge = "") {
  const saved = state.saved[j.id];
  const mail = j.contact ? ` · <a href="mailto:${esc(j.contact)}">${esc(j.contact)}</a>` : "";
  const sup = j.supervisors.length ? `<b>${j.supervisors.map(esc).join(", ")}</b>${mail}`
    : (j.contact ? `<span class="fine">Not named.</span> Contact: <a href="mailto:${esc(j.contact)}">${esc(j.contact)}</a>` : `<span class="fine">Not named in the posting. See the original advert.</span>`);
  const elig = j.eligibility ? esc(j.eligibility.split("\n")[0]).slice(0, 240) + (j.eligibility.length > 240 ? "…" : "") : '<span class="fine">See the original posting</span>';
  return `<article class="card ${reveal(i)}" data-id="${esc(j.id)}">
    <div>
      <h3><a href="${esc(j.url)}" target="_blank" rel="noopener">${esc(j.title)}</a></h3>
      <div class="org">${flag(j.country)} <b>${esc(j.org || "Institution: see posting")}</b>${j.dept ? " · " + esc(j.dept) : ""} · ${esc([j.city, j.country].filter(Boolean).join(", "))}</div>
      <div class="row">${extraBadge}${deadlineBadge(j)} ${intlBadge(j)} ${j.core_ai ? '<span class="badge good">Core AI/ML</span>' : '<span class="badge grey">Applied AI</span>'} ${j.ai_tags.slice(0, 3).map((t) => `<span class="badge">${esc(t)}</span>`).join(" ")}${j.masters_required ? ' <span class="badge warn">Master\'s required</span>' : ""}</div>
      <dl class="kv">
        <dt>💰 Pay</dt><dd>${payBlock(j)}</dd>
        <dt>👩‍🏫 Supervisor</dt><dd>${sup}</dd>
        <dt>📋 Eligibility</dt><dd>${elig}</dd>
      </dl>
      <details><summary>Project details &amp; full requirements</summary>
        ${j.eligibility ? `<h4>Eligibility / requirements</h4><div class="pre">${esc(j.eligibility)}</div>` : ""}
        <h4>Project</h4><div class="pre">${esc(j.description)}</div>
        ${j.supervisor_context ? `<h4>Where the supervisor is mentioned</h4><div class="pre">${esc(j.supervisor_context)}</div>` : ""}
        <p class="fine">Source: ${esc(j.source)} · posted ${fmtDate(j.posted) || "n/a"} · first seen ${ago(j.first_seen)}. Fields were extracted automatically. Always confirm on the original posting.</p>
      </details>
      <div class="card-actions">
        <a class="btn" href="${esc(j.url)}" target="_blank" rel="noopener">Open posting ↗</a>
        <button class="star ${saved ? "on" : ""}" data-star="${esc(j.id)}">${saved ? "★ Saved" : "☆ Save"}</button>
      </div>
    </div>
    ${forYou(j)}
  </article>`;
}
function renderJobs() {
  const list = filtered();
  const open = state.jobs.filter((j) => !isClosed(j) && isPhD(j)).length;
  $("#countPill").textContent = open;
  $("#resultInfo").textContent = `${list.length} shown · ${open} open AI PhD positions · "For you" panels use your profile from the My chances tab`;
  $("#list").innerHTML = list.length ? list.slice(0, 300).map((j, i) => jobCard(j, i)).join("") :
    `<div class="empty">${state.jobs.length ? "No openings match these filters." : "No data yet. The first update is running. Results appear here as they arrive."}</div>`;
}

/* ---------------------------------------------------------------- hero stats */
function renderStats() {
  countUp($("#statPhd"), state.jobs.filter((j) => !isClosed(j) && isPhD(j)).length);
  countUp($("#statCountries"), state.countries.length);
  const live = state.jobs.filter((j) => !isPhD(j) && !isClosed(j)).length;
  const curated = state.interns ? state.interns.programs.filter((p) => (p.mtech === "yes" || p.mtech === "after") && !(p.deadline && daysLeft(p.deadline) < 0)).length : 0;
  countUp($("#statIntern"), curated + live);
  const next = (state.roadmap?.urgent || []).filter((u) => !state.done[u.id] && daysLeft(u.deadline) >= 0).sort((a, b) => a.deadline.localeCompare(b.deadline))[0];
  if (next && daysLeft(next.deadline) === 0) { $("#statNext").textContent = "Today"; $("#statNextLabel").textContent = `deadline: ${next.title}`; }
  else if (next) { countUp($("#statNext"), daysLeft(next.deadline)); $("#statNextLabel").textContent = `days to: ${next.title}`; }
  else { $("#statNext").textContent = "✓"; $("#statNextLabel").textContent = "no urgent deadlines left"; }
}

/* ---------------------------------------------------------------- roadmap */
function renderRoadmap(still = false) {
  const rm = state.roadmap; if (!rm) return;
  $("#roadmap").classList.toggle("no-anim", still);
  const allTasks = rm.phases.flatMap((p) => p.tasks).concat(rm.urgent);
  const doneN = allTasks.filter((t) => state.done[t.id]).length, pct = Math.round(100 * doneN / allTasks.length);
  $("#roadPill").textContent = pct + "%";
  const now = today();
  const phaseState = (p) => parseISO(p.end) < now ? "done" : parseISO(p.start) <= now ? "now" : "next";
  const urgent = rm.urgent.slice().sort((a, b) => a.deadline.localeCompare(b.deadline)).map((u, i) => {
    const d = daysLeft(u.deadline), done = !!state.done[u.id];
    return `<div class="ucard glass ${done ? "done" : ""} ${reveal(i)}">
      <div class="count">${d < 0 ? "–" : d === 0 ? "Today" : d}<small>${d < 0 ? "passed" : d === 0 ? "last day" : d === 1 ? "day left" : "days left"}</small></div>
      <h4>${u.link ? `<a href="${esc(u.link)}" target="_blank" rel="noopener">${esc(u.title)} ↗</a>` : esc(u.title)}</h4>
      <p>${esc(u.note)} <span class="fine">(${fmtDate(u.deadline)})</span></p>
      <label class="task" style="padding:0"><input type="checkbox" data-task="${u.id}" ${done ? "checked" : ""}><span class="tick"></span><span>Done</span></label></div>`;
  }).join("");
  const phases = rm.phases.map((p, i) => {
    const st = phaseState(p), n = p.tasks.length, k = p.tasks.filter((t) => state.done[t.id]).length;
    return `<div class="phase glass ${st} ${reveal(i)}">
      <div class="phase-head"><h3>${esc(p.name)} ${st === "now" ? '<span class="badge good">YOU ARE HERE</span>' : st === "done" ? '<span class="badge grey">past</span>' : ""}</h3>
        <span class="fine">${fmtDate(p.start)} → ${fmtDate(p.end)} · ${k}/${n} done</span></div>
      <p class="goal">🎯 ${esc(p.goal)}</p>
      <div class="mini"><div style="width:${n ? 100 * k / n : 0}%"></div></div>
      ${p.tasks.map((t) => `<label class="task"><input type="checkbox" data-task="${t.id}" ${state.done[t.id] ? "checked" : ""}><span class="tick"></span><span>${esc(t.text)}${t.link ? ` <a href="${esc(t.link)}" target="_blank" rel="noopener">↗</a>` : ""}</span></label>`).join("")}
    </div>`;
  }).join("");
  $("#roadmap").innerHTML = `
    <div class="rm-hero glass reveal">
      <div><span class="badge target">🎯 ${esc(rm.target)}</span><h2>${esc(rm.title)}</h2><p class="muted">${esc(rm.summary)}</p></div>
      <div class="big-ring" style="--p:${pct}"><div><b>${pct}%</b><span>${doneN}/${allTasks.length} done</span></div></div>
    </div>
    <div class="grid4">${rm.levers.map((l, i) => `<div class="lever glass ${reveal(i)}"><span class="ico">${l.icon}</span><h4>${esc(l.title)}</h4><p>${esc(l.text)}</p></div>`).join("")}</div>
    <div class="section-head"><div><h2>⚡ Do now</h2><p>Countdowns update every day. Tick them off as you go.</p></div></div>
    <div class="urgent-grid">${urgent}</div>
    <div class="shortcut reveal"><h3>💡 ${esc(rm.shortcut.title)}</h3><p style="margin:0">${esc(rm.shortcut.text)}</p></div>
    <div class="section-head"><div><h2>🛣️ Your timeline</h2><p>Your progress is saved in this browser.</p></div></div>
    <div class="timeline">${phases}</div>
    <div class="section-head"><div><h2>🛟 Backup routes (all paid)</h2></div></div>
    <div class="split">${rm.backups.map((b, i) => `<div class="pcard glass ${reveal(i)}"><h3>${esc(b.title)}</h3><p>${esc(b.text)}</p></div>`).join("")}</div>
    <div class="split" style="margin-top:12px">
      <div class="pcard glass rules"><h3>✅ Do</h3><ul>${rm.rules.do.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
      <div class="pcard glass rules"><h3>🚫 Never</h3><ul>${rm.rules.dont.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
    </div>`;
}

/* ---------------------------------------------------------------- internships */
const MT = { yes: ["✓ Open to M.Tech students", "good"], after: ["🎓 After your M.Tech (pre-doc job)", ""], check: ["Check eligibility", "warn"], no: ["✗ Not open to M.Tech students", "bad"] };
function renderInterns() {
  if (!state.interns) return;
  state.internFilter = state.internFilter || "yes";
  $("#internNote").textContent = state.interns.note;
  const groups = [["yes", "Open to M.Tech students"], ["after", "Pre-doc jobs after M.Tech"], ["check", "Check eligibility"], ["no", "Not for M.Tech"], ["all", "All"]];
  $("#internBar").innerHTML = groups.map(([k, l]) => `<button class="chip ${k === state.internFilter ? "on" : ""}" data-ifilter="${k}">${l} · ${k === "all" ? state.interns.programs.length : state.interns.programs.filter((p) => p.mtech === k).length}</button>`).join("");
  const key = (p) => (p.deadline && daysLeft(p.deadline) >= 0 ? p.deadline : "9999");
  const list = state.interns.programs.filter((p) => state.internFilter === "all" || p.mtech === state.internFilter).sort((a, b) => key(a).localeCompare(key(b)));
  $("#internList").innerHTML = list.map((p, i) => {
    const d = p.deadline ? daysLeft(p.deadline) : null;
    const dl = d == null ? "" : d < 0 ? `<span class="badge grey">Closed for this round</span>` : `<span class="badge ${d <= 14 ? "bad urgent" : "warn"}">⏰ ${daysWord(d)}</span>`;
    const [ml, mc] = MT[p.mtech];
    return `<div class="pcard glass ${reveal(i)}"><h3><a href="${esc(p.link)}" target="_blank" rel="noopener">${esc(p.name)} ↗</a></h3>
      <div class="org">${esc(p.org)} · ${esc(p.where)}</div>
      <div class="row"><span class="badge ${mc}">${ml}</span><span class="badge grey">${esc(p.type)}</span>${dl}</div>
      <dl class="kv"><dt>Who</dt><dd>${esc(p.who)}</dd><dt>💰 Pay</dt><dd>${esc(p.pay)}</dd><dt>When</dt><dd>${esc(p.window)}</dd><dt>💡 Tip</dt><dd>${esc(p.note)}</dd></dl></div>`;
  }).join("");
  const live = state.jobs.filter((j) => !isPhD(j) && !isClosed(j)).sort((a, b) => (a.deadline || "9999").localeCompare(b.deadline || "9999"));
  $("#internPill").textContent = state.interns.programs.filter((p) => p.mtech === "yes" || p.mtech === "after").length + live.length;
  $("#liveInternPill").textContent = live.length;
  $("#liveInternList").innerHTML = live.length ? live.map((j, i) => jobCard(j, i, `<span class="badge">${j.kind === "internship" ? "🧪 Internship" : "🔬 Research assistant / pre-doc"}</span> `)).join("")
    : `<div class="empty">None collected yet. The Europe-wide scan adds them as it runs (new posts every 12 h).</div>`;
}

/* ---------------------------------------------------------------- countries */
const W_LABELS = { exposure: "🔬 Research exposure", pay: "💰 Pay", environment: "🌿 Environment & life", career: "🚀 Career / post-PhD visa", ease: "🎟️ Ease of getting in" };
function renderCountries() {
  const w = load("phd_weights", { exposure: 3, pay: 3, environment: 2, career: 3, ease: 3 });
  if (!$("#weights").children.length) {
    $("#weights").innerHTML = Object.entries(W_LABELS).map(([k, l]) => `<label>${l} <input type="range" min="0" max="5" value="${w[k]}" data-w="${k}"></label>`).join("");
    $("#countryNote").textContent = state.countryNote + (state.ratesDate ? ` Exchange rates: ECB ${state.ratesDate}.` : "");
  }
  const regions = ["All", ...new Set(state.countries.map((c) => c.region))];
  state.region = state.region || "All";
  $("#regionBar").innerHTML = regions.map((r) => `<button class="chip ${r === state.region ? "on" : ""}" data-region="${esc(r)}">${esc(r)}${r === "All" ? "" : " · " + state.countries.filter((c) => c.region === r).length}</button>`).join("");
  const tot = Object.keys(W_LABELS).reduce((s, k) => s + w[k], 0) || 1;
  const ranked = state.countries.filter((c) => state.region === "All" || c.region === state.region)
    .map((c) => ({ c, score: Object.keys(W_LABELS).reduce((s, k) => s + w[k] * c.ratings[k], 0) / tot })).sort((a, b) => b.score - a.score);
  const live = {}; state.jobs.forEach((j) => { if (!isClosed(j) && isPhD(j)) live[j.country] = (live[j.country] || 0) + 1; });
  const fitByName = (name) => Object.values(state.fits).find((f) => f.name === name) || fitForCountry(name);
  $("#countryList").innerHTML = ranked.map(({ c, score }, i) => {
    const f = fitByName(c.name), [b, col] = f.band;
    return `<div class="ccard glass ${reveal(i)}">
      <div class="rank">${i + 1}</div>
      <div>
        <h3>${c.flag} ${esc(c.name)} <span class="fine">· ${esc(c.region)} · ${score.toFixed(2)} / 5</span> <span class="badge" style="color:${col}">Your fit: ${b} · ${f.idx}</span></h3>
        <div class="score"><div style="width:${score * 20}%"></div></div>
        <div class="stars">${Object.entries(W_LABELS).map(([k, l]) => `<span>${l}: <em>${"★".repeat(c.ratings[k])}${"☆".repeat(5 - c.ratings[k])}</em></span>`).join("")}</div>
        <p style="color:var(--ink-soft)">${esc(c.why)}</p>
        <dl class="kv">
          <dt>💰 You get paid</dt><dd>${esc(c.pay.label)} <span class="inr">≈ ${monthlyINRRange(c.pay.low, c.pay.high, c.pay.currency, "year")}</span><br><span class="fine">${esc(c.pay.detail)} <a href="${esc(c.pay.source)}" target="_blank" rel="noopener">source ↗</a></span></dd>
          <dt>Tuition</dt><dd>${esc(c.tuition)}</dd>
          <dt>Duration</dt><dd>${esc(c.duration)}</dd>
          <dt>Entry</dt><dd>${esc(c.entry)}</dd>
          <dt>After PhD</dt><dd>${esc(c.post_study)}</dd>
          <dt>Language</dt><dd>${esc(c.language)}</dd>
          <dt>AI hubs</dt><dd>${c.hubs.map(esc).join(" · ")}</dd>
          <dt>How</dt><dd>${esc(c.how)}</dd>
          <dt>Live</dt><dd>${live[c.name] ? `<a href="#" data-goto-country="${esc(c.name)}">${live[c.name]} open AI PhD positions →</a>` : (c.mode === "programme" ? "Admission is by programme or scholarship. See the Deadlines tab." : "None collected right now (checked every 12 h)")}</dd>
        </dl>
      </div>
    </div>`;
  }).join("");
}

/* ---------------------------------------------------------------- chances */
function renderChances() {
  const p = state.profile;
  const rows = CH.map((c) => state.fits[c.code]).sort((a, b) => b.idx - a.idx);
  const hasM = (p.degree === "masters" || p.degree === "mres") && p.mcgpa > 0;
  const hasMasters = p.degree === "masters" || p.degree === "mres";
  const tips = [];
  if (!hasMasters) tips.push("Without a master's, the routes that accept a B.Tech are the <b>USA</b>, <b>Australia/New Zealand</b> (with a research thesis or paper), <b>South Korea</b> and <b>Taiwan</b>, <b>KAUST</b>, <b>MBZUAI</b>, <b>ISTA</b>, <b>Singapore</b> and some <b>UK/Irish</b> studentships.");
  if (p.pubs < 2) tips.push("A single solid paper (even a workshop paper or a good arXiv preprint with code) raises your chances more than anything else.");
  if (p.lors < 2) tips.push("Get 2–3 letters from people who supervised your research. A funded internship (KAUST VSRP, Max Planck, Inria) is the fastest way.");
  if (p.cgpa < 7 && hasM) tips.push("Your master's CGPA counts more than your bachelor's. Each +0.5 in your M.Tech CGPA lifts every score here. Aim for 8.5+ and mention the upward trend.");
  if (p.cgpa < 7 && !hasM && hasMasters) tips.push("Enter your master's CGPA so far: it changes the result a lot.");
  if (p.english === "no") tips.push("Book IELTS/TOEFL for Mar–Apr 2027. Most European and UK posts ask for it.");
  tips.push("Spread your bets: about 40% of applications to 'Realistic' countries, 40% to 'Reach', 20% to 'Long shot'.");
  $("#chanceOut").innerHTML = rows.map((c, i) => { const [b, col] = c.band; return `
    <div class="chance glass ${reveal(i)}"><span class="n">${i + 1}</span><div><b>${esc(c.name)}</b></div>
      <div class="meter"><div style="width:${c.idx}%;background:${col}"></div></div>
      <div style="color:${col};font-weight:700;text-align:right">${b} · ${c.idx}</div>
      <div class="why">${esc(c.note)}${c.why.length ? " <b>For you:</b> " + esc(c.why.join("; ")) + "." : ""}</div></div>`; }).join("") +
    `<div class="tips"><h3>🚀 How to raise your chances</h3><ul>${tips.map((t) => `<li>${t}</li>`).join("")}</ul>
     <p class="fine">Scores combine your grades, research output and letters with each country's usual entry rules and how competitive it is. They show relative fit, not a real admission probability.</p></div>`;
}

/* ---------------------------------------------------------------- programs */
function renderPrograms() {
  $("#progNote").textContent = state.programs.note;
  $("#progList").innerHTML = state.programs.programs.map((p, i) => `
    <div class="pcard glass ${reveal(i)}"><h3><a href="${esc(p.link)}" target="_blank" rel="noopener">${esc(p.name)} ↗</a></h3>
      <div class="row"><span class="badge">${esc(p.where)}</span><span class="badge warn">🗓️ ${esc(p.window)}</span></div>
      <p>${esc(p.why)}</p></div>`).join("");
}

/* ---------------------------------------------------------------- tracker */
const STATUSES = ["Interested", "Emailed professor", "Applied", "Interview", "Offer", "Rejected"];
function renderTracker() {
  const items = Object.values(state.saved);
  $("#trackPill").textContent = items.length;
  $("#trackList").innerHTML = items.length ? items.map(({ job: j, status, note }, i) => `
    <article class="card single ${reveal(i)}">
      <div><h3><a href="${esc(j.url)}" target="_blank" rel="noopener">${esc(j.title)}</a></h3>
      <div class="org">${flag(j.country)} <b>${esc(j.org)}</b> · ${esc(j.country)}</div><div class="row">${deadlineBadge(j)}</div>
      <div class="card-actions">
        <select data-status="${esc(j.id)}">${STATUSES.map((s) => `<option ${s === status ? "selected" : ""}>${s}</option>`).join("")}</select>
        <input data-note="${esc(j.id)}" placeholder="Notes (professor emailed on…, documents needed…)" value="${esc(note || "")}" style="flex:1;min-width:220px">
        <button class="star on" data-star="${esc(j.id)}">★ Remove</button>
      </div></div>
    </article>`).join("") : `<div class="empty">⭐ Nothing saved yet. Press ☆ Save on any opening.</div>`;
}
function toggleSave(id, btn) {
  if (state.saved[id]) { delete state.saved[id]; toast("Removed from tracker"); }
  else { const j = state.jobs.find((x) => x.id === id); if (!j) return; state.saved[id] = { job: j, status: "Interested", note: "", savedAt: new Date().toISOString() }; toast("⭐ Saved to your tracker"); }
  store("phd_saved", state.saved);
  if (btn) { const on = !!state.saved[id]; btn.classList.toggle("on", on); btn.textContent = on ? "★ Saved" : "☆ Save"; btn.classList.remove("pop"); void btn.offsetWidth; btn.classList.add("pop"); }
  $("#trackPill").textContent = Object.keys(state.saved).length;
  if ($("#tab-tracker").classList.contains("active")) renderTracker();
}

/* ---------------------------------------------------------------- events */
document.addEventListener("click", (e) => {
  const t = e.target.closest("button, a") || e.target;
  if (t.matches(".tab")) {
    $$(".tab").forEach((x) => x.classList.toggle("active", x === t));
    $$(".panel").forEach((p) => p.classList.toggle("active", p.id === "tab-" + t.dataset.tab));
    moveInk(); t.scrollIntoView({ block: "nearest", inline: "center", behavior: "smooth" });
    if (t.dataset.tab === "tracker") renderTracker();
  }
  if (t.dataset.tag) { state.tags.has(t.dataset.tag) ? state.tags.delete(t.dataset.tag) : state.tags.add(t.dataset.tag); buildFilters(); renderJobs(); }
  if (t.dataset.star) toggleSave(t.dataset.star, t);
  if (t.dataset.region) { state.region = t.dataset.region; renderCountries(); }
  if (t.dataset.ifilter) { state.internFilter = t.dataset.ifilter; renderInterns(); }
  if (t.dataset.gotoCountry) { e.preventDefault(); $("#country").value = t.dataset.gotoCountry; renderJobs(); $('.tab[data-tab="openings"]').click(); window.scrollTo({ top: 0, behavior: "smooth" }); }
});
document.addEventListener("change", (e) => {
  const id = e.target.dataset.task; if (!id) return;
  if (e.target.checked) { state.done[id] = new Date().toISOString(); toast("🎉 Nice! One step closer"); } else delete state.done[id];
  store("phd_roadmap", state.done);
  const y = window.scrollY; renderRoadmap(true); renderStats(); window.scrollTo(0, y);
});
["#q", "#country", "#deadline", "#sort", "#coreOnly", "#intlOnly", "#payOnly", "#noMasters", "#showExpired"].forEach((s) => $(s).addEventListener("input", renderJobs));
$("#weights").addEventListener("input", (e) => {
  if (!e.target.dataset.w) return;
  const w = load("phd_weights", { exposure: 3, pay: 3, environment: 2, career: 3, ease: 3 });
  w[e.target.dataset.w] = +e.target.value; store("phd_weights", w); renderCountries();
});
$("#profile").addEventListener("input", () => { document.body.classList.add("no-anim"); readProfile(); renderChances(); renderJobs(); renderCountries(); renderInterns(); clearTimeout(state._na); state._na = setTimeout(() => document.body.classList.remove("no-anim"), 400); });
$("#trackList").addEventListener("input", (e) => {
  const id = e.target.dataset.status || e.target.dataset.note; if (!id || !state.saved[id]) return;
  if (e.target.dataset.status) state.saved[id].status = e.target.value; else state.saved[id].note = e.target.value;
  store("phd_saved", state.saved);
});
$("#refreshBtn").addEventListener("click", async () => { await fetch("/api/refresh", { method: "POST" }); state.wasRunning = true; toast("↻ Update started"); });
$("#themeBtn").addEventListener("click", () => {
  const t = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  document.documentElement.dataset.theme = t; localStorage.setItem("phd_theme", t); toast(t === "light" ? "☀️ Light mode" : "🌙 Dark mode");
});
window.addEventListener("resize", moveInk);
document.fonts?.ready.then(moveInk);

$("#lockBtn").addEventListener("click", () => {
  localStorage.removeItem(PW_KEY); sessionStorage.removeItem(PW_KEY); location.reload();
});
detectMode().then(unlock).then(loadAll).then(pollStatus);
