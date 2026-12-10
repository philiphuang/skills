# scripts/mermaid_guard/check_diagrams.py
"""
check_diagrams.py — mermaid 语义校验器（规则权威：products/env-harness/mermaid-quality/SKILL.md）

只报不自动修（mermaid-quality 校验闭环第 3 条：元话术/粒度/返回发起方是判断题，
机器修复易错杀；机械修复归 auto_fixer）。

实现的规则（输出一律带条目号）：

  L-2  分层粒度承接        粗图 4-8 节点门禁。CP 章首引导图超 8 = ERROR；
                           其余层级（UC/JF/总览/系统关系图）超 8 = WARN 计数。
                           sequenceDiagram/stateDiagram 不适用（防误报口径）。
  L-4  交互完整性·返回发起方（弱规则：发起方须有入边）
       发起方全图零入边 = 断头。防误报按 L-6/L-7：
       ①系统类发起方（SYS/AIHUB/…可配置清单）只查「其发起的调用须有响应返回边」
         （-->>），不查角色回执；②双发起/分流图按业务段（alt/opt/par 块）各判各段；
       ③身份切换段（V→U/A 同体转换）跳过。
  S-1/S-2 标签特殊字符与全角   未包裹的边标签/节点文本含特殊字符或全角标点 = ERROR。
  S-7  stateDiagram 边标签管道形  冒号后置形 `A --> B: label` = WARN
       （mmdc 11.15 实测可渲染，按可移植性口径保留告警）。
  S-9  participant 声明核对   消息所涉参与者未在 participant 声明中（静默新建）= ERROR，
       按近义名提示（如 Api vs API）。
  L-1  元话术禁入图与标题     图引导语标题（**…** 后紧跟 mermaid 块）与图内文本
       匹配元话术模式 = ERROR。图注（图后括注）与 changelog 白名单不报（防误报口径）。
  L-11 布局方向            flowchart 节点 >5 用 LR = WARN（可读性建议，不拦提交）。
  BR   锚一致性             图内引用 BR-\\d+[A-Za-z]? 与全文 **BR-xxx** 定义比对，
       悬空引用 = ERROR。

退出码（与 check_mrd.py 一致）：
  0  通过（无 ERROR；WARN 仍算通过）
  1  未通过（存在 ERROR）
  2  用法错误 / 文件不存在 / 不可读
"""
import argparse
import json
import os
import re
import sys
from typing import List, Optional, Tuple

# ---------------------------------------------------------------- 报告

ERROR = "ERROR"
WARN = "WARN"


class Issue:
    def __init__(self, level: str, rule: str, diagram: int, line: Optional[int],
                 message: str):
        self.level = level
        self.rule = rule
        self.diagram = diagram
        self.line = line
        self.message = message

    def as_dict(self) -> dict:
        return {
            "level": self.level,
            "rule": self.rule,
            "diagram": self.diagram,
            "line": self.line,
            "message": self.message,
        }


class Report:
    def __init__(self):
        self.issues: List[Issue] = []

    def error(self, rule: str, diagram: int, line: Optional[int], message: str):
        self.issues.append(Issue(ERROR, rule, diagram, line, message))

    def warn(self, rule: str, diagram: int, line: Optional[int], message: str):
        self.issues.append(Issue(WARN, rule, diagram, line, message))

    @property
    def errors(self):
        return [i for i in self.issues if i.level == ERROR]

    @property
    def warnings(self):
        return [i for i in self.issues if i.level == WARN]


# ---------------------------------------------------------------- 块提取

BLOCK_RE = re.compile(r'```mermaid\n([\s\S]*?)\n```')


def extract_blocks_with_lines(text: str) -> List[Tuple[int, int, str]]:
    """返回 [(图序号, mermaid 首行在全文中的 1-based 行号, 代码), ...]"""
    blocks = []
    for idx, m in enumerate(BLOCK_RE.finditer(text), start=1):
        first_line = text[:m.start()].count("\n") + 2  # ```mermaid 的下一行
        blocks.append((idx, first_line, m.group(1)))
    return blocks


def diagram_type(code: str) -> Optional[str]:
    """首行类型声明（S-4：类型声明必须首行、大小写敏感）。"""
    for line in code.split("\n"):
        s = line.strip()
        if not s or s.startswith("%%"):
            continue
        m = re.match(r'(flowchart|graph|sequenceDiagram|stateDiagram(?:-v2)?|erDiagram)\b', s)
        return m.group(1) if m else None
    return None


