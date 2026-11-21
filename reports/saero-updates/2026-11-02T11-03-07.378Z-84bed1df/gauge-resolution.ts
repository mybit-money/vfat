import {parseAbi,toHex} from 'viem';
export function makeGaugeResolver({read,abi,L,end,rpc,json,save}){const ga=parseAbi(['function votingRewardsManager() view returns (address)']);const excluded=[];
return async function managerForGauge(gauge:string){
 const code=await rpc('eth_getCode',[gauge,toHex(end)]);if(code&&code!=='0x')return await read(gauge,ga,'votingRewardsManager');
 const allocations=json('cache/leaf.json').filter(l=>l.eventName==='GaugesAllocated'&&l.args._allocations.some(g=>g.gauge.toLowerCase()===gauge.toLowerCase()));
 const current=await read(L,abi(L),'gaugeStates',[gauge]);if(current[3]||current[4])throw Error('Registered gauge has no bytecode '+gauge);
 for(const event of allocations){const historicalCode=await rpc('eth_getCode',[gauge,event.blockNumber]);const state=await read(L,abi(L),'gaugeStates',[gauge],BigInt(event.blockNumber));if(historicalCode!=='0x'||state[3]||state[4])throw Error('Historical gauge needs manual manager resolution '+gauge);const amount=await read(L,abi(L),'allocations',[BigInt(event.args._tokenId),gauge]);if(amount!==0n)throw Error('Active gauge has no bytecode '+gauge);}
 if(!allocations.length)throw Error('No historical proof for missing gauge '+gauge);
 excluded.push({chainId:8453,gauge,reason:'Allocation log names an address with no bytecode, no registration or activation at allocation blocks or snapshot, and zero current allocation. It has no executable rewards manager; actual claims remain sourced from all LeafVoter claim events.',allocationBlocks:allocations.map(a=>a.blockNumber),tokenIds:[...new Set(allocations.map(a=>a.args._tokenId))]});save('cache/non-executable-allocation-targets.json',excluded);console.log('Verified non-executable historical allocation target',gauge);return null;
}
}
