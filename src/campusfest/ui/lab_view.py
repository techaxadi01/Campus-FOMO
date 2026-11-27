"""Reliability, concurrency testing, and COCOMO II estimation lab."""

from __future__ import annotations

import io
import threading
import unittest
from pathlib import Path
import pandas as pd
import streamlit as st

from ..db import is_simulated_outage, set_simulated_outage
from ..estimation import brooks_communication_paths, cocomo2_estimate
from ..registration import NaiveEvent, SafeEvent


def _run_concurrency_race(capacity: int, prefilled: int, racers: int) -> dict:
    """Execute concurrent registration threads against NaiveEvent and SafeEvent."""
    naive = NaiveEvent(capacity=capacity, delay_s=0.008)
    safe = SafeEvent(capacity=capacity, delay_s=0.008)

    for i in range(prefilled):
        naive.registered.append(f"existing_{i}")
        safe.registered.append(f"existing_{i}")

    barrier_naive = threading.Barrier(racers)
    barrier_safe = threading.Barrier(racers)

    def hit_naive(idx: int) -> None:
        barrier_naive.wait()
        naive.register(f"racer_{idx}")

    def hit_safe(idx: int) -> None:
        barrier_safe.wait()
        safe.register(f"racer_{idx}")

    t1 = [threading.Thread(target=hit_naive, args=(i,)) for i in range(racers)]
    for t in t1:
        t.start()
    for t in t1:
        t.join()

    t2 = [threading.Thread(target=hit_safe, args=(i,)) for i in range(racers)]
    for t in t2:
        t.start()
    for t in t2:
        t.join()

    return {
        "capacity": capacity,
        "prefilled": prefilled,
        "racers": racers,
        "naive_total": len(naive.registered),
        "safe_confirmed": len(safe.registered),
        "safe_waitlisted": len(safe.waitlist),
    }


def render_lab_view() -> None:
    st.subheader("Reliability, Testing & Estimation Lab")
    st.caption(
        "Empirical demonstrations for concurrency safety, fault tolerance, automated verification, and COCOMO II sizing."
    )

    tab_race, tab_tests, tab_est = st.tabs(
        ["Last-Seat Concurrency", "Automated Test Suite", "COCOMO II & Brooks's Law"]
    )

    with tab_race:
        st.markdown("#### 1. Check-Then-Act Race vs. Atomic Lock")
        st.write(
            "When 99 of 100 seats are taken and 50 students click **Register** simultaneously, an unguarded check-then-act lets everyone past the check before anyone inserts."
        )
        c1, c2, c3 = st.columns(3)
        capacity = int(c1.number_input("Event capacity", min_value=10, max_value=500, value=100))
        prefilled = int(c2.number_input("Already taken", min_value=0, max_value=capacity - 1, value=capacity - 1))
        racers = int(c3.number_input("Simultaneous clicks", min_value=2, max_value=100, value=50))

        if st.button("Run Concurrent Burst", type="primary"):
            res = _run_concurrency_race(capacity, prefilled, racers)
            r1, r2 = st.columns(2)
            overbooked = res["naive_total"] - res["capacity"]
            r1.metric(
                "NaiveEvent (check then act)",
                f"{res['naive_total']} / {res['capacity']}",
                delta=f"+{overbooked} overbooked" if overbooked > 0 else "OK",
                delta_color="inverse",
            )
            r2.metric(
                "SafeEvent (atomic lock + waitlist)",
                f"{res['safe_confirmed']} / {res['capacity']}",
                delta=f"{res['safe_waitlisted']} cleanly waitlisted",
                delta_color="normal",
            )

        st.divider()
        st.markdown("#### 2. Failure-Mode Injection (Database Outage)")
        st.write(
            "Simulate a database outage, then switch to **Events** and click Register to verify the app returns a safe failure message instead of crashing."
        )
        outage = st.toggle("Simulate Database Outage", value=is_simulated_outage())
        if outage != is_simulated_outage():
            set_simulated_outage(outage)
            st.rerun()
        if is_simulated_outage():
            st.warning("Simulated DB outage is ACTIVE. Registration and cancellation calls will gracefully degrade.")

    with tab_tests:
        st.markdown("#### Five-Class Verification Suite (`unittest`)")
        st.caption(
            "Covers Normal, Boundary (99->100), Edge/Waitlist + Cancel Promotion, 50-Thread Concurrency, DB Outage Failure, RBAC, and DPDP Privacy."
        )
        if st.button("Run Test Suite", type="primary"):
            tests_dir = Path(__file__).resolve().parents[3] / "tests"
            loader = unittest.TestLoader()
            suite = loader.discover(str(tests_dir), pattern="test_*.py")
            buf = io.StringIO()
            runner = unittest.TextTestRunner(stream=buf, verbosity=2)
            result = runner.run(suite)

            m1, m2, m3 = st.columns(3)
            m1.metric("Tests Run", result.testsRun)
            m2.metric("Failures", len(result.failures))
            m3.metric("Errors", len(result.errors))

            if result.wasSuccessful():
                st.success("All tests passed.")
            else:
                st.error("Some tests failed.")
            st.code(buf.getvalue(), language="text")

    with tab_est:
        st.markdown("#### COCOMO II Effort & Schedule Estimator")
        c1, c2 = st.columns(2)
        ksloc = c1.slider("Estimated Size (KSLOC)", min_value=0.5, max_value=25.0, value=3.0, step=0.5)
        scale_sum = c2.slider("Sum of Scale Factors (default 19 -> E=1.10)", min_value=5.0, max_value=35.0, value=19.0, step=1.0)
        c3, c4, c5 = st.columns(3)
        rel = c3.select_slider("Required Reliability (RELY)", options=[0.82, 0.92, 1.00, 1.10, 1.26], value=1.10)
        pcap = c4.select_slider("Team Capability (ACAP/PCAP)", options=[0.76, 0.88, 1.00, 1.15, 1.34], value=1.15)
        tool = c5.select_slider("Tool Support (TOOL)", options=[0.78, 0.858, 0.90, 1.00, 1.09, 1.17], value=0.858)

        est = cocomo2_estimate(ksloc, scale_sum, rel, pcap, tool)
        e1, e2, e3, e4 = st.columns(4)
        e1.metric("Exponent (E)", est.exponent)
        e2.metric("Effort (PM)", est.effort_person_months)
        e3.metric("Schedule (Months)", est.schedule_months)
        e4.metric("Avg Team Size", est.recommended_team_size)

        st.divider()
        st.markdown("#### Brooks's Law: Communication Paths `n(n - 1) / 2`")
        team_n = st.slider("Team Size (n)", min_value=1, max_value=20, value=4)
        st.write(f"A team of **{team_n}** engineers has **{brooks_communication_paths(team_n)}** pairwise communication channels.")
        chart_df = pd.DataFrame(
            [{"Team Size": n, "Communication Paths": brooks_communication_paths(n)} for n in range(1, 21)]
        ).set_index("Team Size")
        st.line_chart(chart_df, height=200)