# ---------------------------------------------------------------- L-2 粒度门禁

FLOW_DIRECTIVE_SKIP = ("%%", "subgraph", "end", "direction", "flowchart",
                        "graph", "style", "classdef", "class ", "click",
                        "linkstyle")
NODE_SHAPE = r'(?:\[[^\]]*\]|\([^)]*\)|\{[^}]*\}|\[\([^)]*\)\])'
ARROW = r'(?:-->|---|-\.-|==>|-\.->)'

_node_decl_re = re.compile(r'([A-Za-z][A-Za-z0-9_]*)\s*' + NODE_SHAPE)
_edge_src_re = re.compile(r'([A-Za-z][A-Za-z0-9_]*)\s*(?:' + NODE_SHAPE + r')?\s*' + ARROW)
_edge_dst_re = re.compile(ARROW + r'(?:\|[^|]*\|)?\s*([A-Za-z][A-Za-z0-9_]*)')


def flowchart_node_ids(code: str) -> set:
    """收集 flowchart 全部节点 ID（含声明节点与边端点；subgraph 声明行除外）。"""
    nodes = set()
    for line in code.split("\n"):
        s = line.strip()
        if not s or s.startswith(FLOW_DIRECTIVE_SKIP):
            continue
        for m in _node_decl_re.finditer(s):
            nodes.add(m.group(1))
        for m in _edge_src_re.finditer(s):
            nodes.add(m.group(1))
        for m in _edge_dst_re.finditer(s):
            nodes.add(m.group(1))
    return nodes


# ---------------------------------------------------------------- S-1/S-2 标签字符

# S-1 特殊字符集（mermaid-quality 原文：( ) [ ] { } : ; , | "）
S1_SPECIAL = "()[]{}:;,\""
# S-2 全角标点集（（）：；【】《》「」→）
S2_FULLWIDTH = "（）：；【】《》「」→"


BACKTICK_SPAN_RE = re.compile(r'`[^`]*`')


def _label_has_hazard(label: str) -> Tuple[Optional[str], str]:
    """返回 (字符, 级别)：全角=可移植性风险（WARN 级），ASCII 特殊=解析失败（ERROR 级）。

    反引号包裹段（markdown 强调）在管道标签内实测受保护（mmdc 渲染通过），
    先剥掉再扫描；未包裹的节点文本内反引号段不受保护（实测 rc=1），
    不剥。
    """
    for ch in label:
        if ch in S2_FULLWIDTH:
            return ch, WARN
    for ch in label:
        if ch in S1_SPECIAL:
            return ch, ERROR
    return None, ERROR


_SHAPE_TRIM = re.compile(r'^[\[\(\{\/]+[\]\)\}\/]*$')


def _node_inner_text(inner: str) -> Optional[str]:
    """节点形状捕获组的净文本：剥掉嵌套形状记号（圆柱 [(..)]/体育场 [(..)]/
    平行四边形 [/../] 的外层括号是形状不是文本）。"""
    s = inner
    # 圆柱/体育场/双圆：[ ( text ) ] 捕获到 "( text )" —— 剥一层括号
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1]
    # 平行四边形：text 被捕获为 "/ text /" 或含斜杠记号
    if s.startswith("/") and s.endswith("/"):
        s = s[1:-1]
    return s if s and not _SHAPE_TRIM.match(s) else None


