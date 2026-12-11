"""AI Governance Agent: exception triage and the CFO / Chief Actuary narrative.

The agent reads a closed month's Audit Pack and writes a ``review/`` folder:

    proposals.json   one proposal per exception: bucket, confidence, rationale, evidence
    decisions.json   the controller's form: every decision starts as "pending"
    REVIEW.md        executive summary, alerts, variance tables and the proposals

It never changes the books. The deterministic engine stays the only thing that
computes numbers; a proposal takes effect only after a person approves it in
``decisions.json`` and ``python -m prism17.lock`` re-runs the close.

Two modes
---------
* **offline** (default, free, fully reproducible): approved-mapping register first,
  then the vendor's own posting history in the same cost centre, classified with
  transparent keyword rules. With too little evidence it keeps the P&L default.
* **claude** (when ``ANTHROPIC_API_KEY`` or an ``ant auth login`` profile is
  available and ``--mode claude``): the same evidence is sent to Claude, which
  returns structured proposals and a short commentary. Every answer is validated;
  anything malformed, and any commentary quoting a figure that is not in the
  Audit Pack, is replaced by the offline result.

    python -m prism17.agent_reviewer --pack output/2026-07 --data data/synthetic [--mode claude]
"""

from __future__ import annotations

import argparse
import json
import os
import re
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path

import pandas as pd

from .allocator import is_vague
from .config import CC_BY_CODE, Bucket

MODEL = os.environ.get("PRISM17_MODEL", "claude-opus-5-5")
APPLY_KEY = "apply_key"
CHOICES = [b.value for b in Bucket] + [APPLY_KEY]
MIN_CONFIDENCE_TO_RECOMMEND = 0.70
UNINFORMATIVE_VENDORS = {"various", "unknown vendor", "internal", ""}

# --------------------------------------------------------------------------- #
# Transparent keyword rules (IFRS 17.B65 / B66). Order matters: first match wins.
# --------------------------------------------------------------------------- #
RULES: list[tuple[str, str, str]] = [
    (r"m&a|due diligence|data room|group strategy|investor|brand|sponsorship|board governance",
     Bucket.NON_ATTR.value, "corporate activity not related to fulfilling insurance contracts (B66(d))"),
    (r"capital optimi|\bsst\b|solvency ii|internal model", Bucket.NON_ATTR.value,
     "capital management and regulatory capital modelling, not contract fulfilment (B66(d))"),
    (r"new business|underwrit|commission|pricing|onboarding|quote", Bucket.ATTR_ACQ.value,
     "selling, underwriting and starting groups of contracts: insurance acquisition cash flows (B65(e))"),
    (r"policy admin|servicing|claim|reserving|ifrs 17 fcf|experience study|premium collection|policy wording|statement",
     Bucket.ATTR_MAINT.value, "claims handling and policy administration and maintenance (B65(f), B65(h))"),
    (r"hosting|compute|storage|licen[cs]e|software|cloud", APPLY_KEY,
     "shared infrastructure: split with the cost centre's signed-off key (B65(l))"),
]


def classify_text(description: str) -> tuple[str, str] | None:
    d = description.lower()
    for pattern, choice, why in RULES:
        if re.search(pattern, d):
            return choice, why
    return None


@dataclass
class Proposal:
    posting_id: str
    cost_center: str
    amount: str
    description: str
    vendor: str
    current_bucket: str
    proposed: str
    confidence: float
    rationale: str
    evidence: list[str]
    recommend: str          # "reclassify" | "keep_default"
    source: str             # "register" | "vendor_history" | "insufficient_evidence" | "claude"


# --------------------------------------------------------------------------- #
# Offline triage
# --------------------------------------------------------------------------- #
def load_register(path: Path) -> pd.DataFrame:
    cols = ["cost_center", "vendor", "description", "decision", "approved_by", "approved_at", "month"]
    if path.exists():
        return pd.read_csv(path, dtype=str, keep_default_na=False)
    return pd.DataFrame(columns=cols)


def vendor_history(gl: pd.DataFrame, cost_center: str, vendor: str, up_to_month: str) -> list[tuple[str, str]]:
    h = gl[(gl["cost_center"] == cost_center) & (gl["vendor"] == vendor) & (gl["month"] <= up_to_month)]
    return [(r.posting_id, r.description) for r in h.itertuples(index=False) if not is_vague(r.description)]


def _finish(p: Proposal) -> Proposal:
    p.recommend = ("reclassify" if p.proposed != Bucket.NON_ATTR.value and p.confidence >= MIN_CONFIDENCE_TO_RECOMMEND
                   else "keep_default")
    return p


