"""绘制 movies 主表与四张关系表的 E-R 关联示意图。"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False

# 配色
MAIN_HEADER = "#1F4E79"
REL_HEADER = "#2E6B5E"
PK_COLOR = "#C0392B"
FK_COLOR = "#B9770E"
LINE_COLOR = "#5D6D7E"
BG = "#FFFFFF"


def draw_table(ax, x, y_top, w, title, rows, header_color):
    """画一张实体表。rows: [(字段名, 标注 PK/FK/None)]，返回表底 y。"""
    header_h = 0.52
    row_h = 0.34
    # 表头
    ax.add_patch(FancyBboxPatch((x, y_top - header_h), w, header_h,
                                boxstyle="round,pad=0.02,rounding_size=0.08",
                                linewidth=1.2, edgecolor="#2C3E50", facecolor=header_color))
    ax.text(x + w / 2, y_top - header_h / 2, title, color="white",
            ha="center", va="center", fontsize=12, fontweight="bold")
    # 字段行
    y = y_top - header_h
    for name, tag in rows:
        y -= row_h
        ax.add_patch(Rectangle((x, y), w, row_h, facecolor="#F8F9F9",
                               edgecolor="#D5DBDB", linewidth=0.6))
        ax.text(x + 0.15, y + row_h / 2, name, ha="left", va="center", fontsize=9.5)
        if tag == "PK":
            ax.text(x + w - 0.15, y + row_h / 2, "PK", ha="right", va="center",
                    fontsize=8.5, color=PK_COLOR, fontweight="bold")
        elif tag == "FK":
            ax.text(x + w - 0.15, y + row_h / 2, "FK", ha="right", va="center",
                    fontsize=8.5, color=FK_COLOR, fontweight="bold")
    return y


def main():
    fig, ax = plt.subplots(figsize=(15, 9.5), dpi=160)
    ax.set_xlim(0, 15)
    ax.set_ylim(0, 10)
    ax.axis("off")
    fig.patch.set_facecolor(BG)

    # ---- 主表 movies ----
    main_rows = [
        ("id", "PK"),
        ("title", None),
        ("release_date / release_year", None),
        ("vote_average / vote_count", None),
        ("runtime / budget", None),
        ("genre_names / director_names / cast_names", None),
        ("director_missing / cast_missing", None),
    ]
    main_x, main_w, main_top = 0.5, 5.0, 8.6
    main_bottom = draw_table(ax, main_x, main_top, main_w, "movies（主表 · 一部电影一行）",
                             main_rows, MAIN_HEADER)

    # ---- 四张关系表 ----
    rel_x, rel_w = 9.4, 5.1
    relations = [
        {
            "title": "movie_genres（类型）",
            "rows": [("movie_id", "FK"), ("genre_id", None), ("name", None), ("label", None)],
            "top": 9.2,
        },
        {
            "title": "movie_countries（国家）",
            "rows": [("movie_id", "FK"), ("code", None), ("name", None)],
            "top": 6.95,
        },
        {
            "title": "movie_directors（导演）",
            "rows": [("movie_id", "FK"), ("person_id", None), ("name", None)],
            "top": 5.04,
        },
        {
            "title": "movie_cast（演员）",
            "rows": [("movie_id", "FK"), ("person_id", None), ("name", None),
                     ("order", None), ("characters", None)],
            "top": 3.13,
        },
    ]

    main_right = main_x + main_w
    for rel in relations:
        rel_bottom = draw_table(ax, rel_x, rel["top"], rel_w, rel["title"],
                                rel["rows"], REL_HEADER)
        rel_left = rel_x
        mid_y = (rel["top"] - 0.6 + rel_bottom) / 2
        main_mid_y = (main_top - 0.6 + main_bottom) / 2
        # 连线：主表右侧 -> 关系表左侧
        ax.annotate("", xy=(rel_left, mid_y), xytext=(main_right, main_mid_y),
                    arrowprops=dict(arrowstyle="-", color=LINE_COLOR, lw=1.4))
        # 基数标注 1 : N
        ax.text(main_right + 0.15, main_mid_y + 0.12, "1", color=MAIN_HEADER,
                fontsize=10, fontweight="bold")
        ax.text(rel_left - 0.15, mid_y + 0.12, "N", color=REL_HEADER,
                fontsize=10, fontweight="bold", ha="right")
        # 关联键标注
        ax.text((main_right + rel_left) / 2, (main_mid_y + mid_y) / 2 + 0.05,
                "movies.id = 关系表.movie_id", ha="center", va="center",
                fontsize=8.5, color="#34495E",
                bbox=dict(boxstyle="round,pad=0.25", fc="#FBFCFC", ec="#D5DBDB"))

    # 标题与图例
    ax.text(7.5, 9.75, "电影数据 E-R 关联示意图（一对多关系表）",
            ha="center", va="center", fontsize=15, fontweight="bold", color="#1B2631")
    ax.text(0.5, 0.55, "说明：一部电影可对应多个类型 / 国家 / 导演 / 演员；关系表用 movie_id 外键挂回主表，"
                       "人物按 person_id 聚合。",
            ha="left", va="center", fontsize=9.5, color="#566573")
    ax.text(13.9, 0.55, "PK 主键    FK 外键", ha="right", va="center",
            fontsize=9, color="#566573")

    out = r"D:\数据分析期末\data-mining-technology\docs\er_diagram.png"
    fig.savefig(out, bbox_inches="tight", facecolor=BG)
    print("saved:", out)


if __name__ == "__main__":
    main()
