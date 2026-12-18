"""Règles métier pures : aucune dépendance à une base de données, un service
externe ou l'heure système directement (elle est injectée par l'appelant,
pour que ces fonctions restent testables sans mock).

Réservation à l'heure pleine (v2.8.0) : un créneau commence et finit sur
:00, comme le prévoit le cadrage métier et comme l'exige Pricing, qui refuse
en mode `reserved` toute durée qui n'est pas un multiple de 60 minutes.

La capacité reste stockée par quart d'heure (héritage de la v2.7.0) : une
heure réservée consomme simplement ses quatre quarts d'heure. Le stockage
n'a donc pas à être migré, et repasser au quart d'heure ne demanderait que
d'assouplir `is_booking_aligned` le jour où Pricing l'accepte."""

from datetime import datetime, timedelta

from .exceptions import InvalidSlotError

SLOT_MINUTES = 15
SLOT = timedelta(minutes=SLOT_MINUTES)
# Granularité d'une réservation (début, fin, durée) : l'heure pleine.
BOOKING_MINUTES = 60


def is_slot_aligned(value: datetime) -> bool:
    """Vrai si `value` tombe pile sur un quart d'heure (:00, :15, :30, :45)."""
    return value.minute % SLOT_MINUTES == 0 and value.second == 0 and value.microsecond == 0


def is_booking_aligned(value: datetime) -> bool:
    """Vrai si `value` tombe pile sur une heure pleine (:00)."""
    return value.minute % BOOKING_MINUTES == 0 and value.second == 0 and value.microsecond == 0


def hour_floor(value: datetime) -> datetime:
    """Début de l'heure qui contient `value` (9 h 25 -> 9 h)."""
    return value.replace(minute=0, second=0, microsecond=0)


def slot_floor(value: datetime) -> datetime:
    """Début du quart d'heure qui contient `value` (9 h 25 -> 9 h 15)."""
    return value.replace(minute=value.minute - value.minute % SLOT_MINUTES, second=0, microsecond=0)


def validate_slot(
    start_at: datetime,
    end_at: datetime,
    *,
    now: datetime,
    horizon_days: int,
    max_duration_hours: int,
) -> None:
    """Créneau sur des heures pleines, horizon de réservation, durée max
    alignée sur le plafond de stationnement."""
    if not is_booking_aligned(start_at):
        raise InvalidSlotError("start_at doit tomber sur une heure pleine (ex. 09:00)")
    if not is_booking_aligned(end_at):
        raise InvalidSlotError("end_at doit tomber sur une heure pleine (ex. 10:00)")
    if end_at <= start_at:
        raise InvalidSlotError("end_at doit être postérieur à start_at")

    # L'heure en cours reste réservable.
    current_slot = hour_floor(now)
    if start_at < current_slot:
        raise InvalidSlotError("Le créneau demandé est déjà passé")

    horizon = current_slot + timedelta(days=horizon_days)
    if start_at > horizon:
        raise InvalidSlotError(f"Créneau au-delà de l'horizon de réservation ({horizon_days} jours)")

    if end_at - start_at > timedelta(hours=max_duration_hours):
        raise InvalidSlotError(f"Durée de réservation supérieure au maximum autorisé ({max_duration_hours}h)")


def slot_starts(start_at: datetime, end_at: datetime) -> list[datetime]:
    """Découpe [start_at, end_at) en quarts d'heure : une réservation consomme
    une unité de capacité sur chacun d'eux (7 h 45 - 9 h -> 7 h 45, 8 h, 8 h 15, 8 h 30, 8 h 45)."""
    slots = []
    current = start_at
    while current < end_at:
        slots.append(current)
        current += SLOT
    return slots
