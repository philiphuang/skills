# md-audit

检查并自动修复 Markdown 文档中的 Mermaid 语法错误；语义质量校验（元话术/粒度/返回发起方等，规则权威=mermaid-quality skill）只报不修。

## 安装

### 1. 安装 Skill

```bash
# 方式一：复制到本地 Claude skills 目录
cp -r dist/md-audit ~/.claude/skills/md-audit

# 方式二：使用项目部署脚本
bash scripts/deploy.sh md-audit --target ~/.claude/skills/md-audit
```

### 2. 安装依赖

```bash
npm install -g @mermaid-js/mermaid-cli
```

### 3. 配置 Hook

复制 Hook 模板到目标项目：

```bash
# PostToolUse Hook（自动修复）
cp ~/.claude/skills/md-audit/assets/posttooluse /path/to/project/.claude/hooks/posttooluse

# Pre-commit Hook（提交前检查）
cp ~/.claude/skills/md-audit/assets/pre-commit-mermaid /path/to/project/.claude/hooks/pre-commit-mermaid
```

修改 Hook 中的 `<SKILL_PATH>` 为实际安装路径，例如：

```bash
python ~/.claude/skills/md-audit/scripts/fix-mermaid.py fix "$FILE"
```

## 使用

### 检查文档

```bash
python ~/.claude/skills/md-audit/scripts/fix-mermaid.py check docs/prd.md
```

### 修复文档

```bash
python ~/.claude/skills/md-audit/scripts/fix-mermaid.py fix docs/prd.md
```

### 语义校验（check_diagrams.py）

检查元话术（L-1）、粒度门禁（L-2）、返回发起方（L-4）、布局方向（L-11）、标签特殊字符与全角（S-1/S-2）、stateDiagram 冒号边（S-7）、participant 声明（S-9）、BR 锚一致性。条目号权威=mermaid-quality SKILL.md；只报不自动修；ERROR 拦提交（pre-commit 链已挂）、WARN 只计数。

```bash
python ~/.claude/skills/md-audit/scripts/mermaid_guard/check_diagrams.py docs/prd.md
python ~/.claude/skills/md-audit/scripts/mermaid_guard/check_diagrams.py docs/prd.md --json
python ~/.claude/skills/md-audit/scripts/mermaid_guard/check_diagrams.py --self-test
```

## 测试

```bash
cd ~/.claude/skills/md-audit
python3 -m pytest tests/ -v
```

## 工具库

| 工具 | 修复内容 |
|------|---------|
| `fix_subgraph_space` | `subgraph` 后缺少空格 |
| `fix_decision_braces` | 箭头标签中的花括号 |
| `fix_color_values` | `style` / `classDef` 语句 |
| `fix_unclosed_node_quotes` | 节点文本未闭合引号 |

## 相关文档

- [Mermaid 自动修复工作法](../src/md-audit/实现参考/mermaid-auto-fix-工作法.md)
- [MD 评审工作法](../src/md-audit/参考文档/MD评审工作法.md)
- [TDD 实现计划](../src/md-audit/实现参考/2026-06-13-mermaid-auto-fix-tdd-plan.md)
