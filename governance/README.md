# Governance register

`approved_mappings.csv` is written by `python -m prism17.lock`. Each row is one decision a
named controller took on an exception (cost centre, vendor, description, decision,
approver, timestamp, month). The review agent reads it first, so a decision taken once
is proposed again, with its source, the next time the same posting appears.

Treat this file as part of the audit trail: change it only through the lock step.
