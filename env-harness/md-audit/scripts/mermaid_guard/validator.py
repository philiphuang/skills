import os
import re
import tempfile
import subprocess
from typing import List, Tuple, Optional

def extract_mermaid_blocks(content: str) -> List[Tuple[int, str]]:
    """
    从 Markdown 内容中提取所有 Mermaid 代码块

    Returns:
        List of (block_index, mermaid_code) tuples
    """
    pattern = r'```mermaid\n([\s\S]*?)\n```'
    matches = re.finditer(pattern, content)

    blocks = []
    for idx, match in enumerate(matches, start=1):
        mermaid_code = match.group(1)
        blocks.append((idx, mermaid_code))

    return blocks


# mmdc 已知坑：部分图类型（gitGraph/pie 等实测）语法错时 exit 0，
# 但产出的 SVG 内嵌 mermaid 渲染失败块（class="error-text" + "Syntax error in text"）。
# 只看 returncode 会漏判，必须再查 SVG 内容（mermaid-quality 校验闭环坑①）。
SVG_ERROR_MARKERS = ('class="error-text"', "Syntax error in text")


def _svg_contains_error(svg_path: str) -> bool:
    try:
        with open(svg_path, encoding='utf-8') as f:
            svg = f.read()
    except OSError:
        # 读不到内容时按无错误处理，不让 IO 噪声变成假阳性
        return False
    return any(marker in svg for marker in SVG_ERROR_MARKERS)


def validate_mermaid_block(mermaid_code: str) -> Tuple[bool, Optional[dict]]:
    """
    验证单个 Mermaid 代码块

    Returns:
        (is_valid, error_report) tuple
    """
    # 创建临时文件
    with tempfile.NamedTemporaryFile(mode='w', suffix='.mmd', delete=False, encoding='utf-8') as f:
        temp_file = f.name
        f.write(mermaid_code)

    # 创建临时输出文件（SVG 文本可查内容，PNG 不可——校验阶段用 SVG）
    temp_output = tempfile.NamedTemporaryFile(suffix='.svg', delete=False).name

    try:
        # 调用 mmdc 验证
        result = subprocess.run(
            ['npx', 'mmdc', '-i', temp_file, '-o', temp_output],
            capture_output=True,
            text=True,
            timeout=5
        )

        if result.returncode != 0:
            return False, {
                'block': 0,
                'message': result.stderr[:200] if result.stderr else result.stdout[:200],
                'error_type': 'parse_error'
            }

        # exit 0 不代表通过：mmdc 对部分图类型语法错仍 exit 0 但 SVG 内嵌 error-text
        if _svg_contains_error(temp_output):
            return False, {
                'block': 0,
                'message': 'mmdc exit 0 但 SVG 内嵌渲染错误（Syntax error in text）',
                'error_type': 'svg_embedded_error'
            }

        return True, None

    except subprocess.TimeoutExpired:
        return False, {
            'block': 0,
            'message': 'mmdc 验证超时（5秒）',
            'error_type': 'timeout'
        }
    finally:
        # 清理临时文件
        if os.path.exists(temp_file):
            os.unlink(temp_file)
        if os.path.exists(temp_output):
            os.unlink(temp_output)
