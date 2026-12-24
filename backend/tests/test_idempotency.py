"""
Sending the same request twice with one Idempotency-Key creates one record.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection, connections
from django.utils import timezone
from rest_framework.test import APIClient

from account.models import CustomerProfile, ResellerProfile, UserRole
from backend.tests.test_after_commit import AfterCommitTestCase
from itinerary.models import ItineraryBoard, ItineraryTransaction
from travel.models import (
    Booking,
    BookingStatus,
    Payment,
    PromoCode,
    PromoDiscountType,
    SeatSlotStatus,
    WithdrawalRequest,
)

CUSTOMER_BOOKINGS = "/api/v1/customers/me/bookings/"
RESELLER_BOOKINGS = "/api/v1/resellers/me/bookings/"
WITHDRAWALS = "/api/v1/resellers/me/withdrawals/"


class IdempotencyTests(AfterCommitTestCase):
    def setUp(self):
        super().setUp()
        self.tour.commission = 150_000
        self.tour.save()
        self.reseller = ResellerProfile.objects.create(
            user=self.make_user("reseller@example.com", UserRole.RESELLER),
            full_name="Reseller",
            contact_phone="0814",
        )

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def send(self, user, url, data, key=None, method="post", format="json"):
        headers = {"Idempotency-Key": key} if key is not None else {}
        return getattr(self.client_for(user), method)(url, data, format=format, headers=headers)

    def book(self, key=None, user=None, url=CUSTOMER_BOOKINGS, passengers=1, **extra):
        data = {
            "tour_date": self.date.id,
            "seat_slots": [{"passenger_name": f"P{i}"} for i in range(passengers)],
            **extra,
        }
        return self.send(user or self.customer.user, url, data, key)

    def make_promo(self):
        return PromoCode.objects.create(
            code="HEMAT10",
            discount_type=PromoDiscountType.PERCENTAGE,
            discount_value=10,
            max_uses=1,
            valid_from=timezone.now() - timedelta(days=1),
            valid_until=timezone.now() + timedelta(days=30),
        )

    def make_board(self):
        return ItineraryBoard.objects.create(
            supplier=self.supplier, title="Tokyo", price=250_000, is_public=True, is_active=True
        )

    # -------------------------------------------------------------- bookings

    def test_retry_returns_the_first_booking(self):
        for user, url in (
            (self.customer.user, CUSTOMER_BOOKINGS),
            (self.reseller.user, RESELLER_BOOKINGS),
        ):
            with self.subTest(url=url):
                Booking.objects.all().delete()
                with patch("travel.tasks.send_booking_creation_emails.delay") as delay:
                    first = self.book("k1", user, url)
                    second = self.book("k1", user, url)
                self.assertEqual(first.status_code, 201, first.data)
                self.assertEqual(second.status_code, 200, second.data)
                self.assertEqual(second.data, first.data)
                self.assertEqual(first.data["id"], Booking.objects.get().id)
                self.assertEqual(Booking.objects.count(), 1)
                delay.assert_called_once()

    def test_retry_works_after_the_first_attempt_used_the_last_seats_and_promo(self):
        promo = self.make_promo()
        self.assertEqual(self.book("k1", passengers=10, promo_code="HEMAT10").status_code, 201)
        self.assertEqual(self.book("k1", passengers=10, promo_code="HEMAT10").status_code, 200)
        self.assertEqual(self.book("k2").status_code, 400)  # really sold out
        promo.refresh_from_db()
        self.assertEqual(promo.times_used, 1)
        self.assertEqual(Booking.objects.count(), 1)

    def test_requests_without_a_key_or_with_another_key_are_separate(self):
        for key in (None, None, "", "", "k1", "k2"):
            self.assertEqual(self.book(key).status_code, 201)
        self.assertEqual(Booking.objects.count(), 6)

    def test_key_belongs_to_one_user(self):
        other = CustomerProfile.objects.create(
            user=self.make_user("other@example.com", UserRole.CUSTOMER),
            full_name="Other",
            contact_phone="0815",
        )
        self.assertEqual(self.book("k1").status_code, 201)
        self.assertEqual(self.book("k1", other.user).status_code, 201)
        self.assertEqual(self.book("k1", self.reseller.user, RESELLER_BOOKINGS).status_code, 201)
        self.assertEqual(Booking.objects.count(), 3)

    def test_failed_attempt_does_not_use_up_the_key(self):
        self.assertEqual(self.book("k1", passengers=11).status_code, 400)
        self.assertEqual(self.book("k1").status_code, 201)

    def test_too_long_key_is_rejected(self):
        self.assertEqual(self.book("k" * 65).status_code, 400)
        self.assertFalse(Booking.objects.exists())

    def test_identical_request_that_finishes_in_between(self):
        """Both requests pass the first lookup; the slower one gets the winner's booking."""
        from travel.views import CustomerBookingViewSet

        original = CustomerBookingViewSet.perform_create
        responses = []

        def perform_create(view, serializer):
            if not responses:
                responses.append(None)
                responses.append(self.book("k1"))
            return original(view, serializer)

        with patch.object(CustomerBookingViewSet, "perform_create", perform_create):
            slower = self.book("k1")
        self.assertEqual(responses[1].status_code, 201)
        self.assertEqual(slower.status_code, 200, slower.data)
        self.assertEqual(Booking.objects.count(), 1)
        self.assertEqual(self.date.seat_slots.filter(status=SeatSlotStatus.BOOKED).count(), 1)

    @skipUnless(connection.vendor == "postgresql", "needs real concurrent transactions")
    def test_simultaneous_identical_requests(self):
        workers = 6
        barrier = Barrier(workers)

        def attempt(_):
            try:
                barrier.wait()
                return self.book("k1").status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(workers) as pool:
            codes = sorted(pool.map(attempt, range(workers)))
        self.assertEqual(codes, [200] * (workers - 1) + [201])
        self.assertEqual(Booking.objects.count(), 1)
        self.assertEqual(self.date.seat_slots.filter(status=SeatSlotStatus.BOOKED).count(), 1)

    # -------------------------------------------------------------- payments

    def test_payment_proof_is_recorded_once(self):
        for user, url in (
            (self.customer.user, CUSTOMER_BOOKINGS),
            (self.reseller.user, RESELLER_BOOKINGS),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.book(None, user, url).status_code, 201)
                booking = Booking.objects.latest("id")
                data = {"amount": 1000, "transfer_date": str(timezone.localdate())}
                for key, expected in (("p1", 1), ("p1", 1), ("p2", 2), (None, 3)):
                    response = self.send(
                        user, f"{url}{booking.id}/payment/", data, key, method="patch", format="multipart"
                    )
                    self.assertEqual(response.status_code, 200, response.data)
                    self.assertEqual(Payment.objects.filter(booking=booking).count(), expected)

    # ----------------------------------------------------------- withdrawals

    def test_withdrawal_is_requested_once(self):
        self.assertEqual(self.book(None, self.reseller.user, RESELLER_BOOKINGS).status_code, 201)
        Booking.objects.update(status=BookingStatus.CONFIRMED)
        balance = self.reseller.get_available_commission_balance()
        self.assertGreater(balance, 0)

        # The whole balance: the retry would otherwise fail the balance check.
        first = self.send(self.reseller.user, WITHDRAWALS, {"amount": balance}, "w1")
        second = self.send(self.reseller.user, WITHDRAWALS, {"amount": balance}, "w1")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(WithdrawalRequest.objects.count(), 1)

    # --------------------------------------------------- itinerary purchases

    def test_itinerary_is_purchased_once(self):
        board = self.make_board()
        promo = self.make_promo()
        data = {"board": board.id, "promo_code": "HEMAT10"}
        url = "/api/v1/customers/me/itinerary-transactions/"
        first = self.send(self.customer.user, url, data, "i1")
        second = self.send(self.customer.user, url, data, "i1")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(second.data["id"], first.data["id"])
        self.assertEqual(ItineraryTransaction.objects.count(), 1)
        promo.refresh_from_db()
        self.assertEqual(promo.times_used, 1)

        url = "/api/v1/resellers/me/itinerary-transactions/"
        codes = [self.send(self.reseller.user, url, {"board": board.id}, "i1").status_code for _ in range(2)]
        self.assertEqual(codes, [201, 200])

    def test_purchase_is_not_saved_without_its_promo_usage(self):
        data = {"board": self.make_board().id, "promo_code": self.make_promo().code}
        with patch("travel.models.PromoCodeUsage.objects.create", side_effect=RuntimeError("db down")):
            with self.assertRaises(RuntimeError):
                self.send(self.customer.user, "/api/v1/customers/me/itinerary-transactions/", data, "i1")
        self.assertFalse(ItineraryTransaction.objects.exists())

    # ------------------------------------------------------------------ CORS

    def test_browsers_may_send_the_header(self):
        from django.conf import settings

        self.assertIn("idempotency-key", settings.CORS_ALLOW_HEADERS)