def triage_offline(exc: dict, gl: pd.DataFrame, register: pd.DataFrame) -> Proposal:
    base = dict(posting_id=exc["posting_id"], cost_center=exc["cost_center"], amount=exc["amount"],
                description=exc["description"], vendor=exc["vendor"], current_bucket=exc["default_bucket"],
                evidence=[], recommend="keep_default")

    # 1. a mapping a controller already approved for the same centre, vendor and text
    hit = register[(register["cost_center"] == exc["cost_center"]) & (register["vendor"] == exc["vendor"])
                   & (register["description"].str.lower() == exc["description"].lower())]
    if len(hit) and is_vague(exc["description"]):
        # A vague text ("Misc", an invoice number) does not show that this posting is like the
        # approved one: record the precedent as evidence, but do not rely on it.
        last = hit.iloc[-1]
        base["evidence"].append(f"precedent: {last['approved_by']} approved {exc['vendor']} / "
                                f"'{exc['description']}' as {last['decision']} for {last['month']}")
    elif len(hit):
        last = hit.iloc[-1]
        return _finish(Proposal(**base, proposed=last["decision"], confidence=0.95, source="register",
                                rationale=f"Same vendor and description approved as {last['decision']} by "
                                          f"{last['approved_by']} for {last['month']}."))

    # 2. what this vendor's clearly described postings in the same centre were for
    if exc["vendor"].lower() not in UNINFORMATIVE_VENDORS:
        votes: dict[str, list[str]] = {}
        why: dict[str, str] = {}
        for pid, desc in vendor_history(gl, exc["cost_center"], exc["vendor"], exc["month"]):
            c = classify_text(desc)
            if c:
                votes.setdefault(c[0], []).append(f"{pid}: {desc}")
                why[c[0]] = c[1]
        n = sum(len(v) for v in votes.values())
        if n >= 3:
            best = max(votes, key=lambda k: (len(votes[k]), k))
            share = len(votes[best]) / n
            if share < 0.6:
                mix = ", ".join(f"{len(v)} {k.replace('_', ' ')}" for k, v in sorted(votes.items()))
                return _finish(Proposal(
                    **base, proposed=Bucket.NON_ATTR.value, confidence=0.35, source="vendor_history",
                    rationale=f"{exc['vendor']} is used for mixed purposes in {CC_BY_CODE[exc['cost_center']].name} "
                              f"({mix}), so its history does not show what this posting was for. Keep the P&L "
                              "default and ask the cost-centre owner for the invoice."))
            conf = round(min(0.9, 0.4 + 0.5 * share), 2)
            return _finish(Proposal(
                **{**base, "evidence": base["evidence"] + votes[best][:5]}, proposed=best, confidence=conf, source="vendor_history",
                rationale=f"{len(votes[best])} of {n} clearly described postings from {exc['vendor']} in "
                          f"{CC_BY_CODE[exc['cost_center']].name} were {best.replace('_', ' ')}: {why[best]}."))

    # 3. not enough evidence: keep the conservative default
    return _finish(Proposal(**base, proposed=Bucket.NON_ATTR.value, confidence=0.30, source="insufficient_evidence",
                            rationale="The description and vendor give no evidence of contract fulfilment. Keep the "
                                      "P&L default and ask the cost-centre owner for the invoice."))


# --------------------------------------------------------------------------- #
# Claude triage (optional)
# --------------------------------------------------------------------------- #
SYSTEM = """You review expense postings for a life insurer's IFRS 17 close.
Each posting below sat in a hybrid cost centre with a vague description, so the engine
sent it to P&L (non-attributable) by default. For each one, propose where it belongs:
attributable_acquisition, attributable_maintenance, non_attributable, or apply_key (split
with the cost centre's signed-off key, for shared infrastructure).
Apply IFRS 17.B65-B66: only costs directly attributable to fulfilling insurance contracts
enter the fulfilment cash flows; corporate, M&A, investor, branding and capital-management
costs are non-attributable. Use only the evidence given. When the evidence is thin, propose
non_attributable with low confidence: an unjustified reclassification inflates the CSM.
Confidence is your probability that the proposal is right."""

PROPOSAL_SCHEMA = {
    "type": "object",
    "properties": {
        "proposals": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "posting_id": {"type": "string"},
                "proposed": {"type": "string", "enum": CHOICES},
                "confidence": {"type": "number"},
                "rationale": {"type": "string"},
            },
            "required": ["posting_id", "proposed", "confidence", "rationale"],
            "additionalProperties": False,
        }},
        "commentary": {"type": "string"},
    },
    "required": ["proposals", "commentary"],
    "additionalProperties": False,
}


def _claude_request(client, payload: dict) -> dict:
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": PROPOSAL_SCHEMA}},
        system=SYSTEM,
        messages=[{"role": "user", "content": json.dumps(payload, indent=1)}],
    )
    if response.stop_reason in ("refusal", "max_tokens"):
        raise RuntimeError(f"Claude stopped with {response.stop_reason}")
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text)


