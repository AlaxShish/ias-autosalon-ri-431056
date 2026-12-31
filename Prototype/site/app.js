'use strict';
const $=id=>document.getElementById(id);
const paths={
 overview:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
 deals:'M5 3h14v18H5z M9 8h6 M9 12h6 M9 16h4',
 queue:'M3 13v6h18v-6l-3-7H6z M3 12h18 M6 16h2 M16 16h2 M5 19v2 M19 19v2',
 team:'M3 21V7l9-4v18 M2 21h20 M12 9h8v12 M6 10h2 M6 14h2 M15 13h2 M15 17h2',
 log:'M2 12h5l3-8 4 16 3-8h5',
 date:'M3 5h18v16H3z M7 3v4 M17 3v4 M3 10h18',
 reload:'M20 11a8 8 0 1 0-2 7 M20 4v7h-7',
 download:'M4 15v5h16v-5 M12 3v12 M7 10l5 5 5-5',
 demo:'M5 3l15 9-15 9z', cash:'M7 21V3h6a5 5 0 0 1 0 10H4 M4 17h11',
 clock:'M12 3a9 9 0 1 0 .01 0 M12 7v5l4 2',
 user:'M12 3a4 4 0 1 0 .01 0 M4 21a8 7 0 0 1 16 0',
 stop:'M12 2v10 M6 5a9 9 0 1 0 12 0',ok:'M4 12l5 5L20 6',err:'M12 3a9 9 0 1 0 .01 0 M12 7v6 M12 16v.2'
};
const icon=k=>`<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[k]}"/></svg>`;
for(const [id,k] of [['reload','reload'],['export','download'],['demo','demo'],['stop','stop']])$(id).innerHTML=icon(k)+$(id).textContent;
const fmt=(n,d=0)=>n.toLocaleString('ru-RU',{minimumFractionDigits:d,maximumFractionDigits:d}), money=n=>fmt(n)+' ₽', sum=a=>a.reduce((s,r)=>s+r[5],0), ticket=a=>a.length?fmt(sum(a)/a.length,2)+' ₽':'—';
const oldPeriods=[['Сентябрь – ноябрь','09-01','11-30'],['Сентябрь','09-01','09-30'],['Октябрь','10-01','10-31'],['Ноябрь','11-01','11-30']];
const dates=d=>d?d.slice(8)+'.'+d.slice(5,7)+'.'+d.slice(0,4):'—',day=(d,n)=>new Date(Date.parse(d)+86400000*n).toISOString().slice(0,10);
paths.orders='M4 5h16v16H4z M8 3h8v4H8z M8 12h8 M8 16h6';
paths.stock='M3 21V8l9-5 9 5v13M7 21V11h10v10M7 15h10 M7 18h10';
const pages={overview:'Обзор продаж',stock:'В наличии',orders:'Заказы',deals:'Договоры',queue:'К выдаче',team:'Менеджеры',log:'Журнал загрузок'};
const colors=['#356ef0','#13b59c','#9164ef','#ed942c'];
let data,role='',page='overview',period=0,branch=0,manager=0,metric=0,search='',fileRows=[],busy=false,timer;
const $body=$('body');
async function api(path,method='GET',body){
 const r=await fetch('/api/'+path,{method,body:body?JSON.stringify(body):undefined,headers:{'Content-Type':'application/json','X-IAS':'local'}});
 if([401,403].includes(r.status)&&path!=='login')lockUI();
 if(!r.ok){const msg=await r.json().catch(()=>({}));throw Error(r.status===401?'Сервер вернул код 401':typeof msg.detail==='string'?msg.detail:'Проверьте поля и подключение к серверу.')}
 return r.json()
}
function toast(msg){$('toast').hidden=false;$('toast').textContent=msg;clearTimeout(timer);timer=setTimeout(()=>$('toast').hidden=true,4000)}
function reset(){period=manager=0;branch=role.startsWith('salon')?Number(role.at(-1)):0;search=''}
async function load(){
 if(busy)return;busy=true;
 try{
 data=await api('view/'+role);$('state').textContent='Стенд подключён';document.querySelector('.status i').style.background='#24c691'; render()
 }catch(err){console.error(err);$('state').textContent='Нет связи';document.querySelector('.status i').style.background='#f56770';$body.textContent='Не удалось получить данные. Запустите Site.cmd и нажмите «Обновить».';data=null;fileRows=[]}
 finally{busy=false}
}
function select(id,k,items,val,disabled=false){
 return `<label>${icon(k)}<select id="${id}" aria-label="${({period:'Период',branch:'Филиал',manager:'Менеджер'})[id]}" ${disabled?'disabled':''}>${items.map(([v,t])=>`<option value="${v}" ${+v===val?'selected':''}>${t}</option>`).join('')}</select></label>`
}
const cards=items=>'<div class="cards">'+items.map(([k,t,n,f],i)=>`<div class="box"><div class="cardhead">${t}<span class="icon" style="background:${colors[i]}15;color:${colors[i]}">${icon(k)}</span></div><div class="num">${n}</div><p>${f}</p></div>`).join('')+'</div>';
function table(h,rows){
 return rows.length?`<div class="scroll"><table><thead><tr>${h.map(s=>'<th>'+s+'</th>').join('')}</tr></thead><tbody>${rows.map(a=>'<tr>'+a.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`:'<div class="empty">Нет записей в выбранном срезе</div>'
}
function chart(sales,start,end){
 const mon=d=>day(d,-((new Date(d).getUTCDay()+6)%7)), weeks=[];
 for(let d=mon(start);d<=end;d=day(d,7)){
 let a=sales.filter(r=>mon(r[4])===d);weeks.push([d,metric?sum(a)/1e6:a.length])
 }
 const step=Math.max(1,Math.ceil(Math.max(...weeks.map(w=>w[1]))/4));
 return `<div class="box"><div class="row"><h2>Динамика по неделям</h2><div class="switch"><button data-m="0" class="${metric?'':'on'}">Выдачи</button><button data-m="1" class="${metric?'on':''}">млн ₽</button></div></div>
 <div class="chart">${[0,1,2,3,4].map(i=>`<div class="line" style="bottom:${i*25}%"><span>${i*step}</span></div>`).join('')}
 <div class="bars">${weeks.map(([d,n])=>`<div class="bar" title="${dates(d<start?start:d)} — ${dates(day(d,6)>end?end:day(d,6))} · ${metric?money(Math.round(n*1e6)):n+' шт.'}" style="width:${65/weeks.length}%;height:${25*n/step}%"><b>${fmt(n,metric?1:0)}</b><span>${dates(d<start?start:d).slice(0,5)}</span></div>`).join('')}</div></div></div>`
}
function ring(a,B){
 const parts=branch?[['М'+(branch),a.filter(r=>r[2]===branch).length],['М'+(branch+3),a.filter(r=>r[2]===branch+3).length]]:Object.entries(B).map(([id,t])=>[t,a.filter(r=>r[1]==id).length]);
 let prev=0;const grad=parts.map(([,n],i)=>{let from=prev;prev+=100*n/(a.length||1);return colors[i]+' '+from+'% '+prev+'%'}).join(',');
 return `<div class="box"><h2>Выдачи по ${branch?'менеджерам':'филиалам'}</h2><div class="ring" style="background:${a.length?'conic-gradient('+grad+')':'#e9edf6'}"><div><strong>${a.length}</strong><p>автомобилей</p></div></div>${parts.map(([t,n],i)=>`<div class="legend"><i class="dot" style="background:${colors[i]}"></i>${t}<b>${n}</b><span class="muted">${fmt(100*n/(a.length||1),1)} %</span></div>`).join('')}</div>`
}
function conversion(start,end){
 let a=data.leads.filter(([b,c,d])=>(!branch||branch===b)&&d>=start&&day(d,29)<=end);
 const groups=[...new Set(a.map(r=>r[1]))].map(c=>{let b=a.filter(r=>r[1]===c),n=b.filter(r=>r[3]).length;return [c,n,b.length,n*100/b.length]}).sort((a,b)=>b[3]-a[3]);
 return `<div class="box"><h2>Конверсия за 30 дней</h2><p>По месту обращения, без фильтра менеджера</p>${groups.map(([c,n,total,pc])=>`<div class="channel"><div class="row"><span>${c} <span class="muted">· ${n} из ${total}</span></span><b>${fmt(pc,1)} %</b></div><div class="track"><div style="width:${pc}%"></div></div></div>`).join('')||'<p>Нет завершённых окон наблюдения</p>'}</div>`
}
function render(){
 if(!data)return;
 const duty=role==='duty';$('newOrder').style.display=duty?'none':'flex';
 $('title').textContent=pages[page];
 $('avatar').textContent=duty?'ИТ':role==='director'?'ДС':['','Ц','С','Ю'][+role.at(-1)];
 $('nav').innerHTML=Object.entries(pages).filter(([k])=>duty===(k==='log')).map(([k,t])=>`<button class="${k===page?'active':''}" data-page="${k}">${icon(k)}${t}</button>`).join('');
 $('demo').style.display=role==='director'?'flex':'none';
 $('filters').innerHTML='';
 if(duty){
 const log=data.log,ok=log.filter(r=>r[3]==='ok').length;
 const head=['Номер','Завершение','Исполнитель','Статус','Причина','Время, мс'];
 fileRows=[head,...log];
 $body.innerHTML=cards([['log','Последний запуск',log[0][3]==='ok'?'Успешно':'Ошибка','№ '+log[0][0]],['clock','Возраст среза',fmt(data.age,1)+' мин','С последней загрузки'],['ok','Успешно',ok,'Из '+log.length+' запусков'],['err','Ошибки',log.length-ok,'Включая тестовые отказы']])+`<div class="box"><h2>История ETL</h2><p>До 50 последних запусков · Екатеринбург · автоматическое обновление каждые 10 секунд</p>${table(head,log.map(([i,d,u,s,e,t])=>[i,d,u,`<span class="pill ${s==='ok'?'':'bad'}">${s==='ok'?'Успешно':'Ошибка'}</span>`,e,t]))}</div>`;return
 }
 if(page==='stock'){stockPage();return}
 if(page==='orders'){orderList();return}
 const B=Object.fromEntries(data.branches);
 const managers=[...new Set(data.deals.filter(r=>!branch||branch===r[1]).map(r=>r[2]))].sort();
 const periods=[['Весь период','2026-09-01',data.today],...oldPeriods.map(([s,a,b])=>[s+' 2026','2026-'+a,'2026-'+b])];
 for(let d='2026-12-01';d<=data.today;){
   const next=day(d,32).slice(0,7)+'-01';
   periods.push([new Date(d).toLocaleDateString('ru-RU',{month:'long',year:'numeric',timeZone:'UTC'}),d,next>data.today?data.today:day(next,-1)]);d=next
 }
 const [,start,end]=periods[period];
 $('filters').innerHTML=select('period','date',periods.map(([s],i)=>[i,s]),period)+select('branch','team',role==='director'?[[0,'Все филиалы'],...data.branches]:data.branches,branch,role!=='director')+select('manager','user',[[0,'Все менеджеры'],...managers.map(n=>[n,'М'+n])],manager)+'<button id="clear">Сбросить</button>';
 const byId=new Map(data.orders.map(o=>[o.id,o]));
 const a=data.deals.filter(r=>(!byId.has(r[0])||byId.get(r[0]).created<=end)&&(!branch||r[1]===branch)&&(!manager||r[2]===manager));
 const sales=a.filter(r=>r[4]>=start&&r[4]<=end);
 const waiting=a.filter(r=>r[3]&&r[3]<=end&&(!r[4]||r[4]>end));
 const summary=cards([['queue','Выдано',sales.length,'Автомобилей за период'],['cash','Продажи',money(sum(sales)),'С учётом скидок'],['deals','Средний чек',ticket(sales),'На одну выдачу'],['clock','К выдаче',waiting.length,'Оплачено на '+dates(end)]]);
 const head=['Менеджер','Филиал','Выдачи','Продажи, ₽','Средний чек, ₽'];
 const rows=managers.filter(m=>!manager||m===manager).map(m=>{let s=sales.filter(r=>r[2]===m);return ['М'+m,B[data.deals.find(r=>r[2]===m)[1]],s.length,sum(s),s.length?fmt(sum(s)/s.length,2):'—']}).sort((a,b)=>b[3]-a[3]);
 const byManager=table(head,rows.map(([m,b,n,v,t])=>[m,b,n,fmt(v),t]));
 if(page==='overview'||page==='team'){
 fileRows=[head,...rows];
 const team=`<div class="box"><h2>Результаты менеджеров</h2>${byManager}</div>`;
 const byBranch=data.branches.filter(([n])=>!branch||branch===n).map(([n,b])=>{let s=sales.filter(r=>r[1]===n);return [b,s.length,sum(s),ticket(s)]}).sort((a,b)=>b[2]-a[2]).map(([b,n,v,t])=>[b,n,money(v),t]);
 const comparison=`<div class="box"><h2>Продажи по филиалам</h2>${table(['Филиал','Выдачи','Продажи','Средний чек'],byBranch)}</div>`;
 $body.innerHTML=summary+(page==='team'?team:`<div class="grid">${chart(sales,start,end)}${ring(sales,B)}</div><div class="grid">${comparison}${role==='director'?conversion(start,end):`<div class="box"><h2>Ожидают выдачи</h2>${table(['Договор','Оплата'],waiting.slice(0,4).map(r=>['№ '+r[0],dates(r[3])]))}<button data-page="queue">Открыть очередь</button></div>`}</div>${team}`);
 return
 }
 const q=page==='queue';
 $body.innerHTML=summary+`<div class="box"><div class="row"><h2 id="count"></h2><input id="search" type="search" placeholder="Договор, госномер, марка" aria-label="Номер договора, госномер или марка"></div><p>${q?'Оплаченные автомобили без выдачи на '+dates(end):'Все договоры на '+dates(end)+'. Продажи за период учитываются по дате выдачи.'}</p><div id="contracts"></div></div>`;
 $('search').value=search;
 function draw(){
 const vehicleByDeal=new Map(data.stock.map(c=>[c.deal_id,c]));
 const query=normalized(search);
 const list=(q?waiting:a).slice().reverse().filter(([id,b])=>{
  const c=vehicleByDeal.get(id);
  return [String(id),carName(c),plateText(c),B[b]].some(s=>normalized(s).includes(query))
 });
 $('count').textContent=(q?'В очереди · ':'Договоров · ')+list.length;
 const names=['Договор','Марка и модель','Номер авто','Салон','Менеджер','Оплата','Выдача','Сумма, ₽','Статус'];
 const out=list.map(([id,b,m,p,d,v])=>[id,carName(vehicleByDeal.get(id)),plateText(vehicleByDeal.get(id)),B[b],'М'+m,dates(p<=end?p:null),dates(d<=end?d:null),v,d&&d<=end?'Выдан':p&&p<=end?'К выдаче':'Нет оплаты']);
 fileRows=[names,...out];
 $('contracts').innerHTML=table(names,out.map(([id,auto,number,b,m,p,d,v,s]) =>[byId.has(id)?'<button class="link" data-order="'+id+'">№ '+id+'</button>':'№ '+id,esc(auto),plateTag(vehicleByDeal.get(id)),b,m,p,d,fmt(v),`<span class="pill ${s==='Выдан'?'':'warn'}">${s}</span>`]))
 }
 $('search').oninput=e=>{search=e.target.value;draw()};draw()
}
$('filters').onchange=e=>{let v=+e.target.value;if(e.target.id==='branch'){branch=v;manager=0}else if(e.target.id==='manager')manager=v;else period=v;render()};
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return;
 if(b.dataset.page&&!busy){
  page=b.dataset.page;search='';
  if(page==='stock')load();else render();
  window.scrollTo(0,0)
 }
 if(b.dataset.m!==undefined){metric=+b.dataset.m;render()}
 if(b.id==='clear'){reset();render()}
});
$('reload').onclick=load;
$('export').onclick=()=>{
 if(!fileRows.length)return;
 const csv=fileRows.map(a=>a.map(v=>'"'+String(v).replaceAll('"','""')+'"').join(';')).join('\r\n');
 const link=document.createElement('a');link.href=URL.createObjectURL(new Blob(['\ufeff'+csv],{type:'text/csv;charset=utf-8'}));link.download='IAS_'+role+'_'+page+'.csv';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);toast('Выгружено строк: '+(fileRows.length-1))
};
$('close').onclick=()=>$('modal').close();
$('demo').onclick=()=>{
 if(busy||!data)return;
 $('modalTitle').textContent='Демонстрация стенда';
 $('content').innerHTML=`<p>Договор № 1 · Центр · 1 500 000 ₽. Команды изменяют учебную базу Sales. Загрузчик читает CRM и Sales через API и обновляет витрину PostgreSQL.</p>${[['n','Оплата 2 сентября, выдача 3 сентября','Выдать авто'],['retry','Повторить загрузку из обоих API','Загрузить'],['error','Проверить откат при неверной ссылке','Вызвать сбой'],['u','Сохранить оплату, отменить выдачу','Снять выдачу'],['r','Убрать обе даты у договора № 1','Вернуть исходное']].map(([k,t,b])=>`<div class="item"><span>${t}</span><button data-act="${k}" class="${k==='n'?'primary':''}">${b}</button></div>`).join('')}<p id="result">После команды откроется сводка всей сети за полный период. Журнал доступен в режиме ИТ-дежурного.</p>`;
 $('modal').showModal()
};
$('content').onclick=async e=>{
 const k=e.target.dataset.act;if(!k||busy)return;
 busy=true;$('result').textContent='Чтение API и обновление витрины…';
 const controls=[...document.querySelectorAll('dialog button')];controls.forEach(b=>b.disabled=true);
 try{
 const r=await api('demo/'+k,'POST');reset();page='overview';data=await api('view/director');render();
 $('result').textContent=(r.rollback?'Пакет отклонён. Сохранена предыдущая сводка.':r.changed===0?'Повторная команда не изменила сделку.':'Витрина обновлена.')+' Выдано '+r.totals[0]+' на '+money(r.totals[1])+'.'
 }catch(err){$('result').textContent='Ошибка загрузки. Проверьте журнал и повторите загрузку.'}
 finally{busy=false;controls.forEach(b=>b.disabled=false)}
};
$('modal').oncancel=e=>{if(busy)e.preventDefault()};
$('stop').onclick=async()=>{
 if(busy||!confirm('Остановить сайт, Grafana и PostgreSQL? Данные сохранятся на диске.'))return;
 try{await api('stop','POST');busy=true;document.body.innerHTML='<section><h1>Стенд остановлен</h1><p>Чтобы начать новый сеанс, запустите Site.cmd.</p></section>'}catch{toast('Нет соединения со стендом')}
};

