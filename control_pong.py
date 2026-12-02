import math
import os
import queue
import random
import re
import threading
import time
import tkinter as tk
from pathlib import Path
from uuid import uuid4

import qrcode
import serial
from PIL import ImageTk

from mercadopago_checkout import (
    ErrorPago,
    ErrorReintentable,
    buscar_pago_aprobado,
    cargar_configuracion,
    crear_checkout,
)

PUERTO = "COM4"
BAUDIOS = 115200
INTERVALO_SONDEO = 3
TIEMPO_MAXIMO_PAGO = 15 * 60


def cargar_env_local():
    archivo = Path(__file__).resolve().with_name(".env")
    if not archivo.is_file():
        return
    for linea in archivo.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        if linea.startswith("export "):
            linea = linea[7:].lstrip()
        clave, separador, valor = linea.partition("=")
        clave = clave.strip()
        if not separador or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", clave):
            continue
        valor = valor.strip()
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in ("'", '"'):
            valor = valor[1:-1]
        os.environ.setdefault(clave, valor)


cargar_env_local()
try:
    configuracion_pago = cargar_configuracion()
    error_configuracion_pago = None
except ErrorPago as error:
    configuracion_pago = None
    error_configuracion_pago = str(error)

try:
    mega = serial.Serial(PUERTO, BAUDIOS, timeout=0.1)
except serial.SerialException as error:
    raise SystemExit(
        f"No se pudo abrir {PUERTO}. Cierra el Monitor Serie de Arduino IDE "
        f"y vuelve a ejecutar.\nDetalle: {error}"
    )

mensajes = queue.Queue()
eventos_pago = queue.Queue()
detener = threading.Event()
detener_pago = threading.Event()
teclas_pulsadas = set()
pago_activo = False
imagen_qr = None
modo_libre = False
partida_libre_iniciada = False


def leer_mega():
    while not detener.is_set():
        try:
            linea = mega.readline()
            if linea:
                mensajes.put(linea.decode("utf-8", errors="replace").strip())
        except serial.SerialException as error:
            mensajes.put(f"Error de conexión: {error}")
            break


def enviar(comando):
    try:
        mega.write((comando + "\n").encode("ascii"))
        estado_serial.set(f"Enviado: {comando}")
        return True
    except serial.SerialException as error:
        estado_serial.set(f"Error al enviar: {error}")
        return False


def mostrar_estado_pago(texto, color):
    pago_estado.set(texto)
    etiqueta_estado_pago.config(fg=color)


def vigilar_pago(referencia):
    try:
        enlace = crear_checkout(configuracion_pago, referencia)
        eventos_pago.put(("qr", enlace))
        vence = time.monotonic() + TIEMPO_MAXIMO_PAGO
        while not detener_pago.is_set() and time.monotonic() < vence:
            try:
                id_pago = buscar_pago_aprobado(configuracion_pago, referencia)
            except ErrorReintentable as error:
                eventos_pago.put(("estado", f"Reintentando consulta: {error}"))
            else:
                if id_pago:
                    eventos_pago.put(("aprobado", id_pago))
                    return
            if detener_pago.wait(INTERVALO_SONDEO):
                return
        if not detener_pago.is_set():
            eventos_pago.put(("error", "Se agotó el tiempo de espera. Puedes generar otro QR."))
    except ErrorPago as error:
        eventos_pago.put(("error", str(error)))


def crear_pago():
    global pago_activo, imagen_qr
    if modo_libre:
        mostrar_estado_pago(
            "Modo libre activo. Usa JUGAR SIN QR o reinicia el modo.",
            "#FF9299",
        )
        return
    if configuracion_pago is None:
        mostrar_estado_pago(
            f"Pago deshabilitado: {error_configuracion_pago}",
            "#FF8D9B",
        )
        return
    if pago_activo:
        return
    pago_activo = True
    boton_pago.config(state=tk.DISABLED)
    imagen_qr = None
    qr_label.config(
        image="",
        text="Preparando tu QR...",
        width=27,
        height=11,
        fg="#26304B",
    )
    mostrar_estado_pago(
        "Conectando con Mercado Pago de prueba...",
        "#E1C5C9",
    )
    detener_pago.clear()
    threading.Thread(
        target=vigilar_pago,
        args=(uuid4().hex,),
        daemon=True,
    ).start()


