"""
Tests for the Notifications API (Notification, NotificationPreference)
and the shared SoftDeleteQuerySet.delete() fix this milestone required.
"""

from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.reverse import reverse
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.notifications.models import Notification, NotificationDelivery, NotificationPreference
from apps.notifications.services import create_bulk_notifications, create_notification, mark_as_dismissed, mark_as_read
from apps.tenants.models import Gym


class NotificationsAPITestCase(APITestCase):
    def setUp(self):
        self.client = APIClient()

        self.gym = Gym.objects.create(name="Ironclad Fitness", slug="ironclad", email="hello@ironclad.example")
        self.other_gym = Gym.objects.create(name="Rival Gym", slug="rival", email="hello@rival.example")

        self.owner = User.objects.create_user(username="owner", email="owner@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.owner, role="owner")

        self.member = User.objects.create_user(username="member", email="member@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.member, role="member")

        self.other_member = User.objects.create_user(
            username="othermember", email="othermember@ironclad.example", password="x"
        )
        GymMembership.objects.create(gym=self.gym, user=self.other_member, role="member")

        # A user with zero membership at either gym — used to prove
        # the ANY_ROLE gate actually blocks non-members, not just
        # relies on get_queryset() returning an empty list.
        self.outsider = User.objects.create_user(username="outsider", email="outsider@example.com", password="x")

        self.other_gym_owner = User.objects.create_user(
            username="rivalowner", email="owner@rival.example", password="x"
        )
        GymMembership.objects.create(gym=self.other_gym, user=self.other_gym_owner, role="owner")

        self.notification = create_notification(
            self.gym, self.member, Notification.EventType.BOOKING_CONFIRMED, "Booking confirmed", body="6pm class"
        )
        self.other_notification = create_notification(
            self.gym, self.other_member, Notification.EventType.BOOKING_CONFIRMED, "Booking confirmed"
        )
        self.other_gym_notification = create_notification(
            self.other_gym, self.other_gym_owner, Notification.EventType.MAINTENANCE, "Scheduled maintenance"
        )

    def _auth(self, user, host="ironclad.fitnexus.com"):
        self.client.force_authenticate(user=user)
        self.client.credentials(HTTP_HOST=host)

    # --- authentication -------------------------------------------------------

    def test_unauthenticated_denied(self):
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        resp = self.client.get(reverse("v1:notification-list"))
        self.assertEqual(resp.status_code, 401)

    def test_no_resolved_tenant_denied(self):
        self.client.force_authenticate(user=self.member)
        self.client.credentials(HTTP_HOST="localhost")
        resp = self.client.get(reverse("v1:notification-list"))
        self.assertEqual(resp.status_code, 403)

    # --- role permissions (ANY_ROLE gate) --------------------------------------

    def test_user_with_no_membership_at_resolved_gym_denied(self):
        """
        Regression guard for the gap found during manual verification:
        get_permissions() must actually require SOME GymMembership at
        the resolved gym, not just IsAuthenticated + IsTenantScoped.
        """
        self._auth(self.outsider)
        resp = self.client.get(reverse("v1:notification-list"))
        self.assertEqual(resp.status_code, 403)

    def test_member_role_can_access_own_notifications(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:notification-list"))
        self.assertEqual(resp.status_code, 200)

    def test_owner_role_can_access_own_notifications(self):
        n = create_notification(self.gym, self.owner, Notification.EventType.GENERAL_ANNOUNCEMENT, "Test")
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:notification-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], str(n.id))

    # --- ownership / object-level permissions -----------------------------------

    def test_list_returns_only_own_notifications(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:notification-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        ids = {r["id"] for r in results}
        self.assertEqual(ids, {str(self.notification.id)})

    def test_cannot_retrieve_another_users_notification(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:notification-detail", args=[self.other_notification.id]))
        self.assertEqual(resp.status_code, 404)

    def test_cannot_mark_another_users_notification_as_read(self):
        self._auth(self.member)
        resp = self.client.patch(
            reverse("v1:notification-detail", args=[self.other_notification.id]), {"is_read": True}
        )
        self.assertEqual(resp.status_code, 404)
        self.other_notification.refresh_from_db()
        self.assertFalse(self.other_notification.is_read)

    # --- tenant isolation --------------------------------------------------------

    def test_other_gym_owner_sees_no_notifications_from_this_gym(self):
        self._auth(self.other_gym_owner, host="rival.fitnexus.com")
        resp = self.client.get(reverse("v1:notification-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        ids = {r["id"] for r in results}
        self.assertEqual(ids, {str(self.other_gym_notification.id)})
        self.assertNotIn(str(self.notification.id), ids)

    def test_cannot_retrieve_cross_tenant_notification_even_with_correct_recipient(self):
        # other_gym_owner is the real recipient of other_gym_notification,
        # but hitting it through THIS gym's host must not resolve it.
        self._auth(self.other_gym_owner, host="ironclad.fitnexus.com")
        resp = self.client.get(reverse("v1:notification-list"))
        self.assertEqual(resp.status_code, 403)  # no membership at ironclad at all

    # --- mark as read ------------------------------------------------------------

    def test_mark_as_read(self):
        self._auth(self.member)
        resp = self.client.patch(reverse("v1:notification-detail", args=[self.notification.id]), {"is_read": True})
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data["is_read"])
        self.assertIsNotNone(resp.data["read_at"])
        self.notification.refresh_from_db()
        self.assertTrue(self.notification.is_read)
        self.assertIsNotNone(self.notification.read_at)

    def test_cannot_un_read_a_notification(self):
        self._auth(self.member)
        self.client.patch(reverse("v1:notification-detail", args=[self.notification.id]), {"is_read": True})
        resp = self.client.patch(reverse("v1:notification-detail", args=[self.notification.id]), {"is_read": False})
        self.assertEqual(resp.status_code, 400)

    def test_marking_already_read_notification_read_again_is_idempotent(self):
        self._auth(self.member)
        self.client.patch(reverse("v1:notification-detail", args=[self.notification.id]), {"is_read": True})
        self.notification.refresh_from_db()
        first_read_at = self.notification.read_at
        resp = self.client.patch(reverse("v1:notification-detail", args=[self.notification.id]), {"is_read": True})
        self.assertEqual(resp.status_code, 200)
        self.notification.refresh_from_db()
        self.assertEqual(self.notification.read_at, first_read_at)

    # --- mark as dismissed ---------------------------------------------------------

    def test_mark_as_dismissed(self):
        self._auth(self.member)
        resp = self.client.patch(
            reverse("v1:notification-detail", args=[self.notification.id]), {"is_dismissed": True}
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data["is_dismissed"])
        self.assertIsNotNone(resp.data["dismissed_at"])

    def test_cannot_un_dismiss_a_notification(self):
        self._auth(self.member)
        self.client.patch(reverse("v1:notification-detail", args=[self.notification.id]), {"is_dismissed": True})
        resp = self.client.patch(
            reverse("v1:notification-detail", args=[self.notification.id]), {"is_dismissed": False}
        )
        self.assertEqual(resp.status_code, 400)

    def test_can_mark_read_and_dismissed_independently_in_one_request(self):
        self._auth(self.member)
        resp = self.client.patch(
            reverse("v1:notification-detail", args=[self.notification.id]),
            {"is_read": True, "is_dismissed": True},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data["is_read"])
        self.assertTrue(resp.data["is_dismissed"])

    # --- protected / read-only fields --------------------------------------------

    def test_cannot_modify_title_via_patch(self):
        self._auth(self.member)
        resp = self.client.patch(reverse("v1:notification-detail", args=[self.notification.id]), {"title": "HACKED"})
        self.assertEqual(resp.status_code, 200)
        self.notification.refresh_from_db()
        self.assertNotEqual(self.notification.title, "HACKED")

    def test_cannot_modify_category_or_event_type(self):
        self._auth(self.member)
        self.client.patch(
            reverse("v1:notification-detail", args=[self.notification.id]),
            {"category": "system", "event_type": "maintenance"},
        )
        self.notification.refresh_from_db()
        self.assertEqual(self.notification.category, "booking")
        self.assertEqual(self.notification.event_type, "booking_confirmed")

    def test_create_not_allowed(self):
        self._auth(self.member)
        resp = self.client.post(reverse("v1:notification-list"), {"title": "Fake notification"})
        self.assertEqual(resp.status_code, 405)

    def test_delete_not_allowed(self):
        self._auth(self.member)
        resp = self.client.delete(reverse("v1:notification-detail", args=[self.notification.id]))
        self.assertEqual(resp.status_code, 405)

    def test_put_not_allowed(self):
        self._auth(self.member)
        resp = self.client.put(reverse("v1:notification-detail", args=[self.notification.id]), {"is_read": True})
        self.assertEqual(resp.status_code, 405)

    # --- NotificationPreference CRUD ----------------------------------------------

    def test_member_can_create_own_preference(self):
        self._auth(self.member)
        resp = self.client.post(
            reverse("v1:notificationpreference-list"), {"email_enabled": False, "sms_enabled": True}
        )
        self.assertEqual(resp.status_code, 201)
        created = NotificationPreference.objects.get(pk=resp.data["id"])
        self.assertEqual(created.gym_id, self.gym.id)
        self.assertEqual(created.user_id, self.member.id)

    def test_duplicate_preference_returns_400(self):
        NotificationPreference.objects.create(gym=self.gym, user=self.member)
        self._auth(self.member)
        resp = self.client.post(reverse("v1:notificationpreference-list"), {"email_enabled": False})
        self.assertEqual(resp.status_code, 400)

    def test_member_can_update_own_preference(self):
        pref = NotificationPreference.objects.create(gym=self.gym, user=self.member)
        self._auth(self.member)
        resp = self.client.patch(
            reverse("v1:notificationpreference-detail", args=[pref.id]), {"sms_enabled": True}
        )
        self.assertEqual(resp.status_code, 200)
        pref.refresh_from_db()
        self.assertTrue(pref.sms_enabled)

    def test_cannot_access_another_users_preference(self):
        other_pref = NotificationPreference.objects.create(gym=self.gym, user=self.other_member)
        self._auth(self.member)
        resp = self.client.get(reverse("v1:notificationpreference-detail", args=[other_pref.id]))
        self.assertEqual(resp.status_code, 404)

    def test_preference_list_only_shows_own_row(self):
        NotificationPreference.objects.create(gym=self.gym, user=self.member)
        NotificationPreference.objects.create(gym=self.gym, user=self.other_member)
        self._auth(self.member)
        resp = self.client.get(reverse("v1:notificationpreference-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 1)

    def test_outsider_cannot_access_preferences_endpoint(self):
        self._auth(self.outsider)
        resp = self.client.get(reverse("v1:notificationpreference-list"))
        self.assertEqual(resp.status_code, 403)

    def test_preference_gym_and_user_not_client_settable(self):
        self._auth(self.member)
        resp = self.client.post(
            reverse("v1:notificationpreference-list"),
            {"email_enabled": True, "user": str(self.other_member.id)},
        )
        self.assertEqual(resp.status_code, 201)
        created = NotificationPreference.objects.get(pk=resp.data["id"])
        # user was silently ignored (not a writable field) -- always the requester.
        self.assertEqual(created.user_id, self.member.id)
        self.assertEqual(created.gym_id, self.gym.id)


class NotificationServiceIntegrationTestCase(APITestCase):
    """
    Confirms the API layer and the underlying services layer produce
    consistent, correctly-linked results end to end -- not just that
    each layer works in isolation.
    """

    def setUp(self):
        self.gym = Gym.objects.create(name="Ironclad Fitness", slug="ironclad", email="hello@ironclad.example")
        self.member = User.objects.create_user(username="member", email="member@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.member, role="member")
        self.member2 = User.objects.create_user(username="member2", email="member2@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.member2, role="member")
        self.client = APIClient()
        self.client.force_authenticate(user=self.member)
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")

    def test_notification_created_via_service_is_visible_through_api(self):
        n = create_notification(
            self.gym, self.member, Notification.EventType.WORKOUT_ASSIGNED, "New workout plan assigned"
        )
        resp = self.client.get(reverse("v1:notification-detail", args=[n.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["title"], "New workout plan assigned")
        self.assertEqual(resp.data["event_type"], "workout_assigned")
        self.assertEqual(resp.data["category"], "workout")

    def test_notification_deliveries_visible_through_api(self):
        n = create_notification(
            self.gym,
            self.member,
            Notification.EventType.PAYMENT_DUE,
            "Payment due",
            channels=["in_app", "email"],
        )
        resp = self.client.get(reverse("v1:notification-detail", args=[n.id]))
        self.assertEqual(resp.status_code, 200)
        channels = {d["channel"] for d in resp.data["deliveries"]}
        self.assertEqual(channels, {"in_app", "email"})
        in_app = next(d for d in resp.data["deliveries"] if d["channel"] == "in_app")
        self.assertEqual(in_app["status"], "delivered")
        email = next(d for d in resp.data["deliveries"] if d["channel"] == "email")
        self.assertEqual(email["status"], "pending")

    def test_bulk_broadcast_creates_independent_rows_visible_per_recipient(self):
        results = create_bulk_notifications(
            self.gym,
            [self.member, self.member2],
            Notification.EventType.GENERAL_ANNOUNCEMENT,
            "Gym closed for maintenance",
        )
        self.assertEqual(len(results), 2)

        resp = self.client.get(reverse("v1:notification-list"))
        results_data = resp.data.get("results", resp.data)
        self.assertEqual(len(results_data), 1)  # member only sees their own broadcast row

        own_notification_id = results_data[0]["id"]
        self.client.patch(reverse("v1:notification-detail", args=[own_notification_id]), {"is_read": True})

        # member2's independent copy must remain unread -- broadcast
        # rows are fully independent per Decision B.
        member2_notification = Notification.objects.for_tenant(self.gym).filter(recipient=self.member2).first()
        self.assertFalse(member2_notification.is_read)

    def test_mark_as_read_service_function_directly(self):
        n = create_notification(self.gym, self.member, Notification.EventType.MAINTENANCE, "Maintenance window")
        mark_as_read(n)
        n.refresh_from_db()
        self.assertTrue(n.is_read)
        self.assertIsNotNone(n.read_at)

    def test_mark_as_dismissed_service_function_directly(self):
        n = create_notification(self.gym, self.member, Notification.EventType.MAINTENANCE, "Maintenance window")
        mark_as_dismissed(n)
        n.refresh_from_db()
        self.assertTrue(n.is_dismissed)
        self.assertIsNotNone(n.dismissed_at)


class NotificationQueryEfficiencyTestCase(APITestCase):
    """
    Regression guard for the prefetch_related fix: listing
    notifications (with their nested deliveries) must not scale
    linearly with the number of notifications returned.
    """

    def setUp(self):
        self.gym = Gym.objects.create(name="Ironclad Fitness", slug="ironclad", email="hello@ironclad.example")
        self.member = User.objects.create_user(username="member", email="member@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.member, role="member")
        self.client = APIClient()
        self.client.force_authenticate(user=self.member)
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")

    def test_list_query_count_does_not_scale_with_notification_count(self):
        for i in range(3):
            create_notification(
                self.gym, self.member, Notification.EventType.MAINTENANCE, f"Notice {i}", channels=["in_app", "email"]
            )
        with CaptureQueriesContext(connection) as small_ctx:
            self.client.get(reverse("v1:notification-list"))
        small_count = len(small_ctx.captured_queries)

        for i in range(3, 15):
            create_notification(
                self.gym, self.member, Notification.EventType.MAINTENANCE, f"Notice {i}", channels=["in_app", "email"]
            )
        with CaptureQueriesContext(connection) as large_ctx:
            self.client.get(reverse("v1:notification-list"))
        large_count = len(large_ctx.captured_queries)

        self.assertEqual(
            small_count,
            large_count,
            f"Query count grew with notification count ({small_count} -> {large_count}): "
            "prefetch_related regression likely.",
        )


class SoftDeleteRegressionTestCase(APITestCase):
    """
    Regression guard for the shared SoftDeleteQuerySet.delete() fix
    discovered and fixed during this milestone -- kept here since
    Notification/NotificationDelivery were the models that exposed it,
    even though the fix itself lives in apps.core.
    """

    def setUp(self):
        self.gym = Gym.objects.create(name="Ironclad Fitness", slug="ironclad", email="hello@ironclad.example")
        self.member = User.objects.create_user(username="member", email="member@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.member, role="member")

    def test_instance_delete_soft_deletes(self):
        n = create_notification(self.gym, self.member, Notification.EventType.MAINTENANCE, "Test")
        n.delete()
        self.assertEqual(Notification.objects.for_tenant(self.gym).filter(pk=n.id).count(), 0)
        self.assertEqual(Notification.objects.all_with_deleted().filter(pk=n.id).count(), 1)

    def test_queryset_bulk_delete_soft_deletes_not_hard_deletes(self):
        n = create_notification(self.gym, self.member, Notification.EventType.MAINTENANCE, "Test")
        delivery_id = n.deliveries.first().id

        Notification.objects.filter(pk=n.id).delete()

        self.assertEqual(Notification.objects.for_tenant(self.gym).filter(pk=n.id).count(), 0)
        self.assertEqual(Notification.objects.all_with_deleted().filter(pk=n.id).count(), 1)
        # The related delivery must survive -- a real cascade would
        # have destroyed it; a soft delete never touches related rows.
        self.assertTrue(NotificationDelivery.objects.filter(pk=delivery_id).exists())

    def test_hard_delete_performs_real_permanent_delete_with_cascade(self):
        n = create_notification(self.gym, self.member, Notification.EventType.MAINTENANCE, "Test")
        delivery_id = n.deliveries.first().id

        Notification.objects.all_with_deleted().filter(pk=n.id).hard_delete()

        self.assertFalse(Notification.objects.all_with_deleted().filter(pk=n.id).exists())
        self.assertFalse(NotificationDelivery.objects.filter(pk=delivery_id).exists())
