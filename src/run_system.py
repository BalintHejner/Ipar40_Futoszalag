import argparse
import threading
from contextlib import ExitStack

from .config import MQTT_HOST, MQTT_PORT, MQTT_KEEPALIVE, MAX_PRODUCTS
from .diverter import Diverter
from .mqtt_connection import connected, make_client
from .quality_control import QualityControl
from .simulator import ConveyorSimulator
from .visualization import LiveDashboard


def main():
    parser = argparse.ArgumentParser(description="Futószalag szimuláció élő műszerfallal.")
    parser.add_argument("--external-diverter", action="store_true", help="Külön indított MQTT-terelő használata")
    args = parser.parse_args()
    qc = QualityControl(make_client("cps-quality-control"))
    dashboard = LiveDashboard(make_client("cps-python-dashboard"))
    simulator = ConveyorSimulator(make_client("cps-simulator"), MAX_PRODUCTS)
    with ExitStack() as stack:
        if not args.external_diverter:
            diverter = Diverter(make_client("cps-diverter"))
            stack.enter_context(connected(diverter.client, MQTT_HOST, MQTT_PORT, MQTT_KEEPALIVE, diverter.start))
        for component, subscribe in ((qc, qc.start), (dashboard, dashboard.start), (simulator, None)):
            stack.enter_context(connected(component.client, MQTT_HOST, MQTT_PORT, MQTT_KEEPALIVE, subscribe))
        worker = threading.Thread(target=simulator.run, daemon=True)
        worker.start()
        dashboard.show()
        worker.join()
        if not dashboard.wait_for_count(MAX_PRODUCTS):
            raise TimeoutError("A számlálók nincsenek itt.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Megállítás...")
    except OSError as exc:
        raise SystemExit(f"MQTT-hiba ({MQTT_HOST}:{MQTT_PORT}): {exc}")
