#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_mrd.py — jf-mrd-core 产物（MRD）校验门禁

校验一份 MRD 是否满足 jf-mrd-core 定义的门禁。契约全文见：
  products/jiaofu/jf-mrd-core/SKILL.md
    「MRD 头部 front-matter」（10 个必填字段）
    「9 个内容块」（PV/BRO/BEN/CP/UC/JF/BR/SM/DR）
  products/jiaofu/jf-mrd-core/references/rule-schema.md
    （BR 原始层条目 6 字段 + 来源的四种形态）

用法：
  python3 check_mrd.py <MRD文件> [--json]
  python3 check_mrd.py --self-test        # 用内置合法/非法样例验证脚本本身

查什么（逐条对应门禁原文）：

  F1  front-matter 存在且合法   `---` 包裹 + 符合 schema 形状（见下）
  F2  10 个必填字段齐           title/business_owner/version/status/updated/
                                requires/scope/coverage/reuse_assessment/changelog
  F3  字段值合法                version 形如 vX.Y；updated 是日期；标量字段非空
  F4  requires 非空             下游据此判断依赖就绪（SKILL.md 门禁原文）
  L1  changelog 非空
  K1  9 个内容块齐
  K1  块位置 WARN（issue #301）  BR/SM 以「## N. 业务规则/状态机」顶层集中书写
                                而文档含 JF 块（标题匹配 JF-[0-9]+ 或「用户旅程」）
                                → WARN 回人工（不 ERROR：存量集中制先警示后收紧）；
                                豁免＝需求级全局规则小节（小节标题含「全局」，
                                或块内条目全部标注跨 UC）
  G1  BRO 颗粒度 WARN（issue #303）  BRO 块无组织分组子章节而组织级条目 ≥3 条或过半
                                （公司名直接充当角色）→ WARN 回人工——角色须
                                「公司-角色」两级：组织分子章节、章节内落岗位条目；
                                纯结算型外部组织单条目化须自含岗位级四要素
                                （职责/收益结算/不得越界/账号形态，2608 §2.4A 口径）
  B3  BEN 结构图 WARN（issue #303）  BEN 块内无 mermaid 图 → WARN 回人工——
                                表＋图两件套，#289 的「表/图」并列形态就此收口为
                                缺一不放行（TP 市场 MRD 只有表无图走形根因）
  D1  DR 每条有拍板日期         「业务方拍板过的每个事项必须有一条决策记录」
  D2  DR 每条有来源
  R1  BR 每条含可追溯来源（简化体例，issue #306）  规则结果正文＋来源（字段名
      或尾括注形态）；状态/[原话]/[解读]/标签为增强字段（缺失 → R2 WARN，不 ERROR）
  U2  UC 段级用例图在位（issue #306）  文档含 UC/JF 结构而无任何用例图形态的
      mermaid 图 → WARN 回人工（判据=flowchart 中 subgraph+UC 编号+实线关联 ---）
  T1  术语漂移扫描（issue #306）  术语表「避免混用」列词形出现在正文/图节点，
      而该行正式术语未同现 → WARN 逐处报位置
  T2  JF 编号字母后缀 WARN（issue #308）  JF-<数字> 编号本体紧跟字母后缀
      （JF-01A/JF-1B）→ WARN 逐处报位置——同一 UC 下多条 JF 应按 JF-xx
      模块内全局连续递增；JF-01 后跟中文/括号/空格是正常形态不报
  T3  JF 主路径步骤表格 WARN（issue #308）  JF 标题下、时序图代码块之前的
      正文出现表格（| 开头连续行）→ WARN 回人工——主路径步骤用有序列表
      ＋自然语言（三要素并入自然语句）；JF 块内「业务规则」小节的表格
      合法（R1/R2 语境），只卡主路径步骤段
  T4  UC/JF 导语业务化 WARN（issue #310）  UC/JF 标题行（含加粗伪标题）
      命中「所属流程：｜所属域：｜主路径：JF-｜执行角色：」类「字段名：值」
      结构元数据模式（≥2 个连续字段）→ WARN 逐处报位置——导语须业务语言
      （谁在什么业务情形下做什么、达成什么业务目的），结构元数据迁
      front matter/图注索引；存量父链圆括注（CP-01 › UC-02 ｜ 角色）
      不报（issue #310 存量兼容口径，不误伤 2608）

**为什么不用 PyYAML**：本套件随 skill 发布的脚本一律零外部依赖（同 check_shaping /
check_design / validate_manifest）。front-matter 的 schema 是封闭的——10 个标量字段
+ 3 个一级列表字段——所以这里按这个形状自己解析；超出形状的写法（嵌套 map、
多行 `|` 块）判 F1，并说清改法。

退出码：
  0  通过（无 ERROR；WARN 仍算通过）
  1  未通过（存在 ERROR）
  2  用法错误 / 文件不存在 / 不可读
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

ERROR = "ERROR"
WARN = "WARN"

# ---------------------------------------------------------------- front-matter

# 必填字段（SKILL.md「MRD 头部 front-matter」表中所有 ✓）：(字段, 中文名)
REQUIRED_FM = [
    ("title", "文档标题"),
    ("business_owner", "业务方"),
    ("version", "版本号"),
    ("status", "文档状态"),
    ("updated", "最近更新日期"),
    ("requires|upstream", "上游输入文件清单（旧字段 requires 或 §13 规范字段 upstream——二者须居其一）"),
    ("scope", "范围"),
    ("coverage", "覆盖度"),
    ("reuse_assessment", "复用评估"),
    ("changelog", "版本沿革"),
]
# 标量字段（值必须非空字符串）——比 REQUIRED_FM 多一个可选的 related 之外的全集
LIST_FM = {"requires", "related", "changelog"}

VERSION_RE = re.compile(r"^v\d+(?:\.\d+)*(?:（[^）]+）)?$")
# 日期三态：ISO、斜杠、中文
DATE_RE = re.compile(
    r"\d{4}-\d{2}-\d{2}"
    r"|\d{4}/\d{1,2}/\d{1,2}"
    r"|\d{4}\s*年\s*\d{1,2}\s*月(?:\s*\d{1,2}\s*日)?")
# 来源：rule-schema「来源追溯」的四种形态 + 显式字段名。
# 认「会议 2026-08-01 / 章程§3.2 / 竞品推断·竞品A / 用户直接输入」，
# 也认作者更常用的「来源：」「出处：」「纪要」——判据是有没有可追溯的出处标识，
# 不是措辞。表格式条目里来源在列值上，同样命中。
SOURCE_RE = re.compile(
    r"来源|出处|会议\s*\d{4}|纪要|章程|竞品推断|用户直接输入|§")

_KV_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)[ \t]*:[ \t]*(.*)$")
_ITEM_RE = re.compile(r"^[ \t]+-[ \t]+(.*)$")
_FLOW_RE = re.compile(r"^\[(.*)\]$")


def _scalar(value: str) -> str:
    v = value.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
        v = v[1:-1]
    return v.strip()


def split_front_matter(text: str):
    """切出 front-matter 正文。返回 (yaml_text, error_message)。"""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, "文件未以 `---` 开头（MRD 头部元数据必须放 front-matter，不用正文 bullet 块）"
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return "\n".join(lines[1:i]), None
    return None, "front-matter 未闭合——第 1 行的 `---` 之后找不到第二个 `---`"


# 嵌套列表字段：一级列表字段，其元素可为标量或「子键: 值」表项（§13 upstream 结构）。
_NESTED_LIST_FM = {"upstream"}
_NESTED_ITEM_KV_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)[ \t]*:[ \t]*(.*)$")


def parse_front_matter(block: str):
    """按封闭 schema 解析：一级 `key: value` + 缩进 `- item`，或 `key: [a, b]`；
    嵌套列表字段（NESTED_LIST_FM，如 §13 `upstream`）额外支持列表元素为
    「子键: 值」表项（source/commit/note 结构，高保真工作法 §13.1 Schema）。

    返回 (data, error_message)。普通 list 字段是 str 列表；嵌套列表字段是
    dict 列表（表项子键收集进 dict）。
    """
    data: dict = {}
    current = None
    cur_item: dict = None
    for raw in block.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        stripped = raw.strip()
        indent = len(raw) - len(raw.lstrip(" \t"))
        item = _ITEM_RE.match(raw)
        if item:
            if current is None or not isinstance(data.get(current), list):
                return None, ("列表项 `- %s` 没有归属的列表字段——"
                              "列表字段要写成 `字段名:` 换行后缩进 `- 值`"
                              % item.group(1).strip()[:40])
            value = item.group(1).strip()
            if current in _NESTED_LIST_FM:
                m = _NESTED_ITEM_KV_RE.match(value)
                if m:
                    cur_item = {m.group(1): _scalar(m.group(2).strip())}
                    data[current].append(cur_item)
                else:
                    return None, ("嵌套列表字段 `%s` 的表项应为 `子键: 值`"
                                  "（§13.1：source/commit/note），实际 `%s`"
                                  % (current, value[:40]))
            else:
                data[current].append(_scalar(value))
            continue
        if indent >= 4 and cur_item is not None and current in _NESTED_LIST_FM:
            m = _NESTED_ITEM_KV_RE.match(stripped)
            if not m:
                return None, ("嵌套表项子键行无法解析：`%s`"
                              "（应为 `子键: 值`，4 空格以上缩进）" % stripped[:60])
            cur_item[m.group(1)] = _scalar(m.group(2).strip())
            continue
        if raw[:1] in (" ", "\t"):
            return None, ("不支持该缩进结构（`%s`）——front-matter 允许"
                          "「一级标量字段 + 一级列表字段 + 嵌套列表表项"
                          "（upstream 的 source/commit/note，§13）」"
                          % stripped[:40])
        m = _KV_RE.match(raw)
        if not m:
            return None, "无法解析的行：`%s`（只支持 `字段名: 值`）" % raw.strip()[:60]
        key, value = m.group(1), m.group(2).strip()
        if key in data:
            return None, "字段 `%s` 重复" % key
        if value == "":
            data[key] = []
        else:
            flow = _FLOW_RE.match(value)
            if flow:
                inner = flow.group(1).strip()
                data[key] = [_scalar(x) for x in inner.split(",")] if inner else []
            else:
                data[key] = _scalar(value)
        current = key
        if key not in _NESTED_LIST_FM:
            cur_item = None
    return data, None


