import serial
import serial.tools.list_ports

ports = serial.tools.list_ports.comports()
print("Puertos detectados:")
for p in ports:
    print(p.device, p.description)

for p in ports:
    port = p.device
    try:
        s = serial.Serial(port, 115200, timeout=0.1)
        print(f"{port}: abierto correctamente")
        s.close()
    except Exception as e:
        print(f"{port}: ocupado -> {e}")