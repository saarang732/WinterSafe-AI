from __future__ import annotations

import json
import os
import time
import uuid
from typing import Any


def _store():
    if os.environ.get("TABLE_NAME"):
        from .store import DynamoStore
        return DynamoStore()
    from .app import STORE
    return STORE


def publish_with_retry(client: Any, topic_arn: str, subject: str, message: str) -> tuple[str | None, str]:
    for attempt in range(3):
        try:
            response = client.publish(TopicArn=topic_arn, Subject=subject, Message=message)
            return response["MessageId"], "published"
        except Exception:
            if attempt < 2:
                time.sleep(1 + attempt)
                continue
            return None, "failed"
    return None, "failed"


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    store = _store()
    trips = store.list_operator_replays()
    event_id = getattr(context, "aws_request_id", None) or f"eb_{uuid.uuid4().hex}"

    topic_arn = os.environ.get("ALERT_TOPIC_ARN")
    sns = None
    if topic_arn:
        import boto3
        sns = boto3.client("sns")

    for trip in trips:
        trip_id = trip["trip_id"]
        replay_state = trip.get("replay_state") or {}
        step_index = int(replay_state.get("step_index", 0))
        if step_index >= 3:
            continue

        from .app import advance_replay
        body, error = advance_replay(trip_id, {})
        if error:
            continue

        decision = body["decision"]
        latest_alert = decision.get("latest_alert")
        delivery_state = "in_app_only"
        alert_id = None
        if latest_alert:
            alert_id = latest_alert.get("alert_id")
            episode_id = decision["alert_episode"]["episode_id"]
            trigger_type = latest_alert["trigger_type"]
            transition_seq = int(step_index + 1)

            claimed = store.claim_alert(trip_id, episode_id, trigger_type, transition_seq, event_id)
            if claimed and sns:
                message_id, delivery_state = publish_with_retry(
                    sns,
                    topic_arn,
                    latest_alert["title"],
                    f"{latest_alert['message']}\n\ntrip_id={trip_id}\nevent_id={event_id}\nalert_id={alert_id}",
                )
                store.update_delivery_state(
                    trip_id, episode_id, trigger_type, transition_seq,
                    delivery_state, message_id,
                )
            elif claimed:
                delivery_state = "uncertain"
                store.update_delivery_state(
                    trip_id, episode_id, trigger_type, transition_seq, delivery_state,
                )

        print(json.dumps({
            "event_id": event_id,
            "trip_id": trip_id,
            "replay_step": body["replay_state"]["step_index"],
            "decision_status": decision["status"],
            "recommended_backup": (
                decision["recommended_candidate"]["service_code"]
                if decision.get("recommended_candidate") else None
            ),
            "alert_id": alert_id,
            "delivery_state": delivery_state,
        }))

    return {"evaluated_trips": len(trips)}
