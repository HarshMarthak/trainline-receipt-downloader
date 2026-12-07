from __future__ import annotations

import asyncio
import argparse
import re
import sys
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any


MONTHS = {
    name.lower(): number
    for number, names in enumerate(
        [
            (),
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ]
    )
    for name in names
}

MONTH_PATTERN = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|"
    r"Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|"
    r"Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
DATE_RE = re.compile(
    r"\b(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\w*\s+)?"
    rf"(?P<day>0?[1-9]|[12]\d|3[01])\s+(?P<month>{MONTH_PATTERN})"
    r"(?:\s+(?P<year>20\d{2}))?\b",
    re.IGNORECASE,
)
AMOUNT_RE = re.compile(
    r"(?:£|€|\$)\s*(?P<amount>\d{1,3}(?:,\d{3})*(?:\.\d{2})?|\d+(?:\.\d{2})?)"
)
INVOICE_NUMBER_RE = re.compile(
    r"(?im)^\s*Invoice\s+number\s*:\s*([A-Z0-9][A-Z0-9-]*)\s*$"
)


@dataclass(frozen=True)
class Booking:
    index: int
    text: str
    signature: str
    dom_key: str
    travel_date: date | None
    price: Decimal | None


def parse_travel_date(text: str, start: date, end: date) -> date | None:
    """Return a travel date only when the visible booking text identifies it unambiguously."""
    match = DATE_RE.search(text)
    if not match:
        return None

    month = MONTHS.get(match.group("month").lower())
    if month is None:
        return None
    day = int(match.group("day"))
    explicit_year = match.group("year")
    if not explicit_year:
        year_hints = [
            (int(candidate.group("year")), int(candidate.group("day")),
             MONTHS.get(candidate.group("month").lower()))
            for candidate in DATE_RE.finditer(text)
            if candidate.group("year")
        ]
        matching_hint = next(
            (
                year
                for year, hint_day, hint_month in year_hints
                if hint_day == day and hint_month == month
            ),
            None,
        )
        if matching_hint is not None:
            explicit_year = str(matching_hint)
        elif year_hints:
            return None
    if explicit_year:
        try:
            candidate = date(int(explicit_year), month, day)
        except ValueError:
            return None
        return candidate

    candidates: list[date] = []
    for year in range(start.year, end.year + 1):
        try:
            candidate = date(year, month, day)
        except ValueError:
            continue
        if start <= candidate <= end:
            candidates.append(candidate)
    return candidates[0] if len(candidates) == 1 else None


def parse_price(text: str) -> Decimal | None:
    match = AMOUNT_RE.search(text)
    if not match:
        return None
    try:
        return Decimal(match.group("amount").replace(",", ""))
    except InvalidOperation:
        return None


def _prompt_date(label: str) -> date:
    while True:
        value = input(f"{label} date (YYYY-MM-DD): ").strip()
        try:
            return date.fromisoformat(value)
        except ValueError:
            print("Enter a valid date in YYYY-MM-DD format.")


def _prompt_price() -> Decimal:
    while True:
        value = input("Exact ticket price (for example 12.00): ").strip()
        try:
            price = Decimal(value)
            if price < 0 or price.as_tuple().exponent < -2:
                raise InvalidOperation
            return price
        except (InvalidOperation, ValueError):
            print("Enter a valid non-negative price with at most two decimal places.")


def _booking_scan_script() -> str:
    return r"""
    () => {
      const amountPattern = /[£€$]\s*\d[\d,]*(?:\.\d{2})?/;
      const datePattern = /\b(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\w*\s+)?\d{1,2}\s+[A-Za-z]+/i;
      const controls = [...document.querySelectorAll('a, button, [role="button"]')]
        .filter((el) => (el.innerText || el.getAttribute('aria-label') || '')
          .trim().replace(/\s+/g, ' ').toLowerCase() === 'manage booking');
      const results = [];
      const seen = new Set();
      const occurrences = new Map();
      for (const control of controls) {
        let node = control;
        let chosen = null;
        for (let depth = 0; node && depth < 12; depth += 1, node = node.parentElement) {
          const text = (node.innerText || '').trim().replace(/\s+/g, ' ');
          if (text.length > 30 && text.length < 5000 &&
              amountPattern.test(text) && datePattern.test(text)) {
            chosen = node;
            break;
          }
        }
        if (!chosen || seen.has(chosen)) continue;
        seen.add(chosen);
        const index = results.length;
        const text = (chosen.innerText || '').trim().replace(/\s+/g, ' ');
        const occurrence = occurrences.get(text) || 0;
        occurrences.set(text, occurrence + 1);
        const key = `${encodeURIComponent(text)}~${occurrence}`;
        control.setAttribute('data-trainline-manage-index', String(index));
        control.setAttribute('data-trainline-manage-key', key);
        chosen.setAttribute('data-trainline-card-index', String(index));
        results.push({index, text, key, occurrence});
      }

      const scrollers = [...document.querySelectorAll('*')]
        .filter((el) => el.scrollWidth > el.clientWidth + 40 &&
          el.clientWidth > 100 && el.clientHeight > 80 &&
          getComputedStyle(el).overflowX !== 'visible');
      let moved = false;
      for (const el of scrollers) {
        if (el.scrollLeft + el.clientWidth < el.scrollWidth - 5) {
          el.scrollLeft = Math.min(el.scrollLeft + Math.max(200, el.clientWidth * 0.8),
            el.scrollWidth);
          moved = true;
        }
      }
      if (!scrollers.length && window.scrollY + window.innerHeight < document.body.scrollHeight - 5) {
        window.scrollBy(0, Math.max(300, window.innerHeight * 0.75));
        moved = true;
      }
      return {cards: results, moved};
    }
    """


