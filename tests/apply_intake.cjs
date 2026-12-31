// UX-013, RES-013, RES-015. Optional browser smoke test. All network requests are mocked.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const read=f=>fs.readFileSync(__dirname+'/../backend/ui/'+f,'utf8');
const html=read('index.html').replace('/*STYLE*/',()=>read('dashboard.css'))
 .replace('/*SCRIPT*/',()=>read('dashboard.js'));

async function run(){
 const browser=await chromium.launch({executablePath:process.env.BROWSER_PATH});
 try{
  const page=await browser.newPage();
  page.setDefaultTimeout(4500);
  const errors=[],requests=[],reviews=[];
  page.on('pageerror',e=>errors.push(e.message));
  let release,manual=false,connected=true,fail=false;
  const gate=new Promise(resolve=>release=resolve);
  const job={company:'Example',title:'Engineer'};
  await page.route('**/*',async r=>{
   const path=new URL(r.request().url()).pathname;
   const reply=json=>r.fulfill({json});
   if(path==='/')return r.fulfill({contentType:'text/html',body:html});
   if(path==='/api/setup')return reply({home:'apply',reviewed:true,model_choice:'openai',
    status:{session:'test',connected,provider:'openai',model:'Synthetic'}});
   if(path==='/api/apply')return reply(r.request().method()==='GET'?[]:{key:'job',manual});
   if(path==='/api/apply/job/history')return reply({job,versions:[]});
   if(path==='/api/apply/job/review'){
    reviews.push(r.request().postDataJSON());
    return reply({grounded:true,readable:true,relevant:true,issues:[],suggestions:['Improve the opening.'],gaps:[]});
   }
   if(path!=='/api/apply/job/preview')return r.abort();
   const data=r.request().postDataJSON();
   requests.push(data);
   await gate;
   if(fail)return r.fulfill({status:422,json:{detail:'Draft failed'}});
   if(data.skip)return reply({job,original:{format:'pdf',file:'JVBERg=='}});
   return reply({job,layout:{selection:'draft'},
    audit:{matrix:[{quote:'Develop tools',match:'DIRECT',priority:'required',targets:['b3'],evidence:['Built test utilities.']},
                   {quote:'Manage fleets',match:'GAP',targets:[],evidence:[]}],
           gaps:['Manage fleets'],plan:{summary:['b3'],expertise:[]}},
    changes:[{requirement:'Develop tools',before:'Built test utilities.',after:'Created tools for testing.'}],
    preview:{pdf:'JVBERg==',pages:2,rewritten:true,checksum:"testhash"}});
  });
  await page.goto('http://127.0.0.1/#apply');
  const input=page.locator('#posting-url'),horse=page.locator('#tailor-progress');
  const paste=()=>input.evaluate(field=>{
   field.value='https://example.org/jobs/1';
   field.dispatchEvent(new InputEvent('input',{inputType:'insertFromPaste',bubbles:true}));
  });
  await input.waitFor();
  await paste();
  await horse.waitFor();
  await page.locator('#intake').evaluate(f=>f.requestSubmit());
  release();
  await page.locator('iframe[title="Tailored resume PDF"]').waitFor();
  assert.equal(await horse.isVisible(),false);
  assert.deepEqual(requests,[{automatic:true,skip:false,tailor:true,session:'test'}]);
  assert.ok(await page.getByRole('button',{name:'Rewrite'}).isVisible());
  assert.ok(await page.getByRole('button',{name:'Save resume'}).isDisabled());
  await page.locator('.initial-matches > summary').click();
  await page.getByText('Direct · Develop tools').click();
  await page.getByText('Built test utilities.',{exact:true}).waitFor();
  await page.getByText('Gap · Manage fleets').click();
  await page.getByText('No supporting evidence found.').waitFor();
  await page.locator('.initial-matches > summary').click();
  const review=page.getByRole('button',{name:'AI Review'});
  assert.equal(reviews.length,0);
  page.once('dialog',dialog=>dialog.dismiss());
  await review.click();
  assert.equal(reviews.length,0);
  page.once('dialog',dialog=>dialog.accept());
  await review.click();
  await page.getByText('Improve the opening.').waitFor();
  assert.deepEqual(reviews,[{selection:'draft',preview_hash:'testhash',session:'test'}]);
  assert.equal(requests.length,1);
  assert.ok(await page.getByRole('button',{name:'Save resume'}).isDisabled());
  await page.locator('#use-original').check();
  await paste();
  await page.locator('iframe[title="Original resume PDF"]').waitFor();
  assert.equal(requests[1].skip,true);
  assert.equal(requests[1].tailor,false);
  assert.equal(requests[1].session,null);
  assert.equal(await page.locator('#use-original').isChecked(),false);
  manual=true;
  await paste();
  await page.locator('#manual-posting textarea').waitFor();
  assert.equal(requests.length,2);
  assert.equal(await horse.isVisible(),false);
  manual=false;fail=true;
  await input.press('Enter');
  await page.getByRole('button',{name:'Retry tailoring'}).waitFor();
  assert.equal(requests[2].tailor,true);
  assert.equal(await horse.isVisible(),false);
  connected=false;
  await page.reload();await page.click('#more-tools summary');await page.click('a[href="#apply"]');
  await input.waitFor();
  await paste();
  await page.getByRole('button',{name:'Connect model'}).waitFor();
  assert.equal(requests.length,3);
  assert.deepEqual(errors,[]);
  console.log('PASS automatic paste, duplicate prevention, progress, PDF review, opt-out, manual fallback, retry and offline');
 }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1});
