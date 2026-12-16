# Forecastr — Statistical Demand Forecasting MVP

A modular Python & Streamlit web application for uploading historical sales actuals, validating and aggregating demand time series (Weekly or Monthly), backtesting 9 statistical forecasting algorithms chronologically, comparing accuracy, and exporting structured 5-sheet Excel reports.

## Four-Stage Workflow

1. **Actuals Analysis**: Upload `.xlsx`/`.csv`, map columns flexibly, explore Weekly/Monthly historical trends by product & location, and build dynamic pivot tables with Sum/Avg/Min/Max, drill-down/drill-up, sorting, filtering, and Excel export.
2. **Data Validation**: Review 8 validation KPIs (including missing periods and potential outliers), edit flagged cells inline, confirm exclusions, and rerun validation without auto-removing unusual values.
3. **Forecast Configuration**: Configure frequency, horizon, product/location scope, backtesting, parameters, and run **Run All Models (9)** or **Run Selected Models**.
4. **Forecast Results**: Automatic Best Fit model selection, Dashboard/Chart/Grid views (Workbench + Model Comparison + Period Grid), manual model overrides with SQLite audit history, and 5-sheet Excel report download.

## Setup & Run

```powershell
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\streamlit.exe run app.py
```

## Run Unit Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Deploy Online (Streamlit Community Cloud)

1. Create a new GitHub repository and push this project:
   ```powershell
   git remote add origin https://github.com/<your-username>/<your-repo>.git
   git branch -M main
   git push -u origin main
   ```
2. Sign in to [share.streamlit.io](https://share.streamlit.io) with GitHub and click **Create app**.
3. Select your repository, branch `main`, and main file path `app.py`, then click **Deploy**.

