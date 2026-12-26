#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_confirm_cards.py — jf-mrd-core 确认卡册校验门禁（issue #299）

校验一份确认卡册与正文（MRD/PRD）的同步关系。契约全文见：
  products/jiaofu/jf-mrd-core/references/确认卡模板.md
    「同步纪律四条」「校验清单」「双轨生成」

用法：
  python3 check_confirm_cards.py <卡册.md> --body <正文.md> [--json]
      校验卡册：CC1 卡头版本绑定 / CC2 锚点校验 / CC3 版本对账
  python3 check_confirm_cards.py <卡册旧.md> --new <卡册新.md> [--diff]
      CC4 diff 提示：两版卡册逐卡对比，变化卡逐卡列出（INFO，不阻断）
  python3 check_confirm_cards.py --extract <正文.md> [--card-type mrd|prd]
      双轨生成·脚本轨：从正文抽取稳定字段（编号/图/触发/状态/锚点），
      生成卡片骨架；判断性字段（红线/主路径/验收句/界面意图）留占位标
      注人工提炼，写到 stdout。
  python3 check_confirm_cards.py --self-test
      用内置合法/非法样例验证脚本本身

查什么（逐条对应模板「校验清单」）：

  CC1  卡头版本绑定   每卡卡头须含「由正文 vX.Y 生成」；缺＝FAIL
  CC2  锚点校验       卡的正文锚点编号 CP-xx/FR-xx 在正文文件中可定位；
                      缺＝FAIL；commit hash 缺＝WARN 回人工（hash 真伪
                      脚本不核——非 git 环境也能跑，回人工判定）
  CC3  版本对账       卡头版本 vs 正文 front-matter `version`；不等＝FAIL
  CC4  diff 提示      两版卡册逐卡对比，变化卡逐卡列出＝INFO 不阻断

退出码（对齐 check_mrd.py）：
  0  通过（CC4 的 INFO 不算失败）
  1  未通过（存在 FAIL；WARN 不算，回人工）
  2  用法错误 / 文件不存在 / 不可读

零外部依赖，纯标准库。agent 中立，不绑特定 agent 目录/配置。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

FAIL = "FAIL"
WARN = "WARN"
INFO = "INFO"

# ---------------------------------------------------------------- 通用工具

VERSION_RE = re.compile(r"v\d+(?:\.\d+)*")
# 卡头「由正文 vX.Y 生成」——认「由正文 v0.1 生成 / 由正文 v1.2 生成」
HEADER_VER_RE = re.compile(r"由正文\s*(v\d+(?:\.\d+)*)\s*生成")
# 卡片标题：`### 确认卡 CP-01 xxx（由正文 v0.1 生成）` 或 `### 确认卡 FR-05 xxx`
CARD_HEAD_RE = re.compile(r"^#{1,6}\s*确认卡\s+((?:CP|FR)-\d+)\b")
# 正文锚点行：`| 正文锚点 | CP-01 @ 2326f44 |` 或散写 `正文锚点：CP-01 @ 2326f44`
# —— 锚定「正文锚点」标签行，不扫全文（正文引用不是锚点）
ANCHOR_FIELD_RE = re.compile(
    r"正文锚点\s*[:：|=]\s*\|?\s*((?:CP|FR)-\d+)(?:\s*[＠@]\s*(\S+))?")
# commit hash（git 短 hash 形态：7-40 位十六进制）
COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$", re.I)
# 正文侧条目标题（可定位锚点）：行首（可带标题符/列表符/加粗/表格竖线/章节号）的
# CP-xx / FR-xx——「### 4.1 CP-01」、「- **BR-01**」「| BR-01 |…」都认；
# 行内引用（「追溯：BR-07」）不是条目，不命中。
BODY_ANCHOR_TPL = (r"^[ \t]*(?:[-*+][ \t]+)?(?:\*\*[ \t]*)?\|?[ \t]*"
                   r"(?:#+\s*)?(?:\d+(?:\.\d+)*\s+)?(%s)")
# 判断性字段占位（人工提炼未填＝骨架态不成卡，extract 用，check 不挡）
PLACEHOLDER_RE = re.compile(r"【人工提炼[：:][^】]*】")


