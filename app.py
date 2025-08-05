#!/usr/bin/env python3
import threading, time, struct, os, sys
from datetime import datetime, timezone, timedelta
from flask import Flask, render_template, request, redirect, url_for, jsonify
import serial
from serial.tools import list_ports
from port_manager import SerialPortManager

# --- 프로토콜 상수 ---
STX = b"\xAA\x55"; ETX = 0x0D
TYPE_REQ_MASTER = 0x01
TYPE_REQ_SLAVE  = 0x02
CMD_DATA        = 0x10
DATA_LEN = 53
DATA_FMT = '<6B 6f B H H B B 4f'  # Little-endian
YEAR_BASE = 2000

def crc16_modbus(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if (crc & 1) else (crc >> 1)
    return crc & 0xFFFF

def build_payload(now_utc: datetime, state: dict) -> bytes:
    year = now_utc.year % 100
    month, day = now_utc.month, now_utc.day
    hour, minute, sec = now_utc.hour, now_utc.minute, now_utc.second

    # 입력값 + 범위 클램프/형 변환
    f  = lambda x: float(state.get(x, 0.0))
    u8 = lambda x: max(0, min(255, int(state.get(x, 0))))
    u16= lambda x: max(0, min(65535, int(state.get(x, 0))))

    latitude    = f('latitude')
    longitude   = f('longitude')
    speed       = f('speed')
    roll        = f('roll')
    pitch       = f('pitch')
    temperature = f('temperature')
    humidity    = u8('humidity')
    smoke       = u16('smoke')
    tvoc        = u16('tvoc')
    status      = u8('status')
    net_opt     = u8('net_opt')
    battery     = f('battery')
    spareA = f('spareA'); spareB = f('spareB'); spareC = f('spareC')

    return struct.pack(
        DATA_FMT,
        year, month, day, hour, minute, sec,
        latitude, longitude, speed, roll, pitch, temperature,
        humidity, smoke, tvoc, status, net_opt,
        battery, spareA, spareB, spareC
    )

def build_response(device_id: int, payload53: bytes) -> bytes:
    assert len(payload53) == DATA_LEN
    header = bytearray()
    header += STX
    header += bytes([TYPE_REQ_SLAVE, CMD_DATA])
    header += struct.pack('<H', device_id)
    header += struct.pack('<H', len(payload53))
    crc = crc16_modbus(header[2:] + payload53)  # TYPE..DATA
    return bytes(header) + payload53 + struct.pack('<H', crc) + bytes([ETX])

def read_exact(ser, n, timeout):
    deadline = time.monotonic() + timeout
    buf = bytearray()
    while len(buf) < n:
        remain = max(0.0, deadline - time.monotonic())
        if remain <= 0: break
        ser.timeout = remain
        chunk = ser.read(n - len(buf))
        if not chunk: break
        buf += chunk
    return bytes(buf)

def sync_to_stx(ser, timeout=1.0):
    deadline = time.monotonic() + timeout
    prev = None
    while time.monotonic() < deadline:
        ser.timeout = max(0.0, deadline - time.monotonic())
        b = ser.read(1)
        if not b: return False
        if prev == 0xAA and b[0] == 0x55:
            return True
        prev = b[0]
    return False

def read_request(ser, timeout=1.0):
    """Return device_id on valid request, else None."""
    if not sync_to_stx(ser, timeout): return None
    hdr = read_exact(ser, 6, timeout)   # TYPE CMD DEV LEN
    if len(hdr) != 6: return None
    ty, cmd = hdr[0], hdr[1]
    dev_id, length = struct.unpack('<HH', hdr[2:6])
    data = read_exact(ser, length, timeout)
    if len(data) != length: return None
    tail = read_exact(ser, 3, timeout)  # CRC(2)+ETX(1)
    if len(tail) != 3: return None
    rx_crc, etx = struct.unpack('<HB', tail)
    if etx != ETX: return None
    if ty != TYPE_REQ_MASTER or cmd != CMD_DATA: return None
    calc = crc16_modbus(hdr + data)     # TYPE..LEN(+data if any)
    if calc != rx_crc: return None
    if length != 0: return None
    return dev_id

# --- 시리얼 워커 ---
class SerialWorker(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.lock = threading.Lock()
        self.port_manager = SerialPortManager()
        
        # 자동으로 가장 적합한 포트 선택
        auto_port = self.port_manager.auto_detect_best_port()
        self.port = auto_port if auto_port else "/dev/ttyUSB0"
        
        self.baud = 38400
        self.device_id = 3
        self.mode = "slave"          # 'slave' or 'push'
        self.push_interval = 1.0
        self.timeout = 1.5
        self.running = threading.Event()
        self.stop_evt = threading.Event()
        # 기본 상태값
        self.state = {
            "latitude": 37.501, "longitude": 127.002, "speed": 1.23,
            "roll": 0.1, "pitch": -0.2, "temperature": 26.5,
            "humidity": 60, "smoke": 7, "tvoc": 150,
            "status": 1, "net_opt": 1, "battery": 87.5,
            "spareA": 0.0, "spareB": 0.0, "spareC": 0.0
        }
        self.last_rx = None
        self.last_tx = None

    def apply_config(self, port, baud, device_id, mode, push_interval, timeout):
        with self.lock:
            self.port = port
            self.baud = int(baud)
            self.device_id = int(device_id)
            self.mode = mode
            self.push_interval = float(push_interval)
            self.timeout = float(timeout)

    def update_values(self, form_dict):
        with self.lock:
            for k in self.state.keys():
                if k in form_dict and form_dict[k] != "":
                    try:
                        self.state[k] = float(form_dict[k])
                    except Exception:
                        pass

    def get_status(self):
        with self.lock:
            # 포트 목록을 다시 스캔하여 최신 정보 제공
            self.port_manager.scan_ports()
            port_info = self.port_manager.get_port_display_info()
            
            return {
                "running": self.running.is_set(),
                "port": self.port,
                "baud": self.baud,
                "device_id": self.device_id,
                "mode": self.mode,
                "push_interval": self.push_interval,
                "timeout": self.timeout,
                "last_rx": self.last_rx,
                "last_tx": self.last_tx,
                "state": dict(self.state),
                "ports": [p.device for p in list_ports.comports()],  # 기존 호환성 유지
                "port_info": port_info,  # 새로운 상세 포트 정보
                "available_ports": [p for p in port_info if p['available']],
                "recommended_port": next((p['value'] for p in port_info if p.get('recommended')), None)
            }

    def stop(self):
        self.stop_evt.set()
        self.running.clear()

    def run(self):
        while not self.stop_evt.is_set():
            try:
                with self.lock:
                    port = self.port; baud = self.baud
                    device_id = self.device_id
                    mode = self.mode; timeout = self.timeout
                    push_interval = self.push_interval

                with serial.Serial(port, baudrate=baud, bytesize=serial.EIGHTBITS,
                                   parity=serial.PARITY_NONE, stopbits=serial.STOPBITS_ONE) as ser:
                    self.running.set()
                    if mode == "push":
                        # 주기송신
                        while not self.stop_evt.is_set():
                            with self.lock:
                                payload = build_payload(datetime.now(timezone.utc), self.state)
                                resp = build_response(device_id, payload)
                            ser.write(resp); ser.flush()
                            self.last_tx = datetime.now(timezone.utc).isoformat()
                            time.sleep(max(0.05, push_interval))
                    else:
                        # 요청-응답(slave)
                        while not self.stop_evt.is_set():
                            req = read_request(ser, timeout=timeout)
                            if req is None:
                                continue
                            self.last_rx = datetime.now(timezone.utc).isoformat()
                            with self.lock:
                                if req == 0 or req == device_id:
                                    payload = build_payload(datetime.now(timezone.utc), self.state)
                                    resp = build_response(device_id, payload)
                                    ser.write(resp); ser.flush()
                                    self.last_tx = datetime.now(timezone.utc).isoformat()
            except Exception as e:
                self.running.clear()
                sys.stderr.write(f"[worker] {e}\n")
                time.sleep(1.0)  # 재시도 대기

# Flask 앱
app = Flask(__name__)
svc = SerialWorker()
svc.start()

@app.get("/")
def index():
    status = svc.get_status()
    return render_template("index.html", **status)

@app.post("/config")
def set_config():
    port = request.form.get("port", "/dev/ttyUSB0").strip()
    baud = request.form.get("baud", "38400")
    device_id = request.form.get("device_id", "3")
    mode = request.form.get("mode", "slave")
    push_interval = request.form.get("push_interval", "1.0")
    timeout = request.form.get("timeout", "1.5")
    svc.apply_config(port, baud, device_id, mode, push_interval, timeout)
    return redirect(url_for("index"))

@app.post("/values")
def set_values():
    svc.update_values(request.form)
    return redirect(url_for("index"))

@app.post("/control")
def control():
    action = request.form.get("action","")
    if action == "restart":
        svc.stop_evt.set()
        time.sleep(0.2)
        svc.stop_evt.clear()
        if not svc.is_alive():
            # 재시작
            globals()["svc"] = SerialWorker()
            globals()["svc"].start()
    return redirect(url_for("index"))

@app.get("/status")
def status():
    return jsonify(svc.get_status())

@app.post("/scan-ports")
def scan_ports():
    """포트 재스캔 및 정보 반환"""
    svc.port_manager.scan_ports()
    port_info = svc.port_manager.get_port_display_info()
    return jsonify({
        "success": True,
        "ports": port_info,
        "available_count": len([p for p in port_info if p['available']]),
        "recommended_port": next((p['value'] for p in port_info if p.get('recommended')), None)
    })

@app.post("/auto-select-port")
def auto_select_port():
    """자동으로 가장 적합한 포트 선택"""
    auto_port = svc.port_manager.auto_detect_best_port()
    if auto_port:
        # 선택된 포트를 현재 설정에 적용
        with svc.lock:
            svc.port = auto_port
        return jsonify({
            "success": True, 
            "selected_port": auto_port,
            "message": f"포트 {auto_port}가 자동 선택되었습니다."
        })
    else:
        return jsonify({
            "success": False, 
            "message": "사용 가능한 포트를 찾을 수 없습니다."
        })

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
