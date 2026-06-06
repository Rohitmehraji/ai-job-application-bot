"""
AI-Powered Job Application Bot
================================
Flow:
  1. JobSpy scrapes Indeed jobs
  2. Claude AI scores each job for relevance (0-100)
  3. Claude AI generates custom answers for Easy Apply form fields
  4. Playwright auto-fills and submits Easy Apply
  5. All activity logged to JSON + .log file

Requirements: See requirements.txt
Usage:       See README.md
"""

import os
import json
import time
import logging
import re
from datetime import datetime
from pathlib import Path

import anthropic
from jobspy import scrape_jobs
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

# ──────────────────────────────────────────────
# CONFIG — edit these or use .env
# ──────────────────────────────────────────────
CONFIG = {
    # Job search
    "search_terms":   ["AI Engineer", "ML Engineer", "Python Developer", "LLM Engineer"],
    "location":       "Indore, India",
    "hours_old":      72,          # jobs posted in last N hours
    "results_wanted": 30,          # jobs to fetch per keyword

    # AI filtering
    "min_relevance_score": 65,     # 0-100, skip jobs below this

    # Candidate profile (used by AI for scoring + form answers)
    "candidate": {
        "name":       "Rohit Kumar",
        "email":      os.getenv("JOB_EMAIL", "rohitmehra.ggh@gmail.com"),
        "phone":      os.getenv("JOB_PHONE", "9XXXXXXXXX"),
        "resume":     os.getenv("RESUME_PATH", "resume.pdf"),
        "experience": "1 year",
        "skills":     "Python, LangChain, RAG, FAISS, HuggingFace, FastAPI, NLP, Transformers, Streamlit",
        "education":  "B.Tech IT, Jabalpur Engineering College, 2025, CGPA 7.08",
        "summary":    (
            "Recent B.Tech IT graduate with hands-on experience building RAG pipelines, "
            "NLP models (T5/BERT), and FastAPI backends. Deployed AI chatbot using LangChain + FAISS. "
            "Strong in Python automation, data ETL, and generative AI integrations."
        ),
    },

    # Indeed login
    "indeed_email":    os.getenv("INDEED_EMAIL", ""),
    "indeed_password": os.getenv("INDEED_PASSWORD", ""),

    # Limits & safety
    "max_applications": 15,
    "delay_between_apps": 4,       # seconds
    "headless": False,             # False = see browser (easier to handle CAPTCHA)

    # Logs
    "applied_log": "logs/applied_jobs.json",
}