def check_label_chars(diagram: int, base_line: int, code: str, report: Report):
    """S-1/S-2 标签字符检查（flowchart/stateDiagram）。

    实证分级（mmdc 11.15 实测）：
    - ASCII 特殊字符未包裹 → 解析失败（node_ascii_paren 实测 rc=1）→ ERROR；
    - 全角标点未包裹 → mmdc 11.15 可渲染，S-2 可移植性口径（「不管碰巧
      可渲染一律双引号最稳」）→ WARN。
    管道标签 |--...--| 内整段被引号包住的不算；节点形状捕获先剥外层形状记号。
    """
    for offset, line in enumerate(code.split("\n")):
        s = line.strip()
        if not s or s.startswith("%%"):
            continue
        md_line = base_line + offset

        # 边标签：|label|（反引号包裹段在管道标签内实测受保护，剥掉后扫描）
        for m in re.finditer(r'\|([^|]*)\|', s):
            hazard, level = _label_has_hazard(BACKTICK_SPAN_RE.sub('', m.group(1)))
            if hazard and not m.group(1).strip().startswith('"'):
                report_fn = report.error if level == ERROR else report.warn
                report_fn("S-1/S-2", diagram, md_line,
                          "边标签含未包裹的%s：%r —— 用双引号包裹标签文本" %
                          ("%s %r（S-1，解析失败级）" % ("特殊字符", hazard) if level == ERROR
                           else "全角字符 %r（S-2，可移植性级）" % hazard,
                           m.group(1)[:40]))
        # 节点文本：ID[text] / ID(text) / ID{text}
        for m in re.finditer(r'\[([^\][\n]*)\]|\(([^)(\n]*)\)|\{([^}{\n]*)\}', s):
            raw_inner = m.group(1) or m.group(2) or m.group(3)
            inner = _node_inner_text(raw_inner or "")
            if not inner or inner.startswith('"') or inner.strip().startswith('"'):
                continue
            hazard, level = _label_has_hazard(inner)
            if hazard:
                report_fn = report.error if level == ERROR else report.warn
                report_fn("S-1/S-2", diagram, md_line,
                          "节点文本含未包裹的%s：%r —— 用双引号包裹节点文本" %
                          ("%s %r（S-1，解析失败级）" % ("特殊字符", hazard) if level == ERROR
                           else "全角字符 %r（S-2，可移植性级）" % hazard,
                           inner[:40]))


# ---------------------------------------------------------------- S-7 stateDiagram 冒号边

def check_state_colon_edges(diagram: int, base_line: int, code: str, report: Report):
    """S-7：stateDiagram 边标签冒号后置形 `A --> B: label` → WARN。

    只认 stateDiagram 内的边行（含 [*] 端点）；与 sequenceDiagram 的
    `A->>B: msg` 消息冒号形无关。
    """
    for offset, line in enumerate(code.split("\n")):
        s = line.strip()
        if not s or s.startswith("%%"):
            continue
        if "-->" not in s and "->" not in s:
            continue
        # 冒号出现在边之后（区分 Note/描述行）
        tail = re.split(r'-->|->', s)[-1]
        # 去掉管道标签里的冒号干扰：管道形不报
        if "|" in tail and ":" in tail and not re.search(r'-->\s*[^|]*:', s):
            continue
        m = re.search(r'(?:-->|->)\s*[^|:|]*:\s*\S', s)
        if m and not re.match(r'Note\b', s):
            report.warn("S-7", diagram, base_line + offset,
                        "stateDiagram 边标签用了冒号后置形（%r）——按 S-7 用管道形 "
                        "`A -->|label| B`（mmdc 11.15 实测可渲染，但按可移植性口径告警）"
                        % s[:50])


# ---------------------------------------------------------------- S-9 participant 核对

PARTICIPANT_DECL_RE = re.compile(r'^\s*participant\s+([A-Za-z][A-Za-z0-9_]*)')
SEQ_MSG_RE = re.compile(
    r'^\s*([A-Za-z][A-Za-z0-9_]*)\s*(->>|-->>|->|-->)\s*'
    r'([A-Za-z][A-Za-z0-9_]*)\s*:')

_seq_note_actor_re = re.compile(
    r'^\s*Note\s+(?:over|left of|right of)\s+([A-Za-z][A-Za-z0-9_]*(?:\s*,\s*[A-Za-z][A-Za-z0-9_]*)*)')


def _near_miss(used: str, declared: set) -> Optional[str]:
    """近义名提示：大小写差异或编辑距离 1 的已声明名。"""
    candidates = []
    low_used = used.lower()
    for d in declared:
        if d.lower() == low_used and d != used:
            return d
    for d in declared:
        if _edit_distance_le1(used, d):
            candidates.append(d)
    return candidates[0] if candidates else None


def _edit_distance_le1(a: str, b: str) -> bool:
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = sum(1 for x, y in zip(a, b) if x != y)
        return diff == 1
    # 长度差 1：短串是否为长串删一字符所得
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:]


