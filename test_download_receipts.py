import unittest
from datetime import date
from decimal import Decimal

from download_receipts import (
    extract_invoice_number,
    parse_price,
    parse_travel_date,
    receipt_filename,
)


class ParseTravelDateTests(unittest.TestCase):
    def test_parses_date_with_weekday_and_infers_single_year(self):
        self.assertEqual(
            parse_travel_date(
                "Guildford to Weybridge Thu 03 Dec 08:22 £12.00",
                date(2026, 12, 1),
                date(2026, 12, 31),
            ),
            date(2026, 12, 3),
        )

    def test_parses_explicit_year(self):
        self.assertEqual(
            parse_travel_date(
                "Guildford to Weybridge Thu 03 Dec 2026 £12.00",
                date(2025, 1, 1),
                date(2027, 12, 31),
            ),
            date(2026, 12, 3),
        )

    def test_uses_same_day_year_shown_in_return_validity(self):
        self.assertEqual(
            parse_travel_date(
                "Thu 03 Dec 08:22 Return journey valid until 03 December 2026",
                date(2026, 12, 1),
                date(2026, 12, 31),
            ),
            date(2026, 12, 3),
        )

    def test_returns_none_when_year_is_ambiguous(self):
        self.assertIsNone(
            parse_travel_date(
                "Guildford to Weybridge Thu 03 Dec £12.00",
                date(2025, 1, 1),
                date(2026, 12, 31),
            )
        )

    def test_returns_none_when_date_is_not_in_requested_range(self):
        self.assertIsNone(
            parse_travel_date(
                "Guildford to Weybridge Thu 03 Dec £12.00",
                date(2026, 1, 1),
                date(2026, 11, 30),
            )
        )

    def test_does_not_parse_price_decimal_as_a_date(self):
        self.assertIsNone(
            parse_travel_date(
                "Guildford to Weybridge £12.00",
                date(2026, 1, 1),
                date(2026, 12, 31),
            )
        )

    def test_does_not_infer_travel_year_from_a_different_full_date(self):
        self.assertIsNone(
            parse_travel_date(
                "Thu 03 Dec Return journey valid until 04 December 2026",
                date(2026, 12, 1),
                date(2026, 12, 31),
            )
        )


class ParsePriceTests(unittest.TestCase):
    def test_parses_price_and_thousands_separator(self):
        self.assertEqual(parse_price("Guildford to Weybridge £1,234.50"), Decimal("1234.50"))

    def test_returns_none_without_currency_amount(self):
        self.assertIsNone(parse_price("Guildford to Weybridge"))


class ReceiptFilenameTests(unittest.TestCase):
    def test_formats_date_without_suffix_for_first_receipt(self):
        self.assertEqual(receipt_filename(date(2026, 12, 3)), "03-12-2026.pdf")

    def test_adds_suffix_for_same_date_receipts(self):
        self.assertEqual(receipt_filename(date(2026, 12, 3), 2), "03-12-2026-2.pdf")

    def test_rejects_non_positive_occurrence(self):
        with self.assertRaises(ValueError):
            receipt_filename(date(2026, 12, 3), 0)


class InvoiceNumberTests(unittest.TestCase):
    def test_extracts_invoice_number_from_receipt_text(self):
        self.assertEqual(
            extract_invoice_number("Expense receipt\nInvoice number: 369015185101\n"),
            "369015185101",
        )

    def test_rejects_receipt_text_without_invoice_number(self):
        with self.assertRaises(ValueError):
            extract_invoice_number("Expense receipt\nTransaction Id: 12345\n")


if __name__ == "__main__":
    unittest.main()
