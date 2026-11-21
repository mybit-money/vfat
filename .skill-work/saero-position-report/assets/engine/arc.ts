import {readFileSync,writeFileSync,existsSync} from 'node:fs';import {createHash} from 'node:crypto';import {toHex,encodeFunctionData,decodeFunctionResult,toEventSelector,parseAbi} from 'viem';
import {ROOT,abi,initial,L,M,save,dec,json} from './collect.ts';
export async function arcRpc(method,params){
 const path=new URL('cache/rpc/arc-'+createHash('sha256').update(JSON.stringify({method,params})).digest('hex')+'.json',ROOT);const cacheable=!params.includes('latest');if(cacheable&&existsSync(path))return JSON.parse(readFileSync(path,'utf8')).result;
 for(let attempt=0;attempt<7;attempt++){
 await new Promise(r=>setTimeout(r,350));
 try{const r=await fetch(process.env.ARC_RPC_URL||'https://rpc.quicknode.mainnet.arc.io',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',id:1,method,params}),signal:AbortSignal.timeout(30000)});if(r.status===429&&attempt<6){await new Promise(r=>setTimeout(r,1500*(attempt+1)));continue;}if(!r.ok)throw Error('Arc HTTP '+r.status+': '+(await r.text()).slice(0,300));const j=await r.json();if(j.error)throw Error(JSON.stringify(j.error));if(cacheable)writeFileSync(path,JSON.stringify({method,params,result:j.result}));return j.result;}catch(e){if(/range|too large|blocks|pruned/i.test(String(e))||attempt===6)throw e;await new Promise(r=>setTimeout(r,1000*(attempt+1)));}
 }
}
export async function arcRead(address,a,functionName,args=[],block=BigInt(json('cache/arc-pin.json').number)){return decodeFunctionResult({abi:a,functionName,data:await arcRpc('eth_call',[{to:address,data:encodeFunctionData({abi:a,functionName,args})},toHex(block)])});}
async function blockAt(ts,upper){let lo=0n,hi=upper;while(lo<hi){let mid=(lo+hi+1n)/2n;const b=await arcRpc('eth_getBlockByNumber',[toHex(mid),false]);if(Number(BigInt(b.timestamp))<=ts)lo=mid;else hi=mid-1n;}return lo;}
async function arcLogs(address,topics,from,to){
 const out=[];const ranges=[];for(let f=from;f<=to;f+=5000n)ranges.push([f,f+4999n<to?f+4999n:to]);
 for(let i=0;i<ranges.length;i+=6){await Promise.all(ranges.slice(i,i+6).map(async([f,t])=>{try{out.push(...await arcRpc('eth_getLogs',[{address,topics,fromBlock:toHex(f),toBlock:toHex(t)}]));}catch(e){console.log('failed log range',String(f),String(t),String(t-f),address);throw e;}}));if(i%60===0)console.log('arc logs',i,'/',ranges.length);}
 return out.sort((a,b)=>Number(BigInt(a.blockNumber)-BigInt(b.blockNumber))||Number(BigInt(a.logIndex)-BigInt(b.logIndex)));
}
if(process.argv[1]?.endsWith('arc.ts')){
 if(Number(BigInt(await arcRpc('eth_chainId',[])))!==5042)throw Error('ARC_RPC_URL is not Arc (5042)');
 const latest=await arcRpc('eth_getBlockByNumber',['latest',false]);const pin=await blockAt(initial.timestamp,BigInt(latest.number));const block=await arcRpc('eth_getBlockByNumber',[toHex(pin),false]);save('cache/arc-pin.json',block);
 const from=await blockAt(Math.floor(Date.parse('2026-10-22T00:00:00Z')/1000),pin);const ids=initial.positions.map(p=>toHex(BigInt(p.id),{size:32}));
 const leaf=(await arcLogs(L,[null,ids],from,pin)).map(x=>dec(abi(L),x));save('cache/arc-leaf.json',leaf);console.log('arc leaf',leaf.length,'range',String(from),String(pin));
 const gaugeAbi=parseAbi(['function votingRewardsManager() view returns (address)']);const historicGauges=[...new Set(leaf.filter(x=>x.eventName==='GaugesAllocated').flatMap(x=>x.args._allocations.map(g=>g.gauge)))];const historicManagers=[];for(const gauge of historicGauges)historicManagers.push(await arcRead(gauge,gaugeAbi,'votingRewardsManager'));
 const managers=[...new Set([...leaf.filter(x=>/Claim/.test(x.eventName)).map(x=>x.args._votingRewardsManager).filter(Boolean),...historicManagers])];const topic=(name)=>toEventSelector(abi(M).find(x=>x.type==='event'&&x.name===name));
 for(const manager of managers){const payouts=(await arcLogs(manager,[[topic('ClaimFees'),topic('ClaimIncentives')],ids],from,pin)).map(x=>dec(abi(M),x));save('cache/arc-payouts-'+manager.toLowerCase()+'.json',payouts);console.log('arc manager',manager,payouts.length);}
 const txs=[...new Set(leaf.map(x=>x.transactionHash))];for(let i=0;i<txs.length;i+=5)await Promise.all(txs.slice(i,i+5).map(async tx=>save('cache/arc-receipt-'+tx+'.json',await arcRpc('eth_getTransactionReceipt',[tx]))));
 const ga=parseAbi(['function votingRewardsManager() view returns (address)']);const pending=[];
 for(const p of initial.positions){const current=await arcRead(L,abi(L),'allocatedGauges',[BigInt(p.id)]);const historical=leaf.filter(x=>x.eventName==='GaugesAllocated'&&String(x.args._tokenId)===String(p.id)).flatMap(x=>x.args._allocations.map(g=>g.gauge));const gauges=[...new Set([...current,...historical])];for(const gauge of gauges){const manager=await arcRead(gauge,ga,'votingRewardsManager');const fees=await arcRead(manager,abi(M),'earnedFees',[BigInt(p.id),100000n]);const token0=await arcRead(manager,abi(M),'token0');const token1=await arcRead(manager,abi(M),'token1');const count=await arcRead(manager,abi(M),'incentiveCount');const incentives=[];for(let i=1n;i<=count;i++){const info=await arcRead(manager,abi(M),'incentive',[i]);const amount=await arcRead(manager,abi(M),'earnedIncentives',[BigInt(p.id),i,100000n]);incentives.push({programId:String(i),info,amount});}pending.push({tokenId:p.id,gauge,manager,token0,token1,fees,incentives});}}
 save('cache/arc-pending.json',pending);console.log('arc pending',JSON.stringify(pending,(_,v)=>typeof v==='bigint'?String(v):v));
}