def triage_claude(exceptions: list[dict], offline: list[Proposal], facts: dict, client=None) -> tuple[list[Proposal], str]:
    """Ask Claude for proposals and commentary; validate; fall back per item to offline."""
    if client is None:
        import anthropic  # optional dependency
        client = anthropic.Anthropic()
    payload = {
        "instructions": "Return one proposal per posting, and a commentary of at most 150 words for the CFO and "
                        "Chief Actuary on this month's close. Quote figures exactly as written in 'facts'.",
        "facts": facts,
        "postings": [{**{k: e[k] for k in ("posting_id", "cost_center_name", "amount", "description", "vendor")},
                      "offline_evidence": {"proposed": o.proposed, "confidence": o.confidence,
                                           "rationale": o.rationale, "examples": o.evidence}}
                     for e, o in zip(exceptions, offline)],
    }
    answer = _claude_request(client, payload)
    by_id = {p["posting_id"]: p for p in answer.get("proposals", []) if isinstance(p, dict)}
    out = []
    for o in offline:
        c = by_id.get(o.posting_id)
        if not c or c.get("proposed") not in CHOICES or not isinstance(c.get("confidence"), (int, float)) \
                or not 0 <= c["confidence"] <= 1:
            out.append(o)  # malformed or missing: keep the offline proposal
            continue
        out.append(_finish(Proposal(**{**asdict(o), "proposed": c["proposed"], "confidence": round(float(c["confidence"]), 2),
                                       "rationale": str(c["rationale"])[:800], "source": "claude"})))
    commentary = str(answer.get("commentary", ""))
    return out, commentary if figures_are_grounded(commentary, facts) else ""


_NUMBER = re.compile(r"(?<![\w.])\d[\d,']*(?:\.\d+)?")


def _numbers(text: str) -> set[Decimal]:
    out = set()
    for token in _NUMBER.findall(text):
        try:
            out.add(Decimal(token.replace(",", "").replace("'", "")))
        except Exception:
            pass
    return out


def figures_are_grounded(text: str, facts: dict) -> bool:
    """True if every figure in ``text`` with 4 or more digits equals a number in the facts.

    Numbers are compared as whole values (``2345`` does not match ``12345.67``); amounts may be
    rounded to whole francs. Shorter figures (percentages, "3.2m") are not checked.
    """
    known = _numbers(json.dumps(facts))
    known |= {k.quantize(Decimal("1")) for k in known}
    for value in _numbers(text):
        if len(str(abs(value)).replace(".", "").lstrip("0")) >= 4 and value not in known:
            return False
    return True


# --------------------------------------------------------------------------- #
# Narrative
# --------------------------------------------------------------------------- #
def _chf(x) -> str:
    return f"CHF {Decimal(str(x)):,.2f}"


def build_facts(pack: Path) -> dict:
    man = json.loads((pack / "run_manifest.json").read_text())
    controls = json.loads((pack / "controls.json").read_text())
    var = pd.read_csv(pack / "variance.csv", dtype=str)
    fc = pd.read_csv(pack / "forecast.csv", dtype=str)
    return {
        "month": man["month"], "gl_total": man["gl_total"], "bucket_totals": man["bucket_totals"],
        "exceptions": man["n_exceptions"], "exceptions_amount": man["exceptions_amount"],
        "alerts": [c for c in controls if c["status"] == "alert"],
        "reconciliation": "pass" if all(c["status"] == "pass" for c in controls
                                        if c["control"].startswith("reconciliation")) else "fail",
        "variance": var.to_dict(orient="records"),
        "forecast": fc[["quarter", "forecast_unit_cost"]].to_dict(orient="records"),
    }


