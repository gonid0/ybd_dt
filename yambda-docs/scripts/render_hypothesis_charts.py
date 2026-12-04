"""Render the documentation figures and copy the inputs used to reproduce them."""
import json
from pathlib import Path
from shutil import copy2

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, MultipleLocator

SITE = Path(__file__).resolve().parents[1]
EXPERIMENTS = SITE.parent / "experiments"
MATERIALS = SITE / "public" / "materials"
FIGURES = MATERIALS / "main-hypothesis" / "figures"
AMBER = "#8b4e17"
GREEN = "#3e6760"
INK = "#26231e"
MUTED = "#625b50"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 12,
    "text.color": INK,
    "axes.labelcolor": MUTED,
    "axes.edgecolor": "#dfd6c6",
    "xtick.color": MUTED,
    "ytick.color": INK,
    "figure.facecolor": "#fcfaf4",
    "axes.facecolor": "#fcfaf4",
})


def read(folder, name="aggregates.json"):
    return json.loads((EXPERIMENTS / folder / name).read_text())


def format_number(value, decimals=2):
    return f"{value:,.{decimals}f}".replace(",", " ").replace(".", ",").replace("-", "−")


def signed(value):
    return ("+" if value > 0 else "") + format_number(value)


def axis_setup(height):
    fig, axis = plt.subplots(figsize=(6.3, height), layout="constrained")
    fig.get_layout_engine().set(w_pad=.16, h_pad=.14)
    axis.spines[["top", "right", "left"]].set_visible(False)
    axis.tick_params(length=0, pad=6)
    return fig, axis


def save(fig, filename):
    fig.savefig(FIGURES / filename, dpi=180)
    plt.close(fig)


def bars(filename, labels, values, xmax, units, decimals, colors, step):
    fig, axis = axis_setup(1.0 + .48 * len(labels))
    axis.barh(labels, values, height=.54, color=colors, zorder=3)
    axis.invert_yaxis()
    axis.set(xlim=(0, xmax), xlabel=units)
    axis.xaxis.set_major_locator(MultipleLocator(step))
    axis.xaxis.set_major_formatter(FuncFormatter(lambda value, _: format_number(value, int(step < 1))))
    axis.grid(axis="x", color="#eae1d2", zorder=0)
    for i, value in enumerate(values):
        axis.text(value + xmax * .023, i, format_number(value, decimals), va="center", fontweight="bold")
    save(fig, filename)


def intervals(filename, labels, series, xmin, xmax):
    fig, axis = axis_setup(1.2 + .55 * len(labels))
    axis.axvline(0, color="#87776a", linestyle="--", linewidth=1)
    axis.set(xlim=(xmin, xmax), ylim=(len(labels) - .5, -.5),
             yticks=range(len(labels)), yticklabels=labels, xlabel="Разница, п.п.")
    axis.xaxis.set_major_locator(MultipleLocator(.25))
    axis.xaxis.set_major_formatter(FuncFormatter(lambda value, _: format_number(value)))
    axis.grid(axis="y", color="#eee5d9")
    for title, rows, color, marker, offset in series:
        for i, row in enumerate(rows):
            mean = row["difference"] * 100
            low, high = (x * 100 for x in row["ci"])
            label = title if i == 0 else None
            axis.errorbar(mean, i + offset, xerr=[[mean-low], [high-mean]], fmt=marker, capsize=3,
                          color=color, label=label, markersize=5, linewidth=1.5)
            if len(series) == 1:
                axis.annotate(signed(mean), (mean, i), xytext=(0, 9), textcoords="offset points",
                              ha="center", va="bottom", color=color, fontweight="bold",
                              bbox={"facecolor": axis.get_facecolor(), "edgecolor": "none", "pad": 1})
    if len(series) > 1:
        axis.legend(loc="lower center", bbox_to_anchor=(.5, 1.01), ncols=2, frameon=False, fontsize=10)
    save(fig, filename)


def main():
    FIGURES.mkdir(parents=True, exist_ok=True)
    skip = read("07_skip_similarity")
    feedback = read("08_feedback_similarity")
    first_day = read("08_feedback_similarity", "first_day.json")
    flow = [skip["counts"]["skips"], skip["counts"]["chosen"], skip["analysis"]["both_embeddings"]]
    bars("cohort.png", ["Быстрые скипы", "Однозначный\nпереход", "Оба эмбеддинга"],
         flow, 85000, "Число пар", 0, [AMBER, AMBER, GREEN], 20000)
    rates = [row["rate"] * 100 for row in skip["analysis"]["quartiles"]]
    bars("after-skip.png", ["Q1 · непохожие", "Q2", "Q3", "Q4 · похожие"],
         rates, 33, "Прослушали больше половины, %", 2, ["#b4916a", "#b4916a", "#b4916a", AMBER], 10)
    bars("reaction-pairs.png", ["Лайк и дизлайк", "Два дизлайка", "Два лайка"],
         [feedback["geometry"]["all"]["cosine"][i] for i in [1, 0, 2]],
         .47, "Средняя косинусная близость", 3, ["#b4916a", GREEN, AMBER], .1)
    intervals("reaction-age.png", ["До суток", "1–7 дней", "7–28 дней", "28–56 дней"], [
        ("Лайк после лайка", feedback["temporal"]["liked"]["windows"], AMBER, "o", -.15),
        ("Дизлайк после дизлайка", feedback["temporal"]["disliked"]["windows"], GREEN, "s", .15),
    ], -.3, 1.05)
    intervals("first-day.png", ["До 30 минут", "30 минут – 2 ч", "2–6 ч", "6–24 ч"], [
        ("Лайк после лайка", first_day["windows"], AMBER, "o", 0),
    ], -.45, 1.1)

    files = {
        "02_returns": ["REPORT.md"],
        "07_skip_similarity": ["REPORT.md", "aggregates.json", "run.py"],
        "08_feedback_similarity": ["REPORT.md", "FIRST_DAY.md", "aggregates.json", "first_day.json",
                                   "run.py", "first_day.py"],
    }
    for folder, names in files.items():
        dest = MATERIALS / folder
        dest.mkdir(exist_ok=True)
        for name in names:
            copy2(EXPERIMENTS / folder / name, dest / name)


if __name__ == "__main__":
    main()
