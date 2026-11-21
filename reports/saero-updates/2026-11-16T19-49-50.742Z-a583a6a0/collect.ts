import {readFileSync,writeFileSync,existsSync,mkdirSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {decodeEventLog,toEventSelector,toHex,encodeFunctionData,decodeFunctionResult,parseAbi} from 'viem';
export const ROOT=new URL('./',import.meta.url);
export const E='0xbf7977e1521e9a3032bf7243ee4712f311f13915',V='0x49d7d4f17ec56ef8fa04e464af5d1a4942cc31e6',L='0x382409fad8503fbcdbb27a4211551fa03e884078',M='0x8542444bb2e15e8a3564a1a0b7bd615c69ea2429';
export const WALLET='0x330d2a845d2df4e329034d72719c7c53f9c1f87a';
export const json=(name)=>JSON.parse(readFileSync(new URL(name,ROOT),'utf8'));
export const save=(name,value)=>writeFileSync(new URL(name,ROOT),JSON.stringify(value,(_,v)=>typeof v==='bigint'?v.toString():v,2));
export const abi=(a)=>json('cache/'+a.toLowerCase()+'.abi.json');
export const initial=json('cache/initial.json');export const end=BigInt(initial.blockNumber),start=52688150n;
mkdirSync(new URL('./cache/rpc/',ROOT),{recursive:true});mkdirSync(new URL('./output/',ROOT),{recursive:true});
export async function rpc(method:string,params:any[],cache=true){
 const key=createHash('sha256').update(JSON.stringify({method,params})).digest('hex');const path=new URL('cache/rpc/'+key+'.json',ROOT);
 if(cache&&existsSync(path)){const cached=JSON.parse(readFileSync(path,'utf8'));if(cached.error)throw Error(JSON.stringify(cached.error));return cached.result;}
 for(let i=0;i<4;i++){
  try{const response=await fetch(process.env.BASE_RPC_URL||'https://base-rpc.publicnode.com',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',id:1,method,params}),signal:AbortSignal.timeout(30000)});if(response.status===429&&i<3){await response.text();await new Promise(r=>setTimeout(r,15000*(i+1)));continue;}if(!response.ok)throw Error(`RPC HTTP ${response.status}: ${(await response.text()).slice(0,200)}`);const r=await response.json();if(r.error){if(cache&&r.error.code===3)writeFileSync(path,JSON.stringify({method,params,error:r.error}));throw Error(JSON.stringify(r.error));}if(r.result===undefined)throw Error('Missing RPC result');if(cache)writeFileSync(path,JSON.stringify({method,params,result:r.result}));return r.result;}catch(e){if(i===3||/execution reverted/.test(String(e)))throw e;await new Promise(r=>setTimeout(r,500*(i+1)));}
 }
}
export async function read(address:string,a:any[],functionName:string,args:any[]=[],block=end){const data=encodeFunctionData({abi:a,functionName,args});return decodeFunctionResult({abi:a,functionName,data:await rpc('eth_call',[{to:address,data},toHex(block)])});}
export async function logs(address:string|string[]|undefined,topics:any[],from=start,to=end){
 const ranges=[];for(let f=from;f<=to;f+=40000n)ranges.push([f,f+39999n<to?f+39999n:to]);const out=[];
 for(let i=0;i<ranges.length;i+=3){await Promise.all(ranges.slice(i,i+3).map(async([f,t])=>{const filter:any={fromBlock:toHex(f),toBlock:toHex(t),topics};if(address)filter.address=address;const result=await rpc('eth_getLogs',[filter]);out.push(...result)}));}
 return out.sort((a,b)=>Number(BigInt(a.blockNumber)-BigInt(b.blockNumber))||Number(BigInt(a.logIndex)-BigInt(b.logIndex)));
}
export const dec=(a,log)=>{try{return {...log,...decodeEventLog({abi:a,topics:log.topics,data:log.data})}}catch{return {...log,eventName:'UNKNOWN',args:{}}}};
export const time=async(block)=>Number(BigInt((await rpc('eth_getBlockByNumber',[block,false])).timestamp));
if(process.argv[1]?.endsWith('collect.ts')){
 const ids=initial.positions.map(p=>toHex(BigInt(p.id),{size:32}));
 const ea=abi(E),va=abi(V),la=abi(L),ma=abi(M);const topic=(a,name)=>toEventSelector(a.find(x=>x.type==='event'&&x.name===name));
 const jobs=[
  ['deposits',E,[topic(ea,'Deposit'),null,ids],ea],['withdraws',E,[topic(ea,'Withdraw'),null,ids],ea],['transfers',E,[topic(ea,'Transfer'),null,null,ids],ea],['rebalances',E,[topic(ea,'Rebalance')],ea],['voter',V,[null,ids],va],['leaf',L,[null,ids],la]
 ];
 const data={};for(const [name,address,topics,a] of jobs){const result=(await logs(address,topics)).map(l=>dec(a,l));data[name]=result;save('cache/'+name+'.json',result);console.log(name,result.length)}
 const selectedIds=new Set(initial.positions.map(p=>String(p.id)));const relevant=[...data.deposits,...data.withdraws,...data.transfers,...data.voter,...data.leaf,...data.rebalances.filter(r=>[...r.args.sources,...r.args.destinations].some(d=>selectedIds.has(String(d.tokenId))))];const times={};const missing=[];for(const log of relevant){if(log.blockTimestamp)times[log.blockNumber]=Number(BigInt(log.blockTimestamp));else missing.push(log.blockNumber);}const blocks=[...new Set(missing)];for(let i=0;i<blocks.length;i+=8)await Promise.all(blocks.slice(i,i+8).map(async b=>times[b]=await time(b)));save('cache/block-times.json',times);
 const txs=[...new Set([...data.voter,...data.leaf,...data.deposits,...data.withdraws,...data.transfers].map(x=>x.transactionHash))];
 for(let i=0;i<txs.length;i+=5)await Promise.all(txs.slice(i,i+5).map(async tx=>{const receipt=await rpc('eth_getTransactionReceipt',[tx]);save('cache/receipt-'+tx+'.json',receipt)}));console.log('receipts',txs.length);
 const gauges=[...new Set(data.voter.filter(x=>x.eventName==='GaugesAllocated'&&String(x.args._chainId)==='8453').flatMap(x=>x.args._gauges.map(g=>g.gauge)))];
 const {makeGaugeResolver}=await import('./gauge-resolution.ts');const managerForGauge=makeGaugeResolver({read,abi,L,end,rpc,json,save});const allocatedManagers=[];for(const gauge of gauges){const manager=await managerForGauge(gauge);if(manager)allocatedManagers.push(manager);}
 const managers=[...new Set([...data.leaf.filter(x=>/Claim/.test(x.eventName)).map(x=>x.args._votingRewardsManager).filter(Boolean),...allocatedManagers])];
 for(const manager of managers){const payouts=(await logs(manager,[[topic(ma,'ClaimFees'),topic(ma,'ClaimIncentives')],ids])).map(x=>dec(ma,x));save('cache/payouts-'+manager.toLowerCase()+'.json',payouts);console.log('manager',manager,'payout logs',payouts.length);}
 save('cache/managers.json',managers);
 console.log('collection complete',new Date(initial.timestamp*1000).toISOString());
}
