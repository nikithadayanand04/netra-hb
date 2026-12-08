"""Data steps behind the village heatmap, before-vs-after and care funnel dashboard features."""
import sys
import types
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "src")]
for name in ("plotly", "plotly.express", "plotly.graph_objects", "streamlit"):   # drawing libraries not needed here
    sys.modules.setdefault(name, types.ModuleType(name))

from anaemia import insights  # noqa: E402


def rows():
    return pd.DataFrame([
        # person 1: low, referred, attended, treated, follow-up done, re-tested higher
        dict(person_id=1, event_day="2026-01-05", area="Karnataka, Demo village KA-01", status="Completed",
             classification="Moderate anaemia", measured_gl=85.0, referral_status="Attended",
             treatment_status="Treatment started", follow_status="Completed"),
        dict(person_id=1, event_day="2026-03-05", area="Karnataka, Demo village KA-01", status="Completed",
             classification="Mild anaemia", measured_gl=104.0, referral_status="Attended",
             treatment_status="Treatment started", follow_status="Completed"),
        # person 2: low, referred only
        dict(person_id=2, event_day="2026-01-07", area="Karnataka, Demo village KA-01", status="Completed",
             classification="Severe anaemia", measured_gl=62.0, referral_status="Referred",
             treatment_status="Not documented", follow_status="Due"),
        # person 3: normal; person 4: draft (excluded)
        dict(person_id=3, event_day="2026-02-01", area="Bihar, Demo village BR-01", status="Completed",
             classification="No anaemia on this test", measured_gl=130.0, referral_status=None,
             treatment_status=None, follow_status=None),
        dict(person_id=4, event_day="2026-02-02", area="Bihar, Demo village BR-01", status="Draft",
             classification="Pending", measured_gl=None, referral_status=None, treatment_status=None,
             follow_status=None),
    ])


def test_village_summary_counts_valid_completed_results():
    s = insights.village_summary(rows()).set_index("area")
    assert s.loc["Karnataka, Demo village KA-01", "screened"] == 3
    assert s.loc["Karnataka, Demo village KA-01", "low_hb"] == 3
    assert s.loc["Bihar, Demo village BR-01", "low_share"] == 0


def test_locate_places_known_states_and_flags_unknown():
    loc = insights.locate(pd.Series(["Karnataka, Demo village KA-01", "Atlantis, Village 1"])).set_index("area")
    assert 12 < loc.loc["Karnataka, Demo village KA-01", "lat"] < 17
    assert loc.loc["Atlantis, Village 1", "located"] == "unknown"


def test_monthly_grid_shares():
    g = insights.monthly_grid(rows())
    assert g.loc["Karnataka, Demo village KA-01", "2026-01"] == 1.0
    assert pd.isna(g.loc["Bihar, Demo village BR-01", "2026-01"])


def test_before_after_pairs_first_and_latest():
    p = insights.before_after(rows())
    assert list(p["person_id"]) == [1]
    assert p["change"].iloc[0] == 1.9 and p["outcome"].iloc[0] == "Improved"


def test_care_funnel_steps_use_latest_result_per_person():
    f = insights.care_funnel(rows()).set_index("step")["people"]
    assert f["Screened"] == 3 and f["Low Hb found"] == 2 and f["Referred"] == 2
    assert f["Treatment documented"] == 1 and f["Seen at health centre"] == 1 and f["Follow-up completed"] == 1
    assert f.is_monotonic_decreasing
