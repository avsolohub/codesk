from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from app.models import SpaceType
from app.rules import (
    Interval,
    RuleViolation,
    calculate_price,
    calculate_refund,
    is_no_show,
    qr_is_active,
    validate_interval,
    validate_large_room,
)

NOW = datetime(2027, 3, 1, 9, 0)


def iv(h1, m1, h2, m2, day=1):
    return Interval(datetime(2027, 3, day, h1, m1), datetime(2027, 3, day, h2, m2))


def test_valid_desk_interval():
    validate_interval(iv(10, 0, 11, 30), SpaceType.hot_desk, NOW)


@pytest.mark.parametrize("interval", [iv(10, 0, 10, 30), iv(10, 15, 11, 30), iv(8, 0, 9, 0)])
def test_invalid_desk_intervals(interval):
    with pytest.raises(RuleViolation):
        validate_interval(interval, SpaceType.hot_desk, NOW)


def test_room_allows_30_minutes():
    validate_interval(iv(10, 0, 10, 30), SpaceType.meeting_room, NOW)


def test_more_than_30_days_ahead_rejected():
    start = NOW + timedelta(days=31)
    with pytest.raises(RuleViolation):
        validate_interval(Interval(start, start + timedelta(hours=1)), SpaceType.hot_desk, NOW)


def test_large_room_limits():
    validate_large_room(iv(10, 0, 14, 0), capacity=10)
    with pytest.raises(RuleViolation):
        validate_large_room(iv(10, 0, 14, 30), capacity=10)
    with pytest.raises(RuleViolation):
        validate_large_room(iv(17, 0, 19, 0), capacity=10)
    validate_large_room(iv(17, 0, 23, 0), capacity=4)


def test_price_with_discount_rounded():
    assert calculate_price(Decimal("60"), iv(10, 0, 11, 30)) == Decimal("90.00")
    assert calculate_price(Decimal("33.33"), iv(10, 0, 11, 0), discount_percent=15) == Decimal("28.33")


def test_refund_rules():
    start = datetime(2027, 3, 1, 12, 0)
    assert calculate_refund(Decimal("100"), start, datetime(2027, 3, 1, 10, 0)) == Decimal("100.00")
    assert calculate_refund(Decimal("100"), start, datetime(2027, 3, 1, 11, 0)) == Decimal("50.00")
    with pytest.raises(RuleViolation):
        calculate_refund(Decimal("100"), start, start)


def test_qr_window_and_no_show():
    s, e = datetime(2027, 3, 1, 10, 0), datetime(2027, 3, 1, 12, 0)
    assert qr_is_active(s, e, datetime(2027, 3, 1, 9, 45))
    assert not qr_is_active(s, e, datetime(2027, 3, 1, 9, 44))
    assert not qr_is_active(s, e, datetime(2027, 3, 1, 12, 1))
    assert not is_no_show(s, False, datetime(2027, 3, 1, 10, 15))
    assert is_no_show(s, False, datetime(2027, 3, 1, 10, 16))
    assert not is_no_show(s, True, datetime(2027, 3, 1, 11, 0))
