"""AK Growth Studio - private autonomous Instagram growth, content intelligence and
public-comment community management for a single creator account.

Permanent rule: this application never accesses Instagram Direct Messages.
See akgs.policy for the backend enforcement.
"""

__version__ = "2.0.47"

try:  # owner-approved hot patches (see akgs/hotpatch.py); must run before any other akgs module is imported
    from . import hotpatch as _hotpatch
    _hotpatch.install()
except Exception:  # noqa: BLE001
    pass
