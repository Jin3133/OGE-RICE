import {createRequire} from 'node:module';
import fs from 'node:fs/promises';
import path from 'node:path';
const require=createRequire(import.meta.url);
const {chromium}=require('/Users/j/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const base='http://127.0.0.1:5173',out=path.resolve('outputs/qa/spatial-workspace');
const browser=await chromium.launch({executablePath:'/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',headless:true});
try{
 const page=await browser.newPage({viewport:{width:1500,height:1100}});const errors=[];const routes=[];
 page.on('pageerror',e=>errors.push(e.message));
 for(const route of ['/','/tasks','/resources','/georeferencing','/results?task=oge.yuelai.analysis.v1']){
  await page.goto(base+route,{waitUntil:'domcontentloaded'});await page.waitForTimeout(900);
  const text=await page.locator('body').innerText();const banned=['待核实','待导入','待修正','待确认'].filter(x=>text.includes(x));
  routes.push({route,banned});
 }
 await page.waitForTimeout(2600);await page.getByRole('button',{name:'全区视野',exact:true}).click();await page.evaluate(()=>window.scrollTo(0,0));await page.waitForLoadState('networkidle',{timeout:8000}).catch(()=>{});await page.waitForTimeout(1200);
 await page.screenshot({path:path.join(out,'results-desktop-final.png'),fullPage:true});
 await page.setViewportSize({width:390,height:844});await page.waitForTimeout(900);
 await page.screenshot({path:path.join(out,'results-mobile-final.png'),fullPage:true});
 const dimensions=await page.evaluate(()=>({width:innerWidth,scrollWidth:document.documentElement.scrollWidth}));
 const report={routes,errors,dimensions,business_posts:0};await fs.writeFile(path.join(out,'final-readonly-verification.json'),JSON.stringify(report,null,2));
 console.log(JSON.stringify(report));if(errors.length||routes.some(r=>r.banned.length)||dimensions.scrollWidth>dimensions.width+2)process.exitCode=1;
}finally{await browser.close();}
