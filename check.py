"""Check every number in commitments.csv against the SEC filing it came from.

    python check.py "Your Name you@example.com"

The SEC asks scripts to say who is calling, so use your own name and email.
Each filing is downloaded once, into .cache/, and the contact isn't needed again.
Add --fix to rewrite the links and the README table after changing a row.
"""
import argparse
import csv
import gzip
import html
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote as encode

HERE = Path(__file__).resolve().parent
TYPES = ["purchases", "leases", "guarantees", "funding", "backlog"]
SIGNS = {"maximum": "≤", "minimum": "≥", "": ""}
UNITS = {"billion": 10**9, "million": 10**6}
PLAIN = str.maketrans("‘’“”‐‑‒–—−", "''\"\"------")
GAP = 1500  # most characters that may sit between two parts of a quote


def visible(char):
    return not char.isspace() and char not in "\u200b\ufeff\u00ad"


def squash(text):
    """The text without spaces, and with plain quotes and dashes."""
    return "".join(filter(visible, text)).translate(PLAIN)


class Filing:
    def __init__(self, page):
        page = re.sub(r"(?is)<(script|style|ix:header)\b.*?</\1\s*>|<!--.*?-->", "", page)
        self.page = html.unescape(re.sub(r"<[^>]*>", "", page))
        self.at = [i for i, char in enumerate(self.page) if visible(char)]
        self.text = squash(self.page)
        self.lower = self.text.lower()

    def find(self, row):
        """Where each part of the row's quote starts and ends, or None."""
        parts = [squash(p) for p in row["quote"].split(" [...] ") + [row["table_row"]] if p]
        for first in re.finditer(re.escape(parts[0]), self.text):
            spots = [first.span()]
            for part in parts[1:]:
                i = self.text.find(part, spots[-1][1], spots[-1][1] + GAP + len(part))
                if i < 0:
                    break
                spots.append((i, i + len(part)))
            else:
                return spots
        return None

    def words(self, spot):
        """The words as the filing prints them, curly quotes and all."""
        return self.page[self.at[spot[0]]:self.at[spot[1] - 1] + 1].split()

    def link(self, row, spots):
        """The filing's address, set to open at the quote and highlight it."""
        opening, closing = spots[0], spots[-1]
        words = self.words(opening)
        for n in range(min(5, len(words)), len(words) + 1):
            start = " ".join(words[:n])
            if self.lower.find(squash(start).lower()) == opening[0]:
                break
        after = opening[0] + len(squash(start))
        if row["table_row"]:
            unit = self.unit(spots)
            number = next((n for n in re.findall(r"[\d,]*\.?\d+", row["table_row"])
                           if dollars(n, unit) == {Decimal(row["amount_usd"])}), "")
            label = re.match(r"[^\d$(]*", row["table_row"])[0].strip()
            end = next(e for e in (number, label)
                       if e and closing[0] <= self.lower.find(squash(e).lower(), after) < closing[1])
        else:
            words = self.words(closing)
            for n in range(min(4, len(words)), len(words) + 1):
                end = " ".join(words[-n:]).rstrip(".:,;")
                i = self.lower.find(squash(end).lower(), after)
                if closing[1] - 2 <= i + len(squash(end)) <= closing[1]:
                    break
        safe = [encode(text, safe="").replace("-", "%2D") for text in (start, end)]
        return row["url"].split("#")[0] + "#:~:text=" + ",".join(safe)

    def unit(self, spots):
        """What a table counts in, from the last "(in millions)" before the row."""
        found = re.findall(r"\(in(billion|million)s", self.lower[spots[0][0]:spots[-1][0]])
        return found[-1] if found else None


def dollars(text, unit=None):
    """Every amount in the text. Table cells don't say what they count in, so pass the unit."""
    if unit:
        found = [(number, unit) for number in re.findall(r"[\d,]*\.?\d+", text)]
    else:
        found = re.findall(r"\$ ?([\d,]*\.?\d+) (billion|million)", text)
    return {Decimal(number.replace(",", "")) * UNITS[unit] for number, unit in found}


