import json
import math
import random
import time
from datetime import datetime, timezone

from .config import (TOPIC_SENSOR, TOPIC_DECISION, TOPIC_ACTUATOR,
                     TOPIC_VERIFICATION, TOPIC_METRICS)

class QualityControl:
    def __init__(self, client, actuator_seed=7):
        self.client = client
        self.stats = {
            "processed": 0, "accepted": 0, "rejected": 0,
            "sensor_faults": 0, "verified": 0, "verification_errors": 0
        }
        self.rng = random.Random(actuator_seed)
        self.processed_ids = set()

    def start(self):
        self.client.subscribe(TOPIC_SENSOR, qos=1)
        self.client.message_callback_add(TOPIC_SENSOR, self.on_sensor)

    def classify(self, p):
        size, score = p.get("size"), p.get("quality_score")
        color = p.get("color")
        if (p.get("sensor_status", "ok") != "ok" or not isinstance(color, str)
                or not color.strip() or isinstance(size, bool) or isinstance(score, bool)):
            return "REJECT", ["sensor_fault_or_missing_data"]
        try:
            size, score = float(size), float(score)
        except (ValueError, TypeError, OverflowError):
            return "REJECT", ["sensor_fault_or_missing_data"]
        if not math.isfinite(size) or not score.is_integer():
            return "REJECT", ["sensor_fault_or_missing_data"]
        reasons = []
        if not 9.0 <= size <= 11.0:
            reasons.append("size_out_of_range")
        if p["color"] not in ("blue", "green"):
            reasons.append("color_not_allowed")
        if score < 70:
            reasons.append("quality_below_threshold")
        return ("REJECT", reasons) if reasons else ("ACCEPT", [])

    def on_sensor(self, client, userdata, msg):
        received_ns = time.perf_counter_ns()
        try:
            p = json.loads(msg.payload.decode("utf-8"))
            if not isinstance(p, dict) or not isinstance(p.get("product_id"), str) or not p["product_id"].strip():
                print("[QC] Unidentifiable sensor message.")
                return
            if p["product_id"] in self.processed_ids:
                return
            decision, reasons = self.classify(p)
            elapsed_ms = round((time.perf_counter_ns() - received_ns) / 1e6, 4)
            result = {
                "product_id": p.get("product_id"),
                "decision": decision,
                "reasons": reasons,
                "processing_ms": elapsed_ms,
                "sensor_received_ns": received_ns,
                "timestamp": datetime.now(timezone.utc).isoformat()
            }
            self.stats["processed"] += 1
            if decision == "ACCEPT":
                self.stats["accepted"] += 1
                bin_name = "GOOD_BIN"
            else:
                self.stats["rejected"] += 1
                bin_name = "REJECT_BIN"
                if "sensor_fault_or_missing_data" in reasons:
                    self.stats["sensor_faults"] += 1
            self.client.publish(TOPIC_DECISION, json.dumps(result), qos=1)
            command = {"product_id": p.get("product_id"), "target_bin": bin_name,
                       "command": "DIVERT", "decision": decision}
            self.client.publish(TOPIC_ACTUATOR, json.dumps(command), qos=1)
            actual_bin = bin_name
            if self.rng.random() < 0.02:
                actual_bin = "REJECT_BIN" if bin_name == "GOOD_BIN" else "GOOD_BIN"
            verification = {
                "product_id": p.get("product_id"),
                "expected_bin": bin_name,
                "actual_bin": actual_bin,
                "success": actual_bin == bin_name,
                "timestamp": datetime.now(timezone.utc).isoformat()
            }
            self.client.publish(TOPIC_VERIFICATION, json.dumps(verification), qos=1)
            self.stats["verified"] += 1
            if not verification["success"]:
                self.stats["verification_errors"] += 1
            self.client.publish(TOPIC_METRICS, json.dumps(self.stats), qos=1, retain=True)
            self.processed_ids.add(p["product_id"])
            print(f"[QC] {p.get('product_id')} -> {decision} {reasons} | "
                  f"actuator={'OK' if verification['success'] else 'ERROR'}")
        except Exception as exc:
            print(f"[QC ERROR] {exc}")
