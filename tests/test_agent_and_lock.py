import json
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from prism17 import agent_reviewer as ag
from prism17 import lock as lk
from prism17.calendar_utils import nth_working_day, previous_month
from prism17.pipeline import close_month

D = Decimal


@pytest.fixture
def pack(data_dir, tmp_path):
    close_month(data_dir, "2026-02", tmp_path)
    return tmp_path / "2026-02"


def run_offline(pack, data_dir, tmp_path):
    return ag.review(pack, data_dir, "offline", tmp_path / "register.csv")


# ---- keyword rules ---------------------------------------------------------- #
@pytest.mark.parametrize("text,expected", [
    ("M&A data room cloud workspace", "non_attributable"),
    ("SST capital optimisation study", "non_attributable"),
    ("Pricing actuary salaries", "attributable_acquisition"),
    ("Reserving model run - IFRS 17 FCF", "attributable_maintenance"),
    ("Policy admin system hosting", "attributable_maintenance"),
    ("Cloud storage", "apply_key"),
])
def test_rules(text, expected):
    assert ag.classify_text(text)[0] == expected


# ---- offline triage ---------------------------------------------------------- #
def test_review_writes_forms_and_keeps_everything_pending(pack, data_dir, tmp_path):
    res = run_offline(pack, data_dir, tmp_path)
    exc = json.loads((pack / "exceptions.json").read_text())
    dec = json.loads((pack / "review" / "decisions.json").read_text())
    assert res["n_proposals"] == len(exc) > 0
    assert set(dec["decisions"]) == {e["posting_id"] for e in exc}
    assert all(v["decision"] == "pending" for v in dec["decisions"].values())
    md = (pack / "review" / "REVIEW.md").read_text()
    assert "reconciliation **pass**" in md and "How to approve" in md


def test_unknown_vendor_keeps_pnl_default(data_dir):
    gl = __import__("pandas").read_csv(data_dir / "gl_trial_balance.csv", dtype=str, keep_default_na=False)
    exc = {"posting_id": "X", "month": "2026-05", "cost_center": "ITC", "amount": "10.00", "description": "Misc",
           "vendor": "Various", "default_bucket": "non_attributable"}
    p = ag.triage_offline(exc, gl, ag.load_register(data_dir / "none.csv"))
    assert p.proposed == "non_attributable" and p.recommend == "keep_default"


def test_register_match_wins(data_dir, tmp_path):
    import pandas as pd
    reg = pd.DataFrame([{"cost_center": "ITC", "vendor": "Azure", "description": "Sundry",
                         "decision": "attributable_maintenance", "approved_by": "Controller",
                         "approved_at": "2026-02-05", "month": "2026-01"}])
    gl = pd.read_csv(data_dir / "gl_trial_balance.csv", dtype=str, keep_default_na=False)
    exc = {"posting_id": "X", "month": "2026-05", "cost_center": "ITC", "amount": "10.00", "description": "Sundry",
           "vendor": "Azure", "default_bucket": "non_attributable"}
    p = ag.triage_offline({**exc, "description": "Azure hosting policy admin system"}, gl,
                          reg.assign(description="Azure hosting policy admin system"))
    assert (p.source, p.proposed, p.recommend) == ("register", "attributable_maintenance", "reclassify")


def test_register_precedent_on_vague_text_is_evidence_only(data_dir):
    import pandas as pd
    reg = pd.DataFrame([{"cost_center": "ITC", "vendor": "Azure", "description": "Sundry",
                         "decision": "attributable_maintenance", "approved_by": "Controller",
                         "approved_at": "2026-02-05", "month": "2026-01"}])
    gl = pd.read_csv(data_dir / "gl_trial_balance.csv", dtype=str, keep_default_na=False)
    exc = {"posting_id": "X", "month": "2026-05", "cost_center": "ITC", "amount": "10.00", "description": "Sundry",
           "vendor": "Azure", "default_bucket": "non_attributable"}
    p = ag.triage_offline(exc, gl, reg)
    assert p.source != "register"
    assert any(e.startswith("precedent:") for e in p.evidence)


# ---- Claude mode with a stub client (no network) ----------------------------- #
class StubClient:
    def __init__(self, payload):
        text = json.dumps(payload)
        msg = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: msg))


def test_claude_mode_uses_valid_answers_and_rejects_invented_figures(pack, data_dir, tmp_path):
    exc = json.loads((pack / "exceptions.json").read_text())
    answer = {"proposals": [{"posting_id": exc[0]["posting_id"], "proposed": "apply_key", "confidence": 0.8,
                             "rationale": "stub"},
                            {"posting_id": "NOT-A-POSTING", "proposed": "bogus", "confidence": 3, "rationale": "x"}],
              "commentary": "Costs rose by CHF 987,654.32 this month."}
    res = ag.review(pack, data_dir, "claude", tmp_path / "r.csv", client=StubClient(answer))
    props = json.loads((pack / "review" / "proposals.json").read_text())
    assert res["mode"].startswith("claude (1 of")
    assert props[0]["proposed"] == "apply_key" and props[0]["source"] == "claude"
    assert all(p["source"] != "claude" for p in props[1:])  # no valid answer -> offline kept
    assert "987,654.32" not in (pack / "review" / "REVIEW.md").read_text()


def test_claude_failure_falls_back_to_offline(pack, data_dir, tmp_path):
    class Broken:
        beta = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: (_ for _ in ()).throw(RuntimeError("x"))))
    res = ag.review(pack, data_dir, "claude", tmp_path / "r.csv", client=Broken())
    assert res["mode"].startswith("offline (Claude unavailable")


