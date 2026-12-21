# Commercial Pharma HCP Territory Realignment ETL (MySQL)

## Setup

1. Start MySQL and create the database named in `config.ini`:

```sql
CREATE DATABASE commercial_pharma_scd2;
```

2. Review `config.ini` connection settings; the file currently contains the local demo values you supplied.
3. From this project directory, install the connector and run the pipeline phases:

```powershell
python -m pip install -r requirements.txt
python .\src\etl_dim_hcp.py --phase init --reset
python .\src\etl_dim_hcp.py --phase day1
python .\src\etl_dim_hcp.py --phase day2
python .\src\etl_dim_hcp.py --phase product
python .\src\etl_dim_hcp.py --phase facts
python .\src\etl_dim_hcp.py --phase validate
python .\src\etl_dim_hcp.py --phase evidence
```

`--reset` drops the project tables. The database must already exist. Each invocation writes a timestamped log under the configured `log_dir`.

## Four Python files

- `src/db_connector.py`: config, MySQL connection and timestamped logging.
- `src/cleansing.py`: reusable source cleansing/default rules.
- `src/etl_dim_hcp.py`: database initialization and Day 1/Day 2 HCP dimension pipeline plus phase runner.
- `src/etl_fact_sales.py`: product/fact loads, validation checks and CSV evidence exports.

SQL schema and seed scripts are under `ddl/`. Source CSVs are under `data/`. The project uses MySQL `AUTO_INCREMENT`, `DATETIME`, `DECIMAL`, InnoDB transactions, and `%s` connector parameters.

Each warehouse/control table includes a `load_db` timestamp. MySQL populates it when a row is inserted; the ETL initializer adds the column to existing project tables that do not have it yet.


## Git repository setup

The project is organized for GitHub with separate `src/`, `ddl/`, `data/`, `tests/`, `docs/`, and `evidence/` folders. Copy `config.ini.example` to `config.ini` and set local MySQL credentials before running. `.gitignore` excludes local config, logs, and database files so credentials and generated runtime artifacts are not committed.
