import assert from 'node:assert/strict';import {readdirSync} from 'node:fs';
import {json,save,ROOT,initial,L} from './collect.ts';import {extraChains} from './cross-chains.ts';
const payouts=json('output/payouts.json'),voter=json('cache/voter.json');
for(const c of extraChains){const coverage=json(`cache/chain-${c.id}-coverage.json`),pending=json(`cache/chain-${c.id}-pending.json`),leaf=json(`cache/chain-${c.id}-leaf.json`),pin=json(`cache/chain-${c.id}-pin.json`);
 assert.equal(Number(BigInt(pin.timestamp))<=initial.timestamp,true);assert(initial.timestamp-Number(BigInt(pin.timestamp))<=5);
 const rows=readdirSync(new URL('cache/rpc/',ROOT)).filter(f=>f.startsWith(`chain-${c.id}-`)).map(f=>json('cache/rpc/'+f)).filter(r=>r.method==='eth_getLogs'&&r.result);
 function covered(address:string,from:bigint,to:bigint){const spans=rows.filter(r=>r.params[0].address.toLowerCase()===address.toLowerCase()).map(r=>[BigInt(r.params[0].fromBlock),BigInt(r.params[0].toBlock)]).sort((a,b)=>Number(a[0]-b[0]));let cursor=from;for(const [a,b] of spans){if(b<cursor)continue;if(a>cursor)break;cursor=b+1n;if(cursor>to)return;}assert.fail(`Coverage gap ${c.id}:${address} at ${cursor}`);}
 covered(L,BigInt(coverage.leafFrom),BigInt(pin.number));for(const m of coverage.managers)covered(m.manager,BigInt(m.fromBlock),BigInt(pin.number));
 for(const row of pending)assert(coverage.managers.some(m=>m.manager.toLowerCase()===row.manager.toLowerCase()),'Uncovered pending manager');
 for(const p of initial.positions){const dispatch=voter.filter(e=>e.eventName==='RewardsClaimDispatched'&&e.args._tokenId===p.id&&Number(e.args._chainId)===c.id);const succeeded=new Set(leaf.filter(e=>/ClaimSucceeded/.test(e.eventName)&&String(e.args._tokenId)===p.id).map(e=>e.transactionHash));assert(succeeded.size>=dispatch.length,`Unmatched dispatch ${c.id}:${p.id}`);}
 assert(!leaf.some(e=>/ClaimFailed/.test(e.eventName)),'Failed claims need investigation');
 assert(payouts.filter(p=>p.chainId===c.id).every(p=>p.usd!==null&&p.transferEvidence.kind!=='unverified'));
 for(const f of readdirSync(new URL('cache/',ROOT)).filter(f=>f.startsWith(`cross-payouts-${c.id}-`)))for(const log of json('cache/'+f))assert(payouts.some(p=>p.chainId===c.id&&p.tx===log.transactionHash&&p.logIndex===Number(BigInt(log.logIndex))),`Raw payout missing from normalized report ${c.id}:${log.transactionHash}:${log.logIndex}`);
 assert(payouts.filter(p=>p.chainId===c.id).every(p=>p.timestamp>=Date.parse('2026-10-22T00:00:00Z')/1000&&p.timestamp<=initial.timestamp));
}
const verification=json('output/verification.json');verification.checks.push('Arbitrum/Robinhood official Leaf deployment addresses, aligned snapshots, continuous Leaf/manager coverage, dispatch execution, all historical/current pending managers');verification.chainIds=[8453,5042,...extraChains.map(c=>c.id)];save('output/verification.json',verification);console.log('Arbitrum and Robinhood coverage verified');
