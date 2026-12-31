"""Операционные заказы. В Grafana передаются только обезличенные данные."""
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID
from fastapi import HTTPException, Depends
from pydantic import BaseModel, Field, ConfigDict
import logging
import test_kt5 as lab

import inventory
from inventory import CATALOG

def today():
    return datetime.now(timezone(timedelta(hours=5))).date()

class Contract(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    key: UUID
    client: int|None=Field(default=None,ge=0,le=2147483647)
    name: str=Field(default='',max_length=100)
    phone: str=Field(default='',max_length=20)
    branch: int=Field(ge=1,le=3)
    manager: int=Field(ge=1,le=6)
    channel: Literal['Сайт','Салон','Приложение']
    vehicle_id: int=Field(ge=0,le=2147483647,strict=True)
    brand: str
    model: str
    used: bool
    price: int=Field(gt=0,le=1000000000,strict=True)
    discount: int=Field(ge=0,strict=True)

def migrate(connect):
    with connect('crm') as db:
        db.execute("""ALTER TABLE client ADD COLUMN IF NOT EXISTS full_name text,
            ADD COLUMN IF NOT EXISTS phone text""")
    with connect('sales') as db:
        db.execute("""
        CREATE SEQUENCE IF NOT EXISTS web_id START 1000;
        CREATE TABLE IF NOT EXISTS web_order(
           deal_id int PRIMARY KEY REFERENCES deal, request_id uuid UNIQUE NOT NULL,
           client_id int NOT NULL, full_name text, phone text, channel text NOT NULL,
           created date NOT NULL, cancelled date, author text NOT NULL, synced boolean DEFAULT false);
        CREATE TABLE IF NOT EXISTS order_event(
           id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
           deal_id int REFERENCES web_order, actor text NOT NULL, action text NOT NULL,
           at timestamptz NOT NULL DEFAULT clock_timestamp());
        CREATE OR REPLACE VIEW api AS
           SELECT d.deal_id,d.lead_id,d.branch_id,d.manager_id,d.vehicle_id,d.paid,d.delivered,
                  d.price,d.discount,branch,manager,model,used,w.created,w.cancelled
           FROM deal d JOIN branch USING(branch_id) JOIN manager USING(manager_id)
           JOIN vehicle USING(vehicle_id) LEFT JOIN web_order w USING(deal_id);
        """)
    with connect('mart') as db:
        db.execute("""
        CREATE TABLE IF NOT EXISTS fact_order(
          deal_id int PRIMARY KEY, branch_id int NOT NULL, manager_id int NOT NULL,
          model text NOT NULL, created date NOT NULL, paid date, delivered date,
          cancelled date, net int NOT NULL);
        ALTER TABLE fact_order ENABLE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS order_reader ON fact_order;
        CREATE POLICY order_reader ON fact_order FOR SELECT TO director,salon_1,salon_2,salon_3
            USING(current_user='director' OR current_user::text='salon_'||branch_id::text);
        DROP POLICY IF EXISTS order_loader ON fact_order;
        CREATE POLICY order_loader ON fact_order FOR INSERT TO loader WITH CHECK(true);
        GRANT SELECT ON fact_order TO director,salon_1,salon_2,salon_3;
        GRANT INSERT, TRUNCATE ON fact_order TO loader;
        """)

    inventory.migrate(connect)

def sync_crm(connect):
    # Запись в Sales и задание на отправку в CRM фиксируются одной транзакцией.
    with connect('sales') as sales:
        pending=sales.execute("""SELECT w.deal_id,client_id,full_name,phone,created,channel,branch_id
            FROM web_order w JOIN deal USING(deal_id) WHERE NOT synced ORDER BY deal_id""").fetchall()
        if not pending:return
        with connect('crm') as crm,crm.transaction():
            for n,c,name,tel,opened,channel,b in pending:
                crm.execute('INSERT INTO client(client_id,full_name,phone) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING',(c,name,tel))
                crm.execute('INSERT INTO lead VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',(n,c,opened,channel,b))
        sales.execute('UPDATE web_order SET synced=true WHERE deal_id=ANY(%s)',([x[0] for x in pending],))

def save_orders(cur,deals,cars):
    inventory.save(cur,cars)
    cur.execute('TRUNCATE fact_order')
    for d in deals:
        if d.get('created'):
            cur.execute("""INSERT INTO fact_order VALUES (%(deal_id)s,%(branch_id)s,%(manager_id)s,
              %(model)s,%(created)s,%(paid)s,%(delivered)s,%(cancelled)s,%(price)s-%(discount)s,%(vehicle_id)s)""",d)

def scope(user):
    if user=='director':return 0
    if user=='duty':raise HTTPException(403)
    return int(user[-1])

def listing(connect,user):
    b=scope(user)
    with connect('sales') as db:
        with db.cursor(row_factory=lab.s.dict_row) as cur:
            return cur.execute("""SELECT deal_id AS id, branch_id AS branch, manager_id AS manager,vehicle_id,
              model,used,created,paid,delivered,cancelled,price,discount,client_id AS client,
              full_name AS name,phone,channel,synced FROM web_order JOIN deal USING(deal_id)
              JOIN vehicle USING(vehicle_id) WHERE (%s=0 OR branch_id=%s) ORDER BY deal_id DESC""",(b,b)).fetchall()

def register(app,connect,publish,lock,current):
    def notify(n):
        try:
            publish()
            return dict(id=n,published=True)
        except Exception:
            logging.exception('Ошибка публикации заказа %s',n)
            return dict(id=n,published=False)

    @app.get('/api/stock')
    def stock(user=Depends(current)):
        with lock:
            return dict(cars=inventory.listing(connect,scope(user)),catalog=CATALOG)

    @app.post('/api/stock')
    def receive(car:inventory.Receipt,user=Depends(current)):
        with lock:
            return notify(inventory.receive(connect,scope(user),car))

    @app.get('/api/customers')
    def customers(user=Depends(current)):
        b=scope(user)
        with lock,connect('crm') as db:
            clients=db.execute("""SELECT client_id,full_name FROM client c WHERE %s=0 OR
                EXISTS(SELECT FROM lead WHERE client_id=c.client_id AND origin_id=%s)
                ORDER BY client_id DESC""",(b,b)).fetchall()
            return dict(clients=clients,catalog=CATALOG,cars=inventory.listing(connect,b))

    @app.post('/api/orders')
    def create(order:Contract,user=Depends(current)):
        b=scope(user)
        if b and b!=order.branch:raise HTTPException(403)
        if order.manager not in (order.branch,order.branch+3) or order.model not in CATALOG.get(order.brand,{}):
            raise HTTPException(422,'Проверьте филиал, менеджера и модель.')
        if order.discount>=order.price:raise HTTPException(422,'Скидка должна быть меньше цены.')
        if order.client is None:
            import re
            if len(order.name)<2 or not order.name[0].isalpha() or not re.fullmatch(r'[+0-9 ()-]{7,20}',order.phone) or not 7<=len(re.sub(r'\D','',order.phone))<=15:
                raise HTTPException(422,'Укажите имя и телефон от 7 до 15 цифр.')
        with lock:
            with connect('sales') as db,db.transaction():
                old=db.execute('SELECT deal_id,author FROM web_order WHERE request_id=%s',(order.key,)).fetchone()
                if old:
                    if old[1]!=user:raise HTTPException(409)
                    n=old[0]
                else:
                    inventory.choose(db,order)
                    n=db.execute("SELECT nextval('web_id')").fetchone()[0]
                    cid=order.client
                    name,tel=order.name,order.phone
                    if cid is None:cid=n
                    else:
                        with connect('crm') as crm:
                            client=crm.execute("""SELECT full_name,phone FROM client c WHERE client_id=%s AND
                                (%s=0 OR EXISTS(SELECT FROM lead WHERE client_id=c.client_id AND origin_id=%s))""",(cid,b,b)).fetchone()
                            if not client:raise HTTPException(404,'Клиент недоступен.')
                            name,tel=client
                    db.execute('''INSERT INTO deal(deal_id,lead_id,branch_id,manager_id,vehicle_id,price,discount)
                                  VALUES (%s,%s,%s,%s,%s,%s,%s)''',
                               (n,n,order.branch,order.manager,order.vehicle_id,order.price,order.discount))
                    db.execute("""INSERT INTO web_order(deal_id,request_id,client_id,full_name,phone,channel,created,author)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",(n,order.key,cid,name,tel,order.channel,today(),user))
                    db.execute("INSERT INTO order_event(deal_id,actor,action) VALUES (%s,%s,'create')",(n,user))
            return notify(n)

    @app.post('/api/orders/{n}/{action}')
    def transition(n:int,action:Literal['pay','deliver','cancel','sync'],user=Depends(current)):
        b=scope(user)
        with lock:
            with connect('sales') as db,db.transaction():
                row=db.execute("""SELECT paid,delivered,cancelled FROM web_order JOIN deal USING(deal_id)
                    WHERE deal_id=%s AND (%s=0 OR branch_id=%s) FOR UPDATE""",(n,b,b)).fetchone()
                if not row:raise HTTPException(404,'Заказ не найден.')
                paid,delivered,cancelled=row
                if action!='sync':
                    if delivered or cancelled or (action=='deliver' and not paid) or (action=='pay' and paid):
                        raise HTTPException(409,'Статус изменился. Обновите список заказов.')
                    sql={'pay':'UPDATE deal SET paid=%s WHERE deal_id=%s',
                         'deliver':'UPDATE deal SET delivered=%s WHERE deal_id=%s',
                         'cancel':'UPDATE web_order SET cancelled=%s WHERE deal_id=%s'}
                    db.execute(sql[action],(today(),n))
                    db.execute('INSERT INTO order_event(deal_id,actor,action) VALUES (%s,%s,%s)',(n,user,action))
            return notify(n)

class WebDeal(lab.s.Deal):
    created: lab.s.date|None
    cancelled: lab.s.date|None

def pending(connect):
    if inventory.pending(connect):return True
    with connect('sales') as db:
        source=db.execute('SELECT deal_id,paid,delivered,cancelled FROM web_order JOIN deal USING(deal_id) ORDER BY deal_id').fetchall()
    with connect('mart') as db:
        return source!=db.execute('SELECT deal_id,paid,delivered,cancelled FROM fact_order ORDER BY deal_id').fetchall()
