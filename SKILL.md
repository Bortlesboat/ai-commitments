---
name: ai-commitments
description: Look up what Alphabet, Amazon, Broadcom, CoreWeave, Meta, Microsoft, NVIDIA and Oracle have promised to spend on AI, with the exact sentence from each SEC filing. Use for questions about their purchase commitments, data center leases that haven't started, guarantees and backstops, loans or investments promised to other companies, or customer backlog (remaining performance obligations).
---

The data is in `commitments.csv`, next to this file. One row is one number from one filing.

- Always give the amount, its `as_of` date and the `url` together.
- Say "up to" when `basis` is `maximum` and "at least" when it is `minimum`. When it is blank, the filing doesn't say, so say nothing.
- A row with `part_of` is already inside the row it names. Never add the two.
- Don't add up different types or different companies. If the user asks for a total anyway, list what went into it and say that maximums, minimums and dates are mixed.
- `backlog` is money customers owe the company. It is never part of what the company will spend.
- `guarantees` are only paid if something goes wrong, such as a partner not paying its rent. Don't call them spending.
- Read `note` before using a row, and pass on anything that changes what the number means.
- If a company or number isn't in the file, say so. Don't estimate it.
- Filings come out every three months. If `as_of` is more than four months ago and `note` doesn't explain why, say a newer filing is probably out.
