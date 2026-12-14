-- Raw layer: data as delivered by the DHIS2 API, typed but not reshaped.
-- Every table carries _run_id, _source and _loaded_at for lineage.
CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.dhis2_org_units (
    id                  text PRIMARY KEY,
    name                text NOT NULL,
    short_name          text,
    code                text,
    level               smallint NOT NULL,
    path                text NOT NULL,
    parent_id           text,
    opening_date        timestamp,
    closed_date         timestamp,
    source_last_updated timestamp,
    _run_id             uuid NOT NULL,
    _source             text NOT NULL,
    _loaded_at          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS raw.dhis2_indicators (
    id                      text PRIMARY KEY,
    code                    text NOT NULL UNIQUE,
    indicator_group         text NOT NULL,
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

CREATE TABLE IF NOT EXISTS raw.dhis2_data_sets (
    id                  text PRIMARY KEY,
    code                text NOT NULL UNIQUE,
    name                text NOT NULL,
    period_type         text,
    timely_days         numeric,
    source_last_updated timestamp,
    _run_id             uuid NOT NULL,
    _source             text NOT NULL,
    _loaded_at          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS raw.dhis2_indicator_values (
    indicator_id text NOT NULL,
    org_unit_id  text NOT NULL,
    period       text NOT NULL,
    value        numeric,
    _run_id      uuid NOT NULL,
    _source      text NOT NULL,
    _loaded_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (indicator_id, org_unit_id, period)
);

CREATE TABLE IF NOT EXISTS raw.dhis2_indicator_values_rolling (
    indicator_id text NOT NULL,
    org_unit_id  text NOT NULL,
    window_label text NOT NULL,
    value        numeric,
    _run_id      uuid NOT NULL,
    _source      text NOT NULL,
    _loaded_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (indicator_id, org_unit_id, window_label)
);

CREATE TABLE IF NOT EXISTS raw.dhis2_reporting_rates (
    data_set_id text NOT NULL,
    metric      text NOT NULL,
    org_unit_id text NOT NULL,
    period      text NOT NULL,
    value       numeric,
    _run_id     uuid NOT NULL,
    _source     text NOT NULL,
    _loaded_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (data_set_id, metric, org_unit_id, period)
);

CREATE TABLE IF NOT EXISTS raw.dhis2_reporting_rates_rolling (
    data_set_id  text NOT NULL,
    metric       text NOT NULL,
    org_unit_id  text NOT NULL,
    window_label text NOT NULL,
    value        numeric,
    _run_id      uuid NOT NULL,
    _source      text NOT NULL,
    _loaded_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (data_set_id, metric, org_unit_id, window_label)
);

CREATE TABLE IF NOT EXISTS raw.dhis2_outliers (
    data_element_id           text NOT NULL,
    data_element_name         text,
    org_unit_id               text NOT NULL,
    period                    text NOT NULL,
    category_option_combo_id  text NOT NULL,
    attribute_option_combo_id text NOT NULL,
    value                     numeric,
    median                    numeric,
    z_score                   numeric,
    lower_bound               numeric,
    upper_bound               numeric,
    algorithm                 text NOT NULL,
    capped                    boolean NOT NULL,
    _run_id                   uuid NOT NULL,
    _source                   text NOT NULL,
    _loaded_at                timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (data_element_id, org_unit_id, period,
                 category_option_combo_id, attribute_option_combo_id)
);
