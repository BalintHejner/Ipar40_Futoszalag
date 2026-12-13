import argparse
import csv
import json
import math
import os
import platform
import random
import shutil
import socket
import statistics
import subprocess
import tempfile
import time
from collections import Counter, defaultdict
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from threading import Event

import matplotlib

from .config import TOPIC_SENSOR, TOPIC_DECISION, TOPIC_ACTUATOR, TOPIC_VERIFICATION, TOPIC_METRICS
from .mqtt_connection import connected, make_client
from .diverter import Diverter
from .quality_control import QualityControl
from .simulator import ConveyorSimulator
from .visualization import LiveDashboard


BASE = {"size": 10, "color": "blue", "quality_score": 90, "sensor_status": "ok"}
CASES = [
    ("aktorhiba", {}, "ACCEPT", "", False),
    ("normal", {}, "ACCEPT", "", True),
    ("also_hatar", {"size": 9, "quality_score": 70}, "ACCEPT", "", True),
    ("felso_hatar", {"size": 11, "color": "green"}, "ACCEPT", "", True),
    ("merethiba", {"size": 12}, "REJECT", "size_out_of_range", True),
    ("szinhiba", {"color": "red"}, "REJECT", "color_not_allowed", True),
    ("pontszamhiba", {"quality_score": 69}, "REJECT", "quality_below_threshold", True),
    ("hianyzo_meret", {"size": None}, "REJECT", "sensor_fault_or_missing_data", True),
    ("szoveges_meret", {"size": "hibás"}, "REJECT", "sensor_fault_or_missing_data", True),
    ("hibajelzes", {"sensor_status": "fault"}, "REJECT", "sensor_fault_or_missing_data", True),
    ("nem_veges", {"size": "NaN"}, "REJECT", "sensor_fault_or_missing_data", True),
    ("hibas_ponttipus", {"quality_score": True}, "REJECT", "sensor_fault_or_missing_data", True),
    ("tort_pontszam", {"quality_score": 70.5}, "REJECT", "sensor_fault_or_missing_data", True),
]


