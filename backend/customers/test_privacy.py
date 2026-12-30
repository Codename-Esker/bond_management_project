from unittest import TestCase

from .privacy import mask_account, mask_address, mask_phone


class PrivacyTests(TestCase):
    def test_mobile(self):
        for phone in ("010-1234-5678", "01012345678", "0101234-5678", "010-12345678"):
            with self.subTest(phone=phone):
                self.assertEqual(mask_phone(phone), "010-****-5678")

    def test_landline(self):
        self.assertEqual(mask_phone("02-1234-5678"), "02-****-5678")
        self.assertEqual(mask_phone("031-123-4567"), "031-***-4567")
        self.assertEqual(mask_phone("021234567"), "02-***-4567")
        self.assertEqual(mask_phone("04412345678"), "044-****-5678")

    def test_invalid_phone(self):
        for value in ("1234", "010-123-4567", "099-1234-5678", "010--1234-5678",
                      "010-1234-ABCD", "010-1234-5678 내선", "010-1234-５６７８"):
            with self.subTest(value=value):
                self.assertEqual(mask_phone(value), "****")

    def test_account_lengths(self):
        for value, last in (("123-456-7890", "7890"), ("12345678901234", "1234"),
                            ("12345678", "5678"), ("123456-78-0012", "0012")):
            with self.subTest(value=value):
                self.assertEqual(mask_account(value), "****-****-" + last)

    def test_invalid_account(self):
        for value in ("1234", "123-4567", "1234--5678", "-12345678", "12345678-",
                      "1234 5678", "가상12345678", "1234-５６７８", "1" * 41):
            with self.subTest(value=value):
                self.assertEqual(mask_account(value), "****")

    def test_city_addresses(self):
        self.assertEqual(mask_address("서울특별시 강남구 테헤란로 123 101동 1001호"), "서울특별시 강남구 ****")
        self.assertEqual(mask_address("경기도 수원시 영통구 가상로 123"), "경기도 수원시 영통구 ****")
        self.assertEqual(mask_address(" 부산광역시   해운대구 가상길 1 "), "부산광역시 해운대구 ****")

    def test_other_regions(self):
        self.assertEqual(mask_address("세종특별자치시 가상로 123"), "세종특별자치시 ****")
        self.assertEqual(mask_address("제주특별자치도 서귀포시 가상읍"), "제주특별자치도 서귀포시 ****")
        self.assertEqual(mask_address("경기도 양평군 가상면 가상리 1"), "경기도 양평군 ****")

    def test_address_details_never_shown(self):
        for detail in ("가상구", "가상시", "가상동 101호", "가상로 123\n상세주소", "<가상건물>"):
            with self.subTest(detail=detail):
                self.assertEqual(mask_address("경기도 수원시 " + detail), "경기도 수원시 ****")

    def test_unrecognized_address(self):
        for value in ("서울특별시", "가상도 가상시", "경기도 가상시 상세주소", "서울특별시 영통구",
                      "서울특별시 강남구가상로", "가상건물 101호"):
            with self.subTest(value=value):
                self.assertEqual(mask_address(value), "****")

    def test_empty(self):
        for mask in (mask_phone, mask_account, mask_address):
            for value in (None, "", "  \t"):
                self.assertEqual(mask(value), "")

    def test_unexpected_values(self):
        for mask in (mask_phone, mask_account, mask_address):
            for value in (1234567890, False, b"12345678", ["가상정보"], {"name": "가상정보"}, object()):
                self.assertEqual(mask(value), "****")

    def test_masking_twice(self):
        for mask, value in ((mask_phone, "010-****-5678"), (mask_phone, "031-***-4567"),
                            (mask_account, "****-****-1234"), (mask_address, "경기도 수원시 영통구 ****"),
                            (mask_address, "세종특별자치시 ****")):
            self.assertEqual(mask(value), value)
            self.assertEqual(mask("****"), "****")

    def test_original_values_unchanged(self):
        row = {"phone": "01012345678", "account": "1234567890", "address": "서울특별시 강남구 가상로"}
        original = row.copy()
        for field, mask in (("phone", mask_phone), ("account", mask_account), ("address", mask_address)):
            self.assertNotEqual(mask(row[field]), original[field])
        self.assertEqual(row, original)
