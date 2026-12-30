// Exercise only this standalone synthetic file using the supplied Playwright installation.
'use strict';
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {pathToFileURL} = require('node:url');
const {createHash} = require('node:crypto');
const {chromium} = require('playwright');

const url = pathToFileURL(join(__dirname,'Pilot.html'));
const html = readFileSync(url);
const payload = Buffer.from(html.toString('utf8').match(/atob\('([A-Za-z0-9+/=]+)'\)/)[1],'base64');
const packetDigest = createHash('sha256').update(payload).digest('hex');
const data = JSON.parse(payload.toString('utf8'));
const cases = [...data.cases, data.correction];
const issues = [];
const syntheticText = 'Exercise <b id="test-evidence">example</b> & £12m. No live records.';
const button = (page,name) => page.getByRole('button',{name,exact:true}).first();
const click = (page,name) => button(page,name).click();
const choose = (page,name) => page.getByRole('radio',{name,exact:true}).check();

async function pageFor(browser,width=1380,existing=null) {
  const context=existing || await browser.newContext({viewport:{width,height:850},offline:true,acceptDownloads:true});
  const page=await context.newPage();
  page.setDefaultTimeout(30000);
  page.on('pageerror', e=>issues.push(e.message));
  page.on('console',m=>{if(['warning','error'].includes(m.type()))issues.push(m.text());});
  page.on('request',r=>{if(r.url()!==url.href)issues.push('Unexpected request using '+new URL(r.url()).protocol);});
  await page.goto(url.href);
  return page;
}
async function download(page) {
  const [file]=await Promise.all([page.waitForEvent('download'),click(page,'Export JSON')]);
  const raw=readFileSync(await file.path(),'utf8');
  assert.equal(raw.includes('v2_result'),false);
  assert.equal(raw.includes('file://'),false);
  const backup=JSON.parse(raw);
  assert.equal(backup.packet_sha256,packetDigest);
  return backup;
}
async function uploadBackup(page,payload) {
  const [picker]=await Promise.all([page.waitForEvent('filechooser'),click(page,'Restore JSON')]);
  await picker.setFiles({name:'synthetic-test.json',mimeType:'application/json',buffer:Buffer.from(typeof payload==='string' ? payload : JSON.stringify(payload))});
  await page.locator('#notice').waitFor({state:'visible'});
  return page.locator('#notice').innerText();
}
async function layout(page) {
  const [a,b]=await page.evaluate(()=>[document.documentElement.scrollWidth,window.innerWidth]);
  assert.ok(a<=b,'Horizontal page overflow at width '+b);
}
async function currentEvidence(page,i) {
  const {source,run}=cases[i];
  const dom=await page.locator('body').textContent();
  const ax=await page.locator('body').ariaSnapshot();
  assert.ok(dom.includes(source.snapshot_id));
  assert.deepEqual(JSON.parse(await page.locator('.source pre').textContent()),source);
  assert.equal(await page.locator('.analysis').count(),0);
  assert.equal(await page.locator('input:checked').count(),0);
  assert.equal(await page.locator('.checks tr').count(),5);
  assert.equal(await page.locator('.source tbody').first().locator('tr').count(),60);
  for (const s of [run.run_id,run.targets[0].next_action,'Signed move','v2 result','DEBRIEF.md']) {
    assert.equal(dom.includes(s),false,'premature disclosure of '+s);
    assert.equal(ax.includes(s),false);
  }
  const visual=await page.locator('main').innerText();
  for (const note of source.notes) assert.ok(visual.includes(note.text));
  for(const later of cases.slice(i+1)){
    for (const value of [later.source.snapshot_id,...later.source.notes.map(n=>n.text),later.run.run_id]) {
      assert.equal(dom.includes(value),false);
      assert.equal(ax.includes(value),false);
    }
  }
  if (i===4) {
    assert.ok(visual.includes('Row flagged degraded') && visual.includes('EX-04'));
    assert.equal(dom.includes('CONTROL_ROW_DEGRADED'),false);
  }
  if (i===6) assert.ok(visual.includes('No source row'));
  if (i===7 || i===8) assert.ok(visual.includes('Degraded'));
  if (i===11) assert.ok(visual.includes(cases[10].source.snapshot_id));
  await layout(page);
}
async function filledFirst(page) {
  await choose(page,'Proceed');
  await page.locator('#reason').fill(syntheticText);
  await page.locator('#action').fill('Check this invented example.');
  await page.locator('#role').fill('Exercise lead');
}
async function reveal(page,i) {
  await click(page,'Lock & reveal v2');
  const run=cases[i].run;
  const visual=await page.locator('main').innerText();
  assert.deepEqual(JSON.parse(await page.locator('.analysis pre').textContent()),run);
  assert.equal(await page.locator('#test-evidence').count(),0);
  assert.equal(await page.locator('#reason').count(),0);
  assert.equal(await page.locator('input:checked').count(),0);
  if (i!==9) assert.ok(visual.includes(syntheticText));
  for (const r of run.targets[0].assessment.check_results) {
    for (const id of [...r.reason_codes,...r.evidence_refs.map(e=>e.evidence_id)]) assert.ok(visual.includes(id),id);
  }
  for (const id of [...run.targets[0].profile.status_reasons,...run.targets[0].history.status_reasons]) assert.ok(visual.includes(id));
  const missing=run.targets[0].quant_interpretation===null;
  assert.equal((visual.match(/No interpretation returned/g)||[]).length,missing?2:0);
  if (!missing) {
    assert.ok(visual.includes('dispersion of reported VaR levels'));
    assert.ok(visual.includes('confidence in the classification'));
    if(run.targets[0].time_series_assessment.outlier_flag==='NOT_OUTLIER') assert.ok(visual.includes('No outlier'));
  }
  if (i===3) assert.ok(visual.includes('Hold for a blocking control'));
  if (i===6) assert.ok(visual.includes('Hold for unresolved trust'));
  if (i===10) assert.ok(visual.includes('+£0.7m') && !visual.includes('EX-10'));
  if (i===11) assert.ok(visual.includes('-£0.2m'));
  await layout(page);
}
async function finish(page,i) {
  if (i===8) {
    await page.locator('#incomplete').check();
    await page.locator('#why').fill('Test only. Final feedback unavailable.');
  } else {
    await choose(page,i===3?'Hold':'Proceed');
    await page.locator('#agreement').selectOption(i===7?'Disagree':'Agree');
    await page.locator('#usefulness').selectOption(i===7?'Mixed':'Helpful');
    await page.locator('#feedback').fill('Exercise only. Final view for '+cases[i].id+'.');
  }
  await click(page,i===11?'Finish review':'Save & continue');
}
async function exercise(browser) {
  const p=await pageFor(browser);
  assert.match(await p.locator('#saveState').innerText(),/Saved/);
  await click(p,'How to review');
  assert.ok(await p.locator('#guide').isVisible());
  await p.keyboard.press('Escape');
  assert.equal(await p.locator('#guide').isVisible(),false);
  await click(p,'Lock & reveal v2');
  assert.equal(await p.locator('.analysis').count(),0);
  assert.ok(await p.locator('[role=alert]:visible').count());
  await p.keyboard.press('Space');
  assert.equal(await p.locator('input:checked').count(),1);
  await p.reload();
  assert.equal(await p.locator('input:checked').count(),1);
  const fresh=await pageFor(browser);
  await p.context().close();
  let interim;
  for (let i=0;i<cases.length;i++) {
    const w=[1440,1070,375,820,390,320,1024,1440,390,1280,390,1440][i];
    await fresh.setViewportSize({width:w,height:900});
    await currentEvidence(fresh,i);
    console.log('Source checked',cases[i].id);
    if (i===9) {
      await fresh.locator('#incomplete').check();
      await click(fresh,'Lock & reveal v2');
      assert.equal(await fresh.locator('.analysis').count(),0);
      await fresh.locator('#why').fill('Synthetic test only, unavailable.');
    } else await filledFirst(fresh);
    if (i===4) {
      interim=await download(fresh);
      assert.equal(interim.records.length,5);
      assert.equal(interim.records.at(-1).run_id,null);
      assert.equal(interim.records.at(-1).final,null);
      for(const unseen of cases.slice(i)) assert.equal(JSON.stringify(interim).includes(unseen.run.run_id),false);
      await fresh.reload();
      assert.equal(await fresh.locator('#reason').inputValue(),syntheticText);
    }
    await reveal(fresh,i);
    if(i===6) {
      await fresh.reload();
      assert.equal(await fresh.locator('.analysis').count(),1);
      await click(fresh,'Review log');
      await click(fresh,'Case 1 of 10 · 21 Aug 2026');
      assert.equal(await fresh.locator('form').count(),0);
      assert.ok((await fresh.locator('main').innerText()).includes('Exercise only. Final view for D1.'));
      await click(fresh,'Back to review log');
      await click(fresh,'Return to current case');
    }
    await finish(fresh,i);
  }
  await layout(fresh);
  await fresh.reload();
  const text=await fresh.locator('main').innerText();
  for(const snippet of ['Exercise complete','8 of 10 complete','2 incomplete','1 changed','1 partial','7 marked helpful','DEBRIEF.md'])
    assert.ok(text.includes(snippet),snippet);
  const final=await download(fresh);
  assert.equal(final.records.length,12);
  assert.deepEqual(final.records.map(r=>r.run_id),cases.map(item=>item.run.run_id));
  assert.ok(final.records.every(r=>r.stage==='locked'));
  assert.equal(final.records[10].run_id,data.correction.run.supersedes_run_id);
  assert.equal(final.records[7].final.agreement,'Disagree');
  assert.equal(final.records[8].final.incomplete,true);
  assert.equal(final.records[9].first.incomplete,true);
  await fresh.context().close();
  const malformed=await pageFor(browser);
  assert.match(await uploadBackup(malformed,'{"records":['),/Could not restore/);
  await currentEvidence(malformed,0);
  await malformed.context().close();
  for (const invalid of [
    p=>p.records.reverse(),p=>p.records[0].first.decision='Unrecognised',
    p=>p.records[1].run_id='bad',p=>p.packet_sha256='bad',
    p=>p.records[2].first.reason=[],p=>p.records[3].final.feedback='',
    p=>p.records.at(-1).final={rogue:true},p=>p.extra=true,
  ]) {
    const attempt=structuredClone(interim);
    invalid(attempt);
    const q=await pageFor(browser);
    assert.match(await uploadBackup(q,attempt),/Could not restore/);
    await currentEvidence(q,0);
    await q.context().close();
  }
  for(const backup of [interim,final]){
    const q=await pageFor(browser,390);
    assert.match(await uploadBackup(q,backup),/Restored a backup/);
    assert.deepEqual(await download(q),backup);
    await click(q,'Restore JSON');
    assert.match(await q.locator('#notice').innerText(),/already contains work/);
    await q.reload();
    assert.deepEqual(await download(q),backup);
    await q.context().close();
  }
  const a=await pageFor(browser), b=await pageFor(browser,1024,a.context());
  await a.locator('#reason').fill('Tab A');
  await b.locator('#warning').waitFor({state:'visible'});
  await b.locator('#reason').fill('Tab B');
  assert.equal((await download(b)).records[0].first.reason,'Tab B');
  assert.equal((await download(a)).records[0].first.reason,'Tab A');
  await a.context().close();
  console.log('12 releases, outcomes, unavailable states, ordering, source and result parity, log, draft, restore, cross-tab protection and 9 invalid backups checked');
}
async function blocked(browser) {
  const p=await pageFor(browser,390);
  assert.equal(await p.locator('#saveState').innerText(),'Session only');
  assert.ok(await p.locator('#warning').isVisible());
  await filledFirst(p);
  await reveal(p,0);
  const draft=await download(p);
  await p.context().close();
  const q=await pageFor(browser,390);
  assert.match(await uploadBackup(q,draft),/Restored a backup/);
  assert.deepEqual(await download(q),draft);
  await finish(q,0);
  await currentEvidence(q,1);
  await q.context().close();
  console.log('No storage, session-only warning, local draft export and restore checked');
}
async function run(test, flags) {
  const browser = await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking',...flags]});
  try {
    console.log('Chrome',browser.version(),test.name);
    await test(browser);
    assert.deepEqual(issues,[]);
  } finally {
    await browser.close();
  }
}

(async () => {
  console.log('Worksheet SHA-256',createHash('sha256').update(html).digest('hex'));
  await run(exercise,[]);
  await run(blocked,['--disable-local-storage']);
  console.log('No page errors, console errors, warnings or external requests.');
})().catch(error => {
  console.error(error.message.slice(0,450));
  process.exitCode=1;
});
