import copy
import json
import unittest
from pathlib import Path

from examples.generate_briefs import generate

try:
    from jsonschema import Draft202012Validator
except ImportError:
    Draft202012Validator = None

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "agent_commons/brief-v1.schema.json"
EXAMPLES = ROOT / "examples/briefs"


class TestBriefExamples(unittest.TestCase):
    def test_examples_match_disposable_boards(self):
        examples = generate()
        self.assertEqual({path.stem for path in EXAMPLES.glob("*.json")}, set(examples))
        for name, generated in examples.items():
            with self.subTest(name=name):
                saved = json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))
                self.assertEqual(saved, generated)
                self.assertNotIn("PRIVATE PROPOSAL", json.dumps(saved))
                self.assertNotIn("PRIVATE RISK", json.dumps(saved))
        empty = examples["empty"]
        self.assertIsNone(empty["repository"]["head"])
        self.assertIsNone(empty["focus"])
        self.assertEqual(empty["assigned"], [])
        self.assertEqual(examples["handover"]["focus"]["owner"], "blue")
        self.assertEqual(examples["handover"]["handovers"][0]["sender"], "red")
        invitation = examples["invitation"]["inbox"][0]
        self.assertEqual(set(invitation), {"id", "idea", "stage", "waiting_for"})
        self.assertEqual(invitation["waiting_for"], ["blue"])


@unittest.skipIf(
    Draft202012Validator is None, "Install jsonschema to validate the brief schema"
)
class TestBriefSchema(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(cls.schema)
        cls.validator = Draft202012Validator(cls.schema)
        cls.examples = generate()

    def test_generated_and_saved_examples_validate(self):
        self.assertEqual(self.schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        for name, example in self.examples.items():
            with self.subTest(name=name):
                self.validator.validate(example)
                self.validator.validate(json.loads((EXAMPLES / f"{name}.json").read_text()))

    def test_invalid_shapes_are_rejected(self):
        cases = [
            ("empty", ["schema"], "agent-commons/brief-v2"),
            ("empty", ["repository", "head"], 12),
            ("empty", ["agent", "skills"], "csv"),
            ("empty", ["focus"], {}),
            ("handover", ["focus", "state"], "unknown"),
            ("handover", ["handovers", 0, "task"], "1"),
            ("handover", ["memory", 0, "revision"], 0),
            ("handover", ["checks", 0, "revision"], None),
            ("invitation", ["inbox", 0, "waiting_for"], "blue"),
        ]
        for name, path, value in cases:
            with self.subTest(path=path):
                example = copy.deepcopy(self.examples[name])
                target = example
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                self.assertFalse(self.validator.is_valid(example))
        for key in self.examples["empty"]:
            example = copy.deepcopy(self.examples["empty"])
            del example[key]
            with self.subTest(missing=key):
                self.assertFalse(self.validator.is_valid(example))

    def test_additive_fields_are_accepted(self):
        def extend(value):
            if isinstance(value, dict):
                for child in list(value.values()):
                    extend(child)
                value["future_field"] = {"new": True}
            elif isinstance(value, list):
                for child in value:
                    extend(child)

        for example in self.examples.values():
            extended = copy.deepcopy(example)
            extend(extended)
            self.validator.validate(extended)
