# Production Shift Report Agent

## Overview

The Production Shift Report Agent is an AI-powered application
that analyzes manufacturing production data and generates
shift performance reports.

The application sends the current and previous shift CSV files to
Claude. Claude reads and checks them, calculates the production metrics,
detects anomalies and generates a management-ready report.

## Features

- CSV upload
- File checks by the AI agent
- Production KPI calculations by the AI agent
- Current vs previous shift comparison by the AI agent
- Anomaly detection by the AI agent
- AI-generated shift report
- Report download

The rules for all of these are in agent/instructions.md.

## Architecture

The application uses:

- Streamlit for the UI
- Pandas to display result tables
- Claude API for file checking, analysis and report generation

## Project Structure

- app.py: Main UI and workflow controller
- agent/: AI agent instructions and orchestration
- data/sample/: Sample production CSV files
- reports/: Generated reports
- tests/: Tests for the agent

## Installation

Create a virtual environment:

    python -m venv .venv

Activate it in Windows PowerShell:

    .\.venv\Scripts\Activate.ps1

Install dependencies:

    pip install -r requirements.txt

## Configuration

Create a .env file in the project root.

Add:

    ANTHROPIC_API_KEY=your_api_key
    ANTHROPIC_MODEL=your_available_model_id

## Run the application

    streamlit run app.py

The application will open in your browser.

## Workflow

1. Upload current shift CSV.
2. Upload previous shift CSV.
3. Click Generate Shift Report.
4. The application sends both files to Claude as text.
5. Claude checks the files. Problems are shown and no report is made.
6. Claude calculates the metrics and compares the shifts.
7. Claude detects anomalies and writes the report.
8. The report is displayed and can be downloaded.

## Testing

Run tests from the project folder. These are offline and free:

    .\.venv\Scripts\python.exe -m pytest

To also check Claude's real answers on the sample files (one billed call):

    $env:RUN_LIVE_TEST = "1"
    .\.venv\Scripts\python.exe -m pytest

## Agent Design

The agent makes one Claude API call per report.

Claude checks the files, performs the calculations, detects anomalies,
compares shift performance, prioritizes findings and generates
recommendations. The reply follows a fixed JSON schema.

Python does not verify the checks or numbers Claude returns, so confirm
important figures against the source files.

The application does not allow the LLM to modify production data
or perform external actions.