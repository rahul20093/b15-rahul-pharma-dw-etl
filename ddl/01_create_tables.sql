CREATE DATABASE IF NOT EXISTS commercial_pharma_scd2;
USE commercial_pharma_scd2;

CREATE TABLE IF NOT EXISTS Dim_HCP (
  hcp_sk INT NOT NULL AUTO_INCREMENT,
  hcp_id VARCHAR(20) NOT NULL,
  npi VARCHAR(15) NOT NULL,
  full_name VARCHAR(100) NOT NULL,
  specialty VARCHAR(50) NOT NULL,
  clinic_city VARCHAR(50) NOT NULL,
  territory_code VARCHAR(20) NOT NULL,
  tier VARCHAR(20) NOT NULL,
  email VARCHAR(100) NOT NULL,
  eff_start_date DATETIME NOT NULL,
  eff_end_date DATETIME NOT NULL,
  is_current BOOLEAN NOT NULL,
  created_date DATETIME NOT NULL,
  modified_date DATETIME NOT NULL,
  load_db DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (hcp_sk),
  INDEX ix_hcp_natural_current (hcp_id, is_current),
  CHECK (is_current IN (0,1)),
  CHECK (eff_start_date <= eff_end_date)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS Dim_Product (
  product_sk INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  product_id VARCHAR(20) NOT NULL UNIQUE,
  brand_name VARCHAR(100) NOT NULL,
  therapeutic_area VARCHAR(50) NOT NULL,
  unit_price DECIMAL(10,2) NOT NULL,
  rebate_pct DECIMAL(5,2) NOT NULL DEFAULT 0.00,
  launch_date DATE NOT NULL,
  launch_year INT NOT NULL,
  load_db DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CHECK (unit_price > 0), CHECK (rebate_pct >= 0)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS Fact_Rx_Sales (
  rx_id VARCHAR(20) NOT NULL PRIMARY KEY,
  rx_date DATE NOT NULL,
  hcp_sk INT NOT NULL,
  product_sk INT NOT NULL,
  trx_qty INT NOT NULL,
  nrx_qty INT NOT NULL,
  gross_sales_amt DECIMAL(12,2) NOT NULL,
  discount_amt DECIMAL(12,2) NOT NULL,
  net_sales_amt DECIMAL(12,2) NOT NULL,
  nrx_pct DECIMAL(5,2) NOT NULL,
  load_db DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_fact_hcp FOREIGN KEY (hcp_sk) REFERENCES Dim_HCP(hcp_sk),
  CONSTRAINT fk_fact_product FOREIGN KEY (product_sk) REFERENCES Dim_Product(product_sk),
  CHECK (trx_qty > 0), CHECK (nrx_qty > 0 AND nrx_qty <= trx_qty)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS control_table (
  table_id VARCHAR(50) NOT NULL PRIMARY KEY,
  max_created_date DATETIME NOT NULL,
  max_modified_date DATETIME NOT NULL,
  load_db DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;