def actualizar_pago():
    global pago_activo, imagen_qr
    while True:
        try:
            tipo, contenido = eventos_pago.get_nowait()
        except queue.Empty:
            break
        if modo_libre:
            continue
        if tipo == "qr":
            codigo = qrcode.QRCode(box_size=8, border=4)
            codigo.add_data(contenido)
            codigo.make(fit=True)
            modulos_totales = codigo.modules_count + codigo.border * 2
            codigo.box_size = max(
                3,
                min(escalar(8), int(max(260, ventana.winfo_screenheight() * 0.42) / modulos_totales)),
            )
            imagen_qr = ImageTk.PhotoImage(
                codigo.make_image(fill_color="black", back_color="white").get_image()
            )
            qr_label.config(
                image=imagen_qr,
                text="",
                width=0,
                height=0,
                bg="#FFFFFF",
            )
            mostrar_estado_pago(
                "QR listo. Escanealo con tu celular.",
                "#FF9299",
            )
        elif tipo == "estado":
            mostrar_estado_pago(contenido, "#E1C5C9")
        elif tipo == "aprobado":
            if enviar("START"):
                mostrar_estado_pago(
                    "Pago de prueba aprobado. ¡Que empiece el duelo!",
                    "#FF9299",
                )
            else:
                mostrar_estado_pago(
                    "Pago aprobado, pero no se pudo iniciar el juego. "
                    "Revisa la conexión con el Mega.",
                    "#FF8D9B",
                )
            pago_activo = False
            boton_pago.config(state=tk.NORMAL)
        elif tipo == "error":
            mostrar_estado_pago(contenido, "#FF8D9B")
            pago_activo = False
            boton_pago.config(state=tk.NORMAL)
    ventana.after(100, actualizar_pago)


def al_presionar(evento):
    tecla = evento.keysym.lower()
    if tecla in teclas_pulsadas:
        return
    teclas_pulsadas.add(tecla)

    comandos = {
        "w": "P1U",
        "s": "P1D",
        "up": "P2U",
        "down": "P2D",
    }

    if tecla in comandos:
        enviar(comandos[tecla])


def al_soltar(evento):
    teclas_pulsadas.discard(evento.keysym.lower())


def actualizar_mensajes():
    while not mensajes.empty():
        linea = mensajes.get_nowait()
        if linea:
            estado_serial.set(f"Mega: {linea}")
    ventana.after(100, actualizar_mensajes)


def cerrar():
    detener.set()
    detener_pago.set()
    if mega.is_open:
        mega.close()
    ventana.destroy()


def jugar_sin_qr():
    global modo_libre, pago_activo, partida_libre_iniciada
    if partida_libre_iniciada:
        mostrar_estado_pago(
            "La partida libre ya fue iniciada.",
            "#E1C5C9",
        )
        return

    detener_pago.set()
    modo_libre = True
    pago_activo = False
    if enviar("START"):
        partida_libre_iniciada = True
        boton_pago.config(state=tk.DISABLED)
        boton_libre.config(state=tk.DISABLED)
        mostrar_estado_pago(
            "Modo libre activo. START enviado una sola vez.",
            "#FF9299",
        )
    else:
        modo_libre = False
        mostrar_estado_pago(
            "No se pudo iniciar en modo libre. Revisa el Mega.",
            "#FF6575",
        )


def reiniciar_y_volver_a_pago():
    global modo_libre, pago_activo, partida_libre_iniciada, imagen_qr
    if enviar("RESET"):
        detener_pago.set()
        modo_libre = False
        pago_activo = False
        partida_libre_iniciada = False
        boton_pago.config(state=tk.NORMAL)
        boton_libre.config(state=tk.NORMAL)
        imagen_qr = None
        qr_label.config(
            image="",
            text="El QR aparecerá aquí",
            width=27,
            height=10,
            fg="#5C5253",
            bg="#FFFFFF",
        )
        mostrar_estado_pago(
            "Modo normal restaurado.",
            "#FF9299",
        )


