import threading
from contextlib import ExitStack

from .config import ACTUATOR_SEED, MQTT_HOST, MQTT_PORT, MQTT_KEEPALIVE, MAX_PRODUCTS
from .mqtt_connection import connected, make_client
from .quality_control import QualityControl
from .simulator import ConveyorSimulator
from .visualization import LiveDashboard


def main():
    qc = QualityControl(make_client("cps-quality-control"), ACTUATOR_SEED)
    dashboard = LiveDashboard(make_client("cps-python-dashboard"))
    simulator = ConveyorSimulator(make_client("cps-simulator"), MAX_PRODUCTS)
    with ExitStack() as stack:
        for component, subscribe in ((qc, qc.start), (dashboard, dashboard.start), (simulator, None)):
            stack.enter_context(connected(component.client, MQTT_HOST, MQTT_PORT, MQTT_KEEPALIVE, subscribe))
        worker = threading.Thread(target=simulator.run, daemon=True)
        worker.start()
        dashboard.show()
        worker.join()
        if not dashboard.wait_for_count(MAX_PRODUCTS):
            raise TimeoutError("The counters are not here.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopping...")
    except OSError as exc:
        raise SystemExit(f"MQTT-error ({MQTT_HOST}:{MQTT_PORT}): {exc}")