def _tag_current_bookings_script() -> str:
    return r"""
    () => {
      const controls = [...document.querySelectorAll('a, button, [role="button"]')]
        .filter((el) => (el.innerText || el.getAttribute('aria-label') || '')
          .trim().replace(/\s+/g, ' ').toLowerCase() === 'manage booking');
      const occurrences = new Map();
      for (const control of controls) {
        let node = control;
        let chosen = null;
        for (let depth = 0; node && depth < 12; depth += 1, node = node.parentElement) {
          const text = (node.innerText || '').trim().replace(/\s+/g, ' ');
          if (text.length > 30 && text.length < 5000 &&
              /[£€$]\s*\d[\d,]*(?:\.\d{2})?/.test(text) &&
              /\b(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\w*\s+)?\d{1,2}\s+[A-Za-z]+/i.test(text)) {
            chosen = node;
            break;
          }
        }
        if (!chosen) continue;
        const text = (chosen.innerText || '').trim().replace(/\s+/g, ' ');
        const occurrence = occurrences.get(text) || 0;
        occurrences.set(text, occurrence + 1);
        control.setAttribute('data-trainline-manage-key',
          `${encodeURIComponent(text)}~${occurrence}`);
      }
    }
    """


async def scan_bookings(page: Any, start: date, end: date) -> list[Booking]:
    found: dict[str, Booking] = {}
    await page.evaluate(
        """() => {
          window.scrollTo(0, 0);
          for (const el of document.querySelectorAll('*')) {
            if (el.scrollWidth > el.clientWidth + 40 &&
                el.clientWidth > 100 && el.clientHeight > 80 &&
                getComputedStyle(el).overflowX !== 'visible') {
              el.scrollLeft = 0;
            }
          }
        }"""
    )
    await page.wait_for_timeout(50)
    script = _booking_scan_script()
    for _ in range(40):
        result = await page.evaluate(script)
        occurrences: dict[str, int] = {}
        for item in result["cards"]:
            text = item["text"]
            base_signature = re.sub(r"\s+", " ", text).strip()
            occurrence = occurrences.get(base_signature, 0)
            occurrences[base_signature] = occurrence + 1
            signature = f"{base_signature}\x00{occurrence}"
            found[signature] = Booking(
                index=item["index"],
                text=text,
                signature=signature,
                dom_key=item["key"],
                travel_date=parse_travel_date(text, start, end),
                price=parse_price(text),
            )
        if not result["moved"]:
            break
        await page.wait_for_timeout(50)
    else:
        print("Stopped scanning after 40 page/slider scrolls.")
    return list(found.values())


def _safe_filename(value: str) -> str:
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", value)
    value = re.sub(r"\s+", " ", value).strip(" .-")
    return value[:150] or "trainline-receipt"


def receipt_filename(travel_date: date, occurrence: int = 1) -> str:
    if occurrence < 1:
        raise ValueError("Receipt occurrence must be at least 1.")
    suffix = f"-{occurrence}" if occurrence > 1 else ""
    return f"{travel_date:%d-%m-%Y}{suffix}.pdf"


def extract_invoice_number(text: str) -> str:
    match = INVOICE_NUMBER_RE.search(text)
    if not match:
        raise ValueError("PDF does not contain a recognizable invoice number.")
    return match.group(1)


