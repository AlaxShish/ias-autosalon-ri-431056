-- Only for the disposable mart created by test_kt5.py.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
ALTER VIEW fact_sale SET (security_invoker = true);
ALTER VIEW sales_summary SET (security_invoker = true);
ALTER TABLE fact_deal ENABLE ROW LEVEL SECURITY;
ALTER TABLE fact_lead ENABLE ROW LEVEL SECURITY;
ALTER TABLE dim_branch ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_sales ON fact_deal FOR SELECT TO salon_1,salon_2,salon_3
 USING (current_user::text='salon_' || branch_id::text);
CREATE POLICY own_leads ON fact_lead FOR SELECT TO salon_1,salon_2,salon_3
 USING (current_user::text='salon_' || origin_id::text);
CREATE POLICY own_directory ON dim_branch FOR SELECT TO salon_1,salon_2,salon_3
 USING (current_user::text='salon_' || branch_id::text);
CREATE POLICY read_network_sales ON fact_deal FOR SELECT TO director USING(true);
CREATE POLICY read_network_leads ON fact_lead FOR SELECT TO director USING(true);
CREATE POLICY read_network_directory ON dim_branch FOR SELECT TO director USING(true);
CREATE POLICY load_sales ON fact_deal FOR INSERT TO loader WITH CHECK(true);
CREATE POLICY load_leads ON fact_lead FOR INSERT TO loader WITH CHECK(true);
CREATE POLICY load_directory ON dim_branch FOR INSERT TO loader WITH CHECK(true);
GRANT SELECT ON fact_deal,fact_lead,dim_branch,fact_sale,sales_summary TO salon_1,salon_2,salon_3,director;
GRANT INSERT, TRUNCATE ON fact_deal,fact_lead,dim_branch,dim_day,dim_manager,dim_vehicle TO loader;
ALTER TABLE etl_log ADD COLUMN actor name NOT NULL DEFAULT current_user;
GRANT INSERT(snapshot_at,status,detail) ON etl_log TO loader;
GRANT SELECT ON etl_log TO duty;
