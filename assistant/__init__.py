"""'Ask your health data': answers plain-language questions over the DHIS2 warehouse.

Separate from the ETL package: it only reads the dbt marts and writes its own
`assistant` schema, so the pipeline runs without it.
"""
