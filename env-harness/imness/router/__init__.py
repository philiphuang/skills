"""imness router — 文档路由链（#08 群→项目直连分流）。

两阶段:
  scan: 发现文档 → 查表分流（未命中跳过）→ 输出 AI prompt（只注入命中片段）
  finalize: AI 响应 → 入待审池（frontmatter 带 project/target 归属）

CLI: python3 products/env-harness/imness/router/route.py scan|finalize|review
"""
from .decision import Action, Decision, DocRef, DocType, RouteJudgment
from .context_loader import route_for, root
from .route import (
    PENDING_DIR, LOG_PATH,
    discover, ai_prompt, scan, finalize,
    write_pending, pending_list, review,
    accepted_list, process_accepted, mark_processed,
)

__all__ = [
    "Action", "Decision", "DocRef", "DocType", "RouteJudgment",
    "route_for", "root",
    "PENDING_DIR", "LOG_PATH",
    "discover", "ai_prompt", "scan", "finalize",
    "write_pending", "pending_list", "review",
    "accepted_list", "process_accepted", "mark_processed",
]
