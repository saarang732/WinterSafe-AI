"""The browser's offline replay must stay in lock-step with the Python engine."""
import json
from pathlib import Path
from backend.replay import REPLAY, TIMETABLE, replay_replacement

def test_all_exported_variants_match_production():
    data = json.loads((Path(__file__).resolve().parents[1] / "web/src/data/offline-replay.json").read_text())
    assert len(data) == len(TIMETABLE["onward_services"]) * 2
    for key, frames in data.items():
        run_id, pace = key.split("/")
        assert len(frames) == len(REPLAY["checkpoints"])
        for i, frame in enumerate(frames):
            expected, _ = replay_replacement("trip_offline", i, {
                **REPLAY["trip_input"], "onward_run_id": run_id,
                "transfer_preference": pace, "mode": "replay",
            })
            assert frame == expected
            assert "trip_token" not in frame
