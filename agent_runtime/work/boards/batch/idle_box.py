"""``idle_box`` — whether this box is quiet enough for a quiet-box batch lane to start."""

from __future__ import annotations

__layer__ = "stores"
__all__ = ["idle_box"]


def idle_box(*, cpu_max: float = 50.0, python_max: int = 20) -> bool:
    """``Dispatching a lane.md`` § 2's two numbers: CPU under 50 % and fewer than 20 python processes."""

    try:
        import psutil
    except ImportError:
        return False
    pythons = sum(1 for p in psutil.process_iter(["name"]) if "python" in str(p.info.get("name") or "").lower())
    return psutil.cpu_percent(interval=0.5) < cpu_max and pythons < python_max
