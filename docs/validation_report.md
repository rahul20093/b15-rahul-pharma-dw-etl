# MySQL validation status

The prior PASS results were executed against the earlier SQLite implementation and do not validate this MySQL conversion. Run `python .\src\etl_dim_hcp.py --phase validate` after loading the sample data into MySQL. The runner performs seven checks and records results to the configured timestamped log. Do not treat the earlier SQLite outputs as MySQL execution evidence.
