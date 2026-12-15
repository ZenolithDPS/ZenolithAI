import json
import sys

sys.path.insert(0, r"D:\x141\ZenolithProjects\ZenolithAI\backend")
from app.training_curriculum import extend_curriculum
from app.training_milestones import report

result = extend_curriculum()
body = report()
ready = body["dataset_readiness"]
print(
    json.dumps(
        {
            "added": result["added"],
            "held_out_added": result["held_out_added"],
            "problem_count": len(result["problems"]),
            "problems": result["problems"][:8],
            "approved": ready["approved_training_examples"],
            "held": ready["held_out_examples"],
            "ready_for_10000": ready["ready_for_10000"],
            "held_ready": body["held_out"]["ready"],
            "version": body["preservation"]["dataset_version"],
            "checksum": ready["dataset_checksum"],
            "duplicates": body["milestones"][0]["duplicate_count"],
            "near_duplicates": body["milestones"][0]["near_duplicate_count"],
            "reviewed_percent": body["milestones"][0]["human_reviewed_percent"],
            "name": body["model_identity"],
            "training_started": body["training_started"],
        },
        indent=2,
    )
)
if result["problems"]:
    raise SystemExit(1)
