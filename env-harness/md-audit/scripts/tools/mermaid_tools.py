"""Mermaid tools - tool registry and repair functions"""
import re
from typing import Dict, List, Callable, Any

# 工具注册表
_TOOLS: Dict[str, Dict[str, Any]] = {}


def register_tool(func: Callable) -> Callable:
    """装饰器：注册工具到注册表

    Args:
        func: 被装饰的函数

    Returns:
        Callable: 原函数（不变）
    """
    tool_id = func.__name__

    if not hasattr(func, '_tool_meta'):
        # 从函数名生成工具元数据
        _TOOLS[tool_id] = {
            "id": tool_id,
            "name": tool_id.replace('_', ' ').title(),
            "description": func.__doc__ or "",
            "applicable_errors": ["parse_error", "syntax_error"],
            "complexity": "simple"
        }
    else:
        _TOOLS[func._tool_meta.get('id', tool_id)] = func._tool_meta

    return func


def get_tool_descriptions() -> List[Dict[str, Any]]:
    """获取所有工具的描述

    Returns:
        List[Dict[str, Any]]: 工具描述列表，每个元素包含工具的元数据
    """
    return list(_TOOLS.values())


@register_tool
def fix_subgraph_space(mermaid_code: str) -> str:
    """
    修复 subgraph 语法：在 'subgraph' 和 ID 之间添加空格

    适用错误：parse_error, syntax_error
    复杂度：simple

    示例：
        before: subgraph并行审核
        after:  subgraph 并行审核

    注意：
        - 只匹配行首的 subgraph 关键字，避免修改节点文本中的 subgraph
        - 例如：A[subgraph开始] --> B 不会被修改
    """
    # 只匹配行首的 subgraph 关键字（允许前面有空白字符）
    # 使用 ^ 和 MULTILINE 标志确保只匹配行首
    pattern = r'^(\s*)subgraph(?=\S)'
    return re.sub(pattern, r'\1subgraph ', mermaid_code, flags=re.MULTILINE)


@register_tool
def fix_decision_braces(mermaid_code: str) -> str:
    """
    修复决策节点花括号：移除箭头标签中的花括号

    适用错误：parse_error, syntax_error
    复杂度：simple

    示例：
        before: P -->|{新用户?} P2{存量用户?}
        after:  P --> P2{存量用户?}

    注意：
        - 只移除箭头标签中的花括号（即 |{...} 格式）
        - 保留决策节点名的花括号（如 P{决策?}）
        - 保留节点文本中的花括号（如 A[Text {with braces}]）
    """
    lines = mermaid_code.split('\n')
    fixed_lines = []

    for line in lines:
        # 移除箭头标签中的花括号：|{...} 格式
        # 使用非贪婪匹配，确保只匹配标签部分
        # Pattern: | 后跟 {，然后是任意内容（非贪婪），最后是 }
        fixed_line = re.sub(r'\|\{[^}]*\}', '', line)
        fixed_lines.append(fixed_line)

    return '\n'.join(fixed_lines)


@register_tool
def fix_color_values(mermaid_code: str) -> str:
    """
    移除或简化复杂的颜色值格式

    适用错误：parse_error, syntax_error
    复杂度：simple

    策略：移除所有 style 和 classDef 语句，避免 mmdc 兼容性问题

    示例：
        before: A --> B\\nstyle A fill:#e1f5e1
        after:  A --> B\\n\\n

    注意：
        - 移除所有 style 语句（包括缩进的）
        - 移除所有 classDef 语句
        - 保留注释（%% 开头的行）
        - 保留其他所有内容
    """
    lines = mermaid_code.split('\n')
    fixed_lines = []

    for line in lines:
        # 跳过 style 和 classDef 行
        # 使用 startswith 确保精确匹配行首（去除缩进后）
        stripped = line.strip()
        if stripped.startswith(('style ', 'classDef ')):
            # 替换为空行，保持行数
            fixed_lines.append('')
        else:
            fixed_lines.append(line)

    return '\n'.join(fixed_lines)


__all__ = ['get_tool_descriptions', 'register_tool', 'fix_subgraph_space', 'fix_decision_braces', 'fix_color_values', 'fix_unclosed_node_quotes']


@register_tool
def fix_unclosed_node_quotes(mermaid_code: str) -> str:
    """
    修复节点文本中未闭合的引号
    
    适用错误：parse_error, syntax_error
    复杂度：simple
    
    策略：
    1. 检测模式：["text] （有闭合括号但无闭合引号）
    2. 修复为：["text"]
    
    示例：
        before: M --> N["SUBSCRIBED<br>订购完成]
        after:  M --> N["SUBSCRIBED<br>订购完成"]
    
    注意：
    - 仅修复明确的情况：] 后没有 " 的节点定义
    - 保留已经正确闭合的节点
    """
    pattern = r'\["([^"]*)\]'  # 匹配 ["text]
    return re.sub(pattern, r'["\1"]', mermaid_code)

