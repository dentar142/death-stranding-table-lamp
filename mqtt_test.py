"""
MQTT end-to-end test for DSLamp-FFFE14
- Subscribes to state topic, prints any retained/live messages
- Publishes a sequence of commands and waits for state echo
Usage:
  python mqtt_test.py            # full test (sub + cmd sequence)
  python mqtt_test.py watch      # subscribe-only, indefinite
"""
import sys, time, json
import paho.mqtt.client as mqtt

BROKER = "broker.hivemq.com"
PORT = 1883
SUFFIX = "FFFE14"
TOPIC_CMD = f"lamp/{SUFFIX}/cmd"
TOPIC_STATE = f"lamp/{SUFFIX}/state"
CLIENT_ID = f"dslamp-tester-{int(time.time())}"

received = []

def on_connect(c, u, f, rc, props=None):
    print(f"[mqtt] connected rc={rc}, sub {TOPIC_STATE}")
    c.subscribe(TOPIC_STATE, qos=0)

def on_message(c, u, msg):
    try:
        payload = msg.payload.decode("utf-8", errors="replace")
    except Exception:
        payload = repr(msg.payload)
    retain = " (RETAIN)" if msg.retain else ""
    print(f"[state{retain}] {payload}")
    try:
        received.append(json.loads(payload))
    except Exception:
        received.append({"_raw": payload})

def wait_state(client, timeout=8, predicate=None):
    """Wait up to `timeout`s for a state matching `predicate`. Returns matched or None."""
    deadline = time.time() + timeout
    start_idx = len(received)
    while time.time() < deadline:
        client.loop(timeout=0.2)
        for s in received[start_idx:]:
            if predicate is None or predicate(s):
                return s
        time.sleep(0.05)
    return None

def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "test"
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=CLIENT_ID)
    client.on_connect = on_connect
    client.on_message = on_message
    print(f"[mqtt] connecting {BROKER}:{PORT} ...")
    client.connect(BROKER, PORT, keepalive=30)

    # Pump for retained state (and any live messages)
    print("[mqtt] waiting 3s for retained state ...")
    t0 = time.time()
    while time.time() - t0 < 3:
        client.loop(timeout=0.2)

    if mode == "watch":
        print("[mqtt] watch mode — Ctrl+C to exit")
        try:
            while True:
                client.loop(timeout=1.0)
        except KeyboardInterrupt:
            pass
        client.disconnect()
        return

    # Quick verdict on whether the device is currently online
    online = any(s.get("online") and s.get("name") == f"DSLamp-{SUFFIX}" for s in received)
    if not online:
        print("[verdict] No live/retained ONLINE state seen.")
        print("          Board likely not connected to MQTT yet. Cmd test may still succeed if it comes online soon.")
    else:
        print(f"[verdict] Device appears ONLINE. retained state count={len(received)}")

    # Command sequence
    sequence = [
        {"power": True, "effect": "static", "color": [0, 255, 0], "brightness": 0.3},
        {"effect": "breath", "color": [255, 255, 255]},
        {"effect": "rainbow_chase"},
        {"power": False},
    ]
    for i, cmd in enumerate(sequence, 1):
        print(f"\n[pub {i}/{len(sequence)}] {TOPIC_CMD} <- {json.dumps(cmd)}")
        info = client.publish(TOPIC_CMD, json.dumps(cmd), qos=0)
        info.wait_for_publish(timeout=5)
        # Expect a state echo within a few seconds
        def matches(s, c=cmd):
            for k, v in c.items():
                if s.get(k) != v:
                    return False
            return True
        echo = wait_state(client, timeout=6, predicate=matches)
        if echo:
            print(f"[ok] state echo confirmed: power={echo.get('power')} eff={echo.get('effect')} "
                  f"color={echo.get('color')} bri={echo.get('brightness')} mqtt={echo.get('mqtt')}")
        else:
            print(f"[WARN] no matching state echo within timeout for cmd #{i}")

    print("\n[done] disconnecting")
    client.disconnect()

if __name__ == "__main__":
    main()
