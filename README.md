# Zippto Night Owl

Reproducible analysis of midnight-to-4 AM delivery economics and the randomized free-delivery offer.

## Run locally

Use Python 3.11 or 3.12. Install the pinned packages, then run from the project root:

```powershell
python -m pip install -r requirements.txt
python src/clean.py && python src/economics.py && python src/experiment.py
python -m unittest discover -s tests
streamlit run app/streamlit_app.py
```

The scripts read source files from `data/raw/` when present, otherwise from the supplied `dataset/` folder. Raw order data is excluded from Git. The cleaned parquet and analysis outputs are generated under `data/clean/` and `answers/`.

## Deliverables

- [Analysis report](report/report.md) and [PDF report](report/report.pdf)
- [One-page CFO memo](report/cfo_memo.md)
- [Answer table](answers/answer_table.md), with one SQL file per answer in `sql/`
- [Streamlit dashboard source](app/streamlit_app.py)
- Dashboard link: deploy this repository to Streamlit Community Cloud; **live URL pending publication/deployment**.

## Deploy to Streamlit Community Cloud

1. Publish this project as a public GitHub repository. Include `data/clean/orders.parquet`, the cleaned dimensions/assignments, and generated economics outputs; keep raw data out of Git.
2. Set the app file to `app/streamlit_app.py`. Community Cloud installs dependencies from `requirements.txt`.
3. If you regenerate the cleaned outputs, run the three scripts above before pushing.
4. Open the deployed app and compare the unfiltered KPIs with `answers/answer_table.md` (for matching measures and definitions).

## Data notes

Definitions and source cost inputs are in `dataset/questions.md`, `dataset/cost_sheet.json`, and `dataset/cost_rider_by_hour.csv`. See [decisions.md](decisions.md) for cleaning, allocation, and ambiguity decisions. The report's live dashboard link remains pending until the repository is made public and deployed.
