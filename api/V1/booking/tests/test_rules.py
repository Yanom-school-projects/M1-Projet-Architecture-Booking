"""Règles métier pures (domain/rules.py) : aucune base, aucun réseau.
L'heure courante est injectée, les tests ne dépendent donc pas de l'horloge.
Unité de réservation : l'heure pleine (la capacité reste stockée par quart d'heure)."""

from datetime import datetime, timedelta, timezone

import pytest

from app.adapters.inbound.http.schemas import to_utc_naive
from app.domain.exceptions import InvalidSlotError
from app.domain.rules import hour_floor, is_booking_aligned, is_slot_aligned, slot_floor, slot_starts, validate_slot

NOW = datetime(2026, 12, 1, 9, 25)  # 9 h 25 : l'heure en cours a commencé à 9 h
HORIZON_DAYS = 30
MAX_HOURS = 24 * 7


def check(start: datetime, end: datetime) -> None:
    validate_slot(start, end, now=NOW, horizon_days=HORIZON_DAYS, max_duration_hours=MAX_HOURS)


def test_creneau_a_l_heure_pleine_valide():
    check(datetime(2026, 12, 2, 7), datetime(2026, 12, 2, 16))


def test_creneau_d_une_heure():
    check(datetime(2026, 12, 2, 10), datetime(2026, 12, 2, 11))


def test_heure_en_cours_acceptee():
    # Il est 9 h 25 : l'heure de 9 h est encore réservable...
    check(datetime(2026, 12, 1, 9), datetime(2026, 12, 1, 10))
    # ... mais plus celle de 8 h.
    with pytest.raises(InvalidSlotError, match="passé"):
        check(datetime(2026, 12, 1, 8), datetime(2026, 12, 1, 10))


@pytest.mark.parametrize(
    "start, end, message",
    [
        (datetime(2026, 12, 2, 7, 45), datetime(2026, 12, 2, 12), "start_at"),
        (datetime(2026, 12, 2, 10), datetime(2026, 12, 2, 16, 30), "end_at"),
        (datetime(2026, 12, 2, 10, 15), datetime(2026, 12, 2, 10, 30), "start_at"),
        (datetime(2026, 12, 2, 10, 0, 5), datetime(2026, 12, 2, 12), "start_at"),
    ],
    ids=["debut-quart-d-heure", "fin-quart-d-heure", "quart-d-heure-seul", "secondes"],
)
def test_creneau_hors_heure_pleine_refuse(start, end, message):
    # Pricing refuse en mode réservé toute durée qui n'est pas un multiple de 60 min.
    with pytest.raises(InvalidSlotError, match=message):
        check(start, end)


@pytest.mark.parametrize("hours", [0, -1], ids=["fin-egale-debut", "fin-avant-debut"])
def test_fin_apres_debut_obligatoire(hours):
    start = datetime(2026, 12, 2, 10)
    with pytest.raises(InvalidSlotError, match="postérieur"):
        check(start, start + timedelta(hours=hours))


def test_creneau_passe_refuse():
    with pytest.raises(InvalidSlotError, match="passé"):
        check(datetime(2026, 12, 1, 8), datetime(2026, 12, 1, 10))


def test_horizon_30_jours():
    limit = datetime(2026, 12, 31, 9)  # heure en cours + 30 jours
    check(limit, limit + timedelta(hours=1))
    with pytest.raises(InvalidSlotError, match="horizon"):
        check(limit + timedelta(hours=1), limit + timedelta(hours=2))


def test_duree_maximum_7_jours():
    start = datetime(2026, 12, 2, 10)
    check(start, start + timedelta(hours=MAX_HOURS))
    with pytest.raises(InvalidSlotError, match="Durée"):
        check(start, start + timedelta(hours=MAX_HOURS + 1))


def test_une_heure_consomme_quatre_quarts_d_heure_de_capacite():
    start = datetime(2026, 12, 2, 23)
    assert slot_starts(start, start + timedelta(hours=1)) == [
        datetime(2026, 12, 2, 23, 0),
        datetime(2026, 12, 2, 23, 15),
        datetime(2026, 12, 2, 23, 30),
        datetime(2026, 12, 2, 23, 45),
    ]
    assert slot_starts(start, start) == []
    assert len(slot_starts(datetime(2026, 12, 2, 7), datetime(2026, 12, 2, 16))) == 36


def test_alignement_sur_l_heure_pleine():
    assert is_booking_aligned(datetime(2026, 12, 2, 7))
    assert not is_booking_aligned(datetime(2026, 12, 2, 7, 45))
    assert hour_floor(datetime(2026, 12, 2, 7, 59, 59)) == datetime(2026, 12, 2, 7)


def test_alignement_et_debut_du_quart_d_heure():
    assert is_slot_aligned(datetime(2026, 12, 2, 7, 45))
    assert not is_slot_aligned(datetime(2026, 12, 2, 7, 50))
    assert slot_floor(datetime(2026, 12, 2, 7, 59, 59)) == datetime(2026, 12, 2, 7, 45)


def test_date_avec_fuseau_convertie_en_utc():
    paris = timezone(timedelta(hours=1))
    assert to_utc_naive(datetime(2026, 12, 2, 14, tzinfo=paris)) == datetime(2026, 12, 2, 13)


def test_date_sans_fuseau_lue_comme_utc():
    assert to_utc_naive(datetime(2026, 12, 2, 14)) == datetime(2026, 12, 2, 14)
