"""Faculty coordinator, Dean governance, and Sponsor DPDP-compliant views."""

from __future__ import annotations

from datetime import datetime, timedelta
import pandas as pd
import streamlit as st

from ..approval import ApprovalService
from ..auth import UserContext
from ..sponsorship import SponsorshipService
from .styles import badge_html


def render_faculty_view(user: UserContext, approval_svc: ApprovalService) -> None:
    st.subheader("Faculty Coordinator Workspace")
    st.caption(
        "Proposals start in 'pending' state and require Dean approval before students can register. Coordinators only view rosters for their own events."
    )

    with st.expander("Propose a New Event", expanded=False):
        with st.form("propose_event_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            title = c1.text_input("Event Title", placeholder="e.g. Cloud Native Sprint")
            category = c2.selectbox("Category", ["Coding", "Robotics", "Academic", "Workshop", "Cultural"])
            c3, c4, c5 = st.columns(3)
            venue = c3.text_input("Venue", placeholder="Seminar Hall A")
            default_dt = (datetime.now() + timedelta(days=5)).strftime("%Y-%m-%d 10:00")
            event_date = c4.text_input("Date & Time (YYYY-MM-DD HH:MM)", value=default_dt)
            capacity = int(c5.number_input("Seat Capacity", min_value=1, max_value=5000, value=50))
            sponsor_name = st.text_input("Sponsor (optional)", placeholder="TechCorp")
            description = st.text_area("Description", placeholder="Scope, prerequisites, and schedule summary.")
            submitted = st.form_submit_button("Submit Proposal for Dean Review", type="primary")

            if submitted:
                try:
                    ev_id = approval_svc.propose_event(
                        actor=user,
                        title=title,
                        category=category,
                        venue=venue,
                        event_date=event_date,
                        capacity=capacity,
                        description=description,
                        sponsor_name=sponsor_name,
                    )
                    st.success(f"Submitted event #{ev_id} for Dean approval.")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

    all_events = approval_svc.list_events(include_unapproved=True)
    my_events = [e for e in all_events if user.role == "dean" or e["coordinator_id"] == user.id]

    if not my_events:
        st.info("No events assigned to your account.")
        return

    st.markdown("#### My Events & Rosters")
    for ev in my_events:
        tone = {"approved": "ok", "pending": "warn", "rejected": "err"}.get(ev["status"], "muted")
        st.markdown(
            f"**{ev['title']}** · {ev['event_date']} · {ev['confirmed_count']}/{ev['capacity']} confirmed "
            f"({ev['waitlist_count']} waitlisted) · {badge_html(ev['status'], tone)}",
            unsafe_allow_html=True,
        )
        if ev["decision_note"]:
            st.caption(f"Dean note: {ev['decision_note']}")
        roster = approval_svc.get_coordinator_roster(user, ev["id"])
        if roster:
            df = pd.DataFrame(roster)
            df.columns = ["Username", "Student Name", "Dept", "Status", "Pass Code", "Updated (UTC)"]
            st.dataframe(df, width="stretch", hide_index=True)
        else:
            st.caption("No registrations yet.")


def render_dean_view(
    user: UserContext,
    approval_svc: ApprovalService,
    sponsor_svc: SponsorshipService,
) -> None:
    st.subheader("Dean Governance & Release Console")

    all_events = approval_svc.list_events(include_unapproved=True)
    pending = [e for e in all_events if e["status"] == "pending"]
    approved = [e for e in all_events if e["status"] == "approved"]
    total_confirmed = sum(e["confirmed_count"] for e in approved)

    m1, m2, m3 = st.columns(3)
    m1.metric("Pending Approvals", len(pending))
    m2.metric("Live Events", len(approved))
    m3.metric("Confirmed Seats", total_confirmed)

    st.markdown("#### Approval Queue")
    if not pending:
        st.info("No pending event proposals.")
    else:
        for ev in pending:
            with st.container(border=True):
                st.markdown(f"**{ev['title']}** ({ev['category']}) · {ev['venue']} · {ev['event_date']}")
                st.caption(f"Proposed by {ev['coordinator_name']} · Capacity: {ev['capacity']}")
                st.write(ev["description"])
                note = st.text_input("Decision note (optional)", key=f"note_{ev['id']}")
                c1, c2, _ = st.columns([1, 1, 3])
                if c1.button("Approve", key=f"app_{ev['id']}", type="primary", width="stretch"):
                    approval_svc.review_event(user, ev["id"], "approved", note)
                    st.success(f"Approved '{ev['title']}'.")
                    st.rerun()
                if c2.button("Reject", key=f"rej_{ev['id']}", width="stretch"):
                    approval_svc.review_event(user, ev["id"], "rejected", note)
                    st.warning(f"Rejected '{ev['title']}'.")
                    st.rerun()

    st.divider()
    st.markdown("#### Anonymized Audit Trail (DPDP Act 2023)")
    st.caption("Actor identities are hashed (`usr_...`); phone numbers and email addresses are never written to logs.")
    logs = sponsor_svc.get_audit_logs(user, limit=25)
    if logs:
        df = pd.DataFrame(logs)
        st.dataframe(df, width="stretch", hide_index=True)


def render_sponsor_view(user: UserContext, sponsor_svc: SponsorshipService) -> None:
    st.subheader("Sponsor Analytics Portal")
    st.info(
        "Privacy guard active (India DPDP Act, 2023): student phone numbers, emails, and individual identities are withheld from sponsor endpoints. Only aggregate attendance and department counts are exposed."
    )

    rows = sponsor_svc.get_sponsor_summary(user)
    if not rows:
        st.caption("No sponsored events linked to this account.")
        return

    total_inr = sum(r["amount_inr"] for r in rows)
    total_reach = sum(r["confirmed_count"] for r in rows)
    c1, c2, c3 = st.columns(3)
    c1.metric("Sponsored Events", len(rows))
    c2.metric("Total Contribution", f"₹{total_inr:,}")
    c3.metric("Confirmed Reach", total_reach)

    for r in rows:
        fill_pct = round(100 * r["confirmed_count"] / r["capacity"], 1) if r["capacity"] else 0.0
        with st.container(border=True):
            st.markdown(f"**{r['title']}** · Tier: `{r['tier']}` · ₹{r['amount_inr']:,}")
            st.caption(
                f"{r['event_date']} · {r['confirmed_count']}/{r['capacity']} seats filled ({fill_pct}%) · {r['waitlist_count']} waitlisted"
            )
            if r["department_breakdown"]:
                dept_df = pd.DataFrame(
                    [{"Department": k, "Confirmed Students": v} for k, v in r["department_breakdown"].items()]
                )
                st.bar_chart(dept_df.set_index("Department"), height=180)
            else:
                st.caption("No confirmed registrations yet.")