FONDO = "#090709"
PANEL = "#120D10"
BORDE = "#54202A"
TEXTO = "#FFF7F5"
SUAVE = "#C4ADB1"
ROJO = "#FF4054"
ROJO_SUAVE = "#FF8991"

ventana = tk.Tk()
ventana.title("Pong | Arcade")
escala = min(
    1.2,
    max(
        0.78,
        min(
            ventana.winfo_screenwidth() / 1440,
            ventana.winfo_screenheight() / 900,
        ),
    ),
)


def escalar(valor):
    return max(1, round(valor * escala))


ventana.attributes("-fullscreen", True)
ventana.configure(bg=FONDO)
ventana.resizable(False, False)
fondo_canvas = tk.Canvas(ventana, bg=FONDO, highlightthickness=0)
fondo_canvas.pack(fill="both", expand=True)

escena = {"width": 0, "height": 0, "x": 0, "y": 0, "vx": 0, "vy": 0}
estela_ids = []
particulas = []


def preparar_fondo(evento=None):
    ancho = fondo_canvas.winfo_width()
    alto = fondo_canvas.winfo_height()
    if ancho < 100 or alto < 100:
        return
    escena["width"] = ancho
    escena["height"] = alto
    escena["x"] = ancho * 0.5
    escena["y"] = alto * 0.5
    escena["vx"] = max(3.0, ancho * 0.0028)
    escena["vy"] = max(1.6, alto * 0.0015)
    fondo_canvas.delete("scene")
    fondo_canvas.delete("game")
    particulas.clear()
    estela_ids.clear()

    fondo_canvas.create_rectangle(
        0, 0, ancho, alto,
        fill=FONDO,
        outline="",
        tags="scene",
    )
    centro_x = ancho * 0.5
    horizonte = alto * 0.43
    for indice, tono in enumerate(("#0D090B", "#10090C", "#130A0D")):
        radio = max(ancho, alto) * (0.65 - indice * 0.15)
        fondo_canvas.create_oval(
            centro_x - radio,
            horizonte - radio * 0.35,
            centro_x + radio,
            horizonte + radio * 0.8,
            fill=tono,
            outline="",
            tags="scene",
        )

    for indice in range(-12, 13):
        fondo_canvas.create_line(
            centro_x,
            horizonte,
            ancho * (indice + 12) / 24,
            alto,
            fill="#251116",
            width=1,
            tags="scene",
        )
    for indice in range(1, 19):
        avance = (indice / 18) ** 1.7
        y = horizonte + avance * (alto - horizonte)
        fondo_canvas.create_line(
            0, y, ancho, y,
            fill="#241015",
            width=1,
            tags="scene",
        )

    fondo_canvas.create_line(
        centro_x, alto * 0.12, centro_x, alto * 0.89,
        fill="#35121A",
        width=2,
        dash=(escalar(5), escalar(11)),
        tags="scene",
    )
    for x in (ancho * 0.12, ancho * 0.88):
        fondo_canvas.create_line(
            x - escalar(8), alto * 0.09, x - escalar(8), alto * 0.91,
            fill="#220D12",
            width=escalar(5),
            tags="scene",
        )
        fondo_canvas.create_line(
            x, alto * 0.09, x, alto * 0.91,
            fill="#4B1721",
            width=2,
            tags="scene",
        )
    fondo_canvas.create_text(
        escalar(34), escalar(28),
        text="PONG  //  NEON ARENA",
        fill="#82414B",
        anchor="nw",
        font=("Segoe UI", escalar(9), "bold"),
        tags="scene",
    )
    fondo_canvas.create_text(
        ancho - escalar(34), escalar(28),
        text="ARCADE  ·  01",
        fill="#82414B",
        anchor="ne",
        font=("Segoe UI", escalar(9), "bold"),
        tags="scene",
    )

    fondo_canvas.create_line(
        ancho * 0.12, alto * 0.5, ancho * 0.88, alto * 0.5,
        fill="#351018",
        width=1,
        tags="game",
    )
    escena["paddle_left"] = fondo_canvas.create_rectangle(
        ancho * 0.12 - 3, alto * 0.44, ancho * 0.12 + 3, alto * 0.56,
        fill="#FF5264",
        outline="",
        tags="game",
    )
    escena["paddle_right"] = fondo_canvas.create_rectangle(
        ancho * 0.88 - 3, alto * 0.44, ancho * 0.88 + 3, alto * 0.56,
        fill="#FF8991",
        outline="",
        tags="game",
    )
    for indice in range(11):
        estela_ids.append(
            fondo_canvas.create_oval(
                escena["x"], escena["y"], escena["x"], escena["y"],
                fill="#44151E" if indice > 6 else "#7D1E2C",
                outline="",
                tags="game",
            )
        )
    escena["halo"] = fondo_canvas.create_oval(
        escena["x"], escena["y"], escena["x"], escena["y"],
        fill="#601824",
        outline="",
        tags="game",
    )
    escena["ball"] = fondo_canvas.create_oval(
        escena["x"], escena["y"], escena["x"], escena["y"],
        fill="#FFF7F5",
        outline="",
        tags="game",
    )
    escena["scan"] = fondo_canvas.create_line(
        0, 0, 0, alto,
        fill="#39121A",
        width=2,
        tags="game",
    )
    fondo_canvas.tag_raise("ui")


