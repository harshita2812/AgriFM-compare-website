from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TEXT_SUFFIXES = {".py", ".js", ".jsx", ".ts", ".tsx", ".css", ".md", ".json", ".csv", ".txt", ".yml", ".yaml"}


def test_source_docs_and_manifests_have_no_user_paths_or_personal_names():
    absolute_windows_path = "C:" + chr(92) + "Users" + chr(92)
    absolute_slash_path = "C:" + "/" + "Users" + "/"
    private_name = "HAR" + "SHITA"
    roots = [ROOT / name for name in ("apps", "docs", "ml", "scripts", "tests")]
    generated = {".next", ".next-build", "node_modules", "__pycache__", ".venv", "dist", "build"}
    files = [ROOT / name for name in ("README.md", "assets.lock.json")]
    for base in roots:
        files.extend(path for path in base.rglob("*") if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES and not generated.intersection(path.parts))

    violations = []
    for path in files:
        content = path.read_text(encoding="utf-8", errors="ignore")
        if absolute_windows_path.lower() in content.lower() or absolute_slash_path.lower() in content.lower():
            violations.append(f"{path.relative_to(ROOT)} contains an absolute user path")
        if private_name.lower() in content.lower():
            violations.append(f"{path.relative_to(ROOT)} contains a personal name")
    assert not violations, "\n".join(violations)