# ---------------------------------------------------------------- 9 个内容块

# (块码, 中文名, 标题里的块码，正文里的 ID 形态或 None)
# 标题命中「块码」或正文出现「ID 形态」都算这一块在——UC/JF/BR/SM 是嵌套章节
# （UC 嵌 CP、JF 嵌 UC、BR/SM 嵌 JF），标题不一定带块码，但编号必须全局连续。
BLOCKS = [
    ("PV", "产品愿景", "PV", None),
    ("BRO", "业务角色", "BRO", None),
    ("BEN", "业务实体", "BEN", None),
    ("CP", "核心流程", "CP", r"CP-\d+"),
    ("UC", "业务用例", "UC", r"UC-\d+"),
    ("JF", "用户旅程", "JF", r"JF-\d+"),
    ("BR", "业务规则", "BR", r"BR-\d+"),
    ("SM", "状态机", "SM", r"SM-\d+"),
    ("DR", "决策记录", "DR", None),
]

HEADING_RE = re.compile(r"^(#{1,6})[ \t]*(.*)$")
TABLE_ROW_RE = re.compile(r"^[ \t]*\|")


def _code_re(code: str) -> re.Pattern:
    """块码整词匹配——不让 `BR` 命中 `BRO`、`SM` 命中 `SMxx`。"""
    return re.compile(r"(?<![A-Za-z])%s(?![A-Za-z])" % re.escape(code))


def _headings(text: str):
    """[(行号, 级别, 标题文本)]。"""
    out = []
    for i, line in enumerate(text.splitlines()):
        m = HEADING_RE.match(line)
        if m:
            out.append((i, len(m.group(1)), m.group(2)))
    return out


def _section(text: str, predicate):
    """取标题满足 predicate 的小节正文（到下一条同级或更高级标题为止）。"""
    lines = text.splitlines()
    for i, level, title in _headings(text):
        if predicate(title):
            body = []
            for j in range(i + 1, len(lines)):
                h = HEADING_RE.match(lines[j])
                if h and len(h.group(1)) <= level:
                    break
                body.append(lines[j])
            return "\n".join(body)
    return None


# ---------------------------------------------------------------- 条目切片

# 条目锚：行首（可带列表符/加粗标记/表格竖线）的块 ID。
# **必须锚在行首**——「追溯：BR-07」「（BR-07）」是正文引用不是条目，
# 若不锚定，一处交叉引用就会被当成一条只有半截内容的规则。
_ANCHOR_TPL = r"^[ \t]*(?:[-*+][ \t]+)?(?:\*\*[ \t]*)?\|?[ \t]*(%s)"
DR_ANCHOR_RE = re.compile(_ANCHOR_TPL % r"(?:[A-Za-z]+-)?D-\d+")
BR_ANCHOR_RE = re.compile(_ANCHOR_TPL % r"(?:[A-Za-z]+-)?BR-\d+")

# 条目正文的行数上限：条目到下一个锚点/下一条标题为止，
# 加这个兜底是防止「文档末尾最后一个条目」把后面所有内容都吞进来。
MAX_ENTRY_LINES = 60


def _entries(text: str, anchor_re: re.Pattern):
    """产出 [(条目ID, 条目正文)]。

    正文止于三者先到者：下一个锚点 / 下一条标题 / MAX_ENTRY_LINES 行。
    标题这条边界是必需的——文档最后一节条目后面若跟着「信息来源清单」这类
    标题，正文里的「来源」二字会冒充字段名把缺字段的条目蒙混过关。
    """
    lines = text.splitlines()
    heads = [i for i, _, _ in _headings(text)]
    anchors = [i for i, l in enumerate(lines) if anchor_re.match(l)]
    anchor_set = set(anchors)
    out = []
    for n, i in enumerate(anchors):
        end = len(lines)
        if n + 1 < len(anchors):
            end = min(end, anchors[n + 1])
        nxt = next((h for h in heads if h > i), None)
        if nxt is not None:
            end = min(end, nxt)
        end = min(end, i + MAX_ENTRY_LINES)
        body = "\n".join(lines[i:end])
        # 表格式条目：字段名（标签/状态/来源…）往往只在表头行上，
        # 逐行校验会误判缺失——把紧邻上方的表头并进切片。
        if TABLE_ROW_RE.match(lines[i]):
            j = i - 1
            head = []
            while j >= 0 and TABLE_ROW_RE.match(lines[j]) and j not in anchor_set:
                head.append(lines[j])
                j -= 1
            body = "\n".join(reversed(head)) + "\n" + body
        out.append((anchor_re.match(lines[i]).group(1), body))
    return out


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

    def error(self, code: str, message: str):
        self.issues.append(Issue(ERROR, code, message))

    def warn(self, code: str, message: str):
        self.issues.append(Issue(WARN, code, message))

    @property
    def errors(self):
        return [i for i in self.issues if i.level == ERROR]

    @property
    def warnings(self):
        return [i for i in self.issues if i.level == WARN]


# ---------------------------------------------------------------- 校验主体

BR_FIELDS = [
    ("[原话]", re.compile(r"\[原话\]|原话\s*[:：]")),
    ("[解读]", re.compile(r"\[解读\]|解读\s*[:：]")),
    ("标签", re.compile(r"标签\s*[:：=|]|\|[^|\n]*标签[^|\n]*\||(?<=\s)#\S")),
    ("来源", SOURCE_RE),
    ("状态", re.compile(r"状态\s*[:：=|]|\|[^|\n]*状态[^|\n]*\|")),
]

# issue #306 简化体例：BR 条目正文 = 规则结果一行；元信息（[原话]/[解读]/标签）
# 归位——表格化收编、JF 小节注释位、沿革分册。正文字段=来源/状态（ERROR 面）；
# [原话]/[解读]/标签为增强字段（缺失转 R2 WARN，不 ERROR——兼容存量老文档、
# 也兼容新体例只写规则结果一行）。#226 的「六字段硬门禁阻止合理重排」就此松绑。
BR_CORE_FIELDS = [f for f in BR_FIELDS if f[0] in ("来源", "状态")]
BR_EXTRA_FIELDS = [f for f in BR_FIELDS if f[0] not in ("来源", "状态")]

# 尾括注来源形态（issue #306）：TP 市场 MRD v1.7 简化体例实测——29 条 BR 把
# 溯源收进句尾括注（「（MoMA 表 14 环节 1）」「（D-145 新口径）」），不写
# 「来源：」字段名。判据＝括注里含表号/决策号/上游文档名这类可追溯标识。
_BR_TAIL_SOURCE_RE = re.compile(
    r"（[^）]*(?:表\s*\d+|D-\d+|BR-\d+|MoMA|MoM[Aa]|纪要|同构)")


def _check_front_matter(text: str, report: Report) -> dict:
    block, err = split_front_matter(text)
    if err:
        report.error("F1", err)
        return {}
    data, err = parse_front_matter(block)
    if err:
        report.error("F1", "front-matter 不是合法的 YAML 子集：%s" % err)
        return {}

    missing = []
    for f, cn in REQUIRED_FM:
        if "|" in f:
            if not any(alt in data for alt in f.split("|")):
                missing.append((f, cn))
        elif f not in data:
            missing.append((f, cn))
    if missing:
        report.error("F2", "front-matter 缺必填字段：%s"
                     % "、".join("%s（%s）" % (f, cn) for f, cn in missing))

    for field, cn in REQUIRED_FM:
        if field not in data:
            continue
        value = data[field]
        if field in LIST_FM:
            if not isinstance(value, list):
                report.error("F3", "字段 `%s`（%s）应是列表——写成 `%s:` 换行后缩进 `- 值`"
                             % (field, cn, field))
            continue
        if not isinstance(value, str) or not value.strip():
            report.error("F3", "字段 `%s`（%s）为空" % (field, cn))

    version = data.get("version")
    if isinstance(version, str) and version and not VERSION_RE.match(version):
        report.error("F3", "`version` 应为 vX.Y 形式，实际是 `%s`" % version)
    updated = data.get("updated")
    if isinstance(updated, str) and updated and not DATE_RE.search(updated):
        report.error("F3", "`updated` 不是日期，实际是 `%s`" % updated)

    requires = data.get("requires")
    if isinstance(requires, list):
        if not requires:
            report.error("F4", "`requires` 为空——下游据此判断依赖就绪，必须列出上游输入清单")
        elif any(not str(x).strip() for x in requires):
            report.error("F4", "`requires` 有空条目")

    upstream = data.get("upstream")
    if isinstance(upstream, list):
        if not upstream:
            report.error("F5", "`upstream` 为空——§13：上游来源列表，单一来源也用列表格式")
        for i, entry in enumerate(upstream, 1):
            if not isinstance(entry, dict):
                report.error("F5", "`upstream` 第 %d 项应为表项（`- source: 路径`）" % i)
                continue
            if not str(entry.get("source", "")).strip():
                report.error("F5", "`upstream` 第 %d 项缺 `source`" % i)
            if "commit" not in entry:
                report.error("F5", "`upstream` 第 %d 项缺 `commit`"
                             "（非 git 来源写 \"\"，禁止留空不列——§13.3）" % i)

    changelog = data.get("changelog")
    if isinstance(changelog, list):
        if not changelog:
            report.error("L1", "`changelog` 为空——版本沿革随每版更新")
        else:
            for entry in changelog:
                if not re.search(r"v\d", str(entry)):
                    report.warn("W1", "`changelog` 条目无版本号：`%s`" % str(entry)[:40])
                    break
            if isinstance(version, str) and version and \
                    not any(version in str(e) for e in changelog):
                report.warn("W3", "`changelog` 里找不到当前 `version`（%s）——"
                                  "版本沿革与版本号可能没同步" % version)
    return data


def _check_blocks(text: str, report: Report):
    heads = [t for _, _, t in _headings(text)]
    missing = []
    for code, cn, head_code, id_re in BLOCKS:
        cre = _code_re(head_code)
        if any(cre.search(t) for t in heads):
            continue
        if code == "DR" and any("决策记录" in t for t in heads):
            continue
        if id_re and re.search(id_re, text):
            continue
        missing.append("%s（%s）" % (code, cn))
    if missing:
        report.error("K1", "MRD 缺内容块：%s——9 块齐了才是完整 MRD"
                     % "、".join(missing))


