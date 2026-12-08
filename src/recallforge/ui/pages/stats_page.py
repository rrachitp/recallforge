"""Stats: activity, calendar heat map, calibration of FSRS on your reviews, and the workload simulator."""
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QWidget

from ...core.evaluation import workload_table
from ..kit.charts import BarChart, Heatmap, LineChart
from ..kit.widgets import Card, PageHeader, StatCard, button, label, page_layout, scroll_page
from ..kit.worker import run_in_thread


class StatsPage(QWidget):
    def __init__(self, engine, shell):
        super().__init__()
        self.engine, self.shell = engine, shell
        outer = page_layout(self, margins=0, spacing=0)
        inner = QWidget()
        lay = page_layout(inner)
        outer.addWidget(scroll_page(inner))
        lay.addWidget(PageHeader("Stats", "Your activity, and how well FSRS predicts your memory."))

        tiles = QHBoxLayout()
        self.t_rev = StatCard("Reviews (30 days)", "0", "history")
        self.t_ret = StatCard("True retention", "-", "check", "remembered on long-term reviews")
        self.t_ll = StatCard("Log loss", "-", "chart", "lower is better")
        self.t_rmse = StatCard("RMSE (bins)", "-", "trend", "predicted vs actual recall")
        for t in (self.t_rev, self.t_ret, self.t_ll, self.t_rmse):
            tiles.addWidget(t)
        lay.addLayout(tiles)

        a = Card("true", padding=20, spacing=6)
        a.add(label("Activity", "title"))
        self.per_day = BarChart("Reviews per day, last 30 days")
        self.per_day.setMinimumHeight(220)
        a.add(self.per_day)
        self.heat = Heatmap("Last 12 weeks: reviews per day (rows Mon to Sun)")
        self.heat.setMinimumHeight(220)
        a.add(self.heat)
        lay.addWidget(a)

        c = Card("true", padding=20, spacing=6)
        c.add(label("Calibration", "title"))
        c.add(label("For long-term reviews, the recall chance FSRS predicted (x) against how often you actually "
                    "remembered (y). A well-calibrated model stays close to the diagonal.", "caption", wrap=True))
        self.cal = LineChart("", "predicted recall", "actual recall", fill=False)
        self.cal.setMinimumHeight(260)
        c.add(self.cal)
        lay.addWidget(c)

        s = Card("true", padding=20, spacing=6)
        row = QHBoxLayout()
        row.addWidget(label("What does higher retention cost?", "title"), 1)
        sb = button("Run simulation", "outlined", icon="play")
        sb.clicked.connect(self.simulate)
        row.addWidget(sb)
        s.add(row)
        s.add(label("A year of 20 new cards a day, simulated with FSRS memory dynamics (5 runs each). Asking for "
                    "95% instead of 90% retention costs far more reviews for few extra cards known.", "caption", wrap=True))
        self.sim = BarChart("Average reviews per day")
        self.sim.setMinimumHeight(240)
        s.add(self.sim)
        self.sim_note = label("", "caption", wrap=True)
        s.add(self.sim_note)
        lay.addWidget(s)
        lay.addStretch(1)
        self.refresh()

    def refresh(self):
        eng = self.engine
        per = eng.reviews_per_day(30)
        self.per_day.set_data([d if i % 5 == 0 else "" for i, (d, _n) in enumerate(per)], {"reviews": [n for _d, n in per]})
        self.t_rev.set(str(sum(n for _d, n in per)))
        m, labels = eng.heatmap(12)
        self.heat.set_matrix(m, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], labels)
        cal = eng.calibration()
        self.cal.clear()
        self.cal.set_series("ideal", [(0, 0), (1, 1)])
        if cal["n"]:
            self.cal.set_series("you", [(p, a) for p, a, _n in cal["bins"]])
            self.t_ret.set(f"{cal['true_retention'] * 100:.1f}%", f"{cal['n']} long-term reviews")
            self.t_ll.set(f"{cal['log_loss']:.3f}")
            self.t_rmse.set(f"{cal['rmse_bins']:.3f}")

    def simulate(self):
        run_in_thread(lambda _w: workload_table(365, 20, 5), on_result=self._sim_done,
                      on_error=lambda e: self.shell.toast(e, "error"))

    def _sim_done(self, rows):
        self.sim.set_data([r["scheduler"] for r in rows], {"reviews/day": [r["reviews_per_day"] for r in rows]})
        self.sim_note.setText("   ·   ".join(f"{r['scheduler']}: {r['cards_known']} cards known, "
                                             f"{r['recall_rate'] * 100:.0f}% recalled" for r in rows))
