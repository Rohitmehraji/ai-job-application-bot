# 🤖 AI-Powered Job Application Bot

An intelligent automation tool that combines **AI job relevance scoring** with **browser automation** to auto-apply to jobs on Indeed.

---

## 🧠 AI Integration

This is not just a scraper — Claude AI is embedded in **two key steps**:

| Step | AI Role |
|---|---|
| **Job Filtering** | Claude scores every job 0–100 for candidate-JD match. Only high-scoring jobs are applied to. |
| **Form Answering** | Claude reads each form question and generates a personalized, context-aware answer from the candidate profile. |

This prevents spamming irrelevant roles and produces human-quality answers — not generic templates.

---

## 🔄 Full Pipeline Flow

```
┌─────────────────────────────────────────────────────────────┐
│                    AI JOB APPLICATION BOT                    │
└─────────────────────────────────────────────────────────────┘
         │
         ▼
┌─────────────────┐
│  1. JOB SCRAPE  │  JobSpy fetches Indeed Easy Apply jobs
│  (JobSpy)       │  by keyword + location + recency filter
└────────┬────────┘
         │  Raw job list (title, company, description, URL)
         ▼
┌─────────────────┐
│  2. AI SCORING  │  Claude reads each JD + candidate profile
│  (Claude AI)    │  Returns score 0-100 + reason per job
└────────┬────────┘
         │  Filtered list (only score ≥ 65)
         ▼
┌─────────────────┐
│  3. AUTO-APPLY  │  Playwright opens Indeed in Chrome
│  (Playwright)   │  Clicks Easy Apply, fills form steps:
│                 │    • Standard fields (name, email, phone)
│                 │    • Resume upload (PDF)
│                 │    • AI-generated answers for open questions
│                 │    • Yes/No radios, numeric inputs
│                 │  Submits and confirms
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  4. LOGGING     │  applied_jobs.json — persistent, prevents
│                 │  duplicate applications across runs  
│                 │  run_YYYYMMDD.log — full session log  
└─────────────────┘
```

---

## ⚙️ Setup

### 1. Install dependencies
```bash
pip install -r requirements.txt
playwright install chromium
```

### 2. Set environment variables
```bash
# Linux/macOS
export ANTHROPIC_API_KEY="sk-ant-..."
export INDEED_EMAIL="your@email.com"
export INDEED_PASSWORD="yourpassword"
export RESUME_PATH="resume.pdf"

# Windows CMD
set ANTHROPIC_API_KEY=sk-ant-...
set INDEED_EMAIL=your@email.com
set INDEED_PASSWORD=yourpassword
```

### 3. Place your resume
```bash
cp /path/to/resume.pdf ./resume.pdf
```

### 4. Edit candidate profile in `bot.py`
```python
"candidate": {
    "name":       "Your Name",
    "skills":     "Python, LangChain, ...",
    "experience": "1 year",
    "education":  "B.Tech IT, ...",
    "summary":    "Brief professional summary...",
}
```

### 5. Run
```bash
python bot.py
```

---

## 📁 Project Structure

```
ai_job_bot/
├── bot.py              # Main source code
├── resume.pdf          # Your resume (add this)
├── requirements.txt    # Dependencies
├── README.md
└── logs/
    ├── applied_jobs.json          # Persistent applied jobs log
    └── run_YYYYMMDD_HHMMSS.log    # Session logs
```

---

## 📊 Sample Output

```
🤖 Sending 43 jobs to Claude for relevance scoring...
✅ AI scoring complete

🎯 18/43 jobs passed AI relevance filter (score ≥ 65)

📊 Top AI-Scored Jobs:
   [ 91] AI/ML Engineer @ DataVerse — RAG + LangChain match
   [ 88] LLM Developer @ Cognitech — HuggingFace directly mentioned
   [ 85] ML Intern @ StartupHub — transformers experience aligns

📨 Applying: AI/ML Engineer @ DataVerse (Score: 91)
   ✅ Confirmed submitted!

🏆 Session complete — Applied to 3 jobs this run.
```

---

## ✅ Features

| Feature | Implementation |
|---|---|
| Job scraping | JobSpy → Indeed Easy Apply filter |
| AI relevance scoring | Claude (`claude-haiku`) — batch scoring |
| AI form answers | Claude — per-question answer generation |
| Resume upload | Playwright `set_input_files()` |
| Multi-step form handling | Loop with step detection |
| Duplicate prevention | `applied_jobs.json` keyed by job_id |
| Bot detection avoidance | Playwright stealth flags, real UA |
| Error handling | try/catch every step, graceful skip |
| Configurable limits | `max_applications`, `min_relevance_score` |
| Structured logging | JSON log + timestamped .log file |

---

## ⚠️ Notes

- **CAPTCHA**: Run with `headless: False` on first use. Solve any CAPTCHA manually at login, bot handles rest.
- **API Key**: Get free Anthropic API key at [console.anthropic.com](https://console.anthropic.com)
- **Rate limits**: `delay_between_apps = 4` seconds is set to avoid being flagged.
- **Extend**: Add Naukri/LinkedIn by subclassing the bot pattern in `bot.py`.

---

*Submission for Automated Job Application Assignment | Rohit Kumar*
