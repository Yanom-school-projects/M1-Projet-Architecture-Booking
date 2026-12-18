"""Mocks locaux de Vehicles / Pricing / Payment, le temps que les vrais
services de l'équipe soient disponibles. Remplaçables sans changer le code de
Booking : il suffit de pointer VEHICLES_SERVICE_URL / PRICING_SERVICE_URL /
PAYMENT_SERVICE_URL vers les vraies URLs (variables d'env, voir .env.example).

Lancement : uvicorn mocks.server:app --port 9000 --reload
"""

import logging
import time
import uuid
from datetime import datetime
from decimal import Decimal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

logger = logging.getLogger("booking.mocks")
app = FastAPI(title="Mocks: Vehicles / Pricing / Payment")

# Tarifs horaires "reserved" du vrai Pricing, par type de place.
RATES = {
    "STANDARD": Decimal("2.50"),
    "XL": Decimal("4.00"),
    "HANDICAPPED": Decimal("1.25"),
    "ELECTRIC": Decimal("3.00"),
    "TWO_WHEELS": Decimal("0.80"),
}


class VehicleCreateRequest(BaseModel):
    """Contrat convenu avec l'équipe Vehicles : `code` n'est plus envoyé,
    Vehicles le génère et le renvoie."""

    licensePlate: str
    isElectric: bool | None = None
    isDisabled: bool | None = None
    isXl: bool | None = None
    isTwoWheels: bool | None = None


VEHICLES: dict[int, dict] = {}
CODES_BY_PLATE: dict[str, int] = {}


def _vehicle_view(code: int) -> dict:
    return {"pseudoId": VEHICLES[code]["pseudoId"], "code": code, **VEHICLES[code]["flags"]}


@app.post("/vehicles/api/vehicle/create")
def create_vehicle(payload: VehicleCreateRequest) -> int:
    """Comme le vrai Vehicles : renvoie le `code` seul (un entier), pas l'objet
    véhicule. Une plaque déjà connue renvoie le même `code` ; sinon le
    véhicule est créé avec un nouveau `code`."""
    plate = payload.licensePlate.strip().upper()
    if plate not in CODES_BY_PLATE:
        code = len(VEHICLES) + 1
        CODES_BY_PLATE[plate] = code
        VEHICLES[code] = {
            "pseudoId": str(uuid.uuid4()),
            "flags": {
                "electric": bool(payload.isElectric),
                "disabled": bool(payload.isDisabled),
                "xl": bool(payload.isXl),
                "twoWheels": bool(payload.isTwoWheels),
            },
        }
    return CODES_BY_PLATE[plate]


@app.get("/vehicles/api/vehicles/{code}")
def get_vehicle(code: int):
    if code not in VEHICLES:
        raise HTTPException(500, "Internal Server Error")
    return _vehicle_view(code)


class QuoteRequest(BaseModel):
    """Même contrat que le vrai service Pricing."""

    zone: str
    mode: str  # "reserved" | "walk_in"
    duration_min: int


@app.post("/pricing/quote", status_code=201)
def quote(payload: QuoteRequest):
    if payload.zone not in RATES:
        raise HTTPException(404, {"code": "ZONE_NOT_FOUND", "message": payload.zone})
    # Comme le vrai Pricing : en mode réservé, la durée doit être un multiple
    # de 60 minutes (sinon 400 INVALID_DURATION) ; le sans-réservation est au
    # quart d'heure entamé.
    if payload.mode == "reserved":
        if payload.duration_min % 60:
            raise HTTPException(
                400,
                {
                    "code": "INVALID_DURATION",
                    "message": "reserved mode requires duration_min to be a multiple of 60, "
                    f"got {payload.duration_min}",
                },
            )
        amount = (RATES[payload.zone] * payload.duration_min / 60).quantize(Decimal("0.01"))
    else:
        quarters = -(-payload.duration_min // 15)  # tout quart d'heure entamé est dû
        amount = (RATES[payload.zone] * quarters / 4).quantize(Decimal("0.01"))
    return {
        "quote_id": str(uuid.uuid4()),
        "grid_id": "mock-grid",
        "grid_version": 1,
        "amount_eur": str(amount),
        "currency": "EUR",
        "breakdown": {"zone": payload.zone, "mode": payload.mode, "duration_min": payload.duration_min},
        "computed_at": datetime.utcnow().isoformat() + "Z",
    }


PAYMENTS: dict[str, dict] = {}
IDEMPOTENCY: dict[str, str] = {}

# Le vrai Payment tranche en 15-30 s ; le mock va plus vite pour les tests.
MOCK_SETTLE_SECONDS = 5


class PaymentReference(BaseModel):
    type: str  # "BOOKING" | "PARKING_EXIT"
    id: str


class PaymentRequest(BaseModel):
    """Même contrat que le vrai service Payment (montant en centimes)."""

    idempotency_key: str
    amount: int
    currency: str = "EUR"
    reference: PaymentReference
    source_service: str


def _payment_view(payment_id: str) -> dict:
    payment = PAYMENTS[payment_id]
    if payment["status"] == "PENDING" and time.monotonic() - payment["created"] >= MOCK_SETTLE_SECONDS:
        payment["status"] = "ACCEPTED"
    return {
        "payment_id": payment_id,
        "status": payment["status"],
        "amount": payment["amount"],
        "currency": payment["currency"],
        "reference": payment["reference"],
        "source_service": payment["source_service"],
    }


@app.post("/payment/payments", status_code=202)
def create_payment(payload: PaymentRequest):
    """Idempotent : la même clé renvoie le même paiement. Le paiement passe
    de PENDING à ACCEPTED après quelques secondes (à la lecture)."""
    if payload.idempotency_key in IDEMPOTENCY:
        return _payment_view(IDEMPOTENCY[payload.idempotency_key])

    payment_id = str(uuid.uuid4())
    PAYMENTS[payment_id] = {
        "status": "PENDING",
        "amount": payload.amount,
        "currency": payload.currency,
        "reference": payload.reference.model_dump(),
        "source_service": payload.source_service,
        "created": time.monotonic(),
    }
    IDEMPOTENCY[payload.idempotency_key] = payment_id
    return _payment_view(payment_id)


@app.get("/payment/payments/{payment_id}")
def get_payment(payment_id: str):
    if payment_id not in PAYMENTS:
        raise HTTPException(404, "Paiement inconnu")
    return _payment_view(payment_id)


class ForcePaymentStatusRequest(BaseModel):
    status: str  # "ACCEPTED" | "REFUSED"


@app.post("/payment/payments/{payment_id}/force-status")
def force_payment_status(payment_id: str, payload: ForcePaymentStatusRequest):
    """Outil de test propre au mock (n'existe pas dans le vrai Payment) :
    fixe le statut final, par exemple REFUSED pour tester l'échec de paiement."""
    if payment_id not in PAYMENTS:
        raise HTTPException(404, "Paiement inconnu")
    PAYMENTS[payment_id]["status"] = payload.status
    return _payment_view(payment_id)
