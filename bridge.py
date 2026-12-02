import threading
import serial

mega_port = "COM14"   # Mega
esp32_port = "COM6"   # ESP32-C3

mega = serial.Serial(mega_port, 115200, timeout=0.1)
esp32 = serial.Serial(esp32_port, 115200, timeout=0.1)

def forward(src, dst, label):
    while True:
        data = src.read(128)
        if not data:
            continue
        dst.write(data)
        print(f"{label}: {data!r}")

t1 = threading.Thread(target=forward, args=(mega, esp32, "MEGA->ESP32"), daemon=True)
t2 = threading.Thread(target=forward, args=(esp32, mega, "ESP32->MEGA"), daemon=True)
t1.start()
t2.start()

print("Puente USB activo. Ctrl+C para salir.")
try:
    threading.Event().wait()
except KeyboardInterrupt:
    mega.close()
    esp32.close()