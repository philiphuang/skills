#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_ben_hierarchy.py — 对象层级保持门禁机检（jf-gate 层三第 11 条，issue #289）

核对项（对应 SKILL.md 层三第 11 条）：
  H1  导航地图该域树含「BEN 层级锚」注记（实体名/父实体名对，来源 MRD BEN 块）
  H2  层级锚可解析出父子对（父子/绑定/归属/挂靠词形），且父实体自身须在同域菜单或层级锚内可寻
  H3  HTML 侧栏一级菜单中，父子对**摊平为平级顶层入口**＝硬 FAIL（例外须有注记）
  H4  例外注记核对：摊平项所在域树旁须有「多对多引用」或「高频独立操作/权限隔离」类理由注记
  H5  多屏一致性：同域各 route 侧栏层级结构一致（与 check_menu_structure 同口径）
  人工判定（不程序化）：层级锚与 MRD BEN 块的真实一致性（依赖 MRD 源文档核对）

输入（全部明文可读，无项目专名绑定）：
  --nav-map   导航地图 md（层级锚正本；域树代码块＋域块旁注记段）
  --html      低保真单文件 HTML（DOM 侧栏实测）
  --domain    域标识（HTML route 前缀，如 c / a7 / b——用于定位该域侧栏）
  --domain-name 域树标识（导航地图域块头部文本，如「运营后台」）

用法示例：
  python3 check_ben_hierarchy.py --nav-map _导航地图.md --html proto.html --domain c --domain-name 运营后台
  python3 check_ben_hierarchy.py --self-test

退出码：0 通过；1 存在 FAIL；2 用法错误。
层级锚未登记＝WARN（上游契约缺口，回导航地图补锚），不与 HTML 比对。

层级锚体例（域树代码块或其旁注记段内，每行一条）：
  层级锚：实体名 ⊃ 子实体名
  层级锚：试用 Key 批次 ⊂ 营销活动
例外注记体例（域块旁正文）：
  层级例外：子实体名（多对多引用｜或｜高频独立操作/权限隔离——理由文本）