def check_participants(diagram: int, base_line: int, code: str, report: Report):
    declared = set()
    for line in code.split("\n"):
        m = PARTICIPANT_DECL_RE.match(line)
        if m:
            declared.add(m.group(1))
    for offset, line in enumerate(code.split("\n")):
        m = SEQ_MSG_RE.match(line)
        if not m:
            continue
        sender, receiver = m.group(1), m.group(3)
        for actor in (sender, receiver):
            if actor not in declared:
                near = _near_miss(actor, declared)
                hint = "（近义名：%s？）" % near if near else "（核对拼写）"
                report.error("S-9", diagram, base_line + offset,
                             "参与者 %r 未在 participant 声明中%s——sequenceDiagram "
                             "对未知参与者静默新建，不报错（S-9）" % (actor, hint))


# ---------------------------------------------------------------- L-4 返回发起方（弱规则）

# 系统类 participant 清单（L-6 系统发起例外；jf=SYS，可按项目配置增删）
SYSTEM_PARTICIPANTS = {
    "SYS", "AIHUB", "IBOSS", "GLOBAL", "PAY", "OA", "SD", "NS", "CMIFIN",
}
# 身份切换豁免：V→U/A 同体转换段（L-7 双身份分流口径）
IDENTITY_SWITCH_PAIRS = {("V", "U"), ("V", "A")}


def check_return_to_initiator(diagram: int, base_line: int, code: str,
                              report: Report):
    """L-4 弱规则：发起方须有入边（响应或回执任一即可）。

    判定口径（任务原文）：
    - 发起方 = 首条出边的发出者（首个 participant 的首条出边）；
    - 入边在全图判——「须出现在某条消息的接收方」不限于段内
      （v3.47 实证：JF-06A 的受理回执落在另一分支，段内判会误杀）；
    - 双发起图（L-7）：alt/opt/par 各块的段内首发出者也逐个判
      （仍按全图入边核）；
    - 系统类发起方（L-6）：免角色回执，但其发起的每条 ->> 调用
      必须有 -->> 响应返回（调用有去必有回）。
    """
    lines = code.split("\n")
    segments = _split_business_segments(lines)

    # 全图消息清单与接收方集合
    all_msgs = []  # (offset, sender, arrow, receiver)
    for offset, line in enumerate(lines):
        m = SEQ_MSG_RE.match(line)
        if m:
            all_msgs.append((offset, m.group(1), m.group(2), m.group(3)))
    if not all_msgs:
        return
    g_receivers = {m[3] for m in all_msgs}

    # 候选发起方：全图首条消息的发出者 + 各业务段的首条消息发出者
    initiators = []  # (offset, name)
    initiators.append((all_msgs[0][0], all_msgs[0][1]))
    for seg in segments:
        seg_msgs = [(o, ) + _msg_parts(line) for o, line in seg]
        seg_msgs = [x for x in seg_msgs if x[1]]
        if seg_msgs:
            initiators.append((seg_msgs[0][0], seg_msgs[0][1]))

    seen = set()
    for offset, initiator in initiators:
        # 同图同发起方只报一条（多业务段同发起方零入边算同一断头）
        if initiator in seen:
            continue
        seen.add(initiator)
        if initiator in g_receivers:
            continue
        if initiator in SYSTEM_PARTICIPANTS:
            # L-6：系统发起免角色回执，但其 ->> 调用须有 -->> 响应返回
            _check_system_responses(diagram, base_line, initiator,
                                    all_msgs, report)
            continue
        # L-7 身份切换豁免：V→U/A 同体转换段
        senders = {m[1] for m in all_msgs}
        if initiator == "V" and ("U" in senders or "A" in senders):
            continue
        report.error("L-4", diagram, base_line + offset,
                     "发起方 %r 全图零入边（断头）——结果须回发起方（回执或收尾）；"
                     "系统发起按 L-6 查响应返回、双发起按 L-7 分段判（mermaid-quality）"
                     % initiator)


def _msg_parts(line: str):
    m = SEQ_MSG_RE.match(line)
    if m:
        return (m.group(1), m.group(2), m.group(3))
    return (None, None, None)


