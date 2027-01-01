"""Run a synthetic, offline demonstration: python -m cognitive_agent."""
import tempfile
from pathlib import Path

from . import Goal, Governance, Profile, Runtime, belief_metrics


def main():
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "demo.sqlite"
        clock = lambda: 0
        runtime = Runtime(path, clock)
        profile = Profile("sample", "Sample", curiosity=.65)
        runtime.create(profile, (Goal("routine", "routine", .35),
                                 Goal("investigate", "investigate", .15, "test-claim")))
        grants = Governance(frozenset({"routine", "investigate"}), safety_clear=True,
                            privacy_clear=True, wellbeing_clear=True)
        print("Initial proposal:", runtime.propose("sample", grants)["goal_id"])
        for i in range(35):
            state = runtime.ingest("sample", {
                "id": f"test-{i}", "entity_id": "sample", "at": 0,
                "kind": "evidence", "data": {
                    "topic": "test-claim", "source": str(i), "group": str(i),
                    "supports": True, "quality": 1,
                },
            }, i)["state"]
            if i in (0, 9, 34):
                metrics = belief_metrics(state["beliefs"]["test-claim"])
                print(f"{i+1:2} independent observations | p={metrics['probability']:.3f}"
                      f" | gap={metrics['gap']:.3f}"
                      f" | proposal={runtime.propose('sample', grants)['goal_id']}")
        restarted = Runtime(path, clock)
        print("After restart:", restarted.snapshot("sample")["profile"]["name"],
              f"revision {restarted.snapshot('sample')['state']['revision']}")
        print("Without grants:", restarted.propose("sample", Governance()))


if __name__ == "__main__":
    main()
