# 本地电影数据与 JSON 核查说明

核查日期：2026-12-14。

## 1. 核查对象与方法

核查项目根目录中的两份原始 CSV。**新增演职员表已验证与电影主表全量匹配，导演、演员数据已具备。** 第 2—3 节记录电影主表的 JSON 结构，第 4—5 节记录新增演职员表与关联结论。

电影主表 `tmdb_5000_movies.csv` 共 4,803 行、20 个字段，原始文件 SHA-256：

```text
1e0584a8dd374120e4ed4f2b81f0d2bd0eb95a554708e4a350d00ed5c46d2825
```

使用 Python 标准库 `csv.DictReader` 读取全部记录，对每一个字段中以 `[` 或 `{` 开头的字符串尝试 `json.loads`。对解析结果递归遍历列表、对象和可能的嵌套 JSON 字符串，汇总对象键，并查找 `director`、`cast`、`crew`、`actor`、`actress`、`person_id` 及对应中文等人物相关字段。

同时检查关键词、简介、宣传语和片名中的人物相关用词，区分结构化演职员记录与主题标签、剧情中的人物或一般宣传文案。对新增 `tmdb_5000_credits.csv` 全量解析 `cast`、`crew`，核对 ID 唯一性、两表 ID 集合与片名，统计人物及空名单。

## 2. 电影主表的全量 JSON 结构结果

| 原始字段 | 可解析的 JSON 单元格 | JSON 对象数 | 对象实际具有的键 | 空列表记录数 |
| --- | --- | --- | --- | --- |
| `genres` | 4,803 | 12,160 | `id`、`name` | 28 |
| `keywords` | 4,803 | 36,194 | `id`、`name` | 412 |
| `production_companies` | 4,803 | 13,677 | `name`、`id` | 351 |
| `production_countries` | 4,803 | 6,436 | `iso_3166_1`、`name` | 174 |
| `spoken_languages` | 4,803 | 6,937 | `iso_639_1`、`name` | 86 |
| **合计** | **24,015** | **75,404** | 未检出人物相关键 | — |

上述五个字段全部解析为列表；其他原始字段没有检出可解析的 JSON 列表或对象。递归检查未发现内藏的 `cast`、`crew` 或其他演职员结构。

`id` 和 `name` 是通用键名，其含义由所在字段决定。例如，`genres` 下的 `name` 是类型名称，`production_companies` 下的 `name` 是公司名称，不能仅因出现 `name` 就视为演员或导演姓名。

## 3. 实际记录示例

电影 `Avatar`，电影 ID `19995`，其类型字段为：

```json
[
  {"id": 28, "name": "Action"},
  {"id": 12, "name": "Adventure"},
  {"id": 14, "name": "Fantasy"},
  {"id": 878, "name": "Science Fiction"}
]
```

同一电影的制作公司字段包含：

```json
[
  {"name": "Ingenious Film Partners", "id": 289},
  {"name": "Twentieth Century Fox Film Corporation", "id": 306},
  {"name": "Dune Entertainment", "id": 444},
  {"name": "Lightstorm Entertainment", "id": 574}
]
```

这些记录分别表示类型和制作公司，没有导演或演员角色信息。

部分电影的关键词中确实出现了与导演有关的词，例如：

- `Jupiter Ascending`（ID `76757`）包含 `{"id": 187056, "name": "woman director"}`。
- `Hugo`（ID `44826`）包含 `{"id": 2793, "name": "film director"}`。

这类关键词描述主题或属性，没有给出电影导演的人物 ID、姓名及其与电影的执导关系，不能用作导演作品统计。

简介中也可能提到演员姓名，例如 `47 Ronin`（ID `64686`）简介含有 Keanu Reeves 和 Hiroyuki Sanada；但这种自由文本不是完整、统一的演员名单。其他简介中的 `director`、`crew` 还可能指剧情中的机构负责人或船员。将这些文字自动当作演职员名单会造成漏检和错误归属。

## 4. 新增演职员表核查

`tmdb_5000_credits.csv` 大小为 40,044,293 字节，共 4,803 行、4 个字段，SHA-256：

```text
9d0050599ff88d40366c4841204b1489862bca346bfa46c20b05a65d14508435
```

| 字段 | 实际内容与用途 |
| --- | --- |
| `movie_id` | 电影 ID，与电影主表的 `id` 关联 |
| `title` | 片名，用于辅助核对，不作为关联主键 |
| `cast` | 演员 JSON 列表；对象键为 `cast_id`、`character`、`credit_id`、`gender`、`id`、`name`、`order` |
| `crew` | 工作人员 JSON 列表；对象键为 `credit_id`、`department`、`gender`、`id`、`job`、`name` |

全量检查结果：

| 核查项 | 结果 |
| --- | --- |
| 重复 `movie_id` / 完全重复行 | 均为 0 |
| 四列空字符串 | 均为 0；JSON 空列表另计 |
| 与主表匹配的电影 ID | 4,803，覆盖率 100% |
| 主表未匹配 / credits 多余记录 / 片名不一致 | 均为 0 |
| JSON 单元格 | `cast` 4,803 个、`crew` 4,803 个，全部成功解析为列表 |
| JSON 对象记录 | `cast` 106,257 个、`crew` 129,581 个；这些是关系记录数，不是独立人数 |
| 对象人物 ID 或姓名缺失 | 0 |
| 不同演员人物 ID | 54,588 |
| 不同导演人物 ID | 2,578；只取 `crew` 中 `job == 'Director'` 的记录 |
| 有演员名单 / 空演员名单的电影 | 4,760 / 43 |
| 有导演记录 / 无导演记录的电影 | 4,773 / 30 |
| 有多位导演的电影 | 308 |

人物 ID 使用 `cast[].id` 和 `crew[].id`，不能用 `cast_id` 代替跨电影的人物标识。工作人员包含多种职务，不能把整列 `crew` 都当作导演。

真实解析示例（演员按 `order` 取前三名）：

| 电影 ID | 片名 | 导演 | 前三名演员 |
| --- | --- | --- | --- |
| `19995` | Avatar | James Cameron | Sam Worthington、Zoe Saldana、Sigourney Weaver |
| `285` | Pirates of the Caribbean: At World's End | Gore Verbinski | Johnny Depp、Orlando Bloom、Keira Knightley |
| `206647` | Spectre | Sam Mendes | Daniel Craig、Christoph Waltz、Léa Seydoux |

缺失示例：`Flying By`（ID `19615`）没有 `job == 'Director'` 的记录；`Barney's Great Adventure`（ID `17644`）演员列表为空；`Running Forever`（ID `447027`）两者均缺失。这些电影仍应保留在电影主表中。

## 5. 关联结论与后续处理

**新增文件正确，当前两份数据可以共同支撑导演、演员分析。** 电影主表只存电影属性，演职员名单存放在配套 credits 表的 JSON 中；两表 ID 完全对应。

后续清洗脚本将执行 `movies.id = credits.movie_id` 的一对一校验与左关联，保留 4,803 部电影；分别生成导演和演员关系表，按电影—人物组合去重，人物作品数按唯一电影 ID 计算。演员同人多角色时可保留角色列表，分析关系的 `order` 取最小值。类型、国家、演员关系分别聚合，避免交叉展开使数量倍增。

30 部无导演、43 部空演员名单的电影单独标记；308 部多导演电影保留全部导演。人物模块的数据依赖已解决，清洗流水线、正式分析和系统页面仍待实施。本报告结论对应上述两份文件哈希；更换文件后应重新核查。
