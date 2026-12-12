"""Convert SEC Company Facts into annual Financials."""

from datetime import date
from decimal import Decimal

from .fundamentals import Financials


TAGS = {
    "revenue": [
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
    ],
    "net_income": ["NetIncomeLoss"],
    "total_assets": ["Assets"],
    "shareholders_equity": ["StockholdersEquity"],
}


def select_fact(gaap, tags, period_end, instant=False):
    candidates = []

    for tag in tags:
        records = gaap.get(tag, {}).get(
            "units", {}
        ).get("USD", [])

        for r in records:
            if r.get("form") not in ("10-K", "10-K/A"):
                continue

            if r.get("end") != period_end:
                continue

            if not isinstance(r.get("val"), (int, float)):
                continue

            if instant:
                if r.get("start") is not None:
                    continue
            else:
                start = r.get("start")
                if not start:
                    continue

                try:
                    days = (
                        date.fromisoformat(period_end)
                        - date.fromisoformat(start)
                    ).days
                except ValueError:
                    continue

                if not 330 <= days <= 380:
                    continue

            candidates.append((
                r.get("filed", ""),
                r.get("accn", ""),
                -tags.index(tag),
                r["val"],
            ))

    if not candidates:
        return None

    best = max(candidates)
    return Decimal(str(best[3]))


def sec_to_financials(data, symbol, period_end):
    """Build an annual financial model from SEC facts."""

    gaap = data.get("facts", {}).get("us-gaap", {})

    if not gaap:
        raise ValueError("Missing US GAAP facts")

    date.fromisoformat(period_end)

    values = {}

    for field, tags in TAGS.items():
        values[field] = select_fact(
            gaap,
            tags,
            period_end,
            instant=field in (
                "total_assets",
                "shareholders_equity",
            ),
        )

    return Financials(
        symbol=symbol.upper(),
        period_end=period_end,
        period_type="FY",
        currency="USD",
        source="sec_edgar",
        **values,
    )
