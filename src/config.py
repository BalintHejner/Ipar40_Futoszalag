import os

MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_KEEPALIVE = int(os.getenv("MQTT_KEEPALIVE", "60"))
SIMULATION_INTERVAL = float(os.getenv("SIMULATION_INTERVAL", "0.8"))
MAX_PRODUCTS = int(os.getenv("MAX_PRODUCTS", "100"))
RANDOM_SEED = os.getenv("RANDOM_SEED", "42")
ACTUATOR_SEED = int(os.getenv("ACTUATOR_SEED", "7"))

TOPIC_SENSOR = "factory/conveyor/sensor"
TOPIC_DECISION = "factory/conveyor/decision"
TOPIC_ACTUATOR = "factory/conveyor/actuator"
TOPIC_VERIFICATION = "factory/conveyor/verification"
TOPIC_STATUS = "factory/conveyor/status"
TOPIC_METRICS = "factory/conveyor/metrics"
