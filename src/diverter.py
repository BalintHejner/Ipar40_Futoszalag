import json
import random
from datetime import datetime, timezone
from threading import Event

from .config import ACTUATOR_SEED, MQTT_HOST, MQTT_KEEPALIVE, MQTT_PORT, TOPIC_ACTUATOR, TOPIC_VERIFICATION
from .mqtt_connection import connected, make_client


class Diverter:
    def __init__(self, client, seed=ACTUATOR_SEED):
        self.client = client
        self.rng = random.Random(seed)
        self.completedId = set()

    def start(self):
        self.client.message_callback_add(TOPIC_ACTUATOR, self.on_command)
        self.client.subscribe(TOPIC_ACTUATOR, qos=1)

    def on_command(self, client, userdata, msg):
        if msg.retain:
            return
        try:
            command = json.loads(msg.payload)
        except (ValueError, UnicodeError):
            return
        if not isinstance(command, dict) or command.get("command") != "DIVERT":
            return
        pid, target = command.get("product_id"), command.get("target_bin")
        if not isinstance(pid, str) or not pid.strip() or target not in ("GOOD_BIN", "REJECT_BIN"):
            return
        if pid in self.completedId:
            return
        actual = target
        if self.rng.random() < 0.02:
            actual = "REJECT_BIN" if target == "GOOD_BIN" else "GOOD_BIN"
        self.completedId.add(pid)
        feedback = dict(product_id=pid, expected_bin=target, actual_bin=actual,
                        success=actual == target, timestamp=datetime.now(timezone.utc).isoformat())
        self.client.publish(TOPIC_VERIFICATION, json.dumps(feedback), qos=1)


def main():
    diverter = Diverter(make_client("cps-diverter"))
    with connected(diverter.client, MQTT_HOST, MQTT_PORT, MQTT_KEEPALIVE, diverter.start):
        print("Terelő csatlakoztatva. Leállítás: Ctrl+C.", flush=True)
        try:
            Event().wait()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