def test_grounding_check():
    facts = {"gl_total": "5780717.49"}
    assert ag.figures_are_grounded("Ledger CHF 5,780,717.49 balanced.", facts)
    assert not ag.figures_are_grounded("Ledger CHF 5,780,999.00.", facts)
    assert not ag.figures_are_grounded("Exceptions of CHF 7,807.", facts)  # substring of the total
    assert ag.figures_are_grounded("Ledger CHF 5,780,717 balanced.", facts)  # rounded to francs


# ---- lock --------------------------------------------------------------------- #
def _decide(pack, choice, approver="A. Controller"):
    path = pack / "review" / "decisions.json"
    d = json.loads(path.read_text())
    d["approved_by"] = approver
    for v in d["decisions"].values():
        v["decision"] = choice
    path.write_text(json.dumps(d))


def test_lock_refuses_pending_and_anonymous(pack, data_dir, tmp_path):
    run_offline(pack, data_dir, tmp_path)
    with pytest.raises(lk.LockError, match="approved_by"):
        lk.lock(pack, data_dir, tmp_path / "register.csv")
    d = json.loads((pack / "review" / "decisions.json").read_text())
    d["approved_by"] = "A. Controller"
    (pack / "review" / "decisions.json").write_text(json.dumps(d))
    with pytest.raises(lk.LockError, match="pending"):
        lk.lock(pack, data_dir, tmp_path / "register.csv")


def test_lock_applies_reclassification_and_still_balances(pack, data_dir, tmp_path):
    run_offline(pack, data_dir, tmp_path)
    before = json.loads((pack / "run_manifest.json").read_text())
    _decide(pack, "attributable_maintenance")
    m = lk.lock(pack, data_dir, tmp_path / "register.csv")
    exc_total = D(before["exceptions_amount"])
    assert D(m["gl_total"]) == D(before["gl_total"])
    assert D(m["bucket_totals"]["non_attributable"]) == D(before["bucket_totals"]["non_attributable"]) - exc_total
    assert D(m["bucket_totals"]["attributable_maintenance"]) == \
        D(before["bucket_totals"]["attributable_maintenance"]) + exc_total
    assert (pack / "final" / "csm_input.csv").exists()
    assert (tmp_path / "register.csv").read_text().count("\n") == 1 + m["reclassified"]
    with pytest.raises(lk.LockError, match="already locked"):
        lk.lock(pack, data_dir, tmp_path / "register.csv")


def test_lock_keeping_defaults_changes_nothing(pack, data_dir, tmp_path):
    run_offline(pack, data_dir, tmp_path)
    before = json.loads((pack / "run_manifest.json").read_text())
    _decide(pack, "non_attributable")
    m = lk.lock(pack, data_dir, tmp_path / "register.csv")
    assert m["bucket_totals"] == before["bucket_totals"] and m["reclassified"] == 0


def test_override_only_allowed_on_fallback_postings(data_dir, tmp_path):
    with pytest.raises(ValueError, match="fallback"):
        close_month(data_dir, "2026-02", tmp_path, overrides={"202602-UW-001": "non_attributable"})


# ---- calendar ------------------------------------------------------------------ #
def test_third_working_day():
    assert nth_working_day(2027, 1, 3) == date(2027, 1, 5)   # Fri 1, Mon 4, Tue 5
    assert nth_working_day(2026, 11, 3) == date(2026, 11, 4)  # Sun 1 -> Mon 2, Tue 3, Wed 4
    assert previous_month(date(2027, 1, 5)) == "2026-12"


def test_lock_refuses_missing_or_unknown_decisions(pack, data_dir, tmp_path):
    run_offline(pack, data_dir, tmp_path)
    path = pack / "review" / "decisions.json"
    d = json.loads(path.read_text())
    d["approved_by"] = "Controller"
    ids = list(d["decisions"])
    for pid in ids:
        d["decisions"][pid]["decision"] = "non_attributable"
    dropped = dict(d, decisions={k: v for k, v in d["decisions"].items() if k != ids[0]})
    path.write_text(json.dumps(dropped))
    with pytest.raises(lk.LockError, match="has no decision"):
        lk.read_decisions(pack)
    extra = dict(d, decisions={**d["decisions"], "GL-999": {"decision": "non_attributable"}})
    path.write_text(json.dumps(extra))
    with pytest.raises(lk.LockError, match="not one of this month"):
        lk.read_decisions(pack)


def test_lock_refuses_changed_inputs(pack, data_dir, tmp_path):
    run_offline(pack, data_dir, tmp_path)
    path = pack / "review" / "decisions.json"
    d = json.loads(path.read_text())
    d["approved_by"] = "Controller"
    for v in d["decisions"].values():
        v["decision"] = "non_attributable"
    path.write_text(json.dumps(d))
    man = json.loads((pack / "run_manifest.json").read_text())
    man["input_manifest_sha256"] = "0" * 64
    (pack / "run_manifest.json").write_text(json.dumps(man))
    with pytest.raises(lk.LockError, match="input data differ"):
        lk.lock(pack, data_dir, tmp_path / "reg.csv")
    assert not (pack / "final").exists()


def test_nth_working_day_rejects_non_positive():
    with pytest.raises(ValueError):
        nth_working_day(2026, 7, 0)


def test_earlier_locked_months_feed_the_variance_history(data_dir, tmp_path):
    close_month(data_dir, "2026-01", tmp_path)
    final = tmp_path / "2026-01" / "final"
    final.mkdir(parents=True)
    exc = json.loads((tmp_path / "2026-01" / "exceptions.json").read_text())
    assert exc
    pid = exc[0]["posting_id"]
    (final / "lock_manifest.json").write_text(json.dumps({"decisions": {pid: "attributable_maintenance"}}))
    from prism17.pipeline import locked_overrides
    assert locked_overrides(tmp_path, "2026-01") == {pid: "attributable_maintenance"}
