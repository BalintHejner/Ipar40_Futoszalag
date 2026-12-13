import json
from collections import deque
from threading import Condition

import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation

from .config import TOPIC_SENSOR, TOPIC_DECISION, TOPIC_VERIFICATION, TOPIC_METRICS


class LiveDashboard:
    def __init__(self, client):
        self.client = client
        self.client.on_message = self.on_message
        self.changed = Condition()
        self.live_count = 0
        self.events = deque(maxlen=30)
        self.metrics = dict(processed=0, accepted=0, rejected=0, sensor_faults=0,
                            verified=0, verification_errors=0)

    def start(self):
        self.client.subscribe([(t, 0) for t in (TOPIC_SENSOR, TOPIC_DECISION, TOPIC_VERIFICATION, TOPIC_METRICS)])

    def on_message(self, client, userdata, msg):
        try:
            data = json.loads(msg.payload)
        except (ValueError, UnicodeError):
            return
        if not isinstance(data, dict):
            return
        with self.changed:
            if msg.topic == TOPIC_METRICS:
                self.metrics.update(data)
                if not msg.retain:
                    self.live_count = data["verified"]
                self.changed.notify_all()
            else:
                self.events.appendleft((msg.topic, data))

    def wait_for_count(self, count):
        with self.changed:
            return self.changed.wait_for(lambda: self.live_count >= count, timeout=8)

    def draw(self, axes):
        with self.changed:
            metrics = self.metrics.copy()
            events = list(self.events)[:9]
        bars, log = axes
        bars.clear()
        labels = ["Elfogadott", "Selejt", "Szenzorhiba", "Aktorhiba"]
        counts = [metrics[key] for key in ("accepted", "rejected", "sensor_faults", "verification_errors")]
        series = bars.barh(labels, counts, color=["#306861", "#835940", "#887029", "#904753"])
        bars.invert_yaxis()
        bars.set_xlim(0, max(1, max(counts)) * 1.17)
        bars.bar_label(series, padding=4)
        bars.set_xlabel("Darabszám")
        bars.set_title(f"Minősítve: {metrics['processed']}  ·  Visszaigazolva: {metrics['verified']}")
        log.clear()
        log.axis("off")
        log.set_title("Legutóbbi események")
        lines = []
        for topic, data in events:
            if topic == TOPIC_VERIFICATION:
                detail = "Terelés rendben" if data.get("success") else "Hibás terelés"
            elif topic == TOPIC_DECISION:
                detail = "Elfogadva" if data.get("decision") == "ACCEPT" else "Selejtezve"
            else:
                detail = "mérés · " + str(data.get("color", "–"))
            lines.append(f"{data.get('product_id', '–')}   {detail}")
        log.text(0.02, 0.94, "\n".join(lines) or "Várakozás a mérésekre…",
                 va="top", transform=log.transAxes, linespacing=1.45)

    def figure(self):
        fig, axes = plt.subplots(1, 2, figsize=(9.4, 4), layout="constrained")
        fig.suptitle("Futószalagos válogatórendszer")
        self.draw(axes)
        return fig, axes

    def snapshot(self, path):
        fig, _ = self.figure()
        fig.savefig(path, dpi=185)
        plt.close(fig)

    def show(self):
        fig, axes = self.figure()
        animation = FuncAnimation(fig, lambda _: self.draw(axes), interval=500, cache_frame_data=False)
        plt.show()
        if animation.event_source is not None:
            animation.event_source.stop()
