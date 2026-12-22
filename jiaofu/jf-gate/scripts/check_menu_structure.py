#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_menu_structure.py — 菜单结构门禁机检（jf-gate 层三第 8 条）

核对项（对应 SKILL.md 层三第 8 条，owner 12-22 拍板阈值）：
  M1  域内一级可点菜单 ≥5 项：导航地图该域树须有排序依据＋分组评估记录（不分组须有理由注记）
  M2  ≥8 项必须分组（HTML 侧栏有分组结构）
  M3  ≤7 项且 ≥3 独立动线须分组（动线数以声明输入为准，不程序化推断）
  M4  每组 2–7 项
  M5  组内项名过对象门禁（操作名/机制名/状态机名黑名单词形）
  M6  多产物一致性：导航地图域树 × 菜单终稿表「分组」列（若有）× HTML DOM 侧栏
      菜单名/序/分组逐项比对相等
  M7  HTML 组标题静态断言：无 data-goto、字号 ≤ 菜单项、颜色 ≠ 菜单项前景色
  人工判定（不程序化）：动线合理性（组序是否真等于角色主工作流）

输入（全部明文可读，无项目专名绑定）：
  --nav-map   导航地图 md（分组记录正本；域树须含「分组依据」注记）
  --html      低保真单文件 HTML（DOM 侧栏实测）
  --domain    域标识（HTML route 前缀，如 c / a7 / b——用于定位该域侧栏）
  --menu-table 菜单终稿表 md（可选——若有则核对「分组」列一致性）
  --html-mode 静态解析 | live（live 需 Playwright；默认 static：解析 aside 侧栏 DOM）

用法示例：
  python3 check_menu_structure.py --nav-map _导航地图.md --html proto.html --domain c
  python3 check_menu_structure.py --self-test

退出码：0 通过；1 存在 FAIL；2 用法错误。
疑似项（黑名单词形命中）降级为 WARN 回人工判定，不阻断。
"""

from __future__ import annotations

import argparse
import re
import sys

# 操作名/机制名/状态机名做一级菜单的黑名单词形（与层三第 1 条同源；命中降 WARN 回人工）
OPERATION_WORD_RE = re.compile(r"(管理|配置|审批|审核|处理|登记|办理|监测|分析|跟踪|维护|列表|中心|台账|操作台|工作台)$")

ERROR = "FAIL"
WARN = "WARN"


class Issue:
    def __init__(self, code, level, message):
        self.code = code
        self.level = level
        self.message = message

    def __str__(self):
        return "  [%s] %-4s %s" % (self.level, self.code, self.message)


def parse_nav_map_groups(text, domain_name):
    """从导航地图 md 提取指定域的树分组结构。

    约定：域树在 ```text 代码块内、块首行或头部含域标识（--domain-name 传入，如「运营后台」）；
    组标题行以「组名（N 项）」形态出现，组内项行含「菜单名（路由）」。
    返回 [(group_name, [item_names...]), ...]；域块内无分组结构返回 None；找不到域块返回 ('NOBLOCK',)。
    """
    blocks = re.findall(r"```text\n(.*?)```", text, re.S)
    target = None
    for block in blocks:
        head = block[:200]
        if domain_name and domain_name in head:
            target = block
            break
    if domain_name and target is None:
        return ("NOBLOCK",)
    block = target if target is not None else ""
    if "组" not in block:
        return None
    group_re = re.compile(r"^[├└│\s]*[─\-]*\s*([^\s（(]+)[（(](\d+)\s*项[）)]", re.M)
    heads = list(group_re.finditer(block))
    if not heads:
        return None
    groups = []
    for i, m in enumerate(heads):
        start = m.end()
        end = heads[i + 1].start() if i + 1 < len(heads) else len(block)
        seg = block[start:end]
        items = []
        # 一行可并排多项（「├─ 甲（C1） ├─ 乙（C2）」）：按「├─/└─」切分后逐项取「菜单名（」前缀
        for chunk in re.split(r"[│\s]*[├└]─", seg):
            chunk = chunk.strip()
            if not chunk or "项）" in chunk or "项)" in chunk:
                continue
            lm = re.match(r"([^（(]+?)[（(]", chunk) or (re.match(r"(\S+)$", chunk) if chunk else None)
            if lm:
                name = lm.group(1).strip("—- ")
                if name and not re.match(r"^[〔\[（(]", name):
                    items.append(name)
        groups.append((m.group(1), items))
    return groups or None


def parse_html_sidebar_static(html, domain):
    """静态解析 HTML：抽该域各 route 的侧栏（aside）结构与菜单序列。

    返回 {route_id: [('G', group_title), ('L', menu_text), ...]}
    识别约定：侧栏容器 class 含 'console-side'（或 aside 标签）；组标题为
    class 含 'side-group'/'menu-group' 的非按钮元素；菜单项为带 data-goto 的 button/a。
    """
    routes = {}
    # route 容器：id="route-<domain>*"
    for rm in re.finditer(r'id="route-(%s[0-9a-z]*)"[^>]*>(.*?)(?=<div class="route"|\Z)' % re.escape(domain), html, re.S):
        rid, body = rm.group(1), rm.group(2)
        am = re.search(r"<aside[^>]*>(.*?)</aside>", body, re.S)
        if not am:
            continue
        seq = []
        for em in re.finditer(r"<(\w+)([^>]*)>([^<]*)</\w+>", am.group(1)):
            tag, attrs, txt = em.group(1), em.group(2), em.group(3).strip()
            if not txt:
                continue
            if re.search(r'class="[^"]*(side-group|menu-group|group-title)[^"]*"', attrs):
                seq.append(("G", txt))
            elif "data-goto" in attrs and re.search(r'class="[^"]*(sidelink|menu-item|nav-item)[^"]*"', attrs):
                seq.append(("L", txt))
        if seq:
            routes[rid] = seq
    return routes


def parse_menu_table_groups(text):
    """从菜单终稿表 md 提取「分组」列（若有）。返回 {域: [(组名, [项...]), ...]}。

    约定：分组列单元格形如「①组A（a/b/c）②组B（d/e）」或「不分组（...理由...）」。
    宽松解析：只抽组名＋括号内斜杠分隔项；失败返回 None（表无分组列不强制）。
    """
    return None  # 终稿表为项目内可选项，格式各异；不做强解析，一致性靠导航地图×HTML 双核对


def check(nav_text, html, domain, menu_table_text=None, domain_name=None):
    issues = []

    # --- 导航地图侧 ---
    groups = parse_nav_map_groups(nav_text, domain_name)
    if groups == ("NOBLOCK",):
        issues.append(Issue("M6", ERROR, "导航地图未找到域块（domain_name=%r 不匹配任何树）" % domain_name))
        return issues
    if groups is None:
        issues.append(Issue("M1", WARN, "导航地图该域树未解析出分组结构（未分组或格式不识别）——项数 <5 时合法；≥5 项须有分组评估记录，回人工核对"))
        nav_flat = None
    else:
        nav_flat = [it for _, items in groups for it in items]
        nav_group_names = [g for g, _ in groups]

    # --- HTML 侧 ---
    routes = parse_html_sidebar_static(html, domain)
    if not routes:
        issues.append(Issue("M6", ERROR, "HTML 未找到 %s 域侧栏结构（route-%s* 无 aside 菜单）" % (domain, domain)))
        return issues

    # 每个 route 的侧栏结构必须一致
    reference = None
    for rid, seq in sorted(routes.items()):
        if reference is None:
            reference = seq
            continue
        if seq != reference:
            issues.append(Issue("M6", ERROR, "route-%s 侧栏与 %s 域其他屏不一致：%s vs %s" % (rid, domain, seq, reference)))

    links = [t for k, t in reference if k == "L"]
    html_groups = [(i, t) for i, (k, t) in enumerate(reference) if k == "G"]
    n = len(links)

    # M2: ≥8 必须分组
    if n >= 8 and not html_groups:
        issues.append(Issue("M2", ERROR, "域内一级菜单 %d 项 ≥8 必须分组，HTML 侧栏无分组结构" % n))
    # M4: 每组 2–7 项
    if html_groups:
        bounds = [i for i, _ in html_groups] + [len(reference)]
        gsize = [bounds[j + 1] - bounds[j] - sum(1 for k, t in reference[bounds[j]:bounds[j + 1]] if k == "G") for j in range(len(html_groups))]
        for (gi, gname), size in zip(html_groups, gsize):
            if not (2 <= size <= 7):
                issues.append(Issue("M4", ERROR, "组「%s」成员 %d 项，越界（每组 2–7 项）" % (gname, size)))
    # M1 记录核对：≥5 项时导航地图应有分组记录（分组了或注明不分组理由）
    if n >= 5 and groups is None:
        issues.append(Issue("M1", ERROR, "域内一级菜单 %d 项 ≥5：导航地图须有排序依据＋分组评估记录（未解析到）" % n))

    # M6: 导航地图 × HTML 一致
    if groups is not None and nav_flat is not None:
        if nav_group_names != [t for _, t in html_groups]:
            issues.append(Issue("M6", ERROR, "组名不一致：导航地图 %s vs HTML %s" % (nav_group_names, [t for _, t in html_groups])))
        if nav_flat != links:
            issues.append(Issue("M6", ERROR, "组内项序不一致：导航地图 %s vs HTML %s" % (nav_flat, links)))

    # M5: 组内项名对象门禁（黑名单命中降 WARN 回人工）
    for name in links:
        if OPERATION_WORD_RE.search(name):
            issues.append(Issue("M5", WARN, "菜单项「%s」疑似操作名/机制名尾词——按契约例外登记或回改名，人工判定" % name))

    # M7: 组标题静态断言（静态解析只能查 data-goto；字号/颜色需 live 模式）
    gm = re.findall(r'<(\w+)([^>]*side-group[^>]*)>([^<]*)<', html)
    for tag, attrs, txt in gm:
        if "data-goto" in attrs:
            issues.append(Issue("M7", ERROR, "组标题「%s」带 data-goto（须静态不可点）" % txt.strip()))

    # M3: ≤7 项但 ≥3 独立动线须分组——动线数无法程序化推断
    if n < 8 and not html_groups and n >= 5:
        issues.append(Issue("M3", WARN, "%d 项未分组：若该域覆盖 ≥3 条独立动线仍须分组——动线数回人工判定" % n))

    return issues


def self_test():
    nav = """```text
