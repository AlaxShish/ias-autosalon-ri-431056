CREATE TABLE client(client_id integer PRIMARY KEY);
CREATE TABLE lead(lead_id integer PRIMARY KEY,client_id integer NOT NULL REFERENCES client,
 opened date NOT NULL,channel text NOT NULL,origin_id integer NOT NULL);
INSERT INTO client SELECT generate_series(0,399);
INSERT INTO lead SELECT i,i%400,date '2026-09-01'+i%60,
 (ARRAY['Сайт','Салон','Приложение'])[1+i/7%3],1+i%3 FROM generate_series(0,599) i;
CREATE VIEW api AS SELECT lead_id,opened,channel,origin_id FROM lead;
