---
name: md-audit
description: 检查并自动修复 Markdown 文档中的 Mermaid 语法错误，集成 Claude Code PostToolUse Hook 和 Git Pre-commit Hook。
---

# md-audit

## 用途

`md-audit` 用于在 Claude Code 编辑 Markdown 文档后自动修复 Mermaid 语法错误，并在 Git 提交前拦截含有 Mermaid 语法错误的提交。

## 触发方式

- `/md-audit`
- "检查 md 中的 mermaid 语法"
- "修复 mermaid 语法"

## 核心能力

1. **自动修复机械性 Mermaid 错误**
   - `subgraph` 后缺少空格
   - 箭头标签中的花括号
   - `style` / `classDef` 语句
   - 节点文本未闭合的引号

2. **验证文档**
   - 提取 Markdown 中的所有 Mermaid 代码块
   - 调用 `mmdc` 验证语法（含 SVG 内嵌 error-text 内容检查兜底——mmdc 部分图类型语法错时 exit 0 但 SVG 内嵌渲染失败块）
   - 输出结构化错误报告

3. **语义校验（check_diagrams.py，规则权威=mermaid-quality skill）**
   - 只报不自动修（元话术/粒度/返回发起方是判断题，机器修复易错杀）；机械修复仍归 auto_fixer
   - 实现条目：L-1 元话术禁入图与标题 / L-2 粒度门禁（CP 粗图超 8 节点 ERROR，其他层级 WARN）/ L-4 返回发起方（含 L-6 系统发起、L-7 双发起分段与身份切换豁免）/ L-11 布局方向（>5 节点用 LR → WARN）/ S-1、S-2 标签字符（ASCII 特殊字符未包裹=ERROR，全角未包裹=WARN）/ S-7 stateDiagram 冒号边标签（WARN）/ S-9 participant 声明核对（近义名提示）/ BR 锚一致性（图内引用悬空报错）
   - 报告输出条目号＋图序号＋行号＋违规文本；退出码与 check_mrd.py 一致（0 通过 / 1 有 ERROR / 2 用法错误；WARN 不拦）
   - 单文件用法：`python <SKILL_PATH>/scripts/mermaid_guard/check_diagrams.py <file.md> [--json]`；`--self-test` 用内置样例自验

4. **Hook 集成**
   - PostToolUse Hook：编辑 `.md` 文件后自动修复（机械性）＋语义报告
   - Pre-commit Hook：提交前检查——语法错与语义 ERROR 拦提交，WARN 只计数

## 依赖

- Python 3.8+
- Node.js + `@mermaid-js/mermaid-cli`

## 安装

1. 将本 Skill 安装到 `.claude/skills/md-audit/`
2. 将 `assets/posttooluse` 复制到项目 `.claude/hooks/posttooluse`
3. 将 `assets/pre-commit-mermaid` 复制到项目 `.claude/hooks/pre-commit-mermaid`
4. 修改 Hook 中的 `<SKILL_PATH>` 为实际安装路径

## 使用

```bash
# 检查单个文件（语法）
python <SKILL_PATH>/scripts/fix-mermaid.py check docs/prd.md

# 修复单个文件（机械性自动修复）
python <SKILL_PATH>/scripts/fix-mermaid.py fix docs/prd.md

# 语义校验（元话术/粒度/返回发起方/participant/BR锚——只报不修，条目号见 mermaid-quality）
python <SKILL_PATH>/scripts/mermaid_guard/check_diagrams.py docs/prd.md [--json]
```
