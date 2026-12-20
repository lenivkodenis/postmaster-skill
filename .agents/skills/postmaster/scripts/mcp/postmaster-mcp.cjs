// The guide is local. Opt-in text returns go only to the loopback Lab server.
'use strict';
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const load=file=>readFileSync(join(__dirname,'studio-web',file),'utf8');
const pack=JSON.parse(load('process.json'));
const library=JSON.parse(load('library.json')).ideas;
function getScout(){
 const file=join(require('node:os').homedir(),'Library/Application Support/PostmasterLab/Scout/data/core.json');
 let raw;
 try{raw=readFileSync(file,'utf8')}catch(e){if(e.code!=='ENOENT')throw e;raw=load('scout.json')}
 return JSON.parse(raw).filter(c=>c.exam && c.poster===true);
}
const docs=['skill','solutions','director','studio','brief','art-direction','fitting-room','review','lettering','motion','visual','distribution','editorial','revisions','privacy','strategy','composition','fact-check','widgets','lettering-styles'];
const enumType=values=>({type:'string',enum:values});
const object=(properties,required=[])=>({type:'object',properties,required,additionalProperties:false});
const indexOf=(a,id)=>Number.isInteger(id)&&id>=1&&id<=a.length?a[id-1]:null;
const integer=max=>({type:'integer',minimum:1,maximum:max});
const returns=require('./return-mcp.cjs');
const tools=[
 ['postmaster_start','Запуск Постмастера. Прочти перед новой задачей маркетолога. Веди по одному вопросу, начни с нужного этапа.',object({}),()=>load('rules/skill.txt')],
 ['postmaster_step','Полные правила конкретного этапа от 1 до 13.',object({number:integer(13)},['number']),a=>indexOf(pack.steps,a.number)],
 ['postmaster_references','Найди идеи среди 300 разборов и прошедших экзамен работ. Укажи тему или конкретные слова. Есть прямой выбор по номеру и исключение повторов.',object({
   scout:{type:'string',maxLength:120,description:'Искать только среди прошедших экзамен по коду P или словам. Пустая строка для списка.'},
   number:integer(300),topic:enumType(Object.keys(pack.pools)),query:{type:'string',maxLength:120},avoid:{type:'array',items:integer(300),maxItems:300},limit:integer(20)}),a=>{
     if(a.scout!==undefined){
       if(typeof a.scout!=='string'||a.scout.length>120||Object.keys(a).some(k=>!['scout','limit'].includes(k)))return null;
       const query=a.scout.trim().toLowerCase().replaceAll('ё','е');
       const words=query.split(/\s+/);
       return getScout().filter(c=>/^p\d/.test(query)?c.code.toLowerCase()===query:
         words.every(w=>[c.name,c.brand,c.product,c.tags,c.style,c.move,c.auto,c.scene,c.words,c.proof].join(' ').toLowerCase().replaceAll('ё','е').includes(w)))
         .slice(0,Math.min(20,Math.max(1,Number(a.limit)||20)));
     }
     if(a.number!==undefined)return indexOf(library,a.number);
     if(a.topic!==undefined&&!Object.hasOwn(pack.pools,a.topic))return null;
     if(typeof (a.query??'')!=='string'||(a.query||'').length>120||!Array.isArray(a.avoid||[]))return null;
     const words=(a.query||'').toLowerCase().replaceAll('ё','е').trim().split(/\s+/);
     const pool=a.topic?pack.pools[a.topic]:library.map((_,i)=>i+1);
     const verified=!a.topic && a.query?.trim()?getScout().filter(c=>words.every(w=>[c.code,c.brand,c.product,c.name,c.tags,c.style,c.scene,c.words,c.move,c.auto].join(' ').toLowerCase().replaceAll('ё','е').includes(w))):[];
     const matches=pool.filter(n=>!(a.avoid||[]).includes(n)).map(n=>library[n-1]).filter(r=>words.every(w=>[r.title,...Object.values(r.fields),...Object.values(r.direction)].join(' ').toLowerCase().replaceAll('ё','е').includes(w)));
     return [...verified.slice(0,1),...matches,...verified.slice(1)].slice(0,Math.min(20,Math.max(1,Number(a.limit)||6)));
   }],
 ['postmaster_design','Карточки постановки и типографики. layouts — 24 макета, widgets — 9 способов подачи текста.',object({category:enumType(['layouts','widgets']),number:integer(24)},['number','category']),a=>['layouts','widgets'].includes(a.category)?indexOf(pack[a.category],a.number):null],
 ['postmaster_guide','Чтение правил, в том числе брифа, Примерочной, анимации и финальной проверки.',object({section:enumType(docs)},['section']),a=>docs.includes(a.section)?load('rules/'+a.section+'.txt'):null]
];
tools.push(...returns.tools);
async function call(m){
  if(!m||m.jsonrpc!=='2.0'||typeof m.method!=='string')return {jsonrpc:'2.0',id:null,error:{code:-32600,message:'Invalid request'}};
  if(!Object.hasOwn(m,'id'))return;
  const response={jsonrpc:'2.0',id:m.id};
  const invalid=(code=-32602,message='Invalid parameters')=>({...response,error:{code,message}});
  const {params:p={}}=m;
  switch(m.method){
    case 'initialize':
      response.result={protocolVersion:['2025-03-26','2025-06-18','2025-11-25'].includes(p.protocolVersion)?p.protocolVersion:'2025-06-18',
        capabilities:{tools:{listChanged:false}},serverInfo:{name:'postmaster-lab',version:'3.4.1'},
        instructions:'По просьбе создать автомобильную рекламу сначала вызови postmaster_start. Задавай по одному вопросу. Используй postmaster_references для аналогий и postmaster_guide для конкретных правил. Не читай частные файлы.'};break;
    case 'ping':response.result={};break;
    case 'tools/list':response.result={tools:tools.map(([name,description,inputSchema,,readOnlyHint=true])=>({name,description,inputSchema,annotations:{readOnlyHint,openWorldHint:false,...readOnlyHint?{}:{destructiveHint:false}}}))};break;
    case 'tools/call':{
      const t=tools.find(i=>i[0]===p.name);
      const a=p.arguments||{};
      if(!t||typeof a!=='object'||Array.isArray(a)||Object.keys(a).some(k=>!Object.hasOwn(t[2].properties,k)))return invalid();
      let v;
      try{v=await t[3](a)}catch(e){
        response.result={isError:true,content:[{type:'text',text:returns.tools.includes(t)?e.message:'Инструмент недоступен.'}]};break;
      }
      if(v==null)return invalid();
      if(p.name==='postmaster_start')v+='\n\n'+returns.instructions;
      response.result={content:[{type:'text',text:typeof v==='string'?v:JSON.stringify(v)}]};break;
    }
    default:return invalid(-32601,'Unknown method');
  }
  if(m.method==='initialize')response.result.instructions+=' '+returns.instructions;
  return response;
}
require('node:readline').createInterface({input:process.stdin,crlfDelay:Infinity}).on('line',async s=>{
  try{
    const r=await call(JSON.parse(s));if(r)process.stdout.write(JSON.stringify(r)+'\n');
  }catch{process.stdout.write(JSON.stringify({jsonrpc:'2.0',id:null,error:{code:-32700,message:'Invalid message'}})+'\n')}
});