def _check_system_responses(diagram: int, base_line: int, initiator: str,
                            msgs, report: Report):
    """L-6 二分：系统类发起方的 ->> 调用必须有 -->> 响应（全图内核）。"""
    for offset, sender, arrow, receiver in msgs:
        if sender != initiator or arrow != "->>":
            continue
        has_response = any(
            a == "-->>" and s == receiver and r == initiator
            for _, s, a, r in msgs)
        if not has_response:
            report.error("L-4", diagram, base_line + offset,
                         "系统发起方 %r 调用 %r 无响应返回边（-->>）——L-6："
                         "角色回执可免、响应返回不免（调用有去必有回）"
                         % (initiator, receiver))


def _split_business_segments(lines: List[str]) -> List[List[Tuple[int, str]]]:
    """按 alt/opt/par 分块切业务段（L-7 双发起/分流图按业务段判）。

    顶层文本各层段保留（块前的消息独立成段）；块内（到对应 end 为止）
    的消息归该块段。嵌套块按平铺处理——嵌套分支本就属于同一业务段。
    """
    result = []
    current = []
    depth = 0
    block_start = None
    for idx, line in enumerate(lines):
        s = line.strip()
        if re.match(r'(?:alt|opt|par|critical)\b', s):
            depth += 1
            if depth == 1:
                if current:
                    result.append(current)
                current = []
                block_start = idx
            current.append((idx, line))
            continue
        if s == "end" and depth > 0:
            current.append((idx, line))
            depth -= 1
            if depth == 0 and block_start is not None:
                result.append(current)
                current = []
                block_start = None
            continue
        current.append((idx, line))
    if current:
        result.append(current)
    return result


# ---------------------------------------------------------------- L-1 元话术禁令

# 图内/图标题元话术模式（L-1；jf 语境的轮次与粒度自述——模式可配置）
META_PATTERNS = [
    re.compile(r'试点轮'),
    re.compile(r'总修轮'),
    re.compile(r'v\d+\.\d+（新增|改画）'),
    re.compile(r'用例级节点'),
    re.compile(r'最细流程图（'),
]
META_RULE = "L-1"

# 图注形态：紧跟 mermaid 块的「（图注：…）」或「图注…」行
CAPTION_RE = re.compile(r'^\s*[（(]?(图注|注)[:：]')
# changelog 行（版本沿革白名单）
CHANGELOG_RE = re.compile(r'^\s*-\s*v\d+\.\d+（|^\s*changelog\s*:', re.I)


def _meta_hit(text: str) -> Optional[str]:
    for pat in META_PATTERNS:
        m = pat.search(text)
        if m:
            return m.group(0)
    return None


def check_meta_wording(text: str, blocks, report: Report):
    """L-1：元话术禁入图引导语标题与图内。

    判定面（owner 按承载位置划分）：
    - 图引导语标题：mermaid 块前最近的非空行，**加粗标题**形态 → 查元话术；
    - 图内文本：块内任何行 → 查元话术。
    防误报白名单：图注（图后括注）、changelog 行、正文注记段不报——
    块内文本天然非图注；块前标题若非加粗引导语（如普通正文句）不报。
    """
    lines = text.split("\n")
    block_starts = {start for _, start, _ in blocks}

    for diagram, start, code in blocks:
        # 图内文本
        for offset, line in enumerate(code.split("\n")):
            hit = _meta_hit(line)
            if hit:
                report.error(META_RULE, diagram, start + offset,
                             "图内含元话术 %r——元信息只进正文注记段/图注/BR 解读，"
                             "禁入图内（L-1 防误报口径）" % hit)
        # 图引导语标题：块前最近非空行（跳过 ```mermaid 栅栏行本身）
        j = start - 3  # start-1 是首行代码，start-2 是 ```mermaid，标题在其上
        while j >= 0 and not lines[j].strip():
            j -= 1
        if j >= 0:
            prev = lines[j].strip()
            if prev.startswith("**"):
                hit = _meta_hit(prev)
                if hit:
                    report.error(META_RULE, diagram, j + 1,
                                 "图引导语标题含元话术 %r——标题只承载业务语义，"
                                 "批注/轮次/粒度自述归正文注记段（L-1）" % hit)


# ---------------------------------------------------------------- L-11 方向

