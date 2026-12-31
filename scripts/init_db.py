from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from brain_research.ledger import connect
db = ROOT / "experiments" / "brain_research.db"
db.parent.mkdir(parents=True, exist_ok=True)
with connect(db):
    pass
print(f"Initialized ledger: {db}")
