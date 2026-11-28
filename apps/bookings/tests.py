"""
Tests for the Bookings API.
"""

from datetime import date, time, timedelta

from rest_framework.reverse import reverse
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.bookings.models import Booking
from apps.classes.models import ClassSession, ClassType
from apps.memberships.models import Membership, MembershipPlan
from apps.tenants.models import Gym


class BookingFixtures(APITestCase):
    """Shared gym, users, sessions and memberships for the booking tests."""

    def setUp(self):
        self.client = APIClient()

        self.gym = Gym.objects.create(name="Ironclad Fitness", slug="ironclad", email="hello@ironclad.example")
        self.other_gym = Gym.objects.create(name="Rival Gym", slug="rival", email="hello@rival.example")

        self.owner = User.objects.create_user(username="owner", email="owner@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.owner, role="owner")

        self.front_desk = User.objects.create_user(username="frontdesk", email="fd@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.front_desk, role="front_desk")

        self.member = User.objects.create_user(username="member", email="member@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.member, role="member")

        self.other_member = User.objects.create_user(
            username="othermember", email="othermember@ironclad.example", password="x"
        )
        GymMembership.objects.create(gym=self.gym, user=self.other_member, role="member")

        self.other_gym_owner = User.objects.create_user(
            username="rivalowner", email="owner@rival.example", password="x"
        )
        GymMembership.objects.create(gym=self.other_gym, user=self.other_gym_owner, role="owner")

        self.class_type = ClassType.objects.create(
            gym=self.gym, name="Yoga", default_duration_minutes=60, default_capacity=20
        )
        self.session = ClassSession.objects.create(
            gym=self.gym,
            class_type=self.class_type,
            instructor=self.owner,
            date=date.today() + timedelta(days=1),
            start_time=time(18, 0),
            end_time=time(19, 0),
            capacity=2,
        )
        self.small_session = ClassSession.objects.create(
            gym=self.gym,
            class_type=self.class_type,
            instructor=self.owner,
            date=date.today() + timedelta(days=1),
            start_time=time(20, 0),
            end_time=time(21, 0),
            capacity=1,
        )
        self.past_session = ClassSession.objects.create(
            gym=self.gym,
            class_type=self.class_type,
            instructor=self.owner,
            date=date.today() - timedelta(days=1),
            start_time=time(9, 0),
            end_time=time(10, 0),
            capacity=10,
        )
        self.cancelled_session = ClassSession.objects.create(
            gym=self.gym,
            class_type=self.class_type,
            instructor=self.owner,
            date=date.today() + timedelta(days=2),
            start_time=time(9, 0),
            end_time=time(10, 0),
            capacity=10,
            status=ClassSession.Status.CANCELLED,
        )

        self.other_ct = ClassType.objects.create(
            gym=self.other_gym, name="Boxing", default_duration_minutes=45, default_capacity=10
        )
        self.other_session = ClassSession.objects.create(
            gym=self.other_gym,
            class_type=self.other_ct,
            instructor=self.other_gym_owner,
            date=date.today() + timedelta(days=1),
            start_time=time(9, 0),
            end_time=time(10, 0),
            capacity=10,
        )

        self.plan = MembershipPlan.objects.create(
            gym=self.gym, name="Monthly", price="50.00", billing_interval="monthly", duration_days=30
        )
        self.membership = Membership.objects.create(
            gym=self.gym,
            user=self.member,
            plan=self.plan,
            status="active",
            start_date=date.today(),
            end_date=date.today() + timedelta(days=30),
        )
        # Members need an active membership to be booked (rule added 2026-11-28).
        self.other_membership = Membership.objects.create(
            gym=self.gym,
            user=self.other_member,
            plan=self.plan,
            status="active",
            start_date=date.today(),
            end_date=date.today() + timedelta(days=30),
        )

    def _auth(self, user, host="ironclad.fitnexus.com"):
        self.client.force_authenticate(user=user)
        self.client.credentials(HTTP_HOST=host)


class BookingsAPITestCase(BookingFixtures):

    # --- auth / tenant gating ------------------------------------------------

    def test_unauthenticated_denied(self):
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        resp = self.client.get(reverse("v1:booking-list"))
        self.assertEqual(resp.status_code, 401)

    def test_no_resolved_tenant_denied(self):
        self.client.force_authenticate(user=self.owner)
        self.client.credentials(HTTP_HOST="localhost")
        resp = self.client.get(reverse("v1:booking-list"))
        self.assertEqual(resp.status_code, 403)

    # --- staff vs self read scoping -----------------------------------------

    def test_owner_sees_all_bookings_at_gym(self):
        Booking.objects.create(gym=self.gym, user=self.member, session=self.session)
        Booking.objects.create(gym=self.gym, user=self.other_member, session=self.small_session)
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:booking-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 2)

    def test_member_sees_only_own_bookings(self):
        own = Booking.objects.create(gym=self.gym, user=self.member, session=self.session)
        Booking.objects.create(gym=self.gym, user=self.other_member, session=self.small_session)
        self._auth(self.member)
        resp = self.client.get(reverse("v1:booking-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], str(own.id))

    def test_member_cannot_retrieve_another_members_booking(self):
        other = Booking.objects.create(gym=self.gym, user=self.other_member, session=self.session)
        self._auth(self.member)
        resp = self.client.get(reverse("v1:booking-detail", args=[other.id]))
        self.assertEqual(resp.status_code, 404)

    def test_other_gym_owner_cannot_see_this_gyms_bookings(self):
        Booking.objects.create(gym=self.gym, user=self.member, session=self.session)
        self.client.force_authenticate(user=self.other_gym_owner)
        self.client.credentials(HTTP_HOST="rival.fitnexus.com")
        resp = self.client.get(reverse("v1:booking-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 0)

    # --- create: self-booking + staff-assisted booking -----------------------

    def test_member_can_create_own_booking(self):
        self._auth(self.member)
        resp = self.client.post(
            reverse("v1:booking-list"),
            {"user": str(self.member.id), "session": str(self.session.id), "membership": str(self.membership.id)},
        )
        self.assertEqual(resp.status_code, 201)
        created = Booking.objects.get(pk=resp.data["id"])
        self.assertEqual(created.gym_id, self.gym.id)
        self.assertEqual(created.user_id, self.member.id)

    def test_member_cannot_create_booking_for_another_user(self):
        self._auth(self.member)
        resp = self.client.post(
            reverse("v1:booking-list"),
            {"user": str(self.other_member.id), "session": str(self.session.id)},
        )
        self.assertEqual(resp.status_code, 403)

    def test_front_desk_can_create_booking_for_a_member(self):
        self._auth(self.front_desk)
        resp = self.client.post(
            reverse("v1:booking-list"),
            {"user": str(self.member.id), "session": str(self.session.id)},
        )
        self.assertEqual(resp.status_code, 201)

    # --- capacity enforcement --------------------------------------------------

    def test_booking_full_session_returns_400(self):
        Booking.objects.create(gym=self.gym, user=self.member, session=self.small_session)
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:booking-list"),
            {"user": str(self.other_member.id), "session": str(self.small_session.id)},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("session", resp.data)

    def test_booking_under_capacity_succeeds(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:booking-list"),
            {"user": str(self.member.id), "session": str(self.session.id)},
        )
        self.assertEqual(resp.status_code, 201)

    def test_cancelled_booking_does_not_count_toward_capacity(self):
        existing = Booking.objects.create(
            gym=self.gym,
            user=self.other_member,
            session=self.small_session,
            status=Booking.Status.CANCELLED,
            cancelled_at="2026-01-01T00:00:00Z",
        )
        self.assertEqual(existing.status, Booking.Status.CANCELLED)
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:booking-list"),
            {"user": str(self.member.id), "session": str(self.small_session.id)},
        )
        self.assertEqual(resp.status_code, 201)

    # --- duplicate booking prevention -------------------------------------------

    def test_duplicate_booking_returns_400(self):
        Booking.objects.create(gym=self.gym, user=self.member, session=self.session)
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:booking-list"),
            {"user": str(self.member.id), "session": str(self.session.id)},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("session", resp.data)

    # --- session bookability ------------------------------------------------------

    def test_booking_already_started_session_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:booking-list"),
            {"user": str(self.member.id), "session": str(self.past_session.id)},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("session", resp.data)

    def test_booking_cancelled_session_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:booking-list"),
            {"user": str(self.member.id), "session": str(self.cancelled_session.id)},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("session", resp.data)

    # --- tenant isolation ----------------------------------------------------------

    def test_booking_for_cross_tenant_session_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:booking-list"),
            {"user": str(self.member.id), "session": str(self.other_session.id)},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("session", resp.data)

    # --- cancellation ----------------------------------------------------------------

    def test_member_can_cancel_own_booking(self):
        booking = Booking.objects.create(gym=self.gym, user=self.member, session=self.session)
        self._auth(self.member)
        resp = self.client.patch(
            reverse("v1:booking-detail", args=[booking.id]),
            {"status": "cancelled", "cancellation_reason": "Schedule conflict"},
        )
        self.assertEqual(resp.status_code, 200)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CANCELLED)
        self.assertIsNotNone(booking.cancelled_at)

    def test_member_cannot_cancel_another_members_booking(self):
        other = Booking.objects.create(gym=self.gym, user=self.other_member, session=self.session)
        self._auth(self.member)
        resp = self.client.patch(reverse("v1:booking-detail", args=[other.id]), {"status": "cancelled"})
        self.assertEqual(resp.status_code, 404)

    def test_member_cannot_modify_other_fields_on_own_booking(self):
        booking = Booking.objects.create(gym=self.gym, user=self.member, session=self.session)
        self._auth(self.member)
        resp = self.client.patch(
            reverse("v1:booking-detail", args=[booking.id]), {"session": str(self.small_session.id)}
        )
        self.assertEqual(resp.status_code, 403)

    def test_owner_can_cancel_any_booking(self):
        booking = Booking.objects.create(gym=self.gym, user=self.member, session=self.session)
        self._auth(self.owner)
        resp = self.client.patch(reverse("v1:booking-detail", args=[booking.id]), {"status": "cancelled"})
        self.assertEqual(resp.status_code, 200)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CANCELLED)

    # --- delete (staff only, soft-delete convention) --------------------------------

    def test_owner_can_delete_booking(self):
        booking = Booking.objects.create(gym=self.gym, user=self.member, session=self.session)
        self._auth(self.owner)
        resp = self.client.delete(reverse("v1:booking-detail", args=[booking.id]))
        self.assertEqual(resp.status_code, 204)
        self.assertEqual(Booking.objects.for_tenant(self.gym).filter(pk=booking.id).count(), 0)
        self.assertEqual(Booking.objects.all_with_deleted().filter(pk=booking.id).count(), 1)

    def test_member_cannot_delete_own_booking(self):
        booking = Booking.objects.create(gym=self.gym, user=self.member, session=self.session)
        self._auth(self.member)
        resp = self.client.delete(reverse("v1:booking-detail", args=[booking.id]))
        self.assertEqual(resp.status_code, 403)


class BookingNeedsActiveMembershipTests(BookingFixtures):
    """Rule added 2026-11-28: a member needs an active membership covering the class date."""

    def _book(self, who, user):
        self._auth(who)
        return self.client.post(reverse("v1:booking-list"), {"user": str(user.id), "session": str(self.session.id)})

    def test_member_with_active_membership_can_book_and_it_is_recorded(self):
        resp = self._book(self.member, self.member)
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data["membership"], self.membership.id)

    def test_member_without_membership_is_refused(self):
        self.other_membership.delete()
        resp = self._book(self.other_member, self.other_member)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("membership", resp.data)

    def test_expired_frozen_or_cancelled_membership_is_refused(self):
        for status in ("expired", "frozen", "cancelled", "pending"):
            Membership.objects.filter(pk=self.membership.pk).update(status=status)
            resp = self._book(self.member, self.member)
            self.assertEqual(resp.status_code, 400, status)

    def test_membership_ending_before_the_class_is_refused(self):
        Membership.objects.filter(pk=self.membership.pk).update(
            start_date=date.today() - timedelta(days=30), end_date=date.today()
        )
        self.assertEqual(self._book(self.member, self.member).status_code, 400)  # class is tomorrow

    def test_staff_cannot_book_a_member_without_membership_either(self):
        self.other_membership.delete()
        self.assertEqual(self._book(self.front_desk, self.other_member).status_code, 400)

    def test_staff_booking_themselves_is_not_affected(self):
        self.assertEqual(self._book(self.owner, self.owner).status_code, 201)



class TrainerSeesOwnClassBookingsTests(BookingFixtures):
    """Trainers see (read-only) who is booked into the classes they teach."""

    def setUp(self):
        super().setUp()
        self.coach = User.objects.create_user(username="coach", email="coach@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.coach, role="trainer")
        self.coach_session = ClassSession.objects.create(
            gym=self.gym, class_type=self.class_type, instructor=self.coach,
            date=date.today() + timedelta(days=2), start_time=time(7, 0), end_time=time(8, 0), capacity=5,
        )
        self.in_my_class = Booking.objects.create(gym=self.gym, user=self.member, session=self.coach_session)
        self.elsewhere = Booking.objects.create(gym=self.gym, user=self.other_member, session=self.session)

    def test_trainer_lists_bookings_of_own_classes_only(self):
        self._auth(self.coach)
        ids = {row["id"] for row in self.client.get(reverse("v1:booking-list")).data["results"]}
        self.assertEqual(ids, {str(self.in_my_class.id)})

    def test_trainer_cannot_change_someone_elses_booking(self):
        self._auth(self.coach)
        url = reverse("v1:booking-detail", args=[self.in_my_class.id])
        resp = self.client.patch(url, {"status": "cancelled"}, format="json")
        self.assertEqual(resp.status_code, 403)
        self.in_my_class.refresh_from_db()
        self.assertEqual(self.in_my_class.status, "confirmed")

    def test_member_still_sees_only_own(self):
        self._auth(self.other_member)
        ids = {row["id"] for row in self.client.get(reverse("v1:booking-list")).data["results"]}
        self.assertEqual(ids, {str(self.elsewhere.id)})
