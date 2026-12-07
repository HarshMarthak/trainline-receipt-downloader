# Trainline receipt downloader

This local helper opens Trainline in a visible browser so you can sign in yourself. It does not ask for or save your Trainline password. After you navigate to **My Bookings**, it checks the **Past trips** and **Upcoming trips** lists, matches the travel date and exact ticket price you enter, opens each matching booking, and saves its **Expense receipt** PDF.

## Setup

From this folder, install the dependency and its Chromium browser:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
```

## Run

```powershell
.\.venv\Scripts\python.exe download_receipts.py
```

Enter the inclusive travel-date range as `YYYY-MM-DD`, the exact price (for example `12.00`), and an output folder. The default is `trainline-receipts` in the current directory. Sign in in the opened browser and navigate to **My Bookings**; the scan starts when the bookings list is detected.

The script skips files that already exist. If a booking's displayed date does not include a year and the requested range makes the year ambiguous, it will not download that receipt; it reports the booking for review instead.

Each run also creates or refreshes `invoice_index.xlsx` in the output folder. It contains exactly two columns—PDF file name and invoice number—read from every receipt PDF in that folder.

You can pass those values as command-line options instead. With options supplied, the browser waits up to 10 minutes for you to sign in and open **My Bookings**, then starts automatically:

```powershell
.\.venv\Scripts\python.exe download_receipts.py --start-date 2026-07-01 --end-date 2026-12-07 --price 12.00 --output-dir output
```

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest
```

Trainline may change its page layout. If the script cannot find a booking or an **Expense receipt** link, it stops with a clear message rather than silently treating that receipt as downloaded.

Downloaded PDFs and `invoice_index.xlsx` are stored outside version control by default. Do not commit personal receipts or browser session data.
