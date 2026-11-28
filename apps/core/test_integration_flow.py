"""
End-to-end integration test: one full gym day through the real API, across apps
(accounts, tenants, memberships, trainers, classes, bookings, attendance,
payments, analytics, dashboard, notifications). Only HTTP calls, like the web app.
"""

from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

PLAIN_STATIC = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(STORAGES=PLAIN_STATIC)
class GymDayFlowTests(APITestCase):
    def setUp(self):
        cache.clear()

    def browser(self):
        c = APIClient(enforce_csrf_checks=True)
        c.get("/login/")
        c.csrf = c.cookies["csrftoken"].value
        return c

    def send(self, c, method, url, body=None, expect=200):
        r = getattr(c, method)(url, body, format="json", HTTP_X_TENANT_ID=self.gym_id, HTTP_X_CSRFTOKEN=c.csrf)
        self.assertEqual(r.status_code, expect, f"{method.upper()} {url}: {getattr(r, 'data', r.content)}")
        return r.data

    def login(self, email, password):
        c = self.browser()
        r = c.post("/api/v1/accounts/web/login/", {"email": email, "password": password}, format="json", HTTP_X_CSRFTOKEN=c.csrf)
        self.assertEqual(r.status_code, 200, r.data)
        return c

    def test_full_gym_day(self):
        today = timezone.localdate()
        tomorrow = (today + timedelta(days=1)).isoformat()

        # 1. Owner signs up a new gym (cookie login, CSRF).
        owner = self.browser()
        r = owner.post("/api/v1/accounts/web/signup/", {"first_name": "Umer", "email": "owner@flow.pk",
                       "password": "Owner-Flow-2026!", "gym_name": "Flow Gym", "gym_slug": "flow-gym"},
                       format="json", HTTP_X_CSRFTOKEN=owner.csrf)
        self.assertEqual(r.status_code, 201, r.data)
        self.gym_id = r.data["gym_id"]

        # 2. Plan, staff (front desk + trainer), member.
        plan = self.send(owner, "post", "/api/v1/memberships/plans/", {"name": "Monthly", "price": "5000",
                         "billing_interval": "monthly", "duration_days": 30}, 201)
        self.send(owner, "post", "/api/v1/tenants/staff/", {"first_name": "Ali", "email": "desk@flow.pk",
                  "password": "Desk-Flow-2026!", "role": "front_desk"}, 201)
        coach = self.send(owner, "post", "/api/v1/tenants/staff/", {"first_name": "Hamza", "last_name": "Khan",
                          "email": "coach@flow.pk", "password": "Coach-Flow-2026!", "role": "trainer"}, 201)
        desk = self.login("desk@flow.pk", "Desk-Flow-2026!")
        member_row = self.send(desk, "post", "/api/v1/members/", {"email": "ayesha@flow.pk", "first_name": "Ayesha",
                               "last_name": "Malik", "password": "Member-Flow-2026!", "plan_id": plan["id"]}, 201)
        membership_id = member_row["membership_id"]

        # 3. Trainer schedules a class for tomorrow (instructor = themselves).
        trainer = self.login("coach@flow.pk", "Coach-Flow-2026!")
        ctype = self.send(trainer, "post", "/api/v1/classes/types/", {"name": "HIIT", "default_duration_minutes": 45,
                          "default_capacity": 2}, 201)
        session = self.send(trainer, "post", "/api/v1/classes/sessions/", {"class_type": ctype["id"],
                            "instructor": coach["user_id"], "date": tomorrow, "start_time": "18:00",
                            "end_time": "18:45", "capacity": 2, "location": "Main floor"}, 201)
        self.assertEqual(session["instructor_name"], "Hamza Khan")

        # 4. Member sees the timetable and books themselves.
        member = self.login("ayesha@flow.pk", "Member-Flow-2026!")
        upcoming = self.send(member, "get", "/api/v1/classes/upcoming/")
        self.assertEqual([u["id"] for u in upcoming], [session["id"]])
        me = self.send(member, "get", "/api/v1/accounts/web/session/")
        booking = self.send(member, "post", "/api/v1/bookings/", {"user": me["id"], "session": session["id"]}, 201)
        self.assertEqual(str(booking["membership"]), membership_id)  # covering membership recorded
        self.assertEqual(self.send(member, "get", "/api/v1/classes/upcoming/")[0]["spots_left"], 1)

        # Trainer sees who is coming.
        names = [b["member_name"] for b in self.send(trainer, "get", "/api/v1/bookings/")["results"]]
        self.assertEqual(names, ["Ayesha Malik"])

        # 5. Front desk checks her in and takes cash.
        desk_me = self.send(desk, "get", "/api/v1/accounts/web/session/")
        self.send(desk, "post", "/api/v1/attendance/", {"user": me["id"], "method": "manual",
                  "checked_in_by": desk_me["id"]}, 201)
        bill = self.send(desk, "post", "/api/v1/payments/record/", {"membership": membership_id, "amount": "5000",
                         "method_type": "cash", "reference_number": "R-1"}, 201)
        self.assertEqual(bill["status"], "paid")

        # 6. Owner's dashboard and reports reflect the day.
        dash = self.send(owner, "get", "/api/v1/dashboard/business/")
        self.assertEqual(dash["membership"]["active_members"], 1)
        self.assertEqual(Decimal(dash["revenue"]["total_revenue"]), Decimal("5000"))
        self.assertEqual(dash["attendance"]["total_check_ins"], 1)
        self.assertEqual(dash["attendance"]["attendance_rate_percent"], 100.0)
        report = self.send(owner, "post", "/api/v1/reports/", {"report_type": "revenue"}, 201)
        self.assertEqual(report["status"], "completed")

        # Member got a payment notification and sees only their own data.
        notes = self.send(member, "get", "/api/v1/notifications/")["results"]
        self.assertIn("payment_received", [n["event_type"] for n in notes])
        self.assertEqual(self.send(member, "get", "/api/v1/members/", expect=403).get("detail") is not None, True)

        # 7. Owner cancels the class: booking cancelled, member told.
        self.send(owner, "patch", f"/api/v1/classes/sessions/{session['id']}/", {"status": "cancelled"})
        mine = self.send(member, "get", "/api/v1/bookings/")["results"]
        self.assertEqual(mine[0]["status"], "cancelled")
        notes = self.send(member, "get", "/api/v1/notifications/")["results"]
        self.assertIn("class_cancelled", [n["event_type"] for n in notes])

        # 8. Logout ends the session.
        self.send(member, "post", "/api/v1/accounts/web/logout/", expect=204)
        r = member.get("/api/v1/accounts/web/session/")
        self.assertEqual(r.status_code, 401)