def check_direction(diagram: int, base_line: int, code: str, report: Report):
    """L-11：flowchart 节点 >5 用 LR → WARN（可读性建议）。

    只管 flowchart；sequenceDiagram 无方向声明。2-3 节点小关系图可 LR 不报。
    """
    first = None
    for line in code.split("\n"):
        s = line.strip()
        if s and not s.startswith("%%"):
            first = s
            break
    if not first or not re.match(r'(?:flowchart|graph)\b', first):
        return
    if not re.search(r'\bLR\b', first):
        return
    nodes = flowchart_node_ids(code)
    if len(nodes) > 5:
        report.warn("L-11", diagram, base_line - 1,
                    "flowchart 节点数 %d（>5）用了 LR——横向超宽不可读，改 TD 纵向"
                    "（L-11；2-3 节点小关系图可保留 LR）" % len(nodes))


# ---------------------------------------------------------------- L-2 粒度门禁

CP_HEADING_RE = re.compile(r'^#+\s.*CP-\d+')


def check_granularity(text: str, blocks, report: Report):
    """L-2：粗图 4-8 节点门禁，超 8 判拆段过细、下沉细图。

    双层判据（coordinator 裁定，落实 mermaid-quality L-2 防误报口径
    「门禁只对粗图层级生效」）：
    - CP 章首引导图（该 CP 章节范围内、UC/JF 小节标题前的首张 flowchart）
      超 8 = ERROR；
    - 其余层级（UC 最细图/JF 图/层级总览/系统关系图）超 8 = WARN 计数。
    sequenceDiagram/stateDiagram 不适用。
    """
    lines = text.split("\n")
    # CP 章节范围：### 4.x CP-xx 标题行 → 下一个同级或更高级标题
    cp_ranges = []  # (cp_heading_line_idx, end_idx)
    headings = []
    for i, line in enumerate(lines):
        if line.startswith("#"):
            headings.append((i, line.strip()))
    for idx, (i, h) in enumerate(headings):
        if not CP_HEADING_RE.match(h) or "UC-" in h or "JF-" in h:
            continue
        # 范围到下一个 ### 或 ## 级标题
        end = len(lines)
        for j, h2 in headings[idx + 1:]:
            if h2.startswith("#") and not h2.startswith("####"):
                end = h2_line = j
                break
        cp_ranges.append((i, end))

    used_cp_starts = set()
    for diagram, start, code in blocks:
        if diagram_type(code) not in ("flowchart", "graph"):
            continue
        nodes = flowchart_node_ids(code)
        if len(nodes) <= 8:
            continue
        is_cp_lead = False
        for (a, b) in cp_ranges:
            if not (a <= start < b):
                continue
            # CP 范围内首张 flowchart 且此前的更细粒度小节未开始
            before = [blk for blk in blocks if a <= blk[1] < start
                     and diagram_type(blk[2]) in ("flowchart", "graph")]
            if not before and (a, b) not in used_cp_starts:
                is_cp_lead = True
                used_cp_starts.add((a, b))
            break
        if is_cp_lead:
            report.error("L-2", diagram, start,
                         "CP 粗流程图 %d 节点超 8（4-8 门禁）——判拆段过细，"
                         "细节下沉该 CP 段下各 UC 的最细流程图（L-2）" % len(nodes))
        else:
            report.warn("L-2", diagram, start,
                        "flowchart %d 节点超 8（非 CP 粗图层级，计数供治理排期；"
                        "粗图门禁只对 CP 章首引导图生效——L-2 防误报口径）" % len(nodes))


# ---------------------------------------------------------------- BR 锚一致性

BR_REF_RE = re.compile(r'BR-(\d+[A-Za-z]?)')
# 定义形态：**BR-xxx（…）**——粗体开启即条目定义锚（含 **BR-xxx 条目名** 整段加粗）
BR_DEF_RE = re.compile(r'\*\*BR-(\d+[A-Za-z]?)\b')


def check_br_anchors(text: str, blocks, report: Report):
    """图内 BR 引用与全文 **BR-xxx** 定义比对；悬空引用报错。

    定义认两种形态：**BR-xxx 条目名（…）**（整段加粗定义）与
    **BR-xxx**（独立粗体）。正文行内引用不构成定义。
    """
    defs = set(BR_DEF_RE.findall(text))
    # 整段加粗定义 **BR-xxx 名称…** 收尾不落 ** 时，起头已计入
    for diagram, start, code in blocks:
        for offset, line in enumerate(code.split("\n")):
            for m in BR_REF_RE.finditer(line):
                if m.group(1) not in defs:
                    report.error("BR锚", diagram, start + offset,
                                 "图内引用 BR-%s 悬空——全文无 **BR-%s** 定义条目"
                                 % (m.group(1), m.group(1)))


