// UX-015. Only explicit controls or the current question can dispatch an action.
const assistant=(()=>{
 const log=el('conversation'), stage=el('stage'), choices=el('choices'), input=el('utterance');
 const busy=el('agent-busy'), root='/api/apply/agent';
 busy.prepend(document.querySelector('#tailor-progress svg').cloneNode(true));
 let focus={},job,documentURL,preview,turns=[],question,working=false,salary='',offer;
 const endpoint=action=>'/api/apply/'+focus.key+'/'+action;
 const checkpoint=()=>api(root+'/state','PUT',focus);
 function say(message,mine=false){
  const line=queueNode('p',message);
  if(mine)line.className='mine';
  log.append(line);log.scrollTop=log.scrollHeight;
 }
 const tabs=el('viewer-tabs'),alternate=el('alternate');
 let generation=0,preparing=false,postingImage,viewerTitle;
 function resetViewer(){
  generation++;tabs.replaceChildren();tabs.hidden=true;
  alternate.replaceChildren();alternate.hidden=true;stage.hidden=false;
  log.querySelectorAll('.document-card,.browser-card').forEach(n=>n.remove());
 }
 function manualControl(){
  actions();generation++;
  log.querySelector('.browser-card')?.remove();
  [...tabs.children].find(b=>b.textContent==='Application')?.remove();
  view('Resume');
  say('You’re in control of the employer tab. Review the answers and click Submit yourself if you’re ready. Keep QianLiMa running until you finish. I can’t see whether you submit.');
 }
 function browserCard(image,key,version){
  log.querySelector('.browser-card')?.remove();
  const card=queueNode('div',''),thumb=document.createElement('img');
  const take=queueNode('button','Take control');
  card.className='browser-card';thumb.src=image;thumb.alt='Employer form preview';
  card.append(queueNode('strong','Application browser'),queueNode('small','Ready for your review'),thumb,take);
  take.onclick=()=>run(async()=>{
   if(key!==focus.key||version!==focus.version)throw Error('Reopen the matching application.');
   if(!confirm('Take control of the live form for '+job.title+' at '+job.company+'? Agent editing and monitoring will stop. You can submit manually in the browser. This action cannot be undone.'))return;
   const result=await api(endpoint('take-control'),'POST',{version,confirmed:true});
   if(result.manual)manualControl();
  });
  log.append(card);log.scrollTop=log.scrollHeight;
 }
 function view(name){
  const token=++generation;
  for(const b of tabs.children)b.setAttribute('aria-pressed',String(b.textContent===name));
  stage.hidden=name!=='Resume';alternate.hidden=!stage.hidden;alternate.replaceChildren();
  report('viewer-title',name==='Resume'?viewerTitle:name);
  if(name==='Posting'){
   alternate.append(queueNode('h2',job.title),queueNode('p',job.company));
   const source=postingLink(job.url);if(source)alternate.append(source);
   if(postingImage){
    const img=document.createElement('img');img.src='data:image/jpeg;base64,'+postingImage;img.alt='Posting at import';alternate.append(img);
   }
   alternate.append(queueNode('p',job.description));
  }
  if(name==='Application'){
   const status=queueNode('div','Checking the employer’s form…'),img=document.createElement('img');
   status.className='form-status';status.setAttribute('role','status');
   img.alt='Managed application form';img.hidden=true;
   const surface=queueNode('div',''),tools=queueNode('div','');
   surface.className='form-surface';tools.className='form-tools';
   const reload=queueNode('button','Refresh'),open=queueNode('button','Edit in browser');
   const key=focus.key,version=focus.version;
   reload.onclick=()=>view('Application');
   open.onclick=async()=>{
    try{await api('/api/apply/'+key+'/show-form','POST',{version})}
    catch(e){status.textContent=e.message}
   };
   tools.append(status,reload,open);surface.append(img);alternate.append(tools,surface);
   reload.hidden=open.hidden=preparing;
   function editable(controls){
    for(const field of controls){
     const box=document.createElement(field.type==='textarea'?'textarea':'input');
     box.value=field.value;box.autocomplete='off';box.maxLength=5000;
     box.setAttribute('aria-label',field.label);box.title=field.label;box.spellcheck=false;
     for(const name of ['left','top','width','height'])box.style[name]=(field[name]*100)+'%';
     box.onkeydown=e=>{if(e.key==='Enter'&&box.tagName==='INPUT'){e.preventDefault();box.blur()}};
     box.onchange=async()=>{
      if(box.value===field.value||box.readOnly)return;
      box.readOnly=true;status.textContent='Updating the employer form…';
      try{
       await api('/api/apply/'+key+'/edit-field','POST',{version,token:field.token,previous:field.value,value:box.value});
       field.value=box.value;box.removeAttribute('aria-invalid');
       status.textContent='Updated in the employer form. Nothing submitted.';
      }catch(e){
       box.setAttribute('aria-invalid','true');status.textContent='Edit not confirmed. '+e.message;
       say('Check the managed form. '+e.message);
      }finally{box.readOnly=false}
     };
     surface.append(box);
    }
   }

   async function refresh(){
    if(token!==generation||current!=='agent')return;
    let result;
    try{result=await api(endpoint('form-view'),'POST',{version:focus.version})}catch{}
    if(token!==generation||current!=='agent')return;
    if(result?.image){
     img.src='data:image/jpeg;base64,'+result.image;img.hidden=false;
     if(!preparing&&result.status==='review'){
      const controls=result.controls||[];
      editable(controls);
      browserCard(img.src,key,version);
      status.textContent=controls.length?'Edit outlined fields. Changes sync when you leave a field.':'Use Edit in browser to complete the form.';
      img.onclick=open.onclick;
     }else status.textContent=preparing?'Live · Filling your application':'Check attachment in the managed browser.';
    }else if(!preparing){
     img.hidden=true;status.textContent='No matching form to display. Check the managed window before retrying.';
    }
    if(preparing)setTimeout(refresh,550);
   }
   refresh();
  }
 }
 function addTab(name){
  if([...tabs.children].some(b=>b.textContent===name))return;
  const b=queueNode('button',name);b.onclick=()=>view(name);tabs.append(b);
 }
 function documents(url,format){
  viewerTitle=el('viewer-title').textContent;
  tabs.hidden=false;addTab('Posting');addTab('Resume');view('Resume');
  const card=queueNode('div',''),open=queueNode('button',job.title+' · '+format.toUpperCase());
  card.className='document-card';open.onclick=()=>view('Resume');
  const download=queueNode('a','Download');download.download='Resume.'+format;download.href=url;
  card.append(open,download);log.append(card);
 }
 function panel(title,...nodes){
  resetViewer();
  if(documentURL)URL.revokeObjectURL(documentURL);
  documentURL=null;
  report('viewer-title',title);stage.replaceChildren(...nodes);stage.scrollTop=0;
 }
 function actions(...items){
  choices.replaceChildren();question=null;
  for(const [label,task] of items){
   const button=queueNode('button',label);
   if(choices.children.length)button.className='secondary';
   button.onclick=()=>run(task,label);
   choices.append(button);
  }
 }
 function ask(prompt,yes,no){
  say(prompt);actions(yes,no);question={yes:yes[1],no:no[1]};
 }
 async function run(task,label){
  if(working)return;
  working=true;input.disabled=true;
  if(label)say(label,true);
  busy.hidden=false;busy.lastElementChild.textContent='Working…';
  for(const node of [stage,choices,el('compose'),el('fresh-job')])node.inert=true;
  try{await task()}catch(e){say(e.message)}
  finally{
   working=false;input.disabled=false;busy.hidden=true;
   for(const node of [stage,choices,el('compose'),el('fresh-job')])node.inert=false;
   log.scrollTop=log.scrollHeight;
  }
 }
 function fields(labels,values={}){
  const inputs={};
  for(const [name,text] of Object.entries(labels)){
   const label=queueNode('label',text),field=document.createElement(name==='description'?'textarea':'input');
   field.value=values[name]||'';field.name=name;inputs[name]=field;
   label.append(field);stage.append(label);
  }
  return ()=>Object.fromEntries(Object.entries(inputs).map(([k,v])=>[k,v.value.trim()]));
 }
 async function onboarding(){
  if(!setup.model_choice){
   say('Choose a model or start offline.');actions(['Model setup',()=>navigate('models')]);return;
  }
  if(!setup.resume){
   say('Welcome! Upload your resume once. I’ll keep the original here and start every job from it.');
   const file=document.createElement('input');file.type='file';file.accept='.pdf,.docx';file.id='agent-file';
   file.setAttribute('aria-label','Base resume');
   panel('Getting started',queueNode('h2','Your base resume'),queueNode('p','Choose a PDF or Word document (.docx).'),file);
   const upload=async analyze=>{
    if(!file.files.length)throw Error('Choose your resume first.');
    const body=new FormData();body.set('file',file.files[0]);
    if(analyze)body.set('analysis_session',activeSession);
    const saved=await api('/api/resumes/base','POST',body);
    actions();applySetup(await api('/api/setup'));
    if(analyze){
     busy.lastElementChild.textContent='Finding relevant roles…';
     try{await api('/api/recommendations','POST',{resume_id:saved.id,session:activeSession,share_excerpts:true})}
     catch{say('Your original is saved. Role suggestions are unavailable. Retry in Resume import.')}
    }
    await onboarding();
   };
   if(setup.status.connected){
    stage.append(queueNode('small',connectionNote()));
    actions(['Import and suggest roles',()=>upload(true)],['Import locally',()=>upload(false)]);
   }else actions(['Import locally',()=>upload(false)]);
   return;
  }
  if(!setup.reviewed){
   const data=await api('/api/contact'),profile=await api('/api/profile');
   panel('Your profile',queueNode('h2','Check your details'));
   const values=fields({name:'Full legal name',preferred_name:'Preferred name',email:'Email',phone:'Phone'},data);
   const body={resume_id:data.resume_id};
   if(data.suggestions&&!profile.target_roles.length){
    const {target_roles,industries,seniority}=profile;
    body.expected={target_roles,industries,seniority};
    const roles=data.suggestions.roles.map(r=>r.title);
    body.preferences={target_roles:roles,industries,seniority};
    stage.append(queueNode('small','Suggested roles'),queueNode('p',roles.join(' · ')));
   }
   say('I saved your original. Check the details in the preview and correct anything I missed.');
   actions(['Confirm profile',async()=>{
    applySetup(await api('/api/contact','PUT',{...body,...values()}));await home();
   }],['Edit preferences',()=>navigate('resume')]);return;
  }
  await home();
 }
 function empty(){
  postingImage=null;focus={base:setup.resume.id};job=offer=preview=null;turns=[];actions();
  el('fresh-job').hidden=true;
  panel('Job preview',queueNode('h2','Which job interests you?'),
   queueNode('small','Base resume · '+setup.resume.original_filename));
  say('Paste a job link, or send “Tailor my resume and auto apply for me” with the link. I’ll pause for review before sharing anything with the employer.');
 }
 async function home(){
  const note=el('tailor-note');
  note.hidden=!setup.status.connected;
  note.textContent='“Tailor my resume” with a job link shares the posting, resume body and evidence with '+setup.status.model+'. Charges may apply.';
  const {focus:saved,salary:currentSalary,pending}=await api(root+'/state');
  salary=currentSalary;
  empty();
  if(pending){
   log.lastElementChild.remove();
   el('fresh-job').hidden=false;
   resolution(pending,next=>inspect({url:next.canonical_url},null,next));
   return;
  }
  if(!saved)return;
  log.lastElementChild.remove();
  focus=saved;el('fresh-job').hidden=false;
  const data=await api(endpoint('history'));job=data.job;
  if(job.history||!focus.checksum){offer=focus.offer;return showJob()}
  if(focus.version){
   const version=data.versions.find(v=>v.id===focus.version);
   if(!version||version.base!==focus.base)return showJob();
   const ext=Object.keys(version.checksums).includes('pdf')?'pdf':'docx';
   const response=await fetch('/api/apply/files/'+version.id+'.'+ext);
   if(!response.ok)throw Error('The saved file is unavailable. Check Application history.');
   panel('Saved resume');documentURL=URL.createObjectURL(await response.blob());display(documentURL,ext);
   return ready();
  }
  try{
   preview=focus.original?(await api(endpoint('preview'),'POST',{skip:true})).original:
     await api(endpoint('pdf'),'POST',focus.layout);
   if(preview?.checksum!==focus.checksum)throw Error('The draft changed.');
   review();
  }catch{say('I couldn’t restore this draft. Choose a resume again.');showJob()}
 }
 function resolution(result,continueWith){
  if(!result.thread||result.status==='RESOLVED')return false;
  actions();
  const report=result.review;
  const text=[result.message||'Check the employer tab.',report?.fields?.length?'Checked '+report.fields.join(', ')+'.':'',...(report?.remaining||[])].filter(Boolean).join(' ');
  const details=queueNode('details','');
  details.append(queueNode('summary','Resolution trace'));
  for(const row of result.trace||[])details.append(queueNode('p',row.step+' · '+row.observed+' · '+row.duration_ms+' ms · '+row.url));
  panel(result.status.replaceAll('_',' '),queueNode('p',text),details);
  const q=report?.question;
  if(q&&result.status==='UNKNOWN_QUESTION'){
   const send=async(action,answer='')=>{
    const next=await api('/api/apply/resolution/'+result.thread+'/answer','POST',{token:q.token,action,answer});
    say(action==='checked'?'Checked your edit.':action==='skip'?'Left for manual review.':action==='once'?'Filled once.':'Filled and remembered '+(q.posting_only?'for this posting only.':'for future matching questions.'));
    resolution(next,continueWith);
   };
   const skip=['Skip for now',()=>send('skip')];
   const review=answer=>{
    say(q.posting_only?'Remember this amount for this posting only?':'Remember this profile link for future applications?');
    actions(['Fill and remember',()=>send('remember',answer)],['Fill once',()=>send('once',answer)],skip);
    question={reply:text=>{
     if(/^(yes|remember|fill and remember)[.!]?$/i.test(text))return send('remember',answer);
     if(/^(once|fill once|use once)[.!]?$/i.test(text))return send('once',answer);
     if(/^no[.!]?$/i.test(text)){say('Choose Fill once or Skip for now.');return}
     review(text);
    },skip:skip[1]};
   };
   say([...report.remaining,q.label+'?',q.posting_only?'Enter an annual amount in digits.':'Paste a public HTTPS profile link.'].join(' '));
   say('If you filled it in the browser, reply “Done”.');
   actions(skip);question={reply:text=>/^done[.!]?$/i.test(text)?send('checked'):review(text),skip:skip[1]};
   return true;
  }
  say(text);
  if(['HOST_UNAVAILABLE','ACCESS_BLOCKED'].includes(result.status)&&job){
   const link=postingLink(job.url);if(link)stage.append(link);
   actions(['Review and retry',ready]);
  }
  if(result.resumable){
   const resume=async()=>{
    busy.lastElementChild.textContent='Rechecking the same job…';
    const next=await api('/api/apply/resolution/'+result.thread+'/resume','POST',{});
    if(!resolution(next,continueWith))await continueWith(next);
   };
   say('When you’re ready, reply “Done” or select Resume. Keep passwords and codes in the browser.');
   actions(['Resume',resume]);
   question={resume};
  }
  return true;
 }
 async function inspect(posting,request,resolved){
  busy.lastElementChild.textContent='Checking the posting…';
  const link=postingLink(posting.url);
  if(!link)throw Error('Use a public HTTPS link without credentials or a custom port.');
  if(!posting.description){
   postingImage=null;
   actions();preview=offer=null;turns=[];el('fresh-job').hidden=false;
   panel('Checking posting',queueNode('h2',link.hostname),link);
  }
  const result=resolved||await api('/api/apply','POST',posting);
  if(resolution(result,next=>inspect(posting,request,next)))return;
  if(result.manual){
   preview=offer=null;turns=[];el('fresh-job').hidden=false;
   panel('Browser handoff',queueNode('h2',link.hostname),link,
    queueNode('p','Use the link above to open the site. Follow Apply to the employer’s site, then paste that URL in the conversation.'),
    queueNode('small','Alternatively, enter the details below to tailor a resume without automatic form filling.'));
   const values=fields({company:'Employer',title:'Job title',description:'Job description'});
   say('I couldn’t verify this posting automatically. I can’t read your signed-in tab. Send me the employer’s application link from that tab, and I’ll check it.');
   actions(['Inspect in browser',()=>inspect({...posting,browser:true},request)],['Use these details',()=>{
    const details=values();
    if(!details.company||!details.title||details.description.length<30)throw Error('Add the employer, title and at least 30 characters of description.');
    return inspect({url:posting.url,...details});
   }]);return;
  }
  const data=await api('/api/apply/'+result.key+'/history');
  job=data.job;focus={base:setup.resume.id,key:result.key};turns=[];preview=offer=null;
  el('fresh-job').hidden=false;actions();await checkpoint();
  let scan={};
  if(job.verified&&!job.history){
   try{scan=await api(root+'/'+focus.key+'/inspect','POST',{})}catch{say('Browser preview unavailable.')}
  }
  postingImage=scan.image;offer=focus.offer=scan.salary;await checkpoint();
  const tailor=request&&job.verified&&!job.history&&setup.status.connected;
  showJob(scan.image,link,tailor);
  if(tailor){
   focus.prepare_requested=!!request[1]&&/^(ashby|greenhouse|workday|icims):/.test(job.board);
   if(request[1]&&!focus.prepare_requested)say('This site requires manual application. You can download the PDF here.');
   say('I’ll tailor your resume to this posting.'+(focus.prepare_requested?' Review the PDF before I prepare the form with your saved answers. Nothing will be submitted.':''));
   return draft(false);
  }
 }
 function showJob(image,originalLink,tailor=false){
  actions();
  panel(job.verified?'Official posting · verified at import':'Manual posting · unverified',
   queueNode('h2',job.title),queueNode('p',[job.company,job.location,job.pay].filter(Boolean).join(' · ')));
  const link=job.thread?postingLink(job.url):originalLink||postingLink(job.url);if(link)stage.append(link);
  if(image){
   const img=document.createElement('img');img.alt='Read-only browser snapshot';img.src='data:image/jpeg;base64,'+image;
   stage.append(img);
  }
  stage.append(queueNode('p',job.description));
  if(job.history){say('This job is already tracked. Check Application history.');return}
  say(job.title+' at '+job.company+'. '+(image?'I checked the page in a browser.':job.verified?'Showing official posting data.':'Using the details you supplied.'));
  if(job.ats==='icims')say('I can check this iCIMS form after you approve the resume. You handle sign-in and submission.');
  if(tailor)return;
  if(offer&&salary&&offer!==salary)say('Your saved preference is '+salary+'. To change it, type “salary” followed by the new range.');
  if(offer&&!salary&&!focus.skipped){
   ask('Would you consider '+offer+' in annual USD base pay? Yes saves this as your preference for future jobs. It doesn’t authorize an application.',
    ['Yes, remember it',()=>remember(offer)],['Skip',async()=>{focus.skipped=true;await checkpoint();choose()}]);
  }else choose();
  if(preview&&!focus.version){const back=queueNode('button','Back to resume');back.className='secondary';back.onclick=()=>run(review);choices.append(back)}
 }
 function choose(){
  offer=null;
  ask('Would you like me to tailor your resume? '+(setup.status.connected?
   'Yes shares the posting, resume body and relevant career evidence with '+setup.status.model+'. Charges may apply.':'Connect a model to tailor, or use the original.'),
   ['Tailor resume',()=>draft(false)],['Use original',()=>draft(true)]);
 }
 async function draft(original,repair=null){
  if(!original&&!setup.status.connected)throw Error('Reconnect in Model setup first.');
  busy.lastElementChild.textContent=original?'Opening original…':'Tailoring your resume…';
  if(repair)busy.lastElementChild.textContent='Repairing the draft and checking the evidence…';
  let result;
  const fresh=['Start new draft',()=>draft(false)],base=['Use original',()=>draft(true)];
  try{
   result=await api(endpoint('preview'),'POST',original?{automatic:true,skip:true}:{automatic:true,tailor:true,session:activeSession,repair});
  }catch(error){
   actions(fresh,base);
   if(!error.repair)throw error;
   say(error.message+' Repair draft sends the draft, posting and evidence to '+setup.status.model+' for one additional call. Charges may apply.');
   actions(['Repair draft',()=>draft(false,error.repair)],fresh,base);
   return;
  }
  const file=original?result.original:result.preview;
  if(!file||(!original&&!file.rewritten))throw Error(result.error||'No verified draft was produced. Check the posting and career evidence.');
  focus={key:focus.key,base:focus.base,original,prepare_requested:!original&&!!focus.prepare_requested,layout:result.layout,checksum:file.checksum};
  if(!original){
   const topics=result.audit?.skills?.slice(0,3).join(', ');
   say('Your '+file.pages+'-page PDF is ready.'+(topics?' It highlights '+topics+'.':''));
  }
  preview=file;turns=[];review();await checkpoint();
 }
 function display(url,format){
  documents(url,format);
  const link=queueNode('a','Open '+format.toUpperCase()+' ↗');
  link.href=url;link.target='_blank';link.rel='noopener';stage.append(link);
  if(format==='pdf'){
   const frame=document.createElement('iframe');frame.title='Resume preview';frame.src=url;stage.append(frame);
  }
 }
 function review(){
  panel(focus.original?'Original resume':'Tailored resume');
  const bytes=Uint8Array.from(atob(preview.pdf||preview.file),c=>c.charCodeAt(0));
  const format=preview.format||'pdf';
  documentURL=URL.createObjectURL(new Blob([bytes],{type:format==='pdf'?'application/pdf':'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}));
  display(documentURL,format);
  say('Review this resume for '+job.title+' at '+job.company+'. '+(focus.original?'The file is unchanged.':'Type an edit to rewrite it with '+setup.status.model+'. ')+'Save only after checking the facts.');
  const approve=['Confirm accuracy and save',save];
  const next=['Confirm accuracy and prepare',async()=>{const prepare=await save();if(prepare)await prepare()}];
  const edit=focus.original?['Tailor resume',choose]:['Rewrite',()=>{
   say('What should I change? Your instructions and draft go to the connected model.');
   setTimeout(()=>input.focus(),0);
  }];
  actions(...(focus.prepare_requested?[next,approve,edit]:[approve,edit]));
 }
 async function rewrite(message){
  busy.lastElementChild.textContent='Updating your draft…';
  const result=await api(endpoint('rewrite'),'POST',{...focus.layout,preview_hash:focus.checksum,message,session:activeSession,share:setup.status.connected,turns});
  turns=[...turns,{message,reply:result.reply}].slice(-4);say(result.reply);
  if(result.pdf){
   focus.layout.selection=result.selection;focus.checksum=result.checksum;preview=result;
   review();await checkpoint();
  }
 }
 async function save(){
  const version=focus.original?await api(endpoint('original'),'POST',{base:focus.base,checksum:focus.checksum,approved:true}):
   await api(endpoint('export'),'POST',{...focus.layout,approved:true,reviewed_changes:true,preview_hash:focus.checksum});
  focus.version=version.id;actions();await checkpoint();return ready();
 }
 function askForm(q){
  if(!q)return;
  const prompt=q.label+' — reply here to fill it and remember your answer '+(q.posting_only?'for this posting only.':'for matching questions on future applications.');
  const target={version:focus.version,field:q.field};
  const reply=async text=>{
   const result=await api(endpoint('form-answer'),'POST',{...target,answer:text,...(q.posting_only?{approved:true}:{})});
   say(text==='[Leave blank]'?'I’ll leave that blank.':'Updated and remembered.');
   view('Application');actions();
   if(result.question)askForm(result.question);
   else say('Review the remaining choices in the employer form. Nothing submitted.');
  };
  const skip=['Skip for now',async()=>{
   const result=await api(endpoint('skip-question'),'POST',target);
   actions();say('Left blank for manual review.');askForm(result.question);
  }];
  if(q.posting_only){
   say(q.label);
   say('Draft with '+setup.status.model+' shares this question, job title and approved facts. The resume option also shares professional sections of this job’s PDF. Charges may apply. You can type your own draft instead.');
   const review=text=>{
    say('Draft for '+job.company+'\n'+text);
    say('Check the facts. Approval fills this field and remembers your answer for this posting only.');
    actions(['Approve and fill',()=>reply(text)],['Edit answer',()=>{input.value=text;setTimeout(()=>input.focus(),0)}],skip);
    question={reply:review,field:q.field,skip:skip[1]};
   };
   const draft=async include_pdf=>{
    busy.lastElementChild.textContent='Drafting an answer…';
    const result=await api(endpoint('draft-answer'),'POST',{...target,session:activeSession,include_pdf});
    say('Supporting evidence\n'+result.quotes.join('\n'));
    review(result.answer);
   };
   actions(['Draft from facts',()=>draft(false)],['Include reviewed PDF',()=>draft(true)],skip);
   question={reply:review,field:q.field,skip:skip[1]};
   return;
  }
  say(prompt);
  actions(['Leave blank and remember',()=>reply('[Leave blank]')],skip);
  question={reply,field:q.field,skip:skip[1]};
 }
 async function ready(){
  actions();
  const item=(await api('/api/apply')).find(row=>row.key===focus.key);
  if(item?.transfer_review){
   say('An earlier upload started for '+job.title+' at '+job.company+'. I can’t verify the current Workday draft from this session. I won’t upload again or submit.');
   say('Check the existing Workday tab. Is your approved PDF attached?');
   const attached=()=>{
    actions();
    say('Leave the attachment in place. Check the parsed details in Workday and stop at Review. I can’t control the earlier browser session.');
   };
   const uncertain=()=>{
    actions();
    say('Keep the draft open. Check Candidate Home for an existing application or unfinished draft before adding another file. I’ve paused to avoid a duplicate.');
   };
   actions(['PDF attached',attached],['Empty or unsure',uncertain]);
   question={reply:text=>{
    if(/^(yes|attached|pdf attached)[.!]?$/i.test(text))return attached();
    if(/^(no|empty|unsure)[.!]?$/i.test(text))return uncertain();
    say('Choose PDF attached or Empty or unsure. Please keep personal details in Workday.');
   }};
   return;
  }
  if(item?.manual_control)return manualControl();
  if(item?.prepare_version!==focus.version){
   say('Your resume is ready to apply. Auto-fill is unavailable for this version. It requires the latest approved PDF and a supported verified application page. The regular browser tab is manual.');
   return;
  }
  if(item.form_open){
   addTab('Application');view('Application');
   say('Your form is open for review.');
   askForm((await api(endpoint('form-question'),'POST',{version:focus.version})).question);return;
  }
  say('Your resume is ready to apply. Prepare the form? Only you can submit. Editing annual USD base ranges updates your preference.');
  const prepare=async()=>{
   const visual=job.ats==='icims'&&['openai','chatgpt'].includes(setup.status.provider);
   if(!confirm('Send your approved PDF, reviewed contact details, matching profile links, project evidence and saved answers to '+job.company+' for '+job.title+'? No submission.'+(visual?' Your connected model may receive a blank diagram of recognized contact labels to help match fields. Charges may apply.':'')))return;
   actions();
   busy.lastElementChild.textContent='Preparing the application…';
   if(!['workday','icims'].includes(job.ats)){addTab('Application');preparing=true;view('Application')}
   let result;
   try{result=await api(endpoint('prepare'),'POST',{version:focus.version,authorized:true,embedded:true,...(visual?{visual:true}:{})})}
   finally{
    preparing=false;
    if(!alternate.hidden&&el('viewer-title').textContent==='Application')view('Application');
   }
   if(resolution(result,ready))return;
   if(result.salary_memory===false)say('Use Preferences to update your salary range manually.');
   if(result.status!=='review'){say('Check the attachment in the browser before retrying.');return}
   say('PDF uploaded. '+(result.fields.length?'Verified after upload: '+result.fields.join(', ')+'. ':'No contact fields could be confirmed. ')+
    (result.needs_review?.length?'Check '+result.needs_review.join(', ')+'. ':'')+'Edit outlined fields here. Choose Take control to finish and submit manually. Nothing was submitted.');
   askForm(result.question);
  };
  actions(['Prepare application',prepare]);
  question={yes:prepare,no:()=>{question=null;say('Saved for later.')}};
  return prepare;
 }
 async function remember(value){
  const result=await api(root+'/compensation','PUT',{value,expected:salary});
  salary=result.salary;
  say('I’ll remember '+salary+' as your preferred annual base pay in USD.');
  if(offer)choose();
 }
 async function respond(text){
  if(!setup.reviewed){say('Complete the profile step first.');return}
  const urls=text.match(/https:\/\/\S+/gi)||[];
  if(urls.length>1){say('Send one job link at a time.');return}
  const intent=text.replace(urls[0]||'','').trim();
  const request=intent.match(/^(?:please\s+)?tailor (?:my |the )?r[ée]sum[ée](?: for this (?:job|role))?(?: and ((?:auto[- ]?)?apply(?: it)?(?: for me)?))?[.!:]?$/i);
  if((question?.resume||question?.reply)&&/^(stop|pause|cancel|stop here|leave it open)[.!]?$/i.test(text)){
   actions();say('Paused. I’ll leave the form untouched. Reopen Agent to pick up where you left off.');return;
  }
  if(question?.resume){
   if(/^(?:(?:i(?:['’]m| am) )?(?:done|signed in|logged in|ready)|continue|resume)(?:,? (?:please )?continue)?[.!]?$/i.test(text))return question.resume();
   say('Complete the browser step first, then reply “Done”.');return;
  }
  if(question?.reply){
   if(question.skip&&/^skip(?: for now)?[.!]?$/i.test(text))return question.skip();
   if(urls.length&&intent){say('Finish the current question or choose New job first.');return}
   return question.reply(text);
  }
  const apply=/^(?:(?:i['’]m|i am) ready to |please[ ,]+|go ahead(?:[ ,]+and)?[ ,]+)?apply(?: (?:for )?(?:me|this job|this role))?[.!:]?$/i.test(intent);
  if(urls.length){
   const url=urls[0];
   if(!apply||!documentURL||!job||!(await api(endpoint('matches-link'),'POST',{url})).matches){
    return inspect({url},request);
   }
  }
  if(apply){
   if(!documentURL){say('Review and save the resume for this job first.');return}
   if(!focus.version){
    view('Resume');
    if(!confirm('Have you checked this resume for accuracy? Save it for '+job.title+' at '+job.company+' and continue to application review?'))return;
    await save();
   }else await ready();
   if(question?.yes)await question.yes();
   return;
  }
  const pay=text.match(/^(?:(?:my |set (?:my )?)?(?:base )?(?:salary|pay|compensation)(?: range)?(?: is| to|:)? )(.+)$/i);
  if(pay)return remember(pay[1]);
  if(/^(yes|yeah|sure|ok|no|nope|skip)[.!]?$/i.test(text)){
   if(!question){say('Use the action button to confirm what you want to do.');return}
   return question[/^(no|skip)/i.test(text)?'no':'yes']();
  }
  if(preview&&!focus.original&&!focus.version&&documentURL&&!question)return rewrite(text);
  question=null;
  say((await api('/api/chat','POST',{message:text,session:activeSession})).reply);
 }
 el('compose').onsubmit=e=>{
  e.preventDefault();const text=input.value.trim();if(!text||working)return;
  input.value='';run(()=>respond(text),text);
 };
 input.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();el('compose').requestSubmit()}};
 input.oninput=e=>{if(e.inputType==='insertFromPaste'&&/^https:\/\/\S+$/i.test(input.value.trim()))el('compose').requestSubmit()};
 window.addEventListener('focus',async()=>{
  if(current!=='agent'||working||!setup.reviewed)return;
  try{
   const data=await api(root+'/state');
   if(data.salary!==salary){
    salary=data.salary;say('Annual base preference updated: '+(salary||'unset'));
    if(offer&&salary)choose();
   }
  }catch{say('Reload to check your latest preferences.')}
 });
 el('fresh-job').onclick=()=>run(async()=>{empty();await checkpoint()});
 return {open:()=>run(async()=>{
  log.replaceChildren();actions();panel("Getting started");el('fresh-job').hidden=true;
  applySetup(await api('/api/setup'));
  await onboarding();
 })};
})();