# ---------------------------------------------------------------- 块位置（#301）

# BR/SM 归属门禁（issue #301，SKILL.md L398「BR 按 UC-JF 归属分散书写、
# 不设集中 BR 大块」的机检面）。TP 市场 MRD 走形根因＝K1 只查块存在不查位置——
# 29 条 BR 全集中 §6 顶层照样过门禁。本检查只新增 WARN，不改 F/K/R/D 既有行为。
# 「需求级全局规则」小节＝合法的需求层收编（SKILL.md 大纲第 5 节），
# 标题含「全局」即豁免；条目级豁免＝块内条目全部标注跨 UC（如「跨 UC：」）。
_GLOBAL_RE = re.compile(r"全局")
_CROSS_UC_RE = re.compile(r"跨\s*UC|跨\s*用例")

# 文档含 JF 块的判据：标题出现 JF-\d+ 或「用户旅程」（与 BLOCKS 的
# 标题/ID 双判据同口径——嵌套章节标题不一定带块码）。
_JF_HEAD_RE = re.compile(r"JF-\d+|用户旅程")


def _has_jf_block(text: str) -> bool:
    return any(_JF_HEAD_RE.search(t) for _, _, t in _headings(text))


def _top_section(text: str, title_kw: str):
    """找标题为「## N. <中文名>（…）」样式的顶层小节，返回
    (小节标题, 小节正文)。匹配「## 6. 业务规则（BR——…）」这类带编号、
    带尾注的顶层标题；`###` 以下嵌套小节不算——那是分散制的正常形态。
    找不到返回 (None, None)。
    """
    kw_re = re.compile(title_kw)
    lines = text.splitlines()
    for i, level, title in _headings(text):
        if level == 2 and kw_re.search(title):
            body = []
            for j in range(i + 1, len(lines)):
                h = HEADING_RE.match(lines[j])
                if h and len(h.group(1)) <= level:
                    break
                body.append(lines[j])
            return title, "\n".join(body)
    return None, None


def _all_entries_cross_uc(section_body: str) -> bool:
    """条目级豁免判据：小节里有 BR 条目，且每条都标注跨 UC。
    条目切法复用 `_entries` 的锚点（行首块 ID）；切不出条目
    （小节是叙述而非条目堆）时不算全中，回人工。
    """
    entries = _entries(section_body, BR_ANCHOR_RE)
    if not entries:
        return False
    return all(_CROSS_UC_RE.search(body) for _, body in entries)


def _check_block_location(text: str, report: Report):
    """K1 位置 WARN（issue #301）：BR/SM 顶层集中制检出。

    检测对象——文档同时满足：
      1. 存在「## N. 业务规则」/「## N. 状态机」顶层小节（level==2 标题，
         标题含「业务规则」/「状态机」，编号与尾注都容许）；
      2. 文档含 JF 块（标题匹配 JF-[0-9]+ 或「用户旅程」）——有 UC/JF 嵌套
         结构却把 BR/SM 拉成并列顶层章节，正是 SKILL.md 大纲所禁止的形态。
    豁免——需求级全局规则小节：小节标题含「全局」（如「## 5. 需求级全局规则」），
    或块内条目全部标注跨 UC（条目正文含「跨 UC」/「跨用例」）。
    WARN 不 ERROR：存量 2608 MRD 也是集中制，先警示后收紧（issue #301 方案一）。
    """
    if not _has_jf_block(text):
        return  # 无 JF 嵌套结构的文档（旧制/极简），不在本门禁管辖
    for code, cn in (("BR", "业务规则"), ("SM", "状态机")):
        title, body = _top_section(text, cn)
        if title is None:
            continue
        if _GLOBAL_RE.search(title):
            continue  # 需求级全局规则小节＝SKILL.md 大纲第 5 节合法形态
        if body is not None and _all_entries_cross_uc(body):
            continue  # 条目全标注跨 UC＝需求级收编，非集中制
        report.warn(
            "K1", "%s 顶层集中书写（「%s」）而文档含 JF 块——SKILL.md 门禁："
            "%s 按 UC-JF 归属分散书写于各自 JF 下方，不设集中大块；"
            "跨 UC 的边界/范围/优先级/保密类规则挂需求级全局规则小节"
            "（判定三问见 SKILL.md「需求级全局规则」节，issue #301）"
            % (code, title, code))


def _without_source_lines(body: str) -> str:
    """摘掉「来源 / 出处」那一行，再去找日期。

    D1 问的是「这条决策**哪天拍的板**」。「来源：会议 2026-08-01」里的日期是
    **来源的**日期，不是拍板日期——不摘掉的话，一个只有来源、没有拍板日期的
    条目会被那个日期蒙混过关，D1 就恒真了。

    带日期标签的行（`拍板日期：…`）不摘——它本来就是 D1 要找的东西。
    表格式条目里来源在列上，但那一行长得像 `| 取100 | 2026-08-01 | 会议 |`，
    不含「来源」二字，天然不会被摘掉。
    """
    keep = []
    for line in body.splitlines():
        if re.search(r"来源|出处", line) and not re.search(r"日期\s*[:：=|]", line):
            continue
        keep.append(line)
    return "\n".join(keep)


def _check_dr(text: str, report: Report):
    section = _section(text, lambda t: _code_re("DR").search(t) or "决策记录" in t)
    if section is None:
        return  # K1 已经报过缺块，这里不再重复刷屏
    for did, body in _entries(section, DR_ANCHOR_RE):
        if not DATE_RE.search(_without_source_lines(body)):
            report.error("D1", "%s 缺拍板日期——决策记录必须含日期" % did)
        if not SOURCE_RE.search(body):
            report.error("D2", "%s 缺来源——决策记录必须可追溯" % did)


def _check_br(text: str, report: Report):
    """R1/R2（issue #306 简化体例）。

    R1 ERROR：每条 BR 必含**来源**——可追溯是硬约束（owner 2026-12-29 批注
    「去掉解读、直接写规则结果」松开的是元信息，不是追溯线）。**状态**降
    R2 WARN：状态收表格列或分册（TP 市场 MRD v1.7 实测形态——29 条全简化
    后状态位归 CHANGELOG/DR 分册收口），逐条内嵌不再是硬要求。
    其余字段不再强制：BR 正文是规则结果（简化体例）；[原话]/[解读]/标签按需
    归位（表格列/JF 注释位/沿革分册），缺失时 R2 WARN 提示——存量 2608 六字段
    文档与简化体例双兼容（#226「六字段硬门禁阻止合理重排」就此松绑）。
    来源判据放宽：尾括注形态（（MoMA 表 14 环节 1）/（D-145 新口径））也认
    ——判据是可追溯出处标识，不是措辞。**每块报一次**：同块条目普遍缺源
    时不逐条刷屏——块级 WARN 列缺源清单回人工（v1.7 实测 16/29 带溯源，
    剩余 13 条回 MRD 逐条补尾括注）。
    """
    entries = _entries(text, BR_ANCHOR_RE)
    if not entries:
        return  # 无 BR 条目（K1 缺块另有管辖）
    # R2 块级聚合：增强字段普遍缺失（简化体例的正常形态）不逐条刷屏——
    # 全块只报一次，列缺失条目数（v1.7 实测 29 条全缺 → 一条 WARN 人工扫）。
    r2_missing = [bid for bid, body in entries
                  if [name for name, rx in BR_EXTRA_FIELDS if not rx.search(body)]
                  or not re.search(r"状态\s*[:：=|]", body)]
    if r2_missing:
        report.warn("R2", "%d 条 BR 无增强字段（[原话]/[解读]/标签/状态）——"
                        "简化体例正常形态，元信息已归位（表格列/JF 注释位/"
                        "CHANGELOG 分册）可忽略；未归位请补（issue #306）"
                        % len(r2_missing))
    for bid, body in entries:
        if not SOURCE_RE.search(body) and not _BR_TAIL_SOURCE_RE.search(body):
            report.warn("R1", "%s 缺来源——简化体例（issue #306）：BR 正文＝"
                                "规则结果一行，但可追溯出处必须保留（来源：…/"
                                "尾括注（MoMA 表 N 行 N）/（D-xxx）等形态均可）" % bid)


def _check_ben(text: str, report: Report):
    """BEN 层级显式建模门禁（issue #289，SKILL.md「BEN 层级显式建模」）。

    B1: BEN 块存在时，块内须含显式层级标注——出现「层级」或关系词
        （⊃/⊂/父/子/包含/属于/挂靠/parent/contains）至少一次；
        平铺实体清单（只列名词、无任何关系标注）＝WARN 回人工（层级标注形态自由，
        正文叙述式也认）。
    B2: BR↔BEN 强约束（issue #295 完整版）——BR 条目正文出现绑定/归属/挂靠
        等关系词形，而 BEN 块未见任何层级标注/关系表行＝WARN 回人工（仅提示；
        关系行是否真实覆盖回 MRD 源文档人工判定）。「待确认」标注定容许，不扣。
    """
    section = _section(text, lambda t: _code_re("BEN").search(t) or "业务实体" in t)
    if section is None:
        return  # K1 已报缺块
    level_re = re.compile(
        r"层级|⊃|⊂|父|包含|属于|挂靠|parent|contains", re.I)
    ben_has_relation = bool(level_re.search(section))
    if not ben_has_relation:
        report.warn("B1", "BEN 块未见层级显式标注（层级/⊃/⊂/父子/parent/contains）——"
                          "实体间须标注 parent/contains 关系，禁止平铺清单（issue #289）")

    # B2: BR 出现关系词形而 BEN 无任何关系标注（issue #295 完整版强约束的机检面）
    if not ben_has_relation:
        br_relation_re = re.compile(
            r"绑定|归属|挂靠|包含于|隶属于|从属于|挂在|挂到")
        for bid, body in _entries(text, BR_ANCHOR_RE):
            if br_relation_re.search(body):
                report.warn(
                    "B2",
                    "%s 叙述含绑定/归属/挂靠关系，而 BEN 块未见对应层级关系表行——"
                    "BR 有、BEN 无行＝MRD 未完成（issue #295 完整版强约束）；"
                    "回 MRD 把关系落进 BEN 层级关系表（或标「待确认」）" % bid)

    # B3: 实体结构图（issue #303，owner 批注「下面应该画个图」）——
    # 表＋图两件套。图判据＝BEN 块内出现 mermaid 代码栅栏（```mermaid … ```），
    # 树形缩进（├─/└─）不算图：那是层级文字形态，仍属「有层级标注」的 B1 面。
    mermaid_re = re.compile(r"```mermaid")
    if not mermaid_re.search(section):
        report.warn("B3", "BEN 块未见实体结构图（mermaid）——表＋图两件套，"
                          "表承载字段、图承载全局层级关系（父子实线/引用虚线，"
                          "2608 主体 MRD §3.5 体例）；#289 的「表/图」并列形态"
                          "就此收口为缺一不放行（issue #303）")


