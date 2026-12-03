"""Hand-checked power budget cases."""

from __future__ import annotations

import pytest

from app.services.power.model import BatteryParams, ModemParams, power_budget

MODEM = ModemParams(
    tx_current_ma=100,
    rx_current_ma=50,
    sleep_current_ua=10,
    attach_time_s=10,
    session_time_s=20,
    tx_duty=0.25,
)


def test_session_charge_hand_checked() -> None:
    # attach 10 s * 50 mA = 500; TX 5 s * 100 mA = 500; RX 15 s * 50 mA = 750 -> 1750 mA*s
    assert MODEM.session_charge_mas == 1750
    assert MODEM.active_s_per_session == 30


def test_daily_budget_and_life_hand_checked() -> None:
    b = power_budget(
        MODEM,
        BatteryParams(2000, derating_pct=20, sensor_charge_uah=50),
        sessions_per_day=4,
        readings_per_day=24,
    )
    assert b.radio_mah_per_day == pytest.approx(4 * 1750 / 3600)  # 1.9444
    assert b.sensor_mah_per_day == pytest.approx(1.2)
    assert b.sleep_mah_per_day == pytest.approx(0.010 * (86400 - 120) / 3600)  # 0.2397
    assert b.total_mah_per_day == pytest.approx(3.3841, abs=1e-4)
    assert b.usable_capacity_mah == 1600
    assert b.battery_life_days == pytest.approx(1600 / 3.3841, rel=1e-4)  # ~472.8 days
    assert b.battery_life_years == pytest.approx(b.battery_life_days / 365.25)
    assert b.active_fraction == pytest.approx(120 / 86400)


def test_more_sessions_shorter_life() -> None:
    bat = BatteryParams(2000)
    lives = [
        power_budget(MODEM, bat, sessions_per_day=s, readings_per_day=s).battery_life_days
        for s in (1, 4, 24, 96)
    ]
    assert lives == sorted(lives, reverse=True)


def test_zero_load_is_infinite() -> None:
    m = ModemParams(0, 0, 0, 0, 0, 0)
    assert power_budget(
        m, BatteryParams(100), sessions_per_day=0, readings_per_day=0
    ).battery_life_days == float("inf")


@pytest.mark.parametrize(
    ("kwargs", "msg"),
    [({"tx_duty": 1.5}, "tx_duty"), ({"tx_current_ma": -1}, "tx_current_ma")],
)
def test_modem_validation(kwargs: dict[str, float], msg: str) -> None:
    base = {
        "tx_current_ma": 1,
        "rx_current_ma": 1,
        "sleep_current_ua": 1,
        "attach_time_s": 1,
        "session_time_s": 1,
        "tx_duty": 0.5,
    }
    with pytest.raises(ValueError, match=msg):
        ModemParams(**(base | kwargs))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"capacity_mah": 0},
        {"capacity_mah": 1, "derating_pct": 100},
        {"capacity_mah": 1, "sensor_charge_uah": -1},
    ],
)
def test_battery_validation(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        BatteryParams(**kwargs)
