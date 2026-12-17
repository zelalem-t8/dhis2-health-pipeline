"""Turn indicator metadata into the text that gets searched."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

# DHIS2 and Sierra Leone program abbreviations that a general-purpose embedding model
# doesn't know. Expanding them in the documents lets "tetanus in pregnancy" find "ANC TT2".
GLOSSARY = {
    "ANC": "antenatal care visits during pregnancy",
    "BCG": "BCG tuberculosis vaccine given at birth",
    "ER": "emergency response program",
    "FIC": "fully immunized child, all basic vaccines",
    "IPT": "intermittent preventive treatment of malaria in pregnancy",
    "LLITN": "long-lasting insecticide-treated mosquito net",
    "NVP": "nevirapine, HIV drug to prevent mother-to-child transmission",
    "OPV": "oral polio vaccine",
    "Penta": "pentavalent vaccine (DTP-HepB-Hib)",
    "PHU": "peripheral health unit, a health facility",
    "PMTCT": "prevention of mother-to-child transmission of HIV",
    "TT": "tetanus toxoid vaccine",
    "TT2": "second dose of tetanus toxoid vaccine",
    "VCCT": "voluntary confidential HIV counselling and testing",
    "ZDV": "zidovudine, HIV drug to prevent mother-to-child transmission",
    "3TC": "lamivudine, HIV drug",
}
_TERM = re.compile(r"(?<![\w-])(" + "|".join(sorted(map(re.escape, GLOSSARY), key=len, reverse=True)) + r")(?![\w-])")


def expand_terms(text: str) -> str:
    """Spell out the glossary abbreviations that appear in `text`, in order of first appearance."""
    seen = dict.fromkeys(_TERM.findall(text))
    return "; ".join(f"{term} = {GLOSSARY[term]}" for term in seen)

INDICATOR_QUERY = """
    SELECT indicator_id, indicator_name, indicator_short_name, program_area, dhis2_groups,
           indicator_type, unit, higher_is_better, description,
           numerator_description, denominator_description
    FROM marts.dim_indicator
    ORDER BY indicator_id
"""


@dataclass(frozen=True)
class IndicatorDoc:
    indicator_id: str
    indicator_name: str
    content: str

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.content.encode()).hexdigest()


def _clean(value) -> str:
    return " ".join(str(value).split()) if value not in (None, "") else ""


def build_document(row: dict) -> IndicatorDoc:
    """One searchable document per indicator.

    Only 18 of 76 demo indicators have a description, so the document also carries
    the short name, program area, DHIS2 groups and the numerator/denominator text:
    that is where words like "dropout", "Penta" or "pregnant women" live.
    """
    name = _clean(row["indicator_name"])
    short = _clean(row.get("indicator_short_name"))
    direction = {True: "Higher is better.", False: "Lower is better."}.get(row.get("higher_is_better"), "")
    unit = _clean(row.get("unit"))
    kind = _clean(row.get("indicator_type"))

    lines = [
        f"Indicator: {name}" + (f" ({short})" if short and short.lower() != name.lower() else ""),
        f"Program area: {_clean(row.get('program_area'))}",
        f"DHIS2 groups: {_clean(row.get('dhis2_groups'))}" if row.get("dhis2_groups") else "",
        f"Type: {kind}" + (f", unit {unit}" if unit and unit != kind else "") + (f". {direction}" if direction else ""),
        f"Description: {_clean(row.get('description'))}" if row.get("description") else "",
        f"Numerator: {_clean(row.get('numerator_description'))}" if row.get("numerator_description") else "",
        f"Denominator: {_clean(row.get('denominator_description'))}" if row.get("denominator_description") else "",
    ]
    body = "\n".join(line for line in lines if line)
    terms = expand_terms(body)
    return IndicatorDoc(row["indicator_id"], name, body + (f"\nTerms: {terms}" if terms else ""))
