from pathlib import Path

from utils.config_handler import prompt_conf
from utils.path_tool import get_abs_path


def load_system_prompts() -> str:
    return Path(get_abs_path(prompt_conf["main_prompt_path"])).read_text(encoding="utf-8")
