"""The secret scan must catch planted keys and leave placeholders alone."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("secret_scan", Path(__file__).parents[1] / "secret_scan.py")
secret_scan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(secret_scan)

# built at run time so this file never contains something that looks like a key
GOOGLE = "AIza" + "B" * 35
GITHUB = "ghp_" + "a1" * 18
ASSIGNED = "LLM_API_KEY=" + "9f8e7d6c5b4a39281706"


def test_planted_keys_are_found_without_printing_them(tmp_path):
    (tmp_path / "notes.md").write_text(f"key {GOOGLE}\n{GITHUB}\n{ASSIGNED}\n")
    findings = secret_scan.scan(tmp_path)
    assert [f.split(":")[1] for f in findings] == ["1", "2", "3"]
    assert not any(GOOGLE in f or GITHUB in f for f in findings)


def test_env_files_are_skipped_but_the_example_is_checked(tmp_path):
    (tmp_path / ".env").write_text(ASSIGNED)
    (tmp_path / ".env.example").write_text(ASSIGNED)
    assert secret_scan.scan(tmp_path) == [".env.example:1: assigned credential"]


def test_placeholders_and_references_pass():
    text = "LLM_API_KEY=CHANGE_ME\nLLM_API_KEY=ollama\nAPI_KEY=${LLM_API_KEY}\napi_key_env: LLM_API_KEY\n"
    assert secret_scan.scan_text(text) == []