def crear_chispas(x, y):
    for _ in range(13):
        angulo = random.random() * math.tau
        velocidad = random.uniform(2, 7)
        vx = math.cos(angulo) * velocidad
        vy = math.sin(angulo) * velocidad
        item = fondo_canvas.create_rectangle(
            x, y, x + escalar(4), y + escalar(4),
            fill=random.choice(("#FF4054", "#FF8991", "#FFD7D5")),
            outline="",
            tags="game",
        )
        particulas.append(
            {"id": item, "x": x, "y": y, "vx": vx, "vy": vy, "vida": 18}
        )
    fondo_canvas.tag_raise("ui")


def animar_fondo():
    ancho = fondo_canvas.winfo_width()
    alto = fondo_canvas.winfo_height()
    if ancho < 100 or alto < 100:
        ventana.after(32, animar_fondo)
        return
    if ancho != escena["width"] or alto != escena["height"]:
        preparar_fondo()

    ahora = time.perf_counter()
    x = escena["x"] + escena["vx"]
    y = escena["y"] + escena["vy"]
    izquierda = ancho * 0.12
    derecha = ancho * 0.88
    radio = escalar(6)

    if y <= alto * 0.1 or y >= alto * 0.9:
        escena["vy"] *= -1
        y = min(max(y, alto * 0.1), alto * 0.9)
        crear_chispas(x, y)
    if (x <= izquierda + radio and escena["vx"] < 0) or (
        x >= derecha - radio and escena["vx"] > 0
    ):
        escena["vx"] *= -1
        crear_chispas(x, y)

    escena["x"], escena["y"] = x, y
    paddle_y_left = alto * 0.5 + math.sin(ahora * 1.3) * alto * 0.2
    paddle_y_right = alto * 0.5 + math.sin(ahora * 1.05 + 1.8) * alto * 0.2
    fondo_canvas.coords(
        escena["paddle_left"],
        izquierda - escalar(4), paddle_y_left - escalar(40),
        izquierda + escalar(4), paddle_y_left + escalar(40),
    )
    fondo_canvas.coords(
        escena["paddle_right"],
        derecha - escalar(4), paddle_y_right - escalar(40),
        derecha + escalar(4), paddle_y_right + escalar(40),
    )

    for indice, item in enumerate(estela_ids):
        atraso = len(estela_ids) - indice
        trail_x = x - escena["vx"] * atraso * 1.6
        trail_y = y - escena["vy"] * atraso * 1.6
        radio_estela = max(escalar(1), escalar(5 - atraso * 0.32))
        fondo_canvas.coords(
            item,
            trail_x - radio_estela,
            trail_y - radio_estela,
            trail_x + radio_estela,
            trail_y + radio_estela,
        )
    halo = escalar(15) + int(escalar(4) * (1 + math.sin(ahora * 8)))
    fondo_canvas.coords(
        escena["halo"], x - halo, y - halo, x + halo, y + halo
    )
    fondo_canvas.coords(
        escena["ball"], x - radio, y - radio, x + radio, y + radio
    )
    scan_x = (ahora * max(30, ancho * 0.12)) % ancho
    fondo_canvas.coords(escena["scan"], scan_x, 0, scan_x, alto)

    for particula in particulas[:]:
        particula["x"] += particula["vx"]
        particula["y"] += particula["vy"]
        particula["vida"] -= 1
        if particula["vida"] <= 0:
            fondo_canvas.delete(particula["id"])
            particulas.remove(particula)
        else:
            fondo_canvas.coords(
                particula["id"],
                particula["x"], particula["y"],
                particula["x"] + escalar(3), particula["y"] + escalar(3),
            )
    fondo_canvas.tag_raise("ui")
    ventana.after(32, animar_fondo)