function lockUI(){
 document.body.classList.add('locked');
 $('modal').close();$('body').textContent='';$('nav').textContent='';$('filters').textContent='';
 $('content').textContent='';$('role').textContent='';$('grafana').removeAttribute('href');
 role='';data=null;fileRows=[];$('login').reset()
}
async function start(){
 const me=await api('me');
 role=me.role;page=role==='duty'?'log':'overview';reset();
 $('role').textContent={director:'Директор сети',duty:'ИТ-дежурный',salon_1:'Филиал «Центр»',salon_2:'Филиал «Север»',salon_3:'Филиал «Юг»'}[role];
 $('grafana').href=me.dashboard;
 $('stop').style.display=role==='director'?'flex':'none';
 await load();if(role)document.body.classList.remove('locked')
}
$('login').onsubmit=async e=>{
 e.preventDefault();const f=e.target;const submit=f.querySelector('button');submit.disabled=true;
 try{
 $('message').textContent='Проверяем учётную запись…';
 await api('login','POST',{user:f.elements.username.value.trim(),password:f.elements.password.value});
 f.reset();$('message').textContent='';await start()
 }catch(err){$('message').textContent=err.message.endsWith('401')?'Неверный логин или пароль.':'Не удалось войти. Проверьте подключение.';f.elements.password.value=''}
 finally{submit.disabled=false}
};
$('logout').onclick=async()=>{if(busy)return;try{await api('logout','POST');location.reload()}catch{toast('Не удалось выйти. Повторите попытку.')}};
setInterval(async()=>{
 if(!role||busy||document.hidden)return;
 try{const me=await api('me');if(me.role!==role){location.reload();return}if(role==='duty')load()}catch{lockUI()}
},10000);


