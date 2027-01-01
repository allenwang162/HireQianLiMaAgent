
const el=id=>document.getElementById(id);
async function api(path,method='GET',data){
 const options={method};if(data instanceof FormData)options.body=data;else if(data!==undefined){options.headers={'Content-Type':'application/json'};options.body=JSON.stringify(data)}
 let response;
 try{response=await fetch(path,options)}catch{throw Error('Cannot reach the local agent. Start HireQianLiMa and reload this page.')}
 if(!response.headers.get('content-type')?.includes('application/json'))throw Error('Unexpected server response. Retry or restart the local agent.');
 const result=await response.json();if(!response.ok){
  const error=Error(typeof result.detail==='string'?result.detail:'Request failed.');
  error.repair=response.headers.get('X-Draft-Repair');throw error;
 }
 return result;
}
const report=(id,text)=>el(id).textContent=text;
function bind(formId,statusId,fn){el(formId).addEventListener('submit',async e=>{e.preventDefault();const b=e.currentTarget.querySelector('button');b.disabled=true;report(statusId,'Working…');try{await fn(e.currentTarget,e.submitter);if(el(statusId).textContent==='Working…')report(statusId,'Saved.')}catch(err){report(statusId,err.message)}finally{if(formId!=='chat-form')b.disabled=false}})}
const lists=['target_roles','locations','industries','companies','work_arrangements','exclusions'];
const strings=['seniority','compensation'];
let loadedSalary;
async function loadProfile(){const p=await api('/api/profile');loadedSalary=p.compensation;for(const key of lists)el(key).value=p[key].join(', ');for(const key of strings)el(key).value=p[key]}
bind('profile-form','profile-status',async()=>{const p={};for(const k of lists)p[k]=el(k).value.split(',').map(v=>v.trim()).filter(Boolean);for(const k of strings)p[k]=el(k).value;await api('/api/profile','PUT',p)});
el('extract').addEventListener('click',async()=>{el('extract').disabled=true;try{const r=await api('/api/facts/extract','POST',{});report('extract-status',r.created+' draft candidates created.');await loadRecords('fact');if(r.created)navigate('evidence')}catch(err){report('extract-status',err.message)}finally{el('extract').disabled=false}});
async function loadRecords(kind){const path=kind==='fact'?'facts':'answers', container=el(kind+'-list');const records=await api('/api/'+path);container.replaceChildren();if(!records.length){const p=document.createElement('p');p.textContent='No records yet.';container.append(p)}
 for(const r of records){const card=document.createElement('div');card.className='record';const title=document.createElement('strong');title.textContent=kind==='fact'?r.payload.category:r.payload.question;const meta=document.createElement('small');meta.textContent=r.status+' · revision '+r.revision+' · '+r.source.type+(r.source.locator?' · '+r.source.locator:'')+(r.payload.applicability?' · '+r.payload.applicability:'');const edit=document.createElement('textarea');edit.value=r.payload[kind==='fact'?'text':'answer'];edit.maxLength=2000;edit.setAttribute('aria-label','Correct '+kind);card.append(title,meta,edit);
 for(const decision of ['approved','rejected']){const b=document.createElement('button');b.className=decision==='rejected'?'secondary':'';b.textContent=decision==='approved'?'Approve / update':'Reject';b.onclick=async()=>{b.disabled=true;try{await api('/api/'+path+'/'+r.record_id+'/review','POST',{expected_revision:r.revision,decision,correction:edit.value});await loadRecords(kind);report(kind+'-status','Review saved.')}catch(err){report(kind+'-status',err.message)}finally{b.disabled=false}};card.append(b)}container.append(card)}}
bind('fact-form','fact-status',async form=>{await api('/api/facts','POST',{category:el('category').value,text:el('fact').value});form.reset();await loadRecords('fact')});
bind('answer-form','answer-status',async form=>{await api('/api/answers','POST',{question:el('question').value,answer:el('answer').value,applicability:el('applicability').value});form.reset();await loadRecords('answer')});
function bubble(role,text){const b=document.createElement('div');b.className='bubble '+(role==='You'?'user':'');const strong=document.createElement('strong');strong.textContent=role;const content=document.createElement('div');content.textContent=text;b.append(strong,content);el('chatlog').append(b)}
async function chatHistory(){const data=await api('/api/chat');el('chatlog').replaceChildren();if(!data.length)bubble('HireQianLiMa','Welcome. Add career preferences and review your career facts to get started.');for(const r of data){bubble('You',r.message);bubble('HireQianLiMa',r.reply)}el('chatlog').scrollTop=el('chatlog').scrollHeight}
bind('chat-form','chat-status',async form=>{
 try{
  const memory=el('message').value.trim().match(/^remember\s*:\s*([\s\S]*)$/i);
  if(memory){
   el('career-add').click();
   el('career-text').value=memory[1];
   form.reset();
   report('chat-status','Review your fact above. Nothing was sent to the model.');
   return;
  }
  await api('/api/chat','POST',{message:el('message').value,session:activeSession});
  form.reset();await chatHistory();
 }finally{await monitor()}
});
let provider, pending, activeSession;
const names={chatgpt:'ChatGPT',openai:'OpenAI API',anthropic:'Claude',offline:'Offline'};
function showRecovery(s){
 const work=setup.analysis;
 const prior=setup.model_choice&&setup.model_choice!=='offline'?setup.model_choice:null;
 const lost=s.provider==='offline'?prior:(!s.chat_ready?s.provider:null);
 const waiting=work?.state==='waiting';
 const reason=s.connection_issue||(lost?names[lost]+' is disconnected. '+(setup.can_analyze&&!work&&!setup.local_only?'Reconnect and choose Connect and analyze to refresh your resume suggestions.':'Reconnect in Model setup.'):'');
 const todo=waiting?'To finish resume analysis, connect '+names[work.provider]+' · '+work.model+'.':work?.message||
  (work?'Analysis was interrupted. Check Resume import before retrying to avoid duplicate charges.':'');
 el('recovery').hidden=!reason&&!todo;
 report('fix-message',[reason,todo].filter(Boolean).join(' '));
 if(analysisId)el('recovery').hidden=true;
 el('retry-connection').hidden=!s.remembered||!reason;
 el('stop-analysis').hidden=!work;
 const target=waiting?work.provider:lost||s.provider;
 report('reconnect',work&&!waiting?'Review resume':'Reconnect '+names[target]);
 el('reconnect').onclick=async()=>{
  if(work&&!waiting)return navigate('resume');
  await navigate('models');
  selectProvider(target==='anthropic'?'anthropic':'openai');
  if(target==='chatgpt')el('login').click();
 };
}
el('retry-connection').onclick=async()=>{
 el('retry-connection').disabled=true;
 try{
  report('fix-message','Checking Keychain and provider access…');
  const status=await api('/api/model/restore','POST',{});
  if(status.connected)await advance();else showStatus(status);
 }catch(e){report('fix-message',e.message)}
 finally{el('retry-connection').disabled=false}
};
el('stop-analysis').onclick=async()=>{
 try{
  await api('/api/recommendations/cancel','POST',{});
  setup.analysis=null;showRecovery(setup.status);
  report('suggestion-note','Automatic analysis cancelled. You can enter preferences manually.');
 }catch(e){report('fix-message',e.message)}
};
function showStatus(s){
 setup.status=s;
 showRecovery(s);
 activeSession=s.session;
 updateTailorNotice();
 const name=names[s.provider]+(s.model?' · '+s.model:'');
 const reconnect=s.provider==='offline'&&setup.model_choice&&setup.model_choice!=='offline';
 const label=reconnect?'Reconnect '+names[setup.model_choice]:s.provider==='offline'?'Offline':names[s.provider]+(s.connected?' connected':s.chat_ready?' configured':' · Reconnect');
 report('service',label);
 el('service').classList.toggle('on',s.connected);
 el('model-dot').hidden=!s.connected;
 el('offline').firstChild.textContent=s.remembered?'Forget connection and go offline ':s.provider==='offline'?'Continue offline ':'Switch to offline ';
 report('active-model',s.provider==='offline'?'Offline mode is active. Choose a provider for AI chat.':name+(s.connected?' · Connected':s.chat_ready?' · Connection unverified':' · Reconnect to chat')+(s.remembered?' · Saved in Keychain':''));
 report('chat-mode',s.provider==='offline'?'Offline mode · Messages stay on this device.':name+' receives each message. '+(s.share_profile?'Approved context shared. ':'Profile stays local. ')+(s.share_chat_history?'Recent chat shared.':'History stays local.'));
 el('chat-form').querySelector('button').disabled=!s.chat_ready;
}
function selectProvider(next){
 provider=next;pending=null;el('key-form').reset();report('model-status','');
 const gpt=next==='openai';
 el('gpt').setAttribute('aria-pressed',String(gpt));el('claude').setAttribute('aria-pressed',String(next==='anthropic'));
 el('setup-body').hidden=!next;el('choose-form').hidden=true;el('key-form').hidden=false;el('login-area').hidden=!gpt;
 report('key-label',gpt?'OpenAI API key':'Anthropic API key');
 el('key-link').href=gpt?'https://platform.openai.com/api-keys':'https://platform.claude.com/settings/keys';
}
function showChoices(data){
 if(!data)throw Error('Connection expired. Please reconnect.');
 selectProvider(data.provider==='anthropic'?'anthropic':'openai');pending=data;
 el('key-form').hidden=el('login-area').hidden=true;el('choose-form').hidden=false;
 const list=el('model-choice');list.replaceChildren(new Option('Choose a model…',''));
 for(const [id,name] of Object.entries(data.models))list.add(new Option(name,id));
 el('remember-label').hidden=!setup.status.keychain_available;
 el('remember').checked=setup.status.keychain_available;
 const queued=setup.analysis?.state==='waiting'?setup.analysis:null;
 if(queued?.provider===data.provider && Object.hasOwn(data.models,queued.model))list.value=queued.model;
 else if(setup.model_choice===data.provider && Object.hasOwn(data.models,setup.last_model))list.value=setup.last_model;
 const offer=setup.can_analyze&&!setup.analysis&&!setup.local_only;
 el('resume-consent').hidden=!offer;
 el('only-connect').hidden=!offer;
 report('resume-consent',offer?'Analyze the active resume with '+names[data.provider]+' after connecting? Selected excerpts will be sent to the chosen model. Contact filtering is best effort. Plan or API charges may apply.':'');
 report('activate-model',offer?'Connect and analyze':'Use this model');
 report('model-status',names[data.provider]+' accepted your connection. Select a model to activate it.');
}
async function setupAction(fn){
 const buttons=el('models').querySelectorAll('button');buttons.forEach(b=>b.disabled=true);
 report('model-status','Connecting…');
 try{await fn()}catch(e){report('model-status',e.message)}finally{buttons.forEach(b=>b.disabled=false)}
}
el('gpt').onclick=()=>selectProvider('openai');el('claude').onclick=()=>selectProvider('anthropic');
el('login').onclick=()=>setupAction(async()=>{el('key-form').reset();location.assign((await api('/api/model/login','POST',{})).url)});
el('key-form').onsubmit=e=>{e.preventDefault();setupAction(async()=>{
 const key=el('api-key').value.trim();el('key-form').reset();
 showChoices(await api('/api/model/key','POST',{provider,key}));
})};
el('choose-form').onsubmit=e=>{e.preventDefault();setupAction(async()=>{
 const model=el('model-choice').value;
 const analysis=e.submitter===el('activate-model')&&!el('resume-consent').hidden
  ?{resume_id:setup.resume.id,provider:pending.provider,model,share_excerpts:true}:null;
 report('model-status','Connecting and checking for pending analysis…');
 showStatus(await api('/api/model/select','POST',{connection:pending.connection,model,analysis,remember:el('remember').checked}));
 await advance();
})};
el('offline').onclick=()=>setupAction(async()=>{
 showStatus(await api('/api/model/offline','POST',{}));await advance();
});

