import unittest
from decimal import Decimal
from unittest.mock import Mock, patch

from mercadopago_checkout import (
    ConfiguracionPago,
    ErrorPago,
    buscar_pago_aprobado,
    cargar_configuracion,
    crear_checkout,
)


class ConfiguracionPagoTests(unittest.TestCase):
    def test_requiere_entorno_de_prueba_y_monto_valido(self):
        with self.assertRaisesRegex(ErrorPago, "MP_ENVIRONMENT=TEST"):
            cargar_configuracion(
                {
                    "MP_ACCESS_TOKEN": "APP_USR-test-token",
                    "MP_ENVIRONMENT": "PRODUCTION",
                    "MP_AMOUNT": "10",
                    "MP_CURRENCY": "ARS",
                }
            )
        with self.assertRaisesRegex(ErrorPago, "MP_AMOUNT"):
            cargar_configuracion(
                {
                    "MP_ACCESS_TOKEN": "APP_USR-test-token",
                    "MP_ENVIRONMENT": "TEST",
                    "MP_AMOUNT": "0",
                    "MP_CURRENCY": "ARS",
                }
            )

    def test_carga_configuracion_de_prueba(self):
        config = cargar_configuracion(
            {
                "MP_ACCESS_TOKEN": "APP_USR-test-token",
                "MP_ENVIRONMENT": "TEST",
                "MP_AMOUNT": "10.50",
                "MP_CURRENCY": "ars",
            }
        )
        self.assertEqual(config.monto, Decimal("10.50"))
        self.assertEqual(config.moneda, "ARS")


class CheckoutTests(unittest.TestCase):
    def setUp(self):
        self.config = ConfiguracionPago("TEST-demo", Decimal("10"), "ARS", "Pong")

    @patch("mercadopago_checkout.requests.post")
    def test_checkout_solo_usa_el_enlace_sandbox(self, post):
        post.return_value = Mock(
            ok=True, json=lambda: {"sandbox_init_point": "https://sandbox.mercadopago.com/checkout"}
        )
        enlace = crear_checkout(self.config, "referencia-1")
        self.assertTrue(enlace.startswith("https://sandbox."))
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["external_reference"], "referencia-1")
        self.assertEqual(payload["items"][0]["unit_price"], 10.0)

    @patch("mercadopago_checkout.requests.post")
    def test_checkout_no_reutiliza_el_enlace_de_produccion(self, post):
        post.return_value = Mock(
            ok=True,
            json=lambda: {
                "sandbox_init_point": "https://www.mercadopago.com.ar/checkout/v1/redirect"
            },
        )
        with self.assertRaisesRegex(ErrorPago, "enlace del sandbox"):
            crear_checkout(self.config, "referencia-1")

    @patch("mercadopago_checkout.requests.get")
    def test_solo_acepta_aprobacion_con_la_referencia_exacta(self, get):
        get.return_value = Mock(
            status_code=200,
            ok=True,
            json=lambda: {
                "results": [
                    {"id": 1, "status": "approved", "external_reference": "otra"},
                    {"id": 2, "status": "pending", "external_reference": "referencia-1"},
                    {"id": 3, "status": "approved", "external_reference": "referencia-1"},
                ]
            },
        )
        self.assertEqual(buscar_pago_aprobado(self.config, "referencia-1"), "3")


if __name__ == "__main__":
    unittest.main()
