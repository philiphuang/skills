# scripts/mermaid_guard/auto_fixer.py
"""
自动修复器 - 修复单个文件中的 Mermaid 问题
"""
import re
from typing import List, Tuple
from mermaid_guard.validator import extract_mermaid_blocks
from mermaid_guard.mermaid_tools import (
    remove_text_from_arrow,
    fix_double_equals_arrow,
    fix_missing_node_quotes,
    fix_trailing_commas,
    apply_fix
)


class AutoFixer:
    """
    自动修复器 - 应用简单修复工具到单个文件
    """

    # 所有可用的简单修复工具
    SIMPLE_FIXES = [
        remove_text_from_arrow,
        fix_double_equals_arrow,
        fix_missing_node_quotes,
        fix_trailing_commas,
    ]

    def fix_file(self, file_path: str) -> Tuple[bool, List[str]]:
        """
        修复文件

        Args:
            file_path: 文件路径

        Returns:
            (success, fixes_applied) tuple
            - success: 是否成功修复
            - fixes_applied: 应用的修复列表
        """
        fixes_applied = []
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()

            fixed_content, content_fixes = self.fix_content(content)
            fixes_applied.extend(content_fixes)

            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(fixed_content)

            return True, fixes_applied
        except Exception as e:
            print(f"修复文件失败 {file_path}: {e}")
            return False, fixes_applied

    def fix_content(self, content: str) -> Tuple[str, List[str]]:
        """
        修复内容中的所有 Mermaid 块

        Args:
            content: Markdown 内容

        Returns:
            (fixed_content, fixes_applied) tuple
            - fixed_content: 修复后的内容
            - fixes_applied: 应用的修复列表
        """
        # 提取所有 Mermaid 块
        blocks = extract_mermaid_blocks(content)

        if not blocks:
            return content, []

        # 从后向前替换（避免位置偏移）
        fixed_content = content
        offset = 0
        all_fixes = []

        # 获取所有匹配的位置
        pattern = r'```mermaid\n([\s\S]*?)\n```'
        matches = list(re.finditer(pattern, content))

        for match in matches:
            # 获取原始代码块
            original_block = match.group(0)
            mermaid_code = match.group(1)

            # 应用所有简单修复
            fixed_mermaid, fixes = self._apply_all_simple_fixes(mermaid_code)
            all_fixes.extend(fixes)

            # 构建修复后的代码块
            fixed_block = f'```mermaid\n{fixed_mermaid}\n```'

            # 替换
            fixed_content = fixed_content.replace(original_block, fixed_block, 1)

        return fixed_content, all_fixes

    def _apply_all_simple_fixes(self, mermaid_code: str) -> Tuple[str, List[str]]:
        """
        应用所有简单修复工具

        Args:
            mermaid_code: Mermaid 代码

        Returns:
            (fixed_code, fixes_applied) tuple
            - fixed_code: 修复后的代码
            - fixes_applied: 应用的修复列表
        """
        fixed = mermaid_code
        all_fixes = []

        for fix_func in self.SIMPLE_FIXES:
            fixed, count = apply_fix(fixed, fix_func)
            if count > 0:
                # 记录应用的修复
                fix_name = fix_func.__name__.replace('fix_', '').replace('_', ' ')
                all_fixes.append(f"{fix_name} ({count} time{'s' if count > 1 else ''})")

        return fixed, all_fixes