const icons={
 history:'M3 11a9 9 0 1 1 2 7 M3 5v6h6 M12 7v5l4 2',
 case:'M3 7h18v14H3z M8 7V3h8v4 M3 12h18 M12 11v3',
 compass:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M16.5 7.5l-3 6-6 3 3-6z',
 chat:'M21 13a6 6 0 0 1-6 6H9l-6 3V9a6 6 0 0 1 6-6h6a6 6 0 0 1 6 6z M8 9h8M8 13h5',
 file:'M5 2h9l5 5v15H5z M14 2v6h5 M9 12h6 M9 16h5',
 sliders:'M3 7h4m4 0h10M3 17h10m4 0h4 M11 7a2 2 0 1 1-4 0 2 2 0 0 1 4 0 M17 17a2 2 0 1 1-4 0 2 2 0 0 1 4 0',
 layers:'M2 7l10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5',
 book:'M12 6Q7 3 2 5v15q5-2 10 1 5-3 10-1V5q-5-2-10 1v15',
 gear:'M10 2h4l.6 2.7 2 .9 2.5-1.2 2 3.5-2 2v4.2l2 2-2 3.5-2.5-1.2-2 .9L14 22h-4l-.6-2.7-2-.9-2.5 1.2-2-3.5 2-2V9.9l-2-2 2-3.5 2.5 1.2 2-.9z M15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0',
 lock:'M5 10h14v11H5z M8 10V7a4 4 0 1 1 8 0v3 M12 14v3',
 arrow:'M4 12h16m-6-6 6 6-6 6',check:'M4 12l6 6L20 6',
 upload:'M12 16V3m-6 6 6-6 6 6M3 15v6h18v-6',
 menu:'M3 5h18M3 12h18M3 19h18',
 refresh:'M20 10a8 8 0 1 0-1 6 M20 4v6h-6',
 knot:'M12 2a5 5 0 0 1 5 5v7l-5 3-5-3V7a5 5 0 0 1 5-5zM7 14v3',
 sun:'M12 2v20M2 12h20M5 5l14 14M5 19 19 5M8 3l8 18M3 8l18 8M3 16l18-8M8 21l8-18'
};
for(const icon of document.querySelectorAll('[data-icon]')){
 const key=icon.dataset.icon;
 const paths=(key==='knot'?[0,60,120]:[0]).map(angle=>'<path transform="rotate('+angle+' 12 12)" d="'+icons[key]+'"/>').join('');
 icon.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+paths+'</svg>';
}
let setup, current, resumeId, refreshNumber=0;
const links=[...document.querySelectorAll('nav a')];
function menu(open){
 document.body.classList.toggle('open',open);
 el('menu').setAttribute('aria-expanded',String(open));
}
el('menu').onclick=()=>menu(!document.body.classList.contains('open'));
document.addEventListener('keydown',e=>{if(e.key==='Escape')menu(false)});
function applySetup(data){
 setup=data;
 showStatus(data.status);
 el('resume-check').hidden=!data.reviewed;
 el('first').className=data.model_choice?'done':'current';
 el('first').textContent=data.model_choice?'✓':'1';
 el('second').className=data.reviewed?'done':data.model_choice?'current':'';
 el('second').textContent=data.reviewed?'✓':'2';
}
function journey(index){
 [...el('journey').children].forEach((step,i)=>{
  if(i===index)step.setAttribute('aria-current','step');
  else step.removeAttribute('aria-current');
  step.dataset.past=String(i<index);
 });
}
const pages=[...document.querySelectorAll('main > section[id]')];
async function navigate(id){
 current=pages.some(page=>page.id===id)?id:agentHome();
 const link=links.find(a=>a.hash==='#'+current);
 el('more-tools').open=!!link?.closest('details');
 menu(false);
 report('error','');
 for(const page of pages)page.hidden=page.id!==current;
 for(const a of links){
  if(a===link)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');
 }
 const title=link?.textContent||el(current).querySelector('h1')?.textContent||'Workspace';
 report('crumb',title);
 document.title=title+' · HireQianLiMa';
 el('journey').hidden=current!=='agent'&&setup.reviewed;
 if(!setup.reviewed)journey(0);
 el('steps').hidden=setup.reviewed||!['models','resume'].includes(current);
 window.scrollTo(0,0);
 if(current!=='models')el('key-form').reset();
 try{
  if(current==='agent')await assistant.open();
  if(current==='resume')await resume();
  if(current==='apply')await listWork();
  if(current==='applications')await listWork(true);
  if(current==='discovery')await discovery();
  if(current==='profile')await loadProfile();
  if(current==='chat')await Promise.all([careerMemory(),chatHistory()]);
  if(current==='evidence')await loadRecords('fact');
  if(current==='answers')await loadRecords('answer');
 }catch(e){report('error',e.message)}
}
for(const a of [...links,el('service'),document.querySelector('.brand')]){
 a.onclick=e=>{
  e.preventDefault();
  if(a===el('service')&&a.textContent.includes('Reload')){location.reload();return}
  if(setup)navigate(a.hash.slice(1)||agentHome());
 };
}
function agentHome(){return setup.model_choice?'agent':setup.home}
async function advance(){

 selectProvider(null);
 applySetup(await api('/api/setup'));
 await navigate(agentHome());
}
let expectedPreferences, analysisId, uploadSession;
function connectionNote(){
 const s=setup.status;
 return s.provider!=='offline' && s.chat_ready
  ?'For five role suggestions, send selected resume text to '+names[s.provider]+' ('+s.model+'). Contact filtering is best effort. Uses U.S. O*NET projections. Plan or API charges may apply.'
  :'';
}
function joinFields(values){return values.join(', ')}
function splitFields(id){return el(id).value.split(',').map(s=>s.trim()).filter(Boolean)}
function populatePreferences(data){
 el('draft-roles').value=joinFields(data.target_roles);
 el('draft-industries').value=joinFields(data.industries);
 el('draft-level').value=data.seniority;
}
function displaySuggestions(data, reviewed){
 el('ranked').hidden=!data;
 el('retry-area').hidden=!!data||!connectionNote();
 report('retry-info',connectionNote());
 const list=el('suggestions');
 list.replaceChildren();
 if(!data){
  report('suggestion-note',connectionNote()?'Enter preferences or request suggestions.':'Enter preferences manually or connect a model for suggestions.');
  return;
 }
 for(const item of data.roles){
  const row=document.createElement('li'),details=document.createElement('details');
  const title=document.createElement('summary'),source=document.createElement('p'),market=document.createElement('p');
  title.textContent=item.title;
  source.textContent='Resume · '+item.locator+' — '+item.evidence;
  market.textContent=item.market?item.market.occupation+' · '+item.market.outlook:'No matching outlook category cited.';
  details.append(title,source,market);row.append(details);list.append(row);
 }
 const draft={target_roles:data.roles.map(r=>r.title),industries:data.industries,seniority:data.seniority};
 const saved=expectedPreferences;
 const fresh=setup.resume.replacement&&!reviewed;
 const existing=!!(saved.target_roles.length||saved.industries.length||saved.seniority);
 if(fresh){
  populatePreferences(draft);
 }else if(!reviewed){
  populatePreferences({target_roles:saved.target_roles.length?saved.target_roles:draft.target_roles,
   industries:saved.industries.length?saved.industries:draft.industries,seniority:saved.seniority||draft.seniority});
 }
 const toggle=el('use-draft');
 toggle.hidden=!existing&&!reviewed;
 let usingDraft=fresh;
 const updateLabel=()=>report('use-draft',usingDraft?'Restore saved preferences':'Use suggestions');
 updateLabel();
 toggle.onclick=()=>{
  usingDraft=!usingDraft;
  populatePreferences(usingDraft?draft:saved);
  updateLabel();
 };
 report('suggestion-note',fresh?'New suggestions from this resume. Your saved preferences stay unchanged until you confirm.':
  existing||reviewed?'Saved preferences kept. Expand a role for evidence or use suggestions to replace the fields below.':'Expand a role for evidence. Edit the draft below before confirming.');
}
async function suggest(id,session){
 if(analysisId)return;
 analysisId=id;
 el('recovery').hidden=true;
 const note=el('suggestion-note');
 note.setAttribute('aria-busy','true');
 report('suggestion-note','Comparing your experience with U.S. occupational projections…');
 el('retry-area').hidden=true;
 const controls=['confirm','replace','draft-roles','draft-industries','draft-level'];
 controls.forEach(k=>el(k).disabled=true);
 try{
  const result=await api('/api/recommendations','POST',{resume_id:id,session,share_excerpts:true});
  if(resumeId===id)displaySuggestions(result,false);
 }catch(e){
  if(resumeId===id){
   report('suggestion-note',e.message);
   el('retry-area').hidden=!connectionNote();
  }
 }finally{
  analysisId=null;
  note.removeAttribute('aria-busy');
  controls.forEach(k=>el(k).disabled=false);
  try{applySetup(await api('/api/setup'))}catch{await monitor()}
 }
}
el('suggest').onclick=()=>suggest(resumeId,uploadSession);
el('resume-file').onchange=e=>report('file-title',e.target.files[0]?.name||'Choose a resume or drop it here');
async function resume(){
 applySetup(await api('/api/setup'));
 uploadSession=setup.status.session;
 const r=setup.resume;
 const queue=!connectionNote()&&setup.last_model&&setup.model_choice!=='offline';
 const info=connectionNote()||(queue?'After reconnecting, selected excerpts will be sent to '+names[setup.model_choice]+' · '+setup.last_model+' for five suggestions. Contact filtering is best effort. Charges may apply.':'');
 report('import-info',info||'Local import only. Connect a model to get role suggestions.');
 report('import-button',queue?'Import and analyze after reconnect':r?(info?'Replace and suggest roles':'Replace and extract'):(info?'Import and suggest roles':'Import resume'));
 el('cancel-replace').hidden=!r;
 report('extract-status','');
 el('local-only').hidden=!info;
 report('resume-status',r?'Active resume · '+r.original_filename:'');
 el('upload').hidden=!!r;
 el('contact').hidden=true;
 el('more').hidden=!r;
 report('contact-status','');
 if(!r)return;
 const [draft,profile]=await Promise.all([api('/api/contact'),api('/api/profile')]);
 if(draft.resume_id!==r.id)throw Error('Resume changed. Reopen Resume import.');
 resumeId=draft.resume_id;
 el('full-name').value=draft.name;
 el('preferred-name').value=draft.preferred_name||'';
 el('email').value=draft.email;el('phone').value=draft.phone;
 expectedPreferences={target_roles:profile.target_roles,industries:profile.industries,seniority:profile.seniority};
 populatePreferences(expectedPreferences);
 displaySuggestions(draft.suggestions,draft.reviewed);
 if(r.replacement&&!draft.reviewed&&!draft.suggestions){
  report('suggestion-note',setup.analysis?.message||(setup.analysis?.state==='waiting'?'Your saved preferences remain active while analysis is pending.':connectionNote()?'Choose Suggest five roles to refresh your saved preferences.':'Reconnect a model to suggest roles, or enter preferences manually.'));
 }
 report('contact-note',draft.reviewed?'These details are saved privately.':draft.readable?'Review the details found in your resume. Correct anything missing or inaccurate.':'Could not read resume text. Enter details manually or replace the file.');
 report('confirm',setup.model_choice?'Confirm and open workspace':'Confirm and choose model');
 const count=draft.question_count||0;
 el('career-summary').hidden=!count&&!draft.index_warning;
 report('career-summary',draft.index_warning||((draft.role_count?draft.role_count+' employment '+(draft.role_count===1?'entry':'entries')+' found. ':'')+
  count+' optional '+(count===1?'question':'questions')+' in Career memory can help fill gaps in your résumé. You can answer later.'));
 el('confirm-chat').hidden=!count||!setup.model_choice;
 el('contact').hidden=false;
}
function replacing(open){
 el('upload').hidden=!open;
 el('contact').hidden=open;
 el('more').hidden=open;
 if(open)el('resume-file').focus();
 else{
  el('upload').reset();
  report('file-title','Choose a resume or drop it here');
  report('resume-status','Active resume · '+setup.resume.original_filename);
 }
}
el('replace').onclick=()=>replacing(true);
el('cancel-replace').onclick=()=>replacing(false);
el('upload').onsubmit=async e=>{
 e.preventDefault();
 const form=e.currentTarget,session=uploadSession;
 const formData=new FormData(form);
 const analyze=e.submitter===el('import-button')&&!!connectionNote();
 const queue=e.submitter===el('import-button')&&!analyze&&!el('local-only').hidden;
 if(analyze||queue)formData.set('analysis_session',session);
 if(queue)formData.set('queue_offline','true');
 const buttons=form.querySelectorAll('button');
 buttons.forEach(b=>b.disabled=true);
 report('resume-status','Importing…');
 try{
  const file=await api('/api/resumes/base','POST',formData);
  form.reset();report('file-title','Choose a resume or drop it here');await resume();
  if(file.replacement && resumeId===file.id){
   report('extract-status',file.evidence_count?file.evidence_count+' new evidence drafts ready in Career evidence.':
    'No new evidence extracted. Retry extraction or add facts manually.');
  }
  if(analyze && resumeId===file.id)await suggest(file.id,session);
 }catch(err){report('resume-status',err.message)}
 finally{buttons.forEach(b=>b.disabled=false)}
};
bind('contact','contact-status',async(form,submitter)=>{
 const preferences={target_roles:splitFields('draft-roles'),industries:splitFields('draft-industries'),seniority:el('draft-level').value};
 const data={resume_id:resumeId,name:el('full-name').value,
  preferred_name:el('preferred-name').value,email:el('email').value,phone:el('phone').value,
  preferences,expected:expectedPreferences};
 const review=submitter===el('confirm-chat');
 el('confirm').disabled=el('confirm-chat').disabled=true;
 try{
  applySetup(await api('/api/contact','PUT',data));
  await navigate(review&&setup.home==='apply'?'chat':agentHome());
 }finally{el('confirm').disabled=el('confirm-chat').disabled=false}
});
function queueNode(tag,text){
 const n=document.createElement(tag);n.textContent=text;return n;
}
function markJob(key,status){
 const b=queueNode('button',status);b.className='secondary';
 b.onclick=async()=>{
  b.disabled=true;
  try{renderQueue(await api('/api/discovery/decision','PUT',{key,status}))}
  catch(e){report('job-status',e.message);b.disabled=false}
 };
 return b;
}
function drawJobs(jobs,container='jobs'){
 const table=document.createElement('table'), head=table.createTHead().insertRow(), body=table.createTBody();
 for(const label of ['Fit','Employer / role','Location','Posted pay','Why it fits / caveat','Posted · first seen · checked','Application status'])head.append(queueNode('th',label));
 for(const [index,j] of jobs.entries()){
  const r=body.insertRow(), cell=text=>{const c=r.insertCell();c.textContent=text;return c};
  const rank=cell('#'+(index+1));
  rank.append(queueNode('strong',j.score==null?'—':j.score+'/100'),queueNode('small',j.bucket||'Prior'));
  const role=cell(''),link=queueNode('a',j.title+' ↗');
  link.href=j.url;link.target='_blank';link.rel='noreferrer';
  role.append(queueNode('strong',(j.new?'New · ':container==='jobs'?'Reverified · ':'')+j.company),link,queueNode('small',j.req?'Req '+j.req:'Req unknown · Posting '+j.id),queueNode('small',j.sources.join(' · ')));
  cell([j.location,j.arrangement].filter(Boolean).join(' · '));
  cell(j.pay||'Not verified');
  const why=cell(j.why);
  if(j.reason)why.append(queueNode('strong',j.reason));
  if(j.gaps?.length)why.append(queueNode('small','Gaps · '+j.gaps.join(', ')));
  if(j.breakdown){
   const points=queueNode('details','');
   points.append(queueNode('summary','Score details'));
   for(const [label,value] of Object.entries(j.breakdown))points.append(queueNode('small',label+' · '+value));
   why.append(points);
  }
  cell('Posted '+(j.posted?j.posted.slice(0,10):'unknown')).append(queueNode('small','First seen '+new Date(j.first_seen).toLocaleDateString()),queueNode('small','Checked '+new Date(j.checked).toLocaleString()));
  const state=cell(j.entry==='FORM'?'Form verified':j.entry==='ENTRY'?'Apply entry verified':'Unverified');
  state.append(queueNode('small','No submission confirmed'));
  for(const label of ['In progress','Applied','Rejected','Archived'])state.append(markJob(j.key,label));
 }
 el(container).replaceChildren(jobs.length?table:queueNode('p','No Ready matches. Check Needs review, approve relevant facts in Career evidence and review source coverage.'));
}
function renderQueue(d){
 const boards=d.options.boards;
 report('source-summary','Sources & history · '+(d.options.market?'Cross-employer index':'Index off')+' · '+(boards.length+d.options.links.length)+' added sources');
 report('search-info',(d.search_ready?'Brave Search key configured.':'Set BRAVE_SEARCH_API_KEY locally and restart to enable web search.')+' Manual terms or enabled suggestions are sent to Brave for LinkedIn Jobs, Indeed, HiringCafe, Built In and employer searches. Five requests per scan may incur charges. Unsupported pages are excluded.');
 report('ranking-info','Verified openings only · New matches first, then reverified carryovers. Missing salary receives neutral points.');
 report('daily-summary',d.checked?d.jobs.filter(j=>j.new).length+' new · '+d.jobs.filter(j=>!j.new).length+' carryovers · '+d.review.length+' for review · '+d.archived+' below threshold · '+d.ambiguous+' ambiguous receipts':'');
 el('review-panel').hidden=!d.review.length;
 report('review-label','Needs review · '+d.review.length);
 drawJobs(d.review,'review-jobs');
 el('registry').replaceChildren(...d.tracking.registry.map(r=>queueNode('p',[r.name,r.provider,r.board,r.industry,r.career_site].filter(Boolean).join(' · '))));
 el('recent').replaceChildren(...d.tracking.recent.map(r=>queueNode('p',r.status+' · '+r.company+' · '+r.title+' · '+new Date(r.updated).toLocaleDateString())));
 el('search-ideas').replaceChildren(...(d.suggestions||[]).map(r=>queueNode('p',r)));
 el('ranking-details')?.remove();
 const prefs=d.priorities;
 if(prefs?.base_floor){
  const details=queueNode('details','');
  details.append(queueNode('summary','Your ranking preferences'));
  const items=queueNode('ol','');
  for(const label of [prefs.technical.join(', '),prefs.leadership_titles.join(', ')+' · hands-on leadership',prefs.industries.join(', '),'Annual base from $'+prefs.base_floor.toLocaleString('en-US')+' preferred','Remote '+prefs.remote_country+', then hybrid in '+prefs.hybrid_city,'Recency breaks ties within the scan window.'])items.append(queueNode('li',label));
  details.append(items);el('ranking-info').after(details);
  details.id='ranking-details';
 }
 report('history-info','Local tracker · LinkedIn and Gmail are not synced. '+(d.history_sources.length?'Imported records: '+d.history_sources.join(', ')+'. ':'')+d.excluded+' hidden this scan. Marking a role only updates your local tracker.');
 el('coverage').replaceChildren(...Object.entries(d.coverage||{}).map(([name,msg])=>queueNode('p',name+' · '+msg)));
 const partial=Object.values(d.coverage||{}).some(v=>/unavailable|disabled|limited|unverified|incomplete|[1-9]\d* unsupported/i.test(v));
 const initial=!d.window?.through;
 el('refresh').lastChild.textContent=d.pending?'Resume scan':initial?'Scan last 7 days':'Scan jobs';
 const period=d.initial?'Last 7 days':'Since '+new Date(d.since*1000).toLocaleString();
 report('job-status',d.checked?(partial?'Partial coverage · ':'')+period+' · '+d.source_count+' employer sources · '+d.candidates+' matches · '+d.attempted+' pages checked · '+d.jobs.length+' queued':'First scan · Last 7 days · Up to 20 qualified matches');
 if(d.checked)drawJobs(d.jobs);else el('jobs').replaceChildren(queueNode('p','Only dated, verified jobs qualify. Approve facts in Career evidence before scanning. Carryovers are rechecked.'));
 el('previous-results').hidden=!d.prior.length;
 report('previous-label','Previous matches · '+d.prior.length);
 drawJobs(d.prior,'previous-jobs');
 report('tracker-count','Application tracker · '+Object.keys(d.decisions).length);
 el('tracker').replaceChildren(...Object.entries(d.decisions).map(([key,item])=>{
  const r=queueNode('p',item.company+' · '+item.title+' · '+item.status+' ');if(item.status==='Archived')r.append(markJob(key,'Restore'));
  else if(item.status!=='Rejected')for(const next of ['Applied','Recruiter screen','Interview','Offer','Rejected','Withdrawn'])if(next!==item.status)r.append(markJob(key,next));
  return r;
 }));
}
async function discovery(){
 const run=++refreshNumber;
 let d=await api('/api/discovery/queue');
 if(!d.pending&&(d.options.auto||d.refresh_on_entry)&&!d.options.query&&!d.options.targeted){
  report('job-status','Checking saved employer sources…');
  d=await api('/api/discovery/scan?opening=true','POST',{boards:[]});
 }
 const pref=d.priorities||{};
 el('fit-tech').value=(pref.technical||[]).join(', ');
 el('fit-titles').value=(pref.leadership_titles||[]).join(', ');
 el('fit-industries').value=(pref.industries||[]).join(', ');
 el('fit-country').value=pref.remote_country||'';
 el('fit-city').value=pref.hybrid_city||'';
 el('fit-base').value=pref.base_floor||'';
 el('fit-state').value=pref.home_state||'';
 el('morning').checked=d.options.morning;
 el('scan-hour').value=d.options.hour;
 el('targeted').checked=d.options.targeted;
 el('assess-ai').checked=false;
 el('rubric').replaceChildren(...Object.entries(d.options.rubric).map(([key,value])=>{
  const label=queueNode('label',key),input=document.createElement('input');
  input.type='number';input.min=0;input.max=100;input.value=value;input.name=key;label.append(input);return label;
 }));
 el('market').checked=d.options.market;
 el('auto-boards').checked=d.options.auto;
 if(run!==refreshNumber)return;
 el('boards').value=d.options.boards.join('\n');
 el('prior').value=d.options.history;
 el('official-links').value=d.options.links.join('\n');
 el('public-query').value=d.options.query;
 renderQueue(d);
 el('refresh').disabled=false;
}
el('refresh').onclick=async()=>{
 const run=++refreshNumber;
 el('refresh').disabled=true;
 const progress=setInterval(async()=>{try{const step=await api('/api/discovery/progress');if(step.step&&run===refreshNumber)report('job-status','Scanning · '+step.step.replaceAll('_',' ')+'…')}catch{}},2500);
 report('job-status','Scanning sources and checking official application pages…');
 el('jobs').replaceChildren();
 try{
  const rubric=Object.fromEntries([...el('rubric').querySelectorAll('input')].map(i=>[i.name,Number(i.value)]));
  const terms=id=>el(id).value.split(',').map(s=>s.trim()).filter(Boolean);
  const preferences={technical:terms('fit-tech'),leadership_titles:terms('fit-titles'),industries:terms('fit-industries'),remote_country:el('fit-country').value.trim(),hybrid_city:el('fit-city').value.trim(),base_floor:Number(el('fit-base').value)||null,home_state:el('fit-state').value.trim()};
  if(el('assess-ai').checked&&(!activeSession||el('model-dot').hidden))throw Error('Connect a model before requesting an AI assessment.');
  const ai_session=el('assess-ai').checked?activeSession:'';
  el('assess-ai').checked=false;
  const d=await api('/api/discovery/scan','POST',{preferences,rubric,ai_session,morning:el('morning').checked,hour:Number(el('scan-hour').value),targeted:el('targeted').checked,market:el('market').checked,auto:el('auto-boards').checked,links:el('official-links').value.split('\n').map(s=>s.trim()).filter(Boolean),boards:el('boards').value.split('\n').map(s=>s.trim()).filter(Boolean),query:el('public-query').value.trim(),history:el('prior').value});
  if(run!==refreshNumber)return;
  renderQueue(d);
  el('source').open=!d.window?.through;
 }catch(e){report('job-status',e.message+' Check that weights total 100, thresholds are ordered, and board and history formats are valid.');el('source').open=true}
 finally{clearInterval(progress);if(run===refreshNumber)el('refresh').disabled=false}
};
async function start(){
 const result=new URLSearchParams(location.search).get('setup');
 const requested=location.hash.slice(1);
 history.replaceState(null,'','/');
 applySetup(await api('/api/setup'));
 await navigate(result?'models':requested||agentHome());
 if(result){
  selectProvider('openai');
  if(result==='choose')await setupAction(async()=>showChoices(await api('/api/model/choices')));
  else report('model-status','ChatGPT sign-in did not finish. Check plan permissions or try an API key.');
 }
}
async function monitor(){
 if(!setup||document.hidden)return;
 try{
  const s=await api('/api/status');
  if(s.session===activeSession)showStatus(s);
  else{
   el('service').classList.remove('on');el('model-dot').hidden=true;
   report('service','Model changed · Reload');
   el('chat-form').querySelector('button').disabled=true;
  }
 }catch{
  el('service').classList.remove('on');el('model-dot').hidden=true;
  report('service','Unavailable');report('error','Cannot reach the local agent. Start HireQianLiMa and reload this page.');el('chat-form').querySelector('button').disabled=true;
 }
}
document.addEventListener('visibilitychange',monitor);
setInterval(monitor,30000);
start().catch(e=>report('error',e.message));

