from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from account.models import CustomUser, SupplierApprovalStatus, SupplierProfile, UserRole
from datetime import timedelta

from django.utils import timezone

from travel.models import SeatSlot, TourDate, TourPackage

from travel.commission import (
    deduction_per_seat,
    net_commission_per_seat,
    upline_shares,
)
from travel.countries import canonicalize_country, matching_country_names


class CommissionMathTests(SimpleTestCase):
    def test_group_root_keeps_full_amount(self):
        self.assertEqual(net_commission_per_seat(300_000, has_upline=False), 300_000)
        self.assertEqual(deduction_per_seat(300_000, has_upline=False), 0)

    def test_upline_deducts_100k_when_commission_at_least_100k(self):
        self.assertEqual(deduction_per_seat(300_000, has_upline=True), 100_000)
        self.assertEqual(net_commission_per_seat(300_000, has_upline=True), 200_000)
        self.assertEqual(net_commission_per_seat(150_000, has_upline=True), 50_000)
        self.assertEqual(net_commission_per_seat(500_000, has_upline=True), 400_000)

    def test_upline_deducts_half_when_commission_below_100k(self):
        self.assertEqual(deduction_per_seat(80_000, has_upline=True), 40_000)
        self.assertEqual(net_commission_per_seat(80_000, has_upline=True), 40_000)

    def test_exactly_100k_with_upline_zero_for_seller_full_pool_for_uplines(self):
        self.assertEqual(net_commission_per_seat(100_000, has_upline=True), 0)
        self.assertEqual(deduction_per_seat(100_000, has_upline=True), 100_000)
        shares = upline_shares(100_000)
        self.assertEqual(shares[1], 50_000)
        self.assertEqual(shares[2], 25_000)
        self.assertEqual(shares[3], 25_000)
        self.assertEqual(sum(shares.values()), 100_000)

    def test_three_tier_split_matches_documented_example(self):
        # 1 pax, 150k/seat → deduct 100k → L0 50k, L1 50k, L2 25k, L3 25k
        self.assertEqual(net_commission_per_seat(150_000, has_upline=True), 50_000)
        shares = upline_shares(100_000)
        self.assertEqual(shares, {1: 50_000, 2: 25_000, 3: 25_000})
        total = 50_000 + sum(shares.values())
        self.assertEqual(total, 150_000)

    def test_three_passengers_scales_linearly(self):
        per_seat = 150_000
        seats = 3
        deduction = deduction_per_seat(per_seat, True) * seats
        level0 = net_commission_per_seat(per_seat, True) * seats
        shares = upline_shares(deduction)
        self.assertEqual(level0, 150_000)
        self.assertEqual(shares, {1: 150_000, 2: 75_000, 3: 75_000})
        self.assertEqual(level0 + sum(shares.values()), per_seat * seats)

    def test_odd_deduction_shares_sum_exactly(self):
        deduction = 99_999
        shares = upline_shares(deduction)
        self.assertEqual(sum(shares.values()), deduction)

    def test_float_noise_does_not_drop_one_rupiah(self):
        self.assertEqual(net_commission_per_seat(299999.99999999994, has_upline=False), 300_000)


class CanonicalCountryTests(SimpleTestCase):
    def test_city_and_local_names_map_to_filter_country(self):
        self.assertEqual(canonicalize_country("Hokkaido"), "Japan")
        self.assertEqual(canonicalize_country("jepang"), "Japan")
        self.assertEqual(canonicalize_country("Tokyo"), "Japan")
        self.assertEqual(canonicalize_country("Korea"), "South Korea")
        self.assertEqual(canonicalize_country("Seoul"), "South Korea")
        self.assertEqual(canonicalize_country("Beijing"), "China")
        self.assertEqual(canonicalize_country("Bali"), "Indonesia")
        self.assertEqual(canonicalize_country("Hokkaido, Japan"), "Japan")

    def test_already_canonical_names_are_unchanged(self):
        self.assertEqual(canonicalize_country("Japan"), "Japan")
        self.assertEqual(canonicalize_country("South Korea"), "South Korea")
        self.assertEqual(canonicalize_country("Papua New Guinea"), "Papua New Guinea")

    def test_japan_filter_includes_hokkaido(self):
        names = {name.casefold() for name in matching_country_names("Japan")}
        self.assertIn("japan", names)
        self.assertIn("jepang", names)
        self.assertIn("hokkaido", names)


class AdminEditsSupplierTourTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.staff = CustomUser.objects.create_user(
            email="admin@example.com",
            password="pass12345",
            role=UserRole.STAFF,
            is_staff=True,
            is_active=True,
        )
        self.supplier_user = CustomUser.objects.create_user(
            email="supplier@example.com",
            password="pass12345",
            role=UserRole.SUPPLIER,
            is_active=True,
        )
        self.supplier = SupplierProfile.objects.create(
            user=self.supplier_user,
            company_name="Sakura Travel",
            contact_person="Yuki",
            contact_phone="0811",
            approval_status=SupplierApprovalStatus.APPROVED,
        )
        self.tour = TourPackage.objects.create(
            supplier=self.supplier,
            name="Tokyo Winter",
            slug="tokyo-winter",
            itinerary="Day 1 arrival",
            country="Japan",
            days=6,
            nights=5,
            base_price=1000000,
        )

    def test_admin_can_edit_another_suppliers_package(self):
        self.client.force_authenticate(self.staff)
        response = self.client.patch(
            "/api/v1/admin/tours/tokyo-winter/",
            {"name": "Tokyo Winter Updated", "base_price": 1500000, "is_active": False},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.tour.refresh_from_db()
        self.assertEqual(self.tour.name, "Tokyo Winter Updated")
        self.assertEqual(self.tour.base_price, 1500000)
        self.assertFalse(self.tour.is_active)
        self.assertEqual(self.tour.supplier_id, self.supplier.id)
        self.assertEqual(response.data["supplier"], self.supplier.id)

    def test_supplier_cannot_use_admin_tour_edit(self):
        self.client.force_authenticate(self.supplier_user)
        response = self.client.patch(
            "/api/v1/admin/tours/tokyo-winter/",
            {"name": "Hijacked"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.tour.refresh_from_db()
        self.assertEqual(self.tour.name, "Tokyo Winter")

    def test_admin_can_change_seats_on_another_suppliers_date(self):
        departure = TourDate.objects.create(
            package=self.tour,
            departure_date=timezone.localdate() + timedelta(days=40),
            price=1000000,
            total_seats=10,
            airline="Garuda",
            departure_city="Medan",
        )
        self.assertEqual(departure.seat_slots.count(), 10)
        self.client.force_authenticate(self.staff)
        response = self.client.patch(
            f"/api/v1/admin/tours/tokyo-winter/dates/{departure.id}/",
            {"total_seats": 0},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        departure.refresh_from_db()
        self.assertEqual(departure.total_seats, 0)
        self.assertEqual(departure.seat_slots.count(), 0)
        self.assertEqual(response.data["total_seats"], 0)

        restored = self.client.patch(
            f"/api/v1/admin/tours/tokyo-winter/dates/{departure.id}/",
            {"total_seats": 4},
            format="json",
        )
        self.assertEqual(restored.status_code, 200, restored.data)
        self.assertEqual(
            SeatSlot.objects.filter(tour_date=departure).count(),
            4,
        )

    def test_supplier_cannot_edit_seats_via_admin(self):
        departure = TourDate.objects.create(
            package=self.tour,
            departure_date=timezone.localdate() + timedelta(days=50),
            price=1000000,
            total_seats=8,
            airline="Lion",
            departure_city="Jakarta",
        )
        self.client.force_authenticate(self.supplier_user)
        response = self.client.patch(
            f"/api/v1/admin/tours/tokyo-winter/dates/{departure.id}/",
            {"total_seats": 1},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        departure.refresh_from_db()
        self.assertEqual(departure.total_seats, 8)
