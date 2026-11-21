import {test} from 'node:test';import assert from 'node:assert/strict';import {mkdtempSync,mkdirSync,writeFileSync,readFileSync,existsSync,rmSync} from 'node:fs';import {tmpdir} from 'node:os';import {join} from 'node:path';
import * as update from './update.ts';
test('new update preserves the previous snapshot and never imports stale derived data',()=>{
 assert.equal(typeof update.prepareUpdate,'function');
 const root=mkdtempSync(join(tmpdir(),'saero-skill-'));
 try{const engine=join(root,'engine'),seed=join(root,'old');mkdirSync(join(engine,'cache'),{recursive:true});writeFileSync(join(engine,'run.ts'),'// engine');mkdirSync(join(seed,'cache','rpc'),{recursive:true});mkdirSync(join(seed,'output'),{recursive:true});writeFileSync(join(seed,'cache','initial.json'),'old pin');writeFileSync(join(seed,'cache','rpc','immutable.json'),'{"result":1}');writeFileSync(join(seed,'cache','pending.json'),'old rewards');writeFileSync(join(seed,'output','report.json'),JSON.stringify({wallet:update.WALLET,snapshot:{at:'2026-10-30T16:50:15Z'},positions:[]}));
 const options={engineDirectory:engine,seedDirectory:seed,outputRoot:join(root,'updates'),now:new Date('2026-10-31T12:00:00Z')};const a=update.prepareUpdate(options),b=update.prepareUpdate(options);
 assert.notEqual(a.directory,b.directory);assert.equal(readFileSync(join(seed,'cache','initial.json'),'utf8'),'old pin');assert(existsSync(join(a.directory,'cache','rpc','immutable.json')));assert(!existsSync(join(a.directory,'cache','initial.json')));assert(!existsSync(join(a.directory,'cache','pending.json')));assert(!existsSync(join(a.directory,'output','report.json')));assert(existsSync(join(a.directory,'baseline-report.json')));assert(!existsSync(join(options.outputRoot,'latest.json')));
 }finally{rmSync(root,{recursive:true,force:true});}
});
test('comparison includes new and removed NFTs without assuming six positions',()=>{
 assert.equal(typeof update.compareReports,'function');
 const a={wallet:update.WALLET,totalClaimedUsd:10,portfolioAprPct:20,positions:[{tokenId:'4932'},{tokenId:'4961'}]};const b={wallet:update.WALLET,totalClaimedUsd:14,portfolioAprPct:18,positions:[{tokenId:'4932'},{tokenId:'99999'}]};
 assert.deepEqual(update.compareReports(a,b),{added:['99999'],removed:['4961'],claimedUsdChange:null,aprPercentagePointChange:null,samePositionSet:false});
});
test('resuming an older snapshot cannot replace a more recent successful report',()=>{
 assert.equal(typeof update.completeUpdate,'function');const root=mkdtempSync(join(tmpdir(),'saero-skill-'));
 try{const directory=join(root,'older');mkdirSync(join(directory,'output'),{recursive:true});const latest={status:'complete',directory:'newer',snapshot:{at:'2026-11-02T00:00:00Z'}};writeFileSync(join(root,'latest.json'),JSON.stringify(latest));writeFileSync(join(directory,'update-manifest.json'),JSON.stringify({outputRoot:root,directory,wallet:update.WALLET,status:'prepared'}));writeFileSync(join(directory,'output','report.json'),JSON.stringify({wallet:update.WALLET,warnings:[],errors:[],totalClaimedUsd:1,snapshot:{at:'2026-11-01T00:00:00Z'},positions:[]}));writeFileSync(join(directory,'output','verification.json'),JSON.stringify({status:'passed'}));assert.throws(()=>update.completeUpdate(directory),/snapshot|newer|older/i);assert.deepEqual(JSON.parse(readFileSync(join(root,'latest.json'),'utf8')),latest);
 }finally{rmSync(root,{recursive:true,force:true});}
});
