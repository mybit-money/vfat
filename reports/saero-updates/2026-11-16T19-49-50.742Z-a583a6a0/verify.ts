import assert from 'node:assert/strict';import {readdirSync} from 'node:fs';import {json,save,ROOT,initial,end,start,E,V,L} from './collect.ts';
const r=json('output/report.json'),p=json('output/payouts.json'),h=json('output/capital-history.json');
assert(initial.positions.every(p=>p.owner.toLowerCase()===initial.wallet.toLowerCase()));
assert.equal(r.positions.length,Number(initial.count));assert.equal(new Set(r.positions.map(x=>x.tokenId)).size,Number(initial.count));assert.equal(r.errors.length,0);assert.equal(r.warnings.length,0);assert.notEqual(r.totalClaimedUsd,null);
assert.equal(new Set(p.map(x=>x.chainId+':'+x.tx+':'+x.logIndex)).size,p.length);
assert.equal(new Set(p.filter(x=>x.transferEvidence.kind==='ERC20 Transfer').map(x=>x.chainId+':'+x.tx+':'+x.transferEvidence.logIndex)).size,p.filter(x=>x.transferEvidence.kind==='ERC20 Transfer').length);
assert(p.every(x=>x.usd!==null&&x.transferEvidence.kind!=='unverified'&&x.amount>0&&x.price.usd>0));
for(const position of r.positions){const events=h.filter(x=>x.tokenId===position.tokenId);const raw=events.reduce((s,x)=>s+BigInt(x.delta),0n);assert.equal(raw,BigInt(initial.positions.find(x=>x.id===position.tokenId).staked.amount));const claimed=p.filter(x=>x.tokenId===position.tokenId).reduce((s,x)=>s+x.usd,0);assert(Math.abs(claimed-position.claimedUsd)<1e-8);assert(Math.abs(position.aprPct-100*claimed*365*86400/position.capitalUsdSeconds)<1e-8);}
assert(Math.abs(p.reduce((s,x)=>s+x.usd,0)-r.totalClaimedUsd)<1e-8);
// Prove successful log-query intervals cover the full range without gaps.
const rpcRows=readdirSync(new URL('cache/rpc/',ROOT)).filter(f=>!f.startsWith('chain-')).map(f=>({arc:f.startsWith('arc-'),...json('cache/rpc/'+f)})).filter(x=>x.method==='eth_getLogs');
function coverage(arc,address,from,to){const spans=rpcRows.filter(x=>x.arc===arc&&typeof x.params[0].address==='string'&&x.params[0].address.toLowerCase()===address.toLowerCase()).map(x=>[BigInt(x.params[0].fromBlock),BigInt(x.params[0].toBlock)]).sort((a,b)=>Number(a[0]-b[0]));let cursor=from;for(const [a,b] of spans){if(b<cursor)continue;if(a>cursor)break;cursor=b+1n;if(cursor>to)return;}assert.fail(`Log coverage gap ${arc?'Arc':'Base'} ${address} at ${cursor}`);}
for(const a of [E,V,L,...json('cache/managers.json')])coverage(false,a,start,end);
const arcEnd=BigInt(json('cache/arc-pin.json').number);const arcSpans=rpcRows.filter(x=>x.arc&&x.params[0].address.toLowerCase()===L.toLowerCase());const arcStart=arcSpans.reduce((a,x)=>BigInt(x.params[0].fromBlock)<a?BigInt(x.params[0].fromBlock):a,arcEnd);coverage(true,L,arcStart,arcEnd);
const arcTimestamp=Number(BigInt(json('cache/arc-pin.json').timestamp));assert(arcTimestamp<=initial.timestamp&&initial.timestamp-arcTimestamp<=5,'Arc snapshot must align with Base');
const dispatches=json('cache/voter.json').filter(x=>x.eventName==='RewardsClaimDispatched');
for(const position of r.positions)for(const chain of [8453,5042]){const expected=dispatches.filter(d=>d.args._tokenId===position.tokenId&&Number(d.args._chainId)===chain).length;const actual=new Set(p.filter(x=>x.tokenId===position.tokenId&&x.chainId===chain).map(x=>x.tx)).size;assert(actual>=expected,`Unmatched dispatched claim for NFT ${position.tokenId} on chain ${chain}`);}
const managerBounds=json('cache/arc-manager-coverage.json');for(const manager of [...new Set(json('cache/arc-pending.json').map(x=>x.manager))]){const bound=managerBounds.find(b=>b.manager.toLowerCase()===manager.toLowerCase());assert(bound,'Missing manager coverage bound');coverage(true,manager,BigInt(bound.fromBlock),arcEnd);}
save('output/verification.json',{verifiedAt:new Date().toISOString(),nftCount:r.positions.length,payoutCount:p.length,totalClaimedUsd:r.totalClaimedUsd,checks:['NFT ownership and unique count','principal reconstructed exactly in base units','unique payout log IDs','one-to-one transfer matching','historical USD price coverage','reward sums and APR formula','continuous Base and Arc log ranges'],status:'passed'});
await import('./verify-cross.ts');
await import('./verify-acquisitions.ts');
console.log(`Verified ${r.positions.length} NFTs, ${p.length} payouts, $${r.totalClaimedUsd.toFixed(6)}, principal histories, APR, unique transfers, and continuous Base/Arc log coverage.`);
