"""路由查表（#08 群→项目直连分流）。

群与项目的定义在 env-harness-config.yaml 平铺键（经 scripts/config.py）：
  IMNESS_GROUPS:   [{channel, id, name, project}]
  IMNESS_PROJECTS: {project_name: {path, desc?}}
匹配键＝channel + chat_id 精确命中；未命中 → None（上游按跳过处理）。
"""
from typing import Optional

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import config as _imness_config


def root() -> Path:
    """工作根（向上找 CLAUDE.md/AGENTS.md）；SKILLS_FACTORY_ROOT env 可覆盖。"""
    import os
    env = os.environ.get("SKILLS_FACTORY_ROOT")
    if env:
        return Path(env)
    cur = Path(__file__).resolve().parent
    for _ in range(8):
        if (cur / "CLAUDE.md").exists() or (cur / "AGENTS.md").exists():
            return cur
        cur = cur.parent
    raise RuntimeError("找不到项目根，请设 SKILLS_FACTORY_ROOT")


def kb_root() -> Path:
    return Path(_imness_config.kb_root())


def route_for(channel: str, chat_id: str) -> Optional[tuple[str, str, str]]:
    """查表：群 → 项目。命中返回 (project, path, desc)；未命中返回 None。

    群在表、引用的项目不在 IMNESS_PROJECTS → 视为未命中（配置错误由
    verify_config 的悬空引用校验兜住，路由链不静默猜测去向）。
    """
    for g in _imness_config.groups():
        if g.get("channel") == channel and g.get("id") == chat_id:
            project = g.get("project", "")
            proj_def = _imness_config.projects().get(project)
            if not proj_def or not proj_def.get("path"):
                return None
            return project, proj_def["path"], proj_def.get("desc", "")
    return None