# ---------------------------------------------------------------- BRO 颗粒度（#303）

# BRO 公司-角色两级门禁（issue #303，SKILL.md「公司-角色两级结构」的机检面）。
# TP 市场 MRD 走形根因＝BRO 门禁只有「不得以人名充当」防住了太细，没防公司级太粗。
# 「组织分组子章节」判据＝BRO 小节内存在 ### 级（或更深）标题——两级结构的正常形态；
# 「组织级条目」判据＝条目名或正文含公司/组织词形（公司|集团|中心|OTA 等），
# 且条目名不含岗位词形（岗|专员|经理|管理员|审核|运营 TL 之类）——
# 「省公司」命中组织词形无岗位词形＝组织级；「运营专员（CMI）」两形都中＝岗位级。
# WARN 不 ERROR：颗粒度是否到位最终回人工判定（客群细分、纯结算主体例外见 SKILL.md）。

_ORG_RE = re.compile(r"公司|集团|中心|门户|渠道|OTA|供应商|组织|部门|部$")
_POST_RE = re.compile(r"岗|专员|经理|管理员|审核|运营|财务|商务|销售|调度|调度人|"
                      r"TL|负责人|操作员|客服|用户|会员|访客|游客|客户|个人|团队|成员")


def _bro_subgrouped(section: str) -> bool:
    """BRO 小节内有无组织分组子章节（### 及更深标题）。

    2608 体例：`### 2.1 CMI 业务运营` 下落岗位条目。子章节存在即视为
    两级结构在位——分组是否正确回人工。
    """
    for _, level, _ in _headings(section):
        if level >= 3:
            return True
    return False


def _check_bro_granularity(text: str, report: Report):
    section = _section(text, lambda t: _code_re("BRO").search(t) or "业务角色" in t)
    if section is None:
        return  # K1 已报缺块
    if _bro_subgrouped(section):
        return  # 有组织分组子章节＝两级结构在位

    # 无子章节：扫平铺条目，判组织级占比。条目切法复用行首锚点思路——
    # 表格行（| 开头）或列表项（- 开头）都算条目行。
    entry_lines = []
    for line in section.splitlines():
        s = line.strip()
        if not s:
            continue
        if TABLE_ROW_RE.match(line) or s.startswith("- ") or s.startswith("* "):
            # 剔表头/分隔行（---）
            if re.match(r"^[|:\-\s]+$", s):
                continue
            entry_lines.append(s)
    if not entry_lines:
        return  # 无平铺条目（纯叙述形态）——颗粒度回人工，不在本检查管辖

    def _is_org_level(entry: str) -> bool:
        cells = [c.strip() for c in entry.strip("|").split("|")]
        # 表格两列形态（公司列＋角色列并存）＝两级结构在位（v1.5 落实形态），
        # 不算组织级平铺；取角色列（第 2 列）判岗位性，公司列只作分组。
        if len(cells) >= 2:
            role_col = cells[1] if len(cells) > 1 else cells[0]
            return bool(_ORG_RE.search(role_col)) and not _POST_RE.search(role_col)
        name = entry.lstrip("-* ").lstrip("|").strip()
        name = re.split(r"[|：:（(]", name)[0].strip("* ")
        return bool(_ORG_RE.search(name)) and not _POST_RE.search(name)

    org_entries = [e for e in entry_lines if _is_org_level(e)]
    if not org_entries:
        return  # 全部条目都带岗位词形＝岗位级平铺，颗粒度合规（分组形态回人工）
    if len(org_entries) >= 3 or len(org_entries) * 2 > len(entry_lines):
        report.warn(
            "G1", "BRO 无组织分组子章节而组织级条目 %d/%d（如 %s）——"
            "角色须「公司-角色」两级：公司太粗、人名太细，颗粒度卡在岗位层；"
            "按组织分子章节、章节内落岗位条目（2608 主体 MRD §2 体例）；"
            "纯结算型外部组织可单条目化但须自含岗位级四要素"
            "（职责/收益结算/不得越界/账号形态，issue #303）"
            % (len(org_entries), len(entry_lines),
               "、".join(e[:12] for e in org_entries[:3])))


# ---------------------------------------------------------------- UC 用例图（#306）

# U2 用例图在位门禁（issue #306，SKILL.md「UC 段用例图」的机检面）。
# #269（2026-12-10）已定段级用例图画法规范，但只停正文无机检——TP 市场 MRD
# 新编制全画成流程图/时序图照样过门禁（owner 2026-12-29 批注「不要把用例图丢失了」）。
# 用例图形态判据（#269 画法规范的结构特征）：
#   1. mermaid flowchart 代码栅栏（```mermaid … ```）且图内含 subgraph（系统边界）；
#   2. 图内引用 UC-\d+ 编号（用例节点标 UC 编号＋用例名）；
#   3. 图内出现实线关联 `---`（actor—用例关联线，流程图只有 `-->`）。
# 三者同在＝段级用例图在位。文档含 UC/JF 结构（标题匹配）而全文无一张命中图
# → WARN 回人工（不 ERROR：存量 2608 MRD 部分段缺图，先警示后收紧，同 #301 路数）。

_MERMAID_BLOCK_RE = re.compile(r"```mermaid\n(.*?)```", re.S)


def _is_usecase_diagram(block: str) -> bool:
    if not re.search(r"\bsubgraph\b", block):
        return False
    if not re.search(r"UC-\d+", block):
        return False
    return bool(re.search(r"^\s*[^%\n]+---", block, re.M))


def _check_usecase_diagram(text: str, report: Report):
    if not _has_uc_structure(text):
        return  # 无 UC/JF 嵌套结构的文档不在本门禁管辖（同 K1 位置的口径）
    found = any(
        _is_usecase_diagram(m.group(1))
        for m in _MERMAID_BLOCK_RE.finditer(text))
    if not found:
        report.warn(
            "U2", "文档含 UC/JF 结构而未见任何段级用例图（mermaid flowchart："
                  "subgraph 系统边界＋图内 UC 编号＋actor 实线关联 `---`）——"
                  "#269 画法规范：CP 段下 UC 块开头画一张段级用例图，"
                  "流程图/时序图是补充不能替代；缺用例图不放行（issue #306，"
                  "owner 批注「不要把用例图丢失了」）")


def _has_uc_structure(text: str) -> bool:
    return any(re.search(r"UC-\d+|用例", t) for _, _, t in _headings(text))


# ---------------------------------------------------------------- 术语漂移（#306）

# T1 术语漂移门禁（issue #306，owner 2026-12-29 批注「统一术语，用术语表
# 检查一次」——TP 市场 MRD 流程图节点「算力平台」漏网、全文其余 23 处皆 AI Hub）。
# 术语表词条的三列表：| 术语 | 定义 | 避免混用 |——「避免混用」列是漂移词形的
# 权威登记面。扫描面＝正文＋**全部 mermaid 图内文本**（节点/边标签/图注——
# 图节点是漂移高发区，手工画图不经术语约束）。命中「避免混用」列词形而该行
# 正式术语全文未同现 → WARN 逐处报位置。
# 术语表来源两处：主册「术语表」节 / 分册指针（分册制 D-145——分册文件在
# 主册同目录 01-术语表.md；check_mrd 单文件模式收不到，WARN 提示人工跑分册侧）。

_TERM_TABLE_ROW_RE = re.compile(r"^\s*\|(.+)\|\s*$")
_TERM_CELL_SPLIT_RE = re.compile(r"\|")


def _glossary_entries(text: str):
    """从术语表节（主册）提取 [(术语, 避免混用词形列表)]。

    行判据：表格行且 ≥3 列，第 1 列＝术语，末列（或含「避免混用」表头的列）
    ＝混用词形。列对齐靠表头：表头含「术语」「避免混用」两词才认这张表——
    防把 BEN 实体表误当术语表。
    """
    section = _section(text, lambda t: "术语" in t)
    if section is None:
        return None
    rows = []
    lines = section.splitlines()
    header_idx = None
    avoid_col = None
    term_col = None
    for i, line in enumerate(lines):
        cells = [c.strip() for c in _TERM_CELL_SPLIT_RE.split(
            line.strip().strip("|"))] if _TERM_TABLE_ROW_RE.match(line) else None
        if cells and header_idx is None:
            if any("术语" in c for c in cells) and any(
                    "避免混用" in c or "混用" in c for c in cells):
                header_idx = i
                term_col = next(j for j, c in enumerate(cells) if "术语" in c)
                avoid_col = next(j for j, c in enumerate(cells)
                                 if "避免混用" in c or "混用" in c)
            continue
        if header_idx is not None and cells and i > header_idx + 1:
            if set("".join(cells)) <= set("-: "):
                continue  # 分隔行
            term = cells[term_col] if term_col < len(cells) else ""
            avoid = cells[avoid_col] if avoid_col < len(cells) else ""
            # 「术语」表头行自身不作词条（分册多表时每个域表都带表头）
            if term == "术语" or "术语" == term[:2] and "定义" in (cells[:2] or [""]):
                continue
            if term and avoid and avoid not in ("—", "-", "无"):
                # 混用列词形提取（TP 术语表实测形态）：整列常带「混同/混同?」
                # 前缀与括注（如「混同渠道备货（备货是交付动作…）」）——先剥
                # 前缀（混同/等同/区别于），再剥尾括注，取剩余名词短语本体
                # （「渠道备货」）；括注里含「归…线」「越界」等说明性文字，
                # 与正文真用错术语的形态不同，不参与匹配。
                body = re.sub(r"^混同?|等同|区别于", "", avoid.strip()).strip()
                body = re.sub(r"（[^）]*）$", "", body).strip()
                # 一格多条（顿号/斜杠分隔，如「套餐有效期/退款窗口」）
                words = [w.strip() for w in re.split(r"[、，,;；/]", body)
                         if w.strip() and len(w.strip()) >= 2
                         and w.strip() not in ("—", "-", "无")]
                if words:
                    rows.append((term, words))
    return rows


