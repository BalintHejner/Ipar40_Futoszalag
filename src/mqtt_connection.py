from contextlib import contextmanager
from threading import Event

import paho.mqtt.client as mqtt


def make_client(clientid):
    return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=clientid)


@contextmanager
def connected(client, host, port, keepalive=60, subscribe=None):
    ready = Event()
    errors = []

    def on_connect(client, userdata, flags, reason, properties):
        if reason.is_failure:
            errors.append(str(reason))
            ready.set()
        elif subscribe is None:
            ready.set()
        else:
            subscribe()

    def on_subscribe(client, userdata, mid, reasons, properties):
        errors.extend(str(reason) for reason in reasons if reason.is_failure)
        ready.set()

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.connect(host, port, keepalive)
    client.loop_start()
    try:
        if not ready.wait(8) or errors:
            raise ConnectionError("MQTT csatlakozási hiba: " + ", ".join(errors))
        yield client
    finally:
        client.disconnect()
        client.loop_stop()
