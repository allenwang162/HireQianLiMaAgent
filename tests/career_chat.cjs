// RES-019. Exercise the local review controls without a browser or a real workspace.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync(__dirname + '/../backend/ui/dashboard.js','utf8');
function element(tag){
 return {
  tag, children:[], append(child){this.children.push(child)},
  replaceChildren(){this.children=[]}, focus(){}, reset(){}, setAttribute(){}
 };
}
const nodes = {};
const el = id=>nodes[id]??=element(id);
const find = (parent,text)=>parent.textContent===text?parent:
 parent.children.map(c=>find(c,text)).find(Boolean);
const actions=[];
const profile={roles:[],passages:[],approved:[],pending:['first','second','third'].map((id,i)=>({
 record_id:id,revision:1,payload:{category:'skill',text:id},
 source:{type:'comparison',classification:i?'new':'conflict',references:[{document:'A',page:1,quote:'Example'}],baseline:[]}
}))};
const context={el,document:{createElement:element},report:(id,t)=>el(id).textContent=t,
 bind:(id,status,callback)=>{el(id).submit=callback},
 api:async(path,method,data)=>{
  if(path==='/api/chat/career'&&!method)return structuredClone(profile);
  if(path==='/api/chat/career'&&method==='POST'){
   const item={record_id:'new',revision:1,payload:data,source:{type:'career_chat'}};
   profile.pending.push(item);
   return item;
  }
  actions.push([path,data]);
  profile.pending=profile.pending.filter(i=>!path.includes('/'+i.record_id+'/'));
 }};
vm.runInNewContext(source.slice(source.indexOf('function careerNode(')),context);
(async()=>{
 await context.careerMemory();
 const turn=el('career-turn');
 assert.ok(find(turn,'first'));
 await find(turn,'Later').onclick();
 assert.ok(find(turn,'second'));
 await find(turn,'Edit').onclick();
 turn.children.find(n=>n.tag==='textarea').value='Corrected statement';
 assert.equal(actions.length,0);
 await find(turn,'Confirm and remember').onclick();
 assert.equal(actions[0][0],'/api/facts/second/review');
 assert.equal(actions[0][1].correction,'Corrected statement');
 assert.equal(actions[0][1].decision,'approved');
 assert.ok(find(turn,'third'));
 await find(turn,'Ignore').onclick();
 assert.equal(actions[1][1].decision,'rejected');
 el('career-text').value='A new fact';
 await el('career-form').submit(el('career-form'));
 assert.ok(find(turn,'A new fact'));
 assert.equal(actions.length,2);
 console.log('Local career review controls passed');
})().catch(error=>{console.error(error);process.exitCode=1});
