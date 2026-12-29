PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS dim_lead(lead_id INTEGER PRIMARY KEY, opened DATE,channel TEXT);
CREATE TABLE IF NOT EXISTS fact_sale(deal_id INTEGER PRIMARY KEY,lead_id INTEGER REFERENCES dim_lead, branch TEXT,manager TEXT, delivered DATE,net INTEGER CHECK(net>=0));