def centrar_tarjeta(evento=None):
    if "tarjeta_id" in globals():
        fondo_canvas.coords(
            tarjeta_id,
            fondo_canvas.winfo_width() / 2,
            fondo_canvas.winfo_height() / 2,
        )


marco_principal = tk.Frame(
    ventana,
    bg=PANEL,
    highlightbackground=BORDE,
    highlightthickness=1,
)
marco_principal.pack_propagate(True)

cabecera = tk.Canvas(
    marco_principal,
    height=escalar(88),
    bg=PANEL,
    highlightthickness=0,
)
cabecera.pack(fill="x", padx=escalar(22), pady=(escalar(18), escalar(5)))
cabecera.bind(
    "<Configure>",
    lambda evento: (
        cabecera.delete("all"),
        cabecera.create_line(
            evento.width / 2, escalar(45), evento.width / 2, escalar(78),
            fill="#54202A",
            width=2,
            dash=(escalar(4), escalar(6)),
        ),
        cabecera.create_rectangle(
            escalar(34), escalar(47), escalar(42), escalar(75),
            fill=ROJO,
            outline="",
        ),
        cabecera.create_rectangle(
            evento.width - escalar(42), escalar(40),
            evento.width - escalar(34), escalar(68),
            fill=ROJO_SUAVE,
            outline="",
        ),
        cabecera.create_oval(
            evento.width * 0.64, escalar(53),
            evento.width * 0.64 + escalar(10), escalar(63),
            fill=TEXTO,
            outline="",
        ),
        cabecera.create_text(
            evento.width / 2, escalar(20),
            text="PONG",
            fill=TEXTO,
            font=("Segoe UI", escalar(23), "bold"),
        ),
        cabecera.create_text(
            evento.width / 2, escalar(39),
            text="ARCADE  /  DUELO 1 VS 1",
            fill=ROJO_SUAVE,
            font=("Segoe UI", escalar(8), "bold"),
        ),
    ),
)

tk.Label(
    marco_principal,
    text="TU PARTIDA EMPIEZA AQUÍ",
    bg=PANEL,
    fg=TEXTO,
    font=("Segoe UI", escalar(14), "bold"),
).pack(pady=(escalar(3), escalar(2)))
tk.Label(
    marco_principal,
    text="Escaneá el QR para entrar al duelo.",
    bg=PANEL,
    fg=SUAVE,
    font=("Segoe UI", escalar(9)),
).pack(pady=(0, escalar(8)))

boton_pago = tk.Button(
    marco_principal,
    text="GENERAR QR DE PRUEBA",
    command=crear_pago,
    bg=ROJO,
    fg="#FFFFFF",
    activebackground="#E92F44",
    activeforeground="#FFFFFF",
    disabledforeground="#A79095",
    font=("Segoe UI", escalar(10), "bold"),
    relief="flat",
    bd=0,
    padx=escalar(18),
    pady=escalar(9),
    cursor="hand2",
)
boton_pago.pack(fill="x", padx=escalar(32), pady=(0, escalar(5)))

