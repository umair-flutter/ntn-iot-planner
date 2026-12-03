"""Battery and power budget for a duty-cycled NB-IoT NTN device.

Charge per radio session (mA*s):
    attach_time_s * rx_current_ma                                  (search + attach)
  + session_time_s * tx_duty * tx_current_ma                       (transmitting)
  + session_time_s * (1 - tx_duty) * rx_current_ma                 (receiving/idle-connected)

Charge per day (mAh):
    sessions_per_day * session charge / 3600
  + readings_per_day * sensor_charge_uah / 1000
  + sleep_current_ua / 1000 * sleep hours per day

Usable capacity = capacity_mah * (1 - derating_pct / 100).
Battery life (days) = usable capacity / charge per day.

This is a first-order budget: it ignores self-discharge curves, temperature and
cut-off voltage beyond the single derating factor. Use datasheet values for your modem;
the seeded profiles are generic examples only.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModemParams:
    tx_current_ma: float
    rx_current_ma: float
    sleep_current_ua: float
    attach_time_s: float
    session_time_s: float
    tx_duty: float  # fraction of session_time_s spent transmitting, 0..1

    def __post_init__(self) -> None:
        if not 0.0 <= self.tx_duty <= 1.0:
            raise ValueError("tx_duty must be between 0 and 1")
        for name in (
            "tx_current_ma",
            "rx_current_ma",
            "sleep_current_ua",
            "attach_time_s",
            "session_time_s",
        ):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must not be negative")

    @property
    def session_charge_mas(self) -> float:
        return (
            self.attach_time_s * self.rx_current_ma
            + self.session_time_s * self.tx_duty * self.tx_current_ma
            + self.session_time_s * (1.0 - self.tx_duty) * self.rx_current_ma
        )

    @property
    def active_s_per_session(self) -> float:
        return self.attach_time_s + self.session_time_s


@dataclass(frozen=True)
class BatteryParams:
    capacity_mah: float
    derating_pct: float = 20.0
    sensor_charge_uah: float = 0.0  # per reading

    def __post_init__(self) -> None:
        if self.capacity_mah <= 0:
            raise ValueError("capacity_mah must be positive")
        if not 0.0 <= self.derating_pct < 100.0:
            raise ValueError("derating_pct must be in [0, 100)")
        if self.sensor_charge_uah < 0:
            raise ValueError("sensor_charge_uah must not be negative")


@dataclass(frozen=True)
class PowerBudget:
    sessions_per_day: float
    readings_per_day: float
    radio_mah_per_day: float
    sensor_mah_per_day: float
    sleep_mah_per_day: float
    total_mah_per_day: float
    usable_capacity_mah: float
    battery_life_days: float
    active_fraction: float  # share of the day the radio is on

    @property
    def battery_life_years(self) -> float:
        return self.battery_life_days / 365.25


def power_budget(
    modem: ModemParams,
    battery: BatteryParams,
    *,
    sessions_per_day: float,
    readings_per_day: float,
) -> PowerBudget:
    if sessions_per_day < 0 or readings_per_day < 0:
        raise ValueError("sessions and readings per day must not be negative")
    active_s = min(86400.0, sessions_per_day * modem.active_s_per_session)
    radio = sessions_per_day * modem.session_charge_mas / 3600.0
    sensor = readings_per_day * battery.sensor_charge_uah / 1000.0
    sleep = modem.sleep_current_ua / 1000.0 * (86400.0 - active_s) / 3600.0
    total = radio + sensor + sleep
    usable = battery.capacity_mah * (1.0 - battery.derating_pct / 100.0)
    return PowerBudget(
        sessions_per_day=sessions_per_day,
        readings_per_day=readings_per_day,
        radio_mah_per_day=radio,
        sensor_mah_per_day=sensor,
        sleep_mah_per_day=sleep,
        total_mah_per_day=total,
        usable_capacity_mah=usable,
        battery_life_days=usable / total if total > 0 else float("inf"),
        active_fraction=active_s / 86400.0,
    )
