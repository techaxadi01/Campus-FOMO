"""Public events catalogue, atomic seat booking, and student passes."""

from __future__ import annotations

import html
import streamlit as st

from ..approval import ApprovalService
from ..auth import UserContext
from ..notifier import SQLiteNotifier
from ..registration import RegistrationService
from .styles import badge_html


def render_events_view(
    db_path: str,
    user: UserContext,
    approval_svc: ApprovalService,
    reg_svc: RegistrationService,
) -> None:
    st.subheader("Approved Campus Events")
    st.caption(
        "Only Dean-approved events appear here. Seat booking uses an atomic database transaction so concurrent requests cannot overbook."
    )

    events = approval_svc.list_events(include_unapproved=False)
    categories = ["All"] + sorted({e["category"] for e in events})

    col_search, col_cat = st.columns([2, 1])
    query = col_search.text_input("Filter events", placeholder="Search by title, venue, or sponsor...")
    selected_cat = col_cat.selectbox("Category", categories)

    student_regs = (
        {r["event_id"]: r for r in reg_svc.list_student_registrations(user.id)}
        if user.role == "student"
        else {}
    )

    filtered = [
        ev
        for ev in events
        if (selected_cat == "All" or ev["category"] == selected_cat)
        and (
            not query.strip()
            or query.lower() in ev["title"].lower()
            or query.lower() in ev["venue"].lower()
            or query.lower() in ev["sponsor_name"].lower()
        )
    ]

    if not filtered:
        st.info("No matching approved events found.")
        return

    for ev in filtered:
        confirmed = ev["confirmed_count"]
        cap = ev["capacity"]
        seats_left = max(0, cap - confirmed)
        waitlisted = ev["waitlist_count"]

        if seats_left == 0:
            seat_badge = badge_html(f"Full · {waitlisted} waitlisted", "warn")
        elif seats_left <= 2:
            seat_badge = badge_html(f"{seats_left} seat left ({confirmed}/{cap})", "warn")
        else:
            seat_badge = badge_html(f"{seats_left} open ({confirmed}/{cap})", "ok")

        sponsor_tag = f" · Sponsored by {html.escape(ev['sponsor_name'])}" if ev["sponsor_name"] else ""
        st.markdown(
            f"""
            <div class="cf-card">
                <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:0.75rem;flex-wrap:wrap;">
                    <div>
                        <div class="cf-card-title">{html.escape(ev['title'])}</div>
                        <div class="cf-meta">{html.escape(ev['category'])} · {html.escape(ev['venue'])} · {html.escape(ev['event_date'])}{sponsor_tag}</div>
                    </div>
                    <div>{seat_badge}</div>
                </div>
                <div class="cf-desc">{html.escape(ev['description'])}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if user.role == "student":
            existing = student_regs.get(ev["id"])
            c1, c2 = st.columns([3, 1])
            if existing:
                if existing["status"] == "confirmed":
                    c1.caption(f"Registered · Pass `{existing['ticket_code']}`")
                else:
                    c1.caption(f"On waitlist · Position #{existing['waitlist_position']}")
                if c2.button("Cancel seat", key=f"cancel_{ev['id']}", width="stretch"):
                    res = reg_svc.cancel(ev["id"], user.id)
                    if res.outcome == "service_unavailable":
                        st.error(res.message)
                    else:
                        st.success(res.message)
                    st.rerun()
            else:
                btn_label = "Join waitlist" if seats_left == 0 else "Register"
                c1.caption(f"Coordinator: {ev['coordinator_name']}")
                if c2.button(
                    btn_label,
                    key=f"reg_{ev['id']}",
                    type="primary" if seats_left > 0 else "secondary",
                    width="stretch",
                ):
                    res = reg_svc.register(ev["id"], user.id)
                    if res.outcome == "confirmed":
                        st.session_state["flash_msg"] = ("success", f"{res.message} Pass: {res.ticket_code}")
                    elif res.outcome == "waitlisted":
                        st.session_state["flash_msg"] = ("warning", res.message)
                    elif res.outcome == "service_unavailable":
                        st.session_state["flash_msg"] = ("error", res.message)
                    else:
                        st.session_state["flash_msg"] = ("info", res.message)
                    st.rerun()
        else:
            st.caption(f"Coordinator: {ev['coordinator_name']} · Switch to a student account to register.")


def render_passes_view(
    user: UserContext,
    reg_svc: RegistrationService,
    notifier: SQLiteNotifier,
) -> None:
    st.subheader("My Passes & Notifications")
    passes = reg_svc.list_student_registrations(user.id)

    if not passes:
        st.info("You have no active registrations or waitlist entries yet.")
    else:
        for item in passes:
            status_tone = "ok" if item["status"] == "confirmed" else "warn"
            detail = (
                f'Pass <span class="cf-mono">{html.escape(item["ticket_code"])}</span>'
                if item["status"] == "confirmed"
                else f"Waitlist position #{item['waitlist_position']}"
            )
            st.markdown(
                f"""
                <div class="cf-card">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;">
                        <div>
                            <div class="cf-card-title">{html.escape(item['title'])}</div>
                            <div class="cf-meta">{html.escape(item['venue'])} · {html.escape(item['event_date'])}</div>
                        </div>
                        <div>{badge_html(item['status'], status_tone)}</div>
                    </div>
                    <div class="cf-detail">{detail}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.divider()
    st.markdown("#### Delivery Log (`Notifier` interface)")
    notes = notifier.list_for_user(user.username, limit=15)
    if not notes:
        st.caption("No notifications sent to this account yet.")
    else:
        for n in notes:
            st.markdown(f"- `{n.created_at}` · **{n.channel}** — {n.message}")
