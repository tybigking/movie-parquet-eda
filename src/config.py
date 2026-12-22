"""项目路径、配置读取、JSON 工具与数据版本计算。

本文件属于基础工具层，不负责具体业务分析。上层的数据清洗和图表模块会复用这些函数，
从而避免在每个文件中重复写路径、哈希和 JSON 处理逻辑。
"""
from __future__ import annotations  # 延迟求值类型注解，允许使用较新的注解写法而不影响运行速度。

import hashlib
import json
from pathlib import Path

import yaml

# __file__ 是当前文件路径；resolve() 转为绝对路径；parents[1] 表示项目根目录。
# 使用 Path 的 / 运算符拼接路径，比手写 Windows 反斜杠更能跨平台。
ROOT = Path(__file__).resolve().parents[1]


def load_config() -> dict:
    """读取项目根目录的 config.yaml，并返回字典。

    高级语法与功能：
    - ``with`` 是上下文管理器，代码块结束后会自动关闭文件，即使中途报错也一样。
    - ``yaml.safe_load`` 只解析普通 YAML 数据，不执行任意 Python 对象，安全性高于 ``load``。
    """
    with (ROOT / "config.yaml").open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def file_hash(path: Path) -> str:
    """分块计算文件的 SHA-256，返回 64 位十六进制字符串。

    用途：确认原始 CSV 或 Parquet 是否发生变化，而不是只比较文件名和文件大小。
    高级语法：``iter(可调用对象, 结束标记)`` 会反复调用前者，直到返回值等于结束标记。
    这里每次读取 1 MiB，读到文件末尾时 ``read`` 返回 ``b""``，循环随即停止。
    """
    digest = hashlib.sha256()
    with path.open("rb") as handle:  # rb = read binary，哈希必须按原始字节计算。
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: object) -> None:
    """把 Python 对象格式化为 UTF-8 JSON；父目录不存在时先自动创建。

    ``ensure_ascii=False`` 保留中文；``indent=2`` 方便人工阅读；
    ``allow_nan=False`` 禁止输出 NaN/Infinity 等非标准 JSON 数值，尽早暴露数据问题。
    ``-> None`` 表示函数只执行写入操作，没有业务返回值。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def read_json(path: Path) -> dict:
    """读取 UTF-8 JSON 文件并反序列化为 Python 字典。"""
    return json.loads(path.read_text(encoding="utf-8"))


def version_id(hashes: dict, config: dict) -> str:
    """根据源文件哈希和配置生成 16 字符的数据版本号。

    只要原始文件内容、分析配置或结构版本变化，版本号就会变化。
    ``sort_keys=True`` 保证字典键按固定顺序序列化，避免仅因键顺序不同而得到不同哈希。
    字符串必须先 ``encode()`` 成字节才能计算 SHA-256；最后的 ``[:16]`` 是切片。
    """
    payload = json.dumps({"sources": hashes, "config": config, "schema": 1}, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def processed_dir() -> Path:
    """从配置中取得处理后数据的相对目录，并转换为项目内的绝对 Path。"""
    return ROOT / load_config()["data"]["processed"]


def assert_version(asset: dict, manifest: dict) -> None:
    """检查派生资产与 Parquet 清单的版本是否一致；不一致时主动报错。

    这是“快速失败（fail fast）”思想：避免把不同批次的数据混在一起继续分析。
    """
    if asset["data_version"] != manifest["data_version"]:
        raise ValueError("数据版本不匹配，请重新执行训练与推荐索引构建脚本。")
