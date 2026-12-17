# Supply Chain Inventory Analytics

A data analytics project for evaluating inventory levels, supplier performance,
purchase orders, shipments, and daily demand across products and warehouses.

This repository is currently in the environment and dataset-design phase. The
analytics, database, dashboard, and reporting modules will be implemented in
later project stages.

## Prerequisites

- Python 3.11 or newer
- Git
- PostgreSQL (required when the database layer is implemented)

## Local setup

1. Clone the repository and enter the project directory:

   ```bash
   git clone git@github.com:SakthivelVinayagam/supply-chain-inventory-analytics.git
   cd supply-chain-inventory-analytics
   ```

2. Create a virtual environment:

   ```powershell
   py -3.11 -m venv .venv
   ```

3. Activate it in PowerShell:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

   On macOS or Linux, run:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

4. Install the dependencies:

   ```bash
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```

5. Create the local environment file:

   ```powershell
   Copy-Item .env.example .env
   ```

   On macOS or Linux, run `cp .env.example .env` instead. Update `.env` with
   the local PostgreSQL connection values when the database layer is available.

## Dataset design

Raw CSV inputs belong in `data/raw/`. Field definitions, primary keys, foreign
keys, types, valid ranges, and cross-file relationships are documented in
[`docs/data_dictionary.md`](docs/data_dictionary.md).

## Project status

Day 2 establishes the development environment and dataset contracts only. The
existing empty module paths are intentionally preserved for later tasks.