function workBadge(job){
 const badge=queueNode('span',job.status.replaceAll('_',' '));
 badge.className='work-badge'+(job.status==='Ready to apply'?' ready':'');
 return badge;
}
async function listWork(historyView=false){
 const jobs=await api('/api/apply');
 const list=el(historyView?'application-list':'work-list');
 list.replaceChildren();
 for(const j of jobs){
  if(!historyView&&j.tracked)continue;
  const row=queueNode(historyView?'details':'div','');
  const head=queueNode(historyView?'summary':'div','');
  head.className='work-item';
  head.append(queueNode('strong',j.company+' · '+j.title),workBadge(j));
  row.append(head);
  if(historyView){
   row.className='panel';
   row.ontoggle=async()=>{
    if(!row.open||row.dataset.loaded)return;
    row.dataset.loaded='true';
    const body=queueNode('div','Loading…');row.append(body);
    try{
     const {job,versions}=await api('/api/apply/'+j.key+'/history');
     body.replaceChildren();
     const link=queueNode('a','View posting ↗');
     link.href=job.url;link.target='_blank';link.rel='noopener noreferrer';
     body.append(queueNode('p',[new Date(job.created).toLocaleDateString(),job.req,job.location,job.pay,
      job.verified?'Verified at import':'Unverified'].filter(Boolean).join(' · ')),link);
     for(const v of versions){
      const entry=queueNode('div','');entry.className='archive';
      entry.append(queueNode('p',(v.template==='uploaded'?'Uploaded':v.template==='original'?'Original':v.prompt==='selector-v1'?'Formatted':'Tailored')+' resume · '+new Date(v.created).toLocaleString()));
      for(const ext of Object.keys(v.checksums)){
       const a=queueNode('a','Download '+ext.toUpperCase());
       a.href='/api/apply/files/'+v.id+'.'+ext;entry.append(a);
      }
      body.append(entry);
     }
     body.append(queueNode('h3','Original job description'),queueNode('p',job.description));
    }catch(err){row.dataset.loaded='';body.remove();row.open=false;report('error',err.message)}
   };
  }else{
   if(j.prepare_version){
    const apply=queueNode('button','Apply');
    const note=queueNode('p','');note.hidden=true;note.setAttribute('role','status');
    row.append(note);head.append(apply);
    apply.onclick=async()=>{
     if(!window.confirm('Prepare '+j.title+' at '+j.company+'? The official form will receive your approved PDF and may receive reviewed contact details, matching profile links, project evidence and saved answers. Manual edits to recognized annual USD base ranges update your preference. You will review unanswered questions. No submission.'))return;
     apply.disabled=true;note.hidden=false;
     note.textContent='Checking the posting and preparing your application…';
     try{
      const result=await api('/api/apply/'+j.key+'/prepare','POST',{version:j.prepare_version,authorized:true});
      if(result.thread){note.textContent=result.message;resolutionStatus(result);return}
      if(result.status!=='review'){
       note.textContent='Check the attachment in the browser before retrying. Submission is blocked.';
       return;
      }
      note.textContent='PDF uploaded. Filled '+result.fields.join(', ')+'. Review remaining questions in the browser. Submission is blocked. Close the window to discard the local session.';
     }catch(err){note.textContent=err.message}
     finally{apply.disabled=false}
    };
   }
   const action=queueNode('button',j.status==='Ready to apply'?'Modify':'Review');
   action.className='secondary';action.onclick=()=>openWork(j.key,j.original);head.append(action);
  }
  list.append(row);
 }
 if(historyView&&!jobs.length)list.append(queueNode('p','No imported jobs yet.'));
 if(!historyView)el('work-queue').hidden=!list.childElementCount;
}
const intake=el('intake');
let workRequest=0;
let previewURL;
function clearPDF(){
 if(previewURL)URL.revokeObjectURL(previewURL);
 previewURL=null;
}
const jobURL=intake.elements.url,originalChoice=el('use-original');
// Keep navigation in the user's browser. Never send its cookies to the local agent.
function postingLink(raw){
 if(raw.length>4096||/[\s\\]/.test(raw)||!/^https:\/\/(?:[a-z0-9-]+\.)+[a-z]{2,}(?:[/?#]|$)/i.test(raw))return null;
 let url;
 try{url=new URL(raw)}catch{return null}
 if(/\.(?:local|localhost|internal)$/i.test(url.hostname))return null;
 const link=queueNode('a','Open in browser ↗');
 link.href=url.href;link.target='_blank';link.rel='noopener noreferrer';
 return link;
}
function updateTailorNotice(){
 const status=setup.status;
 report('tailor-notice',originalChoice.checked?
  'The next link will use your original or an uploaded file. No AI rewrite.':
  status.connected?
  'Pasting a link or pressing Enter shares the posting, résumé body and approved facts with '+status.model+' for this job only. One model call may incur charges. AI Review is optional.':
  'Connect a model to tailor your résumé, or select Use my own resume before pasting.');
}
originalChoice.onchange=updateTailorNotice;
jobURL.addEventListener('keydown',e=>{
 if(e.key==='Enter'&&!e.isComposing){
  e.preventDefault();
  if(!e.repeat)intake.requestSubmit();
 }
});
jobURL.addEventListener('input',e=>{
 const manual=el('manual-posting');
 manual.open=false;manual.hidden=true;
 for(const field of manual.querySelectorAll('input,textarea'))field.value='';
 if(e.inputType==='insertFromPaste' && jobURL.validity.valid && /^https:\/\//i.test(jobURL.value)
    && !intake.elements.description.value)intake.requestSubmit();
});
function resolutionStatus(result){
 if(!result.thread||result.status==='RESOLVED')return false;
 const note=el('import-note');
 note.textContent=result.message;
 if(result.resumable){
  const resume=queueNode('button','Resume');
  resume.type='button';
  resume.onclick=async()=>{
   resume.disabled=true;
   try{
    const next=await api('/api/apply/resolution/'+result.thread+'/resume','POST',{});
    if(!resolutionStatus(next)){
     note.replaceChildren();intake.reset();
     await openWork(next.key);await listWork();
    }
   }catch(e){note.textContent=e.message}
  };
  note.append(resume);
 }
 return true;
}
intake.onsubmit=async e=>{
 e.preventDefault();
 if(jobURL.readOnly||!el('tailor-progress').hidden)return;
 const skip=originalChoice.checked,session=activeSession;
 const seq=++workRequest;
 clearPDF();
 el('work-review').replaceChildren();
 const input=Object.fromEntries(new FormData(intake));
 if(!el('manual-posting').open)input.description='';
 const buttons=intake.querySelectorAll('button');
 buttons.forEach(b=>b.disabled=true);
 originalChoice.disabled=jobURL.readOnly=true;
 el('work-queue').inert=true;
 let progress=!skip&&setup.status.connected?showTailoring():null;
 report('import-note','Checking the job posting…');
 try{
  const result=await api('/api/apply','POST',input);
  if(seq!==workRequest)return;
  if(resolutionStatus(result))return;
  if(result.manual){
   el('manual-posting').hidden=false;el('manual-posting').open=true;
   const link=postingLink(input.url);
   report('import-note','Automatic verification was unavailable. Try the employer’s application link or enter the details below. ');
   if(link)el('import-note').append(link);
   return;
  }
  el("manual-posting").hidden=true;
  intake.reset();
  updateTailorNotice();
  el('manual-posting').open=false;
  const auto=progress&&setup.status.connected&&session===activeSession;
  const finish=progress;
  progress=null;
  await openWork(result.key,skip,auto?'tailor':'choose',finish);
  await listWork();
 }catch(err){report('import-note',err.message)}
 finally{
  progress?.();
  if(seq===workRequest)originalChoice.disabled=false;
  el('work-queue').inert=jobURL.readOnly=false;
  buttons.forEach(b=>b.disabled=false);
 }
};
function showTailoring(){
 const panel=el('tailor-progress'),started=Date.now();
 panel.hidden=false;
 el('intake').inert=el('work-queue').inert=true;
 el('tailor-time').textContent='0:00';
 panel.scrollIntoView({block:'center'});
 const timer=setInterval(()=>{
  const seconds=Math.floor((Date.now()-started)/1000);
  el('tailor-time').textContent=Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0');
 },1000);
 return ()=>{
  clearInterval(timer);
  panel.hidden=true;
  el('intake').inert=el('work-queue').inert=false;
 };
}
async function openWork(key,skip=false,mode="choose",finish=null,repair=null){
 if(!finish&&!el('tailor-progress').hidden)return;
 originalChoice.disabled=false;
 const seq=++workRequest,box=el('work-review'),node=queueNode;
 clearPDF();
 box.replaceChildren();
 report('import-note','Preparing review…');
 try{
  const path='/api/apply/'+key;
  const initial=!skip&&mode==='choose';
  const tailoring=mode==='tailor';
  if(tailoring){report('import-note','');finish??=showTailoring()}
  const data=initial?await api(path+'/history'):await api(path+'/preview','POST',{
   automatic:true,skip,tailor:tailoring,session:tailoring?activeSession:null,...(repair?{repair}:{})
  });
  if(seq!==workRequest)return;
  report('import-note','');
  if(finish){finish();finish=null}
  const {job}=data;
  const card=node('div',''),review=node('div','');
  card.className='panel';
  card.append(node('h2',job.title),node('p',job.company),review);
  box.append(card);
  async function saved(){
   if(seq===workRequest){
    originalChoice.disabled=false;
    clearPDF();box.replaceChildren();
    report('import-note',job.company+' · '+job.title+' — Ready to apply');
    if(current==='apply')el('import-note').scrollIntoView({block:'center'});
   }
   try{await listWork(current==='applications')}
   catch{report('error','Resume saved. Reload to refresh job statuses.')}
  }
  if(initial&&!job.history){
   const ai=node('button','Tailor for this job');
   const connected=setup.status.connected;
   review.append(node('p',connected?
    'Use '+setup.status.model+' for this job only. One drafting call shares the posting, resume body and approved facts. AI Review is optional.':
    'Connect a model to tailor this résumé, or use your own file.'));
   ai.onclick=()=>connected?openWork(key,false,'tailor'):navigate('models');
   if(!connected)ai.textContent='Connect model';
   review.append(ai);
   if(!connected){
    const own=node('button','Use my own resume');
    own.onclick=()=>openWork(key,true);
    review.append(own);
   }
   if(data.versions.length){
    const last=data.versions[0];
    if(last.template!=='uploaded'&&last.template!=='original'){
     const resume=node('button','Review saved draft');resume.className='secondary';
     resume.onclick=()=>openWork(key,false,'saved');review.append(resume);
    }
   }
   return;
  }
  if(skip&&!job.history){
   const picker=node('input',''),label=node('label','Upload a PDF or Word resume for this job only');
   picker.type='file';picker.accept='.pdf,.docx';label.append(picker);review.append(label);
   const own=node('div','');review.append(own);
   picker.onchange=()=>{
    const file=picker.files[0];own.replaceChildren();
    for(const item of [...review.children].slice(2))item.hidden=!!file;
    if(!file)return;
    if(!/\.(pdf|docx)$/i.test(file.name)||file.size>10485760||!file.size){
     own.append(node('p','Choose a nonempty PDF or DOCX of at most 10 MiB.'));return;
    }
    if(/\.pdf$/i.test(file.name)){
     const frame=node('iframe','');frame.title='Uploaded PDF';
     clearPDF();previewURL=URL.createObjectURL(new Blob([file],{type:'application/pdf'}));
     frame.src=previewURL;own.append(frame);
    }
    const save=node('button','Save resume'),note=node('p','Save the selected file unchanged for this job.');
    own.append(note,save);
    save.onclick=async()=>{
     picker.disabled=save.disabled=originalChoice.disabled=true;
     const form=new FormData();form.append('file',file);form.append('approved','true');
     try{await api(path+'/upload','POST',form);await saved()}
     catch(err){note.textContent=err.message;picker.disabled=save.disabled=originalChoice.disabled=false}
    };
   };
   if(!data.original)return;
   review.append(node('h3','Or use the saved original'));
  }
  if(data.original){
   const {base,format,checksum,file}=data.original;
   const bytes=Uint8Array.from(atob(file),c=>c.charCodeAt(0));
   previewURL=URL.createObjectURL(new Blob([bytes],{type:format==='pdf'?'application/pdf':'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}));
   if(format==='pdf'){
    const frame=node('iframe','');frame.title='Original resume PDF';frame.src=previewURL;
    review.append(frame);
   }
   const original=node('a','Download original '+format.toUpperCase());
   original.download='resume.'+format;original.href=previewURL;
   const note=node('p','Save the original file unchanged.');
   const save=node('button','Save resume');
   review.append(original,note,save);
   save.onclick=async()=>{
    save.disabled=true;originalChoice.disabled=true;
    try{
     await api(path+'/original','POST',{base,checksum,approved:true});
     await saved();
    }catch(err){note.textContent=err.message;save.disabled=false;originalChoice.disabled=false}
   };
   if(current==='apply')card.scrollIntoView({block:'start'});
   return;
  }
  if(!data.preview){
   review.append(node('p',job.history?'Existing application record · '+job.history+'. Preparation paused.':data.error||'Import a base resume first.'));
   return;
  }
  if(data.changes?.length){
   review.append(node('strong','AI-tailored draft · Review before saving'));
   if(data.audit?.skills?.length)review.append(node('p','Expertise selected for this job · '+data.audit.skills.join(' · ')));
   if(data.audit?.suggestions?.length){
    const tips=node('details','');
    tips.append(node('summary','Optional suggestions ('+data.audit.suggestions.length+')'));
    for(const tip of data.audit.suggestions)tips.append(node('p',tip));
    review.append(tips);
   }
   const diff=node('details','');diff.className='initial-matches';
   const gaps=data.audit?.gaps?.length||0;
   diff.append(node('summary','Review job matches ('+data.changes.length+')'+(gaps?' · Evidence gaps ('+gaps+')':'')));
   if(data.audit?.projects){
    const used=Object.values(data.audit.projects);
    if(used.length)diff.append(node('p',new Set(used.flat()).size+' approved project facts cited in '+used.length+' experience bullets.'));
   }
   if(data.audit?.matrix?.length){
    diff.append(node('h3','First-draft evidence plan'),node('p','Matches are estimates. Check the source passages before saving.'));
    const labels={DIRECT:'Direct',TRANSFERABLE:'Transferable',UNCONFIRMED:'Unconfirmed',GAP:'Gap'};
    const plan=data.audit.plan;
    for(const row of data.audit.matrix){
     const entry=node('details','');
     const sections=[];
     if(row.targets.some(id=>plan.summary.includes(id)))sections.push('Summary');
     if(row.targets.some(id=>plan.expertise.includes(id)))sections.push('Expertise');
     if(row.targets.some(id=>!plan.summary.includes(id)&&!plan.expertise.includes(id)))sections.push('Experience');
     entry.append(node('summary',labels[row.match]+' · '+row.quote));
     if(sections.length)entry.append(node('p',row.priority+' · '+sections.join(' / ')));
     else entry.append(node('p',row.match==='GAP'?'No supporting evidence found.':'Related evidence does not establish this requirement.'));
     for(const text of row.evidence)entry.append(node('p',text));
     diff.append(entry);
    }
    diff.append(node('h3','First-draft changes'));
   }
   for(const change of data.changes)diff.append(node('strong',change.requirement),node('p','Before · '+change.before),node('p','After · '+change.after));
   if(data.audit?.gaps?.length&&!data.audit.matrix){
    diff.append(node('h3','Requirements not fully supported'));
    for(const gap of data.audit.gaps)diff.append(node('p',gap));
   }
   review.append(diff);
  }
  const frame=node('iframe',''),save=node('button','Save resume'),note=node('p','');
  const full=node('a','Open PDF in new tab ↗');
  full.target='_blank';full.rel='noopener';
  frame.title='Tailored resume PDF';
  note.setAttribute('role','status');
  const rewrite=node('button','Rewrite'),chat=node('form',''),log=node('div','');
  const input=node('textarea',''),send=node('button','Send'),undo=node('button','Undo last rewrite');
  const feedback=node('p',''),consent=node('small',''),reviewCheck=node('input','');
  const verification=node('label','');
  verification.className='check';verification.hidden=true;
  reviewCheck.type='checkbox';
  verification.append(reviewCheck,'I reviewed the rewritten wording and confirm it is accurate.');
  rewrite.className=undo.className='secondary';undo.type='button';undo.hidden=true;
  chat.className='rewrite-chat';chat.hidden=true;
  log.setAttribute('role','log');feedback.setAttribute('role','status');
  input.placeholder='Make the summary more concise and emphasize platform engineering.';
  input.setAttribute('aria-label','What would you like to rewrite?');input.maxLength=2000;input.required=true;
  const turns=[],stack=[];
  let selection=data.layout.selection,activeLayout,reviewed,busy=false;
  function say(who,text){
   const row=node('div','');row.className='bubble';
   row.append(node('strong',who),node('p',text));log.append(row);
   log.scrollTop=log.scrollHeight;
  }
  say('Agent','What would you like to change? Tell me which section feels off or what you want to emphasize.');
  chat.append(log,input,consent,feedback,send,undo);
  const auditButton=node('button','AI Review'),auditResult=node('div','');
  auditButton.className='secondary';
  auditResult.setAttribute('role','status');
  review.append(frame,full,note,verification,rewrite,save,auditButton,auditResult,chat);
  auditButton.onclick=async()=>{
   if(busy||!reviewed?.rewritten)return;
   if(!setup.status.connected){auditResult.textContent='Connect a model first.';return}
   if(!confirm('Review this draft with '+setup.status.model+'? This shares the posting, résumé body, approved facts and edits. Up to two calls may incur charges.'))return;
   busy=true;controls();auditResult.textContent='Reviewing this PDF…';
   try{
    const result=await api(path+'/review','POST',{...activeLayout,preview_hash:reviewed.preview_hash,session:activeSession});
    if(seq!==workRequest)return;
    const concerns=!result.grounded||!result.relevant||!result.readable||result.issues.length;
    auditResult.replaceChildren(node('strong',concerns?'Check these concerns before saving.':'AI review complete. Verify accuracy before saving.'));
    if(!result.grounded){
     reviewCheck.checked=false;
     auditResult.append(node('p','Some claims may be unsupported. Check them against your original before saving.'));
    }
    if(!result.relevant)auditResult.append(node('p','The draft may not address the job’s main requirements.'));
    if(!result.readable)auditResult.append(node('p','The reviewer flagged readability issues.'));
    for(const [label,items] of [['Concerns',result.issues],['Suggestions',result.suggestions],['Evidence gaps',result.gaps]]){
     if(items.length)auditResult.append(node('h3',label));
     for(const text of items)auditResult.append(node('p',text));
    }
   }catch(err){auditResult.textContent=err.message+' Your PDF is unchanged.'}
   finally{busy=false;controls()}
  };
  function controls(){
   save.disabled=busy||!reviewed||(!verification.hidden&&!reviewCheck.checked);
   auditButton.hidden=!reviewed?.rewritten;
   auditButton.disabled=busy;
   rewrite.disabled=busy||!reviewed;
   input.disabled=send.disabled=busy||!reviewed;
   undo.disabled=busy||!reviewed;undo.hidden=!stack.length&&!reviewed?.parent;
   if(seq===workRequest)originalChoice.disabled=busy;
   consent.textContent=setup.status.connected?
    'Job reference removal runs locally. Other requests share your message, recent rewrite messages, job details and editable resume text with '+(setup.status.model||'your model')+'. Check for personal details before sending.':
    'You can remove a job reference from the title locally. Connect a model for other edits.';
  }
  reviewCheck.onchange=controls;
  rewrite.onclick=()=>{
   chat.hidden=!chat.hidden;
   rewrite.textContent=chat.hidden?'Rewrite':'Close chat';
   if(!chat.hidden){controls();chat.scrollIntoView({block:'nearest'});input.focus()}
  };
  function display(pdf,layout){
   auditResult.replaceChildren();
   const bytes=Uint8Array.from(atob(pdf.pdf),c=>c.charCodeAt(0));
   clearPDF();
   previewURL=URL.createObjectURL(new Blob([bytes],{type:'application/pdf'}));
   full.href=previewURL;
   frame.src=previewURL+'#toolbar=0&view=FitH';
   frame.hidden=full.hidden=false;
   activeLayout=layout;
   const matches=review.querySelector('.initial-matches');
   if(matches)matches.hidden=layout.selection!==data.layout.selection;
   reviewed={preview_hash:pdf.checksum,rewritten:pdf.rewritten,parent:pdf.parent};
   verification.hidden=!pdf.rewritten;reviewCheck.checked=false;
   note.textContent=(pdf.pages===1?'1 page · ':'2 pages · ')+(pdf.rewritten?'Review before saving.':'Formatting only · Original wording preserved.');
  }
  chat.onsubmit=async e=>{
   e.preventDefault();
   const message=input.value.trim();
   if(!message||busy||!reviewed)return;
   busy=true;controls();feedback.textContent='Reviewing your request…';
   try{
    const result=await api(path+'/rewrite','POST',{...activeLayout,preview_hash:reviewed.preview_hash,
     message,session:activeSession,share:setup.status.connected,turns:turns.slice(-4)});
    if(seq!==workRequest)return;
    say('You',message);say('Agent',result.reply);input.value='';
    if(result.selection){
     stack.push({selection,count:turns.length});
     selection=result.selection;
     display({...result,parent:stack.at(-1).selection},{...activeLayout,selection});
     const diff=node('details','');
     diff.append(node('summary','Compare changes ('+result.changes.length+')'));
     for(const change of result.changes)diff.append(node('p','Before · '+change.before),node('p','After · '+change.after));
     log.append(diff);log.scrollTop=log.scrollHeight;
     feedback.textContent='PDF updated above. Keep refining or review and save.';
    }else feedback.textContent='No changes to the PDF.';
    turns.push({message,reply:result.reply});
   }catch(err){feedback.textContent=err.message}
   finally{busy=false;controls();if(seq===workRequest&&current==='apply')input.focus({preventScroll:true})}
  };
  undo.onclick=async()=>{
   if(busy||!reviewed||(!stack.length&&!reviewed.parent))return;
   const last=stack.at(-1)||{selection:reviewed.parent,count:0};
   busy=true;controls();
   try{
    const layout={...activeLayout,selection:last.selection};
    const pdf=await api(path+'/pdf','POST',layout);
    if(seq!==workRequest)return;
    selection=last.selection;stack.pop();turns.length=last.count;
    display(pdf,layout);say('Agent','Undid the last rewrite.');feedback.textContent='';
   }catch(err){feedback.textContent=err.message}
   finally{busy=false;controls()}
  };
  save.onclick=async()=>{
   if(!reviewed||save.disabled)return;
   busy=true;controls();
   try{
    await api(path+'/export','POST',{...activeLayout,approved:true,preview_hash:reviewed.preview_hash,
      reviewed_changes:reviewCheck.checked});
    await saved();
   }catch(err){note.textContent=err.message;busy=false;controls()}
  };
  display(data.preview,data.layout);controls();
  if(seq===workRequest&&current==='apply')card.scrollIntoView({block:'start'});
 }catch(err){
  if(seq!==workRequest)return;
  report('import-note',err.message);
  if(mode==='tailor'){
   if(finish){finish();finish=null}
   if(err.repair){
    const fix=node('button','Repair draft');
    box.append(node('p','One additional model call shares the draft, posting and supporting evidence. Charges may apply.'),fix);
    fix.onclick=()=>openWork(key,false,'tailor',null,err.repair);
   }
   const retry=node('button','Retry tailoring');
   retry.onclick=()=>openWork(key,false,'tailor');box.append(retry);
   el('import-note').scrollIntoView({block:'center'});
  }
 }finally{finish?.()}
}

// Local owner actions are separate from the provider chat and its shared history.
function careerNode(parent,tag,text){
 const node=document.createElement(tag);
 node.textContent=text;
 parent.append(node);
 return node;
}
function careerAction(parent,label,run,primary=false){
 const button=careerNode(parent,'button',label);
 button.type='button';
 if(!primary)button.className='secondary';
 button.onclick=async()=>{
  button.disabled=true;
  try{await run()}catch(error){report('career-note',error.message)}
  finally{button.disabled=false}
 };
}
function rolePicker(turn,profile,index){
 const role=careerNode(careerNode(turn,'label','Use in work history (optional)'),'select','');
 careerNode(role,'option','General evidence only').value='';
 for(const r of profile.roles){
  careerNode(role,'option',[r.employer,r.title,r.dates].filter(Boolean).join(' · ')).value=String(r.index);
 }
 role.value=index==null?'':String(index);
 return role;
}
function careerQuestion(turn,question){
 if(!question)return;
 const p=question.passage;
 careerNode(turn,'strong',question.prompt);
 careerNode(turn,'p',[p.employer,p.locator].filter(Boolean).join(' · '));
 careerNode(turn,'p',p.text).className='career-source';
 const label=careerNode(turn,'label','Your answer');
 const answer=careerNode(label,'textarea','');
 answer.maxLength=2000;
 answer.placeholder='Write one complete fact, including the employer or project if relevant.';
 careerNode(turn,'p','Stays local until you confirm it. You can skip and continue applying.');
 const actions=careerNode(turn,'div','');
 actions.className='career-actions';
 async function reply(skip){
  const data={resume_id:question.resume_id,question_id:question.id,skip};
  if(!skip){
   data.answer=answer.value.trim();
   if(!data.answer)throw Error('Enter a fact or skip this question.');
  }
  const result=await api('/api/chat/career/clarify','POST',data);
  await careerMemory(result.record_id);
  report('career-note',skip?'Question skipped.':'Review your answer before adding it to your profile.');
 }
 careerAction(actions,'Review answer',()=>reply(false),true);
 careerAction(actions,'Skip question',()=>reply(true));
 careerAction(actions,'Return to Agent',()=>navigate('agent'));
}
const deferredFacts=new Set();
function careerReview(profile,index){
 const turn=el('career-turn');
 turn.replaceChildren();
 const item=profile.pending[index];
 if(!item){
  careerQuestion(turn,profile.questions?.[0]);
  return;
 }
 const source=item.source;
 if(source.question){
  careerNode(turn,'p',source.question.prompt);
  careerNode(turn,'p',source.question.passage.text).className='career-source';
 }
 const conflict=source.classification==='conflict';
 if(source.resume_id&&source.resume_id!==profile.base)careerNode(turn,'p','This comparison uses an earlier original résumé. Check the source before confirming.');
 careerNode(turn,'strong',conflict?'Can you clarify the scope of this claim?':'Should I remember this?');
 careerNode(turn,'p',[source.scope,item.payload.category,...new Set((source.references||[]).map(r=>r.document))].filter(Boolean).join(' · '));
 const statement=careerNode(turn,'p',item.payload.text);
 const edit=careerNode(turn,'textarea','');
 edit.maxLength=2000;
 edit.value=item.payload.text;
 edit.setAttribute('aria-label','Correct this career fact');
 edit.hidden=true;
 if(source.references){
  const detail=careerNode(turn,'details','');
  detail.open=conflict;
  careerNode(detail,'summary','Compare sources');
  for(const r of source.baseline){
   careerNode(detail,'p','Original · '+r.locator+' — '+r.text).className='career-source';
  }
  for(const r of source.references){
   careerNode(detail,'p',r.document+' · page '+r.page+' — '+r.quote).className='career-source';
  }
 }
 const role=rolePicker(turn,profile);
 careerNode(turn,'p','Review stays local. Confirmed facts can be used in future résumés.');
 const actions=careerNode(turn,'div','');
 actions.className='career-actions';
 async function decide(decision){
  const correction=decision==='approved'&&!edit.hidden?edit.value.trim():null;
  if(correction==='')throw Error('Enter the corrected fact before confirming.');
  const role_link=decision==='approved'&&role.value!==''?{base:profile.base,index:Number(role.value)}:null;
  await api('/api/facts/'+item.record_id+'/review','POST',{expected_revision:item.revision,decision,correction,role_link});
  await careerMemory();
  report('career-note',decision==='approved'?'Confirmed and saved to your profile.':'Ignored. This claim will stay out of your approved facts.');
 }
 careerAction(actions,'Confirm and remember',()=>decide('approved'),true);
 careerAction(actions,'Edit',()=>{statement.hidden=true;edit.hidden=false;edit.focus()});
 careerAction(actions,'Ignore',()=>decide('rejected'));
 if(profile.pending.length>1)careerAction(actions,'Later',()=>{
  deferredFacts.add(item.record_id);
  profile.pending.push(...profile.pending.splice(index,1));
  careerReview(profile,0);
 });
}
async function careerMemory(first){
 const profile=await api('/api/chat/career');
 const {pending,approved,roles,passages}=profile;
 pending.sort((a,b)=>Number(deferredFacts.has(a.record_id))-Number(deferredFacts.has(b.record_id)));
 report('career-count',roles.length+' roles · '+approved.length+' confirmed · '+pending.length+' to review'+(profile.questions?.length?' · '+profile.questions.length+' optional '+(profile.questions.length===1?'question':'questions'):''));
 report('career-note',profile.warning||'');
 const detail=el('career-details');
 detail.replaceChildren();
 careerNode(detail,'h3','Confirmed facts');
 for(const fact of approved){
  const block=careerNode(detail,'details','');
  const employer=roles.find(r=>r.index===fact.role_index)?.employer;
  careerNode(block,'summary',(employer||'General')+' · '+fact.payload.text);
  const pick=rolePicker(block,profile,fact.role_index);
  careerAction(block,'Update work history link',async()=>{
   const role_link=pick.value===''?null:{base:profile.base,index:Number(pick.value)};
   await api('/api/facts/'+fact.record_id+'/review','POST',{expected_revision:fact.revision,decision:'approved',role_link});
   await careerMemory();
   report('career-note','Work history link updated. Rebuild any open résumé draft.');
  });
 }
 const link=careerNode(detail,'a','Correct or withdraw a saved fact');
 link.href='#evidence';
 link.onclick=e=>{e.preventDefault();navigate('evidence')};
 if(passages.length)careerNode(detail,'h3','Original résumé · source evidence');
 const groups=new Map();
 for(const p of passages){
  const name=p.employer||p.section;
  if(!groups.has(name)){
   const block=careerNode(detail,'details','');
   careerNode(block,'summary',name);
   groups.set(name,block);
  }
  careerNode(groups.get(name),'p',p.text);
 }
 careerReview(profile,Math.max(0,pending.findIndex(r=>r.record_id===first)));
}
el('career-add').onclick=()=>{el('career-form').hidden=false;el('career-text').focus()};
el('career-cancel').onclick=()=>{el('career-form').hidden=true;el('career-form').reset()};
bind('career-form','career-note',async form=>{
 const item=await api('/api/chat/career','POST',{text:el('career-text').value,category:el('career-kind').value});
 form.reset();
 form.hidden=true;
 await careerMemory(item.record_id);
 if(item.status==='approved')report('career-note','This fact is already confirmed.');
});

;(()=>{
 const dialog=el('activity-log'),status=el('activity-count'),rows=el('activity-rows');
 let data,filtered=[],limit=100;
 function render(){
  const term=el('activity-search').value.trim().toLowerCase();
  const source=el('activity-source').value,level=el('activity-level').value;
  filtered=(data?.events||[]).filter(e=>(!source||source===e.source)&&(!level||level===e.level)&&
   [e.action,e.result,e.run].join(' ').replaceAll('_',' ').toLowerCase().includes(term.replaceAll('_',' ')));
  rows.replaceChildren();
  for(const e of filtered.slice(0,limit)){
   const row=document.createElement('tr');
   row.dataset.level=e.level;
   for(const value of [new Date(e.time).toLocaleString(),e.source,e.action.replaceAll('_',' '),
    e.level+' · '+e.result.replaceAll('_',' '),e.ms==null?'—':e.ms+' ms',e.run||'—']){
    const cell=document.createElement('td');cell.textContent=value;row.append(cell);
   }
   rows.append(row);
  }
  el('activity-more').hidden=filtered.length<=limit;
  el('activity-export').disabled=!filtered.length;
  status.textContent=!data?'Loading…':!data.available?'Activity history requires local SQLite.':
   'Showing '+rows.childElementCount+' of '+filtered.length+' matching events. Newest first.'+
    (data.missed?' Logging failed for '+data.missed+' events this session.':'');
 }
 async function refresh(){
  limit=100;data=null;render();
  try{data=await api('/api/activity');render()}
  catch{status.textContent='Could not read the local activity log. Try Refresh.'}
 }
 el('activity-open').onclick=()=>{menu(false);dialog.showModal();refresh()};
 el('activity-close').onclick=()=>dialog.close();
 el('activity-refresh').onclick=refresh;
 for(const id of ['activity-search','activity-source','activity-level'])el(id).oninput=()=>{limit=100;render()};
 el('activity-more').onclick=()=>{limit+=100;render()};
 el('activity-export').onclick=()=>{
  const link=document.createElement('a');
  link.href=URL.createObjectURL(new Blob([JSON.stringify(filtered,null,2)],{type:'application/json'}));
  link.download='qianlima-activity.json';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
 };
})();