def split_front_matter(text: str):
    """切出 front-matter。返回 (yaml_text, error_message)。"""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, "文件未以 `---` 开头"
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return "\n".join(lines[1:i]), None
    return None, "front-matter 未闭合"


def front_matter_version(text: str):
    """取正文 front-matter 的 `version` 字段。返回 (version, error)。"""
    block, err = split_front_matter(text)
    if err:
        return None, err
    m = re.search(r"^version:\s*(.+)$", block, re.M)
    if not m:
        return None, "正文 front-matter 缺 `version` 字段"
    return m.group(1).strip().strip("'\""), None


# ---------------------------------------------------------------- 卡册解析

def parse_cards(text: str):
    """产出 [(卡片ID, 卡头行号, 卡头标题, 卡正文)]。

    卡片边界：卡头行（`#… 确认卡 CP-xx …`）到下一张卡头或文末。
    """
    lines = text.splitlines()
    heads = [(i, l) for i, l in enumerate(lines) if CARD_HEAD_RE.match(l)]
    cards = []
    for n, (i, l) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        cid = CARD_HEAD_RE.match(l).group(1)
        cards.append((cid, i, l, "\n".join(lines[i:end])))
    return cards


def card_anchor(body: str):
    """取卡内「正文锚点」字段。返回 (编号, commit_hash_or_None, 命中)。"""
    m = ANCHOR_FIELD_RE.search(body)
    if not m:
        return None, None, False
    return m.group(1), m.group(2), True


# ---------------------------------------------------------------- 报告

class Issue:
    def __init__(self, level: str, code: str, message: str):
        self.level = level
        self.code = code
        self.message = message

    def as_dict(self) -> dict:
        return {"level": self.level, "code": self.code, "message": self.message}


class Report:
    def __init__(self):
        self.issues: list = []

    def fail(self, code: str, message: str):
        self.issues.append(Issue(FAIL, code, message))

    def warn(self, code: str, message: str):
        self.issues.append(Issue(WARN, code, message))

    def info(self, code: str, message: str):
        self.issues.append(Issue(INFO, code, message))

    @property
    def fails(self):
        return [i for i in self.issues if i.level == FAIL]

    @property
    def warns(self):
        return [i for i in self.issues if i.level == WARN]

    @property
    def infos(self):
        return [i for i in self.issues if i.level == INFO]


def render_text(report: Report, path: str, body_path=None) -> str:
    head = "检查：%s" % path
    if body_path:
        head += "（正文：%s）" % body_path
    lines = [head, ""]
    if not report.issues:
        lines.append("✅ 通过：CC1 卡头版本绑定齐、CC2 锚点可定位、CC3 版本对账一致")
        return "\n".join(lines)
    for issue in report.issues:
        lines.append("[%s] %-3s %s" % (issue.level, issue.code, issue.message))
    lines.append("")
    lines.append("结果：%d 个 FAIL，%d 个 WARN，%d 个 INFO"
                 % (len(report.fails), len(report.warns), len(report.infos)))
    return "\n".join(lines)


# ---------------------------------------------------------------- 校验主体

def _body_ids(text: str):
    """正文里可定位的 CP-xx / FR-xx 编号集合（行首锚定的条目标题）。"""
    ids = set()
    for rx_id in (r"CP-\d+", r"FR-\d+"):
        rx = re.compile(BODY_ANCHOR_TPL % rx_id)
        for line in text.splitlines():
            m = rx.match(line)
            if m:
                ids.add(m.group(1))
    return ids


