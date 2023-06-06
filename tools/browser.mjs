/** Drive the actual browser workbench using Chrome DevTools Protocol and a temporary profile. */
import {spawn} from 'node:child_process';
import {mkdtemp, mkdir, readFile, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import assert from 'node:assert/strict';
import {once} from 'node:events';

const [url, output] = process.argv.slice(2);
if (!url?.startsWith('http://127.0.0.1:') || !output) throw new Error('Pass the loopback URL and output directory');
const path = await mkdtemp(join(tmpdir(),'clausewright-chrome-'));
const chrome = spawn(process.env.CHROME || 'google-chrome', [
  '--headless','--disable-gpu','--disable-background-networking','--no-first-run',
  '--remote-debugging-port=0','--user-data-dir=' + path,'about:blank',
], {stdio:['ignore','ignore','pipe']});
let stderr = '';
let launchError;
chrome.stderr.setEncoding('utf8');
chrome.stderr.on('data', chunk => { stderr = (stderr + chunk).slice(-2000); });
const exited = once(chrome,'exit').catch(error => { launchError = error; });

const observations = [];
let socket;
const delay = ms => new Promise(resolve => setTimeout(resolve,ms));
async function until(check, name) {
  for (let attempt = 0; attempt < 200; attempt++) {
    const value = await check();
    if (value) return value;
    await delay(100);
  }
  throw new Error('Timed out: ' + name);
}

try {
  const port = await until(async () => {
    if (launchError || chrome.exitCode !== null || chrome.signalCode) {
      throw new Error('Chrome did not start: ' + (launchError?.message || stderr.trim() || chrome.exitCode));
    }
    try { return (await readFile(join(path,'DevToolsActivePort'),'utf8')).split('\n')[0]; }
    catch (error) { if (error.code !== 'ENOENT') throw error; }
  },'DevTools port');
  const tabs = await (await fetch('http://127.0.0.1:' + port + '/json')).json();
  socket = new WebSocket(tabs.find(tab => tab.type === 'page').webSocketDebuggerUrl);
  await once(socket,'open');
  let serial = 0;
  const callbacks = new Map();
  const uncaught = [];
  socket.addEventListener('message',({data}) => {
    const message = JSON.parse(data);
    const callback = callbacks.get(message.id);
    if (callback) {
      callbacks.delete(message.id);
      if (message.error) callback.reject(Error(message.error.message));
      else callback.resolve(message.result);
    }
    if (message.method === 'Runtime.exceptionThrown') {
      uncaught.push(message.params.exceptionDetails.exception?.description || message.params.exceptionDetails.text);
    }
  });
  function call(method,params={}) {
    const id = ++serial;
    return new Promise((resolve,reject) => {
      callbacks.set(id,{resolve,reject});
      socket.send(JSON.stringify({id,method,params}));
    });
  }
  async function evaluate(expression) {
    const response = await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});
    if (response.exceptionDetails) throw Error(response.exceptionDetails.exception?.description || expression);
    return response.result.value;
  }
  const waitFor = (expression,name) => until(() => evaluate(expression),name);
  const click = selector => evaluate('document.querySelector(' + JSON.stringify(selector) + ').click()');
  const change = (selector,value) => evaluate(
    '(()=>{const e=document.querySelector(' + JSON.stringify(selector) + ');e.value=' + JSON.stringify(value)
    + ';e.dispatchEvent(new Event("input",{bubbles:true}));return true})()');
  await call('Runtime.enable');
  await call('Page.enable');
  await call('Emulation.setDeviceMetricsOverride',{width:1440,height:1020,deviceScaleFactor:1,mobile:false});
  await call('Page.navigate',{url});
  await waitFor('document.querySelector("#status")?.textContent.includes("9 clauses")','starter draft');
  assert.match(await evaluate('document.querySelector("#result").textContent'), /\$1,200\.00/);
  observations.push('Synthetic draft loaded with nine clauses');
  await mkdir(output,{recursive:true});
  const screenshot = await call('Page.captureScreenshot',{format:'png'});
  await writeFile(join(output,'desktop.png'),Buffer.from(screenshot.data,'base64'));
  await click('.intake summary');
  await change('#description','📎 Utilities $93.00.');
  await click('#propose');
  await waitFor('document.querySelector("#proposals button")','description proposal');
  await click('#proposals button');
  await click('#compile');
  await waitFor('!document.querySelector("#compile").disabled','description provenance compile');
  await click('[data-view=lineage]');
  assert.match(await evaluate('document.querySelector("#result").textContent'),
    /Confirmed from description.*Utilities \$93\.00/);
  observations.push('Confirmed intake excerpt is visible in the draft lineage');
  await click('[data-section=terms]');
  await change('[name=utility_cents]','9600');
  assert.equal(await evaluate('document.querySelector("[data-export=pdf]").disabled'),true);
  await click('#compile');
  await waitFor('!document.querySelector("#compile").disabled','changed compile');
  await click('[data-view=redline]');
  assert.match(await evaluate('document.querySelector("#result").textContent'), /\$93\.00.*\$96\.00/);
  observations.push('Term edit invalidates exports and redlines recompilation');
  await click('[data-section=extras]');
  await evaluate('[...document.querySelectorAll("button")].find(e => e.textContent === "Add competing fact").click()');
  await change('[name=proposed]','150000');
  await change('[name=origin]','Independent ledger');
  await click('#compile');
  await waitFor('!document.querySelector("#compile").disabled','conflict compile');
  await click('[data-view=issues]');
  assert.match(await evaluate('document.querySelector("#result").textContent'), /Resolve competing values/);
  await click('[data-view=document]');
  assert.doesNotMatch(await evaluate('document.querySelector("#result").textContent'), /Landlord deposit record/);
  observations.push('Competing deposit removes the clause and surfaces an issue');
  await click('[data-view=lineage]');
  assert.match(await evaluate('document.querySelector("#result").textContent'), /1950\.5/);
  observations.push('Lineage exposes official citation and visible facts');
  const request = await evaluate(`(async()=>{
    const originTest=await fetch('/api/compile',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
    return originTest.status;
  })()`);
  assert.equal(request,403);
  observations.push('Mutation request without workspace token rejected');
  await call('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  assert.equal(await evaluate('document.documentElement.scrollWidth <= innerWidth'),true);
  const mobile = await call('Page.captureScreenshot',{format:'png'});
  await writeFile(join(output,'mobile.png'),Buffer.from(mobile.data,'base64'));
  observations.push('390px mobile viewport has no page overflow');
  await click('#vault');
  await waitFor('document.querySelector("dialog")?.open','vault dialog');
  assert.match(await evaluate('document.querySelector("dialog").textContent'), /Rotate passphrase/);
  const vaultButton = text => evaluate(
    '[...document.querySelectorAll("dialog button")].find(e => e.textContent === ' + JSON.stringify(text) + ').click()');
  const vaultReport = () => 'document.querySelector("dialog [role=status]").textContent';
  const secret = 'synthetic browser smoke secret';
  await change('dialog [name=secret]',secret);
  await vaultButton('Create vault');
  await waitFor(vaultReport() + ' === "Created"','created vault');
  await change('dialog [name=secret]',secret);
  await vaultButton('Save current case');
  const saved = await waitFor(vaultReport() + '.match(/^Revision [a-f0-9]{64}$/)?.[0]','saved revision');
  await change('dialog [name=secret]',secret);
  await vaultButton('Read case');
  await waitFor('document.querySelector("dialog [name=secret]").value === "" && ' + vaultReport() +
    ' === ' + JSON.stringify(saved),'restored revision');
  assert.match(await evaluate('document.querySelector("#status").textContent'),/Draft compiled/);
  observations.push('Encrypted vault created and exact conflict revision restored through the browser');
  const entryValue = (key,value) => change('dialog [name=' + key + ']',value);
  const enterSecret = () => entryValue('secret',secret);
  await click('dialog .dialog-close button');
  await click('[data-section=extras]');
  await evaluate('[...document.querySelectorAll("button")].find(e => e.textContent === "Remove observation").click()');
  await click('#compile');
  await waitFor('!document.querySelector("#compile").disabled','resolve synthetic conflict');
  await click('#vault');
  await click('dialog .acknowledgment summary');
  async function recordFixtureReceipts(timestamp) {
    await enterSecret();
    await vaultButton('Prepare receipt packet');
    await waitFor(vaultReport() + '.includes("Receipt packet prepared for 3 parties")','prepared receipt packet');
    await entryValue('method','synthetic');
    for (const party of ['alex','jordan','sam']) {
      await entryValue('receipt-reference-' + party,'fixture-' + party);
      await entryValue('receipt-time-' + party,timestamp);
    }
    await enterSecret();
    await vaultButton('Save acknowledgments');
    return waitFor(vaultReport() + '.match(/^Revision [a-f0-9]{64} · 3 recorded acknowledgments$/)?.[0]',
      'saved acknowledgments');
  }
  const original = await recordFixtureReceipts('2026-12-15T12:00:00Z');
  await click('dialog .dialog-close button');
  await click('[data-section=terms]');
  await change('[name=notice_channel]','the alternate synthetic message log');
  await click('#compile');
  await waitFor('!document.querySelector("#compile").disabled','compiled amendment');
  await click('#vault');
  await click('dialog .acknowledgment summary');
  await entryValue('effective','2026-12-16');
  await entryValue('changed_terms','Switch the internal notice channel starting December 16.');
  const amended = await recordFixtureReceipts('2026-12-19T12:00:00Z');
  assert.notEqual(original,amended);
  await entryValue('revision',original.split(' ')[1]);
  await enterSecret();
  await vaultButton('Read case');
  await waitFor('document.querySelector("dialog [name=secret]").value === "" && ' + vaultReport() +
    ' === ' + JSON.stringify(original),'restored acknowledged base');
  await click('dialog .dialog-close button');
  await click('[data-view=document]');
  assert.doesNotMatch(await evaluate('document.querySelector("#result").textContent'), /alternate synthetic message log/);
  observations.push('Prepared and recorded a synthetic amendment in the browser, then restored the acknowledged base');
  assert.deepEqual(uncaught,[]);
  const report = {browser:await call('Browser.getVersion'),observations};
  await writeFile(join(output,'browser.json'),JSON.stringify(report,null,2) + '\n');
  console.log(JSON.stringify(report,null,2));
} finally {
  socket?.close();
  chrome.kill('SIGTERM');
  await Promise.race([exited,delay(2000)]);
  await rm(path,{recursive:true,force:true,maxRetries:5,retryDelay:100});
}
