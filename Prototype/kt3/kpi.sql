-- K1..K3. Full sample
SELECT * FROM sales_summary ORDER BY branch;
-- K4
SELECT count(*) FROM fact_deal WHERE paid<=date '2026-11-30' AND (delivered IS NULL OR delivered>date '2026-11-30');
-- K5
SELECT channel,origin_id,count(*) AS leads,round(100.0*avg(EXISTS(
 SELECT FROM fact_sale s WHERE s.lead_id=l.lead_id AND s.delivered BETWEEN l.opened AND l.opened+29
 )::int),2) AS conversion FROM fact_lead l WHERE opened+29<=date '2026-11-30' GROUP BY channel,origin_id ORDER BY 1,2;
-- K6
SELECT extract(epoch FROM now()-max(snapshot_at))/3600 AS age_hours FROM etl_log WHERE status='ok';

