import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from workmate import db  # noqa: E402


@pytest.fixture
def guest_db():
    """A fresh private copy of the seeded demo database, acting as the demo employee."""
    path = db.new_guest_db()
    db.current_db.set(path)
    db.current_emp.set(db.DEMO_EMP_ID)
    yield path
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass
