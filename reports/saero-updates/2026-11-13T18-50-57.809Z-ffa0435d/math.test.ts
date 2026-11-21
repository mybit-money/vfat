import {test} from 'node:test';
import assert from 'node:assert/strict';
import {metrics,dedupePayouts} from './math.ts';
import * as math from './math.ts';
test('APR integrates capital changes and the actual participation interval',()=>{
 // $100 for one day then $200 for one day; $3 income -> 365% APR, 2% ROI.
 const m=metrics(3,[{timestamp:0,usd:100},{timestamp:86400,usd:200}],0,172800);
 assert.equal(m.averageCapitalUsd,150);assert.equal(m.roiPct,2);assert.equal(m.aprPct,365);
});
test('new positions do not inherit time before their first stake',()=>{
 const m=metrics(1,[{timestamp:86400,usd:100}],0,172800);
 assert.equal(m.days,1);assert.equal(m.aprPct,365);
});
test('unknown prices remain unavailable instead of creating zero-valued income',()=>{
 assert.equal(metrics(null,[{timestamp:0,usd:100}],0,86400).aprPct,null);
 assert.equal(metrics(1,[{timestamp:0,usd:null}],0,86400).aprPct,null);
});
test('same log is counted once but separate transfers in one transaction remain distinct',()=>{
 const rows=[{chainId:8453,tx:'a',logIndex:1,amount:5},{chainId:8453,tx:'a',logIndex:1,amount:5},{chainId:8453,tx:'a',logIndex:2,amount:7}];
 assert.equal(dedupePayouts(rows).length,2);
});
test('withdrawal removes proportional entry cost rather than the sale-date token value',()=>{
 assert.equal(typeof math.capitalAfterChange,'function');
 assert.deepEqual(math.capitalAfterChange(100,200,-50,3),{balance:50,capitalUsd:100});
});
test('top-up adds its own entry value to the remaining capital',()=>{
 assert.equal(typeof math.capitalAfterChange,'function');
 assert.deepEqual(math.capitalAfterChange(100,100,100,2),{balance:200,capitalUsd:300});
});
