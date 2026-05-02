import json
import shutil
import subprocess
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from openapi_tools import load_spec


FIXTURE = ROOT / "tests" / "fixtures" / "sample_openapi.yaml"


class ScriptSmokeTests(unittest.TestCase):
    def make_workspace_tempdir(self) -> Path:
        temp_root = ROOT / "tests" / ".tmp"
        temp_root.mkdir(exist_ok=True)
        path = temp_root / uuid.uuid4().hex
        path.mkdir()
        self.addCleanup(lambda: shutil.rmtree(path, ignore_errors=True))
        return path

    def run_script(self, script_name: str, spec_path: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(ROOT / script_name), str(spec_path)],
            input="1\n1\n",
            text=True,
            capture_output=True,
            cwd=ROOT,
            check=True,
        )

    def test_cli_scripts_generate_expected_files_for_yaml(self) -> None:
        temp_path = self.make_workspace_tempdir()
        spec_copy = temp_path / "sample_openapi.yaml"
        spec_copy.write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")

        self.run_script("generate_headers_md.py", spec_copy)
        self.run_script("generate_params_md.py", spec_copy)
        self.run_script("generate_response_md.py", spec_copy)
        self.run_script("generate_request_example_json.py", spec_copy)
        self.run_script("generate_response_example_json.py", spec_copy)

        headers_md = (temp_path / "sample_openapi__post__items__headers.md").read_text(encoding="utf-8")
        self.assertIn("| X-Trace-Id | string | [1] | Trace header | [1] |", headers_md)

        params_md = (temp_path / "sample_openapi__post__items__params.md").read_text(encoding="utf-8")
        self.assertIn("| limit | integer | [0-1] | Page size | [0-1] |", params_md)
        self.assertIn("| tags | array | [1-N] |  | [1-N] |", params_md)
        self.assertIn("| meta.active | boolean | [0-1] |  | [0-1] |", params_md)

        response_md = (temp_path / "sample_openapi__post__items__response.md").read_text(encoding="utf-8")
        self.assertEqual(response_md.count("| Элемент | Тип | Обязательность | Описание | Пример заполнения |"), 3)
        self.assertIn("| id | integer | [1] |  | 7 |", response_md)
        self.assertIn("| errors[].code | string | [1] |  | string |", response_md)

        request_payload = json.loads(
            (temp_path / "sample_openapi__post__items__request_example.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            request_payload,
            {"name": "item-1", "tags": ["string"], "meta": {"active": True}},
        )

        response_200 = json.loads(
            (temp_path / "sample_openapi__post__items__response_200.json").read_text(encoding="utf-8")
        )
        response_400 = json.loads(
            (temp_path / "sample_openapi__post__items__response_400.json").read_text(encoding="utf-8")
        )
        response_500 = json.loads(
            (temp_path / "sample_openapi__post__items__response_500.json").read_text(encoding="utf-8")
        )
        self.assertEqual(response_200, {"id": 7, "status": "ok"})
        self.assertEqual(response_400, {"errors": [{"code": "string"}]})
        self.assertIsNone(response_500)

    def test_load_spec_supports_json_with_bom(self) -> None:
        temp_path = self.make_workspace_tempdir()
        path = temp_path / "bom.json"
        payload = {
            "openapi": "3.0.3",
            "paths": {"/ping": {"get": {"responses": {"200": {"description": "OK"}}}}},
        }
        path.write_text("\ufeff" + json.dumps(payload), encoding="utf-8")

        spec = load_spec(str(path))
        self.assertIn("/ping", spec["paths"])


if __name__ == "__main__":
    unittest.main()