pago_estado = tk.StringVar(
    value=(
        "Listo para generar el QR."
        if configuracion_pago
        else f"Pago deshabilitado: {error_configuracion_pago}"
    )
)
etiqueta_estado_pago = tk.Label(
    marco_principal,
    textvariable=pago_estado,
    bg=PANEL,
    fg=ROJO_SUAVE if configuracion_pago else "#FF6575",
    wraplength=escalar(390),
    justify="center",
    font=("Segoe UI", escalar(8), "bold"),
    height=2,
)
etiqueta_estado_pago.pack(pady=(0, escalar(4)))

marco_qr = tk.Frame(
    marco_principal,
    bg="#FFFFFF",
    padx=escalar(8),
    pady=escalar(8),
    highlightbackground="#5B343A",
    highlightthickness=1,
)
marco_qr.pack(pady=(0, escalar(7)))
qr_label = tk.Label(
    marco_qr,
    text="El QR aparecerá aquí",
    width=27,
    height=10,
    bg="#FFFFFF",
    fg="#5C5253",
    justify="center",
    font=("Segoe UI", escalar(9), "bold"),
)
qr_label.pack()

tk.Label(
    marco_principal,
    text="SOLO PAGO DE PRUEBA  ·  NO USES TARJETAS REALES",
    bg=PANEL,
    fg="#D2BFC2",
    font=("Segoe UI", escalar(7), "bold"),
).pack(pady=(0, escalar(8)))

marco_controles = tk.Frame(
    marco_principal,
    bg="#1A1014",
    padx=escalar(12),
    pady=escalar(7),
)
marco_controles.pack(fill="x", padx=escalar(18), pady=(0, escalar(14)))
estado_serial = tk.StringVar(value=f"Conectado al Mega en {PUERTO}")
tk.Label(
    marco_controles,
    textvariable=estado_serial,
    bg="#1A1014",
    fg=SUAVE,
    font=("Segoe UI", escalar(7)),
).pack()
tk.Label(
    marco_controles,
    text="J1: W / S     ·     J2: FLECHAS",
    bg="#1A1014",
    fg=TEXTO,
    font=("Segoe UI", escalar(8), "bold"),
).pack(pady=(escalar(3), escalar(4)))
tk.Button(
    marco_controles,
    text="REINICIAR / VOLVER A ESPERA",
    command=reiniciar_y_volver_a_pago,
    bg="#2A151B",
    fg="#F5DADD",
    activebackground="#431A24",
    activeforeground="#FFFFFF",
    font=("Segoe UI", escalar(7), "bold"),
    relief="flat",
    bd=0,
    padx=escalar(11),
    pady=escalar(5),
    cursor="hand2",
).pack()

boton_libre = tk.Button(
    marco_principal,
    text="JUGAR SIN QR  /  MODO LIBRE",
    command=jugar_sin_qr,
    bg="#35131A",
    fg="#FFDDE0",
    activebackground="#54202A",
    activeforeground="#FFFFFF",
    disabledforeground="#8E7377",
    font=("Segoe UI", escalar(9), "bold"),
    relief="flat",
    bd=0,
    padx=escalar(14),
    pady=escalar(8),
    cursor="hand2",
)
boton_libre.pack(fill="x", padx=escalar(32), pady=(0, escalar(12)))

ventana.update_idletasks()
tarjeta_id = fondo_canvas.create_window(
    fondo_canvas.winfo_width() / 2,
    fondo_canvas.winfo_height() / 2,
    window=marco_principal,
    width=min(escalar(460), ventana.winfo_screenwidth() - escalar(36)),
    tags="ui",
)
fondo_canvas.bind("<Configure>", centrar_tarjeta)
ventana.bind_all("<KeyPress>", al_presionar)
ventana.bind_all("<KeyRelease>", al_soltar)
ventana.bind("<Escape>", lambda evento: ventana.attributes("-fullscreen", False))
ventana.protocol("WM_DELETE_WINDOW", cerrar)

ventana.update_idletasks()
preparar_fondo()
ventana.after(32, animar_fondo)
threading.Thread(target=leer_mega, daemon=True).start()
ventana.after(100, actualizar_mensajes)
ventana.after(100, actualizar_pago)
ventana.mainloop()