# ---------------------------------------------------------------- 校验主体

def check_diagrams(text: str) -> Report:
    report = Report()
    blocks = extract_blocks_with_lines(text)
    if not blocks:
        return report

    for diagram, start, code in blocks:
        dtype = diagram_type(code)
        if dtype in ("flowchart", "graph"):
            check_label_chars(diagram, start, code, report)
            check_direction(diagram, start, code, report)
        elif dtype == "sequenceDiagram":
            check_participants(diagram, start, code, report)
            check_return_to_initiator(diagram, start, code, report)
        elif dtype and dtype.startswith("stateDiagram"):
            check_label_chars(diagram, start, code, report)
            check_state_colon_edges(diagram, start, code, report)
    check_meta_wording(text, blocks, report)
    check_granularity(text, blocks, report)
    check_br_anchors(text, blocks, report)
    return report


def render_text(report: Report, path: str) -> str:
    lines = ["检查：%s（语义规则：L-1/L-2/L-4/L-11、S-1/S-2、S-7、S-9、BR锚——"
             "条目号权威=mermaid-quality SKILL.md；只报不自动修）" % path, ""]
    if not report.issues:
        lines.append("✅ 通过：语义规则零违规")
        return "\n".join(lines)
    for issue in report.issues:
        loc = "图 #%d" % issue.diagram
        if issue.line is not None:
            loc += " 行 %d" % issue.line
        lines.append("[%s] %-5s %s：%s" % (issue.level, issue.rule, loc, issue.message))
    lines.append("")
    lines.append("结果：%d 个 ERROR，%d 个 WARN"
                 % (len(report.errors), len(report.warnings)))
    return "\n".join(lines)


# ---------------------------------------------------------------- self-test