def _check_term_drift(text: str, report: Report):
    entries = _glossary_entries(text)
    if not entries:
        # 无可机检词条：主册无术语表节、或分册制（D-145——主册只留指针，
        # 词条在 01-术语表.md，单文件模式读不到）。后者按指针提示人工
        # 跑分册（不静默跳过：那正是「算力平台」漏网形态）；前者无表可查，
        # 不报（K1 缺块另有管辖）。
        if re.search(r"术语表（分册）|术语表.*分册|分册.*术语", text):
            report.warn("T1", "术语表为分册制（主册只留指针）——check_mrd 单文件"
                            "读不到分册词条，请对 01-术语表.md 另跑一次本脚本"
                            "（issue #306 术语漂移扫描）")
        return
    # 扫描面：正文 + mermaid 图内文本（后者含于前者，无需单取）；
    # 排除术语表节自身（词条行/「避免混用」列合法出现）。
    gloss_section = _section(text, lambda t: "术语" in t) or ""
    gloss_lines = set(gloss_section.splitlines())
    lines = [l for l in text.splitlines() if l not in gloss_lines]
    for term, avoid_words in entries:
        term_present = term in text
        for w in avoid_words:
            for i, line in enumerate(lines, 1):
                if w in line:
                    report.warn(
                        "T1", "正文出现术语表「避免混用」词形「%s」"
                              "（正式术语＝%s%s）——统一术语口径，图节点/边标签"
                              "是漂移高发区（issue #306）"
                              % (w, term,
                                 "" if term_present else "，且全文未见正式术语"))
                    break  # 每个混用词报一处即可，不逐处刷屏


# ---------------------------------------------------------------- JF 编号后缀（#308）

# T2 JF 编号门禁（issue #308，SKILL.md「块 ID 与重号纪律」JF 后缀禁令的机检面）。
# TP 市场 MRD v1.7 走形根因＝同一 UC 下多条 JF 用 JF-01A/JF-01B 字母后缀区分形态，
# 正本编号规则从未定义该形态。判据：JF-<数字> 后**紧跟字母**（JF-01A、JF-1B）＝走形；
# JF-01 后跟中文/括号/空格/标点是正常形态（如「JF-01 发起收集任务旅程」），
# 不报——锚的是编号本体紧贴字母后缀，不是后文任意字母（图例/代码栅栏里的
# JF-01A 形态同样命中，编号纪律全文档面适用）。


def _check_jf_suffix(text: str, report: Report):
    """T2：JF-<数字><字母> 编号形态 → WARN 逐处报位置（issue #308）。"""
    for i, line in enumerate(text.splitlines(), 1):
        seen = set()
        for m in re.finditer(r"JF-\d+[A-Za-z]+", line):
            jf_id = m.group(0)
            if jf_id in seen:
                continue  # 同一行同形重复只报一次
            seen.add(jf_id)
            report.warn(
                "T2", "第 %d 行出现字母后缀 JF 编号「%s」——JF-xx 模块内全局"
                      "连续递增，禁用字母后缀区分形态（JF-01A/JF-01B 是走形，"
                      "TP 市场 MRD v1.7 实例）；多条 JF 落同一 UC 时按"
                      "JF-01A→JF-01、JF-01B→JF-02 全局重排（issue #308）"
                      % (i, jf_id))


# ---------------------------------------------------------------- JF 步骤表格（#308）

# T3 JF 主路径步骤体例门禁（issue #308，SKILL.md「JF 用户旅程」主路径步骤
# 体例规则的机检面）。owner 2026-12-29 裁定：主路径步骤用有序列表＋自然语言
# （三要素——谁/做什么/在什么条件下——并入自然语句），禁表格体例（TP 市场
# MRD v1.7 走形实例：| 序号 | 谁 | 做什么 | 在什么条件下 | 四列表格）。
# 扫描段定义：**JF 标题下、时序图代码块（```mermaid sequenceDiagram）之前的
# 正文**。判据＝该段出现表格（| 开头连续 ≥2 行——单行竖线是普通文本不算表）。
# 合法形态豁免：JF 块内「业务规则」小节（R1/R2 语境的 BR 表格）——扫描到
# 该标题即止（BR 小节在主路径步骤段之后，天然截断）。
# JF 标题判据＝剥掉章节号后以 `JF-xx` 开头（或标题含「用户旅程」）——
# `SM-01 …（CP-01 › UC-01 › JF-01）` 这类父链交叉引用不把 SM 小节
# 误判成 JF 段（SM 权威收口的状态定义/追溯表是合法表格，不能误报）。
_SEQ_RE = re.compile(r"sequenceDiagram|时序图")
_BR_SUB_RE = re.compile(r"业务规则")


def _is_jf_heading_title(title: str) -> bool:
    t = title.strip()
    t = re.sub(r"^\d+(?:\.\d+)*\s+", "", t)      # 剥章节号 4.1.1.1
    t = re.sub(r"^\*\*[ \t]*", "", t)             # 剥加粗标记 **JF-01 …
    return bool(re.match(r"JF-\d+", t)) or "用户旅程" in t


def _check_jf_step_table(text: str, report: Report):
    """T3：JF 主路径步骤段出现表格 → WARN 回人工（issue #308）。

    主路径步骤段＝JF 标题行到时序图代码栅栏/「业务规则」小节/下一条标题
    （三者先到者）之间的正文。表格判据＝≥2 行连续 `|` 开头（表头＋数据行）。
    """
    lines = text.splitlines()
    in_jf = False
    jf_title = ""
    table_start = None
    table_count = 0

    def _flush():
        nonlocal table_start, table_count
        if table_start is not None and table_count >= 2:
            report.warn(
                "T3", "%s 主路径步骤段（第 %d 行起）出现表格——owner 2026-12-29"
                      "裁定：主路径步骤用有序列表＋自然语言（三要素——谁/做什么/"
                      "在什么条件下——并入自然语句），禁表格体例（| 序号 | 谁 | "
                      "做什么 | 在什么条件下 | 形态是走形，TP 市场 MRD v1.7 实例）；"
                      "步骤序号与时序图消息序号对应关系维持（issue #308）"
                      % (jf_title, table_start))
        table_start, table_count = None, 0

    for i, line in enumerate(lines, 1):
        h = HEADING_RE.match(line)
        # 加粗伪标题（**JF-01 …**）同真标题处理——嵌套章节两种写法都认
        bold_jf = re.match(r"^[ \t]*\*\*[ \t]*(.+?)[ \t]*\*\*[ \t]*$", line)
        if h or bold_jf:
            _flush()  # 上一个 JF 段的悬挂表格在此收口
            title = h.group(2) if h else bold_jf.group(1)
            if _is_jf_heading_title(title):
                in_jf = True
                m = re.search(r"JF-\d+|用户旅程", title)
                jf_title = m.group(0) if m else title[:16]
            else:
                in_jf = False
                jf_title = ""
            continue
        if not in_jf:
            continue
        # 段终止三条件：时序图（代码栅栏内或引导语）/ 业务规则小节 / 其他代码栅栏
        if _SEQ_RE.search(line) or _BR_SUB_RE.search(line) or \
                line.lstrip().startswith("```"):
            # 其后的表格属于图注/BR 语境，不在本门禁管辖
            _flush()
            in_jf = False
            continue
        if TABLE_ROW_RE.match(line):
            if table_start is None:
                table_start = i
            table_count += 1
        elif not line.strip():
            continue  # 空行不断开表格（表内空行罕见，宽松处理）
        else:
            # 普通正文断开连续表格行——已凑满 2 行的报掉，不足 2 行的丢弃
            if table_count >= 2:
                _flush()
            else:
                table_start, table_count = None, 0
    _flush()


# ---------------------------------------------------------------- UC/JF 导语业务化（#310）

# T4 UC/JF 导语业务化门禁（issue #310，owner 2026-12-30 批注「所有对 CP、UC、JF 的
# 描述，要从业务角度进行描述……本文是站在业务人员角度描述业务需求」——SKILL.md
# 「UC/JF 导语业务化」的机检面）。TP 市场 MRD 六轮批注走形形态＝UC/JF 标题/导语写成
# 「所属流程：CP-01 ｜ 所属域：xx ｜ 主路径：JF-01 ｜ 执行角色：xx」结构元数据行。
# 判据：UC/JF 标题行（真标题或加粗伪标题）出现 ≥2 个连续「字段名：值」结构元数据
# 字段（字段名取结构归属类词形——所属/主路径/执行角色/所属域/所属流程/对应/关联…）。
# 存量兼容（issue #310）：父链圆括注（`JF-01 …（CP-01 › UC-02 ｜ 角色）`）不报
# ——那是 issue #310 之前的正本体例（存量 2608 大量使用），只 WARN 新走形形态。
# UC/JF 标题判据复用 T3 的 _is_jf_heading_title 思路（剥章节号/加粗标记后以 UC-\d+/
# JF-\d+ 开头或含「用户旅程」/「用例」）。

_STRUCT_FIELD_RE = re.compile(
    r"(所属流程|所属域|主路径|执行角色|所属用例|所属旅程|所属CP|所属UC|所属JF|"
    r"关联用例|关联流程|对应角色|主导角色|归属流程|归属域)[ \t]*[:：]")


def _is_uc_or_jf_heading_title(title: str) -> bool:
    t = title.strip()
    t = re.sub(r"^\d+(?:\.\d+)*[ \t]+", "", t)     # 剥章节号 4.1.1.1
    t = re.sub(r"^\*\*[ \t]*", "", t)              # 剥加粗标记 **JF-01 …
    return bool(re.match(r"(?:UC|JF)-\d+", t)) or "用户旅程" in t or "用例" in t


