CREATE TABLE branch(branch_id integer PRIMARY KEY,branch text NOT NULL UNIQUE);
CREATE TABLE manager(manager_id integer PRIMARY KEY,manager text NOT NULL);
CREATE TABLE vehicle(vehicle_id integer PRIMARY KEY,vin char(17) UNIQUE NOT NULL,model text NOT NULL,used boolean NOT NULL);
CREATE TABLE deal(deal_id integer PRIMARY KEY,lead_id integer NOT NULL,
 branch_id integer NOT NULL REFERENCES branch,manager_id integer NOT NULL REFERENCES manager,
 vehicle_id integer UNIQUE NOT NULL REFERENCES vehicle,paid date,delivered date,
 price integer NOT NULL CHECK(price>0),discount integer NOT NULL CHECK(discount BETWEEN 0 AND price),
 CHECK(delivered IS NULL OR (paid IS NOT NULL AND paid<=delivered)));
INSERT INTO branch VALUES(1,'Центр'),(2,'Север'),(3,'Юг');
INSERT INTO manager SELECT i,'М'||i FROM generate_series(1,6)i;
INSERT INTO vehicle SELECT i,'TEST'||lpad(i::text,13,'0'),'Модель '||(1+i%7),i%4=0 FROM generate_series(0,598,2)i;
INSERT INTO deal SELECT i+1,i,1+i/8%3,1+i/8%6,i,
 CASE WHEN i%10<>0 THEN date '2026-09-02'+i%60 END,
 CASE WHEN i%10<>0 AND i%14<>0 THEN date '2026-09-04'+i%60 END,
 1500000+i*1000,i%9*5000 FROM generate_series(0,598,2)i;
CREATE VIEW api AS SELECT d.*,branch,manager,model,used FROM deal d JOIN branch USING(branch_id)
 JOIN manager USING(manager_id) JOIN vehicle USING(vehicle_id);
