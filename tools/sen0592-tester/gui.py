import collections
import datetime
import queue
import re
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import matplotlib
matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
import minimalmodbus
import serial
import serial.tools.list_ports

# Register-Konstanten für DFRobot SEN0592
REG_DISTANCE_PROCESSED = 0x0100  # 256 dezimal: Verarbeiteter Distanzwert (mm)
REG_DISTANCE_REALTIME = 0x0101   # 257 dezimal: Echtzeit-Distanzwert (mm)
REG_TEMPERATURE = 0x0102         # 258 dezimal: Temperatur (0.1 °C)


class SEN0592App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("DFRobot SEN0592 - Sensor-Test & Live-Monitor")
        self.geometry("980x780")
        self.minsize(860, 680)

        # Style konfigurieren
        self.style = ttk.Style(self)
        if "clam" in self.style.theme_names():
            self.style.theme_use("clam")

        # Zustandsvariablen
        self.is_running = False
        self._is_closing = False
        self._after_id = None
        self.worker_thread = None
        self.data_queue = queue.Queue()

        self.max_points = 60
        self.x_data = collections.deque(maxlen=self.max_points)
        self.y_data = collections.deque(maxlen=self.max_points)
        self.sample_counter = 0
        self.error_counter = 0

        # UI aufbauen
        self._create_widgets()
        self.refresh_ports()

        # Update-Loop für GUI & Plot
        self._after_id = self.after(50, self._process_queue)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _create_widgets(self):
        # Top-Bereich: Konfiguration
        cfg_frame = ttk.LabelFrame(self, text=" Verbindung & Sensor-Einstellungen ", padding=10)
        cfg_frame.pack(fill=tk.X, padx=12, pady=(10, 6))

        # Zeile 1: Port & Modus
        row1 = ttk.Frame(cfg_frame)
        row1.pack(fill=tk.X, pady=2)

        ttk.Label(row1, text="COM-Port:", width=12).pack(side=tk.LEFT)
        self.port_var = tk.StringVar()
        self.port_combo = ttk.Combobox(row1, textvariable=self.port_var, state="readonly", width=30)
        self.port_combo.pack(side=tk.LEFT, padx=(0, 6))

        self.btn_refresh = ttk.Button(row1, text="⟳ Ports suchen", width=14, command=self.refresh_ports)
        self.btn_refresh.pack(side=tk.LEFT, padx=(0, 20))

        ttk.Label(row1, text="Modus:", width=8).pack(side=tk.LEFT)
        self.mode_var = tk.StringVar(value="modbus")
        self.mode_combo = ttk.Combobox(
            row1,
            textvariable=self.mode_var,
            state="readonly",
            values=["Modbus-RTU (RS485 Direkt)", "Arduino Serial Monitor (ASCII)"],
            width=28
        )
        self.mode_combo.current(0)
        self.mode_combo.pack(side=tk.LEFT)
        self.mode_combo.bind("<<ComboboxSelected>>", self._on_mode_changed)

        # Zeile 2: Modbus-Parameter (Baudrate, Adresse, Register)
        self.row2 = ttk.Frame(cfg_frame)
        self.row2.pack(fill=tk.X, pady=(6, 2))

        ttk.Label(self.row2, text="Baudrate:", width=12).pack(side=tk.LEFT)
        self.baud_var = tk.StringVar(value="9600")
        self.baud_combo = ttk.Combobox(
            self.row2,
            textvariable=self.baud_var,
            state="readonly",
            values=["115200", "9600", "19200", "38400", "57600"],
            width=10
        )
        self.baud_combo.pack(side=tk.LEFT, padx=(0, 16))

        self.lbl_addr = ttk.Label(self.row2, text="Modbus-ID:")
        self.lbl_addr.pack(side=tk.LEFT)
        self.addr_var = tk.IntVar(value=1)
        self.addr_spin = ttk.Spinbox(self.row2, from_=1, to=247, textvariable=self.addr_var, width=5)
        self.addr_spin.pack(side=tk.LEFT, padx=(4, 16))

        self.lbl_reg = ttk.Label(self.row2, text="Mess-Register:")
        self.lbl_reg.pack(side=tk.LEFT)
        self.reg_var = tk.StringVar(value="0x0101 (Real-time)")
        self.reg_combo = ttk.Combobox(
            self.row2,
            textvariable=self.reg_var,
            state="readonly",
            values=["0x0101 (Real-time, schnell)", "0x0100 (Processed, gefiltert)"],
            width=24
        )
        self.reg_combo.pack(side=tk.LEFT, padx=(4, 16))

        self.read_temp_var = tk.BooleanVar(value=True)
        self.chk_temp = ttk.Checkbutton(self.row2, text="Temperatur mitlesen (0x0102)", variable=self.read_temp_var)
        self.chk_temp.pack(side=tk.LEFT)

        # Zeile 3: Aktionen & Test-Buttons
        row3 = ttk.Frame(cfg_frame)
        row3.pack(fill=tk.X, pady=(8, 2))

        self.btn_ping = ttk.Button(row3, text="🔍 Sensor testen (Einzel-Ping)", command=self.test_single_ping)
        self.btn_ping.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_start = ttk.Button(row3, text="▶ Live-Messung Starten", command=self.toggle_monitoring)
        self.btn_start.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_clear = ttk.Button(row3, text="Graph leeren", command=self.clear_plot)
        self.btn_clear.pack(side=tk.LEFT, padx=(0, 16))

        ttk.Label(row3, text="Y-Skala:").pack(side=tk.LEFT)
        self.scale_var = tk.StringVar(value="auto")
        self.scale_combo = ttk.Combobox(
            row3,
            textvariable=self.scale_var,
            state="readonly",
            values=["Auto-Skalierung", "Fest 0 - 1000 mm (1 m)", "Fest 0 - 5000 mm (5 m)"],
            width=22
        )
        self.scale_combo.current(0)
        self.scale_combo.pack(side=tk.LEFT, padx=(4, 0))
        self.scale_combo.bind("<<ComboboxSelected>>", lambda e: self._update_plot_limits())

        # Mittlerer Bereich: Live-Werte Anzeige (Card-Style)
        val_card = ttk.Frame(self, padding=8)
        val_card.pack(fill=tk.X, padx=12, pady=4)

        # Status Indikator
        self.status_dot = tk.Label(val_card, text="●", font=("Arial", 16), fg="#888888")
        self.status_dot.pack(side=tk.LEFT, padx=(0, 4))
        self.status_lbl = ttk.Label(val_card, text="Getrennt / Bereit für Test", font=("Segoe UI", 11, "bold"))
        self.status_lbl.pack(side=tk.LEFT, padx=(0, 30))

        # Distanzwert Großanzeige
        dist_box = ttk.LabelFrame(val_card, text=" Aktuelle Distanz ", padding=6)
        dist_box.pack(side=tk.LEFT, padx=(0, 15))
        self.val_dist_lbl = tk.Label(dist_box, text="--- mm", font=("Consolas", 18, "bold"), fg="#0055aa")
        self.val_dist_lbl.pack(side=tk.LEFT, padx=6)
        self.val_cm_lbl = tk.Label(dist_box, text="(--- cm)", font=("Segoe UI", 12), fg="#555555")
        self.val_cm_lbl.pack(side=tk.LEFT, padx=(0, 6))

        # Temperaturanzeige
        temp_box = ttk.LabelFrame(val_card, text=" Temperatur ", padding=6)
        temp_box.pack(side=tk.LEFT, padx=(0, 15))
        self.val_temp_lbl = tk.Label(temp_box, text="--.- °C", font=("Consolas", 16, "bold"), fg="#b85d00")
        self.val_temp_lbl.pack(side=tk.LEFT, padx=6)

        # Statistik / Zähler
        stat_box = ttk.LabelFrame(val_card, text=" Statistik ", padding=6)
        stat_box.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.val_stats_lbl = ttk.Label(stat_box, text="Pakete: 0  |  Fehler: 0  |  Min: --  |  Max: --  |  Ø: --")
        self.val_stats_lbl.pack(side=tk.LEFT, padx=6)

        # Plot-Bereich (Matplotlib embedded)
        plot_frame = ttk.Frame(self)
        plot_frame.pack(fill=tk.BOTH, expand=True, padx=12, pady=4)

        self.fig, self.ax1 = plt.subplots(figsize=(8, 4), dpi=100)
        self.fig.patch.set_facecolor('#f7f7f7')
        self.ax1.set_facecolor('#ffffff')

        self.line, = self.ax1.plot([], [], color="#0066cc", lw=2, marker='o', markersize=4, label="Distanz (mm)")
        self.ax1.set_title("SEN0592 Live-Distanzverlauf", fontsize=11, fontweight="bold")
        self.ax1.set_xlabel("Messung (#)", fontsize=9)
        self.ax1.set_ylabel("Distanz (mm)", color="#0066cc", fontsize=9)
        self.ax1.tick_params(axis='y', labelcolor="#0066cc")
        self.ax1.grid(True, linestyle="--", alpha=0.6)

        self.ax2 = self.ax1.twinx()
        self.ax2.set_ylabel("Distanz (cm)", color="#555555", fontsize=9)
        self.ax2.tick_params(axis='y', labelcolor="#555555")

        self.canvas = FigureCanvasTkAgg(self.fig, master=plot_frame)
        self.canvas.draw()
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        # Log & Diagnose unten
        log_frame = ttk.LabelFrame(self, text=" Kommunikations-Log / Diagnose ", padding=6)
        log_frame.pack(fill=tk.X, padx=12, pady=(4, 10))

        self.log_text = tk.Text(log_frame, height=5, wrap=tk.WORD, font=("Consolas", 9), bg="#1e1e1e", fg="#dddddd")
        log_scroll = ttk.Scrollbar(log_frame, orient=tk.VERTICAL, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        log_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.log("App gestartet. Wähle den COM-Port und klicke auf 'Sensor testen (Einzel-Ping)'.")

    def _on_mode_changed(self, event=None):
        mode = self.mode_combo.get()
        is_modbus = "Modbus" in mode
        state = "normal" if is_modbus else "disabled"
        self.addr_spin.config(state=state)
        self.reg_combo.config(state=state)
        self.chk_temp.config(state=state)

    def log(self, message, level="INFO"):
        now = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        prefix = f"[{now}] [{level}] "
        self.log_text.insert(tk.END, prefix + message + "\n")
        self.log_text.see(tk.END)

    def refresh_ports(self):
        ports = list(serial.tools.list_ports.comports())
        port_list = []
        for p in ports:
            desc = p.description or ""
            port_list.append(f"{p.device} ({desc})")

        self.port_combo["values"] = port_list
        if port_list:
            if not self.port_var.get() or self.port_var.get() not in port_list:
                # Bevorzuge USB/RS485/CH340/CP210 Ports
                selected = port_list[0]
                for pl in port_list:
                    low = pl.lower()
                    if any(kw in low for kw in ["usb", "ch340", "cp210", "ftdi", "serial", "rs485"]):
                        selected = pl
                        break
                self.port_combo.set(selected)
        else:
            self.port_combo.set("")
            self.log("Keine seriellen COM-Ports gefunden. USB-RS485-Adapter eingesteckt?", level="WARN")

    def _get_selected_port(self):
        val = self.port_var.get().strip()
        if not val:
            return None
        return val.split()[0]  # Extrahiert z.B. "COM3" aus "COM3 (USB-Serial)"

    def test_single_ping(self):
        """Führt eine einmalige Sensor-Abfrage durch, um zu prüfen, ob der Sensor antwortet."""
        port = self._get_selected_port()
        if not port:
            messagebox.showerror("Fehler", "Bitte wähle zuerst einen COM-Port aus.")
            return

        baudrate = int(self.baud_var.get())
        mode = self.mode_combo.get()

        self.status_dot.config(fg="#ffaa00")
        self.status_lbl.config(text=f"Teste Kommunikation an {port} ...")
        self.log(f"Starte Einzel-Ping auf {port} ({baudrate} Baud)...")

        def run_test():
            if "Modbus" in mode:
                slave_id = self.addr_var.get()
                reg_choice = self.reg_combo.get()
                reg = REG_DISTANCE_PROCESSED if "0x0100" in reg_choice else REG_DISTANCE_REALTIME
                instrument = None
                try:
                    instrument = minimalmodbus.Instrument(port, slave_id)
                    instrument.serial.baudrate = baudrate
                    instrument.serial.timeout = 0.6
                    instrument.clear_buffers_before_each_transaction = True

                    # Distanz lesen
                    dist_mm = instrument.read_register(reg, number_of_decimals=0, functioncode=3, signed=False)

                    temp_c = None
                    if self.read_temp_var.get():
                        try:
                            t_raw = instrument.read_register(REG_TEMPERATURE, number_of_decimals=0, functioncode=3, signed=True)
                            temp_c = t_raw / 10.0
                        except Exception:
                            pass

                    self.data_queue.put({
                        "type": "ping_result",
                        "success": True,
                        "dist_mm": dist_mm,
                        "temp_c": temp_c,
                        "port": port,
                        "slave": slave_id
                    })
                except Exception as e:
                    self.data_queue.put({
                        "type": "ping_result",
                        "success": False,
                        "error": str(e),
                        "port": port,
                        "slave": slave_id
                    })
                finally:
                    if instrument and instrument.serial:
                        try:
                            instrument.serial.close()
                        except Exception:
                            pass
            else:
                # Arduino ASCII Mode
                ser = None
                try:
                    ser = serial.Serial(port, baudrate=baudrate, timeout=1.5)
                    pattern = re.compile(r"Distance\s*=\s*(\d+)\s*mm", re.IGNORECASE)
                    found = False
                    start_t = time.time()
                    while time.time() - start_t < 2.0:
                        line = ser.readline().decode('utf-8', errors='ignore').strip()
                        if line:
                            match = pattern.search(line)
                            if match:
                                dist_mm = int(match.group(1))
                                self.data_queue.put({
                                    "type": "ping_result",
                                    "success": True,
                                    "dist_mm": dist_mm,
                                    "temp_c": None,
                                    "port": port,
                                    "slave": None,
                                    "raw_line": line
                                })
                                found = True
                                break
                    if not found:
                        self.data_queue.put({
                            "type": "ping_result",
                            "success": False,
                            "error": "Keine Zeile mit 'Distance = ... mm' innerhalb 2s empfangen.",
                            "port": port
                        })
                except Exception as e:
                    self.data_queue.put({
                        "type": "ping_result",
                        "success": False,
                        "error": str(e),
                        "port": port
                    })
                finally:
                    if ser:
                        try:
                            ser.close()
                        except Exception:
                            pass

        threading.Thread(target=run_test, daemon=True).start()

    def toggle_monitoring(self):
        if not self.is_running:
            self._start_monitoring()
        else:
            self._stop_monitoring()

    def _start_monitoring(self):
        port = self._get_selected_port()
        if not port:
            messagebox.showerror("Fehler", "Bitte wähle zuerst einen COM-Port aus.")
            return

        baudrate = int(self.baud_var.get())
        mode = self.mode_combo.get()
        slave_id = self.addr_var.get()
        reg_choice = self.reg_combo.get()
        reg = REG_DISTANCE_PROCESSED if "0x0100" in reg_choice else REG_DISTANCE_REALTIME
        read_temp = self.read_temp_var.get()

        self.is_running = True
        self.btn_start.config(text="⏹ Live-Messung Stoppen")
        self.btn_ping.config(state="disabled")
        self.port_combo.config(state="disabled")
        self.btn_refresh.config(state="disabled")
        self.mode_combo.config(state="disabled")

        self.status_dot.config(fg="#00cc44")
        self.status_lbl.config(text=f"Aktiv an {port} ...")
        self.log(f"Live-Messung gestartet an {port}...")

        self.worker_thread = threading.Thread(
            target=self._monitor_worker,
            args=(port, baudrate, mode, slave_id, reg, read_temp),
            daemon=True
        )
        self.worker_thread.start()

    def _stop_monitoring(self):
        self.is_running = False
        self.btn_start.config(text="▶ Live-Messung Starten")
        self.btn_ping.config(state="normal")
        self.port_combo.config(state="readonly")
        self.btn_refresh.config(state="normal")
        self.mode_combo.config(state="readonly")

        self.status_dot.config(fg="#888888")
        self.status_lbl.config(text="Messung gestoppt.")
        self.log("Live-Messung beendet.")

    def _monitor_worker(self, port, baudrate, mode, slave_id, reg, read_temp):
        is_modbus = "Modbus" in mode

        if is_modbus:
            instrument = None
            try:
                instrument = minimalmodbus.Instrument(port, slave_id)
                instrument.serial.baudrate = baudrate
                instrument.serial.timeout = 0.35
                instrument.clear_buffers_before_each_transaction = True
            except Exception as e:
                self.data_queue.put({"type": "error", "error": f"Port-Fehler: {e}"})
                return

            while self.is_running:
                try:
                    dist_mm = instrument.read_register(reg, number_of_decimals=0, functioncode=3, signed=False)
                    temp_c = None
                    if read_temp:
                        try:
                            t_raw = instrument.read_register(REG_TEMPERATURE, number_of_decimals=0, functioncode=3, signed=True)
                            temp_c = t_raw / 10.0
                        except Exception:
                            pass

                    self.data_queue.put({"type": "data", "dist_mm": dist_mm, "temp_c": temp_c})
                    time.sleep(0.12)  # ca. 8 Hz Polling
                except Exception as e:
                    self.data_queue.put({"type": "error", "error": str(e)})
                    time.sleep(0.3)

            try:
                if instrument and instrument.serial:
                    instrument.serial.close()
            except Exception:
                pass
        else:
            ser = None
            try:
                ser = serial.Serial(port, baudrate=baudrate, timeout=1.0)
            except Exception as e:
                self.data_queue.put({"type": "error", "error": f"Port-Fehler: {e}"})
                return

            pattern = re.compile(r"Distance\s*=\s*(\d+)\s*mm", re.IGNORECASE)
            while self.is_running:
                try:
                    if ser.in_waiting:
                        line = ser.readline().decode('utf-8', errors='ignore').strip()
                        match = pattern.search(line)
                        if match:
                            dist_mm = int(match.group(1))
                            self.data_queue.put({"type": "data", "dist_mm": dist_mm, "temp_c": None})
                    else:
                        time.sleep(0.02)
                except Exception as e:
                    self.data_queue.put({"type": "error", "error": str(e)})
                    time.sleep(0.2)

            try:
                if ser:
                    ser.close()
            except Exception:
                pass

    def _process_queue(self):
        if self._is_closing:
            return

        updated = False
        while not self.data_queue.empty():
            try:
                item = self.data_queue.get_nowait()
            except queue.Empty:
                break

            item_type = item.get("type")
            if item_type == "data":
                dist_mm = item["dist_mm"]
                temp_c = item.get("temp_c")

                self.sample_counter += 1
                self.x_data.append(self.sample_counter)
                self.y_data.append(dist_mm)

                # UI Labels aktualisieren
                self.val_dist_lbl.config(text=f"{dist_mm} mm")
                self.val_cm_lbl.config(text=f"({dist_mm / 10.0:.1f} cm)")
                if temp_c is not None:
                    self.val_temp_lbl.config(text=f"{temp_c:.1f} °C")

                self.status_dot.config(fg="#00cc44")
                self.status_lbl.config(text=f"Empfange Daten ({dist_mm} mm)")

                updated = True

            elif item_type == "error":
                self.error_counter += 1
                self.status_dot.config(fg="#dd2222")
                self.status_lbl.config(text="Kommunikationsfehler / Timeout")
                self.log(f"Fehler: {item['error']}", level="WARN")

            elif item_type == "ping_result":
                if item["success"]:
                    dist_mm = item["dist_mm"]
                    temp_c = item.get("temp_c")
                    self.status_dot.config(fg="#00cc44")
                    msg = f"Sensor antwortet erfolgreich! Distanz: {dist_mm} mm ({dist_mm/10.0:.1f} cm)"
                    if temp_c is not None:
                        msg += f", Temperatur: {temp_c:.1f} °C"
                    self.status_lbl.config(text="Sensor OK")
                    self.val_dist_lbl.config(text=f"{dist_mm} mm")
                    self.val_cm_lbl.config(text=f"({dist_mm / 10.0:.1f} cm)")
                    if temp_c is not None:
                        self.val_temp_lbl.config(text=f"{temp_c:.1f} °C")
                    self.log(msg, level="SUCCESS")
                    messagebox.showinfo("Sensor-Test Erfolgreich", msg)
                else:
                    self.status_dot.config(fg="#dd2222")
                    self.status_lbl.config(text="Sensor antwortet nicht!")
                    err_msg = (
                        f"Fehler bei der Kommunikation mit dem Sensor an {item.get('port')}:\n\n"
                        f"{item.get('error')}\n\n"
                        "Mögliche Ursachen:\n"
                        "1. RS485 A/B-Leitungen vertauscht (versuchsweise tauschen)\n"
                        "2. Falsche Baudrate (Standard SEN0592 ist 115200 Baud)\n"
                        "3. Falsche Modbus-ID (Standard ist 1)\n"
                        "4. Versorgungsspannung (SEN0592 benötigt 7-30V DC / ca. 12V)"
                    )
                    self.log(f"Test fehlgeschlagen: {item.get('error')}", level="ERROR")
                    messagebox.showerror("Sensor antwortet nicht", err_msg)

        if updated and not self._is_closing:
            self._update_plot()
            self._update_stats()

        if not self._is_closing:
            try:
                self._after_id = self.after(50, self._process_queue)
            except Exception:
                pass

    def _update_plot(self):
        if not self.x_data:
            return

        self.line.set_data(list(self.x_data), list(self.y_data))
        self.ax1.set_xlim(min(self.x_data) - 0.5, max(self.x_data) + 0.5)

        self._update_plot_limits()
        self.canvas.draw_idle()

    def _update_plot_limits(self):
        scale_mode = self.scale_var.get()
        if "1000" in scale_mode:
            y_min, y_max = 0, 1000
        elif "5000" in scale_mode:
            y_min, y_max = 0, 5000
        else:
            # Auto-Scale mit etwas Polster
            if self.y_data:
                ymin = min(self.y_data)
                ymax = max(self.y_data)
                span = max(ymax - ymin, 50)
                y_min = max(0, ymin - span * 0.15)
                y_max = ymax + span * 0.15
            else:
                y_min, y_max = 0, 500

        self.ax1.set_ylim(y_min, y_max)
        self.ax2.set_ylim(y_min / 10.0, y_max / 10.0)

        # Gitter-Schritte
        total_span = y_max - y_min
        if total_span <= 500:
            step = 50
        elif total_span <= 2000:
            step = 200
        else:
            step = 500
        self.ax1.yaxis.set_major_locator(ticker.MultipleLocator(step))
        self.ax2.yaxis.set_major_locator(ticker.MultipleLocator(step / 10.0))

    def _update_stats(self):
        if not self.y_data:
            return
        vals = list(self.y_data)
        min_v = min(vals)
        max_v = max(vals)
        avg_v = sum(vals) / len(vals)
        self.val_stats_lbl.config(
            text=f"Pakete: {self.sample_counter}  |  Fehler: {self.error_counter}  |  "
                 f"Min: {min_v} mm  |  Max: {max_v} mm  |  Ø: {avg_v:.1f} mm"
        )

    def clear_plot(self):
        self.x_data.clear()
        self.y_data.clear()
        self.line.set_data([], [])
        self.canvas.draw_idle()
        self.val_stats_lbl.config(text="Pakete: 0  |  Fehler: 0  |  Min: --  |  Max: --  |  Ø: --")
        self.log("Graph zurückgesetzt.")

    def _on_close(self):
        self._is_closing = True
        self.is_running = False
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        try:
            plt.close(self.fig)
        except Exception:
            pass
        self.destroy()


if __name__ == "__main__":
    app = SEN0592App()
    app.mainloop()