// Операционный журнал. Ввод клиента экранируется до вывода в HTML.
const esc=v=>String(v??'').replace(/[&<>"']/g,k=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[k]));
const opts=a=>a.map(([v,t])=>`<option value="${esc(v)}">${esc(t)}</option>`).join('');
const statusOf=o=>o.cancelled?'Отменён':o.delivered?'Выдан':o.paid?'Оплачен':'Новый';
const buyer=o=>o.name||'Клиент № '+o.client;
const badge=o=>`<span class="pill ${o.cancelled?'bad':o.delivered?'':o.paid?'warn':'blue'}">${statusOf(o)}</span>`;
function orderList(){
 const vehicle=o=>data.stock.find(c=>c.vehicle_id===o.vehicle_id);
 const B=Object.fromEntries(data.branches);
 const rows=data.orders;
 const states=['Новый','Оплачен','Выдан','Отменён'];
 const cardsData=states.map((s,i)=>[['deals','clock','ok','err'][i],['Новые','Оплачены','Выданы','Отменены'][i],rows.filter(o=>statusOf(o)===s).length,['Ожидают оплаты','Ожидают выдачи','Продажи завершены','Сохранены в истории'][i]]);
 $body.innerHTML=cards(cardsData)+`<div class="box"><div class="row"><h2>Заказы с сайта</h2><div class="row"><select id="os" aria-label="Статус заказа">${opts(['Все статусы',...states].map(s=>[s,s]))}</select><input id="findOrder" type="search" placeholder="Номер, клиент, модель" aria-label="Поиск заказа"></div></div><p>Все даты · Для просмотра и изменения статуса откройте договор.</p><div id="orderRows"></div></div>`;
 function draw(){
  const q=normalized($('findOrder').value);
  const list=rows.filter(o=>(!$('os').selectedIndex||statusOf(o)===$('os').value)&&normalized([o.id,buyer(o),o.model,plateText(vehicle(o)),B[o.branch]].join(' ')).includes(q));
  const head=['Договор','Оформлен','Клиент','Автомобиль','Номер авто','Салон','Менеджер','Сумма, ₽','Статус'];
  fileRows=[head,...list.map(o=>[o.id,dates(o.created),buyer(o),o.model,plateText(vehicle(o)),B[o.branch],'М'+o.manager,o.price-o.discount,statusOf(o)])];
  $('orderRows').innerHTML=rows.length?table([...head,''],list.map(o=>[`<button class="link" data-order="${o.id}">№ ${o.id}</button>`,dates(o.created),esc(buyer(o)),esc(o.model),plateTag(vehicle(o)),B[o.branch],'М'+o.manager,fmt(o.price-o.discount),badge(o),`<button data-order="${o.id}">${o.published?'Открыть':'Обновить витрину'}</button>`])):`<div class="empty"><h2>Заказов пока нет</h2><p>Здесь появятся договоры, оформленные через сайт.<br>Исходные договоры доступны в разделе «Договоры».</p><button class="primary" data-create>Создать заказ</button></div>`;
 }
 $('os').onchange=draw;$('findOrder').oninput=draw;draw()
}
function orderDialog(title,html){
 $('modalTitle').textContent=title;$('content').innerHTML=html+'<p id="orderError" role="alert"></p>';
 if(!$('modal').open)$('modal').showModal()
}
const plateText=c=>c?c.plate.slice(0,6)+' '+c.plate.slice(6):'—';
const plateTag=c=>c?`<span class="plate"><strong>${esc(c.plate.slice(0,6))}</strong><span>${esc(c.plate.slice(6))}</span></span>`:'—';
const carName=c=>c?c.brand+' '+c.model:'—';
const stockState={available:'Свободен',reserved:'В резерве',paid:'К выдаче',delivered:'Выдан'};
const normalized=value=>value.toUpperCase().replace(/[\s-]/g,'').replace(/[ABEKMHOPCTYX]/g,c=>'АВЕКМНОРСТУХ'['ABEKMHOPCTYX'.indexOf(c)]);
function stockPage(){
 const cars=data.stock.filter(c=>c.status!=='delivered').sort((a,b)=>
  a.brand.localeCompare(b.brand)||a.model.localeCompare(b.model)||Number(a.used)-Number(b.used)||a.branch_id-b.branch_id||a.plate.localeCompare(b.plate));
 const B=Object.fromEntries(data.branches);
 const ready=cars.filter(c=>c.status==='available');
 const counts=(b)=>ready.filter(c=>!b||c.branch_id===b);
 const shops=role==='director'?[[0,'Вся сеть'],...data.branches]:data.branches;
 const brands=[...new Set(cars.map(c=>c.brand))].sort();
 const listOptions=(id,title,items)=>`<select id="${id}" aria-label="${title}">${opts(items)}</select>`;
 $body.innerHTML=`<div class="depots">${shops.map(([id,title])=>{
   const a=counts(id),used=a.filter(c=>c.used).length;
   return `<button class="depot" data-office="${id}" aria-pressed="${id===shops[0][0]}">
   <div class="row"><span>${icon('team')} ${title}</span><strong>${a.length}</strong></div>
   <div>Свободно · ${a.length-used} новых, ${used} с пробегом</div></button>`
 }).join('')}</div>
 <div class="box inventory">
 <div class="row"><h2>Автомобили в салонах</h2><button id="receive">＋ Принять авто</button></div>
 <div class="stockFilters">
 <input id="lookup" type="search" aria-label="Номер, марка или модель" placeholder="Номер, марка или модель">
 ${listOptions('stockBrand','Марка',[['','Все марки'],...brands.map(x=>[x,x])])}
 ${listOptions('stockUsed','Состояние',[['','Любое состояние'],['0','Новые'],['1','С пробегом']])}
 ${listOptions('stockStatus','Статус',[['available','Свободные'],['reserved','В резерве'],['paid','К выдаче'],['','Все в салоне']])}
 <button id="stockClear" class="link">Сбросить</button>
 </div>
 <div id="stockRows"></div>
 <div class="row stockFooter"><span class="muted" id="stockCount"></span><div class="row"><button id="prevCars">Назад</button><button id="nextCars">Далее</button></div></div></div>`;
 let shop=shops[0][0],offset=0;
 const columns=['Марка и модель','Номер авто','Салон','Состояние','Цена, ₽','Статус'];
 function draw(start=0){
  offset=Math.max(0,start);
  const q=normalized($('lookup').value);
  const a=cars.filter(c=>(!shop||c.branch_id===shop)&&(!$('stockBrand').value||$('stockBrand').value===c.brand)
   &&(!$('stockUsed').value||+$('stockUsed').value===Number(c.used))
   &&(!$('stockStatus').value||$('stockStatus').value===c.status)
   &&normalized([carName(c),c.plate,B[c.branch_id]].join(' ')).includes(q));
  fileRows=[columns,...a.map(c=>[carName(c),plateText(c),B[c.branch_id],c.used?'С пробегом':'Новый',c.price,stockState[c.status]])];
  const visible=a.slice(offset,offset+12);
  $('stockRows').innerHTML=table([...columns,''],visible.map(c=>[
   `<b>${esc(carName(c))}</b>`,plateTag(c),`<span class="shop"><i class="dot" style="background:${colors[c.branch_id-1]}"></i>${B[c.branch_id]}</span>`,
   c.used?'С пробегом':'Новый',fmt(c.price),`<span class="pill ${c.status==='paid'?'warn':c.status==='reserved'?'blue':''}">${stockState[c.status]}</span>`,
   c.status==='available'?`<button class="pickCar" data-car="${c.vehicle_id}">В заказ →</button>`:
    data.orders.some(o=>o.id===c.deal_id)?`<button class="link" data-order="${c.deal_id}">№ ${c.deal_id}</button>`:'№ '+c.deal_id
  ]));
  $('stockCount').textContent=a.length?`${offset+1}–${offset+visible.length} из ${a.length} · ${B[shop]||'Вся сеть'}`:'Машин по этим условиям нет';
  $('prevCars').disabled=!offset;$('nextCars').disabled=offset+visible.length>=a.length;
 }
 document.querySelectorAll('.depot').forEach(button=>button.onclick=()=>{
  shop=+button.dataset.office;document.querySelectorAll('.depot').forEach(x=>x.setAttribute('aria-pressed',String(x===button)));draw()
 });
 for(const k of ['stockBrand','stockUsed','stockStatus','lookup'])$(k).oninput=()=>draw();
 $('prevCars').onclick=()=>draw(offset-12);$('nextCars').onclick=()=>draw(offset+12);
 $('stockClear').onclick=stockPage;$('receive').onclick=()=>receiveCar(shop);draw()
}
async function receiveCar(shop){
 let catalog;
 try{({catalog}=await api('stock'))}catch{toast('Не удалось получить каталог');return}
 if(!data||!role)return;
 orderDialog('Приём автомобиля',`<form id="receipt"><p>Укажите салон, в котором находится автомобиль.</p>
 <div class="fields">
 <label>Салон<select id="location">${opts(data.branches)}</select></label>
 <label>Госномер<input id="plate" placeholder="А123ВС 196" maxlength="16" required></label>
 <label>Марка<select id="recvBrand">${opts(Object.keys(catalog).map(x=>[x,x]))}</select></label>
 <label>Модель<select id="recvModel"></select></label>
 <label>Состояние<select id="recvUsed"><option value="0">Новый</option><option value="1">С пробегом</option></select></label>
 <label>Цена, ₽<input type="number" id="recvPrice" min="1" max="1000000000" required></label></div>
 <button class="primary" type="submit">Добавить в наличие</button></form>`);
 if(shop)$('location').value=shop;
 const v=id=>$(id).value;
 $('recvModel').onchange=()=>{$('recvPrice').value=catalog[v('recvBrand')][v('recvModel')]};
 $('recvBrand').onchange=()=>{$('recvModel').innerHTML=opts(Object.keys(catalog[v('recvBrand')]).map(x=>[x,x]));$('recvModel').onchange()};
 $('recvBrand').onchange();
 $('receipt').onsubmit=async e=>{
  e.preventDefault();if(busy)return;busy=true;
  const submit=$('receipt').querySelector('button');submit.disabled=$('close').disabled=true;
  $('orderError').textContent='Сохранение…';
  try{
   const result=await api('stock','POST',{branch:+v('location'),plate:v('plate'),price:+v('recvPrice'),brand:v('recvBrand'),model:v('recvModel'),used:!!+v('recvUsed')});
   data=await api('view/'+role);$('modal').close();render();
   const c=data.stock.find(car=>car.vehicle_id===result.id);
   $('lookup').value=c.plate;$('lookup').oninput();
   toast(result.published?'Автомобиль добавлен в наличие':'Машина добавлена. Витрина ожидает обновления.')
  }catch(err){if($('orderError'))$('orderError').textContent=err.message}
  finally{busy=false;submit.disabled=$('close').disabled=false}
 }
}


async function createOrder(requested){
 if(busy||!data)return;
 const key=crypto.randomUUID();
 let info;
 try{info=await api('customers')}catch{toast('Не удалось получить справочники');return}
 if(!role||!data)return;
 const available=info.cars.filter(c=>c.status==='available');
 const selected=available.find(c=>c.vehicle_id===requested);
 if(requested!==undefined&&!selected){await load();toast('Эта машина уже занята. Выберите другую.');return}
 if(!available.length){toast('Свободных автомобилей нет. Примите машину в разделе «В наличии».');return}
 const shops=data.branches.filter(([n])=>available.some(c=>c.branch_id===n));
 const names=(list,key)=>opts([...new Set(list.map(c=>c[key]))].map(x=>[x,x]));
 orderDialog('Новый заказ',`<form id="orderForm">
 <h3>Клиент</h3><div class="fields">
 <label>Карточка клиента<select id="buyer">${opts([['','Зарегистрировать клиента'],...info.clients.map(([n,t])=>[n,'№ '+n+' · '+(t||'Клиент '+n)])])}</select></label>
 <label>Канал обращения<select id="channel"><option>Салон</option><option>Сайт</option><option>Приложение</option></select></label>
 <label>Имя и фамилия<input required minlength="2" maxlength="100" id="customerName" placeholder="Иван Петров"></label>
 <label>Телефон<input type="tel" required maxlength="20" id="phone" placeholder="+7 900 000-00-00"></label></div>
 <div class="row"><h3>Автомобиль в наличии</h3><span class="muted">${dates(data.today)}</span></div><div class="fields">
 <label>Салон<select id="office">${opts(shops)}</select></label>
 <label>Менеджер<select id="seller"></select></label>
 <label>Марка<select id="make" required></select></label>
 <label>Модель<select id="model" required></select></label>
 <label>Номер автомобиля<select id="vehicle" required></select></label>
 <label>Состояние<input readonly id="condition"></label>
 <label>Цена, ₽<input id="price" type="number" min="1" max="1000000000" required></label>
 <label>Скидка, ₽<input id="discount" type="number" min="0" value="0" required></label></div>
 <div class="row amount"><span>К оплате</span><strong id="total"></strong></div>
 <button type="submit" class="primary">Оформить договор</button></form>`);
 const field=id=>$(id).value;
 $('buyer').onchange=()=>{for(const id of ['phone','customerName']){const el=$(id);el.disabled=!!field('buyer');el.parentElement.hidden=el.disabled}};
 function total(){
  let diff=+field('price')-field('discount');$('total').textContent=diff>0?money(diff):'Проверьте цену и скидку';
  $('discount').max=+field('price')-1
 }
 $('price').oninput=$('discount').oninput=total;
 const local=()=>available.filter(c=>c.branch_id===+field('office'));
 const byBrand=()=>local().filter(c=>c.brand===field('make'));
 const currentCar=()=>available.find(c=>c.vehicle_id===+field('vehicle'));
 $('vehicle').onchange=()=>{const car=currentCar();$('condition').value=car.used?'С пробегом':'Новый';$('price').value=car.price;total()};
 $('model').onchange=()=>{
  const models=byBrand().filter(c=>c.model===field('model'));
  $('vehicle').innerHTML=opts(models.map(c=>[c.vehicle_id,plateText(c)+' · '+(c.used?'С пробегом':'Новый')]));
  $('vehicle').onchange()
 };
 $('make').onchange=()=>{$('model').innerHTML=names(byBrand(),'model');$('model').onchange()};
 $('office').onchange=()=>{
  const n=+field('office');$('seller').innerHTML=opts([n,n+3].map(x=>[x,'М'+x]));
  $('make').innerHTML=names(local(),'brand');$('make').onchange()
 };
 const office=Number(document.querySelector('.depot[aria-pressed=true]')?.dataset.office);
 if(selected)$('office').value=selected.branch_id;
 else if(page==='stock'&&office&&shops.some(([n])=>n===office))$('office').value=office;
 else if(branch&&page!=='orders'&&page!=='stock'&&shops.some(([n])=>n===branch))$('office').value=branch;
 $('office').onchange();
 if(selected){
  $('make').value=selected.brand;$('make').onchange();$('model').value=selected.model;$('model').onchange();
  $('vehicle').value=selected.vehicle_id;$('vehicle').onchange()
 }else if(manager&&![ 'orders','stock'].includes(page)&&local().some(c=>[c.branch_id,c.branch_id+3].includes(manager)))$('seller').value=manager;
 $('orderForm').onsubmit=e=>{
  e.preventDefault();
  const car=currentCar();
  mutate('orders',{key,client:field('buyer')===''?null:+field('buyer'),name:field('customerName'),phone:field('phone'),branch:car.branch_id,manager:+field('seller'),brand:car.brand,model:car.model,used:car.used,vehicle_id:car.vehicle_id,price:+field('price'),discount:+field('discount'),channel:field('channel')})
 }
}

function orderDetail(id){
 const o=data.orders.find(x=>x.id===id);if(!o)return;
 const facts=[['Номер автомобиля',plateText(data.stock.find(c=>c.vehicle_id===o.vehicle_id))],['Клиент',buyer(o)],['Телефон',o.phone||'Не указан'],['Канал',o.channel],['Филиал и менеджер',Object.fromEntries(data.branches)[o.branch]+' · М'+o.manager],['Цена',money(o.price)],['Скидка',money(o.discount)],['Оформлен',dates(o.created)],['Оплачен',dates(o.paid)],['Выдан',dates(o.delivered)]];
 if(o.cancelled)facts.push(['Отменён',dates(o.cancelled)]);
 const btn=(k,t,style='')=>`<button class="${style}" data-step="${k}" data-id="${id}">${t}</button>`;
 orderDialog('Договор № '+id,`<div id="detail"><div class="row"><h2>${esc(o.model)} · ${o.used?'С пробегом':'Новый'}</h2>${badge(o)}</div>
 ${facts.map(([t,v])=>`<div class="row fact"><span>${t}</span><b>${esc(v)}</b></div>`).join('')}
 <div class="row amount"><span>Сумма договора</span><strong>${money(o.price-o.discount)}</strong></div>
 <p>${!o.published?'Заказ сохранён. Публикация в Grafana ожидает повтора.':o.cancelled?'Заказ исключён из очереди и продаж.':o.delivered?'Автомобиль выдан. Сумма учтена в продажах.':o.paid?'Оплата подтверждена. Автомобиль в очереди на выдачу.':'Заказ создан. Подтвердите оплату после её получения.'}</p>
 <div class="printBlock"><p>Учебная форма · АвтоСеть</p><p>Представитель салона ____________________</p><p>Покупатель ____________________</p></div><div class="row steps"><button id="printOrder">Печать</button>${!o.published?btn('sync','Обновить витрину','primary'):o.delivered||o.cancelled?'':btn('cancel','Отменить заказ','danger')+btn(o.paid?'deliver':'pay',o.paid?'Выдать автомобиль':'Подтвердить оплату','primary')}</div></div>`)
}
async function mutate(path,body){
 if(busy)return;busy=true;
 const buttons=[...document.querySelectorAll('dialog button')];buttons.forEach(b=>b.disabled=true);
 $('orderError').textContent='Сохранение и обновление витрины…';
 try{
  const result=await api(path,'POST',body);
  data=await api('view/'+role);reset();page='orders';render();orderDetail(result.id)
 }catch(e){if($('orderError'))$('orderError').textContent=e.message+' Проверьте список заказов перед повтором.'}
 finally{busy=false;buttons.forEach(b=>b.disabled=false)}
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b||busy)return;
 if(b.id==='printOrder')window.print();
 if(b.dataset.car)createOrder(+b.dataset.car);
 if(b.hasAttribute('data-create'))createOrder();
 if(b.dataset.order)orderDetail(+b.dataset.order);
 const {step,id}=b.dataset;
 if(step){
 const text={pay:'Подтвердить полную оплату',deliver:'Подтвердить передачу автомобиля',cancel:'Отменить заказ (без автоматического возврата денег)'};
 if(step==='sync'||confirm(text[step]+' по договору № '+id+'?'))mutate('orders/'+id+'/'+step)
 }
});

start().catch(()=>lockUI());
