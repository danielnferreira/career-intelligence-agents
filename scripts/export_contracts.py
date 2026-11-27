import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/api/src"))

from career.domain import DOMAIN_MODELS
from career.graphql import schema
from career.models import Preferences, WorkerEvent

root = Path(__file__).resolve().parents[1] / "packages/contracts"
root.mkdir(parents=True, exist_ok=True)
(root / "schema.graphql").write_text(schema.as_str() + "\n", encoding="utf-8")
(root / "worker-event.schema.json").write_text(
    json.dumps(WorkerEvent.model_json_schema(), indent=2) + "\n", encoding="utf-8"
)
domains = root / "domains"
domains.mkdir(exist_ok=True)
for model in [*DOMAIN_MODELS, Preferences]:
    (domains / f"{model.__name__}.schema.json").write_text(
        json.dumps(model.model_json_schema(), indent=2) + "\n", encoding="utf-8"
    )