def check_cards(card_text: str, body_text: str) -> Report:
    """CC1/CC2/CC3：卡头版本绑定、锚点校验、版本对账。"""
    report = Report()
    cards = parse_cards(card_text)
    if not cards:
        report.fail("CC0", "卡册里一张确认卡都没有——卡头须为"
                           " `#… 确认卡 CP-xx <流程名>（由正文 vX.Y 生成）` 形态")
        return report

    body_version, err = front_matter_version(body_text)
    if err:
        report.fail("CC3", "版本对账无从做起：%s（CC3 需正文 front-matter `version`）"
                     % err)

    body_ids = _body_ids(body_text)

    for cid, line_no, head, body in cards:
        # CC1 卡头版本绑定
        m = HEADER_VER_RE.search(head)
        if not m:
            report.fail("CC1", "%s 卡头缺「由正文 vX.Y 生成」（第 %d 行）——"
                                "卡头版本绑定缺失，卡册失效" % (cid, line_no + 1))
            card_version = None
        else:
            card_version = m.group(1)

        # CC2 锚点校验
        anchor_id, commit, hit = card_anchor(body)
        if not hit:
            report.fail("CC2", "%s 缺「正文锚点」字段（应为 `| 正文锚点 | CP-xx @ "
                               "<commit hash> |` 形态）" % cid)
        else:
            if anchor_id != cid:
                report.fail("CC2", "%s 卡内正文锚点编号 %s 与卡头编号不一致"
                                   % (cid, anchor_id))
            if anchor_id not in body_ids:
                report.fail("CC2", "%s 的正文锚点编号 %s 在正文中定位不到——"
                                   "锚点必须指向正文实际存在的条目" % (cid, anchor_id))
            if not commit:
                report.warn("CC2", "%s 锚点缺 commit hash——回人工：核对生成时"
                                   "正文所在 commit（锚点规范：编号 @ 短 hash）" % cid)
            elif not COMMIT_RE.match(commit.strip("（）() ")):
                report.warn("CC2", "%s 锚点 commit hash 形态可疑（`%s`）——"
                                   "回人工核对" % (cid, commit))

        # CC3 版本对账
        if card_version and body_version:
            if card_version != body_version:
                report.fail("CC3", "%s 卡头版本 %s ≠ 正文版本 %s——正文变更未"
                                   "重生成，卡标失效（先回写正文再重生成）"
                                   % (cid, card_version, body_version))

    return report


def diff_cards(old_text: str, new_text: str) -> Report:
    """CC4：两版卡册逐卡对比，变化卡逐卡列出（INFO，不阻断）。"""
    report = Report()
    old_cards = {cid: body for cid, _, _, body in parse_cards(old_text)}
    new_cards = {cid: body for cid, _, _, body in parse_cards(new_text)}

    for cid in sorted(old_cards.keys() - new_cards.keys()):
        report.info("CC4", "%s 在新版卡册中已消失" % cid)
    for cid in sorted(new_cards.keys() - old_cards.keys()):
        report.info("CC4", "%s 是新增卡" % cid)
    for cid in sorted(old_cards.keys() & new_cards.keys()):
        if old_cards[cid] != new_cards[cid]:
            report.info("CC4", "%s 内容有变化（逐卡 diff 交人工过目）" % cid)
    if not report.issues:
        report.info("CC4", "两版卡册逐卡一致，无变化卡")
    return report


# ---------------------------------------------------------------- 抽取（双轨生成·脚本轨）

def _extract_status(text: str):
    """取正文 front-matter `status`（有则带回，无则空串）。"""
    block, _ = split_front_matter(text)
    if block is None:
        return ""
    m = re.search(r"^status:\s*(.+)$", block, re.M)
    return m.group(1).strip().strip("'\"") if m else ""


def _extract_cp_sections(text: str):
    """从 MRD 正文抽 CP 小节。产出 [(CP编号, 标题, 小节正文)]。"""
    lines = text.splitlines()
    rx = re.compile(r"^#{1,6}\s+(?:\d+(?:\.\d+)*\s+)?(CP-\d+)\s*(.*)$")
    out = []
    heads = [(i, rx.match(l)) for i, l in enumerate(lines)]
    heads = [(i, m) for i, m in heads if m]
    for n, (i, m) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        # 小节正文到下一条 CP 标题；首个子级标题（UC）即触发条件的取材面
        out.append((m.group(1), m.group(2).strip(),
                    "\n".join(lines[i + 1:end])))
    return out


def _extract_fr_entries(text: str):
    """从 PRD 正文抽 FR 条目。产出 [(FR编号, 条目正文)]。

    FR 条目锚定：行首（可带列表符/加粗/表格竖线）的 FR-xx。
    """
    rx = re.compile(BODY_ANCHOR_TPL % r"FR-\d+")
    lines = text.splitlines()
    anchors = [i for i, l in enumerate(lines) if rx.match(l)]
    out = []
    for n, i in enumerate(anchors):
        end = anchors[n + 1] if n + 1 < len(anchors) else min(len(lines), i + 60)
        out.append((rx.match(lines[i]).group(1), "\n".join(lines[i:end])))
    return out


