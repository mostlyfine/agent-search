from pathlib import Path


def load_instruction(default_text: str, instruction_path: str | None) -> str:
    if instruction_path is None:
        return default_text
    path = Path(instruction_path)
    if not path.is_file():
        raise FileNotFoundError(f"instruction file not found: {instruction_path}")
    return path.read_text(encoding="utf-8")
