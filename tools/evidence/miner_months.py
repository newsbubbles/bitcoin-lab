"""Read each miner's page again and look for the numbers in ``miner_months.json``. Nothing is written."""

import html
import json
import re

from fetch import FIXTURES, get


def words(page: bytes) -> str:
    text = re.sub(r"(?s)<(script|style).*?</\1>", " ", page.decode("utf-8", "replace"))
    return re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", " ", text)))


missing = 0
rows = json.loads((FIXTURES / "miner_months.json").read_text(encoding="utf-8"))["months"]
for row in rows:
    text = words(get(row["page"]))
    rate = row.get("as_printed", row["average_operating_ehs"]).split()[0]
    for number in (row["mined_btc"], rate, row.get("deployed_ehs_at_month_end")):
        if number and not re.search(rf"(?<![\d.]){re.escape(number)}(?!\d)", text):
            missing += 1
            print("NOT FOUND", row["miner"], row["month"], number)
print(len(rows), "rows,", missing, "numbers not found")
