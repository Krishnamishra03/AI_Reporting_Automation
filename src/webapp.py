"""
Local web page: give a PDF + prompt, it goes to Copilot as TEXT, and the answer
comes back as an Excel file in a new folder.

Flow when you click "Run":
  1. Your PDF is saved and its FULL text is extracted (every page, every word).
  2. A real browser opens Copilot (persistent profile, so you stay logged in).
  3. We paste your prompt + the whole PDF text into the composer - NO file is
     attached (free Copilot blocks sending with attachments), so Send works.
  4. We wait for Copilot's answer and read it back.
  5. The answer is written to an Excel file in a brand-new folder under
     data/output/, and a download link appears on the page.

Run it with:
    .venv\\Scripts\\python.exe -m src.webapp
then open http://127.0.0.1:5000 in your browser.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from flask import (
    Flask,
    abort,
    redirect,
    render_template_string,
    request,
    send_file,
    url_for,
)
from werkzeug.utils import secure_filename

from config.settings import settings
from src.common.logging_config import setup_logging
from src.excel_export import export_answer_to_excel
from src.pdf_source import extract_text, validate_pdf
from src.summarizer.base import SummarizerError
from src.summarizer.copilot_selenium import CopilotSeleniumSummarizer

setup_logging()
log = logging.getLogger(__name__)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50 MB upload cap

_job_lock = threading.Lock()
_status: dict = {"state": "idle", "message": "", "pdf": "", "excel": "", "ts": 0.0}


PAGE = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>PDF &rarr; Copilot &rarr; Excel</title>
  <style>
    :root { color-scheme: light dark; }
    body { font-family: system-ui, Segoe UI, Arial, sans-serif; max-width: 640px;
           margin: 40px auto; padding: 0 20px; line-height: 1.5; }
    h1 { font-size: 1.5rem; }
    .card { border: 1px solid #8884; border-radius: 12px; padding: 20px; margin-top: 16px; }
    label { font-weight: 600; display: block; margin: 14px 0 6px; }
    input[type=file], textarea { width: 100%; box-sizing: border-box; padding: 10px;
           border-radius: 8px; border: 1px solid #8886; font-size: 1rem;
           font-family: inherit; background: transparent; color: inherit; }
    textarea { min-height: 150px; resize: vertical; }
    button { margin-top: 18px; padding: 12px 20px; font-size: 1rem; border: 0;
             border-radius: 8px; background: #2563eb; color: #fff; cursor: pointer; }
    button:disabled { opacity: .5; cursor: default; }
    .status { margin-top: 20px; padding: 14px; border-radius: 10px; }
    .status.running { background: #f59e0b22; border: 1px solid #f59e0b88; }
    .status.done    { background: #22c55e22; border: 1px solid #22c55e88; }
    .status.error   { background: #ef444422; border: 1px solid #ef444488; }
    .hint { font-size: .9rem; opacity: .75; }
    a.dl { display: inline-block; margin-top: 10px; font-weight: 600; }
  </style>
</head>
<body>
  <h1>PDF &rarr; Copilot &rarr; Excel</h1>
  <p class="hint">PDF choose karo aur prompt likho. Hum poore PDF ka text nikaal ke
     prompt ke saath Copilot me bhejenge (no attachment), answer ko Excel bana
     ke naye folder me save kar denge.</p>

  <div class="card">
    <form method="post" action="{{ url_for('submit') }}" enctype="multipart/form-data">
      <label for="pdf">1. PDF file</label>
      <input id="pdf" type="file" name="pdf" accept="application/pdf" required>

      <label for="prompt">2. Prompt</label>
      <textarea id="prompt" name="prompt" required>{{ default_prompt }}</textarea>

      <button type="submit" {{ "disabled" if running else "" }}>
        {{ "Chal raha hai..." if running else "Run (Copilot → Excel)" }}
      </button>
    </form>
  </div>

  {% if status.state != "idle" %}
  <div class="status {{ status.state }}">
    <strong>{{ status.state|capitalize }}:</strong> {{ status.message }}
    {% if status.pdf %}<br><span class="hint">PDF: {{ status.pdf }}</span>{% endif %}
    {% if status.excel %}
      <br><a class="dl" href="{{ url_for('download') }}">&#128229; Excel download karo</a>
      <br><span class="hint">{{ status.excel }}</span>
    {% endif %}
  </div>
  {% if status.state == "running" %}
  <p class="hint">Ye page apne aap refresh hoga... (Copilot ka answer aane me thoda time lagta hai)</p>
  <script>setTimeout(function(){ location.href="{{ url_for('index') }}"; }, 4000);</script>
  {% endif %}
  {% endif %}
</body>
</html>
"""


