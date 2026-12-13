import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.config import TOPIC_ACTUATOR, TOPIC_DECISION, TOPIC_METRICS, TOPIC_VERIFICATION
from src.diverter import Diverter
from src.quality_control import QualityControl


PRODUCT = dict(product_id="P-1", size=10, color="blue", quality_score=90, sensor_status="ok")
COMMAND = dict(product_id="P-1", command="DIVERT", target_bin="GOOD_BIN", decision="ACCEPT")


def message(payload, retain=False):
    return SimpleNamespace(payload=json.dumps(payload).encode(), retain=retain)


def published(client, topic):
    return [json.loads(call.args[1]) for call in client.publish.call_args_list if call.args[0] == topic]


@pytest.mark.parametrize(("changes", "reasons"), [
    ({"size": 9, "quality_score": 70}, []),
    ({"size": 11, "color": "green"}, []),
    ({"size": 8.99}, ["size_out_of_range"]),
    ({"size": 11.01}, ["size_out_of_range"]),
    ({"quality_score": 69}, ["quality_below_threshold"]),
    ({"color": "red"}, ["color_not_allowed"]),
    ({"size": 12, "color": "red", "quality_score": 69},
     ["size_out_of_range", "color_not_allowed", "quality_below_threshold"]),
    ({"size": None}, ["sensor_fault_or_missing_data"]),
    ({"size": "hibás"}, ["sensor_fault_or_missing_data"]),
    ({"size": "NaN"}, ["sensor_fault_or_missing_data"]),
    ({"quality_score": True}, ["sensor_fault_or_missing_data"]),
    ({"quality_score": 70.5}, ["sensor_fault_or_missing_data"]),
    ({"sensor_status": "fault"}, ["sensor_fault_or_missing_data"]),
])
def test_classification(changes, reasons):
    decision = "REJECT" if reasons else "ACCEPT"
    assert QualityControl(Mock()).classify(PRODUCT | changes) == (decision, reasons)


def test_repeated_sensor_creates_one_command_and_waits_for_feedback():
    client = Mock()
    qc = QualityControl(client)
    for _ in range(2):
        qc.on_sensor(None, None, message(PRODUCT))
    assert published(client, TOPIC_ACTUATOR) == [COMMAND]
    assert len(published(client, TOPIC_DECISION)) == 1
    assert published(client, TOPIC_VERIFICATION) == []
    assert qc.stats["processed"] == 1 and qc.stats["verified"] == 0


@pytest.mark.parametrize("payload", [[], {"size": 10}, {"product_id": " "}])
def test_unidentifiable_input_emits_nothing(payload):
    client = Mock()
    QualityControl(client).on_sensor(None, None, message(payload))
    client.publish.assert_not_called()


@pytest.mark.parametrize(("seed", "actual"), [(31, "REJECT_BIN"), (7, "GOOD_BIN")])
def test_diverter_moves_once_and_repeated_feedback_counts_once(seed, actual):
    actuator_client, controller_client = Mock(), Mock()
    diverter = Diverter(actuator_client, seed)
    qc = QualityControl(controller_client)
    qc.on_sensor(None, None, message(PRODUCT))
    cmd, = published(controller_client, TOPIC_ACTUATOR)
    for _ in range(2):
        diverter.on_command(None, None, message(cmd))
    feedback, = published(actuator_client, TOPIC_VERIFICATION)
    assert feedback["actual_bin"] == actual
    assert feedback["success"] == (actual == "GOOD_BIN")
    for _ in range(2):
        qc.on_feedback(None, None, message(feedback))
    assert qc.stats["verified"] == 1
    assert qc.stats["verification_errors"] == int(actual != "GOOD_BIN")
    assert published(controller_client, TOPIC_METRICS)[-1] == qc.stats


@pytest.mark.parametrize(("changes", "retain"), [
    ({"product_id": "unknown"}, False), ({"actual_bin": "UNKNOWN"}, False),
    ({"expected_bin": "REJECT_BIN"}, False), ({"success": False}, False), ({}, True),
])
def test_invalid_feedback_does_not_close_pending_product(changes, retain):
    qc = QualityControl(Mock())
    qc.on_sensor(None, None, message(PRODUCT))
    feedback = dict(product_id="P-1", actual_bin="GOOD_BIN", expected_bin="GOOD_BIN", success=True)
    qc.on_feedback(None, None, message(feedback | changes, retain))
    assert qc.stats["verified"] == 0
    qc.on_feedback(None, None, message(feedback))
    assert qc.stats["verified"] == 1


@pytest.mark.parametrize(("changes", "retain"), [
    ({"command": "STOP"}, False), ({"target_bin": "UNKNOWN"}, False), ({}, True),
])
def test_diverter_ignores_invalid_or_retained_command(changes, retain):
    client = Mock()
    Diverter(client).on_command(None, None, message(COMMAND | changes, retain))
    client.publish.assert_not_called()
