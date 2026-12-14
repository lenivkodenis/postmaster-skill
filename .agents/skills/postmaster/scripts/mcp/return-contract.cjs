'use strict';
// A text-only return. The model cannot supply a recipient, a verdict or consent to publishing.
const categories=['Подарок','Цена и выгода','Сервис','Тест-драйв','Продажа','Запуск модели','Имидж','Другое'];
const fixes=['Без правок','Сюжет','Ракурс и масштаб','Текст и надписи','Достоверность','Стиль','Другие правки'];
const limits={brief:2000,before:10000,choice:1200,rejected:1200,feedback:2000,final:10000,lesson:500,model:100,ref:4};
const required=['brief','final','lesson','category','fix'];
const properties={
  category:{type:'string',enum:categories},fix:{type:'string',enum:fixes},
  rounds:{type:'integer',minimum:0,maximum:999,description:'Число правок, если известно.'}
};
const labels={brief:'Задача без реквизитов',before:'Первый промпт, если известен',choice:'Выбранная идея',rejected:'Что отклонили и почему',feedback:'Замечания',final:'Итоговый промпт без реквизитов',lesson:'Что стоит повторить и почему',model:'Модель, если известна',ref:'Номер разбора Р001–Р300'};
for(const [k,n] of Object.entries(limits))properties[k]={type:'string',maxLength:n,description:labels[k],minLength:required.includes(k)?1:0};
function normalize(v){
  if(!v||typeof v!=='object'||Array.isArray(v)||Object.keys(v).some(k=>!Object.hasOwn(properties,k)))return null;
  if(!categories.includes(v.category)||!fixes.includes(v.fix))return null;
  if(v.rounds!==undefined&&(!Number.isInteger(v.rounds)||v.rounds<0||v.rounds>999))return null;
  const record={category:v.category,fix:v.fix};
  for(const [key,size] of Object.entries(limits)){
    const s=Object.hasOwn(v,key)?v[key]:'';
    if(typeof s!=='string'||s.length>size||(required.includes(key)&&!s.trim()))return null;
    record[key]=s.trim();
  }
  record.ref=record.ref.toUpperCase().replace(/^P/,'Р');
  if(record.ref&&!/^Р(00[1-9]|0[1-9]\d|[12]\d{2}|300)$/.test(record.ref))return null;
  record.rounds=v.rounds??null;
  record.result='draft';
  return record;
}
const contacts=r=>/@|https?:|www\.|t\.me\/|(?:\d[\s().+-]*){7}|(?:ул\.|улица|проспект|телефон|адрес|контакт|vin)\s*[:.\s]/iu.test(Object.values(r).join(' '));
module.exports={categories,fixes,properties,required,normalize,contacts};

