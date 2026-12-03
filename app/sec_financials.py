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


def select_fact(gaap, tags, period_end, instant=False, as_of_date=None):
    selected = _select_fact(gaap, tags, period_end, instant, as_of_date)
    return selected[0] if selected is not None else None


def _select_fact(gaap, tags, period_end, instant=False, as_of_date=None, *, provenance=False):
    candidates = []
    if provenance:
        period = date.fromisoformat(period_end)
        cutoff = date.fromisoformat(as_of_date)

    for tag in tags:
        records = gaap.get(tag, {}).get(
            "units", {}
        ).get("USD", [])

        for r in records:
            if r.get("form") not in ("10-K", "10-K/A"):
                continue

            if provenance:
                filed = r.get("filed")
                accession = r.get("accn")
                if not isinstance(filed, str) or not isinstance(accession, str) or not accession.strip():
                    continue
                try:
                    filing_date = date.fromisoformat(filed)
                except ValueError:
                    continue
                if filing_date.isoformat() != filed or not period <= filing_date <= cutoff:
                    continue
            elif as_of_date is not None:
                date.fromisoformat(as_of_date)
                filed = r.get("filed")
                if not filed or filed > as_of_date:
                    continue

            if r.get("fp") not in (None, "FY"):
                continue

            if r.get("fy") is not None:
                if (
                    not isinstance(r["fy"], int)
                    or isinstance(r["fy"], bool)
                    or abs(r["fy"] - date.fromisoformat(period_end).year) > 1
                ):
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

            if provenance and (isinstance(r["val"], bool) or not Decimal(str(r["val"])).is_finite()):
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
    return Decimal(str(best[3])), best[0], best[1], tags[-best[2]]


def sec_to_financials(data, symbol, period_end, as_of_date=None):
    """Build an annual financial model from SEC facts."""
    financials, _ = _normalize(data, symbol, period_end, as_of_date)
    return financials


def sec_snapshot_payload(data, symbol, period_end, *, as_of_date):
    """Prepare a payload with evidence per selected financial field."""
    cik = data.get("cik")
    if type(cik) is not int or not 1 <= cik <= 9999999999:
        raise ValueError("Invalid SEC CIK")
    cutoff = date.fromisoformat(as_of_date)
    if cutoff.isoformat() != as_of_date or cutoff < date.fromisoformat(period_end):
        raise ValueError("Invalid SEC as-of date")
    financials, filings = _normalize(data, symbol, period_end, as_of_date, provenance=True)
    if not filings:
        raise ValueError("No SEC facts with filing provenance at cutoff")
    return {
        **financials.model_dump(mode="json"),
        "units": "ones",
        "accounting_standard": "US_GAAP",
        "sec_provenance": {"cik": cik, "as_of_date": as_of_date, "fields": filings},
    }


def _normalize(data, symbol, period_end, as_of_date, *, provenance=False):

    gaap = data.get("facts", {}).get("us-gaap", {})

    if not gaap:
        raise ValueError("Missing US GAAP facts")

    date.fromisoformat(period_end)

    values = {}
    filings = {}

    for field, tags in TAGS.items():
        selected = _select_fact(
            gaap,
            tags,
            period_end,
            instant=field in (
                "total_assets",
                "shareholders_equity",
            ),
            as_of_date=as_of_date,
            provenance=provenance,
        )
        values[field] = selected[0] if selected is not None else None
        if provenance and selected is not None:
            _, filed, accession, tag = selected
            filings[field] = {"filed": filed, "accession": accession, "tag": tag}

    return Financials(
        symbol=symbol.upper(),
        period_end=period_end,
        period_type="FY",
        currency="USD",
        source="sec_edgar",
        **values,
    ), filings
