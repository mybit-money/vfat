import assert from 'node:assert/strict';import {readFileSync,writeFileSync} from 'node:fs';
import {completeUpdate} from 'file:///C:/Users/petri/.codex/skills/saero-position-report/scripts/update.ts';
const read=(f:string)=>JSON.parse(readFileSync(f,'utf8'));
const r=read('output/report.json'),p=read('output/payouts.json'),four=read('output/four-weeks.json'),manifest=read('update-manifest.json');
const previous=read(manifest.seedDirectory+'/output/payouts.json');const key=(x:any)=>x.chainId+':'+x.tx.toLowerCase()+':'+x.logIndex;
const byKey=new Map(p.map(x=>[key(x),x]));for(const old of previous){const current=byKey.get(key(old));assert(current,'Missing prior payout '+key(old));assert(Math.abs(current.usd-old.usd)<1e-8,'Prior price changed');}
assert.equal(new Set(p.map(key)).size,p.length);assert.equal(p.length,145);assert.equal(r.coveredChains.length,4);assert.equal(read('output/verification.json').status,'passed');assert.equal(r.warnings.length,0);assert.equal(r.errors.length,0);
const native=p.filter(x=>x.transferEvidence.kind==='native ETH after Arbitrum WETH burn');assert.equal(native.length,4);assert.equal(new Set(native.map(x=>x.tx+':'+x.transferEvidence.burnLogIndex)).size,4);assert(native.every(x=>x.chainId===42161&&x.token==='0x82af49447d8a07e3bd95bd0d56f35241523fbab1'));
assert(Math.abs(four.weeks.reduce((s,w)=>s+w.claimedUsd,0)-r.totalClaimedUsd)<1e-8);assert(Math.abs(four.totalEarnedUsd-r.totalClaimedUsd-r.pendingUsd)<1e-8);
const extra={previousPayoutsPreserved:previous.length,newPayoutRows:p.length-previous.length,nativeEthPayouts:native.length,nativeValuationUsd:native.reduce((s,x)=>s+x.usd,0),totalAero:r.positions.reduce((s,x)=>s+Number(x.aero),0),claimedTransactions:new Set(p.map(x=>x.chainId+':'+x.tx)).size,weeks:four.weeks.map(w=>({from:w.fromUtc,to:w.toUtc,claimedUsd:w.claimedUsd,aprPct:w.aprPct})),totalEarnedUsd:four.totalEarnedUsd,totalEarnedAprPct:four.totalEarnedAprPct};
writeFileSync('output/update-audit.json',JSON.stringify(extra,null,2));
const note='\n\nЧетыре выплаты incentives в Arbitrum получены как нативный ETH после сжигания WETH. Сверены точная сумма и sender события burn, wrappedNative менеджера, успешная квитанция и атомарная последовательность withdraw → safeTransferETH → ClaimIncentives в официальном VotingRewardsManager.sol. Call trace публичным RPC недоступен; это подтверждение по квитанции и логике контракта, а не по отдельному trace перевода ETH. Доказательства сохранены в payouts.json (transferEvidence).\n';
for(const name of ['output/report.md','output/four-weeks.md'])writeFileSync(name,readFileSync(name,'utf8')+note);
completeUpdate(manifest.directory);console.log(JSON.stringify(extra,null,2));
