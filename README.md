# CampusFest

A modular college event management platform built with Python, SQLite, and Streamlit.

CampusFest handles multi-role event operations—student registration, faculty proposals, Dean approval, sponsor analytics, and automated waitlists—with strict transaction safety and privacy boundaries.

## Key Engineering Decisions

- **Atomic Last-Seat Booking (`BEGIN IMMEDIATE`)**: Seat availability checks and insertions happen inside a single SQLite `IMMEDIATE` transaction (`src/campusfest/registration.py`). Concurrent bursts on the final seat result in one confirmed ticket and deterministic FIFO waitlisting for the remaining requests.
- **Automatic Waitlist Promotion**: Cancelling a confirmed seat atomically promotes the earliest waitlisted student and emits a notification.
- **Role-Based Access Control (RBAC)**:
  - **Student**: Browse Dean-approved events, register/cancel seats, view pass codes and notifications.
  - **Faculty Coordinator**: Submit event proposals and view rosters strictly for events they coordinate.
  - **Dean**: Approve or reject pending proposals before publication and inspect anonymized system audit logs.
  - **Sponsor**: View tier contributions, fill rates, and department-level aggregates.
- **Privacy by Default (DPDP Act, 2023)**: Student phone numbers and emails are omitted from sponsor APIs, UI views, and audit logs (`audit_logs` records non-reversible `usr_<sha256>` references).
- **Information Hiding**: Delivery channels are abstracted behind a `Notifier` protocol (`src/campusfest/notifier.py`), isolating notification transport from business logic.
- **Salted Password Hashing**: Passwords use `PBKDF2-HMAC-SHA256` (120,000 iterations, 16-byte per-user salt) via Python's standard `hashlib` and constant-time `hmac.compare_digest`.

## Architecture

```mermaid
flowchart LR
    UI[Streamlit UI] --> Auth[auth.py]
    UI --> Reg[registration.py]
    UI --> App[approval.py]
    UI --> Spon[sponsorship.py]
    UI --> Est[estimation.py]
    Reg --> Notif[notifier.py]
    App --> Notif
    Reg --> DB[(SQLite WAL)]
    App --> DB
    Spon --> DB
    Auth --> DB
```

## Project Structure

```text
.
├── app.py                          # Streamlit entrypoint & session routing
├── requirements.txt                # Minimal dependencies (streamlit, pandas)
├── .streamlit/
│   └── config.toml                 # Light editorial theme configuration
├── src/
│   └── campusfest/
│       ├── db.py                   # Schema, WAL setup, transactions, demo seeding
│       ├── auth.py                 # PBKDF2 auth & role enforcement
│       ├── registration.py         # Atomic booking, FIFO waitlist, Naive/SafeEvent
│       ├── approval.py             # Faculty proposals & Dean sign-off
│       ├── notifier.py             # Swappable Notifier interface
│       ├── sponsorship.py          # DPDP-compliant sponsor metrics & audit logs
│       ├── estimation.py           # COCOMO II & Brooks's law calculators
│       └── ui/                     # View modules & shared CSS
└── tests/
    └── test_campusfest.py          # Normal, boundary, concurrency, failure, RBAC, privacy tests
```

## Local Setup

1. Create a virtual environment and install dependencies:

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

2. Start the Streamlit app:

```bash
python -m streamlit run app.py
```

The first launch initializes and seeds `data/campusfest.db` automatically (including a 9/10-filled hackathon event so last-seat waitlisting can be tested immediately).

## Demo Accounts

Use the **Quick Role Switcher** in the sidebar, or sign in with password `campusfest`:

| Role | Username | Notes |
| --- | --- | --- |
| Student | `aarav` / `meera` | Register, join waitlists, cancel seats |
| Faculty Coordinator | `prof_sharma` | Propose events, view own rosters |
| Dean | `dean_rao` | Approve/reject proposals, inspect audit log |
| Sponsor | `techcorp` | View anonymized reach & department counts |

## Running Tests

```bash
python -m unittest discover -s tests -v
```

You can also run the concurrency race simulator (comparing unguarded check-then-act vs. atomic locking), simulated DB outage mode, test runner, and COCOMO II estimator inside the **Reliability & Scale Lab** view in the app.