def create_invoice_workbook(output_dir: Path) -> Path:
    from openpyxl import Workbook
    from openpyxl.worksheet.table import Table, TableStyleInfo
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    pdfs = sorted(output_dir.glob("*.pdf"), key=lambda path: path.name.casefold())
    rows: list[tuple[str, str]] = []
    for pdf_path in pdfs:
        try:
            text = "\n".join(page.extract_text() or "" for page in PdfReader(pdf_path).pages)
            invoice_number = extract_invoice_number(text)
        except (OSError, ValueError, PdfReadError) as exc:
            raise RuntimeError(
                f"Could not read the invoice number from {pdf_path.name}: {exc}"
            ) from exc
        rows.append((pdf_path.name, invoice_number))

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Receipts"
    worksheet.append(["File name", "Invoice number"])
    for row in rows:
        worksheet.append(row)
    worksheet.freeze_panes = "A2"
    worksheet.column_dimensions["A"].width = 24
    worksheet.column_dimensions["B"].width = 22
    if rows:
        table = Table(displayName="ReceiptsTable", ref=f"A1:B{len(rows) + 1}")
        table.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium2",
            showFirstColumn=False,
            showLastColumn=False,
            showRowStripes=True,
            showColumnStripes=False,
        )
        worksheet.add_table(table)
    workbook_path = output_dir / "invoice_index.xlsx"
    workbook.save(workbook_path)
    return workbook_path


class MissingExpenseReceiptError(RuntimeError):
    pass


async def _select_tab(page: Any, name: str) -> bool:
    locator = page.get_by_text(name, exact=True).first
    if await locator.count() == 0:
        return False
    await locator.click()
    await page.wait_for_timeout(500)
    return True


async def _wait_for_bookings(page: Any, timeout_seconds: int = 600) -> bool:
    print(
        "\nSign in to Trainline in the opened browser, then navigate to My Bookings. "
        "The scan will start automatically when the bookings list is ready."
    )
    for _ in range(timeout_seconds):
        if (
            await page.get_by_text("Manage booking", exact=True).count() > 0
            and await page.get_by_text("Past trips", exact=True).count() > 0
        ):
            return True
        await page.wait_for_timeout(1000)
    return False


async def _download_receipt(page: Any, context: Any, destination: Path) -> None:
    from playwright.async_api import TimeoutError as PlaywrightTimeoutError

    receipt = page.get_by_text(re.compile(r"^Expense receipt$", re.IGNORECASE)).first
    try:
        await receipt.wait_for(state="visible", timeout=5000)
    except PlaywrightTimeoutError as exc:
        raise MissingExpenseReceiptError(
            "The booking detail page has no visible Expense receipt link."
        ) from exc

    before_pages = set(context.pages)
    download = None
    try:
        async with page.expect_download(timeout=10000) as download_info:
            await receipt.click()
        download = await download_info.value
    except PlaywrightTimeoutError:
        pass

    if download is not None:
        temporary = destination.with_suffix(".pdf.part")
        await download.save_as(str(temporary))
        if temporary.read_bytes()[:5] != b"%PDF-":
            temporary.unlink(missing_ok=True)
            raise RuntimeError("The downloaded expense receipt was not a PDF.")
        temporary.replace(destination)
        return

    new_pages = [candidate for candidate in context.pages if candidate not in before_pages]
    pdf_url = next(
        (
            candidate.url
            for candidate in new_pages
            if candidate.url and candidate.url != "about:blank"
        ),
        page.url if page.url.lower().endswith(".pdf") else None,
    )
    if not pdf_url:
        raise RuntimeError(
            "Clicking Expense receipt did not produce a download or open a PDF page."
        )
    response = await context.request.get(pdf_url)
    if not response.ok:
        raise RuntimeError(f"Could not retrieve the receipt PDF (HTTP {response.status}).")
    content = await response.body()
    if not content.startswith(b"%PDF-"):
        raise RuntimeError("The Expense receipt link did not return a PDF.")
    destination.write_bytes(content)
    for candidate in new_pages:
        await candidate.close()


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Download Trainline expense receipts.")
    parser.add_argument("--start-date", type=date.fromisoformat, help="Inclusive travel date (YYYY-MM-DD).")
    parser.add_argument("--end-date", type=date.fromisoformat, help="Inclusive travel date (YYYY-MM-DD).")
    parser.add_argument("--price", type=Decimal, help="Exact ticket price, for example 12.00.")
    parser.add_argument("--output-dir", type=Path, help="Folder where receipt PDFs are saved.")
    parser.add_argument("--browser", choices=("brave", "chromium"), default="brave", help="Browser to use.")
    parser.add_argument(
        "--brave-profile",
        type=Path,
        default=Path.home() / "AppData" / "Local" / "BraveSoftware" / "Brave-Browser" / "User Data",
        help="Brave user-data directory containing your existing profile.",
    )
    return parser.parse_args()