def problems(row, filing, rows):
    """What is wrong with a row. An empty list means it checks out."""
    bad = []
    if row["type"] not in TYPES or row["basis"] not in SIGNS:
        bad.append("unknown type or basis")
    spots = filing.find(row)
    if not spots:
        bad.append("the quote or table row is not in the filing")
    else:
        amounts = dollars(row["quote"])
        if row["table_row"]:
            unit = filing.unit(spots)
            amounts = dollars(row["table_row"], unit) if unit else set()
        for column in ("amount_usd", "paid_usd"):
            if row[column] and Decimal(row[column]) not in amounts:
                bad.append(f"{column} is not in the quote or table row")
        if row["url"] != filing.link(row, spots):
            bad.append("the link does not open at the quote, run --fix")
    for words in re.findall(r'"([^"]+)"', row["note"]):
        if squash(words) not in filing.text:
            bad.append(f"the note quotes words that are not in the filing: {words[:60]}")
    day = date.fromisoformat(row["as_of"])
    if squash(f"{day:%B} {day.day}, {day.year}") not in filing.text:
        bad.append("the as_of date is not in the filing")
    if squash("form " + row["form"]).lower() not in filing.lower:
        bad.append(f"the filing is not a {row['form']}")
    if row["part_of"]:
        whole = rows.get(row["part_of"])
        if not whole or whole["part_of"] or any(whole[c] != row[c] for c in ("company", "type", "as_of")):
            bad.append("part_of must name a whole row of the same company, type and date")
    parts = sum(int(r["amount_usd"]) for r in rows.values() if r["part_of"] == row["id"])
    if parts > int(row["amount_usd"]):
        bad.append("its parts add up to more than the row")
    return bad


def table(rows):
    """The README table. Rows that are part of another row are left out."""
    lines = ["| | As of | " + " | ".join(t.capitalize() for t in TYPES) + " |", "|---|---|" + "--:|" * len(TYPES)]
    for company in dict.fromkeys(r["company"] for r in rows):
        mine = [r for r in rows if r["company"] == company and not r["part_of"]]
        latest = max(r["as_of"] for r in mine)
        cells = [company, short(latest)]
        for kind in TYPES:
            numbers = []
            for r in mine:
                if r["type"] == kind:
                    extra = [f"{billions(r['paid_usd'])} paid"] if r["paid_usd"] else []
                    extra += [short(r["as_of"])[:-6]] if r["as_of"] != latest else []
                    numbers.append(f"[{SIGNS[r['basis']]}{billions(r['amount_usd'])}]({r['url']})"
                                   + (f" ({', '.join(extra)})" if extra else ""))
            cells.append(" + ".join(numbers))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def billions(amount):
    return f"{Decimal(amount) / 10**9:.1f}".removesuffix(".0")


def short(day):
    day = date.fromisoformat(day)
    return f"{day:%b} {day.day}, {day.year}"


def load(url, contact):
    """The filing, from .cache/ or from the SEC."""
    path = HERE / ".cache" / url.rsplit("/", 1)[1]
    if not path.exists():
        if not contact:
            sys.exit('Run it as: python check.py "Your Name you@example.com"\nThe SEC asks scripts to say who is calling.')
        request = urllib.request.Request(url, headers={"User-Agent": contact, "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(request, timeout=60) as answer:
                page = answer.read()
                if answer.headers.get("Content-Encoding") == "gzip":
                    page = gzip.decompress(page)
        except urllib.error.HTTPError as error:
            sys.exit(f"The SEC answered {error.code} for {url}\nIt refuses scripts that don't give a real name and email.")
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(page)
        time.sleep(0.5)
    return Filing(path.read_text(encoding="utf-8", errors="replace"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("contact", nargs="?", help="your name and email, for the SEC")
    parser.add_argument("--fix", action="store_true", help="rewrite the links and the README table")
    options = parser.parse_args()

    data, readme = HERE / "commitments.csv", HERE / "README.md"
    with open(data, encoding="ascii", newline="") as file:
        rows = list(csv.DictReader(file))
    by_id = {row["id"]: row for row in rows}
    filings = {url: load(url, options.contact) for url in dict.fromkeys(r["url"].split("#")[0] for r in rows)}

    if options.fix:
        for row in rows:
            filing = filings[row["url"].split("#")[0]]
            spots = filing.find(row)
            if spots:
                row["url"] = filing.link(row, spots)
        with open(data, "w", encoding="ascii", newline="") as file:
            writer = csv.DictWriter(file, rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        page = re.sub(r"(?s)(<!-- table -->\n).*?(\n<!-- /table -->)", lambda m: m[1] + table(rows) + m[2],
                      readme.read_text(encoding="utf-8"))
        readme.write_text(page, encoding="utf-8", newline="\n")

    bad = [f"{row['id']}: {what}" for row in rows for what in problems(row, filings[row["url"].split("#")[0]], by_id)]
    if len(by_id) != len(rows):
        bad.append("two rows have the same id")
    if table(rows) not in readme.read_text(encoding="utf-8"):
        bad.append("README.md: the table is out of date, run --fix")
    print("\n".join(bad + [f"{len(rows)} rows checked against {len(filings)} filings, {len(bad)} problems"]))
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
