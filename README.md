# Legal Metrology Label Compliance Checker

Prototype system for **PS ID 26034 (Ministry of Consumer Affairs)** — automated
checking of packaged-commodity labels against the **Legal Metrology (Packaged
Commodities) Rules, 2011**, using OCR + a configurable rule engine.

Upload one or more photos of a product's different sides (front, back,
ingredients panel, MRP sticker) and the system:

1. Extracts text from every photo (OCR, with automatic orientation correction
   and adaptive preprocessing for glossy/busy packaging)
2. Combines the text across all photos and pulls out mandatory declarations
   (MRP, net quantity, mfg date, manufacturer address, etc.)
3. Checks each declaration against `rules_engine/rules.json`
4. Shows a scored compliance report with annotated photos, and a downloadable
   PDF

## Setup

```bash
# 1. System dependency: Tesseract OCR
sudo apt-get install tesseract-ocr        # Debian/Ubuntu
# brew install tesseract                  # macOS

# 2. Python dependencies
pip install -r requirements.txt

# 3. Run
python3 app.py
```

Then open **http://localhost:5000**.

## Deploying online (Render.com — recommended)

**Do not deploy this to Vercel.** Vercel's Python runtime is serverless and
stateless: it has no system-level Tesseract binary, and SQLite / uploaded
photos need a writable, persistent-during-runtime filesystem, which
serverless functions don't provide. No amount of code change fixes this —
it's a platform mismatch, not a bug.

**Render.com** runs this as a normal long-lived web service (not a
serverless function), so Tesseract and file storage both work as expected.
It has a free tier and a `render.yaml` is already included in this repo.

1. Push this repo to GitHub
2. Go to [render.com](https://render.com) → **New +** → **Web Service** →
   connect your GitHub repo
3. Render will auto-detect `render.yaml` — leave the defaults and click
   **Create Web Service** (this installs `tesseract-ocr` as a system package
   during build, then starts the app with `gunicorn`)
4. Wait for the build (~2-3 min the first time), then open the given
   `*.onrender.com` URL

**Note:** the free tier's disk is not persistent across redeploys/restarts —
scan history, uploaded photos, and generated PDFs reset each time the service
restarts. That's fine for a hackathon demo; for real persistence later,
attach a Render Disk (paid) or move to Postgres + S3-style object storage.

## Project structure

```
app.py                     Flask entry point — wires OCR, rules, DB, reports together
ocr/extractor.py           Image → text + word bounding boxes (OpenCV + Tesseract)
rules_engine/
  engine.py                 Runs each rule against the OCR result
  rules.json                Declarative list of Legal Metrology rules
database/db.py             SQLite persistence for scan history
reports/
  annotate.py                Draws pass/fail boxes on the original photos
  generator.py                Builds the downloadable PDF report
templates/                 Jinja2 HTML pages (upload, report, dashboard, rules)
static/                    CSS, JS, and generated annotated images
uploads/                   Uploaded photos are saved here (gitignored)
generated_reports/         Generated PDFs are saved here (gitignored)
```

## Notes on OCR accuracy

- Best results come from **clear, well-lit, straight-on photos** — especially
  of the **back panel**, where most mandatory declarations (MRP, mfg date,
  address, ingredients) actually live. Front panels are mostly branding/
  graphics and often don't carry these declarations at all.
- The system tries multiple preprocessing strategies per photo automatically
  and picks whichever gives the highest OCR confidence.
- If a photo is too blurry, at too sharp an angle, or has heavy glare, the
  report will show an **"OCR quality warning"** banner — treat FAIL results
  on that report with caution and consider re-scanning with a better photo.
- Each report has a collapsible **"Debug: Raw OCR text"** section showing
  exactly what text was extracted, useful for diagnosing whether a failure is
  an OCR issue or a genuine missing declaration.

## Disclaimer

This is a hackathon prototype. The font-size/readability check is a
pixel-ratio heuristic, not a calibrated physical measurement — it does not
replace manual verification by a Legal Metrology officer.
