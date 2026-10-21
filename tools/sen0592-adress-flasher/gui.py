import threading
import tkinter as tk
from tkinter import messagebox, ttk
import minimalmodbus
import serial.tools.list_ports


def get_ports():
    ports = serial.tools.list_ports.comports()
    return [port.device for port in ports]


def refresh_ports():
    ports = get_ports()
    port_picker["values"] = ports
    if port_var.get() not in ports:
        port_var.set(ports[0] if ports else "")


def check_addresses():
    port = port_var.get()
    if not port:
        messagebox.showerror("Fehler", "Bitte zuerst einen COM-Port auswählen.")
        return

    try:
        baud = int(baud_var.get())
    except Exception:
        baud = 9600

    check_button.config(state="disabled")
    status_var.set("Prüfe Adresse...")

    def scan():
        instrument = None
        found_addr = None
        try:
            try:
                curr_input = int(old_addr_entry.get().strip())
            except Exception:
                curr_input = 1

            instrument = minimalmodbus.Instrument(port, curr_input)
            instrument.serial.baudrate = baud
            instrument.serial.timeout = 0.25
            instrument.clear_buffers_before_each_transaction = True

            # 1. Zuerst eingegebene Adresse testen
            try:
                instrument.read_register(512, functioncode=3)
                found_addr = curr_input
            except Exception:
                # 2. Falls keine Antwort: Schneller Scan von Adresse 1 bis 32
                for addr in range(1, 33):
                    if addr == curr_input:
                        continue
                    instrument.address = addr
                    try:
                        instrument.read_register(512, functioncode=3)
                        found_addr = addr
                        break
                    except Exception:
                        pass
        except Exception:
            pass
        finally:
            if instrument and instrument.serial:
                try:
                    instrument.serial.close()
                except Exception:
                    pass

        root.after(0, finish_scan, found_addr)

    threading.Thread(target=scan, daemon=True).start()


def finish_scan(found_addr):
    check_button.config(state="normal")
    if found_addr is not None:
        old_addr_entry.delete(0, tk.END)
        old_addr_entry.insert(0, str(found_addr))
        status_var.set(f"Sensor gefunden! Adresse: {found_addr}")
    else:
        status_var.set("Kein Sensor gefunden (Baudrate / Kabel prüfen).")


def change_address():
    port = port_var.get()
    try:
        old_addr = int(old_addr_entry.get())
        new_addr = int(new_addr_entry.get())
        baud = int(baud_var.get())

        if not port:
            raise ValueError("Bitte zuerst einen COM-Port auswählen.")
        if not 1 <= old_addr <= 247 or not 1 <= new_addr <= 247:
            raise ValueError("Modbus-Adressen müssen zwischen 1 und 247 liegen.")

        # Verbindung herstellen (SEN0592 Standard: 9600 Baud)
        instrument = minimalmodbus.Instrument(port, old_addr)
        instrument.serial.baudrate = baud
        instrument.serial.timeout = 0.8
        instrument.clear_buffers_before_each_transaction = True

        # Register 0x0200 (512 dezimal) mit neuer Adresse überschreiben (FC 0x06)
        instrument.write_register(512, new_addr, functioncode=6)

        old_addr_entry.delete(0, tk.END)
        old_addr_entry.insert(0, str(new_addr))
        status_var.set(f"Erfolg: Adresse auf {new_addr} geändert!")
        messagebox.showinfo("Erfolg", f"Die Adresse wurde erfolgreich von {old_addr} auf {new_addr} geändert.")
    except Exception as e:
        status_var.set("Fehler beim Schreiben.")
        messagebox.showerror("Fehler", f"Kommunikationsfehler:\n{e}\n\nTipp: Prüfe Baudrate (9600) und A/B-Verdrahtung.")
    finally:
        if "instrument" in locals() and instrument and instrument.serial:
            try:
                instrument.serial.close()
            except Exception:
                pass


# Einfache, kompakte GUI
root = tk.Tk()
root.title("SEN0592 Adress-Flasher")
root.geometry("400x380")
root.resizable(False, False)

tk.Label(root, text="COM-Port:").pack(pady=(12, 2))
port_var = tk.StringVar(root)
port_picker = ttk.Combobox(root, textvariable=port_var, state="readonly", width=22)
port_picker.pack()

refresh_button = ttk.Button(root, text="Ports aktualisieren", command=refresh_ports)
refresh_button.pack(pady=4)

tk.Label(root, text="Baudrate (SEN0592 Standard: 9600):").pack(pady=(8, 2))
baud_var = tk.StringVar(root, value="9600")
baud_picker = ttk.Combobox(root, textvariable=baud_var, state="readonly", values=["115200", "9600", "19200"], width=22)
baud_picker.pack()

tk.Label(root, text="Aktuelle Geräteadresse:").pack(pady=(12, 2))
old_addr_entry = tk.Entry(root, width=10, justify="center")
old_addr_entry.insert(0, "1")
old_addr_entry.pack()

check_button = ttk.Button(root, text="Adresse checken", command=check_addresses)
check_button.pack(pady=6)

status_var = tk.StringVar(root, value="Bereit.")
tk.Label(root, textvariable=status_var, wraplength=360, justify="center", fg="#004488").pack(pady=2)

tk.Label(root, text="Neue Adresse (1 bis 247):").pack(pady=(10, 2))
new_addr_entry = tk.Spinbox(root, from_=1, to=247, width=8, justify="center")
new_addr_entry.delete(0, tk.END)
new_addr_entry.insert(0, "2")
new_addr_entry.pack()

ttk.Button(root, text="Adresse schreiben", command=change_address).pack(pady=16)

refresh_ports()
root.mainloop()
