"""
Death Stranding Table Lamp - XIAO ESP32-C6 / MicroPython
- Always-on BLE GATT service (provisioning + control)
- Concurrent Wi-Fi + MQTT (when provisioned)
- 5 strips x 16 WS2812 on D0/D1/D2/D3/D4
"""
import time, json, ubinascii, machine, network, gc, os
from machine import Pin
import neopixel
import bluetooth
from micropython import const

# ============= USER CONFIG =============
NUM_LEDS = 16
PINS = (0, 1, 2, 21, 22)              # XIAO ESP32-C6: D0 D1 D2 D3 D4
DEFAULT_BRIGHTNESS = 0.3
LED_ORDER = "RGB"                      # 实测此灯带为 RGB 顺序; 可选: GRB/RGB/BGR/GBR/BRG/RBG

MQTT_BROKER = "broker.hivemq.com"
MQTT_PORT = 1883

WIFI_FILE = "wifi.json"
WIFI_TIMEOUT = 12
WIFI_RETRY = 30
MQTT_RETRY = 10
FRAME_MS = 30
# =======================================

mac = ubinascii.hexlify(machine.unique_id()).decode().upper()
SUFFIX = mac[-6:]
DEVICE_NAME = "DSLamp-" + SUFFIX
TOPIC_CMD = "lamp/" + SUFFIX + "/cmd"
TOPIC_STATE = "lamp/" + SUFFIX + "/state"
print("===", DEVICE_NAME, "===")
print("MQTT cmd  :", TOPIC_CMD)
print("MQTT state:", TOPIC_STATE)

_ORDER_MAP = {
    "RGB": (0, 1, 2, 3), "GRB": (1, 0, 2, 3), "BGR": (2, 1, 0, 3),
    "GBR": (1, 2, 0, 3), "BRG": (2, 0, 1, 3), "RBG": (0, 2, 1, 3),
}
neopixel.NeoPixel.ORDER = _ORDER_MAP[LED_ORDER]
strips = [neopixel.NeoPixel(Pin(p), NUM_LEDS) for p in PINS]
boot_btn = Pin(9, Pin.IN, Pin.PULL_UP)

lamp = {
    "power": False,
    "color": [135, 206, 235],
    "brightness": DEFAULT_BRIGHTNESS,
    "effect": "static",
    "_step": 0,
    "wifi": False,
    "mqtt": False,
}
pending = {}
ble = None
ble_conn = None
H_CMD = None
H_STATE = None
mqtt_client = None

# ============= LED =============
def _scale(rgb, b):
    return (int(rgb[0]*b), int(rgb[1]*b), int(rgb[2]*b))

def fill_all(color):
    for s in strips:
        for i in range(NUM_LEDS):
            s[i] = color
        s.write()

def wheel(pos, b=1.0):
    pos &= 255
    if pos < 85:
        rgb = (255 - pos*3, pos*3, 0)
    elif pos < 170:
        pos -= 85
        rgb = (0, 255 - pos*3, pos*3)
    else:
        pos -= 170
        rgb = (pos*3, 0, 255 - pos*3)
    return _scale(rgb, b)

