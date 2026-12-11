# Governance register

`approved_mappings.csv` is written by `python -m prism17.lock`. Each row is one decision a
named controller took on an exception (cost centre, vendor, description, decision,
approver, timestamp, month). The review agent reads it first. A decision on a posting
with a specific description is proposed again, with its source, when the same centre,
vendor and description recur. A decision on a vague description ("Misc", an invoice
number) is shown only as a precedent in the evidence: the text does not show that the
new posting is like the approved one, so the agent weighs the vendor's history instead.

Treat this file as part of the audit trail: change it only through the lock step.
