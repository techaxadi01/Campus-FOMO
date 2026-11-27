"""CampusFest Streamlit entrypoint."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import streamlit as st

# Ensure `src/` is importable when launched from repository root via `streamlit run app.py`
SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from campusfest.approval import ApprovalService
from campusfest.auth import authenticate, get_user_by_username, register_student
from campusfest.db import DEFAULT_DB_PATH, DatabaseUnavailableError, seed_demo_data
from campusfest.notifier import SQLiteNotifier
from campusfest.registration import RegistrationService
from campusfest.sponsorship import SponsorshipService
from campusfest.ui.events_view import render_events_view, render_passes_view
from campusfest.ui.lab_view import render_lab_view
from campusfest.ui.roles_view import render_dean_view, render_faculty_view, render_sponsor_view
from campusfest.ui.styles import inject_styles

DEMO_ACCOUNTS = {
    "Aarav Kulkarni (Student · MCA)": "aarav",
    "Meera Nair (Student · CSE)": "meera",
    "Dr. Kavita Sharma (Faculty Coordinator)": "prof_sharma",
    "Dr. Suresh Rao (Dean)": "dean_rao",
    "Kiran Bhat (TechCorp Sponsor)": "techcorp",
}


def _reset_demo_database(db_path: Path) -> None:
    if db_path.exists():
        os.remove(db_path)
    for suffix in ("-wal", "-shm"):
        sidecar = Path(f"{db_path}{suffix}")
        if sidecar.exists():
            os.remove(sidecar)
    seed_demo_data(db_path)


def main() -> None:
    st.set_page_config(
        page_title="CampusFest — Event Operations",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    if "dark_mode" not in st.session_state:
        st.session_state["dark_mode"] = False

    db_path = DEFAULT_DB_PATH
    try:
        seed_demo_data(db_path)
    except DatabaseUnavailableError as exc:
        st.error(f"Database initialization failed: {exc}")
        st.stop()

    notifier = SQLiteNotifier(db_path)
    reg_svc = RegistrationService(db_path, notifier=notifier)
    approval_svc = ApprovalService(db_path, notifier=notifier)
    sponsor_svc = SponsorshipService(db_path)

    if "active_username" not in st.session_state:
        st.session_state["active_username"] = "aarav"

    with st.sidebar:
        st.markdown("### CampusFest")
        st.caption("College event operations & governance")

        mode = st.radio(
            "Session mode",
            ["Quick Role Switcher", "Sign In / Register"],
            label_visibility="collapsed",
        )

        if mode == "Quick Role Switcher":
            labels = list(DEMO_ACCOUNTS.keys())
            current_u = st.session_state["active_username"]
            default_idx = 0
            for idx, lbl in enumerate(labels):
                if DEMO_ACCOUNTS[lbl] == current_u:
                    default_idx = idx
                    break
            picked = st.selectbox("Active Persona", labels, index=default_idx)
            st.session_state["active_username"] = DEMO_ACCOUNTS[picked]
        else:
            tab_login, tab_reg = st.tabs(["Sign In", "Register"])
            with tab_login:
                with st.form("login_form"):
                    u_in = st.text_input("Username", placeholder="aarav")
                    p_in = st.text_input("Password", type="password", placeholder="campusfest")
                    if st.form_submit_button("Sign In", width="stretch"):
                        ctx = authenticate(db_path, u_in, p_in)
                        if ctx is None:
                            st.error("Invalid credentials.")
                        else:
                            st.session_state["active_username"] = ctx.username
                            st.rerun()
            with tab_reg:
                with st.form("register_form", clear_on_submit=True):
                    r_user = st.text_input("Username")
                    r_name = st.text_input("Full Name")
                    r_dept = st.selectbox("Department", ["MCA", "CSE", "IT", "ECE"])
                    r_phone = st.text_input("Phone")
                    r_email = st.text_input("Email")
                    r_pw = st.text_input("Password", type="password")
                    if st.form_submit_button("Create Student Account", width="stretch"):
                        try:
                            ctx = register_student(db_path, r_user, r_name, r_dept, r_phone, r_email, r_pw)
                            st.session_state["active_username"] = ctx.username
                            st.success("Account created.")
                            st.rerun()
                        except Exception as exc:
                            st.error(str(exc))

        try:
            user = get_user_by_username(db_path, st.session_state["active_username"])
        except DatabaseUnavailableError:
            user = None

        st.divider()
        nav_options = ["Events"]
        if user and user.role == "student":
            nav_options.append("My Passes & Alerts")
        if user and user.role in ("faculty", "dean"):
            nav_options.append("Faculty Workspace")
        if user and user.role == "dean":
            nav_options.append("Dean Governance")
        if user and user.role in ("sponsor", "dean"):
            nav_options.append("Sponsor Portal")
        nav_options.append("Reliability & Scale Lab")

        active_page = st.radio("Navigation", nav_options)

        st.divider()
        if st.button("Reset Demo Data", width="stretch"):
            _reset_demo_database(db_path)
            st.session_state["active_username"] = "aarav"
            st.rerun()

    col_brand, col_user, col_theme = st.columns([5.4, 3.1, 1.5], vertical_alignment="center")
    with col_brand:
        st.markdown(
            """
            <div class="cf-title">CampusFest</div>
            <div class="cf-subtitle">Atomic registration, role-scoped governance, and DPDP-safe analytics</div>
            """,
            unsafe_allow_html=True,
        )
    with col_user:
        pill_text = (
            f"<strong>{user.full_name}</strong> · {user.role.title()} ({user.department})"
            if user is not None
            else "<strong>System</strong> · Outage Simulation"
        )
        st.markdown(
            f'<div style="display:flex;justify-content:flex-end;"><div class="cf-user-pill">{pill_text}</div></div>',
            unsafe_allow_html=True,
        )
    with col_theme:
        st.session_state["dark_mode"] = st.toggle(
            "Dark theme",
            value=st.session_state["dark_mode"],
            key="theme_toggle",
        )

    inject_styles(dark_mode=st.session_state["dark_mode"])
    st.markdown('<hr class="cf-nav-rule" />', unsafe_allow_html=True)

    if user is None:
        st.warning("Unable to load user profile while database outage simulation is active.")
        render_lab_view()
        return

    if "flash_msg" in st.session_state:
        kind, text = st.session_state.pop("flash_msg")
        getattr(st, kind)(text)

    if active_page == "Events":
        render_events_view(str(db_path), user, approval_svc, reg_svc)
    elif active_page == "My Passes & Alerts":
        render_passes_view(user, reg_svc, notifier)
    elif active_page == "Faculty Workspace":
        render_faculty_view(user, approval_svc)
    elif active_page == "Dean Governance":
        render_dean_view(user, approval_svc, sponsor_svc)
    elif active_page == "Sponsor Portal":
        render_sponsor_view(user, sponsor_svc)
    elif active_page == "Reliability & Scale Lab":
        render_lab_view()


if __name__ == "__main__":
    main()
