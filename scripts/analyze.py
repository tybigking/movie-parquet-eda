"""探索性分析入口：读取已有 Parquet，重建聚合表、图表和分析报告。"""
import json
import sys
from pathlib import Path

# 让脚本无论从哪个工作目录启动，都能按项目根目录找到 src。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.analysis import export_analysis
from src.data import load_tables


if __name__ == "__main__":
    # load_tables() 返回 (tables, manifest) 二元组；* 是可迭代对象解包，
    # 等价于 export_analysis(tables, manifest)，不是乘法，也不是指针。
    # ensure_ascii=True 将中文转义，可避免部分 Windows 终端出现编码问题。
    print(json.dumps(export_analysis(*load_tables()), ensure_ascii=True, indent=2))