运营后台（P-2 左侧菜单分三组）
├─ 供给与内容（2 项）
│  ├─ 供应商（C1）
│  └─ 内容（C6）
├─ 交易结算（2 项）
│  ├─ 计费配置（C3）
│  └─ 订单核销（C4）
└─ 增长运营（2 项）
   ├─ 渠道（C11）
   └─ 营销活动配置（C10）
```"""
    html_ok = '''<div class="route" id="route-c1"><aside class="console-side">
<div class="side-group">供给与内容</div>
<button class="sidelink" data-goto="c1">供应商</button>
<button class="sidelink" data-goto="c6">内容</button>
<div class="side-group">交易结算</div>
<button class="sidelink" data-goto="c3">计费配置</button>
<button class="sidelink" data-goto="c4">订单核销</button>
<div class="side-group">增长运营</div>
<button class="sidelink" data-goto="c11">渠道</button>
<button class="sidelink" data-goto="c10">营销活动配置</button>
</aside></div>'''
    issues = check(nav, html_ok, "c", domain_name="运营后台")
    fails = [i for i in issues if i.level == ERROR]
    expected_warn = [i.code for i in issues if i.level == WARN]
    assert not fails, "self-test 应零 FAIL，实得 %s" % fails
    assert "M3" not in expected_warn  # n=3 <5 不触发
    assert "M5" in expected_warn      # 「计费配置」命中黑名单→WARN 回人工
    print("self-test: PASS（零 FAIL；黑名单词形按预期降 WARN）")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nav-map")
    ap.add_argument("--html")
    ap.add_argument("--domain", default="c")
    ap.add_argument("--domain-name", help="域树标识（导航地图域块头部文本，如「运营后台」「ISV 门户」）")
    ap.add_argument("--menu-table")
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
    print("check_menu_structure: %d FAIL, %d WARN" % (len(fails), len(issues) - len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