def extract_skeleton(body_text: str, card_type: str, commit_hint: str = "") -> str:
    """双轨生成·脚本轨：从正文抽取稳定字段，生成卡片骨架。

    稳定字段（脚本轨）：编号 / 图 / 触发 / 状态 / 锚点
    判断性字段（人工轨）：红线 / 主路径 / 验收句 / 界面意图——留占位标注。

    MRD 卡（每 CP 一卡）锚 CP 小节：图＝小节内首个 mermaid 块照抄；
    触发＝首个 UC 标题行（UC 小节名即「谁做什么」，一句带回）。
    PRD 卡（每 FR 一卡）锚 FR 条目：编号＋条目内文本带回（图/触发 PRD 正文
    形态自由，脚本只带原文供人工提炼，不强行裁剪）。
    """
    status = _extract_status(body_text)
    status_line = "（状态：%s）" % status if status else "（状态：【人工提炼：正文状态未标】）"
    blocks = []

    if card_type == "mrd":
        sections = _extract_cp_sections(body_text)
        if not sections:
            return "（正文中定位不到 CP 条目——确认正文形态后再抽取）"
        for cid, title, body in sections:
            mermaid = re.search(
                r"```mermaid\n(.*?)```", body, re.S)
            fig = ("```mermaid\n%s````" % mermaid.group(1)
                   if mermaid else "（图：【人工提炼：正文无 mermaid 块，补画或引用】）")
            uc = re.search(
                r"^#{1,6}\s+(?:\d+(?:\.\d+)*\s+)?(UC-\d+.*)$", body, re.M)
            trigger = (uc.group(1).strip() if uc
                       else "（触发：【人工提炼：首个 UC 小节名】）")
            blocks.append(
                "### 确认卡 %s %s（由正文【人工提炼：填正文版本号 vX.Y】生成）\n\n"
                "| 字段 | 内容 |\n|---|---|\n"
                "| 图 | %s |\n"
                "| 触发条件 | %s |\n"
                "| 关键分支 | 【人工提炼：分叉判定，每支一句】 |\n"
                "| 红线 | 【人工提炼：红线一行】 |\n"
                "| 正文锚点 | %s @ %s |\n"
                % (cid, title or "【人工提炼：流程名】", fig, trigger, cid,
                   commit_hint or "【人工提炼：commit hash】"))
    else:  # prd
        entries = _extract_fr_entries(body_text)
        if not entries:
            return "（正文中定位不到 FR 条目——确认正文形态后再抽取）"
        for cid, body in entries:
            summary = body.strip().splitlines()
            first = summary[0] if summary else cid
            desc = (re.sub(r"^[|*#\s>-]*|[*#]+$", "", first).strip()[:60]
                    or "【人工提炼：功能名】")
            blocks.append(
                "### 确认卡 %s %s（由正文【人工提炼：填正文版本号 vX.Y】生成）\n\n"
                "| 字段 | 内容 |\n|---|---|\n"
                "| 界面意图 | 【人工提炼：这个界面对用户要完成的事，一句话】 |\n"
                "| 交互规则 | %s |\n"
                "| 验收一句 | 【人工提炼：通过判据，一句话】 |\n"
                "| 正文锚点 | %s @ %s |\n"
                % (cid, desc,
                   "【人工提炼：关键交互约束，一至三条（取材正文原文）】",
                   cid, commit_hint or "【人工提炼：commit hash】"))
    return "%s\n\n%s\n" % ("\n".join(blocks), status_line)


# ---------------------------------------------------------------- self-test

_VALID_CARD = """# 积分-MRD 确认卡册（MRD 流程确认卡）

### 确认卡 CP-01 积分获取（由正文 v0.1 生成）

| 字段 | 内容 |
|---|---|
| 图 | ```mermaid```（照抄正文 CP 流程图） |
| 触发条件 | 会员完成任务，系统加分 |
| 关键分支 | 单日累计是否达上限 |
| 红线 | 单日加分不超 100 |
| 正文锚点 | CP-01 @ 2326f44 |
"""

