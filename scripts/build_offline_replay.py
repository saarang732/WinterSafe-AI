"""Generate browser replay snapshots from the actual Python decision engine."""
import json
from pathlib import Path
from backend.replay import REPLAY, TIMETABLE, replay_replacement

def main():
    variants = {}
    for service in TIMETABLE["onward_services"]:
        for pace in ("standard", "extra_time"):
            payload = {**REPLAY["trip_input"], "onward_run_id": service["run_id"], "transfer_preference": pace, "mode": "replay"}
            variants[f'{service["run_id"]}/{pace}'] = [
                replay_replacement("trip_offline", i, payload)[0]
                for i in range(len(REPLAY["checkpoints"]))
            ]
    path = Path(__file__).resolve().parents[1] / "web/src/data/offline-replay.json"
    path.write_text(json.dumps(variants, indent=2) + "\n")

if __name__ == "__main__":
    main()