@contextmanager
def local_broker(executable):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with tempfile.TemporaryDirectory() as work:
        config = Path(work) / "broker.conf"
        config.write_text(f"listener {port} 127.0.0.1\nallow_anonymous true\npersistence false\n", encoding="ascii")
        proc = subprocess.Popen([executable, "-c", str(config)], stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError("A bróker nem indult el.")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                        break
                except OSError:
                    time.sleep(0.05)
            else:
                raise TimeoutError("A bróker nem elérhető.")
            yield port
        finally:
            proc.terminate()
            proc.wait(timeout=8)


def cases_for_run(simulator, directed):
    if directed:
        for index, (case, patch, decision, reason, success) in enumerate(CASES, 1):
            yield dict(BASE | patch, product_id=f"T-{index:02}"), case, decision, reason, success
    else:
        for _ in range(100):
            product = simulator.make_product()
            ok = (product["size"] is not None and 9 <= product["size"] <= 11
                  and product["color"] in {"blue", "green"} and product["quality_score"] >= 70)
            yield product, "sorozat", "ACCEPT" if ok else "REJECT", None, None


def measure(port, output, label, seed, actuator_seed, interval, directed=False):
    count = len(CASES) if directed else 100
    qc = QualityControl(make_client("verify-qc"))
    diverter = Diverter(make_client("verify-diverter"), actuator_seed)
    dashboard = LiveDashboard(make_client("verify-dashboard"))
    observer, publisher = make_client("verify-observer"), make_client("verify-source")
    simulator = ConveyorSimulator(publisher, seed=seed)
    events = []
    complete = Event()
    starts, expected = {}, {}

    def record(client, userdata, msg):
        observed_ns = time.perf_counter_ns()
        if msg.retain:
            return
        payload = json.loads(msg.payload)
        events.append({"topic": msg.topic, "observed_ns": observed_ns, "payload": payload})
        if msg.topic == TOPIC_METRICS and payload["verified"] == count:
            complete.set()

    observer.on_message = record
    with ExitStack() as stack:
        for client, subscribe in ((qc.client, qc.start), (diverter.client, diverter.start),
                                  (dashboard.client, dashboard.start),
                                  (observer, lambda: observer.subscribe("factory/conveyor/#", qos=1)),
                                  (publisher, None)):
            stack.enter_context(connected(client, "127.0.0.1", port, subscribe=subscribe))
        for index, (product, case, dec, reason, success) in enumerate(cases_for_run(simulator, directed)):
            pid = product["product_id"]
            product["timestamp"] = datetime.now(timezone.utc).isoformat()
            wire = json.dumps(product)
            expected[pid] = (case, dec, reason, success)
            starts[pid] = time.perf_counter_ns()
            publisher.publish(TOPIC_SENSOR, wire, qos=1)
            if directed and index == 1:
                publisher.publish(TOPIC_SENSOR, wire, qos=1)
            time.sleep(interval)
        if not complete.wait(8) or not dashboard.wait_for_count(count):
            raise TimeoutError(f"Hiányzó adatfolyam: {label}")
        if directed:
            dashboard.snapshot(output / "muszerfal.png")

    by_product = defaultdict(lambda: defaultdict(list))
    metrics = []
    with (output / f"{label}.jsonl").open("w", encoding="utf-8") as log:
        for event in events:
            log.write(json.dumps(event, ensure_ascii=False) + "\n")
            if event["topic"] == TOPIC_METRICS:
                metrics.append(event["payload"])
            else:
                by_product[event["payload"]["product_id"]][event["topic"]].append(event)
    if set(expected) != set(by_product) or len(metrics) != 2 * count:
        raise ValueError(f"Túl sok vagy túl kevés termék: {label}")

    rows = []
    # Reconstruct the planned fault schedule without consulting any feedback messages.
    fault_schedule = random.Random(actuator_seed)
    for pid, (case, decision, reason, success) in expected.items():
        product_events = by_product[pid]
        expected_sensors = 2 if directed and case == "normal" else 1
        counts = {topic: len(entries) for topic, entries in product_events.items()}
        if counts != {TOPIC_SENSOR: expected_sensors, TOPIC_DECISION: 1, TOPIC_ACTUATOR: 1, TOPIC_VERIFICATION: 1}:
            raise ValueError(f"Message count error: {pid} {counts}")
        result = product_events[TOPIC_DECISION][0]
        command_event = product_events[TOPIC_ACTUATOR][0]
        act = command_event["payload"]
        ver = product_events[TOPIC_VERIFICATION][0]
        data, feedback = result["payload"], ver["payload"]
        target = "GOOD_BIN" if decision == "ACCEPT" else "REJECT_BIN"
        reasons = "|".join(data["reasons"])
        actual = feedback["actual_bin"]
        injected_fault = fault_schedule.random() < 0.02
        command_alarm = act["target_bin"] != target
        feedback_alarm = actual != act["target_bin"]
        passed = (decision == data["decision"] and target == act["target_bin"] == feedback["expected_bin"]
                  and act["command"] == "DIVERT" and act["decision"] == decision
                  and actual in {"GOOD_BIN", "REJECT_BIN"} and feedback["success"] == (actual == target)
                  and feedback_alarm == injected_fault
                  and (reason is None or reason == reasons) and (success is None or success == feedback["success"]))
        start = starts[pid]
        rows.append(dict(run=label, product_id=pid, case=case, expected=decision, observed=data["decision"],
                         reasons=reasons, target=target, actual=actual, verified=feedback["success"], passed=passed,
                         injected_fault=injected_fault, command_alarm=command_alarm, feedback_alarm=feedback_alarm,
                         sent_ns=start, processing_ms=data["processing_ms"],
                         command_ms=round((command_event["observed_ns"] - start) / 1e6, 4),
                         ingress_ms=round((data["sensor_received_ns"] - start) / 1e6, 4),
                         decision_ms=round((result["observed_ns"] - start) / 1e6, 4),
                         verification_ms=round((ver["observed_ns"] - start) / 1e6, 4)))
    totals = metrics[-1]
    counts = Counter(row["observed"] for row in rows)
    calculated = dict(processed=count, verified=count, accepted=counts["ACCEPT"], rejected=counts["REJECT"],
                      sensor_faults=sum(r["reasons"] == "sensor_fault_or_missing_data" for r in rows),
                      verification_errors=sum(not r["verified"] for r in rows))
    if totals != calculated or not all(row["passed"] for row in rows):
        raise ValueError(f"Eltérés a várt eredménytől: {label}")
    return rows, dict(run=label, seed=seed, actuator_seed=actuator_seed, **totals)


def describe(rows, field):
    values = sorted(r[field] for r in rows)
    return dict(mean=statistics.mean(values), median=statistics.median(values),
                p95=values[math.ceil(0.95 * len(values)) - 1], maximum=max(values))


def compare_monitors(rows, interval_s):
    results = {}
    for name in ("command_alarm", "feedback_alarm"):
        results[name] = {
            "detected": sum(r["injected_fault"] and r[name] for r in rows),
            "missed": sum(r["injected_fault"] and not r[name] for r in rows),
            "false_alarms": sum(not r["injected_fault"] and r[name] for r in rows),
        }
    delays = [{"delay": r["verification_ms"] - r["command_ms"]} for r in rows]
    return dict(products=len(rows), injected_faults=sum(r["injected_fault"] for r in rows),
                monitors=results, paired_feedback_minus_command_ms=describe(delays, "delay"),
                feedback_over_interval=sum(r["verification_ms"] > interval_s * 1000 for r in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Új eredménymappa")
    default_exe = shutil.which("mosquitto") or str(Path(os.getenv("ProgramFiles", "/usr")) / "mosquitto/mosquitto.exe")
    parser.add_argument("--broker", default=default_exe, help="Mosquitto executable")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error("Az eredménymappa már létezik. Adj meg új útvonalat.")
    output.parent.mkdir(parents=True, exist_ok=True)
    matplotlib.use("Agg")
    broker_version = subprocess.run([args.broker, "-h"], capture_output=True, text=True, check=False).stdout.splitlines()[0]
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "results"
        stage.mkdir()
        rows, runs = [], []
        with local_broker(args.broker) as port:
            for label, seed, actuator_seed in (("s42", 42, 7), ("s43", 43, 8), ("s44", 44, 9), ("teszt", 42, 31)):
                result, summary = measure(port, stage, label, seed, actuator_seed, 0.03, label == "teszt")
                rows.extend(result)
                runs.append(summary)
        with (stage / "termekek.csv").open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.DictWriter(file, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
        normal = [r for r in rows if r["case"] == "sorozat"]
        summary = dict(utc=datetime.now(timezone.utc).isoformat(), system=platform.platform(), python=platform.python_version(),
                       paho=version("paho-mqtt"), matplotlib=version("matplotlib"), broker=broker_version,
                       interval_s=0.03, runs=runs, comparison=compare_monitors(normal, 0.03),
                       timing_ms={k: describe(normal, k) for k in
                           ("processing_ms", "ingress_ms", "decision_ms", "command_ms", "verification_ms")})
        (stage / "osszesites.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        stage.rename(output)
    print(f"{len(rows)} ellenőrzött termék. Eredmények: {output}")


if __name__ == "__main__":
    main()
