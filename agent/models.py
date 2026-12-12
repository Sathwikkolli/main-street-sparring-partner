"""Data types shared by every phase. Pure data: no API calls."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

MAIN_MODEL = "claude-sonnet-5-5"
FAST_MODEL = "claude-haiku-5-5"

ANGLES = ["competitors", "prior_failures", "regulation", "funding", "market"]
Angle = Literal["competitors", "prior_failures", "regulation", "funding", "market"]
SourceType = Literal["independent_data", "news", "company_self", "user_generated", "other"]
NumberOrigin = Literal["primary_independent", "secondary", "self_interested", "unattributed"]

# Readiness areas: four observable checks each, and which research angles back them.
AREAS: dict[str, list[str]] = {
    "Competition": [
        "Named the nearby competitors that research found",
        "Gave a specific reason customers would choose them, not just 'better quality'",
        "Knew why similar local businesses closed and what they'd do differently",
        "Answer was consistent with the evidence or rebutted it specifically",
    ],
    "Permits & compliance": [
        "Identified the licenses, permits and zoning approvals this business and space need",
        "Knows which city or state office issues them",
        "Accounted for the time and cost of getting them",
        "Nothing in the plan breaks a local rule as stated",
    ],
    "Local customers & market": [
        "Named a specific customer group in a specific neighborhood",
        "Explained how they will reach those first customers",
        "Claims about local demand match the evidence",
        "Has validated demand (pre-orders, survey, pop-up, waitlist)",
    ],
    "Money": [
        "Gave a rough startup cost range, or named exactly which costs they still need to find out",
        "Agreed to or adjusted a revenue estimate and knows which assumption is riskiest",
        "Knows which local funding, grant or loan programs apply",
        "Has a plan if money runs out before break-even",
    ],
}
AREA_ANGLES: dict[str, list[str]] = {
    "Competition": ["competitors", "prior_failures"],
    "Permits & compliance": ["regulation"],
    "Local customers & market": ["market"],
    "Money": ["funding", "market"],
}
# Area -> index of the check that an answer contradicting the evidence fails automatically.
CONSISTENCY_CHECKS: dict[str, int] = {"Competition": 3, "Permits & compliance": 3, "Local customers & market": 2}
# Area -> index of a check that must pass before the area can be "Ready".
BLOCKER_CHECKS: dict[str, int] = {"Permits & compliance": 3}
STATUS_READY, STATUS_ALMOST, STATUS_START, STATUS_NOT_ASKED = "Ready", "Almost there", "Start here", "Not asked yet"


def check_id(area: str, index: int) -> str:
    """Stable id for a checklist item, e.g. 'money_2'. Claude returns ids, so rewording can't lose a check."""
    slug = area.split()[0].lower().strip("&")
    return f"{slug}_{index + 1}"


CHECK_IDS: dict[str, tuple[str, str]] = {check_id(a, i): (a, c) for a, cs in AREAS.items()
                                         for i, c in enumerate(cs)}


class PitchProfile(BaseModel):
    is_valid: bool = Field(description="False if the pitch is empty, nonsense, or not a business idea")
    clarification: Optional[str] = Field(None, description="What to ask the founder if is_valid is false")
    product: str = ""
    location: str = Field("Detroit, MI", description="City and neighborhood/street if given; default Detroit, MI")
    location_assumed: bool = Field(False, description="True if the pitch named no city or neighborhood and you "
                                                     "used the default")
    customer: str = ""
    business_model: str = ""
    founder_claims: list[str] = Field(default_factory=list, description="Checkable claims the founder made")
    queries: dict[str, str] = Field(
        default_factory=dict,
        description="One web search query per angle: competitors, prior_failures, regulation, funding, market",
    )


class SearchResult(BaseModel):
    ref: str
    url: str
    title: str = ""
    content: str = ""
    published_date: Optional[str] = None
    query: str = ""


class Evidence(BaseModel):
    id: str
    angle: str
    finding: str
    quote: str
    url: str
    domain: str
    query: str
    source_type: str
    published_date: Optional[str] = None
    number_origin: Optional[str] = None
    contradicts: list[str] = Field(default_factory=list)
    topic_key: str


class Question(BaseModel):
    question: str = Field(description="Exactly one question, citing evidence like [E2]")
    cites: list[str] = Field(description="Evidence ids cited, e.g. ['E2']")
    presses_previous: bool = Field(False, description="True if this presses on a dodged previous answer")
    area: Optional[Literal["Competition", "Permits & compliance", "Local customers & market", "Money"]] = Field(
        None, description="The readiness area this question is about"
    )


class ClaimToCheck(BaseModel):
    """A claim from the founder's latest answer, judged worth one live search."""
    worth_checking: bool = Field(description="True only for a local, factual, decision-relevant claim")
    claim: str = Field("", description="The founder's claim, in their words")
    search_query: str = Field("", description="A neutral web search for the fact (not the claim's conclusion), "
                                              "including the location")
    angle: Optional[Literal["competitors", "prior_failures", "regulation", "funding", "market"]] = None


class Turn(BaseModel):
    round: int
    question: str
    cites: list[str]
    answer: str = ""
    area: Optional[str] = None
    claim_check_query: Optional[str] = None  # a claim from THIS turn's answer, checked live
    new_evidence: list[str] = Field(default_factory=list)


class Check(BaseModel):
    id: str = Field("", description="Check id from the list, e.g. 'money_2'")
    area: str = ""
    check: str = ""
    met: bool
    cites: list[str] = Field(default_factory=list, description="E# or T# ids supporting the judgment")
    answer_quote: str = Field("", description="If met relies on the founder's answer: a short verbatim snippet "
                                              "from that answer")
    note: str = ""


class AreaReport(BaseModel):
    area: str
    status: str
    met: int
    total: int
    evidence_strength: str
    checks: list[Check]


class Contact(BaseModel):
    name: str = Field(description="Office, program or organization, e.g. a city permits office")
    why: str = Field(description="What to ask them, one sentence")
    cites: list[str] = Field(description="E# ids of the evidence that names this contact")
    phone: str = Field("", description="Phone number, only if it appears in the cited source")
    url: str = ""  # filled by code from the cited evidence, never by Claude


class Strength(BaseModel):
    """Something the founder already has going for them."""
    text: str = Field(description="One sentence, specific to this founder")
    cites: list[str] = Field(default_factory=list, description="T# ids where it came up (and E# if relevant)")


class Homework(BaseModel):
    """A number or fact the founder didn't know yet, turned into a concrete next step."""
    item: str = Field(description="The number or fact to find out, e.g. 'Monthly rent for 1,200 sq ft on the block'")
    why: str = Field(description="Why it matters for this business, one sentence")
    how: str = Field(description="A concrete, low-cost way to find it out, one or two sentences")
    cites: list[str] = Field(default_factory=list, description="E# or T# ids this item is based on")
    url: str = ""  # filled by code from the first cited evidence, never by Claude


class Readiness(BaseModel):
    areas: list[AreaReport]
    top_gaps: list[str] = Field(default_factory=list)
    contacts: list[Contact] = Field(default_factory=list)
    homework: list[Homework] = Field(default_factory=list)
    strengths: list[Strength] = Field(default_factory=list)


def readiness_status(met: int, asked: bool = True, blocker_failed: bool = False) -> str:
    """Statuses read as next steps. An area never raised and with nothing met is 'Not asked yet'."""
    if not asked and met == 0:
        return STATUS_NOT_ASKED
    if met >= 3:
        return STATUS_ALMOST if blocker_failed else STATUS_READY
    if met == 2:
        return STATUS_ALMOST
    return STATUS_START
