"""COCOMO II effort/schedule estimation and Brooks's communication-path model."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class CocomoResult:
    ksloc: float
    exponent: float
    effort_multiplier_product: float
    effort_person_months: float
    schedule_months: float
    recommended_team_size: float


def cocomo2_estimate(
    ksloc: float,
    scale_factor_sum: float = 19.0,
    reliability: float = 1.10,
    team_capability: float = 1.15,
    tool_support: float = 0.858,
) -> CocomoResult:
    """Compute COCOMO II effort (PM) and nominal schedule (months).

    Default values match the CampusFest handbook benchmark:
    3 KSLOC, E=1.10, prod(EM)=1.085 -> ~10.7 PM, ~7.8 months.
    """
    if ksloc <= 0:
        raise ValueError("KSLOC must be positive.")

    exponent = 0.91 + 0.01 * scale_factor_sum
    em_product = reliability * team_capability * tool_support
    effort_pm = 2.94 * (ksloc ** exponent) * em_product
    schedule_exp = 0.28 + 0.2 * (exponent - 0.91)
    schedule_months = 3.67 * (effort_pm ** schedule_exp)
    team_size = effort_pm / schedule_months if schedule_months > 0 else 0.0

    return CocomoResult(
        ksloc=round(ksloc, 2),
        exponent=round(exponent, 4),
        effort_multiplier_product=round(em_product, 4),
        effort_person_months=round(effort_pm, 2),
        schedule_months=round(schedule_months, 2),
        recommended_team_size=round(team_size, 2),
    )


def brooks_communication_paths(team_size: int) -> int:
    """Return n(n - 1) / 2 human communication channels for team size n."""
    if team_size < 0:
        raise ValueError("Team size cannot be negative.")
    return (team_size * (team_size - 1)) // 2


def simulate_metr_productivity_impact(base_hours: float, ai_delta_pct: float) -> float:
    """Apply measured speed delta (negative = faster, positive = slower per METR 2025)."""
    return round(base_hours * (1.0 + ai_delta_pct / 100.0), 2)
