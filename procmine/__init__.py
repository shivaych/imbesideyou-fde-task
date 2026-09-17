"""procmine — tooling for the "operation logs -> automation proposal" task.

Modules
- loader: read sessions/chunks of events.jsonl into one time-ordered list
- gt:     read and clean the Dataset A ground truth into executions
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATASET_A = ROOT / "dataset_a"
DATASET_B = ROOT / "dataset_b"
