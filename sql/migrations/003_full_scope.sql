-- Full-scope extracts: every indicator, data set and data element, not a fixed list.
-- Metadata tables are snapshots reloaded on every run, so they are recreated here
-- with DHIS2's own codes (nullable) instead of codes from config.

DROP TABLE IF EXISTS raw.dhis2_indicators CASCADE;  -- staging views are rebuilt by dbt
CREATE TABLE raw.dhis2_indicators (
    id                      text PRIMARY KEY,
    code                    text,
    name                    text NOT NULL,
    short_name              text,
    description             text,
    numerator_description   text,
    denominator_description text,
    indicator_type          text,
    factor                  integer,
    source_last_updated     timestamp,
    _run_id                 uuid NOT NULL,
    _source                 text NOT NULL,
    _loaded_at              timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS raw.dhis2_indicator_group_members (
    group_id     text NOT NULL,
    group_name   text NOT NULL,
    indicator_id text NOT NULL,
    _run_id      uuid NOT NULL,
    _source      text NOT NULL,
    _loaded_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (group_id, indicator_id)
);

DROP TABLE IF EXISTS raw.dhis2_data_sets CASCADE;
CREATE TABLE raw.dhis2_data_sets (
    id                  text PRIMARY KEY,
    code                text,
    name                text NOT NULL,
    short_name          text,
    period_type         text,
    timely_days         numeric,
    source_last_updated timestamp,
    _run_id             uuid NOT NULL,
    _source             text NOT NULL,
    _loaded_at          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS raw.dhis2_data_elements (
    id                  text PRIMARY KEY,
    code                text,
    name                text NOT NULL,
    short_name          text,
    form_name           text,
    value_type          text,
    aggregation_type    text,
    data_set_ids        text[] NOT NULL,
    group_names         text[] NOT NULL,
    source_last_updated timestamp,
    _run_id             uuid NOT NULL,
    _source             text NOT NULL,
    _loaded_at          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS raw.dhis2_data_element_values (
    data_element_id text NOT NULL,
    org_unit_id     text NOT NULL,
    period          text NOT NULL,
    value           numeric,
    _run_id         uuid NOT NULL,
    _source         text NOT NULL,
    _loaded_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (data_element_id, org_unit_id, period)
);

ALTER TABLE raw.dhis2_org_units ADD COLUMN IF NOT EXISTS geometry jsonb;
ALTER TABLE raw.dhis2_outliers ADD COLUMN IF NOT EXISTS category_option_combo_name text;

-- Rolling values were labelled LAST_12_MONTHS; windows are now current_12m / previous_12m.
DELETE FROM raw.dhis2_indicator_values_rolling WHERE window_label = 'LAST_12_MONTHS';
DELETE FROM raw.dhis2_reporting_rates_rolling WHERE window_label = 'LAST_12_MONTHS';