def render_review(facts: dict, proposals: list[Proposal], commentary: str, mode: str) -> str:
    bt = facts["bucket_totals"]
    lines = [
        f"# IFRS 17 expense close: {facts['month']}",
        "",
        f"Generated by the Prism-17 review agent ({mode} mode). Nothing below changes the books until a controller "
        "approves it in `decisions.json` and the lock step runs.",
        "",
        "## Summary",
        "",
        f"- Ledger total {_chf(facts['gl_total'])}, reconciliation **{facts['reconciliation']}** (to the cent).",
        f"- Attributable acquisition {_chf(bt['attributable_acquisition'])}, attributable maintenance "
        f"{_chf(bt['attributable_maintenance'])}, non-attributable (P&L) {_chf(bt['non_attributable'])}.",
        f"- {facts['exceptions']} posting(s), {_chf(facts['exceptions_amount'])}, sent to P&L by the conservative "
        "default because their description was vague.",
    ]
    if commentary:
        lines += ["", "## Commentary", "", commentary]
    lines += ["", "## Alerts", ""]
    if facts["alerts"]:
        lines += [f"- **{a['control']} / {a['subject']}**: {a['detail']}" for a in facts["alerts"]]
    else:
        lines.append("- None.")
    lines += ["", "## Actual vs expected", "",
              "| Bucket | Expected | Actual | Volume | Unit cost | Allocation drift | Total |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for v in facts["variance"]:
        lines.append(f"| {v['bucket'].replace('_', ' ')} | {Decimal(v['expected']):,.2f} | {Decimal(v['actual']):,.2f} "
                     f"| {Decimal(v['volume_variance']):,.2f} | {Decimal(v['unit_cost_variance']):,.2f} "
                     f"| {Decimal(v['allocation_drift']):,.2f} | {Decimal(v['total_variance']):,.2f} |")
    lines += ["", "Positive = actual above expected. Allocation drift is the effect of changed attribution keys alone.",
              "", "## Maintenance unit-cost forecast (CHF per policy per month)", "",
              "| " + " | ".join(f["quarter"] for f in facts["forecast"]) + " |",
              "|" + "---:|" * len(facts["forecast"]),
              "| " + " | ".join(f["forecast_unit_cost"] for f in facts["forecast"]) + " |",
              "", "## Exception proposals", ""]
    if proposals:
        lines += ["| Posting | Centre | Amount | Description | Vendor | Proposal | Confidence | Recommendation |",
                  "|---|---|---:|---|---|---|---:|---|"]
        for p in proposals:
            lines.append(f"| {p.posting_id} | {p.cost_center} | {Decimal(p.amount):,.2f} | {p.description or '(blank)'} "
                         f"| {p.vendor} | {p.proposed} | {p.confidence:.0%} | {p.recommend} |")
        lines += ["", "### Rationale", ""]
        lines += [f"- **{p.posting_id}**: {p.rationale}" for p in proposals]
    else:
        lines.append("No exceptions this month.")
    lines += ["", "## How to approve", "",
              "Edit `decisions.json` in this pull request. For each posting set `decision` to one of "
              f"{', '.join(f'`{c}`' for c in CHOICES)} (`{Bucket.NON_ATTR.value}` keeps the default), "
              "fill in `approved_by`, and merge. The lock step then re-runs the close with your decisions, "
              "checks the reconciliation again, and writes the final CSM input.", ""]
    return "\n".join(lines)


def review(pack: Path, data_dir: Path, mode: str = "offline", register_path: Path | None = None, client=None) -> dict:
    gl = pd.read_csv(data_dir / "gl_trial_balance.csv", dtype=str, keep_default_na=False)
    exceptions = json.loads((pack / "exceptions.json").read_text())
    register = load_register(register_path or Path("governance/approved_mappings.csv"))
    proposals = [triage_offline(e, gl, register) for e in exceptions]
    facts = build_facts(pack)
    commentary, used = "", "offline"
    if mode == "claude":
        try:
            proposals, commentary = triage_claude(exceptions, proposals, facts, client)
            n_claude = sum(p.source == "claude" for p in proposals)
            used = f"claude ({n_claude} of {len(proposals)} proposals)" if proposals else "claude"
        except Exception as err:  # network, auth, refusal, malformed JSON: stay offline
            commentary, used = "", f"offline (Claude unavailable: {type(err).__name__})"

    out = pack / "review"
    out.mkdir(exist_ok=True)
    (out / "proposals.json").write_text(json.dumps([asdict(p) for p in proposals], indent=2) + "\n")
    decisions = {"month": facts["month"], "approved_by": "", "decisions": {
        p.posting_id: {"decision": "pending", "agent_proposal": p.proposed, "agent_confidence": p.confidence,
                       "agent_recommendation": p.recommend} for p in proposals}}
    (out / "decisions.json").write_text(json.dumps(decisions, indent=2) + "\n")
    (out / "REVIEW.md").write_text(render_review(facts, proposals, commentary, used))
    return {"mode": used, "n_proposals": len(proposals),
            "n_reclassify": sum(p.recommend == "reclassify" for p in proposals)}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Prism-17 review agent")
    ap.add_argument("--pack", type=Path, required=True, help="Audit Pack folder, e.g. output/2026-07")
    ap.add_argument("--data", type=Path, default=Path("data/synthetic"))
    ap.add_argument("--register", type=Path, default=Path("governance/approved_mappings.csv"))
    ap.add_argument("--mode", choices=["offline", "claude", "auto"], default="auto",
                    help="auto = claude when ANTHROPIC_API_KEY is set, else offline")
    args = ap.parse_args(argv)
    mode = args.mode
    if mode == "auto":
        mode = "claude" if os.environ.get("ANTHROPIC_API_KEY") else "offline"
    print(json.dumps(review(args.pack, args.data, mode, args.register)))


if __name__ == "__main__":
    main()
