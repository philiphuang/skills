# scripts/mermaid_guard/mermaid_tools.py
"""
简单修复工具 - 可自动应用的机械性修复
"""
import re
from typing import Tuple


def remove_text_from_arrow(mermaid_code: str) -> Tuple[str, int]:
    """
    修复：移除箭头上的文本标签
    例如: A -text-> B  =>  A --> B
    """
    pattern = r'-[^->\n]+->'
    matches = re.findall(pattern, mermaid_code)

    # 替换为 -->
    fixed = re.sub(pattern, '-->', mermaid_code)

    return fixed, len(matches)


def fix_double_equals_arrow(mermaid_code: str) -> Tuple[str, int]:
    """
    修复：将 === 替换为 ==> （加粗箭头）
    例如: A === B  =>  A ==> B
    """
    count = mermaid_code.count('===')
    # 替换为 ==> （加粗箭头）
    fixed = mermaid_code.replace('===', '==>')
    return fixed, count


def fix_missing_node_quotes(mermaid_code: str) -> Tuple[str, int]:
    """
    修复：为带空格的节点添加引号
    例如: My Node  =>  "My Node"
    """
    # 查找未加引号的带空格节点（简化版）
    # 这个修复比较复杂，暂时跳过
    return mermaid_code, 0


def fix_trailing_commas(mermaid_code: str) -> Tuple[str, int]:
    """
    修复：移除末尾的逗号
    """
    # 移除行尾逗号
    lines = mermaid_code.split('\n')
    fixed_lines = []
    count = 0

    for line in lines:
        stripped = line.rstrip()
        if stripped.endswith(',') and not stripped.endswith('+,'):
            fixed_lines.append(stripped[:-1])
            count += 1
        else:
            fixed_lines.append(line)

    return '\n'.join(fixed_lines), count


def apply_fix(code: str, fix_func) -> Tuple[str, int]:
    """
    应用单个修复函数的通用包装器
    """
    try:
        return fix_func(code)
    except Exception:
        # 修复失败时返回原代码
        return code, 0
