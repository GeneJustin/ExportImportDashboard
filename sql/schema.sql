-- Skema PostgreSQL (dibuat otomatis oleh src/db.py)

CREATE TABLE acquisition_log (
	id SERIAL NOT NULL, 
	run_id VARCHAR(40), 
	source VARCHAR(60), 
	partner VARCHAR(60), 
	year INTEGER, 
	trade_flow VARCHAR(6), 
	hs_codes VARCHAR(2000), 
	status VARCHAR(10), 
	rows_saved INTEGER, 
	attempts INTEGER, 
	message VARCHAR(2000), 
	logged_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id)
);

CREATE TABLE market_data (
	partner VARCHAR(60) NOT NULL, 
	hs_code VARCHAR(6) NOT NULL, 
	year INTEGER NOT NULL, 
	trade_flow VARCHAR(6) NOT NULL, 
	partner_world_value FLOAT, 
	indonesia_world_value FLOAT, 
	PRIMARY KEY (partner, hs_code, year, trade_flow)
);

CREATE TABLE trade_data (
	reporter VARCHAR(60) NOT NULL, 
	partner VARCHAR(60) NOT NULL, 
	hs_code VARCHAR(6) NOT NULL, 
	year INTEGER NOT NULL, 
	trade_flow VARCHAR(6) NOT NULL, 
	source VARCHAR(60) NOT NULL, 
	produk VARCHAR(500), 
	trade_value FLOAT, 
	retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (reporter, partner, hs_code, year, trade_flow, source)
);
