# PDF → Copilot → Database → Executive Email Automation

Automated pipeline that picks a PDF from a folder, uploads it to **Microsoft
Copilot** (via Selenium), asks for a structured executive summary, stores the
result in a **database**, and emails the summary to executives.

```
data/input/*.pdf
   → fully-copied check → SHA-256 hash → duplicate check → validate
   → Selenium uploads to Copilot + sends prompt → wait for answer
   → parse JSON → store in DB → build HTML email → send (dry-run first)
   → move PDF to data/archive/
```

---

## Project structure

```
autom/
├─ config/
│  ├─ settings.py            # all settings, read from .env
│  └─ prompt_template.txt    # the prompt sent to Copilot
├─ src/
│  ├─ main.py                # orchestrator (entry point)
│  ├─ pdf_source.py          # find / validate / hash / archive PDFs
│  ├─ common/logging_config.py
│  ├─ database/              # SQLAlchemy models, session, repository
│  ├─ summarizer/
│  │  ├─ base.py             # Summarizer interface (pluggable backend)
│  │  ├─ copilot_selenium.py # Selenium + Copilot implementation
│  │  └─ schema.py           # Pydantic ExecutiveSummary + JSON parser
│  └─ email_sender/
│     ├─ sender.py           # SMTP + Jinja2
│     └─ templates/executive_summary.html
├─ data/
│  ├─ input/                 # drop PDFs here
│  └─ archive/               # processed PDFs land here
├─ logs/                     # app.log + error screenshots
├─ .env.example              # copy to .env and fill in
└─ requirements.txt
```

---

## Setup (step by step)

### 1. Install Python + dependencies
Python 3.12 recommended.

```powershell
cd D:\autom
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Create your `.env`
```powershell
copy .env.example .env
```
Then open `.env` and set at least: `COPILOT_URL`, `EMAIL_*`, and keep
`EMAIL_DRY_RUN=true` for now.

### 3. Log in to Copilot ONCE (manual)
The script uses a **dedicated browser profile** (`BROWSER_USER_DATA_DIR`) so your
Microsoft login is remembered. The first time, keep `BROWSER_HEADLESS=false`,
run the script, and **log in to Copilot manually in the window that opens**.
After that, the session is reused automatically.

> The script never types your Microsoft password — login stays fully in your hands.

### 4. Drop a PDF and run
```powershell
# put a report in data\input\, then:
python -m src.main
```

---

## Hinglish walkthrough (kaise kaam karta hai)

- **`data/input/` me PDF daalo.** `pdf_source.py` usse uthata hai, check karta hai
  ki file poori copy ho gayi (size stable), SHA-256 hash banata hai (duplicate na
  ho), aur PyMuPDF se validate karta hai (corrupt ya password-protected to nahi).
- **`copilot_selenium.py`** browser kholta hai (aapke saved login ke saath),
  Copilot me PDF upload karta hai, prompt bhejta hai, aur jab tak jawab aata
  rehta hai tab tak wait karta hai. "Jawab poora hua" ka pata is se lagता hai ki
  response text kuch second tak change hona band ho jaye.
- **`schema.py`** us jawab me se JSON nikaal kar ek structured summary banata hai.
  Agar JSON na mile to bhi raw text store aur email ho jata hai — kuch loss nahi.
- **`database/`** sab kuch SQLite me save karta hai: PDF record, summary, email
  log, error log. Baad me SQL Server pe jaana ho to bas `.env` me `DATABASE_URL`
  badalna hai — code same rehta hai.
- **`email_sender/`** ek saaf HTML email banata hai aur executives ko bhejta hai.
  **Pehle DRY RUN mode** me chalta hai (sirf log karta hai, bhejta nahi) taaki
  aap content verify kar lo. Ready ho to `.env` me `EMAIL_DRY_RUN=false`.
- **`main.py`** sab ko jodta hai aur har PDF ko ek-ek karke process karta hai.
  Browser ek hi baar khulta hai poore batch ke liye.

---

## ⚠️ Important notes

1. **Copilot selectors change.** Microsoft apni UI badalta rehta hai. Agar upload
   ya response step fail ho, `logs/screenshots/` me screenshot dekho aur `.env`
   ke `COPILOT_*_SELECTOR` values update karo. Yehi sabse common maintenance point
   hai browser-automation me.
2. **Automating a logged-in Copilot session** may be subject to your
   organization's Microsoft 365 usage policies — confirm it's allowed in your org.
3. **Email safety.** `EMAIL_DRY_RUN=true` rehta hai jab tak aap khud `false` na
   karo, taaki galti se executives ko mail na chala jaye.
4. **Secrets.** Real `.env` kabhi git me commit mat karna (already in `.gitignore`).

---

## Where to extend next
- Live folder watching (Watchdog) instead of a one-shot scan.
- An approval step before real emails (status `summarized` → manual approve → send).
- A Streamlit dashboard reading the SQLite tables.
- Swap the summarizer backend by implementing `Summarizer` (e.g. Azure OpenAI) —
  nothing else in the pipeline changes.
