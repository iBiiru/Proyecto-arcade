# Pong con pago de prueba

El programa usa Mercado Pago Checkout Pro en modo sandbox. Crea una preferencia
con la API oficial, muestra como QR el `sandbox_init_point` y consulta el estado
del pago. Solo un pago `approved` con la referencia de esa partida envía `START`
al Arduino. La aplicación exige `MP_ENVIRONMENT=TEST` y solo usa
`sandbox_init_point`; copia el token con el selector **Test** activo, porque
el prefijo `APP_USR` también puede aparecer en credenciales de producción.

## Preparación

1. Instala las dependencias con `python -m pip install -r requirements.txt`.
2. Copia `.env.example` a `.env`.
3. En tu cuenta de desarrollador de Mercado Pago, configura credenciales y
   usuarios de prueba. Selecciona **Test** en el entorno de la aplicación antes
   de copiar el **Access Token** en `MP_ACCESS_TOKEN`; el prefijo puede ser
   `APP_USR` o `TEST-`, según el tipo de integración. Mantén
   `MP_ENVIRONMENT=TEST`, configura `MP_AMOUNT` con un importe mayor que cero y
   `MP_CURRENCY` con el código de moneda de la cuenta (por ejemplo, `ARS`). No
   compartas el token. La aplicación usa exclusivamente `sandbox_init_point`.
4. Conecta el Mega y cierra el Monitor Serie de Arduino IDE. Ejecuta
   `python control_pong.py`.
5. Escanea el QR con un usuario comprador de prueba y completa el checkout de
   sandbox. La aplicación espera la aprobación antes de iniciar la partida.

El botón de reinicio y el control de paletas siguen disponibles. Si falta
configuración, hay un error de API o el pago no se aprueba, el juego no recibe
`START`. El sondeo se detiene a los 15 minutos; se puede generar un nuevo QR.