def self_test() -> int:
    cases = [
        # (名称, 文本, 期望 ERROR 条目号列表, 期望 WARN 条目号列表)
        ("L-4 跳过发起方（断头）",
         "```mermaid\nsequenceDiagram\n  participant A as 用户\n  "
         "participant B as 系统\n  A->>B: 请求\n  B->>B: 处理\n```\n",
         ["L-4"], None),
        ("L-4 防误报：正常回执",
         "```mermaid\nsequenceDiagram\n  participant A as 用户\n  "
         "participant B as 系统\n  A->>B: 请求\n  B-->>A: 回执\n```\n",
         [], None),
        ("L-4 防误报：系统发起有响应返回",
         "```mermaid\nsequenceDiagram\n  participant SYS as 系统\n  "
         "participant A as 用户\n  SYS->>A: 通知\n  A-->>SYS: 确认\n```\n",
         [], None),
        ("L-4 系统发起调用无响应返回",
         "```mermaid\nsequenceDiagram\n  participant SYS as 系统\n  "
         "participant A as 用户\n  SYS->>A: 通知\n  A->>A: 处理\n```\n",
         ["L-4"], None),
        ("L-4 防误报：alt 分段各自闭环",
         "```mermaid\nsequenceDiagram\n  participant A as 用户\n  "
         "participant B as 系统\n  alt 分支1\n    A->>B: 请求\n    "
         "B-->>A: 回执\n  else 分支2\n    A->>B: 请求2\n    "
         "B-->>A: 回执2\n  end\n```\n",
         [], None),
        ("S-9 participant 打错名（静默新建）",
         "```mermaid\nsequenceDiagram\n  participant API as 接口\n  "
         "participant C as 调用方\n  C->>API: 调用\n  Api->>API: 二次调用\n  "
         "API-->>C: 回执\n```\n",
         ["S-9"], None),
        ("S-1/S-2 全角标签未包裹（可移植性 WARN）",
         "```mermaid\nflowchart TD\n  A[中文节点（带全角）] --> B[目标]\n```\n",
         [], ["S-1/S-2"]),
        ("S-1 ASCII 特殊字符未包裹（解析失败 ERROR）",
         "```mermaid\nflowchart TD\n  A[Retry (3x)] --> B[目标]\n```\n",
         ["S-1/S-2"], None),
        ("S-1/S-2 防误报：已包裹",
         "```mermaid\nflowchart TD\n  A[\"中文节点（带全角）\"] --> B[\"目标\"]\n```\n",
         [], None),
        ("S-7 冒号后置形边标签",
         "```mermaid\nstateDiagram-v2\n  [*] --> 待支付: 提交订单\n"
         "  待支付 -->|支付| 已支付\n```\n",
         [], ["S-7"]),
        ("L-1 图引导语标题元话术",
         "**CP-01 流程（试点轮修正）**：\n\n```mermaid\nflowchart TD\n  "
         "A --> B\n```\n",
         ["L-1"], None),
        ("L-1 防误报：图注元话术不报",
         "```mermaid\nflowchart TD\n  A --> B\n```\n\n"
         "（图注：本图为试点轮修正后的形态）\n",
         [], None),
        ("L-2 CP 章首引导图超 8",
         "### 4.1 CP-01 测试流程\n\n**主流程**\n\n```mermaid\nflowchart TD\n" +
         "".join("  N%d[\"步骤%d\"] --> N%d[\"步骤%d\"]\n" % (i, i, i + 1, i + 1)
                 for i in range(9)) + "```\n",
         ["L-2"], None),
        ("L-2 防误报：UC 最细图超 8 计数不拦",
         "#### 4.1.1 UC-01 细流程\n\n```mermaid\nflowchart TD\n" +
         "".join("  N%d[\"步骤%d\"] --> N%d[\"步骤%d\"]\n" % (i, i, i + 1, i + 1)
                 for i in range(9)) + "```\n",
         [], ["L-2"]),
        ("L-11 大图用 LR",
         "```mermaid\nflowchart LR\n" +
         "".join("  N%d[\"节点%d\"] --> N%d[\"节点%d\"]\n" % (i, i, i + 1, i + 1)
                 for i in range(6)) + "```\n",
         [], ["L-11"]),
        ("L-11 防误报：小图 LR 不报",
         "```mermaid\nflowchart LR\n  A --> B --> C\n```\n",
         [], None),
        ("BR 锚悬空",
         "正文有 **BR-01** 定义。\n\n```mermaid\nflowchart TD\n  "
         "A[\"步骤（BR-99 引用）\"] --> B\n```\n",
         ["BR锚"], None),
        ("BR 锚防误报：引用有定义",
         "正文有 **BR-01** 定义。\n\n```mermaid\nflowchart TD\n  "
         "A[\"步骤（BR-01）\"] --> B\n```\n",
         [], None),
    ]

    failures = []
    for name, text, expect_errors, expect_warns in cases:
        report = check_diagrams(text)
        got_e = sorted({i.rule for i in report.errors})
        got_w = sorted({i.rule for i in report.warnings})
        ok = got_e == sorted(expect_errors)
        if expect_warns is not None:
            ok = ok and got_w == sorted(expect_warns)
        if not ok:
            failures.append("  ✗ %s\n      期望 ERROR %s 实得 %s\n"
                            "      期望 WARN  %s 实得 %s"
                            % (name, expect_errors, got_e, expect_warns, got_w))
    if failures:
        print("self-test 失败 %d/%d：" % (len(failures), len(cases)))
        print("\n".join(failures))
        return 1
    print("self-test 通过：%d 个用例" % len(cases))
    return 0


# ---------------------------------------------------------------- CLI

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="校验 Markdown 中的 mermaid 语义规则（L-1/L-2/L-4/L-11、"
                    "S-1/S-2、S-7、S-9、BR锚；条目号权威=mermaid-quality SKILL.md）")
    parser.add_argument("file", nargs="?", help="Markdown 文件路径")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="输出机读 JSON 报告")
    parser.add_argument("--self-test", action="store_true",
                        help="用内置合法/非法样例验证脚本本身")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if not args.file:
        parser.print_help()
        return 2

    path = os.path.abspath(args.file)
    if not os.path.isfile(path):
        print("找不到文件：%s" % path, file=sys.stderr)
        return 2
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        print("文件读取失败：%s" % e, file=sys.stderr)
        return 2

    report = check_diagrams(text)
    if args.as_json:
        print(json.dumps({
            "file": path,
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
