/** Real UI interactions with at most one cloud business submission, no image jobs. */
import { createRequire } from 'node:module';
import fs from 'node:fs/promises';
import path from 'node:path';
const require=createRequire(import.meta.url);
const {chromium}=require('/Users/j/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const base='http://127.0.0.1:5173', out=path.resolve('outputs/qa/spatial-workspace');
await fs.mkdir(out,{recursive:true});
const marker=path.join(out,'interaction-submission.json');
const browser=await chromium.launch({executablePath:'/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',headless:true});
try{
 const page=await browser.newPage({viewport:{width:1500,height:1100},deviceScaleFactor:1});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto(base+'/results?task=oge.yuelai.analysis.v1',{waitUntil:'domcontentloaded'});
 await page.getByRole('button',{name:'▶ 巡览',exact:true}).waitFor({timeout:20000});
 await page.waitForTimeout(3000);
 await page.getByRole('button',{name:'▶ 巡览',exact:true}).click();
 await page.waitForTimeout(5400);
 await page.getByRole('button',{name:/暂停/}).click();
 await page.getByLabel('种植范围不透明度').evaluate(el=>{el.value='0.5';el.dispatchEvent(new Event('input',{bubbles:true}));});
 const scope=page.locator('.spatial-scope-chips button');
 const first=scope.first();await first.click();if(await first.getAttribute('aria-pressed')!=='false')throw Error('Scope chip did not deselect');await first.click();
 const quota='jiangsu-sushuijie-2025-2.tongnan_yangtze_plain.rice.general.p50';
 await page.getByLabel('分区计算适用定额').selectOption(quota);
 let existing;try{existing=JSON.parse(await fs.readFile(marker,'utf8'));}catch{}
 if(!existing){
  await fs.writeFile(marker,JSON.stringify({status:'submission_started',quota}));
  const response=page.waitForResponse(r=>r.url().includes('/api/v1/spatial-workspace/runs')&&r.request().method()==='POST');
  await page.getByRole('button',{name:'按所选范围测算',exact:true}).click();
  const r=await response;const op=await r.json();
  await fs.writeFile(marker,JSON.stringify({http_status:r.status(),operation:op},null,2));
  if(r.status()!==202)throw Error('Business submission rejected: '+r.status());
 }
 let snapshot;
 for(let i=0;i<45;i++){
  const r=await page.request.get(base+'/api/v1/spatial-workspace/current');snapshot=await r.json();
  if(snapshot.status==='ready'&&snapshot.quota_record_id===quota&&snapshot.current_operation?.status!=='running'&&snapshot.current_operation?.status!=='queued')break;
  if(snapshot.current_operation?.status==='failed')throw Error(snapshot.current_operation.error_message||'Cloud business failed');
  await page.waitForTimeout(4000);
 }
 if(snapshot.quota_record_id!==quota||snapshot.status!=='ready')throw Error('Cloud result did not finish');
 await page.getByRole('button',{name:'刷新成果',exact:true}).click();await page.waitForTimeout(1500);
 await page.screenshot({path:path.join(out,'results-workspace-complete.png'),fullPage:true});
 const body=await page.locator('body').innerText();const bad=['待核实','待导入','待修正','待确认'].filter(x=>body.includes(x));
 if(bad.length||errors.length)throw Error(JSON.stringify({bad,errors}));
 await page.getByLabel('分区成果版本').selectOption('1');await page.waitForTimeout(600);
 const historyText=await page.locator('body').innerText();if(!historyText.includes('第 1 版'))throw Error('History version not shown');
 await page.getByRole('button',{name:'返回最新成果',exact:true}).click();await page.waitForTimeout(600);
 const download=page.waitForEvent('download');await page.getByRole('button',{name:'导出分区表',exact:true}).click();const file=await download;await file.saveAs(path.join(out,'exported-units.csv'));
 await page.setViewportSize({width:390,height:844});await page.waitForTimeout(700);await page.screenshot({path:path.join(out,'results-mobile.png'),fullPage:true});
 const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+2);
 await fs.writeFile(path.join(out,'interaction-verification.json'),JSON.stringify({errors,banned_copy:bad,overflow,masks:snapshot.mask,metrics:snapshot.metrics,revision:snapshot.revision,calculation:snapshot.calculation,tour:'passed',scope_selection:'passed',history:'passed',csv_export:'passed',business_submissions_max:1},null,2));
 console.log(JSON.stringify({revision:snapshot.revision,metrics:snapshot.metrics,overflow,errors,artifacts:out}));
}finally{await browser.close();}