def _default_prompt() -> str:
    try:
        return settings.load_prompt()
    except Exception:
        return "Neeche diye PDF report ke text ko padho aur ek executive summary do."


def _run_job(pdf_path: Path, prompt: str) -> None:
    summ = None
    try:
        _status.update(state="running", message="PDF ka text nikaal rahe hain...",
                       pdf=pdf_path.name, excel="", ts=time.time())

        v = validate_pdf(pdf_path)
        if not v.ok:
            _status.update(state="error", message=f"PDF problem: {v.reason}", ts=time.time())
            return

        pdf_text = extract_text(pdf_path)
        if not pdf_text.strip():
            _status.update(state="error",
                           message="PDF me text nahi mila (shayad scanned image PDF hai).",
                           ts=time.time())
            return

        message = (
            f"{prompt}\n\n"
            f"===== PDF REPORT TEXT START =====\n"
            f"{pdf_text}\n"
            f"===== PDF REPORT TEXT END ====="
        )

        _status.update(state="running",
                       message="Copilot khul raha hai, prompt + PDF text bhej rahe hain...",
                       ts=time.time())
        summ = CopilotSeleniumSummarizer()
        answer = summ.summarize_text(message)

        _status.update(state="running", message="Answer mil gaya, Excel bana rahe hain...",
                       ts=time.time())
        xlsx = export_answer_to_excel(answer, pdf_path.name)

        _status.update(
            state="done",
            message="Ho gaya! Copilot ka answer Excel me save ho gaya.",
            excel=str(xlsx),
            ts=time.time(),
        )
    except SummarizerError as exc:
        log.exception("Copilot text-mode failed")
        _status.update(state="error", message=str(exc), ts=time.time())
    except Exception as exc:  # noqa: BLE001
        log.exception("Unexpected error")
        _status.update(state="error", message=f"Unexpected error: {exc}", ts=time.time())
    finally:
        if summ is not None:
            summ.close()  # free the browser profile for the next run
        _job_lock.release()


@app.route("/")
def index():
    running = _status["state"] == "running"
    return render_template_string(
        PAGE, status=_status, running=running, default_prompt=_default_prompt()
    )


@app.route("/submit", methods=["POST"])
def submit():
    file = request.files.get("pdf")
    prompt = (request.form.get("prompt") or "").strip()

    if not file or not file.filename:
        _status.update(state="error", message="Koi PDF select nahi hui.", ts=time.time())
        return redirect(url_for("index"))
    if not prompt:
        _status.update(state="error", message="Prompt khaali hai.", ts=time.time())
        return redirect(url_for("index"))

    if not _job_lock.acquire(blocking=False):
        _status.update(state="error",
                       message="Pehle wali request abhi chal rahi hai, thoda ruko.",
                       ts=time.time())
        return redirect(url_for("index"))

    settings.ensure_dirs()
    safe_name = secure_filename(file.filename) or "upload.pdf"
    if not safe_name.lower().endswith(".pdf"):
        safe_name += ".pdf"
    dest = settings.pdf_input_dir / f"{int(time.time())}_{safe_name}"
    file.save(str(dest))
    log.info("Saved upload to %s", dest)

    threading.Thread(target=_run_job, args=(dest, prompt), daemon=True).start()
    return redirect(url_for("index"))


@app.route("/download")
def download():
    path = _status.get("excel")
    if not path or not Path(path).exists():
        abort(404)
    return send_file(path, as_attachment=True, download_name="summary.xlsx")


def main() -> None:
    settings.ensure_dirs()
    print("\n  PDF -> Copilot -> Excel")
    print("  Open:  http://127.0.0.1:5000\n")
    app.run(host="127.0.0.1", port=5000, debug=False)


if __name__ == "__main__":
    main()
