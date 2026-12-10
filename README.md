# Rakt Setu

**A community blood donor registry and emergency request system for Indian cities.**
Built by **Team COSMOS**.

Rakt Setu connects families who need blood with nearby, verified, available donors
without publishing phone numbers or turning a medical emergency into a public
free-for-all. A registry coordinator checks every request before any donor is
contacted; a donor's number is shared only after they accept.

---

## Why this exists

Most blood requests still travel through WhatsApp forwards. The message usually
omits the one detail that decides whether a donor can help — whether they are
eligible today — and it exposes phone numbers to hundreds of strangers.

Rakt Setu keeps a small, checked registry and makes the matching rules explicit:

- only **verified donors who are available and past the 90-day cooldown** are asked;
- only donors in the **same city** as the hospital are contacted;
- **one coordinator decision** separates a new request from a wave of messages;
- contact details are exchanged **only after acceptance**;
- the requester and donor both see a shared timeline, updated live.

---

## Features

### For donors
- Register with blood group, date of birth, weight, city and locality.
- Availability switch that takes effect immediately.
- Eligibility countdown based on the 90-day whole-blood cooldown.
- Incoming request cards with distance, urgency and hospital.
- Accept or decline in one tap; declining is explicitly consequence-free.
- Contact details reveal in both directions only after acceptance.
- Donation history, response rate and notification centre.

### For requesters
- Post a critical, urgent or planned request with hospital, units and deadline.
- Hospital lookup with a city-centre fallback when the hospital is unknown.
- Live request timeline: submitted → checked → donors notified → accepted → fulfilled.
- Accepted donor contact cards, with a reminder to call the blood bank first.
- Cancel a request; accepted donors are told not to travel.
- Mark a request fulfilled once the unit is received.

### For the registry desk (admin)
- Verification queue ordered by urgency and age.
- Verify a request to trigger matching; re-match later as donors become free.
- Donor verification, pause/restore accounts.
- Request rejection, closure and fulfilment with donation recording.
- Dashboard with open demand, registry supply, fulfilment rate and city pressure.
- Filterable reports by city, group, status, urgency and date.
- CSV export and a full audit log of desk actions.

### Public
- Home page with live open requests and verified-donor counts.
- Searchable donor directory with **masked names** and no contact details.
- Plain-language compatibility table and how-it-works page.
- Contact form routed to the desk.

---

## Screenshots

> The four cards below are SVG placeholders committed with the project. Run the
> app and replace them with real captures when the demo data is loaded.

| Home | Donor dashboard |
| --- | --- |
| ![Rakt Setu home page](docs/screenshots/home.svg) | ![Donor dashboard](docs/screenshots/donor-dashboard.svg) |

| Request timeline | Registry desk |
| --- | --- |
| ![Request detail and timeline](docs/screenshots/request-detail.svg) | ![Admin dashboard](docs/screenshots/admin-dashboard.svg) |

---

## Stack

| Layer | Choice |
| --- | --- |
| Server | Python 3.11+ / Flask 3 |
| Database | MySQL 8.0+ with InnoDB |
| Data access | PyMySQL, parameterised SQL only |
| Templates | Jinja2 server-rendered HTML |
| Styling | Hand-written CSS (custom properties, no framework) |
| Behaviour | Vanilla JavaScript, no build step |
| Icons and art | Inline / hand-tuned SVG |
| Tests | pytest |
| Email and SMS | Simulated console provider, stored in MySQL |

No React, Vue, Tailwind, Bootstrap or other UI framework is used.

---

## Architecture

```
run.py                      Development entry point
seed.py                     Repeatable demo data builder
schema.sql                  Database and table definitions
app/
  __init__.py               Application factory, filters, error pages
  config.py                 Environment-backed configuration
  db.py                     Per-request connection, query helpers, transactions
  security.py               Sessions, CSRF, RBAC, audit log, login throttling
  lookup.py                 Cities, hospitals, coordinates
  validators.py             Input cleaning and validation
  blueprints/
    main.py                 Public pages, donor search, contact, health check
    auth.py                 Register, login, logout
    donors.py               Dashboard, profile, availability, responses
    requests.py             Create, track, cancel, fulfil, status JSON
    admin.py                Verification queue, donors, users, reports, CSV
  services/
    matching.py             Compatibility, eligibility and weighted ranking
    notifications.py        In-app rows plus swappable email/SMS provider
    request_flow.py         Timeline, contact reveal, fulfil and close
    reports.py              Dashboard stats, filtered reports and CSV rows
  templates/                Jinja templates and reusable macros
  static/
    css/main.css            Design system and responsive layout
    js/app.js               Navigation, validation, live polling, dialogs
    img/                    Hand-tuned SVG artwork
tests/
  test_matching.py          Pure unit tests for matching rules
```

### Request lifecycle

```
pending ──verify──▶ verified ──matches created──▶ matching ──fulfil──▶ fulfilled
   │                    │                            │
   └──reject──▶ rejected└──────────cancel────────────┴──▶ cancelled
```

### Matching score (0–100)

