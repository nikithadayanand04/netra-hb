"""Generate eight rural screening collections with fictional identities."""

from calendar import monthrange
import csv
from datetime import date, timedelta
from random import Random

from src.netra.anaemia import rules
from src.netra.anaemia.intake import ASSETS, FIELDS

AREAS = (
    ("Karnataka, Demo village KA-01", 720, "karnataka"),
    ("Tamil Nadu, Demo village TN-01", 120, "tamil-nadu"),
    ("Odisha, Demo village OD-01", 230, "odisha"),
    ("Rajasthan, Demo village RJ-01", 360, "rajasthan"),
    ("Uttar Pradesh, Demo village UP-01", 100, "uttar-pradesh"),
    ("Bihar, Demo village BR-01", 60, "bihar"),
    ("Assam, Demo village AS-01", 95, "assam"),
    ("Maharashtra, Demo village MH-01", 560, "maharashtra"),
)
END = date(2026, 11, 30)
CONTEXTS = (
    (16, "Female", rules.CONTEXTS[0], "", ""), (39, "Male", "Not applicable", "", ""),
    (91, "Female", rules.CONTEXTS[0], "", ""), (158, "Male", "Not applicable", "", ""),
    (246, "Female", "Pregnant", 1, ""), (315, "Female", "Pregnant", 2, ""),
    (350, "Female", "Pregnant", 3, ""), (332, "Female", "Early lactation", "", 2),
    (410, "Female", rules.CONTEXTS[0], "", ""), (480, "Male", "Not applicable", "", ""),
)


def build():
    ASSETS.mkdir(exist_ok=True)
    for index, (area, elevation, slug) in enumerate(AREAS, 1):
        rng = Random(82103 + index)
        with (ASSETS / f"{slug}-synthetic-rural-hb.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, FIELDS)
            writer.writeheader()
            for period in range(12):
                year, month = 2026, period + 1
                if month <= END.month:
                    for pos in range(10):
                        day = (END if month == END.month and pos >= 4 else
                               date(year, month, 1 + (pos * 3) % monthrange(year, month)[1]))
                        age, sex, context, trimester, lactation = CONTEXTS[pos]
                        code = f"D{index:02}-{period:02}-{pos:02}"
                        sample = (11.9, 6.5, 10.7, 11.7, 10.7, 9.8, 12.1, 8.5, 12.9, 14.0)[pos]
                        sample = round(sample + rng.choice((-.2, 0, .1, .2, .4)), 1)
                        unit = "g/L" if pos % 4 == 1 else "g/dL"
                        hb = (str(round(sample * 10)) if unit == "g/L" else str(sample))
                        method = rules.METHODS[0] if pos % 3 else rules.METHODS[1]
                        data = dict(beneficiary_id=code, name=f"Demo beneficiary {code}", area=area,
                                    household=f"D{index:02}-HOME-{pos // 2:02}", visit_date=day, age_months=age,
                                    sex=sex, context=context, trimester=trimester, lactation_months=lactation,
                                    altitude_m=elevation, smoking="No", hb_value=hb, hb_unit=unit, method=method,
                                    quality_confirmed="yes" if pos != 3 else "no", source_ref=f"Fictional test {code}")
                        if pos == 9 and period % 3 == 1:
                            data["hb_value"] = ""
                        writer.writerow(data)
                        if pos == 8 and period in (6, 8, 9):
                            later = min(day + timedelta(days=31), END)
                            data.update(visit_date=later, age_months=age + rules.elapsed_months(day, later),
                                        hb_value=str(round(sample + 0.3, 1)), source_ref=f"Fictional repeat {code}")
                            writer.writerow(data)


if __name__ == "__main__":
    build()
