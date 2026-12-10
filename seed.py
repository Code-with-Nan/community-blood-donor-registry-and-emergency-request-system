"""Seed the Rakt Setu database with a believable demo registry.

Usage:
    python seed.py

The script clears the eight application tables (never the schema) and rebuilds
a small but realistic slice of the registry:

    40 donors across six cities, 8 requesters, 1 registry-desk admin
    12 requests in different states, matches, notifications and history

It is safe to run repeatedly during development.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from werkzeug.security import generate_password_hash

from app import create_app
from app.db import get_db
from app.lookup import donor_coordinates, resolve_location

DONOR_PASSWORD = "Donor@12345"
REQUESTER_PASSWORD = "Requester@12345"
ADMIN_PASSWORD = "Admin@12345"

TABLES = (
    "notifications",
    "request_matches",
    "donation_history",
    "audit_log",
    "login_attempts",
    "blood_requests",
    "donors",
    "users",
)

# name, email, city, area, blood group, date of birth, weight, available,
# verified, last donation (days ago, None = never), recorded donations
DONORS = [
    ("Priya Rao", "priya.rao@example.com", "Bengaluru", "Jayanagar", "O+", "1994-03-18", 58, 1, 1, 200, 3),
    ("Karthik Shetty", "karthik.shetty@example.com", "Bengaluru", "Indiranagar", "A+", "1991-07-02", 72, 1, 1, None, 2),
    ("Ananya Iyer", "ananya.iyer@example.com", "Bengaluru", "Malleshwaram", "B+", "1996-11-09", 54, 1, 1, None, 0),
    ("Mohammed Faizan", "mohammed.faizan@example.com", "Bengaluru", "Frazer Town", "O-", "1989-02-14", 76, 1, 1, 140, 5),
    ("Divya Gowda", "divya.gowda@example.com", "Bengaluru", "Basavanagudi", "AB+", "1997-05-21", 61, 1, 1, None, 1),
    ("Rohan Menon", "rohan.menon@example.com", "Bengaluru", "Koramangala", "A-", "1993-09-30", 69, 1, 1, None, 1),
    ("Sneha Kulkarni", "sneha.kulkarni@example.com", "Bengaluru", "Rajajinagar", "B-", "1995-01-12", 55, 0, 1, 260, 2),
    ("Vikram Reddy", "vikram.reddy@example.com", "Bengaluru", "Whitefield", "O+", "1987-12-03", 81, 1, 1, 200, 2),
    ("Aishwarya Nair", "aishwarya.nair@example.com", "Bengaluru", "HSR Layout", "A+", "1998-08-17", 52, 1, 1, None, 0),
    ("Naveen Kumar", "naveen.kumar@example.com", "Bengaluru", "Hebbal", "AB-", "1992-04-25", 74, 1, 0, None, 0),
    ("Lakshmi Hegde", "lakshmi.hegde@example.com", "Mysuru", "Saraswathipuram", "O+", "1990-06-08", 63, 1, 1, None, 4),
    ("Sandeep Urs", "sandeep.urs@example.com", "Mysuru", "Vijayanagar", "B+", "1994-10-19", 78, 1, 1, None, 1),
    ("Meera Bhat", "meera.bhat@example.com", "Mysuru", "Kuvempunagar", "O+", "1999-02-27", 51, 1, 1, None, 0),
    ("Yashas Gowda", "yashas.gowda@example.com", "Mysuru", "Gokulam", "A-", "1996-09-05", 66, 1, 1, 115, 2),
    ("Pooja Shetty", "pooja.shetty@example.com", "Mysuru", "Jayalakshmipuram", "AB+", "1995-12-31", 57, 0, 1, None, 0),
    ("Ravi Shankar", "ravi.shankar@example.com", "Mysuru", "Nazarbad", "B-", "1988-03-11", 72, 1, 1, None, 3),
    ("Ayesha Khan", "ayesha.khan@example.com", "Hyderabad", "Banjara Hills", "A+", "1993-06-22", 60, 1, 1, None, 1),
    ("Rakesh Varma", "rakesh.varma@example.com", "Hyderabad", "Kukatpally", "O+", "1990-11-14", 83, 1, 1, 130, 4),
    ("Sana Fatima", "sana.fatima@example.com", "Hyderabad", "Tolichowki", "B-", "1997-01-08", 53, 1, 1, None, 0),
    ("Srikant Rao", "srikant.rao@example.com", "Hyderabad", "Begumpet", "AB+", "1986-07-19", 79, 1, 1, None, 2),
    ("Neha Reddy", "neha.reddy@example.com", "Hyderabad", "Madhapur", "O-", "1994-04-02", 56, 1, 1, 73, 2),
    ("Imran Ali", "imran.ali@example.com", "Hyderabad", "Charminar", "A-", "1992-12-16", 68, 1, 0, None, 0),
    ("Kavya Naidu", "kavya.naidu@example.com", "Hyderabad", "Secunderabad", "B+", "1998-05-09", 51, 1, 1, None, 0),
    ("Arun Prakash", "arun.prakash@example.com", "Chennai", "T. Nagar", "O+", "1989-08-23", 75, 1, 1, None, 3),
    ("Deepa Raman", "deepa.raman@example.com", "Chennai", "Adyar", "A+", "1995-03-30", 58, 1, 1, 150, 2),
    ("Vignesh Kumar", "vignesh.kumar@example.com", "Chennai", "Anna Nagar", "B+", "1993-10-07", 71, 1, 1, None, 1),
    ("Nandhini Suresh", "nandhini.suresh@example.com", "Chennai", "Mylapore", "AB-", "1996-06-13", 54, 1, 1, None, 0),
    ("Sathish Babu", "sathish.babu@example.com", "Chennai", "Velachery", "O-", "1991-02-04", 70, 1, 1, None, 1),
    ("Revathi Krishnan", "revathi.krishnan@example.com", "Chennai", "Porur", "A-", "1999-09-26", 52, 0, 1, None, 0),
    ("Farhan Shaikh", "farhan.shaikh@example.com", "Mumbai", "Bandra", "B+", "1990-05-15", 77, 1, 1, None, 2),
    ("Aditi Deshmukh", "aditi.deshmukh@example.com", "Mumbai", "Dadar", "O-", "1994-11-28", 59, 1, 1, 105, 3),
    ("Nikhil Patil", "nikhil.patil@example.com", "Mumbai", "Andheri", "A+", "1992-08-06", 73, 1, 1, None, 1),
    ("Shreya Joshi", "shreya.joshi@example.com", "Mumbai", "Powai", "AB+", "1997-04-18", 56, 1, 1, None, 0),
    ("Imran Qureshi", "imran.qureshi@example.com", "Mumbai", "Mahim", "B-", "1988-10-01", 80, 1, 1, 38, 4),
    ("Pooja Sawant", "pooja.sawant@example.com", "Mumbai", "Chembur", "O+", "1995-07-24", 62, 1, 1, None, 1),
    ("Ritu Sharma", "ritu.sharma@example.com", "Delhi", "Saket", "A+", "1993-01-19", 64, 1, 1, None, 2),
    ("Aman Gupta", "aman.gupta@example.com", "Delhi", "Karol Bagh", "B+", "1990-09-12", 82, 1, 0, None, 0),
    ("Simran Kaur", "simran.kaur@example.com", "Delhi", "Lajpat Nagar", "AB+", "1998-03-07", 55, 1, 1, None, 0),
    ("Mohit Bansal", "mohit.bansal@example.com", "Delhi", "Dwarka", "O-", "1991-06-29", 76, 1, 1, 160, 3),
    ("Tanvi Arora", "tanvi.arora@example.com", "Delhi", "Vasant Kunj", "A-", "1996-12-11", 57, 1, 1, 108, 2),
]

# name, email, city
REQUESTERS = [
    ("Arjun Mehta", "arjun.mehta@example.com", "Bengaluru"),
    ("Nisha Menon", "nisha.menon@example.com", "Bengaluru"),
    ("Rahul Verma", "rahul.verma@example.com", "Mysuru"),
    ("Fatima Sheikh", "fatima.sheikh@example.com", "Chennai"),
    ("Suresh Babu", "suresh.babu@example.com", "Mumbai"),
    ("Anjali Desai", "anjali.desai@example.com", "Hyderabad"),
    ("Karan Malhotra", "karan.malhotra@example.com", "Delhi"),
    ("Divya Pillai", "divya.pillai@example.com", "Chennai"),
]

# requester, patient, age, group, units, hospital, city, urgency, status,
# created hours ago, verified hours ago (None), fulfilled hours ago (None),
# needed in hours (negative = past), notes
REQUESTS = [
    ("arjun.mehta@example.com", "Meera Krishnan", 46, "O-", 2,
     "St. John's Medical College Hospital", "Bengaluru", "critical", "pending",
     2, None, None, 6,
     "Surgery moved up to tonight. The blood bank has one unit left; the family is at ward 4."),
    ("nisha.menon@example.com", "Ravi Shankar", 61, "B+", 1,
     "Manipal Hospital, Old Airport Road", "Bengaluru", "urgent", "pending",
     26, None, None, 30,
     "Post-operative anaemia. The treating doctor has asked for one unit before discharge."),
    ("arjun.mehta@example.com", "Lata Prasad", 38, "A+", 3,
     "Victoria Hospital", "Bengaluru", "urgent", "matching",
     72, 71, None, 20,
     "Scheduled caesarean on Thursday. The hospital has asked the family to arrange two units in advance."),
    ("rahul.verma@example.com", "Girish Kumar", 54, "O+", 2,
     "JSS Hospital", "Mysuru", "urgent", "matching",
     48, 47, None, 48,
     "Dialysis patient with a falling haemoglobin count. Ward 7, second floor."),
    ("fatima.sheikh@example.com", "Kavitha Rajan", 29, "AB-", 1,
     "Apollo Hospital, Greams Road", "Chennai", "critical", "matching",
     8, 7, None, 24,
     "Rare group. The hospital has none in stock. Please call before travelling."),
    ("suresh.babu@example.com", "Salim Ansari", 44, "B-", 1,
     "KEM Hospital, Parel", "Mumbai", "urgent", "fulfilled",
     960, 950, 912, -888,
     "Orthopaedic surgery. One unit was arranged through the registry."),
    ("anjali.desai@example.com", "Lakshmi Bai", 67, "O-", 1,
     "Osmania General Hospital", "Hyderabad", "critical", "fulfilled",
     1800, 1795, 1752, -1740,
     "Emergency transfusion after a fall. The family has asked us to record the donor's help."),
    ("karan.malhotra@example.com", "Rohan Kapoor", 22, "A-", 1,
     "AIIMS, Ansari Nagar", "Delhi", "urgent", "fulfilled",
     2640, 2634, 2592, -2580,
     "Road accident, stable now. One unit received at the trauma centre."),
    ("divya.pillai@example.com", "Sundar Prakash", 35, "AB+", 2,
     "Apollo Hospital, Greams Road", "Chennai", "planned", "cancelled",
     480, None, None, 120,
     "The hospital found units internally. Request closed before donors travelled."),
    ("nisha.menon@example.com", "Unnamed patient", None, "A+", 1,
     "Fortis Hospital, Bannerghatta Road", "Bengaluru", "critical", "rejected",
     216, None, None, -24,
     "The desk could not confirm this request with the hospital."),
    ("arjun.mehta@example.com", "Bhavya S", 31, "O+", 2,
     "Fortis Hospital, Bannerghatta Road", "Bengaluru", "planned", "fulfilled",
     4896, 4884, 4800, -4788,
     "Planned surgery, completed. Two donors came forward."),
    ("suresh.babu@example.com", "Nitin Joshi", 58, "AB+", 1,
     "Lilavati Hospital, Bandra", "Mumbai", "planned", "pending",
     120, None, None, 240,
     "Chemotherapy support. The hospital has scheduled the transfusion for next week."),
]

# request index, donor email, status, score, distance, notified hours ago,
# responded hours ago
MATCHES = [
    (2, "karthik.shetty@example.com", "accepted", 96.5, 3.2, 71, 44),
    (2, "priya.rao@example.com", "notified", 88.7, 4.1, 71, None),
    (2, "aishwarya.nair@example.com", "notified", 93.2, 5.6, 71, None),
    (2, "rohan.menon@example.com", "declined", 84.0, 6.2, 71, 68),
    (3, "lakshmi.hegde@example.com", "notified", 94.1, 2.8, 47, None),
    (3, "meera.bhat@example.com", "notified", 91.3, 4.5, 47, None),
    (4, "nandhini.suresh@example.com", "notified", 95.2, 6.0, 7, None),
    (4, "sathish.babu@example.com", "declined", 82.1, 4.0, 7, 6),
    (5, "imran.qureshi@example.com", "donated", 93.0, 5.0, 950, 912),
    (6, "neha.reddy@example.com", "donated", 91.4, 3.5, 1795, 1752),
    (7, "tanvi.arora@example.com", "donated", 92.7, 4.2, 2634, 2592),
    (10, "priya.rao@example.com", "donated", 96.0, 4.0, 4884, 4800),
    (10, "vikram.reddy@example.com", "donated", 90.5, 8.0, 4884, 4800),
]

# Older donations that explain a donor's recorded total.
EXTRA_HISTORY = [
    ("priya.rao@example.com", 420, "St. John's Medical College Hospital", "Bengaluru"),
    ("priya.rao@example.com", 690, "Victoria Hospital", "Bengaluru"),
    ("imran.qureshi@example.com", 210, "KEM Hospital, Parel", "Mumbai"),
    ("imran.qureshi@example.com", 460, "Sion Hospital", "Mumbai"),
    ("imran.qureshi@example.com", 780, "Hinduja Hospital, Mahim", "Mumbai"),
    ("neha.reddy@example.com", 330, "NIMS, Punjagutta", "Hyderabad"),
    ("tanvi.arora@example.com", 390, "Safdarjung Hospital", "Delhi"),
    ("vikram.reddy@example.com", 560, "Bowring & Lady Curzon Hospital", "Bengaluru"),
    ("karthik.shetty@example.com", 310, "Manipal Hospital, Old Airport Road", "Bengaluru"),
    ("lakshmi.hegde@example.com", 280, "JSS Hospital", "Mysuru"),
    ("aditi.deshmukh@example.com", 340, "KEM Hospital, Parel", "Mumbai"),
    ("mohit.bansal@example.com", 520, "Lok Nayak Hospital", "Delhi"),
]


def _phone(index: int) -> str:
    return "98" + str(45000000 + index)


def main() -> None:
    app = create_app("development")
    with app.app_context():
        db = get_db()
        today = date.today()
        now = datetime.now()

        with db.cursor() as cur:
            cur.execute("SET FOREIGN_KEY_CHECKS = 0")
            for table in TABLES:
                cur.execute(f"TRUNCATE TABLE {table}")
            cur.execute("SET FOREIGN_KEY_CHECKS = 1")

        admin_id = _insert_user(
            "Ananya Krishnan",
            "admin@raktsetu.in",
            ADMIN_PASSWORD,
            "9845000000",
            "admin",
            now - timedelta(days=420),
        )

        donor_ids: dict[str, int] = {}
        donor_users: dict[str, int] = {}
        for index, donor in enumerate(DONORS):
            (
                name,
                email,
                city,
                area,
                group,
                dob,
                weight,
                available,
                verified,
                last_days,
                total,
            ) = donor
            user_id = _insert_user(
                name,
                email,
                DONOR_PASSWORD,
                _phone(index + 1),
                "donor",
                now - timedelta(days=120 + (index * 7) % 280),
            )
            lat, lng = donor_coordinates(city, area)
            last_donation = today - timedelta(days=last_days) if last_days else None
            donor_ids[email] = _insert(
                """
                INSERT INTO donors
                  (user_id, blood_group, date_of_birth, weight_kg, city, area,
                   latitude, longitude, phone, availability, last_donation_date,
                   total_donations, verified, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    user_id,
                    group,
                    dob,
                    weight,
                    city,
                    area,
                    lat,
                    lng,
                    _phone(index + 1),
                    available,
                    last_donation,
                    total,
                    verified,
                    now - timedelta(days=120 + (index * 7) % 280),
                ),
            )
            donor_users[email] = user_id

        requester_ids: dict[str, int] = {}
        for index, (name, email, city) in enumerate(REQUESTERS):
            requester_ids[email] = _insert_user(
                name,
                email,
                REQUESTER_PASSWORD,
                _phone(index + 60),
                "requester",
                now - timedelta(days=90 + index * 22),
            )

        request_ids: list[int] = []
        request_rows: list[dict] = []
        for row in REQUESTS:
            (
                requester_email,
                patient,
                age,
                group,
                units,
                hospital,
                city,
                urgency,
                status,
                created_hours,
                verified_hours,
                fulfilled_hours,
                needed_hours,
                notes,
            ) = row
            location = resolve_location(city, hospital)
            created_at = now - timedelta(hours=created_hours)
            verified_at = now - timedelta(hours=verified_hours) if verified_hours else None
            fulfilled_at = now - timedelta(hours=fulfilled_hours) if fulfilled_hours else None
            needed_by = now + timedelta(hours=needed_hours)
            requester_index = next(
                i for i, r in enumerate(REQUESTERS) if r[1] == requester_email
            )
            contact_phone = _phone(requester_index + 60)
            request_id = _insert(
                """
                INSERT INTO blood_requests
                  (requester_id, patient_name, patient_age, blood_group, units,
                   hospital_name, city, latitude, longitude, location_source, urgency,
                   status, contact_phone, notes, needed_by, verified_at, fulfilled_at,
                   verified_by, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s)
                """,
                (
                    requester_ids[requester_email],
                    patient,
                    age,
                    group,
                    units,
                    hospital,
                    city,
                    location.latitude,
                    location.longitude,
                    location.source,
                    urgency,
                    status,
                    contact_phone,
                    notes,
                    needed_by,
                    verified_at,
                    fulfilled_at,
                    admin_id if verified_at else None,
                    created_at,
                    fulfilled_at or verified_at or created_at,
                ),
            )
            request_ids.append(request_id)
            request_rows.append(
                {
                    "id": request_id,
                    "requester_id": requester_ids[requester_email],
                    "patient": patient,
                    "group": group,
                    "units": units,
                    "hospital": hospital,
                    "city": city,
                    "urgency": urgency,
                    "status": status,
                    "created_at": created_at,
                    "contact_phone": contact_phone,
                }
            )

        for request_index, donor_email, match_status, score, distance, notified_hours, responded_hours in MATCHES:
            request = request_rows[request_index]
            notified_at = now - timedelta(hours=notified_hours)
            responded_at = now - timedelta(hours=responded_hours) if responded_hours else None
            _insert(
                """
                INSERT INTO request_matches
                  (request_id, donor_id, status, score, distance_km, notified_at, responded_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    request["id"],
                    donor_ids[donor_email],
                    match_status,
                    score,
                    distance,
                    notified_at,
                    responded_at,
                ),
            )
            _notify_match(donor_users[donor_email], request, donor_email, match_status, notified_at)

        # Notifications for requesters on the request's current state.
        for request in request_rows:
            if request["status"] == "pending":
                _notification(
                    request["requester_id"],
                    request["id"],
                    "inapp",
                    f"Request #{request['id']} is with the registry desk",
                    f"We have received your request for {request['patient']} at "
                    f"{request['hospital']}, {request['city']}. A coordinator checks it with "
                    f"the hospital before donors are contacted.",
                    now - timedelta(hours=1),
                )
            elif request["status"] in ("matching", "fulfilled"):
                _notification(
                    request["requester_id"],
                    request["id"],
                    "inapp",
                    f"Request #{request['id']} checked and opened",
                    f"Your request for {request['patient']} has been checked by the registry desk. "
                    f"Compatible donors have been contacted. You will be notified as soon as "
                    f"someone accepts.",
                    request["created_at"] + timedelta(hours=1),
                )
            if request["status"] == "fulfilled":
                _notification(
                    request["requester_id"],
                    request["id"],
                    "inapp",
                    f"Request for {request['patient']} marked fulfilled",
                    "Thank you for using Rakt Setu. The request is closed as fulfilled and the "
                    "donor's record has been updated.",
                    request["created_at"] + timedelta(days=2),
                )

        # A couple of acceptance notes for the requester and donor.
        priya_id = donor_ids["priya.rao@example.com"]
        _notification(
            donor_users["priya.rao@example.com"],
            request_rows[2]["id"],
            "inapp",
            "A+ needed near Bengaluru",
            "A verified request needs 3 units of A+ at Victoria Hospital, Bengaluru — about "
            "4.1 km away. It is marked urgent. If you can donate, open your dashboard and accept.",
            now - timedelta(hours=71),
        )
        _notification(
            donor_users["priya.rao@example.com"],
            request_rows[10]["id"],
            "inapp",
            "Your donation has been recorded",
            "Thank you. The unit you gave for Bhavya S at Fortis Hospital, Banneraghatta Road is "
            "now on your record. You are in the 90-day cooldown.",
            now - timedelta(hours=4800),
            status="read",
        )
        _notification(
            requester_ids["arjun.mehta@example.com"],
            request_rows[2]["id"],
            "inapp",
            "Karthik Shetty accepted your request for Lata Prasad",
            "Karthik Shetty (A+) has accepted your request. His phone number is on the request page. "
            "Please call to agree a time with the hospital blood bank.",
            now - timedelta(hours=44),
        )
        _notification(
            requester_ids["arjun.mehta@example.com"],
            request_rows[10]["id"],
            "email",
            "Two donors accepted your request",
            "Priya Rao and Vikram Reddy accepted your request for Bhavya S at Fortis Hospital. "
            "Contact details were shared on the request page.",
            now - timedelta(hours=4870),
            status="read",
        )

        # Accepted and fulfilled rows also leave an in-app note.
        for request_index, donor_email, match_status, *_ in MATCHES:
            if match_status == "accepted":
                request = request_rows[request_index]
                _notification(
                    donor_users[donor_email],
                    request["id"],
                    "inapp",
                    "You accepted a request",
                    f"Your number has been shared with the family of {request['patient']} for "
                    f"{request['hospital']}. Call before travelling.",
                    now - timedelta(hours=44),
                )

        # Admin queue notes.
        for request_index in (0, 1, 11):
            request = request_rows[request_index]
            _notification(
                admin_id,
                request["id"],
                "inapp",
                f"New {request['urgency']} request: {request['group']} at {request['hospital']}",
                f"{request['patient']} needs {request['units']} unit(s) of {request['group']}. "
                f"Request #{request['id']} is waiting in the verification queue.",
                request["created_at"] + timedelta(minutes=2),
            )

        # Donation history: fulfilled matches plus older records.
        fulfilled_rows = {
            request["id"]: request
            for request in request_rows
            if request["status"] == "fulfilled"
        }
        donated_at = {}
        for request_index, donor_email, match_status, _score, _distance, _n, responded_hours in MATCHES:
            if match_status != "donated":
                continue
            request = request_rows[request_index]
            donated_on = (now - timedelta(hours=responded_hours or 0)).date()
            donated_at[donor_email] = donated_on
            _insert(
                """
                INSERT INTO donation_history
                  (donor_id, request_id, donated_on, hospital_name, city, units, notes)
                VALUES (%s, %s, %s, %s, %s, 1, %s)
                """,
                (
                    donor_ids[donor_email],
                    request["id"],
                    donated_on,
                    request["hospital"],
                    request["city"],
                    f"Recorded from request #{request['id']}",
                ),
            )

        for donor_email, days_ago, hospital, city in EXTRA_HISTORY:
            _insert(
                """
                INSERT INTO donation_history
                  (donor_id, donated_on, hospital_name, city, units, notes)
                VALUES (%s, %s, %s, %s, 1, %s)
                """,
                (
                    donor_ids[donor_email],
                    today - timedelta(days=days_ago),
                    hospital,
                    city,
                    "Recorded at a community donation drive",
                ),
            )

        # The audit log is part of the demo: the desk's work should be visible.
        audit_rows = [
            (admin_id, "request.verified", "blood_request", request_ids[2], "Verified with Victoria Hospital blood bank", now - timedelta(hours=71)),
            (admin_id, "request.verified", "blood_request", request_ids[3], "Verified with JSS Hospital", now - timedelta(hours=47)),
            (admin_id, "request.verified", "blood_request", request_ids[4], "Verified with Apollo Greams Road", now - timedelta(hours=7)),
            (admin_id, "donor.verified", "donor", donor_ids["priya.rao@example.com"], "Donor record checked against phone and city", now - timedelta(days=90)),
            (admin_id, "request.fulfilled", "blood_request", request_ids[5], "Donation recorded after hospital confirmation", now - timedelta(hours=912)),
            (admin_id, "request.fulfilled", "blood_request", request_ids[6], "Donation recorded after hospital confirmation", now - timedelta(hours=1752)),
            (admin_id, "request.rejected", "blood_request", request_ids[9], "Could not confirm with hospital", now - timedelta(hours=200)),
            (admin_id, "reports.exported", None, None, "CSV export of all requests", now - timedelta(days=3)),
        ]
        for actor, action, entity, entity_id, details, when in audit_rows:
            _insert(
                """
                INSERT INTO audit_log
                  (actor_id, action, entity_type, entity_id, details, ip_address, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (actor, action, entity, entity_id, details, "127.0.0.1", when),
            )

        print("Rakt Setu demo data is ready.")
        print(f"  donors:      {len(DONORS)}")
        print(f"  requesters:  {len(REQUESTERS)}")
        print(f"  requests:    {len(REQUESTS)}")
        print()
        print("Demo sign-ins")
        print("  Registry desk  admin@raktsetu.in          / Admin@12345")
        print("  Donor          priya.rao@example.com      / Donor@12345")
        print("  Requester      arjun.mehta@example.com    / Requester@12345")
        print()
        print("Note: email and SMS are simulated in the terminal, and stored in MySQL.")


def _insert_user(name, email, password, phone, role, created_at) -> int:
    return _insert(
        """
        INSERT INTO users
          (name, email, password_hash, phone, role, is_active, created_at)
        VALUES (%s, %s, %s, %s, %s, 1, %s)
        """,
        (name, email, generate_password_hash(password), phone, role, created_at),
    )


def _insert(sql: str, params) -> int:
    db = get_db()
    with db.cursor() as cur:
        cur.execute(sql, params)
        return cur.lastrowid


def _notification(user_id, request_id, channel, subject, body, created_at, status="sent"):
    _insert(
        """
        INSERT INTO notifications
          (user_id, request_id, channel, subject, body, status, sent_at, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (user_id, request_id, channel, subject[:180], body, status, created_at, created_at),
    )


def _notify_match(user_id, request, donor_email, match_status, notified_at):
    first_name = donor_email.split(".")[0].title()
    _notification(
        user_id,
        request["id"],
        "inapp",
        f"{request['group']} needed near {request['city']}",
        f"Hello {first_name},\n\nA verified request needs {request['units']} unit(s) of "
        f"{request['group']} at {request['hospital']}, {request['city']}. "
        f"Open your dashboard to accept or decline.",
        notified_at,
    )
    _notification(
        user_id,
        request["id"],
        "email",
        f"{request['group']} needed near {request['city']}",
        f"Rakt Setu match alert for request #{request['id']}. Open your dashboard to respond.",
        notified_at,
    )
    _notification(
        user_id,
        request["id"],
        "sms",
        f"{request['group']} needed near {request['city']}",
        f"Rakt Setu: {request['group']} needed at {request['hospital']}. Open your dashboard to respond.",
        notified_at,
    )


if __name__ == "__main__":
    main()
