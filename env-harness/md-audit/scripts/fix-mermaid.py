#!/usr/bin/env python3
"""
fix-mermaid.py - Mermaid 验证和修复 CLI 工具

用法:
    fix-mermaid.py check <file>  - 验证 Mermaid 语法，返回 0(有效) 或 1(错误)
    fix-mermaid.py fix <file>    - 自动修复文件，返回 0(成功) 或 1(失败)
"""
import argparse
import sys
from pathlib import Path
from typing import Tuple, List

# 添加项目根目录到 Python 路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from mermaid_guard.validator import extract_mermaid_blocks, validate_mermaid_block
from mermaid_guard.auto_fixer import AutoFixer


def check_file(file_path: str) -> Tuple[int, List[dict]]:
    """
    检查文件的 Mermaid 语法

    Args:
        file_path: 文件路径

    Returns:
        (exit_code, errors) tuple
        - exit_code: 0 表示有效，1 表示有错误
        - errors: 错误列表
    """
    path = Path(file_path)

    # 检查文件是否存在
    if not path.exists():
        print(f"错误: 文件不存在: {file_path}", file=sys.stderr)
        return 1, []

    # 读取文件内容
    try:
        with open(path, 'r', encoding='utf-8') as f:
            content = f.read()
    except Exception as e:
        print(f"错误: 无法读取文件 {file_path}: {e}", file=sys.stderr)
        return 1, []

    # 提取所有 Mermaid 块
    blocks = extract_mermaid_blocks(content)

    if not blocks:
        # 没有 Mermaid 块，视为有效
        print(f"✓ {file_path}: 未找到 Mermaid 代码块，视为有效")
        return 0, []

    # 验证每个块
    all_errors = []
    for block_idx, mermaid_code in blocks:
        is_valid, error = validate_mermaid_block(mermaid_code)
        if not is_valid:
            error['block'] = block_idx
            all_errors.append(error)

    # 报告结果
    if all_errors:
        error_count = len(all_errors)
        print(f"✗ {file_path}: 发现 {error_count} 个错误")
        for error in all_errors:
            block_num = error.get('block', 0)
            message = error.get('message', '未知错误')[:100]  # 限制长度
            print(f"  块 #{block_num}: {message}")
        return 1, all_errors
    else:
        print(f"✓ {file_path}: 所有 Mermaid 代码块有效 ({len(blocks)} 个块)")
        return 0, []


def fix_file(file_path: str) -> Tuple[int, List[str]]:
    """
    修复文件中的 Mermaid 问题

    Args:
        file_path: 文件路径

    Returns:
        (exit_code, fixes_applied) tuple
        - exit_code: 0 表示成功，1 表示失败
        - fixes_applied: 应用的修复列表
    """
    path = Path(file_path)

    # 检查文件是否存在
    if not path.exists():
        print(f"错误: 文件不存在: {file_path}", file=sys.stderr)
        return 1, []

    # 先检查文件
    print(f"检查文件: {file_path}")
    exit_code, errors = check_file(file_path)

    if exit_code == 0:
        print("✓ 文件已经有效，无需修复")
        return 0, []

    # 应用修复
    print(f"应用自动修复...")
    fixer = AutoFixer()
    success, fixes_applied = fixer.fix_file(file_path)

    if not success:
        print(f"✗ 修复失败: {file_path}", file=sys.stderr)
        return 1, []

    # 报告应用的修复
    if fixes_applied:
        print(f"✓ 应用了 {len(fixes_applied)} 个修复:")
        for fix in fixes_applied:
            print(f"  - {fix}")
    else:
        print("  未应用任何修复")

    # 再次检查
    print(f"重新检查...")
    exit_code_after, errors_after = check_file(file_path)

    if exit_code_after == 0:
        print("✓ 修复成功: 文件现在有效")
        return 0, fixes_applied
    else:
        error_count = len(errors_after)
        print(f"⚠ 修复完成，但仍有 {error_count} 个错误需要手动处理")
        return 1, fixes_applied


def main():
    """主函数"""
    parser = argparse.ArgumentParser(
        description='Mermaid 验证和修复工具',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  %(prog)s check document.md       # 检查文件
  %(prog)s fix document.md         # 修复文件
  %(prog)s check docs/*.md         # 检查多个文件（需要 shell 扩展）
        """
    )

    parser.add_argument(
        'command',
        choices=['check', 'fix'],
        help='命令: check(验证) 或 fix(修复)'
    )

    parser.add_argument(
        'file',
        help='要处理的 Markdown 文件'
    )

    args = parser.parse_args()

    # 执行命令
    if args.command == 'check':
        exit_code, _ = check_file(args.file)
        sys.exit(exit_code)
    elif args.command == 'fix':
        exit_code, _ = fix_file(args.file)
        sys.exit(exit_code)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == '__main__':
    main()
