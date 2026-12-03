"""Safety guard: the application must never be able to place or modify trades."""
import re
from pathlib import Path

FORBIDDEN = re.compile(r"\b(order_send|order_check|order_calc_margin|positions_get|orders_get|position_close|TRADE_ACTION_\w+|ORDER_TYPE_\w+)\b")


def test_no_order_functions_anywhere():
    root = Path(__file__).resolve().parents[1]
    offenders = []
    for path in list((root / "xau_analyst").rglob("*.py")) + list((root / "tools").rglob("*.py")):
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if FORBIDDEN.search(line):
                offenders.append(f"{path.relative_to(root)}:{i}: {line.strip()}")
    assert not offenders, "Trading functions are not allowed:\n" + "\n".join(offenders)
