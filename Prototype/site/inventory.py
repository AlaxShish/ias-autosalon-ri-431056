"""Остатки салонов. Один автомобиль участвует не более чем в одном действующем договоре."""
import re
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
import test_kt5 as lab

CATALOG = {
    'LADA': {'Granta': 990000, 'Vesta': 1650000, 'Niva Travel': 1480000},
    'Haval': {'Jolion': 2350000, 'F7': 3150000},
    'Chery': {'Tiggo 4': 2250000, 'Tiggo 7 Pro Max': 2990000},
    'Toyota': {'Camry': 3850000, 'RAV4': 4100000},
    'Kia': {'Rio': 1550000, 'Sportage': 3200000},
}

class Receipt(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    branch:int=Field(ge=1,le=3)
    brand:str
    model:str
    plate:str=Field(max_length=20)
    used:bool
    price:int=Field(gt=0,le=1000000000,strict=True)

class Car(BaseModel):
    vehicle_id:int
    branch_id:int
    brand:str
    model:str
    plate:str
    used:bool
    price:int
    deal_id:int|None
    status:Literal['available','reserved','paid','delivered']

def plate_number(value):
    clean=re.sub(r'[\s-]','',value.upper()).translate(str.maketrans('ABEKMHOPCTYX','АВЕКМНОРСТУХ'))
    if not re.fullmatch(r'[АВЕКМНОРСТУХ][0-9]{3}[АВЕКМНОРСТУХ]{2}[0-9]{2,3}',clean) or clean[1:4]=='000' or not int(clean[6:]):
        raise HTTPException(422,'Укажите номер в формате А123ВС 196.')
    return clean

def add(db,branch,brand,model,used,price,plate):
    n=db.execute("SELECT nextval('stock_vehicle_id')").fetchone()[0]
    db.execute('INSERT INTO vehicle(vehicle_id,vin,model,used) VALUES (%s,%s,%s,%s)',
               (n,f'STK{n:014d}',brand+' '+model,used))
    db.execute('INSERT INTO inventory VALUES (%s,%s,%s,%s,%s,%s)',(n,branch,brand,model,price,plate))
    return n

def receive(connect,user_branch,car):
    if user_branch and user_branch!=car.branch:raise HTTPException(403)
    if car.model not in CATALOG.get(car.brand,{}):raise HTTPException(422,'Выберите марку и модель из каталога.')
    plate=plate_number(car.plate)
    try:
        with connect('sales') as db,db.transaction():
            return add(db,car.branch,car.brand,car.model,car.used,car.price,plate)
    except lab.s.pg.errors.UniqueViolation:
        raise HTTPException(409,'Этот номер уже зарегистрирован в сети.')

def migrate(connect):
    with connect('sales') as db,db.transaction():
        fresh=db.execute("SELECT to_regclass('public.inventory') IS NULL").fetchone()[0]
        if fresh:
            db.execute("""
            CREATE TABLE inventory(
                vehicle_id int PRIMARY KEY REFERENCES vehicle,branch_id int NOT NULL REFERENCES branch,
                brand text NOT NULL,model text NOT NULL,price int NOT NULL CHECK(price>0),
                plate text NOT NULL UNIQUE, UNIQUE(vehicle_id,branch_id));
            CREATE SEQUENCE stock_vehicle_id START 10000;
            """)
            models=[(brand,m,p) for brand,items in CATALOG.items() for m,p in items.items()]
            # Исторические «Модель N» остаются без изменений в исходных данных.
            old=db.execute("""SELECT vehicle_id,branch_id,model,price FROM vehicle JOIN deal
                              USING(vehicle_id) ORDER BY vehicle_id""").fetchall()
            for i,(vid,b,title,price) in enumerate(old):
                brand,m,_=next((x for x in models if x[0]+' '+x[1]==title),models[i%len(models)])
                plate=f'Х{i%999+1:03d}А{("АВЕКМНОРСТУХ")[i//999]}196'
                db.execute('INSERT INTO inventory VALUES (%s,%s,%s,%s,%s,%s)',(vid,b,brand,m,price,plate))
            db.execute("SELECT setval('stock_vehicle_id',greatest(10000,coalesce(max(vehicle_id),0)+1),false) FROM vehicle")
            for b,letter in enumerate('АВС',1):
                for i,(brand,m,p) in enumerate(models,1):
                    for used in (False,True):
                        add(db,b,brand,m,used,p*4//5 if used else p,
                            f'{letter}{2*i-1+int(used):03d}АС196')
            db.execute("""
            ALTER TABLE deal ADD COLUMN released boolean NOT NULL DEFAULT false;
            UPDATE deal SET released=true FROM web_order w WHERE w.deal_id=deal.deal_id AND w.cancelled IS NOT NULL;
            ALTER TABLE deal ADD FOREIGN KEY (vehicle_id,branch_id) REFERENCES inventory(vehicle_id,branch_id);
            CREATE UNIQUE INDEX active_vehicle ON deal(vehicle_id) WHERE NOT released;
            ALTER TABLE deal DROP CONSTRAINT deal_vehicle_id_key;
            CREATE FUNCTION release_car() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                UPDATE deal SET released=(NEW.cancelled IS NOT NULL) WHERE deal_id=NEW.deal_id;
                RETURN NEW;
            END $$;
            CREATE TRIGGER order_cancel AFTER UPDATE OF cancelled ON web_order
                FOR EACH ROW EXECUTE FUNCTION release_car();
            """)
        db.execute("""
        CREATE OR REPLACE VIEW stock_api AS
        SELECT i.vehicle_id,i.branch_id,i.brand,i.model,i.plate,v.used,i.price,d.deal_id,
               CASE WHEN d.delivered IS NOT NULL THEN 'delivered'
                    WHEN d.paid IS NOT NULL THEN 'paid'
                    WHEN d.deal_id IS NOT NULL THEN 'reserved' ELSE 'available' END AS status
        FROM inventory i JOIN vehicle v USING(vehicle_id)
        LEFT JOIN deal d ON d.vehicle_id=i.vehicle_id AND NOT d.released;
        GRANT SELECT ON stock_api TO sales_reader;
        """)
    with connect('mart') as db:
        db.execute("""
        ALTER TABLE fact_order ADD COLUMN IF NOT EXISTS vehicle_id int;
        CREATE TABLE IF NOT EXISTS stock(
            vehicle_id int PRIMARY KEY,branch_id int NOT NULL,brand text NOT NULL,model text NOT NULL,
            plate text NOT NULL UNIQUE,used boolean NOT NULL,price int NOT NULL,deal_id int,status text NOT NULL);
        ALTER TABLE stock ENABLE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS stock_reader ON stock;
        CREATE POLICY stock_reader ON stock FOR SELECT TO director,salon_1,salon_2,salon_3
            USING(current_user='director' OR current_user::text='salon_'||branch_id::text);
        DROP POLICY IF EXISTS stock_loader ON stock;
        CREATE POLICY stock_loader ON stock FOR INSERT TO loader WITH CHECK(true);
        GRANT SELECT ON stock TO director,salon_1,salon_2,salon_3;
        GRANT INSERT, TRUNCATE ON stock TO loader;
        """)

def choose(db,order):
    row=db.execute("""SELECT i.brand,i.model,v.used FROM inventory i JOIN vehicle v USING(vehicle_id)
                      WHERE vehicle_id=%s AND branch_id=%s FOR UPDATE OF i""",(order.vehicle_id,order.branch)).fetchone()
    if not row:raise HTTPException(404,'Автомобиль недоступен в этом салоне.')
    if row!=(order.brand,order.model,order.used):raise HTTPException(422,'Выбранная машина не совпадает с заявкой.')
    if db.execute('SELECT 1 FROM deal WHERE vehicle_id=%s AND NOT released',(order.vehicle_id,)).fetchone():
        raise HTTPException(409,'Автомобиль уже занят. Обновите список и выберите другую машину.')

def listing(connect,b):
    with connect('sales') as db,db.cursor(row_factory=lab.s.dict_row) as cur:
        return cur.execute('SELECT * FROM stock_api WHERE (%s=0 OR branch_id=%s) ORDER BY branch_id,brand,model,plate',(b,b)).fetchall()

def pending(connect):
    sql='SELECT vehicle_id,deal_id,status FROM {} ORDER BY vehicle_id'
    with connect('sales') as db:
        live=db.execute(sql.format('stock_api')).fetchall()
    with connect('mart') as db:
        return live!=db.execute(sql.format('stock')).fetchall()

def save(cur,cars):
    cur.execute('TRUNCATE stock')
    cur.executemany("""INSERT INTO stock VALUES
        (%(vehicle_id)s,%(branch_id)s,%(brand)s,%(model)s,%(plate)s,%(used)s,%(price)s,%(deal_id)s,%(status)s)""",cars)
