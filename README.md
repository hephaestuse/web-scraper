# Local Streamlit Contact Scraper

A local Python web application that lets you enter a Google search query, fetch organic results through SerpApi, render each result with Playwright, and extract contact details with regex-based parsing.

The app extracts contact details from the home page plus discovered header/footer/about/contact-style pages, then displays results in a sortable Streamlit table and exports them as CSV or JSON.

## Features

- Streamlit browser UI with a search input and **Start Scraping** button.
- SerpApi-backed Google Search result discovery.
- Playwright rendering for JavaScript-heavy websites.
- Contact extraction from header, footer, address, main/body content, and internal about/contact/support/legal pages.
- Regex-based email and phone extraction with optional `phonenumbers` validation/classification.
- Progress updates such as `Processing [5/100]: example.com`.
- Per-site error handling so one failing website does not crash the whole run.
- Results table with `Domain`, `Phones`, `Mobiles`, `Emails`, and `Error` columns.
- CSV and JSON downloads.

## Project structure

```text
app.py            # Streamlit GUI
scraper.py        # SerpApi search + Playwright scraping workflow
extractors.py     # Regex, HTML parsing, contact link discovery
requirements.txt  # Python dependencies
README.md         # Setup and usage instructions
```

## Install dependencies

From the project directory, install Python packages:

```bash
pip install -r requirements.txt
```

Install Playwright browser binaries:

```bash
playwright install
```

If you are on Linux and Playwright reports missing system libraries, run:

```bash
playwright install-deps
```

## Set your SerpApi key securely

You have two local options:

### Option 1: Environment variable (recommended)

macOS/Linux:

```bash
export SERPAPI_API_KEY="your_serpapi_key_here"
```

Windows PowerShell:

```powershell
$env:SERPAPI_API_KEY="your_serpapi_key_here"
```

Then start Streamlit from the same terminal session.

### Option 2: Streamlit password field

Run the app and paste your key into the **SerpApi API key** field in the sidebar. Streamlit masks this field in the UI. Avoid committing secrets to source control.

## Run the app

```bash
streamlit run app.py
```

Streamlit will print a local URL such as `http://localhost:8501` and usually opens it automatically in your browser.

## Usage

1. Enter your SerpApi key in the sidebar or set `SERPAPI_API_KEY` before launching.
2. Enter a search query, for example: `dentists in Denver contact email`.
3. Choose how many sites to process.
4. Click **Start Scraping**.
5. Watch the progress indicator and table update.
6. Download results with **Download CSV** or **Download JSON**.

## Notes and responsible use

- Respect website terms of service, robots policies, rate limits, and privacy laws that apply to your use case.
- The scraper is intentionally conservative: it processes one site at a time and keeps going when individual pages fail.
- Mobile classification is best-effort. When phone numbers do not include country codes, the app uses the sidebar's default phone region (default: `US`).