# ──────────────────────────────────────────────
# LOGGING
# ──────────────────────────────────────────────
Path("logs").mkdir(exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(f"logs/run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger("AIJobBot")


# ──────────────────────────────────────────────
# DUPLICATE PREVENTION
# ──────────────────────────────────────────────
def load_applied(path: str) -> set:
    if os.path.exists(path):
        with open(path) as f:
            return {e["job_id"] for e in json.load(f)}
    return set()

def save_applied(path: str, entry: dict):
    data = json.load(open(path)) if os.path.exists(path) else []
    data.append(entry)
    with open(path, "w") as f:
        json.dump(data, f, indent=2)


# ──────────────────────────────────────────────
# STEP 1 — SCRAPE JOBS (JobSpy)
# ──────────────────────────────────────────────
def fetch_jobs(config: dict) -> list[dict]:
    all_jobs = []
    for term in config["search_terms"]:
        log.info(f"🔍 Scraping Indeed: '{term}' in {config['location']}")
        try:
            df = scrape_jobs(
                site_name=["indeed"],
                search_term=term,
                location=config["location"],
                results_wanted=config["results_wanted"],
                hours_old=config["hours_old"],
                easy_apply=True,          # only Easy Apply jobs
            )
            if df.empty:
                log.warning(f"   No results for '{term}'")
                continue

            for _, row in df.iterrows():
                all_jobs.append({
                    "job_id":      str(row.get("id", row.get("job_url", ""))[-12:]),
                    "title":       str(row.get("title", "")),
                    "company":     str(row.get("company", "")),
                    "location":    str(row.get("location", "")),
                    "description": str(row.get("description", ""))[:2000],  # cap for AI prompt
                    "url":         str(row.get("job_url", "")),
                    "salary":      str(row.get("min_amount", "")) + "-" + str(row.get("max_amount", "")),
                })
            log.info(f"   Found {len(df)} jobs for '{term}'")
        except Exception as e:
            log.error(f"   Scrape error for '{term}': {e}")

    # Deduplicate by job_id
    seen = set()
    unique = []
    for j in all_jobs:
        if j["job_id"] not in seen:
            seen.add(j["job_id"])
            unique.append(j)
    log.info(f"📋 Total unique jobs fetched: {len(unique)}")
    return unique


# ──────────────────────────────────────────────
# STEP 2 — AI RELEVANCE SCORING (Claude)
# ──────────────────────────────────────────────
def score_jobs_with_ai(jobs: list[dict], candidate: dict) -> list[dict]:
    """
    Send job descriptions to Claude in batch.
    Claude returns a relevance score (0-100) + reason for each job.
    """
    client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

    jobs_text = "\n\n".join([
        f"JOB_{i}:\nTitle: {j['title']}\nCompany: {j['company']}\nDescription: {j['description'][:800]}"
        for i, j in enumerate(jobs)
    ])

    prompt = f"""You are a job relevance scorer. Given a candidate profile and a list of jobs,
score each job from 0 to 100 based on how well it matches the candidate.

CANDIDATE PROFILE:
- Skills: {candidate['skills']}
- Experience: {candidate['experience']}
- Education: {candidate['education']}
- Summary: {candidate['summary']}

JOBS TO SCORE:
{jobs_text}

Return ONLY a JSON array like:
[
  {{"job_index": 0, "score": 85, "reason": "Strong Python + ML match"}},
  {{"job_index": 1, "score": 40, "reason": "Requires 5 years experience"}},
  ...
]
No extra text, just the JSON array."""

    log.info(f"🤖 Sending {len(jobs)} jobs to Claude for relevance scoring...")
    try:
        response = client.messages.create(
            model="claude-haiku-4-5-20251001",  # fast + cheap for scoring
            max_tokens=2000,
            messages=[{"role": "user", "content": prompt}]
        )
        raw = response.content[0].text.strip()
        # Strip markdown fences if present
        raw = re.sub(r"```json|```", "", raw).strip()
        scores = json.loads(raw)

        for item in scores:
            idx = item["job_index"]
            if idx < len(jobs):
                jobs[idx]["ai_score"] = item["score"]
                jobs[idx]["ai_reason"] = item["reason"]

        log.info(f"✅ AI scoring complete")
    except Exception as e:
        log.error(f"AI scoring failed: {e} — assigning default score 50 to all")
        for j in jobs:
            j.setdefault("ai_score", 50)
            j.setdefault("ai_reason", "Scoring unavailable")

    return jobs


# ──────────────────────────────────────────────
# STEP 3 — AI ANSWER GENERATION (Claude)
# ──────────────────────────────────────────────
def generate_answer(question: str, candidate: dict) -> str:
    """
    For a given form question, Claude generates a short, relevant answer
    based on the candidate's profile.
    """
    client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
    prompt = f"""You are filling out a job application form on behalf of a candidate.
Answer the following question concisely (1-3 sentences max).

Candidate profile:
- Name: {candidate['name']}
- Skills: {candidate['skills']}
- Experience: {candidate['experience']}
- Education: {candidate['education']}
- Summary: {candidate['summary']}

Question: {question}

Reply with ONLY the answer text. No preamble."""

    try:
        response = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=200,
            messages=[{"role": "user", "content": prompt}]
        )
        return response.content[0].text.strip()
    except Exception as e:
        log.warning(f"Answer generation failed: {e}")
        return "I am a motivated AI/ML engineer with strong Python skills and hands-on project experience."


# ──────────────────────────────────────────────
# STEP 4 — PLAYWRIGHT AUTO-APPLY
# ──────────────────────────────────────────────
class IndeedApplyBot:
    def __init__(self, config: dict):
        self.config = config
        self.applied = load_applied(config["applied_log"])
        self.session_count = 0
        self.pw = None
        self.browser = None
        self.page = None

    def start(self):
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(
            headless=self.config["headless"],
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ]
        )
        context = self.browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
        )
        # Remove webdriver flag
        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        self.page = context.new_page()

    def stop(self):
        if self.browser:
            self.browser.close()
        if self.pw:
            self.pw.stop()

    def login(self):
        email = self.config.get("indeed_email", "")
        password = self.config.get("indeed_password", "")
        if not email or not password:
            log.warning("⚠️  No Indeed credentials set — skipping login (anonymous apply won't work for most jobs)")
            return

        log.info("🔐 Logging in to Indeed...")
        self.page.goto("https://www.indeed.com/account/login", wait_until="domcontentloaded")
        time.sleep(2)

        try:
            self.page.fill("input[type='email'], input[name='__email']", email)
            self.page.keyboard.press("Enter")
            time.sleep(2)
            self.page.fill("input[type='password']", password)
            self.page.keyboard.press("Enter")
            time.sleep(3)
            log.info("✅ Login submitted — solve CAPTCHA manually if prompted (headless=False)")
        except Exception as e:
            log.error(f"Login error: {e}")

    def apply_to_job(self, job: dict) -> bool:
        if job["job_id"] in self.applied:
            log.info(f"⏭  Already applied: {job['title']} @ {job['company']}")
            return False

        log.info(f"📨 Applying: {job['title']} @ {job['company']} (AI Score: {job.get('ai_score', '?')})")

        try:
            self.page.goto(job["url"], wait_until="domcontentloaded", timeout=15000)
            time.sleep(2)

            # Find Easy Apply button
            apply_btn = self.page.query_selector(
                "button#indeedApplyButton, .ia-IndeedApplyButton, button:has-text('Easily apply')"
            )
            if not apply_btn:
                log.warning(f"   No Easy Apply button — skipping")
                return False

            apply_btn.click()
            time.sleep(2)

            # Multi-step form loop
            for step in range(12):
                page_src = self.page.content().lower()

                # Application complete?
                if any(kw in page_src for kw in ["application submitted", "you applied", "thank you for applying"]):
                    log.info(f"   ✅ Confirmed submitted!")
                    break

                self._fill_step(job)

                # Click Continue / Next / Submit
                clicked = self._click_next_button()
                if not clicked:
                    log.warning(f"   No next button found at step {step}")
                    break
                time.sleep(1.5)

            # Confirm and log
            if any(kw in self.page.content().lower() for kw in ["application submitted", "you applied", "thank you"]):
                entry = {
                    "job_id":    job["job_id"],
                    "title":     job["title"],
                    "company":   job["company"],
                    "url":       job["url"],
                    "ai_score":  job.get("ai_score", 0),
                    "ai_reason": job.get("ai_reason", ""),
                    "applied_at": datetime.now().isoformat(),
                }
                save_applied(self.config["applied_log"], entry)
                self.applied.add(job["job_id"])
                self.session_count += 1
                return True
            else:
                log.warning(f"   ⚠️  Submission unconfirmed for {job['title']}")
                return False

        except PWTimeout:
            log.error(f"   ⏰ Timeout: {job['title']}")
            return False
        except Exception as e:
            log.error(f"   ❌ Error: {job['title']} — {e}")
            return False

    def _fill_step(self, job: dict):
        """Fill all visible fields on current form step using AI-generated answers."""
        page = self.page
        candidate = self.config["candidate"]

        # Standard fields — fill only if empty
        field_map = {
            "input[name*='first'], input[placeholder*='First name']": candidate["name"].split()[0],
            "input[name*='last'], input[placeholder*='Last name']":  candidate["name"].split()[-1],
            "input[type='tel'], input[placeholder*='phone'], input[name*='phone']": candidate["phone"],
            "input[type='email'], input[name*='email']": candidate["email"],
        }
        for selector, value in field_map.items():
            try:
                el = page.query_selector(selector)
                if el and not el.input_value():
                    el.fill(value)
            except Exception:
                pass

        # Resume upload
        try:
            upload = page.query_selector("input[type='file']")
            resume = candidate.get("resume", "resume.pdf")
            if upload and os.path.exists(resume):
                upload.set_input_files(os.path.abspath(resume))
                time.sleep(1)
        except Exception:
            pass

        # AI-powered text area / open-ended questions
        try:
            textareas = page.query_selector_all("textarea")
            for ta in textareas:
                current_val = ta.input_value() if hasattr(ta, "input_value") else ""
                if not current_val:
                    # Get the label for this textarea
                    label = ""
                    try:
                        ta_id = ta.get_attribute("id")
                        if ta_id:
                            label_el = page.query_selector(f"label[for='{ta_id}']")
                            label = label_el.inner_text() if label_el else ""
                    except Exception:
                        pass
                    question = label or "Why are you a good fit for this role?"
                    answer = generate_answer(question, candidate)
                    ta.fill(answer)
        except Exception:
            pass

        # AI-powered labeled text inputs (custom questions)
        try:
            inputs = page.query_selector_all("input[type='text']:not([value])")
            for inp in inputs:
                try:
                    inp_id = inp.get_attribute("id") or ""
                    name = inp.get_attribute("name") or ""
                    # Skip standard fields already handled
                    if any(kw in (inp_id + name).lower() for kw in ["first", "last", "email", "phone", "name"]):
                        continue
                    if not inp.input_value():
                        label_el = page.query_selector(f"label[for='{inp_id}']") if inp_id else None
                        label = label_el.inner_text() if label_el else name
                        if label:
                            answer = generate_answer(label, candidate)
                            inp.fill(answer[:100])  # cap length for text inputs
                except Exception:
                    pass
        except Exception:
            pass

        # Yes/No radios — default Yes
        try:
            radios = page.query_selector_all("input[type='radio'][value='yes'], input[type='radio'][value='Yes']")
            for r in radios:
                if not r.is_checked():
                    r.check()
        except Exception:
            pass

        # Numeric fields (years of experience etc.) — fill 1 if empty
        try:
            num_inputs = page.query_selector_all("input[type='number']")
            for ni in num_inputs:
                if not ni.input_value():
                    ni.fill("1")
        except Exception:
            pass

    def _click_next_button(self) -> bool:
        """Click Continue / Next / Submit button."""
        selectors = [
            "button:has-text('Continue')",
            "button:has-text('Next')",
            "button:has-text('Submit')",
            "button:has-text('Review')",
            "button[aria-label*='continue']",
            "button.ia-continueButton",
            "button[data-testid*='apply']",
        ]
        for sel in selectors:
            try:
                btn = self.page.query_selector(sel)
                if btn and btn.is_visible() and btn.is_enabled():
                    btn.click()
                    return True
            except Exception:
                continue
        return False


