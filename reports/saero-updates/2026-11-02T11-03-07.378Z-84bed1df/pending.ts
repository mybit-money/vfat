import {abi,E,V,L,M,initial,read,save,json,rpc,end} from './collect.ts';
import {parseAbi} from 'viem';
import {makeGaugeResolver} from './gauge-resolution.ts';
const managerForGauge=makeGaugeResolver({read,abi,L,end,rpc,json,save});
const ga=parseAbi(['function votingRewardsManager() view returns (address)','function rewards() view returns (address)','function pool() view returns (address)']);
const result=[];
for(const p of initial.positions){
 const currentGauges=await read(L,abi(L),'allocatedGauges',[BigInt(p.id)]);const historicalGauges=json('cache/voter.json').filter(x=>x.eventName==='GaugesAllocated'&&x.args._tokenId===p.id&&x.args._chainId==='8453').flatMap(x=>x.args._gauges.map(g=>g.gauge));const gauges=[...new Set([...currentGauges,...historicalGauges])];const chains=await read(V,abi(V),'allocationChainIds',[BigInt(p.id)]);const rows=[];
 for(const gauge of gauges){const allocation=await read(L,abi(L),'allocations',[BigInt(p.id),gauge]);const manager=await managerForGauge(gauge);if(!manager)continue;
 const fees=await read(manager,abi(M),'earnedFees',[BigInt(p.id),100000n]);const token0=await read(manager,abi(M),'token0');const token1=await read(manager,abi(M),'token1');const count=await read(manager,abi(M),'incentiveCount');const incentives=[];
 for(let i=1n;i<=count;i++){const info=await read(manager,abi(M),'incentive',[i]);const amount=await read(manager,abi(M),'earnedIncentives',[BigInt(p.id),i,100000n]);incentives.push({programId:String(i),info,amount});}
 rows.push({gauge,allocation,manager,token0,token1,fees,incentives});
 }
 result.push({tokenId:p.id,chains,rows});save('cache/pending.json',result);console.log(p.id,JSON.stringify(result.at(-1),(_,v)=>typeof v==='bigint'?String(v):v));
}
