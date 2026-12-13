import json
import random
import time
from datetime import datetime, timezone

from .config import SIMULATION_INTERVAL, MAX_PRODUCTS, RANDOM_SEED, TOPIC_SENSOR, TOPIC_STATUS

COLORS = ["blue", "green", "red", "yellow"]

class ConveyorSimulator:
    def __init__(self, mqtt_client, max_products=MAX_PRODUCTS, seed=RANDOM_SEED):
        self.client = mqtt_client
        self.max_products = max_products
        self.rng = random.Random(None if seed == "" else int(seed))
        self.generated = 0

    def make_product(self):
        self.generated += 1
        size = round(self.rng.uniform(8.0, 12.0), 2)
        color = self.rng.choice(COLORS)
        quality = self.rng.randint(45, 100)
        sensor_fault = self.rng.random() < 0.04
        payload = {
            "product_id": f"P-{self.generated:04d}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "size": None if sensor_fault else size,
            "color": color,
            "quality_score": quality,
            "sensor_status": "fault" if sensor_fault else "ok",
            "conveyor_position": round(self.rng.uniform(0, 100), 1),
        }
        return payload

    def run(self):
        self.client.publish(TOPIC_STATUS, json.dumps({
            "state": "RUNNING", "max_products": self.max_products
        }), qos=1, retain=True)
        for _ in range(self.max_products):
            product = self.make_product()
            self.client.publish(TOPIC_SENSOR, json.dumps(product), qos=1)
            print(f"[SENSOR] {product['product_id']} | size={product['size']} | "
                  f"color={product['color']} | quality={product['quality_score']}")
            time.sleep(SIMULATION_INTERVAL)
        self.client.publish(TOPIC_STATUS, json.dumps({"state": "GENERATION_FINISHED"}), qos=1, retain=True)
