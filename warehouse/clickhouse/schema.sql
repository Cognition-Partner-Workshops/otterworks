CREATE DATABASE IF NOT EXISTS dw_copy;

CREATE TABLE IF NOT EXISTS dw_copy.customer_account (
    customer_id Nullable(String),
    account_number Nullable(String),
    account_name Nullable(String),
    region Nullable(String)
) ENGINE = MergeTree ORDER BY tuple();

CREATE TABLE IF NOT EXISTS dw_copy.invoice_header (
    invoice_id Nullable(String),
    customer_id Nullable(String),
    invoice_dt Nullable(String),
    bill_dt Nullable(String),
    currency_cd Nullable(String),
    total_amount Nullable(Decimal(18, 2)),
    tax_amount Nullable(Decimal(18, 2)),
    invoice_number Nullable(String)
) ENGINE = MergeTree ORDER BY tuple();

CREATE TABLE IF NOT EXISTS dw_copy.invoice_line (
    invoice_line_id Nullable(String),
    invoice_id Nullable(String),
    line_type Nullable(String),
    amount Nullable(Decimal(18, 2))
) ENGINE = MergeTree ORDER BY tuple();

CREATE TABLE IF NOT EXISTS dw_copy.payment (
    payment_id Nullable(String),
    invoice_id Nullable(String),
    payment_dt Nullable(String),
    amount Nullable(Decimal(18, 2))
) ENGINE = MergeTree ORDER BY tuple();

CREATE TABLE IF NOT EXISTS dw_copy.gl_account (
    gl_account_id Nullable(String),
    account_number Nullable(String),
    account_name Nullable(String)
) ENGINE = MergeTree ORDER BY tuple();

CREATE TABLE IF NOT EXISTS dw_copy.gl_journal_line (
    journal_line_id Nullable(String),
    invoice_id Nullable(String),
    gl_account_id Nullable(String),
    posting_dt Nullable(String),
    debit_amount Nullable(Decimal(18, 2)),
    credit_amount Nullable(Decimal(18, 2))
) ENGINE = MergeTree ORDER BY tuple();