async def run(args: argparse.Namespace | None = None) -> int:
    args = args or _arguments()
    start = args.start_date if args.start_date is not None else _prompt_date("Start")
    end = args.end_date if args.end_date is not None else _prompt_date("End")
    if end < start:
        print("The end date must be on or after the start date.")
        return 2
    target_price = args.price if args.price is not None else _prompt_price()
    if target_price < 0 or target_price.as_tuple().exponent < -2:
        print("Price must be non-negative and have at most two decimal places.")
        return 2
    if args.output_dir is not None:
        output_dir = args.output_dir.expanduser()
    else:
        folder_input = input(
            "Folder for PDFs [trainline-receipts in the current directory]: "
        ).strip()
        output_dir = Path(folder_input).expanduser() if folder_input else Path("trainline-receipts")
    output_dir.mkdir(parents=True, exist_ok=True)
    workbook_path = create_invoice_workbook(output_dir)
    print(f"Invoice index: {workbook_path}")

    try:
        from playwright.async_api import async_playwright
        from playwright.async_api import TimeoutError as PlaywrightTimeoutError
    except ImportError:
        print("Playwright is missing. Install it with: pip install -r requirements.txt")
        return 2

    async with async_playwright() as playwright:
        if args.browser == "brave":
            brave_executable = Path(
                "C:/Program Files/BraveSoftware/Brave-Browser/Application/brave.exe"
            )
            if not brave_executable.exists():
                print("Brave was not found at the standard Windows installation path.")
                return 2
            if not args.brave_profile.exists():
                print(f"Brave profile directory was not found: {args.brave_profile}")
                return 2
            try:
                context = await playwright.chromium.launch_persistent_context(
                    str(args.brave_profile),
                    executable_path=str(brave_executable),
                    headless=False,
                    accept_downloads=True,
                )
            except Exception as exc:
                print(
                    "Could not open Brave with the existing profile. "
                    "Make sure Brave is completely closed and try again."
                )
                print(f"Browser error: {exc}")
                return 2
            page = context.pages[0] if context.pages else await context.new_page()
        else:
            browser = await playwright.chromium.launch(headless=False)
            context = await browser.new_context(accept_downloads=True)
            page = await context.new_page()
        await page.goto(
            "https://www.thetrainline.com/my-account/bookings/past",
            wait_until="domcontentloaded",
        )
        downloaded = 0
        skipped: list[str] = []
        date_occurrences: dict[date, int] = {}
        try:
            if not await _wait_for_bookings(page):
                print("Timed out waiting for the My Bookings list.")
                return 1
            if end < date.today():
                tabs = ["Past trips"]
            elif start > date.today():
                tabs = ["Upcoming trips"]
            else:
                tabs = ["Past trips", "Upcoming trips"]
            for tab in tabs:
                if not await _select_tab(page, tab):
                    if tab == "Past trips":
                        print("Could not find the Past trips tab; check that My Bookings is open.")
                    continue
                bookings = await scan_bookings(page, start, end)
                if not bookings:
                    print(
                        f"No booking cards were detected in {tab}. "
                        "Check that My Bookings is open and the list has loaded."
                    )
                    continue
                matches = [
                    booking
                    for booking in bookings
                    if booking.travel_date is not None
                    and start <= booking.travel_date <= end
                    and booking.price == target_price
                ]
                if not matches:
                    print(f"No confident date-and-price matches found in {tab}.")
                ambiguous = [
                    booking
                    for booking in bookings
                    if booking.travel_date is None
                ]
                for booking in ambiguous:
                    skipped.append(
                        f"Could not confidently determine travel date: {booking.text[:180]}"
                    )

                for booking in matches:
                    occurrence = date_occurrences.get(booking.travel_date, 0) + 1
                    date_occurrences[booking.travel_date] = occurrence
                    await page.evaluate(_tag_current_bookings_script())
                    manage = page.locator(
                        f'[data-trainline-manage-key="{booking.dom_key}"]'
                    ).first
                    try:
                        await manage.click(timeout=2500)
                    except PlaywrightTimeoutError:
                        skipped.append(
                            f"Booking was no longer available in the bookings list: "
                            f"{booking.text[:180]}"
                        )
                        continue

                    destination = output_dir / receipt_filename(
                        booking.travel_date, occurrence
                    )
                    if destination.exists():
                        print(f"Already exists; skipped: {destination.name}")
                    else:
                        try:
                            await _download_receipt(page, context, destination)
                        except MissingExpenseReceiptError as exc:
                            skipped.append(
                                f"{exc} Booking: {booking.text[:180]}"
                            )
                            date_occurrences[booking.travel_date] -= 1
                            print(f"Skipped booking without an expense receipt: {booking.text[:100]}")
                        else:
                            downloaded += 1
                            print(f"Saved: {destination}")

                    await page.go_back(wait_until="domcontentloaded")
            print(f"\nFinished. Downloaded {downloaded} receipt(s) to {output_dir.resolve()}.")
            for message in skipped:
                print(f"Skipped for review: {message}")
        finally:
            await context.close()
            workbook_path = create_invoice_workbook(output_dir)
            print(f"Updated invoice index: {workbook_path}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(run(_arguments())))
    except KeyboardInterrupt:
        print("\nStopped by user.")
