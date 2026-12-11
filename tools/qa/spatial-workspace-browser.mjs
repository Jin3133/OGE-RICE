/** Read-only real application browser inspection; never submits an OGE job. */
import { createRequire } from 'node:module';
import fs from 'node:fs/promises';
import path from 'node:path';
const require=createRequire(import.meta.url);
const { chromium }=require('/Users/j/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const base=process.env.HGZ_PREVIEW_URL || 'http://127.0.0.1:5173';
const out=path.resolve('outputs/qa/spatial-workspace');
await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({executablePath:'/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',headless:true});
try {
 const page=await browser.newPage({viewport:{width:1500,height:1050},deviceScaleFactor:1});
 const errors=[];const failed=[];
 page.on('pageerror',e=>errors.push(e.message));
 page.on('response',r=>{if(r.status()>=400&&r.url().startsWith(base+'/api/'))failed.push({url:r.url(),status:r.status()});});
 await page.goto(base+'/results?task=oge.yuelai.analysis.v1',{waitUntil:'domcontentloaded'});
 await page.getByRole('heading',{name:'看见种植分布，定位需水重点'}).waitFor({timeout:20000}).catch(()=>{});
 await page.waitForTimeout(4500);
 await page.screenshot({path:path.join(out,'results-workspace.png'),fullPage:true});
 const content=await page.locator('body').innerText();
 const placeholders=['待核实','待导入','待修正'].filter(x=>content.includes(x));
 const canvases=await page.locator('canvas').count();
 await fs.writeFile(path.join(out,'browser-readonly.json'),JSON.stringify({base,errors,failed,placeholders,canvases,body:content.slice(0,14000)},null,2));
 console.log(JSON.stringify({errors,failed,placeholders,canvases,screenshot:path.join(out,'results-workspace.png')}));
 if(errors.length||placeholders.length)process.exitCode=1;
} finally {await browser.close();}
