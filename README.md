# Forecastr — Statistical Demand Forecasting MVP

A modular **Meta Astryx** React + **FastAPI** web application for uploading historical sales actuals, validating and aggregating demand time series (Weekly or Monthly), backtesting 9 statistical forecasting algorithms chronologically, comparing accuracy, and exporting structured 5-sheet Excel reports.

## Four-Stage Workflow

1. **Actuals Analysis**: Upload `.xlsx`/`.csv`, map columns flexibly, explore Weekly/Monthly historical trends by product & location, and build dynamic pivot tables with Sum/Avg/Min/Max, drill-down/drill-up, sorting, filtering, and Excel export.
2. **Data Validation**: Review 8 validation KPIs (including missing periods and potential outliers), edit flagged cells inline, confirm exclusions, and rerun validation without auto-removing unusual values.
3. **Forecast Configuration**: Configure frequency, horizon, product/location scope, backtesting, parameters, and run **Run All Models (9)** or **Run Selected Models**.
4. **Forecast Results**: Automatic Best Fit model selection, Dashboard/Chart/Grid views (Workbench + Model Comparison + Period Grid), manual model overrides with SQLite audit history, and 5-sheet Excel report download.

## Setup & Build

### 1. Python Backend Dependencies

```powershell
.\.venv\Scripts\pip.exe install -r requirements.txt
```

### 2. Meta Astryx Frontend (Build Static Assets)

```powershell
cd frontend
npm install
npm run build
```

## Run the Application

Start the FastAPI backend (which serves the built Meta Astryx React app from `frontend/dist` when present):

```powershell
.\.venv\Scripts\uvicorn.exe forecast_app.api.server:app --host 127.0.0.1 --port 8000
```

Or using `uvicorn` directly from an activated environment:

```powershell
uvicorn forecast_app.api.server:app --host 127.0.0.1 --port 8000
```

For frontend hot-reload during development, run Vite alongside FastAPI:

```powershell
cd frontend
npm run dev
```

## Run Unit & API Tests

```powershell
.\.venv\Scripts\pytest.exe -v
```