"""

from __future__ import annotations

import argparse
import re
import sys

ERROR = "FAIL"
WARN = "WARN"

CONTAINS_RE = re.compile(r"层级锚[：:]\s*(.+?)\s*[⊃⊇>]\s*(.+?)\s*$", re.M)
CHILD_RE = re.compile(r"层级锚[：:]\s*(.+?)\s*[⊂<]\s*(.+?)\s*$", re.M)
EXCEPT_RE = re.compile(r"层级例外[：:]\s*(.+?)[（(]\s*(多对多引用|高频独立操作|权限隔离)")


class Issue:
    def __init__(self, code, level, message):
        self.code = code
        self.level = level
        self.message = message

    def __str__(self):
        return "  [%s] %-4s %s" % (self.level, self.code, self.message)


def find_domain_block(text, domain_name):
    """返回导航地图中 domain_name 命中的域树代码块及其后注记段（找得到返回 (block, tail, True)；
    未传 domain_name 返回 (None, None, False)；找不到返回 (None, None, True)。"""
    blocks = re.findall(r"```text\n(.*?)```", text, re.S)
    if not domain_name:
        return None, None, False
    for block in blocks:
        if domain_name in block[:200]:
            idx = text.find(block) + len(block)
            tail = text[idx: idx + 2500]
            tail = re.split(r"\n#{2,3} |\n```", tail)[0]
            tail = tail.replace("```", "")
            return block, tail, True
    return None, None, True


def parse_hierarchy_anchors(block, tail):
    """从域树块＋旁注记段提取层级锚与例外注记。
    返回 (pairs, exceptions)：pairs＝[(child, parent), ...]；exceptions＝{child: 理由词}。"""
    scope = (block or "") + "\n" + (tail or "")
    pairs = []
    for m in CONTAINS_RE.finditer(scope):
        pairs.append((m.group(2).strip("（）()。；;"), m.group(1).strip()))
    for m in CHILD_RE.finditer(scope):
        pairs.append((m.group(1).strip("（）()。；;"), m.group(2).strip()))
    exceptions = {m.group(1): m.group(2) for m in EXCEPT_RE.finditer(scope)}
    return pairs, exceptions


def parse_html_sidebar_static(html, domain):
    """静态解析 HTML：抽该域各 route 侧栏的一级菜单文本序列（复用
    check_menu_structure.parse_html_sidebar_static 的识别约定，此处只取菜单项文本）。"""
    from check_menu_structure import parse_html_sidebar_static as _parse

    routes = _parse(html, domain)
    return {rid: [t for k, t in seq if k == "L"] for rid, seq in routes.items()}


def check(nav_text, html, domain, domain_name=None):
    issues = []
    module_dir = None  # 兼容 import

    block, tail, found = find_domain_block(nav_text, domain_name)
    if found and block is None:
        issues.append(Issue("H1", ERROR, "导航地图未找到域块（domain_name=%r 不匹配任何树）" % domain_name))
        return issues

    pairs, exceptions = parse_hierarchy_anchors(block, tail)

    # H1: 层级锚登记
    if not pairs:
        issues.append(Issue("H1", WARN, "该域未登记 BEN 层级锚（实体名＋父实体名）——上游契约缺口，回导航地图补锚后再比对"))
        anchors_present = False
    else:
        anchors_present = True

    # HTML 侧
    routes = parse_html_sidebar_static(html, domain)
    if not routes:
        issues.append(Issue("H3", ERROR, "HTML 未找到 %s 域侧栏结构（route-%s* 无 aside 菜单）" % (domain, domain)))
        return issues

    # H5: 多屏一致性
    reference = None
    for rid, links in sorted(routes.items()):
        if reference is None:
            reference = links
            continue
        if links != reference:
            issues.append(Issue("H5", ERROR, "route-%s 侧栏与 %s 域其他屏菜单序列不一致" % (rid, domain)))

    if not anchors_present:
        return issues  # 无锚不做摊平比对

    # H2: 父实体可寻（父在同域菜单项，或自身也是某条层级锚的子位——多级链）
    child_set = {c for c, _ in pairs}
    for child, parent in pairs:
        if parent not in reference and parent not in child_set:
            issues.append(Issue("H2", WARN, "父实体「%s」不在该域菜单或层级锚内可寻——父子入口形态回人工核对" % parent))

    # H3/H4: 摊平检出＋例外注记
    top_set = set(reference)
    for child, parent in pairs:
        flat = child in top_set and parent in top_set
        if flat:
            if child in exceptions:
                issues.append(Issue("H4", WARN, "「%s ⊂ %s」摊平为平级顶层入口，已按例外登记（%s）——回人工核对判据成立性" % (child, parent, exceptions[child])))
            else:
                issues.append(Issue("H3", ERROR, "BEN 父子「%s ⊃ %s」摊平为平级顶层菜单——须父菜单→子入口或父列表钻取；独立入口须按例外两判据在导航地图注记理由" % (parent, child)))

    return issues


def self_test():
    nav_with_anchor = """```text
运营后台（P-2 左侧菜单）
├─ 营销活动配置（C10）
│  └─ 试用 Key 批次（C9，钻取）
├─ 供应商（C1）
```
层级锚：营销活动配置 ⊃ 试用 Key 批次"""
    nav_flat_ok_exception = """```text
运营后台（P-2 左侧菜单）
├─ 营销活动配置（C10）
├─ 试用 Key 批次（C9）
```
层级锚：营销活动配置 ⊃ 试用 Key 批次
层级例外：试用 Key 批次（高频独立操作——运营单独审批入口）"""
    nav_flat_no_exception = """```text
运营后台（P-2 左侧菜单）
├─ 营销活动配置（C10）
├─ 试用 Key 批次（C9）
```
层级锚：营销活动配置 ⊃ 试用 Key 批次"""
    nav_no_anchor = """```text
运营后台（P-2 左侧菜单）
├─ 供应商（C1）
```"""

    def html(*items):
        buttons = "".join('<button class="sidelink" data-goto="c%d">%s</button>' % (i, t) for i, t in enumerate(items))
        return '<div class="route" id="route-c1"><aside class="console-side">%s</aside></div>' % buttons

    # 用例1：父子同构（子为父菜单组内子入口）——应零 FAIL
    pairs, exc = parse_hierarchy_anchors(nav_with_anchor, "")
    assert ("试用 Key 批次", "营销活动配置") in pairs
    issues = check(nav_with_anchor, html("营销活动配置", "供应商"), "c", domain_name="运营后台")
    fails = [i for i in issues if i.level == ERROR]
    assert not fails, "用例1 应零 FAIL，实得 %s" % fails

    # 用例2：摊平无例外——应 H3 FAIL
    issues = check(nav_flat_no_exception, html("营销活动配置", "试用 Key 批次", "供应商"), "c", domain_name="运营后台")
    assert any(i.code == "H3" and i.level == ERROR for i in issues), "用例2 应出 H3 FAIL"

    # 用例3：摊平有例外登记——H3 不出，H4 WARN
    issues = check(nav_flat_ok_exception, html("营销活动配置", "试用 Key 批次", "供应商"), "c", domain_name="运营后台")
    assert not any(i.code == "H3" for i in issues), "用例3 不应出 H3"
    assert any(i.code == "H4" and i.level == WARN for i in issues), "用例3 应出 H4 WARN"

    # 用例4：无层级锚——H1 WARN，不比对
    issues = check(nav_no_anchor, html("供应商"), "c", domain_name="运营后台")
    assert any(i.code == "H1" and i.level == WARN for i in issues), "用例4 应出 H1 WARN"

    print("self-test: PASS（同构零 FAIL／摊平无例外 H3 FAIL／摊平有例外 H4 WARN／无锚 H1 WARN）")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nav-map")
    ap.add_argument("--html")
    ap.add_argument("--domain", default="c")
    ap.add_argument("--domain-name")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if not args.nav_map or not args.html:
        print(__doc__)
        return 2
    nav_text = open(args.nav_map, encoding="utf-8").read()
    html = open(args.html, encoding="utf-8").read()
    issues = check(nav_text, html, args.domain, domain_name=args.domain_name)
    for i in issues:
        print(i)
    fails = [i for i in issues if i.level == ERROR]
    print("check_ben_hierarchy: %d FAIL, %d WARN" % (len(fails), len(issues) - len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