# ──────────────────────────────────────────────
# MAIN PIPELINE
# ──────────────────────────────────────────────
def main():
    log.info("=" * 55)
    log.info("  🤖 AI-Powered Job Application Bot — Starting")
    log.info("=" * 55)

    # 1. Scrape jobs
    jobs = fetch_jobs(CONFIG)
    if not jobs:
        log.error("No jobs found. Check your internet connection and search config.")
        return

    # 2. AI scoring
    jobs = score_jobs_with_ai(jobs, CONFIG["candidate"])

    # 3. Filter by AI score
    qualified = [j for j in jobs if j.get("ai_score", 0) >= CONFIG["min_relevance_score"]]
    qualified.sort(key=lambda x: x.get("ai_score", 0), reverse=True)
    log.info(f"🎯 {len(qualified)}/{len(jobs)} jobs passed AI relevance filter (score ≥ {CONFIG['min_relevance_score']})")

    # Print top picks
    log.info("\n📊 Top AI-Scored Jobs:")
    for j in qualified[:5]:
        log.info(f"   [{j['ai_score']:3d}] {j['title']} @ {j['company']} — {j['ai_reason']}")

    # 4. Auto-apply with Playwright
    bot = IndeedApplyBot(CONFIG)
    bot.start()
    bot.login()

    already_applied = load_applied(CONFIG["applied_log"])
    for job in qualified:
        if bot.session_count >= CONFIG["max_applications"]:
            log.info("🏁 Reached max applications cap.")
            break
        if job["job_id"] in already_applied:
            continue
        bot.apply_to_job(job)
        time.sleep(CONFIG["delay_between_apps"])

    bot.stop()
    log.info(f"\n🏆 Session complete — Applied to {bot.session_count} jobs this run.")
    log.info(f"📁 Full log: logs/  |  Applied jobs: {CONFIG['applied_log']}")


if __name__ == "__main__":
    main()