| Signal | Weight | Rule |
| --- | ---: | --- |
| Blood-group fit | 40 | Exact group 40; compatible group 32 |
| Eligibility | 20 | Full points past the 90-day cooldown |
| Availability | 10 | Donor has not paused their profile |
| Track record | 15 | Recorded donations up to 8, plus response ratio |
| Proximity | 15 | Linear decay to zero at 60 km |
| Recent asks | −6 max | −1.5 per ask in the last 30 days, capped at four |

Hard filters run before scoring: same city, verified, active account, available,
eligible, compatible blood group, not the requester, and not already asked about
this request. The top `MATCH_LIMIT` donors (default 5) are stored and notified.

---

## Getting started

### 1. Requirements

- Python 3.11 or newer
- MySQL 8.0 or newer
- `pip` and a virtual environment

### 2. Create the database

```bash
mysql -u root -p < schema.sql
```

On PowerShell, where `<` is not a redirection operator:

```powershell
Get-Content schema.sql -Raw | mysql -u root -p
```

`schema.sql` creates the `rakt_setu` database, eight tables, foreign keys and
indexes. It is safe to run twice.

### 3. Configure the environment

```bash
cp .env.example .env
```

Edit `.env`:

```dotenv
SECRET_KEY=replace-with-a-long-random-string
FLASK_ENV=development
DB_HOST=127.0.0.1
DB_PORT=3306
DB_USER=root
DB_PASSWORD=your-mysql-password
DB_NAME=rakt_setu
COOKIE_SECURE=0
NOTIFY_PROVIDER=console
MATCH_LIMIT=5
```

### 4. Install and seed

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python seed.py
```

`seed.py` truncates the application tables (never the schema) and creates
40 donors across Bengaluru, Mysuru, Hyderabad, Chennai, Mumbai and Delhi,
8 requesters, 1 registry-desk admin and 12 requests in different states.

### 5. Run

```bash
python run.py
```

Open **http://127.0.0.1:5000**.

### 6. Test

```bash
python -m pytest
```

The suite covers the full compatibility matrix, 90-day eligibility boundaries,
haversine distance, score weights, penalties, filters and ranking order.

---

## Demo sign-ins

| Role | Email | Password |
| --- | --- | --- |
| Registry desk (admin) | `admin@raktsetu.in` | `Admin@12345` |
| Donor | `priya.rao@example.com` | `Donor@12345` |
| Requester | `arjun.mehta@example.com` | `Requester@12345` |

Every seeded donor uses `Donor@12345`; every seeded requester uses
`Requester@12345`.

### A five-minute demo path

1. Sign in as **Arjun Mehta** and post an `O-` request for Bengaluru.
2. Sign in as the **registry desk**, open the queue and verify it.
3. Review the ranked matches on the request page.
4. Sign in as a matched donor, accept, and open the request page.
5. Return as the requester: the donor's phone is now visible.
6. As the desk, mark the request fulfilled and open **Reports → Export CSV**.

Email and SMS are simulated in the terminal and stored in the `notifications`
table. The in-app notification rows are always real.

---

## Security and privacy

- Passwords hashed with PBKDF2-SHA256 (600,000 iterations).
- CSRF token on every state-changing form and API call.
- Session cookies are `HttpOnly`, `SameSite=Lax`, and `Secure` when
  `COOKIE_SECURE=1`.
- Role gates for donor, requester and admin routes.
- Login throttling: five failures per email/IP in 15 minutes, stored in MySQL.
- All SQL is parameterised; dynamic filters are built from allow-listed values.
- Output escaped by Jinja autoescaping; no `|safe` on user input.
- Security headers: CSP, `X-Frame-Options`, `nosniff`, referrer policy,
  permissions policy and `Cache-Control: no-store` for signed-in pages.
- Public donor search masks names and never exposes phone numbers or emails.
- Donor/requester phone numbers are revealed only after an accepted match.
- Audit log records verification, fulfilment, closure, account and export actions.

For production, set a strong `SECRET_KEY`, `COOKIE_SECURE=1`, serve over HTTPS,
run behind a WSGI server (for example Gunicorn or Waitress), and move the
notification provider to a real email/SMS integration.

---

## Design notes

The interface uses a navy (`#0B1F3A`), warm off-white and blood red
(`#C1121F`) palette, with Fraunces for headlines and Inter for text. The layout
is intentionally editorial and asymmetric: a live request ledger, a plain
compatibility table, and restrained motion in the 200–300 ms range. There are
no gradients, glass panels, decorative blobs, emoji icons or stock photography.
All artwork is hand-tuned SVG.

Accessibility: semantic landmarks, visible focus styles, labelled controls,
AA contrast targets, reduced-motion support and print styles for request
details.

---

## Known limits

- Email and SMS are simulated unless a real provider is added to
  `app/services/notifications.py`.
- Donor locations are stable locality-based offsets from the city centre, not
  live GPS.
- Matching is city-scoped by design; cross-city travel is not modelled.
- There is no public password-reset email flow in this academic build.
- The app is a single Flask process; production deployment should add a WSGI
  server and a shared session/rate-limit store.

---

## Team COSMOS

Rakt Setu was built as a full-stack academic project with a deliberately small
stack: Flask, MySQL, Jinja, hand-written CSS and vanilla JavaScript.

**Built by Team COSMOS.**