_VALID_BODY = """---
title: 积分-MRD
version: v0.1
status: 待评审
---

# 积分-MRD

## 4. CP 核心流程

### 4.1 CP-01 积分获取

流程图如下。
"""


def _mutate(old: str, new: str, base: str = _VALID_CARD) -> str:
    assert old in base, "self-test 注入锚点未命中：%r" % old[:60]
    return base.replace(old, new, 1)


def _codes(report: Report):
    return ([i.code for i in report.fails],
            [i.code for i in report.warns],
            [i.code for i in report.infos])


def self_test() -> int:
    cases = []

    # 合法样例必须过（CC2 的 hash WARN 在合法样例里不该出现——hash 已给）
    cases.append(("合法卡册通过", _VALID_CARD, _VALID_BODY, [], [], []))

    # CC1 卡头版本绑定缺失
    cases.append(("卡头缺「由正文 vX.Y 生成」",
                  _mutate("（由正文 v0.1 生成）", ""), _VALID_BODY,
                  ["CC1"], [], []))

    # CC2 锚点缺失
    cases.append(("卡缺「正文锚点」字段",
                  _mutate("| 正文锚点 | CP-01 @ 2326f44 |\n", ""),
                  _VALID_BODY, ["CC2"], [], []))

    # CC2 锚点编号在正文定位不到（锚点编号与卡头也不一致——两条 CC2 都该报）
    cases.append(("锚点编号正文定位不到",
                  _mutate("| 正文锚点 | CP-01 @ 2326f44 |", "| 正文锚点 | CP-09 @ 2326f44 |"),
                  _VALID_BODY, ["CC2", "CC2"], [], []))

    # CC2 锚点编号与卡头编号不一致
    cases.append(("锚点编号与卡头编号不一致",
                  _mutate("| 正文锚点 | CP-01 @ 2326f44 |", "| 正文锚点 | CP-02 @ 2326f44 |"),
                  _VALID_BODY, ["CC2", "CC2"], [], []))

    # CC2 commit hash 缺＝WARN 回人工
    cases.append(("锚点缺 commit hash（WARN 回人工）",
                  _mutate("| 正文锚点 | CP-01 @ 2326f44 |", "| 正文锚点 | CP-01 |"),
                  _VALID_BODY, [], ["CC2"], []))

    # CC2 commit hash 形态可疑＝WARN 回人工
    cases.append(("commit hash 形态可疑（WARN 回人工）",
                  _mutate("@ 2326f44", "@ 昨天"), _VALID_BODY, [], ["CC2"], []))

    # CC3 版本对账：卡头版本 ≠ 正文版本
    cases.append(("卡头版本≠正文版本",
                  _mutate("（由正文 v0.1 生成）", "（由正文 v0.2 生成）"),
                  _VALID_BODY, ["CC3"], [], []))

    # CC3 正文缺 front-matter version（顺带 CP-01 在此正文也定位不到——两条都报）
    cases.append(("正文缺 version 字段",
                  _VALID_CARD,
                  "---\ntitle: 积分-MRD\n---\n\n# 积分-MRD\n",
                  ["CC3", "CC2"], [], []))

    # CC0 无卡
    cases.append(("卡册无卡",
                  "# 某文档\n\n没有任何卡。\n", _VALID_BODY, ["CC0"], [], []))

    # CC4 diff：变化 / 新增 / 消失
    same_02 = _VALID_CARD.replace("CP-01", "CP-02").replace("积分获取", "积分扣减")
    new_all = (_VALID_CARD + same_02
               + _VALID_CARD.replace("CP-01", "CP-03").replace("积分获取", "积分冻结"))
    old_all = (_VALID_CARD.replace("单日加分不超 100", "单日加分不超 90")
               + same_02
               + _VALID_CARD.replace("CP-01", "CP-04").replace("积分获取", "积分过期"))
    cases.append(("diff：变化+新增+消失",
                  old_all, new_all, [], [], ["CC4", "CC4", "CC4"]))

    # CC4 diff：无变化
    cases.append(("diff：两版一致", _VALID_CARD, _VALID_CARD, [], [], ["CC4"]))

    failures = []
    for name, a, b, expect_f, expect_w, expect_i in cases:
        if name.startswith("diff"):
            got_f, got_w, got_i = _codes(diff_cards(a, b))
        else:
            got_f, got_w, got_i = _codes(check_cards(a, b))
        ok = got_f == expect_f and got_w == expect_w
        if expect_i:
            ok = ok and got_i == expect_i
        if not ok:
            failures.append(
                "  ✗ %s\n      期望 FAIL %s，实得 %s\n"
                "      期望 WARN %s，实得 %s\n"
                "      期望 INFO %s，实得 %s"
                % (name, expect_f, got_f, expect_w, got_w, expect_i, got_i))
    if failures:
        print("self-test 失败 %d/%d：" % (len(failures), len(cases)))
        print("\n".join(failures))
        return 1
    n_diff = sum(1 for c in cases if c[0].startswith("diff"))
    print("self-test 通过：%d 个用例（%d diff + 1 合法 + %d 非法/边界）"
          % (len(cases), n_diff, len(cases) - n_diff - 1))
    return 0


