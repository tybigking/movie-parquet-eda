"""Parquet 构建入口：直接运行 ``python scripts/prepare_data.py``。

本脚本只负责“启动流程和打印摘要”，真正的清洗规则位于 src/data.py。
这种“薄入口 + 核心模块”的结构便于测试和复用。
"""
import json
import sys
from pathlib import Path

# 直接运行 scripts 内的脚本时，Python 默认只把 scripts 放进模块搜索路径。
# 将项目根目录插到 sys.path 最前面，才能稳定导入 src 包。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.data import prepare_data


if __name__ == "__main__":
    # __name__ 只有在本文件被直接执行时才是 "__main__"；被 import 时不会自动运行。
    quality = prepare_data()
    # 字典推导式只挑选需要展示的质量指标，避免终端输出整份超长报告。
    summary = {key: quality[key] for key in ["rows", "matched_credits", "missing_directors", "empty_cast", "sample_flow"]}
    print(json.dumps(summary, ensure_ascii=True, indent=2))
