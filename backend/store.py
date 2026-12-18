from __future__ import annotations

import os
from copy import deepcopy
from datetime import datetime
from typing import Any


def parse_epoch_ms(value: str) -> int:
    return int(datetime.fromisoformat(value).timestamp() * 1000)


class MemoryStore:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict[str, Any]] = {}

    def put(self, item: dict[str, Any]) -> None:
        self.items[(item["pk"], item["sk"])] = deepcopy(item)

    def get(self, pk: str, sk: str) -> dict[str, Any] | None:
        item = self.items.get((pk, sk))
        return deepcopy(item) if item else None

    def delete_prefix(self, pk: str, prefix: str) -> None:
        for key in list(self.items):
            if key[0] == pk and key[1].startswith(prefix):
                del self.items[key]

    def list_prefix(self, pk: str, prefix: str) -> list[dict[str, Any]]:
        return [
            deepcopy(item)
            for (item_pk, item_sk), item in self.items.items()
            if item_pk == pk and item_sk.startswith(prefix)
        ]

    def list_operator_replays(self) -> list[dict[str, Any]]:
        return [
            deepcopy(item)
            for item in self.items.values()
            if item.get("sk") == "META" and item.get("mode") == "operator_replay"
        ]

    def put_snapshot(self, trip_id: str, observation: dict[str, Any]) -> None:
        epoch_ms = parse_epoch_ms(observation["observed_at"])
        self.put({
            "pk": f"TRIP#{trip_id}",
            "sk": f"SNAP#{observation['run_id']}#{observation['stop_id']}",
            "observed_at": observation["observed_at"],
            "observed_at_epoch_ms": epoch_ms,
            "observation": observation,
        })

    def get_snapshot(self, trip_id: str, run_id: str, stop_id: str) -> dict[str, Any] | None:
        return self.get(f"TRIP#{trip_id}", f"SNAP#{run_id}#{stop_id}")

    def put_snapshot_conditional(self, trip_id: str, observation: dict[str, Any]) -> bool:
        existing = self.get_snapshot(trip_id, observation["run_id"], observation["stop_id"])
        epoch_ms = parse_epoch_ms(observation["observed_at"])
        if existing and existing["observed_at_epoch_ms"] >= epoch_ms:
            return False
        self.put_snapshot(trip_id, observation)
        return True

    def put_trip(self, trip: dict[str, Any]) -> None:
        self.put({"pk": f"TRIP#{trip['trip_id']}", "sk": "META", **deepcopy(trip)})

    def put_decision(self, trip_id: str, decision: dict[str, Any], replay_state: dict[str, Any]) -> None:
        self.put({
            "pk": f"TRIP#{trip_id}",
            "sk": "DECISION",
            "decision": deepcopy(decision),
            "replay_state": deepcopy(replay_state),
        })

    def get_decision(self, trip_id: str) -> dict[str, Any] | None:
        item = self.get(f"TRIP#{trip_id}", "DECISION")
        return item.get("decision") if item else None

    def claim_alert(self, trip_id: str, episode_id: str, trigger_type: str,
                    transition_seq: int, event_id: str) -> bool:
        key = (f"TRIP#{trip_id}", f"ALERT#{episode_id}#{trigger_type}#{transition_seq}")
        if key in self.items:
            return False
        self.put({
            "pk": key[0],
            "sk": key[1],
            "delivery_state": "claimed",
            "event_id": event_id,
        })
        return True

    def update_delivery_state(self, trip_id: str, episode_id: str, trigger_type: str,
                              transition_seq: int, state: str, sns_message_id: str | None = None) -> None:
        item = self.get(f"TRIP#{trip_id}", f"ALERT#{episode_id}#{trigger_type}#{transition_seq}")
        if not item:
            return
        item["delivery_state"] = state
        if sns_message_id:
            item["sns_message_id"] = sns_message_id
        self.put(item)


