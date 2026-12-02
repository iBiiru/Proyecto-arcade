import os
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

import requests


API_BASE = "https://api.mercadopago.com"
TIMEOUT = (5, 20)


class ErrorPago(Exception):
    pass


class ErrorReintentable(ErrorPago):
    pass


@dataclass(frozen=True)
class ConfiguracionPago:
    access_token: str
    monto: Decimal
    moneda: str
    titulo: str


def cargar_configuracion(entorno=None):
    entorno = os.environ if entorno is None else entorno
    access_token = entorno.get("MP_ACCESS_TOKEN", "").strip()
    ambiente = entorno.get("MP_ENVIRONMENT", "").strip().upper()
    monto_texto = entorno.get("MP_AMOUNT", "").strip()
    moneda = entorno.get("MP_CURRENCY", "").strip().upper()
    titulo = entorno.get("MP_TITLE", "Partida de Pong").strip()

    if not access_token:
        raise ErrorPago("Falta MP_ACCESS_TOKEN en el archivo .env.")
    if ambiente != "TEST":
        raise ErrorPago(
            "Configura MP_ENVIRONMENT=TEST y copia el Access Token con el selector "
            "Test activo en Mercado Pago Developers."
        )
    try:
        monto = Decimal(monto_texto)
    except InvalidOperation as error:
        raise ErrorPago("MP_AMOUNT debe ser un importe decimal mayor que cero.") from error
    if not monto.is_finite() or monto <= 0:
        raise ErrorPago("MP_AMOUNT debe ser un importe decimal mayor que cero.")
    if not re.fullmatch(r"[A-Z]{3}", moneda):
        raise ErrorPago("MP_CURRENCY debe ser el código de moneda de tres letras de tu cuenta.")
    if not titulo:
        raise ErrorPago("MP_TITLE no puede estar vacío.")

    return ConfiguracionPago(access_token, monto, moneda, titulo)


def _cabeceras(configuracion):
    return {
        "Authorization": f"Bearer {configuracion.access_token}",
        "Content-Type": "application/json",
    }


def _mensaje_error(respuesta):
    try:
        detalle = respuesta.json().get("message")
    except (ValueError, AttributeError):
        detalle = None
    return str(detalle)[:240] if detalle else f"HTTP {respuesta.status_code}"


def crear_checkout(configuracion, referencia):
    cuerpo = {
        "items": [
            {
                "title": configuracion.titulo,
                "quantity": 1,
                "unit_price": float(configuracion.monto),
                "currency_id": configuracion.moneda,
            }
        ],
        "external_reference": referencia,
    }
    try:
        respuesta = requests.post(
            f"{API_BASE}/checkout/preferences",
            headers=_cabeceras(configuracion),
            json=cuerpo,
            timeout=TIMEOUT,
        )
    except requests.RequestException as error:
        raise ErrorPago(f"No se pudo crear el checkout: {error}") from error

    if not respuesta.ok:
        raise ErrorPago(f"Mercado Pago no pudo crear el checkout: {_mensaje_error(respuesta)}")
    try:
        datos = respuesta.json()
    except ValueError as error:
        raise ErrorPago("Mercado Pago devolvió una respuesta de checkout inválida.") from error
    enlace = datos.get("sandbox_init_point")
    host = urlsplit(enlace).hostname if isinstance(enlace, str) else None
    if host not in ("sandbox.mercadopago.com", "sandbox.mercadopago.com.ar"):
        raise ErrorPago(
            "Mercado Pago no devolvió un enlace del sandbox. No se generó el QR."
        )
    return enlace


def buscar_pago_aprobado(configuracion, referencia):
    try:
        respuesta = requests.get(
            f"{API_BASE}/v1/payments/search",
            headers=_cabeceras(configuracion),
            params={"external_reference": referencia},
            timeout=TIMEOUT,
        )
    except requests.RequestException as error:
        raise ErrorReintentable(f"No se pudo consultar el pago: {error}") from error

    if respuesta.status_code == 429 or respuesta.status_code >= 500:
        raise ErrorReintentable(
            f"Mercado Pago no está disponible para consultar el pago: {_mensaje_error(respuesta)}"
        )
    if not respuesta.ok:
        raise ErrorPago(f"No se pudo consultar el pago: {_mensaje_error(respuesta)}")
    try:
        resultados = respuesta.json().get("results", [])
    except (ValueError, AttributeError) as error:
        raise ErrorReintentable("Mercado Pago devolvió una respuesta de pago inválida.") from error
    if not isinstance(resultados, list):
        raise ErrorReintentable("Mercado Pago devolvió una lista de pagos inválida.")

    for pago in resultados:
        if not isinstance(pago, dict):
            continue
        if (
            pago.get("external_reference") == referencia
            and pago.get("status") == "approved"
        ):
            return str(pago.get("id", ""))
    return None
