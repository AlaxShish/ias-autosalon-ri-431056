CREATE TABLE dim_day(day date PRIMARY KEY,month_start date NOT NULL);
CREATE TABLE dim_branch(branch_id integer PRIMARY KEY,branch text NOT NULL);
CREATE TABLE dim_manager(manager_id integer PRIMARY KEY,manager text NOT NULL);
CREATE TABLE dim_vehicle(vehicle_id integer PRIMARY KEY,model text NOT NULL,used boolean NOT NULL);
CREATE TABLE fact_lead(lead_id integer PRIMARY KEY,opened date NOT NULL REFERENCES dim_day,
 channel text NOT NULL,origin_id integer NOT NULL REFERENCES dim_branch);
CREATE TABLE fact_deal(deal_id integer PRIMARY KEY,lead_id integer NOT NULL REFERENCES fact_lead,
 branch_id integer NOT NULL REFERENCES dim_branch,manager_id integer NOT NULL REFERENCES dim_manager,
 vehicle_id integer NOT NULL UNIQUE REFERENCES dim_vehicle,
 paid date REFERENCES dim_day,delivered date REFERENCES dim_day,net integer NOT NULL CHECK(net>=0),
 CHECK(delivered IS NULL OR (paid IS NOT NULL AND paid<=delivered)));
CREATE TABLE etl_log(run_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,snapshot_at timestamptz NOT NULL,
 finished_at timestamptz DEFAULT clock_timestamp(),status text NOT NULL,detail text);
CREATE VIEW fact_sale AS SELECT * FROM fact_deal WHERE delivered IS NOT NULL;
CREATE VIEW sales_summary AS SELECT branch,count(*) AS units,sum(net) AS revenue,round(avg(net),2) AS ticket
 FROM fact_sale JOIN dim_branch USING(branch_id) GROUP BY branch;