# ---------------------------------------------------------------- CLI

def _read(path: str) -> str:
    if not os.path.isfile(path):
        print("找不到文件：%s" % os.path.abspath(path), file=sys.stderr)
        sys.exit(2)
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError as e:
        print("文件读取失败：%s" % e, file=sys.stderr)
        sys.exit(2)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="校验 jf-mrd-core 确认卡册：CC1 卡头版本绑定 / CC2 锚点校验 / "
                    "CC3 版本对账 / CC4 diff 提示；--extract 双轨生成卡片骨架")
    parser.add_argument("cards", nargs="?", help="卡册文件路径")
    parser.add_argument("--body", help="正文文件路径（CC1–CC3 校验用）")
    parser.add_argument("--new", dest="new_cards",
                        help="新版卡册路径（CC4 diff 提示：cards 为旧版）")
    parser.add_argument("--extract", metavar="BODY",
                        help="双轨生成·脚本轨：从 BODY 抽取稳定字段生成卡片骨架，写 stdout")
    parser.add_argument("--card-type", choices=["mrd", "prd"], default="mrd",
                        help="抽取的卡型：mrd＝MRD 流程确认卡（每 CP 一卡），"
                             "prd＝PRD 设计确认卡（每 FR 一卡）")
    parser.add_argument("--commit", default="",
                        help="抽取时锚点 commit hash 预填（缺省留占位）")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="输出机读 JSON 报告")
    parser.add_argument("--self-test", action="store_true",
                        help="用内置合法/非法样例验证脚本本身")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if args.extract:
        print(extract_skeleton(_read(args.extract), args.card_type, args.commit))
        return 0
    if not args.cards:
        parser.print_help()
        return 2

    card_text = _read(args.cards)

    if args.new_cards:
        # CC4 diff 模式：两版卡册对比（INFO，不阻断）
        report = diff_cards(card_text, _read(args.new_cards))
        if args.as_json:
            print(json.dumps({
                "old": os.path.abspath(args.cards),
                "new": os.path.abspath(args.new_cards),
                "changed": len(report.infos),
                "issues": [i.as_dict() for i in report.issues],
            }, ensure_ascii=False, indent=2))
        else:
            print(render_text(report, args.cards, args.new_cards))
        return 0  # CC4 永不阻断

    if not args.body:
        print("CC1–CC3 校验需要 --body <正文.md>（或用 --new 做 CC4 diff）",
              file=sys.stderr)
        return 2

    body_text = _read(args.body)
    report = check_cards(card_text, body_text)
    if args.as_json:
        print(json.dumps({
            "cards": os.path.abspath(args.cards),
            "body": os.path.abspath(args.body),
            "passed": len(report.fails) == 0,
            "failCount": len(report.fails),
            "warningCount": len(report.warns),
            "issues": [i.as_dict() for i in report.issues],
        }, ensure_ascii=False, indent=2))
    else:
        print(render_text(report, args.cards, args.body))
    return 0 if not report.fails else 1


if __name__ == "__main__":
    sys.exit(main())
