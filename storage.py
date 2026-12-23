"""Local, atomically replaced application data."""

import json
import os
from pathlib import Path

DEFAULT_HOTKEY = "Ctrl+Alt+D"
DEFAULT_BALL_HOTKEY = "Ctrl+Alt+B"


class Storage:
    def __init__(self, path=None):
        self.path = path or Path(os.environ["LOCALAPPDATA"]) / "PetalTodo" / "state.json"
        try:
            self.state = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.state = {"todos": [], "hotkey": DEFAULT_HOTKEY, "position": None}
        if not isinstance(self.state, dict):
            raise ValueError("待办数据格式有误。")
        todos = self.state.get("todos")
        if not isinstance(todos, list) or not all(isinstance(todo, str) for todo in todos):
            raise ValueError("待办列表格式有误。")

    def save(self, **changes):
        updated = self.state | changes
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as file:
            json.dump(updated, file, ensure_ascii=False, indent=2)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(self.path)
        self.state = updated
