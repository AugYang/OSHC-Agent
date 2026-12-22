import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from utils.config_handler import agent_conf
from utils.path_tool import get_abs_path


@dataclass(frozen=True)
class SupportContext:
    member_id: str


class ClaimStore:
    def __init__(self):
        self.connection = sqlite3.connect(":memory:", check_same_thread=False)
        seed = Path(get_abs_path(agent_conf["claims_seed_path"]))
        self.connection.executescript(seed.read_text(encoding="utf-8"))

    def lookup(self, member_id: str, claim_number: str) -> str:
        with closing(self.connection.execute(
            "SELECT status, next_step FROM claims WHERE member_id = ? AND claim_number = ?",
            (member_id, claim_number.strip().upper()),
        )) as cursor:
            record = cursor.fetchone()
        if record is None:
            return "当前演示会员下未查到该理赔。请核对编号后重试，仍查不到可联系人工客服。"
        status, next_step = record
        return f"模拟理赔状态：{status}。下一步：{next_step}"
