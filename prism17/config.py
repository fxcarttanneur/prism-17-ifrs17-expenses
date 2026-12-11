"""Static reference data for the synthetic life insurer.

Everything an auditor needs to know about *how* the model is set up lives here:
the IFRS 17 buckets, the three-tier cost-centre taxonomy, the step-down order of
support services and the governance thresholds. Nothing in this file changes
from month to month; monthly inputs live in the data files.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

CURRENCY = "CHF"
CENT = Decimal("0.01")
ONE = Decimal("1.00")


class Bucket(str, Enum):
    """IFRS 17 destination of an expense (IFRS 17.B65-B66)."""

    ATTR_ACQ = "attributable_acquisition"   # insurance acquisition cash flows -> FCF / CSM
    ATTR_MAINT = "attributable_maintenance"  # policy administration & maintenance -> FCF / CSM
    NON_ATTR = "non_attributable"            # B66(d): expensed in P&L as incurred


class Tier(str, Enum):
    PURE_ATTRIBUTABLE = "T1"
    PURE_NON_ATTRIBUTABLE = "T2"
    HYBRID = "T3"


class Role(str, Enum):
    SUPPORT = "support"          # cascaded out in Stage 1 (step-down)
    OPERATIONAL = "operational"  # receives Stage 1 costs; split in Stage 2


@dataclass(frozen=True)
class CostCenter:
    code: str
    name: str
    tier: Tier
    role: Role
    gl_account: str
    monthly_base: int            # planned monthly run-rate, whole CHF
    fte: int                     # Stage 1 driver for HR
    sqm: int                     # Stage 1 driver for Facilities
    default_bucket: Bucket | None = None  # fixed bucket for T1 / T2


COST_CENTERS: tuple[CostCenter, ...] = (
    # Tier 1 - pure attributable
    CostCenter("UW", "Underwriting", Tier.PURE_ATTRIBUTABLE, Role.OPERATIONAL, "6100", 420_000, 38, 760, Bucket.ATTR_ACQ),
    CostCenter("ACQCOM", "Acquisition Commissions", Tier.PURE_ATTRIBUTABLE, Role.OPERATIONAL, "6500", 1_850_000, 0, 0, Bucket.ATTR_ACQ),
    CostCenter("CLM", "Claims", Tier.PURE_ATTRIBUTABLE, Role.OPERATIONAL, "6100", 610_000, 55, 1_100, Bucket.ATTR_MAINT),
    CostCenter("POLADM", "Policy Administration", Tier.PURE_ATTRIBUTABLE, Role.OPERATIONAL, "6100", 380_000, 42, 840, Bucket.ATTR_MAINT),
    # Tier 2 - pure non-attributable
    CostCenter("MNA", "M&A and Group Strategy", Tier.PURE_NON_ATTRIBUTABLE, Role.OPERATIONAL, "6400", 150_000, 6, 120, Bucket.NON_ATTR),
    CostCenter("IR", "Investor Relations", Tier.PURE_NON_ATTRIBUTABLE, Role.OPERATIONAL, "6400", 90_000, 4, 80, Bucket.NON_ATTR),
    CostCenter("BRAND", "Group Branding", Tier.PURE_NON_ATTRIBUTABLE, Role.OPERATIONAL, "6700", 210_000, 7, 140, Bucket.NON_ATTR),
    # Tier 3 - hybrid, operational (split by attribution keys in Stage 2)
    CostCenter("ITC", "IT Cloud Infrastructure", Tier.HYBRID, Role.OPERATIONAL, "6200", 720_000, 24, 480),
    CostCenter("ACT", "Actuarial & Risk", Tier.HYBRID, Role.OPERATIONAL, "6100", 540_000, 31, 620),
    CostCenter("LEG", "Legal & Compliance", Tier.HYBRID, Role.OPERATIONAL, "6400", 260_000, 12, 240),
    # Tier 3 - hybrid, support (cascaded in Stage 1)
    CostCenter("FAC", "Facilities", Tier.HYBRID, Role.SUPPORT, "6300", 480_000, 9, 180),
    CostCenter("HR", "Human Resources", Tier.HYBRID, Role.SUPPORT, "6100", 310_000, 14, 280),
)

CC_BY_CODE = {cc.code: cc for cc in COST_CENTERS}

# Step-down order: Facilities is cascaded first (it also serves HR), then HR.
SUPPORT_ORDER: tuple[str, ...] = ("FAC", "HR")
SUPPORT_DRIVER_BASIS = {"FAC": "sqm", "HR": "fte"}

HYBRID_OPERATIONAL = tuple(cc.code for cc in COST_CENTERS if cc.tier is Tier.HYBRID and cc.role is Role.OPERATIONAL)

# Portfolio structure
PRODUCTS = ("TERM", "ENDOW")
PRODUCT_NAMES = {"TERM": "Term Life", "ENDOW": "Endowment"}
PROFITABILITY_GROUPS = ("ONEROUS", "REMAINING")
FIRST_COHORT = 2019

# Governance thresholds (used by schemas.py and controls)
DRIVER_STALENESS_DAYS = 180
DRIFT_THRESHOLD_QOQ = Decimal("0.03")  # +3 percentage points of attributable share

# Descriptions treated as "vague": the conservative default rule sends these to P&L.
VAGUE_DESCRIPTIONS = frozenset({"", "misc", "miscellaneous", "adjustment", "various", "sundry", "tbd", "n/a", "other"})
