# NETRA Hb · ASHA classroom and screening guide

## Start in PyCharm

1. Extract the ZIP and open `netra-hb-main` in PyCharm. Select a Python 3.11 virtual environment.
2. Run `python -m pip install -r requirements-app.txt` in PyCharm’s Terminal.
3. Run **Netra-Hb** from the Run menu or run `python run_netra.py`. Open the address printed in the terminal, normally `http://127.0.0.1:8501`.
4. Create your local account the first time. NETRA installs the eight fictional rural Hb datasets automatically. **Demo data** is read-only. Switch to **My records** to enter your own practice or authorised records.
5. Choose English, ಕನ್ನಡ or हिन्दी at the top. Section names, short explanations, patient result wording and counselling cards follow this selection. Some worker data-entry labels and exported PDFs are in English. Listen uses an installed local browser voice where available.

## What each screen does

| Screen | Why it is here and what to do |
|---|---|
| **Today** | Check recent screening activity, house counts and overdue follow-up. The shortcuts open house visits, screening and referral. |
| **House visits** | Press **Save house visit** even if nobody was home. The same area and household code count once per day. Completing a screening can also record the visit. |
| **Beneficiaries** | Search by name, ID or household code. Add the minimum information required, record acknowledgement and correct details before the test. Enter a date of birth, age in months or whole years. Use age in months for young children and when near a guideline boundary. |
| **Start screening** | Confirm who was tested. Copy the blood Hb reading and unit, select the method, and verify the context. Use **Save draft** if information is missing. Select **Review Hb result** and **Confirm and save result** to file a completed record. |
| **Results & history** | Choose a beneficiary and test. Show the large result to the person, read the explanation aloud, and mark counselling given. Open old measurements, download a basic English PDF or CSV, or open the care record. The scatter chart displays actual readings without connecting missing measurements. |
| **Referrals & follow-up** | The low-Hb worklist updates automatically. Select overdue, scheduled, contacted, or the clinician-documented treatment list. Record destination, dates, notes, and status. Administrators may transcribe a clinician’s documented decision with a reference. |
| **Daily tally** | Select the day and village. Houses include unsuccessful contacts. People count once by their latest completed test that day. Referral and clinician-documented treatment decisions use their own recorded dates. Download the tally for the end of shift. |
| **Screening analytics** | Compare date periods, Hb distributions, age groups, classification and service areas. Select a result bar to see aggregate counts behind it. Area charts show grouped records. Coverage requires a verified denominator. Screening counts describe tested people and cannot establish village prevalence. |
| **Counselling & AI help** | Use short cards on Hb, food, follow-up and urgent help. Ask a question in English, Kannada or Hindi to retrieve locally stored wording. The app does not send the question or patient data to an AI service. |
| **Data & settings** | Review flagged entries, see the applied guideline, export example CSVs and import authorised screening files. Administrators can add worker accounts. |

## Classroom data

The eight CSVs cover fictional villages in Karnataka, Tamil Nadu, Odisha, Rajasthan, Uttar Pradesh, Bihar, Assam and Maharashtra. Together they contain **904 screening records for 880 fictional beneficiaries**, with repeated measurements, drafts, screen-positive and screen-negative results, and clinician-decision and follow-up examples. The dates are January to November 2026. At first launch, Daily tally opens on the latest example date, 30 November 2026. The closing-day sample has 32 households visited, 40 people tested, 17 with no anaemia on that test, 23 with low Hb, and 8 clinician-documented treatment decisions. These are generated training records and are not government or epidemiological data.

The source files are under `src/netra/anaemia/demo_assets`. Regenerate them using `python -m scripts.build_anaemia_demo`. Do not edit a bundled demo file in place to import new records. Open **My records → Data & settings**, download the header or example, save UTF-8 CSV, then preview and confirm. A blank `hb_value` creates a draft. Use stable beneficiary IDs, explicit units and `quality_confirmed=yes` only for a verified source reading. Review each import's errors and duplicate skips. Existing patient details are not changed by the CSV. Limits are 3,000 rows or 4 MiB per file.

## Hb logic and field limits

The default profile uses [India’s AMB Abhiyaan 2026 operational guidelines](https://www.nhm.gov.in/New-Update-2025-26/Nutrition/AMB-guidelines/AMB-Abhiyaan-Guidelines.pdf#page=55), Chapter 4, and [WHO’s 2024 Hb guidance](https://www.who.int/publications/i/item/9789240088542), Tables 2–5, for age, pregnancy, altitude and smoking adjustments. A WHO-only profile is also available. The original entered value stays on file and is separate from the value used to classify the blood result. Missing context, unsupported ages or unreliable measurements are held for review. The prototype directs severe screening results to urgent facility assessment. Clinic teams decide diagnosis, treatment and retesting. The photo research pages are separate from the blood Hb workflow.

The explanation assistant uses local text matching and checked response templates. Classification comes from the versioned rules, not generated text or the photo model. The English, Kannada and Hindi wording is project-authored and should be reviewed by the deploying clinical authority and local-language reviewers. Review the local programme and device procedures before any field use.

## Local operation and privacy

A local SQLite database stores records and drafts. The app does not require internet after dependencies are installed, provided the browser can reach the running local server. Multi-device synchronisation and offline phone entry while disconnected from the server are outside this release. It does not send notifications outside the app, connect to official government portals, or replace clinical supervision. Local records are account-scoped. Use an approved, encrypted device and authorised deployment before storing real information. Public deployment and unprotected backups are unsafe for beneficiary data.

The optional API starts with `python run_netra_api.py` and binds to loopback. `POST /api/session` takes a local username and password, `POST /api/classify` runs the same Hb rules, and `GET /api/summary?mode=demo` returns aggregate counts. Classification and counts require a bearer token. The API returns no patient names or records.

Run `python -m pytest -q` using the development requirements to repeat the automated checks.
