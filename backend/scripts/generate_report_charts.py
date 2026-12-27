"""Generate 6 publication-quality PNG charts (300 DPI, 15.5 cm width) for Chapter 4 of the thesis.

Conforms to TDTU QĐ 2284/2020 layout guidelines:
- Usable A4 text width: 21.0 - 3.5 (left) - 2.0 (right) = 15.5 cm (~6.10 inches)
- Font family: Times New Roman
- Clean text without embedded figure numbers so Word's Insert Caption can be placed below each figure.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT / "backend"
EXP_DIR = BACKEND_DIR / "experiments"
CHARTS_DIR = EXP_DIR / "charts"

# 15.5 cm usable page width under 3.5 cm left / 2.0 cm right A4 margins
FIG_WIDTH_IN = 15.5 / 2.54  # 6.102 inches
DPI = 300

# Colorblind-safe academic palette
C_NAVY = "#1B4F72"
C_BLUE = "#2E86C1"
C_LIGHT_BLUE = "#85C1E9"
C_TEAL = "#148F77"
C_ORANGE = "#D35400"
C_AMBER = "#F39C12"
C_RED = "#C0392B"
C_GRAY = "#7F8C8D"
C_LIGHT_GRAY = "#BDC3C7"


def configure_style() -> None:
    """Apply consistent Times New Roman academic matplotlib styling."""
    plt.rcParams.update(
        {
            "font.family": "serif",
            "font.serif": ["Times New Roman", "DejaVu Serif"],
            "axes.edgecolor": "#444444",
            "axes.linewidth": 0.8,
            "axes.grid": True,
            "grid.color": "#E0E0E0",
            "grid.linestyle": "--",
            "grid.linewidth": 0.6,
            "axes.axisbelow": True,
            "font.size": 9.5,
            "axes.titlesize": 10.5,
            "axes.titleweight": "bold",
            "axes.labelsize": 9.5,
            "xtick.labelsize": 8.5,
            "ytick.labelsize": 8.5,
            "legend.fontsize": 8.5,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "savefig.dpi": DPI,
            "savefig.bbox": "tight",
            "savefig.pad_inches": 0.08,
        }
    )


def load_json(rel_path: str) -> dict[str, Any]:
    return json.loads((EXP_DIR / rel_path).read_text(encoding="utf-8"))


def parse_tracking_table_rows(md_text: str, section_marker: str) -> list[list[str]]:
    """Extract markdown table rows following a section heading in EXPERIMENT_TRACKING.md."""
    idx = md_text.find(section_marker)
    if idx < 0:
        raise ValueError(f"Section marker not found: {section_marker}")
    lines = md_text[idx:].splitlines()
    rows: list[list[str]] = []
    in_table = False
    for line in lines[1:]:
        s = line.strip()
        if s.startswith("|"):
            in_table = True
            cells = [re.sub(r"[`*]", "", c).strip() for c in s.strip("|").split("|")]
            # Skip separator row (---) and header row
            if all(set(c.replace(":", "").replace("-", "").strip()) == set() for c in cells):
                continue
            rows.append(cells)
        elif in_table and s:
            break
    return rows


def pct_float(val: str) -> float:
    return float(val.replace("%", "").strip())


def style_clean_spines(ax: plt.Axes) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def chart_1_embedding_ablation() -> Path:
    """Hình 1: Embedding Ablation (1,045 điều luật) trên 2 tập câu hỏi thật."""
    data = load_json("embedding/embedding_ablation_1045_v2.json")["results"]
    models = [
        ("darklethelong/vnlegal-lal", "VNLegal-LAL"),
        ("AITeamVN/Vietnamese_Embedding", "VN-Embedding"),
        ("BAAI/bge-m3", "BGE-M3"),
    ]
    datasets = [
        ("zalo_blds_scope", "Zalo BLDS"),
        ("qa_civil_family_test", "QA Dân sự – HNGĐ"),
    ]

    fig, axes = plt.subplots(1, 2, figsize=(FIG_WIDTH_IN, 3.35), sharey=False)
    bar_w = 0.25
    x = np.arange(len(models))

    for ax_idx, (ds_key, ds_label) in enumerate(datasets):
        ax = axes[ax_idx]
        style_clean_spines(ax)

        h1_plain = [data[f"{m}__plain"]["datasets"][ds_key]["hit@1"] for m, _ in models]
        h1_enr = [data[f"{m}__enriched"]["datasets"][ds_key]["hit@1"] for m, _ in models]
        mrr_enr = [data[f"{m}__enriched"]["datasets"][ds_key]["mrr@10"] * 100.0 for m, _ in models]

        b1 = ax.bar(x - bar_w, h1_plain, width=bar_w, color=C_LIGHT_BLUE, edgecolor="#2B547E", linewidth=0.5, label="Hit@1 (plain)")
        b2 = ax.bar(x, h1_enr, width=bar_w, color=C_BLUE, edgecolor="#154360", linewidth=0.5, label="Hit@1 (enriched)")
        b3 = ax.bar(x + bar_w, mrr_enr, width=bar_w, color=C_TEAL, edgecolor="#0B5345", linewidth=0.5, label="MRR@10 × 100 (enriched)")

        for bars, fmt in [(b1, "{:.1f}"), (b2, "{:.1f}"), (b3, "{:.1f}")]:
            for bar in bars:
                h = bar.get_height()
                ax.text(
                    bar.get_x() + bar.get_width() / 2.0,
                    h + 1.0,
                    fmt.format(h),
                    ha="center",
                    va="bottom",
                    fontsize=7.2,
                    fontweight="bold" if bars is b2 else "normal",
                )

        ax.set_xticks(x)
        ax.set_xticklabels([label for _, label in models])
        ax.set_title(ds_label, pad=8)
        ax.set_ylim(0, 95)
        ax.set_ylabel("Điểm số (%)" if ax_idx == 0 else "")

    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="upper center",
        ncol=3,
        frameon=True,
        facecolor="white",
        edgecolor="#CCCCCC",
        bbox_to_anchor=(0.5, 1.03),
    )
    fig.tight_layout(rect=[0, 0, 1, 0.90])
    out = CHARTS_DIR / "fig1_embedding_ablation.png"
    fig.savefig(out)
    plt.close(fig)
    return out


def chart_2_retrieval_evolution() -> Path:
    """Hình 2: Tiến hóa Retrieval trên tập Test QA Dân sự–HNGĐ (244 câu)."""
    md_text = (EXP_DIR / "EXPERIMENT_TRACKING.md").read_text(encoding="utf-8")
    rows_72 = parse_tracking_table_rows(md_text, "### 7.2 Pha B1")
    rows_82 = parse_tracking_table_rows(md_text, "### 8.2 Pha 2")

    def find_row(rows: list[list[str]], prefix: str) -> list[str]:
        for r in rows[1:]:
            if r[0].startswith(prefix):
                return r
        raise ValueError(f"Row starting with '{prefix}' not found")

    r_bm25 = find_row(rows_72, "bm25")
    r_hyb50 = find_row(rows_72, "hybrid (50/50")
    r_rrf70 = find_row(rows_72, "hybrid_pool")
    r_rr512 = find_row(rows_72, "rerank512[BAAI/bge-reranker-v2-m3]")
    r_rr2304 = find_row(rows_72, "rerank2304[BAAI/bge-reranker-v2-m3]")
    r_v13 = find_row(rows_82, "v13_frozen")

    stages = [
        ("BM25\nthuần", r_bm25),
        ("Hybrid\n50/50", r_hyb50),
        ("Weighted\nRRF 70/30", r_rrf70),
        ("Rerank\n512 tok", r_rr512),
        ("Rerank\n2304 tok", r_rr2304),
        ("Rerank 2304\n+ α=0.4", r_v13),
    ]

    labels = [s[0] for s in stages]
    hit1 = [pct_float(s[1][1]) for s in stages]
    hit5 = [pct_float(s[1][2]) for s in stages]
    mrr10 = [float(s[1][6]) * 100.0 for s in stages]

    fig, ax = plt.subplots(figsize=(FIG_WIDTH_IN, 3.65))
    style_clean_spines(ax)

    x = np.arange(len(stages))
    w = 0.28
    b1 = ax.bar(x - w / 2, hit1, width=w, color=C_BLUE, edgecolor="#154360", linewidth=0.5, label="Hit@1 (%)")
    b5 = ax.bar(x + w / 2, hit5, width=w, color=C_TEAL, edgecolor="#0B5345", linewidth=0.5, label="Hit@5 (%)")
    line = ax.plot(x, mrr10, color=C_ORANGE, marker="o", linewidth=2.0, markersize=5.5, label="MRR@10 × 100", zorder=5)

    for bar in b1:
        h = bar.get_height()
        ax.text(bar.get_x() + bar.get_width() / 2, h + 1.1, f"{h:.1f}", ha="center", va="bottom", fontsize=7.5)
    for bar in b5:
        h = bar.get_height()
        ax.text(bar.get_x() + bar.get_width() / 2, h + 1.1, f"{h:.1f}", ha="center", va="bottom", fontsize=7.5, fontweight="bold")
    for xi, yi in zip(x, mrr10):
        offset = -5.5 if abs(yi - hit1[xi]) < 6 else 2.2
        ax.text(
            xi,
            yi + offset,
            f"{yi / 100:.3f}",
            ha="center",
            va="bottom" if offset > 0 else "top",
            fontsize=7.3,
            color=C_ORANGE,
            fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.12", facecolor="white", edgecolor="none", alpha=0.8),
        )

    # Highlight truncation dip and recovery
    ax.annotate(
        "Cắt ngữ cảnh 512 tok\n(Hit@5 tụt -4.9%)",
        xy=(3 + w / 2, hit5[3]),
        xytext=(2.35, 92.5),
        ha="center",
        fontsize=7.8,
        color=C_RED,
        arrowprops=dict(arrowstyle="->", color=C_RED, lw=1.0),
        bbox=dict(boxstyle="round,pad=0.2", facecolor="#FDEDEC", edgecolor=C_RED, lw=0.7),
    )
    ax.annotate(
        "Đỉnh hệ thống\nHit@5 = 82.8%, MRR = 0.658",
        xy=(5 + w / 2, hit5[5]),
        xytext=(4.35, 94.0),
        ha="center",
        fontsize=7.8,
        color="#0B5345",
        fontweight="bold",
        arrowprops=dict(arrowstyle="->", color="#0B5345", lw=1.0),
        bbox=dict(boxstyle="round,pad=0.2", facecolor="#E8F8F5", edgecolor="#0B5345", lw=0.7),
    )

    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylim(0, 108)
    ax.set_ylabel("Giá trị chỉ số (%)")
    ax.legend(loc="upper left", frameon=True, facecolor="white", edgecolor="#CCCCCC")

    fig.tight_layout()
    out = CHARTS_DIR / "fig2_retrieval_evolution.png"
    fig.savefig(out)
    plt.close(fig)
    return out


def chart_3_val_grid_tuning() -> Path:
    """Hình 3: Khảo sát tham số depth và alpha trên tập Validation (104 câu)."""
    md_text = (EXP_DIR / "EXPERIMENT_TRACKING.md").read_text(encoding="utf-8")
    rows = parse_tracking_table_rows(md_text, "### 8.1 Pha 1")[1:]

    # Map (depth, mode, alpha) -> MRR@10
    grid: dict[tuple[int, str, float], float] = {}
    for r in rows:
        depth = int(r[0])
        mode_raw = r[1]
        if "minmax" in mode_raw:
            mode = "minmax"
        elif "rank_fusion" in mode_raw:
            mode = "rank_fusion"
        else:
            mode = "baseline"
        alpha = float(r[2])
        mrr = float(r[7])
        grid[(depth, mode, alpha)] = mrr

    alphas = [0.0, 0.2, 0.3, 0.4, 0.5]
    fig, ax = plt.subplots(figsize=(FIG_WIDTH_IN, 3.2))
    style_clean_spines(ax)

    styles = [
        (30, "minmax", C_NAVY, "-", "o", "depth=30 (Min-Max)"),
        (20, "minmax", C_BLUE, "-", "s", "depth=20 (Min-Max)"),
        (15, "minmax", C_TEAL, "-", "^", "depth=15 (Min-Max)"),
        (30, "rank_fusion", C_GRAY, "--", "d", "depth=30 (Rank Fusion)"),
    ]

    for depth, mode, color, ls, marker, lbl in styles:
        ys = []
        for a in alphas:
            key = (depth, "baseline" if a == 0.0 else mode, a)
            ys.append(grid[key])
        ax.plot(alphas, ys, color=color, linestyle=ls, marker=marker, linewidth=1.9, markersize=5.5, label=lbl)

    # Highlight optimum (30, minmax, 0.4) -> 0.6102
    opt_y = grid[(30, "minmax", 0.4)]
    ax.scatter([0.4], [opt_y], s=140, color=C_ORANGE, zorder=6, edgecolor="black", linewidth=0.9)
    ax.annotate(
        f"Cấu hình chốt\n(depth=30, α=0.4)\nMRR@10 = {opt_y:.4f}",
        xy=(0.4, opt_y),
        xytext=(0.24, opt_y + 0.005),
        ha="center",
        fontsize=8.0,
        fontweight="bold",
        color="#7E2F00",
        arrowprops=dict(arrowstyle="->", color=C_ORANGE, lw=1.2),
        bbox=dict(boxstyle="round,pad=0.25", facecolor="#FEF5E7", edgecolor=C_ORANGE, lw=0.8),
    )

    ax.set_xticks(alphas)
    ax.set_xlabel("Hệ số trộn điểm Stage 1 (α)")
    ax.set_ylabel("MRR@10 trên tập Validation")
    ax.set_ylim(0.568, 0.622)
    ax.legend(loc="lower right", frameon=True, facecolor="white", edgecolor="#CCCCCC", ncol=2)

    fig.tight_layout()
    out = CHARTS_DIR / "fig3_val_grid_tuning.png"
    fig.savefig(out)
    plt.close(fig)
    return out


def chart_4a_post_flat_tradeoff() -> Path:
    """Hình 4a: Đánh đổi Chất lượng vs Độ dài ngữ cảnh & Độ trễ của post_flat_v2 (QA Test 244 câu)."""
    qa_data = load_json("eval/post_flat_v2_real.json")["datasets"]["qa_civil_family_test"]

    configs = [
        ("stage1_hybrid_rerank", "Stage 1\n+ Rerank"),
        ("pf_k2_t6_c4500_a0.4_cap2", "pf_k2\n(cap=2)"),
        ("pf_k5_t6_c4500_a0.4", "pf_k5\n(cap=0)"),
        ("pf_k5_t6_c4500_a0.4_cap2", "pf_k5\n(cap=2)*"),
        ("pf_k8_t6_c4500_a0.4_cap2", "pf_k8\n(cap=2)"),
    ]

    x_labels = [c[1] for c in configs]
    hit1 = [qa_data[k]["overall"]["hit@1"] for k, _ in configs]
    hit5 = [qa_data[k]["overall"]["hit@5"] for k, _ in configs]
    chars = [qa_data[k]["resources"]["avg_output_chars"] for k, _ in configs]
    med_ms = [qa_data[k]["overall"]["median_latency_ms"] for k, _ in configs]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(FIG_WIDTH_IN, 3.6))
    x = np.arange(len(configs))
    w = 0.34

    # Left: Quality
    style_clean_spines(ax1)
    b1 = ax1.bar(x - w / 2, hit1, width=w, color=C_BLUE, edgecolor="#154360", linewidth=0.5, label="Hit@1 (%)")
    b5 = ax1.bar(x + w / 2, hit5, width=w, color=C_TEAL, edgecolor="#0B5345", linewidth=0.5, label="Hit@5 (%)")
    for bars in (b1, b5):
        for bar in bars:
            h = bar.get_height()
            ax1.text(bar.get_x() + bar.get_width() / 2, h + 1.2, f"{h:.1f}", ha="center", va="bottom", fontsize=7.2)
    ax1.set_xticks(x)
    ax1.set_xticklabels(x_labels, fontsize=7.7)
    ax1.set_ylim(0, 108)
    ax1.set_ylabel("Tỷ lệ truy hồi đúng (%)")
    ax1.set_title("Độ chính xác Retrieval", pad=8)
    ax1.legend(loc="upper right", ncol=2, frameon=True, facecolor="white", edgecolor="#CCCCCC", fontsize=7.4)

    # Right: Context length & Latency
    style_clean_spines(ax2)
    ax2_r = ax2.twinx()
    ax2_r.spines["top"].set_visible(False)

    bc = ax2.bar(x, chars, width=0.48, color=C_LIGHT_BLUE, edgecolor=C_NAVY, linewidth=0.6, label="Ngữ cảnh (ký tự)")
    ax2_r.plot(x, med_ms, color=C_ORANGE, marker="o", linewidth=2.0, markersize=5.0, label="Độ trễ trung vị (ms)", zorder=5)

    for idx_b, bar in enumerate(bc):
        h = bar.get_height()
        ax2.text(
            bar.get_x() + bar.get_width() / 2,
            h + 240,
            f"{h:,.0f}",
            ha="center",
            va="bottom",
            fontsize=7.3,
            color=C_NAVY,
            fontweight="bold" if idx_b == 3 else "normal",
        )
    for xi, yi in zip(x, med_ms):
        if xi == 0:
            ax2_r.text(
                xi + 0.14,
                yi - 95,
                f"{yi:.0f}ms",
                ha="left",
                va="top",
                fontsize=7.3,
                color=C_ORANGE,
                fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.12", facecolor="white", edgecolor="none", alpha=0.85),
            )
        else:
            ax2_r.text(
                xi,
                yi - 75,
                f"{yi:.0f}ms",
                ha="center",
                va="top",
                fontsize=7.2,
                color=C_ORANGE,
                fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.12", facecolor="white", edgecolor="none", alpha=0.85),
            )

    ax2.set_xticks(x)
    ax2.set_xticklabels(x_labels, fontsize=7.7)
    ax2.set_ylim(0, 13400)
    ax2_r.set_ylim(0, 1850)
    ax2.set_ylabel("Ký tự đầu ra TB (chars)", color=C_NAVY)
    ax2_r.set_ylabel("Độ trễ trung vị (ms)", color=C_ORANGE)
    ax2.set_title("Ngữ cảnh & Tốc độ", pad=8)

    h1, l1 = ax2.get_legend_handles_labels()
    h2, l2 = ax2_r.get_legend_handles_labels()
    ax2.legend(h1 + h2, l1 + l2, loc="upper right", frameon=True, facecolor="white", edgecolor="#CCCCCC", fontsize=7.3)

    fig.tight_layout()
    out = CHARTS_DIR / "fig4a_post_flat_tradeoff.png"
    fig.savefig(out)
    plt.close(fig)
    return out


def chart_4b_latency_breakdown() -> Path:
    """Hình 4b: Phân rã độ trễ thực tế giữa Neo4j + CPU thật và GPU T4 (Zalo 65 câu)."""
    neo = load_json("eval/post_flat_neo4j_local_zalo.json")["datasets"]["zalo_blds_scope"]
    gpu = load_json("eval/post_flat_v2_real.json")["datasets"]["zalo_blds_scope"]

    rows = [
        ("CPU + Neo4j thực tế\n(post_flat k=5)", neo["pf_k5_t6_c4500_a0.4"]["latency_breakdown"]),
        ("CPU + Qdrant\n(chỉ Stage 1 RRF)", neo["stage1_hybrid_pool"]["latency_breakdown"]),
        ("Môi trường GPU + KG\n(post_flat k=5, cap=2)", gpu["pf_k5_t6_c4500_a0.4_cap2"]["latency_breakdown"]),
    ]

    labels = [r[0] for r in rows][::-1]
    s1 = np.array([r[1]["stage1_search_ms"]["median"] for r in rows][::-1])
    gf = np.array([r[1]["graph_flat_ms"]["median"] for r in rows][::-1])
    rr = np.array([r[1]["rerank_ms"]["median"] for r in rows][::-1])
    tot = np.array([r[1]["total_ms"]["median"] for r in rows][::-1])

    fig, ax = plt.subplots(figsize=(FIG_WIDTH_IN, 2.55))
    style_clean_spines(ax)

    y = np.arange(len(labels))
    h = 0.50
    ax.barh(y, s1, height=h, color=C_BLUE, label="Stage 1 (Qdrant Hybrid)")
    ax.barh(y, gf, left=s1, height=h, color=C_TEAL, label="Graph + Post-Flat (Neo4j)")
    ax.barh(y, rr, left=s1 + gf, height=h, color=C_ORANGE, label="Cross-Encoder Rerank")

    for yi in range(len(labels)):
        total_val = tot[yi]
        if yi == 2:
            detail = f"Tổng: {total_val:,.0f} ms (Neo4j chỉ {gf[yi]:.1f} ms | Rerank CPU {rr[yi]:,.0f} ms)"
            ax.text(s1[yi] + gf[yi] + rr[yi] * 0.5, yi, f"{rr[yi]:,.0f} ms", ha="center", va="center", color="white", fontsize=8.0, fontweight="bold")
            ax.text(s1[yi] + gf[yi] + rr[yi] + 90, yi, f"{total_val:,.0f} ms\n(Neo4j: {gf[yi]:.1f} ms)", ha="left", va="center", fontsize=7.8, fontweight="bold", color="#333333")
        else:
            ax.text(s1[yi] + gf[yi] + rr[yi] + 90, yi, f"{total_val:.1f} ms", ha="left", va="center", fontsize=8.2, fontweight="bold", color="#333333")

    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=8.5)
    ax.set_xlim(0, 8250)
    ax.set_xlabel("Độ trễ trung vị mỗi truy vấn (ms)")
    ax.legend(loc="lower right", frameon=True, facecolor="white", edgecolor="#CCCCCC", fontsize=8.0)

    fig.tight_layout()
    out = CHARTS_DIR / "fig4b_neo4j_latency_breakdown.png"
    fig.savefig(out)
    plt.close(fig)
    return out


def chart_5_e2e_ab_qwen4b() -> Path:
    """Hình 5: Kiểm chứng End-to-End 3 tầng trên Qwen3-4B (testcases_100 & real_278)."""
    nr100 = load_json("eval/rag_no_retrieval_testcases_100.json")["summary"]
    ab100 = load_json("eval/rag_e2e_ab_testcases_100.json")["summary"]
    nr278 = load_json("eval/rag_no_retrieval_real_278.json")["summary"]
    ab278 = load_json("eval/rag_e2e_ab_real_278.json")["summary"]

    # Compute full-sample mention gold rate for stage1_old (since some queries crashed with HTTP 400)
    s1_100_mention_full = ab100["stage1_old"]["gold_article_mention_rate"] * (ab100["stage1_old"]["success_count"] / ab100["stage1_old"]["total_queries"])
    s1_278_mention_full = ab278["stage1_old"]["gold_article_mention_rate"] * (ab278["stage1_old"]["success_count"] / ab278["stage1_old"]["total_queries"])

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(FIG_WIDTH_IN, 3.7))

    # Left panel: Gold Article Mention Rate (Full Dataset) + Crash note
    style_clean_spines(ax1)
    groups = ["Tình huống đầu cuối\n(100 câu)", "Hỏi đáp thực tế\n(278 câu)"]
    gx = np.arange(len(groups))
    w = 0.25

    v_noret = [nr100["gold_article_mention_rate"], nr278["gold_article_mention_rate"]]
    v_s1old = [s1_100_mention_full, s1_278_mention_full]
    v_pf2 = [ab100["post_flat_v2"]["gold_article_mention_rate"], ab278["post_flat_v2"]["gold_article_mention_rate"]]

    b_nr = ax1.bar(gx - w, v_noret, width=w, color=C_RED, edgecolor="#641E16", linewidth=0.5, label="Không Retrieval (LLM thuần)")
    b_s1 = ax1.bar(gx, v_s1old, width=w, color=C_AMBER, edgecolor="#7E5109", linewidth=0.5, label="Stage 1 cũ (18–20.5% crash)")
    b_pf = ax1.bar(gx + w, v_pf2, width=w, color=C_TEAL, edgecolor="#0B5345", linewidth=0.5, label="Post-Flat V2 (0% crash)")

    for bars in (b_nr, b_s1, b_pf):
        for bar in bars:
            h = bar.get_height()
            ax1.text(bar.get_x() + bar.get_width() / 2, h + 1.5, f"{h:.1f}%", ha="center", va="bottom", fontsize=7.5, fontweight="bold" if bars is b_pf else "normal")

    ax1.annotate(
        "Bịa sai Điều:\n92.0% / 83.8%",
        xy=(0 - w, v_noret[0]),
        xytext=(0.12, 34),
        ha="center",
        fontsize=7.3,
        color=C_RED,
        arrowprops=dict(arrowstyle="->", color=C_RED, lw=0.9),
        bbox=dict(boxstyle="round,pad=0.18", facecolor="#FDEDEC", edgecolor=C_RED, lw=0.6),
    )

    ax1.set_xticks(gx)
    ax1.set_xticklabels(groups)
    ax1.set_ylim(0, 118)
    ax1.set_ylabel("Nêu đúng Điều luật chuẩn (%)")
    ax1.set_title("Tỷ lệ nêu đúng Điều chuẩn (đủ mẫu)", pad=8)
    ax1.legend(loc="upper right", frameon=True, facecolor="white", edgecolor="#CCCCCC", fontsize=7.2)

    # Right panel: Prompt Tokens & E2E Median Latency comparison (Stage 1 old vs Post-Flat V2)
    style_clean_spines(ax2)
    ax2_r = ax2.twinx()
    ax2_r.spines["top"].set_visible(False)

    e2e_cats = ["Tình huống\n(Stage 1 cũ)", "Tình huống\n(Post-Flat V2)", "Hỏi thật\n(Stage 1 cũ)", "Hỏi thật\n(Post-Flat V2)"]
    ex = np.arange(len(e2e_cats))
    ptoks = [
        ab100["stage1_old"]["prompt_tokens"]["mean"],
        ab100["post_flat_v2"]["prompt_tokens"]["mean"],
        ab278["stage1_old"]["prompt_tokens"]["mean"],
        ab278["post_flat_v2"]["prompt_tokens"]["mean"],
    ]
    e2e_s = [
        ab100["stage1_old"]["e2e_ms"]["median"] / 1000.0,
        ab100["post_flat_v2"]["e2e_ms"]["median"] / 1000.0,
        ab278["stage1_old"]["e2e_ms"]["median"] / 1000.0,
        ab278["post_flat_v2"]["e2e_ms"]["median"] / 1000.0,
    ]

    bar_colors = [C_AMBER, C_TEAL, C_AMBER, C_TEAL]
    bt = ax2.bar(ex, ptoks, width=0.46, color=bar_colors, alpha=0.85, edgecolor="#333333", linewidth=0.5, label="Prompt Tokens TB")
    ax2_r.plot(ex[:2], e2e_s[:2], color=C_NAVY, marker="o", linewidth=2.0, markersize=5.0, label="E2E Trung vị (giây)", zorder=5)
    ax2_r.plot(ex[2:], e2e_s[2:], color=C_NAVY, marker="o", linewidth=2.0, markersize=5.0, zorder=5)

    for idx_b, bar in enumerate(bt):
        h = bar.get_height()
        if idx_b in (0, 2):
            ax2.text(bar.get_x() + bar.get_width() / 2, h - 600, f"{h:,.0f}", ha="center", va="top", fontsize=7.3, fontweight="bold", color="#222222")
        else:
            ax2.text(bar.get_x() + bar.get_width() / 2, h + 180, f"{h:,.0f}", ha="center", va="bottom", fontsize=7.3, fontweight="bold", color="#0B5345")
    for xi, yi in zip(ex, e2e_s):
        ax2_r.text(
            xi,
            yi + 0.55,
            f"{yi:.1f}s",
            ha="center",
            va="bottom",
            fontsize=7.5,
            color=C_NAVY,
            fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.12", facecolor="white", edgecolor="none", alpha=0.85),
        )

    ax2.set_xticks(ex)
    ax2.set_xticklabels(["Tình huống\n(Stage 1 cũ)", "Tình huống\n(Post-Flat)", "Hỏi đáp\n(Stage 1 cũ)", "Hỏi đáp\n(Post-Flat)"], fontsize=7.3)
    ax2.set_ylim(0, 10800)
    ax2_r.set_ylim(0, 17.5)
    ax2.set_ylabel("Prompt Tokens TB (tokens)")
    ax2_r.set_ylabel("Độ trễ E2E trung vị (giây)", color=C_NAVY)
    ax2.set_title("Tiết kiệm Tokens & Tăng tốc E2E", pad=8)

    h1, l1 = ax2.get_legend_handles_labels()
    h2, l2 = ax2_r.get_legend_handles_labels()
    ax2.legend(h1 + h2, l1 + l2, loc="upper right", frameon=True, facecolor="white", edgecolor="#CCCCCC", fontsize=7.2)

    fig.tight_layout()
    out = CHARTS_DIR / "fig5_e2e_ab_qwen4b.png"
    fig.savefig(out)
    plt.close(fig)
    return out


def main() -> None:
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    configure_style()
    outputs = [
        chart_1_embedding_ablation(),
        chart_2_retrieval_evolution(),
        chart_3_val_grid_tuning(),
        chart_4a_post_flat_tradeoff(),
        chart_4b_latency_breakdown(),
        chart_5_e2e_ab_qwen4b(),
    ]
    for path in outputs:
        print(f"Saved: {path}")


if __name__ == "__main__":
    main()
