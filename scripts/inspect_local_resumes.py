"""Private local inspection. Paths arrive through env; text is never printed."""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/api/src"))
from career.documents import validate_pdf

output = Path(os.environ["AV_PRIVATE_INSPECTION_DIR"])
output.mkdir(parents=True, exist_ok=True)
for language in ("PT", "EN"):
    source = Path(os.environ[f"AV_RESUME_{language}_PATH"])
    content = source.read_bytes()
    metadata = validate_pdf(content)
    metadata.update({"language": language, "source": str(source), "schema_version": "1.0"})
    (output / f"inspection-{language}.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "language": language,
                **{key: metadata[key] for key in ("sha256", "size", "mime_type", "page_count")},
            }
        )
    )
