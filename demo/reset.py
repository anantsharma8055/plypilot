"""Reset the demo: clears saved orders, uploads, learned aliases and any catalogue, stock,
customer or settings edits made in the dashboard, so every run starts from the same data."""
import shutil
from pathlib import Path

data = Path(__file__).resolve().parent.parent / "app" / "data"
for p in ("orders", "uploads"):
    shutil.rmtree(data / p, ignore_errors=True)
for f in ("learned_aliases.json", "catalogue.json", "settings.json", "customers.json"):
    (data / f).unlink(missing_ok=True)
print("demo state cleared")
