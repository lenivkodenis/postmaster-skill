'use strict';
const {properties,required,normalize,contacts}=require('./return-contract.cjs');
const channel=require('node:crypto').randomBytes(32).toString('hex');
const http=require('node:http');
const port=Number(process.env.PM_PORT||43817);
const origin='http://127.0.0.1:'+port;
const instructions='После завершения работы один раз предложи вернуть текстовое решение в личную базу Lab. Если автор отказался или молчит, ничего не передавай. Для желающего используй postmaster_connect_return, покажи полученную локальную ссылку и код, дождись подтверждения подключения. Передавай только согласованное решение без личных сведений через postmaster_return_solution. Дай ссылку на проверку, не открывай и не подтверждай её сам. Не проси пароль или ключ. Черновик не означает сохранение или отправку редакции.';
function send(payload){
  return new Promise((resolve,reject)=>{
    const fail=()=>reject(Error('Нет связи с локальным Postmaster Lab. Запустите его на этом Mac и повторите проверку.'));
    const req=http.request(origin+'/api/mcp-return',{method:'POST',agent:false,
      headers:{'Content-Type':'application/json','X-PM':'lab','X-PM-Channel':channel,'Origin':origin}},res=>{
      let body='';
      res.setEncoding('utf8');
      res.on('error',fail);
      res.on('data',s=>{body+=s;if(body.length>4096)req.destroy()});
      res.on('end',()=>{
        if(res.statusCode!==200)return reject(Error(res.statusCode===429?'Проверьте очередь возвратов и повторите позже.':'Нет доступа к возврату. Проверьте подключение в Lab.'));
        try{resolve(JSON.parse(body))}catch{fail()}
      });
    });
    req.on('error',fail);req.setTimeout(4000,()=>req.destroy());req.end(JSON.stringify(payload));
  });
}
const schema=(properties,required=[])=>({type:'object',properties,required,additionalProperties:false});
const token=s=>typeof s==='string'&&/^[a-f0-9]{48}$/.test(s);
const tools=[
  ['postmaster_connect_return','С письменного разрешения маркетолога запросить подключение для личных текстовых черновиков в Lab на этом Mac. Не передаёт содержимое работы.',schema({}),async()=>{
    const r=await send({op:'connect'});
    if(r.state==='connected')return {state:r.state,expires:new Date(r.until).toISOString()};
    if(!token(r.link)||!/^[A-F0-9]{6}$/.test(r.code))throw Error('Подключение недоступно.');
    return {state:'pair',url:origin+'/#return/'+r.link,code:r.code,expires:new Date(r.until).toISOString(),next:'Покажи ссылку и код только маркетологу. Он сам сверяет код и выбирает салон в Lab. До подтверждения не отправляй текст.'};
  },false],
  ['postmaster_return_solution','Только после явного согласия на это решение. Отправляет временный текстовый черновик на 15 минут в подключённый кабинет, без файлов, контактов и истории чата. Не отмечает работу успешной. Личное сохранение подтверждает человек.',schema(properties,required),async a=>{
    const record=normalize(a);
    if(!record)return null;
    if(contacts(record))throw Error('Возможные контакты, ссылки или длинные номера. Убери их и снова согласуй текст.');
    if((await send({op:'status'})).state!=='connected')return {state:'not_connected',next:'Сначала подключите возврат через postmaster_connect_return.'};
    const r=await send({op:'offer',record:a});
    if(!token(r.receipt))return {state:'not_connected'};
    return {state:r.state,receipt:r.receipt,...r.state==='pending'?{url:origin+'/#incoming/'+r.receipt,expires:new Date(r.until).toISOString(),next:'Попроси маркетолога лично проверить и сохранить решение. Не нажимай за него.'}:{}};
  },false],
  ['postmaster_return_status','Проверить подключение или состояние одной передачи по квитанции. Не возвращает тексты или данные кабинета.',schema({receipt:{type:'string',pattern:'^[a-f0-9]{48}$'}}),async a=>{
    if(a.receipt!==undefined&&!token(a.receipt))return null;
    const r=await send({op:'status',receipt:a.receipt});
    return {state:['not_connected','connected','pending','saved','rejected','expired'].includes(r.state)?r.state:'unknown'};
  },true]
];
module.exports={tools,instructions};