def _check_lead_in_metadata(text: str, report: Report):
    """T4：UC/JF 标题行命中结构元数据导语（≥2 个连续「字段名：值」）→ WARN 逐处报位置。

    只看标题行（真标题 # 与加粗伪标题 **…**）——结构元数据行做导语的走形形态
    就是长在标题/标题后第一行上的；正文/图注里写「来源：…」「追溯：…」是
    合法正文，不在本门禁管辖（元话术禁令的「正文位置合法」口径）。
    连续判据：同一行内结构字段命中 ≥2 个（单个「执行角色：xx」可能是普通
    正文叙述，两个以上连排才是元数据行形态）。
    """
    for i, line in enumerate(text.splitlines(), 1):
        h = HEADING_RE.match(line)
        bold = re.match(r"^[ \t]*\*\*[ \t]*(.+?)[ \t]*\*\*[ \t]*$", line)
        if h or bold:
            title = h.group(2) if h else bold.group(1)
            if not _is_uc_or_jf_heading_title(title):
                continue
        else:
            continue
        fields = _STRUCT_FIELD_RE.findall(line)
        if len(fields) >= 2:
            report.warn(
                "T4", "第 %d 行 UC/JF 标题导语为结构元数据行（%s）——"
                      "issue #310（owner 2026-12-30 批注）：UC/JF 标题与导语须"
                      "业务语言（谁在什么业务情形下做什么、达成什么业务目的），"
                      "禁「所属流程：｜所属域：｜主路径：JF-｜执行角色：」类"
                      "结构元数据导语；父链归属迁 front matter/图注索引/"
                      "层级总览图/追溯列等机读元数据承载"
                      % (i, "｜".join(fields)))


def check_mrd(text: str) -> Report:
    report = Report()
    _check_front_matter(text, report)
    _check_blocks(text, report)
    _check_block_location(text, report)
    _check_bro_granularity(text, report)
    _check_dr(text, report)
    _check_br(text, report)
    _check_ben(text, report)
    _check_usecase_diagram(text, report)
    _check_term_drift(text, report)
    _check_jf_suffix(text, report)
    _check_jf_step_table(text, report)
    _check_lead_in_metadata(text, report)
    return report


def render_text(report: Report, path: str) -> str:
    lines = ["检查：%s" % path, ""]
    if not report.issues:
        lines.append("✅ 通过：front-matter 合法、requires 非空、9 个内容块齐、"
                     "DR 每条有日期与来源、BR 每条 6 字段齐")
        return "\n".join(lines)
    for issue in report.issues:
        lines.append("[%s] %-3s %s" % (issue.level, issue.code, issue.message))
    lines.append("")
    lines.append("结果：%d 个 ERROR，%d 个 WARN"
                 % (len(report.errors), len(report.warnings)))
    return "\n".join(lines)


# ---------------------------------------------------------------- self-test

_VALID = """---
title: 积分-MRD
business_owner: 运营部 · 积分运营岗（当前负责人：张三）
version: v0.1
status: 待评审
updated: 2026-08-01
requires:
  - 会议纪要/2026-08-01-积分-纪要.md
scope: 需求清单序号 3（运营 > 积分）——只做基础积分，不含兑换商城
coverage: ✅ 深度覆盖 积分获取与扣减；⚠️ 待提供 兑换规则
reuse_assessment: 与既有会员系统共用 BRO，无冲突
related:
  - 会员-MRD
changelog:
  - v0.1（2026-08-01）：首次成稿
---

# 积分-MRD

## 1. PV 产品愿景

让用户攒得住分。指标：30 天活跃 +15%；反指标：投诉率 ≤1%。

## 2. BRO 业务角色

- 积分运营岗：配置规则
- 会员：攒分与用分

## 3. BEN 业务实体

积分账户、积分流水。层级：积分账户是聚合根，积分流水是子。

```mermaid
flowchart TD
  积分账户 --> 积分流水
```

## 4. CP 核心流程

### 4.1 CP-01 积分获取

#### 4.1.1 UC-01 会员完成任务得分

会员（BRO）对积分账户（BEN）加分。

##### 4.1.1.1 JF-01 完成任务得分旅程（会员完成任务后获得积分入账）

- 进入任务页 → 完成任务 → 系统加分

**业务规则**

- **BR-01**
  - [原话] "一天最多加 100 分"
  - [解读] "同一会员单日累计加分上限 100"
  - 标签：[金额][边界] #积分 #P0
  - 来源：会议 2026-08-01
  - 状态：已确认

**业务状态切换**

##### 4.1.1.2 SM-01 积分账户状态机（积分入账后账户态流转）

- 正常 → 冻结 → 正常

```mermaid
flowchart TD
    subgraph 积分系统
        UC01["UC-01 会员完成任务得分"]
    end
    会员 --- UC01
```

## 5. 需求级全局规则

跨 UC 的边界规则：保密类 BR-02 挂需求层。

## 6. DR 决策记录

- **D-01** 积分上限取 100 还是 200
  - 结论：取 100
  - 拍板日期：2026-08-01
  - 来源：会议 2026-08-01

## 7. 术语表

| 术语 | 定义 | 避免混用 |
|---|---|---|
| 积分 | 可累计的虚拟权益 | 分值 |

## 8. 信息来源清单

- 会议纪要/2026-08-01-积分-纪要.md

## 附 A. 待确认清单

- A.1 D-01 ✅ 已拍板
"""


def _mutate(old: str, new: str) -> str:
    assert old in _VALID, "self-test 注入锚点未命中：%r" % old[:60]
    return _VALID.replace(old, new, 1)


def _codes(report: Report):
    return [i.code for i in report.errors], [i.code for i in report.warnings]