def render():
    if not lamp["power"] or lamp["effect"] == "off":
        fill_all((0, 0, 0))
        return
    eff = lamp["effect"]
    b = lamp["brightness"]
    step = lamp["_step"]
    if eff == "static":
        fill_all(_scale(lamp["color"], b))
    elif eff == "rainbow_cycle":
        fill_all(wheel(step, b))
        lamp["_step"] = (step + 2) & 255
    elif eff == "rainbow_chase":
        for s in strips:
            for i in range(NUM_LEDS):
                s[i] = wheel((i*256//NUM_LEDS + step) & 255, b)
            s.write()
        lamp["_step"] = (step + 4) & 255
    elif eff == "breath":
        f = abs((step % 200) - 100) / 100.0
        fill_all(_scale(lamp["color"], b * f))
        lamp["_step"] = (step + 3) % 200

# ============= Wi-Fi =============
def load_wifi():
    try:
        with open(WIFI_FILE) as f:
            return json.load(f)
    except:
        return None

def save_wifi(ssid, password):
    with open(WIFI_FILE, "w") as f:
        json.dump({"ssid": ssid, "password": password}, f)

def clear_wifi():
    try:
        os.remove(WIFI_FILE)
    except OSError:
        pass

_WIFI_IDLE, _WIFI_CONNECTING, _WIFI_CONNECTED = 0, 1, 2
wifi_state = _WIFI_IDLE
wifi_t0 = 0  # last state change tick

def wifi_tick():
    """Non-blocking Wi-Fi state machine; call from main loop."""
    global wifi_state, wifi_t0
    wlan = network.WLAN(network.STA_IF)
    now = time.ticks_ms()

    if wifi_state == _WIFI_CONNECTING:
        if wlan.isconnected():
            wifi_state = _WIFI_CONNECTED
            wifi_t0 = now
            lamp["wifi"] = True
            print("Wi-Fi:", wlan.ifconfig())
            push_state()
        elif time.ticks_diff(now, wifi_t0) > WIFI_TIMEOUT * 1000:
            print("Wi-Fi timeout")
            try: wlan.disconnect()
            except: pass
            wifi_state = _WIFI_IDLE
            wifi_t0 = now
        return

    if wifi_state == _WIFI_CONNECTED:
        if not wlan.isconnected():
            print("Wi-Fi lost")
            wifi_state = _WIFI_IDLE
            wifi_t0 = now
            lamp["wifi"] = False
            push_state()
        return

    # _WIFI_IDLE
    if time.ticks_diff(now, wifi_t0) < WIFI_RETRY * 1000:
        return
    creds = load_wifi()
    if not creds or not creds.get("ssid"):
        wifi_t0 = now
        return
    try:
        wlan.active(True)
        print("Wi-Fi connecting:", creds["ssid"])
        wlan.connect(creds["ssid"], creds.get("password", ""))
        wifi_state = _WIFI_CONNECTING
        wifi_t0 = now
    except OSError as e:
        print("wlan.connect err:", e)
        wifi_t0 = now

def wifi_drop():
    """Force disconnect (used after Wi-Fi creds change)."""
    global wifi_state, wifi_t0
    wlan = network.WLAN(network.STA_IF)
    try:
        if wlan.isconnected():
            wlan.disconnect()
    except:
        pass
    lamp["wifi"] = False
    wifi_state = _WIFI_IDLE
    wifi_t0 = 0  # allow immediate retry on next tick

# ============= Command handler =============
def state_payload():
    return json.dumps({
        "online": True,
        "name": DEVICE_NAME,
        "power": lamp["power"],
        "color": lamp["color"],
        "brightness": lamp["brightness"],
        "effect": lamp["effect"],
        "wifi": lamp["wifi"],
        "mqtt": lamp["mqtt"],
    })

def push_state():
    payload = state_payload().encode()
    if ble and H_STATE is not None:
        try:
            ble.gatts_write(H_STATE, payload)
            if ble_conn is not None:
                ble.gatts_notify(ble_conn, H_STATE)
        except Exception as e:
            print("ble notify:", e)
    if mqtt_client and lamp["mqtt"]:
        try:
            mqtt_client.publish(TOPIC_STATE.encode(), payload, retain=True)
        except Exception as e:
            print("mqtt pub:", e)
            lamp["mqtt"] = False

def handle_cmd(cmd, source):
    print("[%s]" % source, cmd)
    if "wifi" in cmd and isinstance(cmd["wifi"], dict):
        pending["wifi"] = cmd["wifi"]
    if cmd.get("clear_wifi"):
        pending["clear_wifi"] = True
    if cmd.get("reboot"):
        pending["reboot"] = True
    if "power" in cmd:
        lamp["power"] = bool(cmd["power"])
    if "color" in cmd:
        c = cmd["color"]
        if isinstance(c, list) and len(c) == 3:
            lamp["color"] = [int(c[0]) & 255, int(c[1]) & 255, int(c[2]) & 255]
    if "brightness" in cmd:
        try:
            lamp["brightness"] = max(0.0, min(1.0, float(cmd["brightness"])))
        except:
            pass
    if "effect" in cmd:
        lamp["effect"] = str(cmd["effect"])
        lamp["_step"] = 0
        if lamp["effect"] != "off" and not lamp["power"]:
            lamp["power"] = True
    push_state()

# ============= BLE =============
_IRQ_CONNECT = const(1)
_IRQ_DISCONNECT = const(2)
_IRQ_WRITE = const(3)
_IRQ_MTU = const(21)

_FLAG_READ = const(0x0002)
_FLAG_WRITE_NR = const(0x0004)
_FLAG_WRITE = const(0x0008)
_FLAG_NOTIFY = const(0x0010)

SVC_UUID = bluetooth.UUID("4f4f4d43-4c41-4d50-0001-000000000000")
CMD_UUID = bluetooth.UUID("4f4f4d43-4c41-4d50-0001-000000000001")
STATE_UUID = bluetooth.UUID("4f4f4d43-4c41-4d50-0001-000000000002")

def adv_payload():
    p = bytearray()
    p += bytes([2, 0x01, 0x06])              # flags: LE general discoverable
    nb = DEVICE_NAME.encode()
    p += bytes([len(nb) + 1, 0x09]) + nb     # complete local name
    return p

def scan_resp():
    p = bytearray()
    u = bytes(SVC_UUID)
    p += bytes([len(u) + 1, 0x07]) + u       # complete 128-bit UUID list
    return p

def ble_irq(event, data):
    global ble_conn
    if event == _IRQ_CONNECT:
        ch, _, _ = data
        ble_conn = ch
        print("BLE central connected")
        push_state()
    elif event == _IRQ_DISCONNECT:
        ble_conn = None
        print("BLE central disconnected, re-advertising")
        try:
            ble.gap_advertise(100_000, adv_data=adv_payload(), resp_data=scan_resp())
        except Exception as e:
            print("re-adv:", e)
    elif event == _IRQ_WRITE:
        _, vh = data
        if vh == H_CMD:
            try:
                raw = ble.gatts_read(vh)
                cmd = json.loads(raw)
                handle_cmd(cmd, "ble")
            except Exception as e:
                print("ble parse:", e)
    elif event == _IRQ_MTU:
        _, mtu = data
        print("MTU =", mtu)

def setup_ble():
    global ble, H_CMD, H_STATE
    ble = bluetooth.BLE()
    ble.active(True)
    try:
        ble.config(gap_name=DEVICE_NAME, mtu=247)
    except:
        ble.config(gap_name=DEVICE_NAME)
    ble.irq(ble_irq)
    services = (
        (SVC_UUID, (
            (CMD_UUID, _FLAG_WRITE | _FLAG_WRITE_NR),
            (STATE_UUID, _FLAG_READ | _FLAG_NOTIFY),
        )),
    )
    ((H_CMD, H_STATE),) = ble.gatts_register_services(services)
    ble.gatts_set_buffer(H_CMD, 512, False)
    ble.gatts_set_buffer(H_STATE, 256, False)
    ble.gatts_write(H_STATE, state_payload().encode())
    ble.gap_advertise(100_000, adv_data=adv_payload(), resp_data=scan_resp())
    print("BLE advertising:", DEVICE_NAME)

# ============= MQTT =============
def setup_mqtt():
    global mqtt_client
    from umqtt.simple import MQTTClient
    def cb(_topic, msg):
        try:
            handle_cmd(json.loads(msg), "mqtt")
        except Exception as e:
            print("mqtt parse:", e)
    cli = MQTTClient(client_id=DEVICE_NAME, server=MQTT_BROKER,
                     port=MQTT_PORT, keepalive=60)
    cli.set_callback(cb)
    cli.set_last_will(TOPIC_STATE.encode(),
                      json.dumps({"online": False, "name": DEVICE_NAME}).encode(),
                      retain=True, qos=0)
    cli.connect()
    cli.subscribe(TOPIC_CMD.encode())
    mqtt_client = cli
    lamp["mqtt"] = True
    print("MQTT connected, sub:", TOPIC_CMD)
    push_state()

# ============= Main =============
def process_pending():
    global mqtt_client
    if "wifi" in pending:
        creds = pending.pop("wifi")
        ssid = creds.get("ssid", "").strip()
        if ssid:
            save_wifi(ssid, creds.get("password", ""))
            print("Wi-Fi creds saved:", ssid)
            if mqtt_client:
                try: mqtt_client.disconnect()
                except: pass
                mqtt_client = None
            lamp["mqtt"] = False
            wifi_drop()
            push_state()
    if pending.pop("clear_wifi", False):
        clear_wifi()
        if mqtt_client:
            try: mqtt_client.disconnect()
            except: pass
            mqtt_client = None
        lamp["mqtt"] = False
        wifi_drop()
        print("Wi-Fi cleared")
        push_state()
    if pending.pop("reboot", False):
        push_state()
        time.sleep(1)
        machine.reset()

def boot_button_held():
    if boot_btn.value() != 0:
        return False
    held = 0
    for _ in range(20):
        if boot_btn.value() == 0:
            held += 1
        time.sleep_ms(50)
    return held > 15

def main():
    if boot_button_held():
        print("BOOT held → clearing Wi-Fi")
        clear_wifi()

    setup_ble()

    last_mqtt = 0
    last_frame = 0

    while True:
        now = time.ticks_ms()

        process_pending()
        wifi_tick()

        if lamp["wifi"] and not lamp["mqtt"]:
            if time.ticks_diff(now, last_mqtt) > MQTT_RETRY * 1000:
                last_mqtt = now
                try:
                    setup_mqtt()
                except Exception as e:
                    print("mqtt setup:", e)

        if lamp["mqtt"] and mqtt_client:
            try:
                mqtt_client.check_msg()
            except Exception as e:
                print("mqtt poll:", e)
                lamp["mqtt"] = False
                try: mqtt_client.disconnect()
                except: pass

        if time.ticks_diff(now, last_frame) > FRAME_MS:
            last_frame = now
            try:
                render()
            except Exception as e:
                print("render:", e)

        time.sleep_ms(5)
        gc.collect()

try:
    main()
except KeyboardInterrupt:
    fill_all((0, 0, 0))
    print("stopped")
except Exception as e:
    print("FATAL:", e)
    time.sleep(5)
    machine.reset()
