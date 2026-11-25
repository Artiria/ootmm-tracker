// Run: node tests/frontend.cjs. Executes production functions, without a DOM package.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const page = fs.readFileSync(path.join(__dirname, '..', 'overlay.html'), 'utf8');
for (const script of page.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)) {
  new vm.Script(script[1], {filename:'overlay.html'});
}
const segment = (start, end) => page.slice(page.indexOf(start), page.indexOf(end, page.indexOf(start)));
let box = {value:'Keep this note',disabled:false,blur(){}}, error = {textContent:'',hidden:true};
const ctx = vm.createContext({console, $: id => id === 'note-error' ? error : box,
  currentPlace: () => ({game:'oot',scene:'KOKIRI_FOREST',room:0}), tick:async()=>{},
  esc:String, keepGame:()=>true, entMatch:()=>true, showPending:true});
vm.runInContext('let notePosting = false;'+segment('function noteError(', 'function notePlace('),ctx);
vm.runInContext(segment('async function postNote(', 'function renderNotes('),ctx);
vm.runInContext(segment('function renderEntrances(', '/* The hints panel:'),ctx);
vm.runInContext(segment('function trapStats(', 'function render(s)'),ctx);
const tiles = s => JSON.parse(JSON.stringify(vm.runInContext('trapStats(st)', Object.assign(ctx, {st: s}))));
const log = {sent:[{world:1,name:'A',kind:'Ice Trap',n:10}],
             received:[{world:1,name:'A',kind:'Ice Trap',n:6},{world:3,name:null,kind:'Rupoor',n:1}], mine:{'Ice Trap':5}};
const rom = {in_seed:4, mine:{'Ice Trap':2}, sent:[{world:2,kind:'Ice Trap',n:1}]};
assert.deepEqual(tiles({multiworld:true, traps:{rom, log}}).map(t => [t.label, t.value]),
                 [['traps sent','10'],['traps received','7']]);
assert.equal(tiles({multiworld:true, traps:{rom, log}})[1].title, 'A (world 1): 6 Ice Trap\nworld 3: 1 Rupoor');
assert.deepEqual(tiles({multiworld:true, traps:{rom, log:null}}).map(t => [t.label, t.value]),
                 [['traps sent','1'],['traps found','2']]);
assert.deepEqual(tiles({multiworld:false, traps:{rom, log:null}}).map(t => [t.label, t.value]),
                 [['traps found','2']]);
assert.deepEqual(tiles({multiworld:false, traps:{rom:{in_seed:0, mine:{}, sent:[]}, log:null}}), []);
assert.deepEqual(tiles({}), []);
vm.runInContext(segment('const SMALL_WORDS', 'function renderRegions('), ctx);
vm.runInContext(segment('function pct(a, b)', '\n'), ctx);
vm.runInContext(segment('function world(n) {', '/* Souls (soul shuffle). There are'), ctx);
Object.assign(ctx, {showGot: true, GAMEF: null});
const run = (expr, vars) => vm.runInContext(expr, Object.assign(ctx, vars));
const fd = [{item:'Hookshot', check:"Mido's House", game:'oot', from:2, from_name:'KOKO'},
            {item:'Ice Trap', check:null, game:'oot', from:3, from_name:null},
            {item:'Bow', check:'Kokiri Sword Chest', game:'oot', world:2}];
let html = run('renderFeed(fd)', {fd});
assert.match(html, /Hookshot<\/span> <span class="world">from KOKO<\/span>\s*<span class="from">← Mido's House/);
assert.match(html, /Ice Trap<\/span> <span class="world">from world 3<\/span>\s*<\/li>/);
assert.match(html, /Bow<\/span> <span class="world">world 2<\/span>\s*<span class="from">← Kokiri Sword Chest/);
ctx.showGot = false;
html = run('renderFeed(fd)', {fd});
assert.match(html, /Mido's House<\/span> <span class="world">from KOKO<\/span>/);
assert.ok(!html.includes('Hookshot'));
ctx.showGot = true;
const pa = [{world:2, name:'KOKO', done:3, unknown:1,
             regions:[{game:'oot', scene:'KOKIRI_FOREST', done:2, total:4}, {game:'mm', scene:'CLOCK_TOWN', done:1, total:null}],
             recent:[{game:'oot', check:"Mido's House", item:'Hookshot', to:1}, {game:'mm', check:null, item:'Bow', to:null},
                     {game:'oot', check:'Tree', item:'Rupoor', to:3}]}];
html = run('renderPartner(pa, 1, 100)', {pa});
assert.match(html, /KOKO <span class="world">world 2<\/span><\/div><div class="num">3 \/ 100</);
assert.match(html, /Hookshot<\/span> <span class="world">for you<\/span> <span class="from">← Mido's House/);
assert.match(html, /Bow<\/span><\/li>/);
assert.match(html, /Rupoor<\/span> <span class="world">world 3<\/span>/);
assert.match(html, /Kokiri Forest<\/div><div class="num">2 \/ 4</);
assert.match(html, /Clock Town<\/div><div class="num">1<\/div><\/div>/);
assert.equal((html.match(/class="meter/g) || []).length, 2);
assert.match(html, /1 of their checks are not in this seed's tables/);
ctx.keepGame = g => g === 'mm';
html = run('renderPartner(pa, 1, 40)', {pa});
assert.match(html, /<div class="num">1 \/ 40</);
assert.ok(!html.includes('Hookshot') && !html.includes('Kokiri Forest'));
ctx.keepGame = () => true;
(async () => {
  ctx.fetch = async () => {throw new Error('offline')};
  await vm.runInContext('postNote(true)',ctx);
  assert.equal(box.value,'Keep this note'); assert.equal(box.disabled,false); assert.equal(error.hidden,false);
  ctx.fetch = async () => ({ok:true,json:async()=>({ok:false,error:'Disk full'})});
  await vm.runInContext('postNote(true)',ctx);
  assert.equal(box.value,'Keep this note'); assert.equal(error.textContent,'Disk full');
  let resolve, requests = 0;
  ctx.fetch = () => {requests++; return new Promise(r=>{resolve=r})};
  const pending = vm.runInContext('postNote(true)',ctx);
  await vm.runInContext('postNote(true)',ctx);
  assert.equal(requests,1); assert.equal(box.value,'Keep this note');
  resolve({ok:true,json:async()=>({ok:true})}); await pending;
  assert.equal(box.value,''); assert.equal(box.disabled,false); assert.equal(error.hidden,true);
  const entries=Array.from({length:41},(_,i)=>({game:'oot',src:i,from_area:String(i),to_area:String(i+100),sure:true}));
  ctx.en={all:entries,found:entries};
  assert.equal((vm.runInContext('renderEntrances(en)',ctx).match(/class="todo"/g)||[]).length,0);
  console.log('PASS: network and disk failures retain text; successful save clears it; duplicate submit blocked; 41 visits remain visited');
})().catch(e=>{console.error(e);process.exitCode=1});
