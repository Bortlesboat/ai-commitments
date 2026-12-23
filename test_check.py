import unittest

import check

PAGE = """<html><style>p {}</style><body>
<p>FORM 10-Q</p><p>We had commitments in the past.</p>
<p>As of <span>September&nbsp;30, 2026</span>, we had commitments of $<b>1.5</b> billion, of which $500 million is paid.</p>
<p>Page 12</p><p>The company’s amounts are at the minimum.</p>
<table><tr><td>(In millions)</td><td>2027</td><td>Total</td></tr>
<tr><td>Leases</td><td>20</td><td>2,000</td></tr><tr><td>Power</td><td>30</td><td>3,000</td></tr></table>
</body></html>"""


def row(**changes):
    values = dict(id="a", company="Acme", type="purchases", basis="", as_of="2026-09-30", part_of="", form="10-Q",
                  amount_usd="1500000000", paid_usd="500000000", table_row="", note="", url="https://sec.gov/acme.htm",
                  quote="As of September 30, 2026, we had commitments of $1.5 billion, of which $500 million is paid.")
    return {**values, **changes}


def wrong(*rows, page=PAGE):
    """Problems with the first row, once its link is set."""
    filing = check.Filing(page)
    spots = filing.find(rows[0])
    if spots and "#" not in rows[0]["url"]:
        rows[0]["url"] = filing.link(rows[0], spots)
    return check.problems(rows[0], filing, {r["id"]: r for r in rows})


class CheckTest(unittest.TestCase):
    def test_correct_rows_pass(self):
        self.assertEqual(wrong(row()), [])
        self.assertEqual(wrong(row(quote="The company's amounts are at the minimum.", table_row="Leases 20 2,000",
                                   amount_usd="2000000000", paid_usd="")), [])

    def test_quote_may_skip_text_only_where_marked(self):
        skips = "$500 million is paid. {}The company's amounts are at the minimum."
        self.assertEqual(wrong(row(quote=skips.format("[...] "), amount_usd="500000000", paid_usd="")), [])
        self.assertIn("not in the filing", wrong(row(quote=skips.format("")))[0])

    def test_wrong_rows_fail(self):
        table = dict(quote="The company's amounts are at the minimum.", paid_usd="")
        for changes, message in [
            (dict(quote="As of September 30, 2026, we had commitments of $1.6 billion"), "quote or table row"),
            (dict(amount_usd="1600000000"), "amount_usd"),
            (dict(paid_usd="600000000"), "paid_usd"),
            (dict(table, table_row="Leases 20 2,000", amount_usd="3000000000"), "amount_usd"),
            (dict(table, table_row="Leases 20 3,000", amount_usd="3000000000"), "quote or table row"),
            (dict(as_of="2026-06-30"), "as_of"),
            (dict(form="10-K"), "10-K"),
            (dict(note='It says "we never said this".'), "note"),
            (dict(url="https://sec.gov/acme.htm#:~:text=Page%2012"), "link"),
            (dict(part_of="missing"), "part_of"),
            (dict(type="spending"), "unknown type"),
        ]:
            with self.subTest(message=message, **changes):
                found = wrong(row(**changes))
                self.assertEqual(len(found), 1, found)
                self.assertIn(message, found[0])

    def test_parts_fit_inside_the_whole(self):
        part = dict(part_of="a", amount_usd="1000000000")
        self.assertEqual(wrong(row(), row(id="b", **part)), [])
        self.assertIn("add up to more", wrong(row(), row(id="b", **part), row(id="c", **part))[0])
        self.assertIn("part_of", wrong(row(id="b", part_of="a"), row(type="leases"))[0])

    def test_link_opens_at_the_first_words_found_nowhere_earlier(self):
        page = PAGE.replace("We had commitments in the past.", "As of September 30, 2026, we had offices.")
        sample = row()
        self.assertEqual(wrong(sample, page=page), [])
        self.assertTrue(sample["url"].endswith("#:~:text=As%20of%20September%2030%2C%202026%2C%20we%20had%20commitments,%24500%20million%20is%20paid"))


if __name__ == "__main__":
    unittest.main()
