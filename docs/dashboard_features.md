# New dashboard features (December 2026)

| Feature | Where in the app | Code |
|---|---|---|
| **Village heatmap**: map bubbles (size = people screened, colour = share with low Hb), a village × month heatmap, and a ranking table | Anaemia workspace → *Screening analytics* | `app/anaemia/insights.py` · `show_village_heatmap` |
| **Care funnel**: Screened → Low Hb → Referred → Treatment documented → Seen at health centre → Follow-up completed, with the biggest drop named | *Today* and *Screening analytics* | `show_care_funnel` |
| **Before vs after**: one line per person from first to latest measured Hb, improved / same / lower counts, average change, category movement table | *Screening analytics* | `show_before_after` |
| **Result card**: lab-report style image of a photo result (photo, result, Hb gauge with cut-off, severity, score and band, photo checks, date, QR code), downloadable as PNG | Photo screening page, under the result | `app/result_card.py` |

All three dashboard charts follow the filters at the top of *Screening analytics* (dates, area, status, age group, Hb category).

Notes
- Map pins: villages are placed near their state's centre unless you add exact locations in
  `app/anaemia/village_locations.csv` (columns `area,lat,lon`, area spelled exactly as in the records).
  The map's base layer is downloaded by Plotly, so it needs internet; the village × month heatmap and ranking work offline.
- The QR code needs `pip install segno` (now in the requirements files); without it the card is drawn without the QR code.
- The demo data is synthetic and very even across villages (about 52–56% low Hb everywhere), and its 24 re-tested
  people barely change. With real records the heatmap and before/after charts will show real differences.
- Tests for the data behind the charts: `tests/test_insights.py`.
