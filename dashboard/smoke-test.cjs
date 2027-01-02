// Optional developer test: npm install --no-save playwright; npx playwright install chromium
const { chromium } = require('playwright');
const { readFileSync } = require('node:fs');
const { createServer } = require('node:http');
const { strict: assert } = require('node:assert');
const html = readFileSync(require('node:path').join(__dirname,'index.html'));
const matches = [
  {id:'fixture1',date:'2026-01-01T12:00:00Z',hero:'Ramattra',rank:'Bronze',map:'Example',result:'win',durationSeconds:600,complete:true,report:'<img src=x onerror="window.injected=true">',stats:{eliminations:10,deaths:0}},
  {id:'fixture2',date:'2026-01-02T12:00:00Z',hero:'Ramattra',result:'loss',complete:false,stats:{}},
  {id:'fixture3',date:'2026-01-03T12:00:00Z',hero:'Mixed',result:'draw',stats:{deaths:99}}
];
(async()=>{
  const server=createServer((req,res)=>{if(req.url==='/api/matches'){res.setHeader('Content-Type','application/json');res.end(JSON.stringify({matches}));}else{res.setHeader('Content-Type','text/html');res.end(html);}});
  await new Promise(r=>server.listen(0,'127.0.0.1',r));
  let browser;
  try{
    browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{}),args:['--no-sandbox']});
    const page=await browser.newPage({viewport:{width:1440,height:1000}});const errors=[];page.on('pageerror',e=>errors.push(e.message));
    await page.goto(`http://127.0.0.1:${server.address().port}`);await page.getByText('Local service connected',{exact:true}).waitFor();
    assert.equal(await page.locator('#match-table tbody tr').count(),3);
    assert.equal(await page.locator('#hero-table tbody tr').count(),1);
    await page.locator('#hero-filter').selectOption('Ramattra');
    assert.equal(await page.locator('#match-table tbody tr').count(),2);
    assert.match(await page.locator('#kpis').innerText(),/50%/);
    assert.match(await page.locator('#kpis').innerText(),/Avg\. deaths\s+0\s+1 with death stats/);
    await page.locator('[data-report="fixture1"]').last().click();assert.match(await page.locator('#report-text').innerText(),/<img/);assert.equal(await page.evaluate(()=>window.injected),undefined);await page.locator('[data-close="report-dialog"]').click();
    await page.locator('#add-match').click();await page.locator('#match-form [name=hero]').fill('Zenyatta');await page.locator('#match-form [name=result]').selectOption('win');await page.locator('#match-form [name=deaths]').fill('3');await page.locator('#match-form [type=submit]').click();
    await page.locator('#hero-filter').selectOption('');assert.equal(await page.locator('#match-table tbody tr').count(),4);
    await page.locator('#add-goal').click();await page.locator('#goal-form [name=title]').fill('Use cover');await page.locator('#goal-form [type=submit]').click();await page.locator('[data-increment]').click();assert.match(await page.locator('#goal-list').innerText(),/1 \/ 5/);
    await page.reload();await page.getByText('Local service connected',{exact:true}).waitFor();assert.equal(await page.locator('#match-table tbody tr').count(),4);assert.match(await page.locator('#goal-list').innerText(),/1 \/ 5/);
    await page.locator('#demo').click();assert.equal(await page.locator('#match-table tbody tr').count(),10);assert.match(await page.locator('#banner').innerText(),/Sample data only/);await page.screenshot({path:process.env.DASHBOARD_SCREENSHOT||'/tmp/replay-dashboard.png',fullPage:true});await page.locator('#demo').click();assert.equal(await page.locator('#match-table tbody tr').count(),4);
    await page.setViewportSize({width:390,height:844});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));assert.deepEqual(errors,[]);
    console.log('PASS: API, filters, null/zero statistics, safe report rendering, manual match, goal persistence, demo isolation, mobile layout');
  }finally{await browser?.close();await new Promise(r=>server.close(r));}
})().catch(e=>{console.error(e);process.exitCode=1;});
