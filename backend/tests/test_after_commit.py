"""
Work that must wait for the database commit:

1. Email tasks are queued after the commit, never for a rolled-back write, and
   a broker outage does not fail a request whose data is saved.
2. Editing a tour clears the cached public tour list.
"""
import fnmatch
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.core.cache.backends.locmem import LocMemCache
from django.db import transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from account.models import (
    CustomerProfile,
    CustomUser,
    SupplierApprovalStatus,
    SupplierProfile,
    UserRole,
)
from travel.models import Booking, Payment, PaymentStatus, ResellerGroup, TourDate, TourPackage


class PatternLocMemCache(LocMemCache):
    """In-memory cache with django-redis' delete_pattern."""

    def delete_pattern(self, pattern):
        full_pattern = self.make_key(pattern)
        with self._lock:
            for key in [k for k in self._cache if fnmatch.fnmatchcase(k, full_pattern)]:
                self._delete(key)


@override_settings(
    CACHES={"default": {"BACKEND": "backend.tests.test_after_commit.PatternLocMemCache"}},
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class AfterCommitTestCase(TransactionTestCase):
    """TransactionTestCase, so commits (and on_commit callbacks) are real."""

    def setUp(self):
        self.api = APIClient()
        self.supplier = SupplierProfile.objects.create(
            user=self.make_user("supplier@example.com", UserRole.SUPPLIER),
            company_name="Nusantara",
            contact_person="Ayu",
            contact_phone="0811",
            approval_status=SupplierApprovalStatus.APPROVED,
        )
        self.customer = CustomerProfile.objects.create(
            user=self.make_user("customer@example.com", UserRole.CUSTOMER),
            full_name="Customer",
            contact_phone="0812",
        )
        self.tour = TourPackage.objects.create(
            supplier=self.supplier, name="Japan Winter", slug="japan-winter", itinerary="<p>x</p>",
            country="Japan", days=5, nights=4, base_price=1_000_000, is_active=True,
        )
        self.date = TourDate.objects.create(
            package=self.tour,
            departure_date=timezone.localdate() + timedelta(days=60),
            price=3_000_000,
            total_seats=10,
        )
        cache.clear()

    def make_user(self, email, role):
        return CustomUser.objects.create_user(email=email, password="pass12345", role=role, is_active=True)


class QueueAfterCommitTests(AfterCommitTestCase):
    def book(self):
        self.api.force_authenticate(self.customer.user)
        return self.api.post(
            "/api/v1/customers/me/bookings/",
            {"tour_date": self.date.id, "seat_slots": [{"passenger_name": "P1"}]},
            format="json",
        )

    def test_booking_email_is_queued_after_the_commit(self):
        in_transaction = []
        with patch("travel.tasks.send_booking_creation_emails.delay") as delay:
            delay.side_effect = lambda *a: in_transaction.append(transaction.get_connection().in_atomic_block)
            response = self.book()
        self.assertEqual(response.status_code, 201, response.data)
        delay.assert_called_once_with(Booking.objects.get().id)
        self.assertEqual(in_transaction, [False])

    def test_booking_succeeds_when_the_broker_is_down(self):
        with patch("travel.tasks.send_booking_creation_emails.delay", side_effect=ConnectionError("down")):
            with self.assertLogs("django.db.backends.base", "ERROR"):
                response = self.book()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(Booking.objects.count(), 1)

    def test_customer_registration_email_is_queued_after_the_commit(self):
        in_transaction = []
        with patch("account.tasks.send_email_verification.delay") as delay:
            delay.side_effect = lambda *a: in_transaction.append(transaction.get_connection().in_atomic_block)
            response = self.api.post(
                "/api/v1/register/customer/",
                {
                    "email": "new@example.com",
                    "password": "Str0ng-pass-987",
                    "full_name": "New",
                    "contact_phone": "0813",
                },
                format="json",
            )
        self.assertEqual(response.status_code, 201, response.data)
        delay.assert_called_once_with(CustomUser.objects.get(email="new@example.com").id)
        self.assertEqual(in_transaction, [False])

    def test_payment_signal_waits_for_the_commit(self):
        """Django admin saves inside a transaction."""
        self.assertEqual(self.book().status_code, 201)
        with patch("travel.tasks.send_payment_created_emails.delay"):
            payment = Payment.objects.create(
                booking=Booking.objects.get(), amount=1, transfer_date=timezone.localdate()
            )
        with patch("travel.tasks.send_payment_approved_emails.delay") as delay:
            with transaction.atomic():
                payment.status = PaymentStatus.APPROVED
                payment.save()
                delay.assert_not_called()
            delay.assert_called_once_with(payment.id)

    def test_rolled_back_change_queues_nothing(self):
        self.assertEqual(self.book().status_code, 201)
        with patch("travel.tasks.send_payment_created_emails.delay") as delay:
            with transaction.atomic():
                Payment.objects.create(
                    booking=Booking.objects.get(), amount=1, transfer_date=timezone.localdate()
                )
                transaction.set_rollback(True)
        delay.assert_not_called()


class TourListCacheTests(AfterCommitTestCase):
    def names(self):
        response = APIClient().get("/api/v1/tours/")
        self.assertEqual(response.status_code, 200)
        return [tour["name"] for tour in response.data]

    def test_list_is_cached_until_a_tour_changes(self):
        self.assertEqual(self.names(), ["Japan Winter"])
        # .update() sends no signal: the cached copy is still served.
        TourPackage.objects.update(name="Changed quietly")
        self.assertEqual(self.names(), ["Japan Winter"])

        self.tour.name = "Japan Spring"
        self.tour.save()
        self.assertEqual(self.names(), ["Japan Spring"])

    def test_supplier_edit_through_the_api_shows_immediately(self):
        self.assertEqual(self.names(), ["Japan Winter"])
        self.api.force_authenticate(self.supplier.user)
        response = self.api.patch(
            f"/api/v1/suppliers/me/tours/{self.tour.id}/", {"name": "Japan Spring"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.names(), ["Japan Spring"])

    def test_unpublished_and_deleted_tours_disappear(self):
        self.assertEqual(self.names(), ["Japan Winter"])
        self.tour.is_active = False
        self.tour.save(update_fields=["is_active"])
        self.assertEqual(self.names(), [])
        self.tour.is_active = True
        self.tour.save()
        self.assertEqual(self.names(), ["Japan Winter"])
        self.tour.delete()
        self.assertEqual(self.names(), [])

    def test_restricting_a_tour_to_a_group_hides_it(self):
        group = ResellerGroup.objects.create(name="VIP")
        self.assertEqual(self.names(), ["Japan Winter"])
        self.tour.reseller_groups.set([group])
        self.assertEqual(self.names(), [])

    def test_other_cache_entries_are_kept_and_rollbacks_do_not_clear(self):
        self.names()
        cache.set("something_else", 1)
        with patch("travel.cache._clear_tour_list_cache") as clear:
            with transaction.atomic():
                self.tour.save()
                transaction.set_rollback(True)
        clear.assert_not_called()
        self.tour.save()
        self.assertEqual(cache.get("something_else"), 1)

    def test_edit_succeeds_when_the_cache_fails(self):
        with patch("travel.cache.cache.delete_pattern", side_effect=ConnectionError("down"), create=True):
            with self.assertLogs("django.db.backends.base", "ERROR"):
                self.tour.name = "Japan Spring"
                self.tour.save()
        self.tour.refresh_from_db()
        self.assertEqual(self.tour.name, "Japan Spring")