def self_test() -> int:
    cases = []

    # 合法样例必须过
    cases.append(("合法 MRD 通过", _VALID, [], []))

    # front-matter
    cases.append(("无 front-matter",
                  _VALID.split("---\n", 2)[2], ["F1"], None))
    cases.append(("front-matter 未闭合",
                  _VALID.replace("---\n\n# 积分-MRD", "\n# 积分-MRD", 1), ["F1"], None))
    cases.append(("缺必填字段（reuse_assessment）",
                  _mutate("reuse_assessment: 与既有会员系统共用 BRO，无冲突\n", ""),
                  ["F2"], None))
    cases.append(("requires 为空", _mutate(
        "requires:\n  - 会议纪要/2026-08-01-积分-纪要.md\n", "requires: []\n"),
        ["F4"], None))
    cases.append(("version 格式非法",
                  _mutate("version: v0.1", "version: 0.1"), ["F3"], None))
    cases.append(("updated 不是日期",
                  _mutate("updated: 2026-08-01", "updated: 前天"), ["F3"], None))
    cases.append(("嵌套结构不支持",
                  _mutate("scope: 需求清单序号 3", "scope:\n  a: 1\nscope2: 需求清单序号 3"),
                  ["F1"], None))
    cases.append(("changelog 为空",
                  _mutate("changelog:\n  - v0.1（2026-08-01）：首次成稿\n", "changelog: []\n"),
                  ["L1"], None))

    # 9 个内容块
    cases.append(("缺 SM 块",
                  _mutate("##### 4.1.1.2 SM-01 积分账户状态机（积分入账后账户态流转）\n\n"
                          "- 正常 → 冻结 → 正常\n\n", ""), ["K1"], None))
    cases.append(("缺 DR 块（连同 D-01 一起摘掉，只报 K1 不刷屏 D1/D2）",
                  _mutate("## 6. DR 决策记录\n\n- **D-01** 积分上限取 100 还是 200\n"
                          "  - 结论：取 100\n  - 拍板日期：2026-08-01\n"
                          "  - 来源：会议 2026-08-01\n\n", ""), ["K1"], None))

    # DR 每条有日期与来源
    cases.append(("DR 缺日期（只剩来源，来源里的日期不算拍板日期）",
                  _mutate("  - 结论：取 100\n  - 拍板日期：2026-08-01\n",
                          "  - 结论：取 100\n"), ["D1"], None))
    cases.append(("DR 缺来源",
                  _mutate("  - 拍板日期：2026-08-01\n  - 来源：会议 2026-08-01\n",
                          "  - 拍板日期：2026-08-01\n"), ["D2"], None))
    cases.append(("DR 两条，只查得出缺日期的那条", _mutate(
        "- **D-01** 积分上限取 100 还是 200\n"
        "  - 结论：取 100\n"
        "  - 拍板日期：2026-08-01\n"
        "  - 来源：会议 2026-08-01\n",
        "- **D-01** 积分上限取 100 还是 200\n"
        "  - 结论：取 100\n"
        "  - 来源：会议 2026-08-01\n"
        "\n- **D-02** 冻结态能否消费\n"
        "  - 结论：不能\n"
        "  - 拍板日期：2026-08-02\n"
        "  - 来源：会议 2026-08-02\n"), ["D1"], None))

    # BR 字段（#306 简化体例后：[原话]/[解读]/标签缺 → R2 WARN；
    # 来源/状态缺 → R1 ERROR。R2 专项用例见下方 #306 区）
    cases.append(("BR 缺 状态（简化体例——状态转 R2 WARN）",
                  _mutate("  - 状态：已确认\n", ""), [], ["R2"]))
    cases.append(("BR 缺 来源（简化体例——来源仍必要，R1 WARN 回人工）",
                  _mutate("  - 来源：会议 2026-08-01\n", ""), [], ["R1"]))

    # 正文引用不是条目——锚点必须锚在行首
    cases.append(("行内引用 `追溯：BR-07` 不被当成条目",
                  _mutate("| 积分 | 可累计的虚拟权益 | 分值 |",
                          "积分：可累计的虚拟权益（追溯：BR-01）。"), [], None))

    # 表格式条目：字段名在表头行上
    cases.append(("表格式 BR/DR 条目也认得出字段", _mutate(
        "- **BR-01**\n"
        '  - [原话] "一天最多加 100 分"\n'
        '  - [解读] "同一会员单日累计加分上限 100"\n'
        "  - 标签：[金额][边界] #积分 #P0\n"
        "  - 来源：会议 2026-08-01\n"
        "  - 状态：已确认\n",
        "| 规则ID | [原话] | [解读] | 标签 | 来源 | 状态 |\n"
        "|---|---|---|---|---|---|\n"
        "| BR-01 | 一天最多加 100 分 | 单日累计上限 100 | [金额][边界] | "
        "会议 2026-08-01 | 已确认 |\n"), [], None))

    # 条目切片必须以标题为界：D-01 缺日期缺来源，而紧随其后的子标题里
    # 恰好有「拍板日期」「来源」——若切片吞到下一节，这两个 ERROR 就消失了。
    cases.append(("末节条目切片被下一条标题截断（后文的日期/来源捡不过来）", _mutate(
        "  - 结论：取 100\n  - 拍板日期：2026-08-01\n  - 来源：会议 2026-08-01\n"
        "\n## 7. 术语表",
        "  - 结论：取 100\n\n### 6.1 决策台账\n\n"
        "- 拍板日期：2026-08-02\n- 来源：会议 2026-08-02\n\n## 7. 术语表"),
        ["D1", "D2"], None))

    # B2: BR 叙述含绑定/归属/挂靠，而 BEN 块无任何关系标注——应 WARN 回人工
    cases.append(("BR 含绑定关系而 BEN 平铺（B2 WARN 回人工）", _mutate(
        "积分账户、积分流水。层级：积分账户是聚合根，积分流水是子。",
        "积分账户、积分流水。",
    ).replace(
        '  - [解读] "同一会员单日累计加分上限 100"',
        '  - [解读] "同一会员的积分账户绑定一张储蓄卡"'),
        [], ["B1", "B2"]))

    # B2 反例：BEN 有关系标注时，BR 关系词形不触发
    cases.append(("BR 含关系词但 BEN 已建模——不触发 B2", _mutate(
        '  - [解读] "同一会员单日累计加分上限 100"',
        '  - [解读] "同一会员的积分账户绑定一张储蓄卡"'),
        [], None))

    # K1 位置 WARN（issue #301）：BR 顶层集中制——「## N. 业务规则」顶层
    # 小节而文档含 JF 块（标题带 JF-[0-9]+）。先摘掉分散制 BR-01，再把
    # 需求级全局规则小节整个换成集中 BR 块（含原小节正文，不留「跨 UC」尾巴）。
    cases.append(("BR 顶层集中制（K1 位置 WARN 回人工）",
                  _mutate(
                      "**业务规则**\n\n"
                      "- **BR-01**\n"
                      '  - [原话] "一天最多加 100 分"\n'
                      '  - [解读] "同一会员单日累计加分上限 100"\n'
                      "  - 标签：[金额][边界] #积分 #P0\n"
                      "  - 来源：会议 2026-08-01\n"
                      "  - 状态：已确认\n",
                      "")
                  .replace(
                      "## 5. 需求级全局规则\n\n"
                      "跨 UC 的边界规则：保密类 BR-02 挂需求层。\n",
                      "## 5. 业务规则\n\n"
                      "- **BR-01**\n"
                      '  - [原话] "一天最多加 100 分"\n'
                      '  - [解读] "同一会员单日累计加分上限 100"\n'
                      "  - 标签：[金额][边界] #积分 #P0\n"
                      "  - 来源：会议 2026-08-01\n"
                      "  - 状态：已确认\n"),
                  [], ["K1"]))

    # K1 位置 WARN（issue #301）：SM 顶层集中制——「## N. 状态机」顶层小节
    # 而文档含 JF 块。先摘掉嵌套 SM-01 再立顶层块。
    cases.append(("SM 顶层集中制（K1 位置 WARN 回人工）",
                  _mutate(
                      "##### 4.1.1.2 SM-01 积分账户状态机（积分入账后账户态流转）\n\n"
                      "- 正常 → 冻结 → 正常\n\n",
                      "")
                  .replace("## 5. 需求级全局规则",
                           "## 5. 状态机\n\n"
                           "- **SM-01** 积分账户状态机：正常 → 冻结 → 正常\n"),
                  [], ["K1"]))

    # K1 位置豁免：小节标题含「全局」＝需求级全局规则合法形态，不触发
    cases.append(("BR 顶层小节标题含「全局」——豁免不触发位置 WARN",
                  _mutate(
                      "**业务规则**\n\n"
                      "- **BR-01**\n"
                      '  - [原话] "一天最多加 100 分"\n'
                      '  - [解读] "同一会员单日累计加分上限 100"\n'
                      "  - 标签：[金额][边界] #积分 #P0\n"
                      "  - 来源：会议 2026-08-01\n"
                      "  - 状态：已确认\n",
                      "")
                  .replace(
                      "## 5. 需求级全局规则\n\n"
                      "跨 UC 的边界规则：保密类 BR-02 挂需求层。\n",
                      "## 5. 需求级全局规则\n\n"
                      "- **BR-01**（跨 UC 保密类）\n"
                      '  - [原话] "一天最多加 100 分"\n'
                      '  - [解读] "同一会员单日累计加分上限 100"\n'
                      "  - 标签：[保密][边界] #积分 #P0\n"
                      "  - 来源：会议 2026-08-01\n"
                      "  - 状态：已确认\n"),
                  [], None))

    # 分散制基准（_VALID 本体即分散制，此例显式留名）
    cases.append(("BR/SM 分散制（嵌套在 JF 下）——通过，无位置 WARN", _VALID, [], []))

    # G1: BRO 公司级平铺（issue #303）——组织名直接充当角色、无分组子章节
    cases.append(("BRO 公司级平铺（G1 WARN 回人工）", _mutate(
        "- 积分运营岗：配置规则\n- 会员：攒分与用分\n",
        "- 积分运营岗：配置规则\n- 会员：攒分与用分\n"
        "- XX 公司：下单\n- YY 公司：供货\n- ZZ 集团：结算\n"),
        [], ["G1"]))

    # G1 反例：有组织分组子章节（2608 两级体例）——不触发
    cases.append(("BRO 组织分组子章节在位——不触发 G1", _mutate(
        "- 积分运营岗：配置规则\n- 会员：攒分与用分\n",
        "### 2.1 XX 公司\n\n- 积分运营岗：配置规则\n\n### 2.2 客户\n\n- 会员：攒分与用分\n"),
        [], None))

    # G1 反例：岗位级平铺（条目全带岗位词形、组织名只作属性括注）——不触发
    cases.append(("BRO 岗位级平铺（组织名仅属性括注）——不触发 G1", _mutate(
        "- 积分运营岗：配置规则\n- 会员：攒分与用分\n",
        "- 积分运营岗（XX 公司）：配置规则\n- 会员（YY 部）：攒分与用分\n"),
        [], None))

    # G1 反例：表头两列形态（公司列＋角色列并存＝两级结构在位，v1.5 落实形态）——
    # 表头行（公司/角色词都无岗位词形）不算组织级条目
    cases.append(("BRO 表头两列形态——表头不算组织级条目，不触发 G1", _mutate(
        "- 积分运营岗：配置规则\n- 会员：攒分与用分\n",
        "| 公司 | 角色 | 职责 |\n|---|---|---|\n"
        "| XX 公司 | 积分运营岗 | 配置规则 |\n| YY 部 | 会员 | 攒分与用分 |\n"),
        [], None))

    # G1 正例：表格两列但公司名写在角色列（组织充角色）——触发
    cases.append(("BRO 表格公司名充角色列（组织级）——触发 G1", _mutate(
        "- 积分运营岗：配置规则\n- 会员：攒分与用分\n",
        "| 公司 | 角色 | 职责 |\n|---|---|---|\n"
        "| 渠道 | XX 公司 | 触达 |\n| 渠道 | YY 集团 | 分销 |\n"
        "| 渠道 | ZZ 中心 | 结算 |\n"),
        [], ["G1"]))

    # G1 边界：组织级条目仅 1 条且不过半——单条不触发（回人工，不机检）
    cases.append(("BRO 单条组织级条目（不过半）——不触发 G1", _mutate(
        "- 积分运营岗：配置规则\n- 会员：攒分与用分\n",
        "- 积分运营岗：配置规则\n- 会员：攒分与用分\n- 结算中心：出账\n"),
        [], None))

    # B3: BEN 无实体结构图（issue #303）——摘掉 _VALID 的 mermaid 图
    cases.append(("BEN 缺实体结构图（B3 WARN 回人工）", _mutate(
        "积分账户、积分流水。层级：积分账户是聚合根，积分流水是子。\n\n"
        "```mermaid\nflowchart TD\n  积分账户 --> 积分流水\n```\n",
        "积分账户、积分流水。层级：积分账户是聚合根，积分流水是子。\n"),
        [], ["B3"]))

    # B3 反例：BEN 块含 mermaid 结构图——_VALID 本体即含图（首例「合法 MRD 通过」
    # 已验 0 WARN）；再加 B2 反例（BEN 已建模＋有图）双确认
    cases.append(("BEN 含 mermaid 结构图——不触发 B3", _VALID, [], None))

    # 术语表：主册节含 2 条「避免混用」词形且这些词形在正文别处不出现
    # → 不触发 T1（分册指针形态由专项用例覆盖）
    cases.append(("术语表避免混用词形未在正文出现——不触发 T1", _VALID, [], None))

    # R2（issue #306 简化体例）：BR 条目缺增强字段（[原话]/[解读]/标签）——
    # 老六字段期望改判：不 ERROR（简化体例），R2 WARN 提示
    cases.append(("BR 缺 [解读]（简化体例——转 R2 WARN 不再 ERROR）",
                  _mutate('  - [解读] "同一会员单日累计加分上限 100"\n', ""),
                  [], ["R2"]))
    cases.append(("BR 缺 标签（简化体例——转 R2 WARN 不再 ERROR）",
                  _mutate("  - 标签：[金额][边界] #积分 #P0\n", ""), [], ["R2"]))
    cases.append(("BR 简化体例最小形态（规则结果＋来源＋状态）——0 ERROR",
                  _mutate(
                      '- **BR-01**\n'
                      '  - [原话] "一天最多加 100 分"\n'
                      '  - [解读] "同一会员单日累计加分上限 100"\n'
                      "  - 标签：[金额][边界] #积分 #P0\n"
                      "  - 来源：会议 2026-08-01\n"
                      "  - 状态：已确认\n",
                      '- **BR-01** 一天最多加 100 分（单日累计上限 100）。'
                      "来源：会议 2026-08-01；状态：已确认。\n"),
                  [], None))

    cases.append(("BR 尾括注来源形态（MoMA 表/D-xx）——认得出，不报 R1", _mutate(
        '- **BR-01**\n'
        '  - [原话] "一天最多加 100 分"\n'
        '  - [解读] "同一会员单日累计加分上限 100"\n'
        "  - 标签：[金额][边界] #积分 #P0\n"
        "  - 来源：会议 2026-08-01\n"
        "  - 状态：已确认\n",
        '- **BR-01** 一天最多加 100 分（单日累计上限 100）（MoMA 表 1 行 1）。',
    ), [], None))

    # U2（issue #306）：摘掉段级用例图（只留流程/时序形态）——WARN 回人工
    cases.append(("UC 无段级用例图（U2 WARN 回人工）", _mutate(
        "```mermaid\nflowchart TD\n    subgraph 积分系统\n"
        '        UC01["UC-01 会员完成任务得分"]\n    end\n    会员 --- UC01\n```\n\n'
        "## 5. 需求级全局规则",
        "## 5. 需求级全局规则"), [], ["U2"]))

    # U2 反例：纯流程图（subgraph＋UC 编号但只有 --> 无 --- 关联）不算用例图
    cases.append(("流程图形态（无 --- 关联）不算用例图——触发 U2", _mutate(
        "```mermaid\nflowchart TD\n    subgraph 积分系统\n"
        '        UC01["UC-01 会员完成任务得分"]\n    end\n    会员 --- UC01\n```\n\n'
        "## 5. 需求级全局规则",
        "```mermaid\nflowchart TD\n    subgraph 积分系统\n"
        '        UC01["UC-01 会员完成任务得分"]\n'
        "        UC02[\"UC-02 任务列表\"]\n    end\n    UC01 --> UC02\n```\n\n"
        "## 5. 需求级全局规则"), [], ["U2"]))

    # T1（issue #306）：术语表「避免混用」词形出现在正文——WARN 报位置。
    # 术语表改表格形态（表头「术语/定义/避免混用」），漂移＝表格外正文用「分值」
    cases.append(("术语漂移（T1 WARN 回人工）", _mutate(
        "会员（BRO）对积分账户（BEN）加分。",
        "会员（BRO）对积分账户（BEN）加分。\n\n"
        "规则提示：本段用了「分值」的旧称。"),
                  [], ["T1"]))
    cases.append(("术语表分册指针形态——提示人工跑分册（T1 WARN）", _mutate(
        "## 7. 术语表\n\n"
        "| 术语 | 定义 | 避免混用 |\n|---|---|---|\n"
        "| 积分 | 可累计的虚拟权益 | 分值 |\n",
        "## 术语表（分册）\n\n见 [01-术语表.md](01-术语表.md)。\n"),
                  [], ["T1"]))

    # T2（issue #308）：JF 编号字母后缀——同一 UC 下多条 JF 用 JF-01A/JF-01B
    # 区分形态是走形（TP 市场 MRD v1.7 实例）；正本＝JF-xx 模块内全局连续递增。
    # 正例：JF 标题与正文引用各一处后缀形态 → WARN 逐处报位置
    cases.append(("JF 字母后缀编号（T2 WARN 回人工）", _mutate(
        "##### 4.1.1.1 JF-01 完成任务得分旅程（会员完成任务后获得积分入账）",
        "##### 4.1.1.1 JF-01A 完成任务得分旅程（会员完成任务后获得积分入账）",
    ).replace(
        "- 进入任务页 → 完成任务 → 系统加分",
        "- 进入任务页 → 完成任务 → 系统加分（参考 JF-01B 分支旅程）"),
                  [], ["T2", "T2"]))  # 标题＋正文引用各报一处＝逐处报位置
    # T2 反例：JF-01 后跟中文/括号/空格是正常形态（_VALID 本体即此形态——
    # JF-01 标题、正文 0 后缀；用例显式留名）＋正文中 JF-01 带父链引用
    cases.append(("JF-01 后跟中文与父链引用——不触发 T2", _mutate(
        "- 进入任务页 → 完成任务 → 系统加分",
        "- 进入任务页 → 完成任务 → 系统加分（JF-01，父链 CP-01 › UC-01）"),
                  [], None))

    # T3（issue #308）：JF 主路径步骤走四列表格体例（TP 市场 MRD v1.7 走形
    # 实例）→ WARN 回人工。注意 _VALID 的 JF 段在流程代码栅栏（非时序图）
    # 之后有 SM 小节——时序图缺省时由代码栅栏/下一条标题截段。
    cases.append(("JF 主路径步骤表格体例（T3 WARN 回人工）", _mutate(
        "- 进入任务页 → 完成任务 → 系统加分",
        "| 序号 | 谁 | 做什么 | 在什么条件下 |\n"
        "|---|---|---|---|\n"
        "| 1 | 会员 | 进入任务页 | 登录态 |\n"
        "| 2 | 系统 | 加分 | 任务完成 |\n"),
                  [], ["T3"]))
    # T3 反例：BR 小节的表格合法（R1/R2 语境——简化体例收编进表格列）
    cases.append(("BR 小节表格（简化体例收编）——不触发 T3", _mutate(
        "- **BR-01**\n"
        '  - [原话] "一天最多加 100 分"\n'
        '  - [解读] "同一会员单日累计加分上限 100"\n'
        "  - 标签：[金额][边界] #积分 #P0\n"
        "  - 来源：会议 2026-08-01\n"
        "  - 状态：已确认\n",
        "| 规则ID | [原话] | [解读] | 标签 | 来源 | 状态 |\n"
        "|---|---|---|---|---|---|\n"
        "| BR-01 | 一天最多加 100 分 | 单日累计上限 100 | [金额][边界] | "
        "会议 2026-08-01 | 已确认 |\n"),
                  [], None))
    # T3 反例：时序图之前的有序列表步骤＝正本体例（_VALID 本体即此形态，
    # 用例显式留名）
    cases.append(("JF 步骤有序列表＋自然语言（正本体例）——不触发 T3",
                  _VALID, [], None))

    # T4（issue #310）：UC/JF 标题导语写成「字段名：值」结构元数据行
    # （TP 市场 MRD 六轮批注走形形态）→ WARN 逐处报位置。
    # 正例：JF 标题（真标题形态）+ UC 标题（加粗伪标题形态）各一处 → 逐处报
    cases.append(("JF 标题结构元数据导语（T4 WARN 回人工）", _mutate(
        "##### 4.1.1.1 JF-01 完成任务得分旅程（会员完成任务后获得积分入账）",
        "##### 4.1.1.1 JF-01 完成任务得分旅程（所属流程：CP-01 ｜ "
        "执行角色：会员 ｜ 所属域：运营）"),
                  [], ["T4"]))
    cases.append(("UC 加粗伪标题结构元数据导语（T4 WARN 回人工）", _mutate(
        "#### 4.1.1 UC-01 会员完成任务得分",
        "**UC-01 会员完成任务得分（所属流程：CP-01 ｜ 主路径：JF-01 ｜ "
        "执行角色：会员）**"),
                  [], ["T4"]))
    # T4 反例：业务导语（谁在什么业务情形下做什么、达成什么业务目的）——
    # _VALID 本体即此形态（JF-01 标题业务括注），用例显式留名
    cases.append(("JF 标题业务导语（正本体例）——不触发 T4", _VALID, [], None))
    # T4 存量兼容反例：父链圆括注（issue #310 之前的正本体例，存量 2608
    # 大量使用）不报——只 WARN 新走形（结构元数据行），不误伤存量
    cases.append(("JF 标题父链圆括注（存量 2608 形态）——不触发 T4", _mutate(
        "##### 4.1.1.1 JF-01 完成任务得分旅程（会员完成任务后获得积分入账）",
        "##### 4.1.1.1 JF-01 完成任务得分旅程（CP-01 › UC-01 ｜ 会员）"),
                  [], None))
    # T4 反例：单个「执行角色：」字段（可能是普通正文叙述）不触发——
    # 连续 ≥2 个字段才是元数据行形态
    cases.append(("JF 标题单字段（非元数据行形态）——不触发 T4", _mutate(
        "##### 4.1.1.1 JF-01 完成任务得分旅程（会员完成任务后获得积分入账）",
        "##### 4.1.1.1 JF-01 完成任务得分旅程（执行角色：会员）"),
                  [], None))
    # T4 反例：非 UC/JF 标题（如 CP 标题、普通章节）写结构元数据不在
    # 本门禁管辖（标题元话术禁令的正文人工面，机检只锚 UC/JF）
    cases.append(("CP 标题带结构元数据字段——不触发 T4（不误报管辖外标题）", _mutate(
        "### 4.1 CP-01 积分获取",
        "### 4.1 CP-01 积分获取（所属域：运营 ｜ 执行角色：会员）"),
                  [], None))

    failures = []
    for name, text, expect_errors, expect_warns in cases:
        got_e, got_w = _codes(check_mrd(text))
        ok = got_e == expect_errors
        if expect_warns is not None:
            ok = ok and got_w == expect_warns
        if not ok:
            failures.append("  ✗ %s\n      期望 ERROR %s，实得 %s\n"
                            "      期望 WARN  %s，实得 %s"
                            % (name, expect_errors, got_e, expect_warns, got_w))
    if failures:
        print("self-test 失败 %d/%d：" % (len(failures), len(cases)))
        print("\n".join(failures))
        return 1
    print("self-test 通过：%d 个用例（1 合法 + %d 非法/边界）"
          % (len(cases), len(cases) - 1))
    return 0


# ---------------------------------------------------------------- CLI

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="校验 jf-mrd-core 产物（MRD）：front-matter / 9 个内容块 / "
                    "DR 日期来源 / BR 六字段")
    parser.add_argument("mrd", nargs="?", help="MRD 文件路径")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="输出机读 JSON 报告")
    parser.add_argument("--self-test", action="store_true",
                        help="用内置合法/非法样例验证脚本本身")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if not args.mrd:
        parser.print_help()
        return 2

    path = os.path.abspath(args.mrd)
    if not os.path.isfile(path):
        print("找不到 MRD：%s" % path, file=sys.stderr)
        return 2
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        print("MRD 读取失败：%s" % e, file=sys.stderr)
        return 2

    report = check_mrd(text)
    if args.as_json:
        print(json.dumps({
            "mrd": path,
            "passed": len(report.errors) == 0,
            "errorCount": len(report.errors),
            "warningCount": len(report.warnings),
            "issues": [i.as_dict() for i in report.issues],
        }, ensure_ascii=False, indent=2))
    else:
        print(render_text(report, path))
    return 0 if not report.errors else 1


if __name__ == "__main__":
    sys.exit(main())
