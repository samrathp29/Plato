import json
import sys
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import pandas as pd


def load_results(*files):
    """Load and merge results from one or more benchmark JSON files."""
    rows = []
    for path in files:
        with open(path) as f:
            data = json.load(f)
        for res in data.get("results", []):
            task = res.get("task", {})
            task_id = task.get("task_id", "unknown")
            # Extract numeric suffix as query id
            parts = task_id.rsplit("_", 1)
            qid = int(parts[-1]) if parts[-1].isdigit() else hash(task_id) % 10000
            rows.append({
                "query_id": qid,
                "task_id": task_id,
                "complexity": task.get("difficulty_name", "UNKNOWN"),
                "pass_rate": res.get("pass_at_8", 0.0) * 100,
            })
    return pd.DataFrame(rows)


def get_bar_color(rate):
    """Return bar color based on discrete pass-rate bins."""
    if rate <= 33:
        return "#f27e20"   # orange
    elif rate <= 75:
        return "#a4ad31"   # olive / yellow
    else:
        return "#2ca05a"   # green


def render_chart(df, output_path="benchmark_chart.png"):
    df = df.sort_values("pass_rate", ascending=True).reset_index(drop=True)

    n_queries = len(df)
    avg_rate = df["pass_rate"].mean()

    # --- figure --- ultra-wide panorama; scale width with query count
    fig_w = max(35, n_queries * 1.8)
    fig, ax = plt.subplots(figsize=(fig_w, 6))

    colors = [get_bar_color(r) for r in df["pass_rate"]]
    bars = ax.bar(
        range(n_queries),
        df["pass_rate"],
        color=colors,
        edgecolor="#333333",
        linewidth=0.6,
        zorder=3,
    )

    # --- title (two lines, centred, bold) ---
    ax.set_title(
        "dsl_verify_070\n"
        f"{n_queries} queries | Avg pass rate: {avg_rate:.0f}%",
        fontsize=14,
        fontweight="bold",
        loc="center",
    )

    # --- axes ---
    ax.set_ylabel("pass@8", fontsize=11)
    ax.set_xlabel("Query ID (Complexity)", fontsize=11)
    ax.set_ylim(0, 110)
    ax.yaxis.set_major_locator(mticker.MultipleLocator(20))

    # x-tick labels: Q<id>\n(<complexity>)
    tick_labels = [
        f"Q{row.query_id}\n({row.complexity})" for row in df.itertuples()
    ]
    ax.set_xticks(range(n_queries))
    ax.set_xticklabels(tick_labels, rotation=60, ha="right", fontsize=8)

    # --- grid & reference lines ---
    ax.yaxis.grid(True, linestyle=":", color="#cccccc", zorder=0)
    ax.set_axisbelow(True)

    ax.axhline(y=50, color="#f5c396", linestyle="--", linewidth=1, zorder=1)   # pale orange
    ax.axhline(y=100, color="#8fd4a4", linestyle="--", linewidth=1, zorder=1)  # pale green

    # --- bar labels ---
    for bar, rate in zip(bars, df["pass_rate"]):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 1.5,
            f"{rate:.0f}%",
            ha="center",
            va="bottom",
            fontsize=8,
            fontweight="bold",
        )

    fig.tight_layout()
    fig.savefig(output_path, dpi=150)
    plt.close(fig)
    print(f"Chart saved to {output_path}")


if __name__ == "__main__":
    files = sys.argv[1:] if len(sys.argv) > 1 else [
        "benchmark_results.json",
        "expert_benchmark_results.json",
    ]
    existing = [f for f in files if __import__("os").path.exists(f)]
    if not existing:
        print(f"No results files found: {files}")
        sys.exit(1)
    df = load_results(*existing)
    render_chart(df)
