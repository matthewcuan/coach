// Run the production data helpers in a VM without a browser or external dependencies.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const js = fs.readFileSync(path.join(__dirname, 'index.html'), 'utf8').match(/<script>([\s\S]*?)<\/script>/)[1];
new vm.Script(js); // Check syntax of the entire page.
const context = vm.createContext({assert, console, localStorage:{getItem:()=>null}});
vm.runInContext(js.slice(0,js.indexOf('function filtered()'))+
    js.slice(js.indexOf('function localDate('),js.indexOf('function showMatch(')),context);
vm.runInContext(`
const original=clean({id:'m1',date:'2027-01-01T10:00:13Z',hero:'Ana',result:'win',durationSeconds:718.7,complete:true,stats:{deaths:5,healing:12}});
function submitted(before,fields={},stats={}) {
    return clean({...before,date:formDate(before.date),durationSeconds:formValue('durationSeconds',before.durationSeconds),
        ...fields,stats:{...before.stats,...stats}});
}
const edit=editedEntry(submitted(original,{hero:'Mercy',result:'unknown',complete:null},{deaths:null,healing:0}),original,original);
assert.deepEqual(edit.patch,{hero:'Mercy',result:'unknown',complete:null,stats:{deaths:null,healing:0}});
const later=clean({...original,date:'2027-01-01T11:00:01Z',durationSeconds:720,report:'# New report',stats:{deaths:2,healing:20,damage:100}});
const effective=correct(edit,later);
assert.equal(effective.date,later.date);
assert.equal(effective.durationSeconds,720);
assert.equal(effective.report,'# New report');
assert.equal(effective.result,'unknown');
assert.equal(effective.complete,null);
assert.equal(effective.stats.deaths,null);
assert.equal(effective.stats.healing,0);
assert.equal(effective.stats.damage,100);
const restored=validate(JSON.parse(JSON.stringify({version:2,manual:[edit],goals:[]}))).manual[0];
assert.deepEqual(correct(restored,later),effective);
const reverted=editedEntry(submitted(effective,{result:later.result},{deaths:later.stats.deaths}),effective,later,restored);
assert.equal(Object.hasOwn(reverted.patch,'result'),false);
assert.equal(Object.hasOwn(reverted.patch.stats,'deaths'),false);
assert.equal(correct(reverted,later).stats.deaths,2);
assert.equal(correct(reverted,later).hero,'Mercy');
// Unedited case-normalized display values and source precision must not become overrides.
const uncased=clean({...original,hero:'ana'}), display={...uncased,hero:'Ana'};
const unchanged=editedEntry(submitted(display,{map:'Nepal'}),display,uncased);
assert.deepEqual(unchanged.patch,{map:'Nepal'});
assert.equal(unchanged.date,original.date);
assert.equal(unchanged.durationSeconds,original.durationSeconds);
// Unknown date is not invented and existing local manual entries remain full records.
const missing=clean({id:'m2',hero:'Ana'});
assert.deepEqual(editedEntry(submitted(missing,{hero:'Mercy'}),missing,missing).patch,{hero:'Mercy'});
assert.equal(editedEntry(submitted(missing,{hero:'Mercy'}),missing,missing).date,null);
assert.equal(editedEntry(submitted(original,{hero:'Mercy'}),original,null).patch,undefined);
// Version 1 corrections and local entries remain readable; invalid imported goals are rejected.
const old=validate({version:1,manual:[{...original,hero:'Mercy'}],goals:[{id:'a',title:'Goal',target:3,progress:1}]});
assert.equal(old.version,2);assert.equal(correct(old.manual[0],later).hero,'Mercy');
for (const g of [{target:1,progress:5},{target:1,progress:-1},{target:1,progress:0.5},{target:1,progress:'1'},{target:0,progress:0}])
    assert.throws(()=>validate({version:2,manual:[],goals:[{id:'g',title:'Goal',...g}]}));
assert.equal(validate({version:1,manual:[],goals:[{id:'g',title:'Goal',target:1,progress:5}]},true).goals[0].progress,1);
assert.match(markdown('<img src=x onerror="alert(1)">'),/&lt;img/);
console.log('PASS: sparse clear, late updates, round-trip, undo, date precision, legacy backups, invalid goals, and escaping');
`,context);