class DynamoStore:
    def __init__(self) -> None:
        import boto3

        self.table_name = os.environ["TABLE_NAME"]
        self.table = boto3.resource("dynamodb").Table(self.table_name)

    def put(self, item: dict[str, Any]) -> None:
        self.table.put_item(Item=item)

    def get(self, pk: str, sk: str) -> dict[str, Any] | None:
        response = self.table.get_item(
    Key={"pk": pk, "sk": sk},
    ConsistentRead=True,
)
        return response.get("Item")

    def put_trip(self, trip: dict[str, Any]) -> None:
        item = {**trip, "pk": f"TRIP#{trip['trip_id']}", "sk": "META",
                "gsi1pk": "MODE#operator_replay" if trip["mode"] == "operator_replay" else f"MODE#{trip['mode']}",
                "gsi1sk": f"TRIP#{trip['trip_id']}"}
        self.put(item)

    def put_snapshot(self, trip_id: str, observation: dict[str, Any]) -> None:
        epoch_ms = parse_epoch_ms(observation["observed_at"])
        item = {
            "pk": f"TRIP#{trip_id}",
            "sk": f"SNAP#{observation['run_id']}#{observation['stop_id']}",
            "observed_at": observation["observed_at"],
            "observed_at_epoch_ms": epoch_ms,
            "observation": observation,
        }
        self.put(item)

    def put_snapshot_conditional(self, trip_id: str, observation: dict[str, Any]) -> bool:
        epoch_ms = parse_epoch_ms(observation["observed_at"])
        item = {
            "pk": f"TRIP#{trip_id}",
            "sk": f"SNAP#{observation['run_id']}#{observation['stop_id']}",
            "observed_at": observation["observed_at"],
            "observed_at_epoch_ms": epoch_ms,
            "observation": observation,
        }
        try:
            self.table.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(sk) OR observed_at_epoch_ms < :new_epoch_ms",
                ExpressionAttributeValues={":new_epoch_ms": epoch_ms},
            )
            return True
        except Exception as exc:
            from botocore.exceptions import ClientError
            if isinstance(exc, ClientError) and exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    def get_snapshot(self, trip_id: str, run_id: str, stop_id: str) -> dict[str, Any] | None:
        return self.get(f"TRIP#{trip_id}", f"SNAP#{run_id}#{stop_id}")

    def put_decision(self, trip_id: str, decision: dict[str, Any], replay_state: dict[str, Any]) -> None:
        self.put({
            "pk": f"TRIP#{trip_id}",
            "sk": "DECISION",
            "decision": decision,
            "replay_state": replay_state,
        })

    def get_decision(self, trip_id: str) -> dict[str, Any] | None:
        item = self.get(f"TRIP#{trip_id}", "DECISION")
        return item.get("decision") if item else None

    def list_operator_replays(self) -> list[dict[str, Any]]:
        response = self.table.query(
            IndexName="ModeIndex",
            KeyConditionExpression="#gsi1pk = :mode",
            ExpressionAttributeNames={"#gsi1pk": "gsi1pk"},
            ExpressionAttributeValues={":mode": "MODE#operator_replay"},
        )
        return response.get("Items", [])

    def claim_alert(self, trip_id: str, episode_id: str, trigger_type: str,
                    transition_seq: int, event_id: str) -> bool:
        item = {
            "pk": f"TRIP#{trip_id}",
            "sk": f"ALERT#{episode_id}#{trigger_type}#{transition_seq}",
            "delivery_state": "claimed",
            "event_id": event_id,
        }
        try:
            self.table.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(sk)",
            )
            return True
        except Exception as exc:
            from botocore.exceptions import ClientError
            if isinstance(exc, ClientError) and exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    def update_delivery_state(self, trip_id: str, episode_id: str, trigger_type: str,
                              transition_seq: int, state: str, sns_message_id: str | None = None) -> None:
        key = {
            "pk": f"TRIP#{trip_id}",
            "sk": f"ALERT#{episode_id}#{trigger_type}#{transition_seq}",
        }
        update = "SET delivery_state = :state"
        values: dict[str, Any] = {":state": state}
        if sns_message_id:
            update += ", sns_message_id = :message_id"
            values[":message_id"] = sns_message_id
        self.table.update_item(
            Key=key,
            UpdateExpression=update,
            ExpressionAttributeValues=values,
        )
