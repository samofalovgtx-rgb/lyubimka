"""Currency conversion for display and for the minimum-budget check.

Rates are stored as "UAH for one unit of the currency". They come, in this order, from:
1. the job source itself (Freelancer.com gives a USD rate for every currency);
2. the National Bank of Ukraine public JSON API (cached in the state);
3. the fallback table in ``settings.toml``.

A converted amount is always an approximation: the UI shows it with "≈".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

from .net import HttpClient, HttpError
from .models import to_float

SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "UAH": "грн", "PLN": "zł", "INR": "₹", "AUD": "A$", "CAD": "C$"}
SUFFIX_SYMBOLS = {"UAH", "PLN"}  # written after the number


class RatesError(Exception):
    """The rates response could not be understood."""


def parse_nbu(payload: Any) -> dict[str, float]:
    """NBU ``statdirectory/exchange?json`` -> {"USD": 41.5, ...} (UAH per one unit)."""
    if not isinstance(payload, list):
        raise RatesError(f"expected a list, got {type(payload).__name__}")
    rates: dict[str, float] = {}
    for row in payload:
        if not isinstance(row, dict):
            continue
        code = str(row.get("cc") or "").upper().strip()
        rate = to_float(row.get("rate_per_unit"))
        if rate is None:
            rate = to_float(row.get("rate"))
            units = to_float(row.get("units"))
            if rate is not None and units and units > 0:
                rate = rate / units
        if len(code) == 3 and code.isalpha() and rate and rate > 0:
            rates[code] = rate
    if "USD" not in rates:
        raise RatesError("no USD rate in the response")
    return rates


@dataclass
class Rates:
    """UAH per one unit of each currency, plus where the numbers came from."""

    uah_per: dict[str, float] = field(default_factory=dict)
    origin: str = "none"                  # "nbu" | "fallback" | "none"
    fetched_at: datetime | None = None

    def __post_init__(self) -> None:
        self.uah_per = {str(k).upper(): float(v) for k, v in self.uah_per.items() if v}
        self.uah_per["UAH"] = 1.0

    # -- persistence ---------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "uah_per": {k: v for k, v in self.uah_per.items() if k != "UAH"},
            "origin": self.origin,
            "fetched_at": self.fetched_at.isoformat() if self.fetched_at else None,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> "Rates":
        data = data or {}
        fetched = None
        raw = data.get("fetched_at")
        if isinstance(raw, str):
            try:
                fetched = datetime.fromisoformat(raw)
                if fetched.tzinfo is None:
                    fetched = fetched.replace(tzinfo=timezone.utc)
            except ValueError:
                fetched = None
        uah_per = data.get("uah_per") if isinstance(data.get("uah_per"), dict) else {}
        clean = {str(k): v for k, v in uah_per.items() if to_float(v)}
        return cls(uah_per=clean, origin=str(data.get("origin") or "none"), fetched_at=fetched)

    # -- conversion ----------------------------------------------------------------------------
    @property
    def usd(self) -> float | None:
        return self.uah_per.get("USD")

    def is_stale(self, now: datetime, refresh_hours: float) -> bool:
        if self.origin != "nbu" or self.fetched_at is None:
            return True
        return now - self.fetched_at > timedelta(hours=refresh_hours)

    def to_uah(self, amount: float, currency: str | None, usd_rate: float | None = None) -> float | None:
        """Convert to UAH. ``usd_rate`` is the source's own "USD per unit" rate, if it gave one."""
        code = (currency or "").upper()
        if not code or amount is None:
            return None
        if code == "UAH":
            return float(amount)
        if usd_rate and usd_rate > 0 and self.usd:
            return float(amount) * usd_rate * self.usd
        per = self.uah_per.get(code)
        return float(amount) * per if per else None

    def to_usd(self, amount: float, currency: str | None, usd_rate: float | None = None) -> float | None:
        code = (currency or "").upper()
        if not code or amount is None:
            return None
        if code == "USD":
            return float(amount)
        if usd_rate and usd_rate > 0:
            return float(amount) * usd_rate
        uah = self.to_uah(amount, code)
        if uah is None or not self.usd:
            return None
        return uah / self.usd


def fallback_rates(currency_cfg: Mapping[str, Any]) -> Rates:
    table = currency_cfg.get("fallback_uah_per") or {}
    clean = {str(k): to_float(v) for k, v in table.items() if to_float(v)}
    return Rates(uah_per=clean, origin="fallback" if clean else "none")


def refresh_rates(
    current: Rates,
    currency_cfg: Mapping[str, Any],
    http: HttpClient,
    now: datetime,
) -> tuple[Rates, str | None]:
    """Return fresh rates when it is time to refresh; otherwise the current ones.

    The second value is a short error text when the NBU could not be reached (the previous
    rates, or the fallback table, are then used).
    """
    refresh_hours = to_float(currency_cfg.get("refresh_hours")) or 12.0
    if not current.is_stale(now, refresh_hours):
        return current, None
    error: str | None = None
    for url in currency_cfg.get("nbu_urls") or []:
        try:
            response = http.get(str(url))
            rates = parse_nbu(response.json())
        except (HttpError, RatesError) as exc:
            error = str(exc)
            continue
        return Rates(uah_per=rates, origin="nbu", fetched_at=now), None
    if current.origin == "nbu" and current.usd:
        return current, error or "no NBU address configured"   # keep the last known real rate
    return fallback_rates(currency_cfg), error or "no NBU address configured"


# --- formatting -------------------------------------------------------------------------------


def money(amount_min: float | None, amount_max: float | None, currency: str | None) -> str:
    """'$30–250', '1 500 грн', '€100', '120 SEK'. Empty string when there is no amount."""
    from .textutil import fmt_amount

    values = [v for v in (amount_min, amount_max) if v]
    if not values:
        return ""
    low, high = min(values), max(values)
    code = (currency or "").upper()
    number = fmt_amount(low) if low == high else f"{fmt_amount(low)}–{fmt_amount(high)}"
    symbol = SYMBOLS.get(code)
    if not code:
        return number
    if symbol is None:
        return f"{number} {code}"
    if code in SUFFIX_SYMBOLS:
        return f"{number} {symbol}"
    return f"{symbol}{number}"
