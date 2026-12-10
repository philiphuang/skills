# scripts/mermaid_guard/error_parser.py
import re
from typing import Dict, Any, Optional
from dataclasses import dataclass

@dataclass
class ErrorReport:
    """结构化错误报告"""
    block: int
    line: Optional[int]
    error_type: str
    message: str
    suggested_tools: list
    fix_complexity: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "block": self.block,
            "line": self.line,
            "error_type": self.error_type,
            "message": self.message,
            "suggested_tools": self.suggested_tools,
            "fix_complexity": self.fix_complexity
        }

def parse_mmdc_error(error_output: str, block_index: int) -> Optional[ErrorReport]:
    """
    解析 mmdc 错误输出，提取有用的错误信息
    """
    # 提取 "Error:" 开始的部分
    error_start = error_output.find('Error:')
    if error_start == -1:
        return None

    # 提取错误核心内容
    error_section = error_output[error_start:]
    lines = error_section.split('\n')

    # 第一行是主要错误信息
    primary_line = lines[0] if lines else ""

    # 尝试提取行号
    line_match = re.search(r'line (\d+):', primary_line)
    line_num = int(line_match.group(1)) if line_match else None

    # 确定错误类型
    error_type = "parse_error" if "Parse error" in primary_line else "syntax_error"

    return ErrorReport(
        block=block_index,
        line=line_num,
        error_type=error_type,
        message=primary_line.replace('Error: ', '').strip(),
        suggested_tools=[],
        fix_complexity="simple"
    )
