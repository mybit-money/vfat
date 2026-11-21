import {formatUnits} from 'viem';import {capitalAfterChange} from './math.ts';
const SENTINEL=(2n**256n-1n).toString();
const lower=(v:string)=>v.toLowerCase();
export function normalizeSentinelRebalances(events:any[],receiptEvents:any[]){
 const mapped=new Map(),mappings=[];const txs=[...new Set(receiptEvents.filter(e=>e.transactionHash).map(e=>e.transactionHash))];
 for(const tx of txs){const rows=receiptEvents.filter(e=>e.transactionHash===tx).sort((a,b)=>Number(BigInt(a.logIndex)-BigInt(b.logIndex)));let previous=-1;const used=new Set();
  for(const event of rows.filter(e=>e.eventName==='Rebalance')){const index=Number(BigInt(event.logIndex));const destinations=event.args.destinations.map(d=>{if(String(d.tokenId)!==SENTINEL)return {...d};const candidates=rows.filter(m=>m.eventName==='Transfer'&&m.args.tokenId!==undefined&&BigInt(m.args.from)===0n&&lower(m.args.to)===lower(d.recipient)&&Number(BigInt(m.logIndex))>previous&&Number(BigInt(m.logIndex))<index&&!used.has(m.args.tokenId));if(!candidates.length)throw Error('Unresolved sentinel NFT '+tx+':'+event.logIndex);const mint=candidates[0];used.add(mint.args.tokenId);mappings.push({tx,rebalanceLogIndex:index,mintLogIndex:Number(BigInt(mint.logIndex)),tokenId:String(mint.args.tokenId),amount:String(d.amount),recipient:d.recipient});return {...d,tokenId:String(mint.args.tokenId),originalSentinelTokenId:SENTINEL};});mapped.set(tx+':'+index,{...event,args:{...event.args,destinations}});previous=index;}
 }
 return {events:events.map(e=>mapped.get(e.transactionHash+':'+Number(BigInt(e.logIndex)))??e),mappings};
}
export function purchaseEvidence(events:any[],transaction:any,wallet:string,tokenId:string,escrow:string,paymentToken:string):any{
 if(lower(transaction.from)!==lower(wallet)||BigInt(transaction.value)!==0n)throw Error('Purchase must be initiated and paid by the wallet without ambiguous native payment');
 const incoming=events.filter(e=>e.eventName==='Transfer'&&e.args.tokenId!==undefined&&lower(e.args.to)===lower(wallet));
 if(incoming.length!==1||lower(incoming[0].address)!==lower(escrow)||String(incoming[0].args.tokenId)!==tokenId)throw Error('Ambiguous bundled NFT acquisition');
 const payments=events.filter(e=>e.eventName==='Transfer'&&e.args.value!==undefined&&lower(e.args.from)===lower(wallet)&&BigInt(e.args.value)>0n);
 if(!payments.length||payments.some(p=>lower(p.address)!==lower(paymentToken)))throw Error('Unknown or mixed acquisition payment token');
 const refunds=events.filter(e=>e.eventName==='Transfer'&&e.args.value!==undefined&&lower(e.address)===lower(paymentToken)&&lower(e.args.to)===lower(wallet));
 const rawPayment=payments.reduce((s,p)=>s+BigInt(p.args.value),0n)-refunds.reduce((s,p)=>s+BigInt(p.args.value),0n);if(rawPayment<=0n)throw Error('Unexplained nonpositive acquisition cost');
 const nft=incoming[0];return {tokenId,wallet,tx:nft.transactionHash,blockNumber:String(BigInt(nft.blockNumber)),transactionIndex:String(BigInt(nft.transactionIndex)),logIndex:Number(BigInt(nft.logIndex)),paymentToken:lower(paymentToken),rawPayment:String(rawPayment),paymentTransfers:payments.map(p=>({to:p.args.to,rawAmount:String(p.args.value),logIndex:Number(BigInt(p.logIndex))})),refundTransfers:refunds.map(p=>({from:p.args.from,rawAmount:String(p.args.value)})),sellerOrEscrow:nft.args.from};
}
export function payoutAfterAcquisition(log:any,timestamp:number,chainId:number,acquisition:any){
 if(timestamp!==acquisition.timestamp)return timestamp>acquisition.timestamp;
 if(chainId!==8453)throw Error('Cross-chain payout at exact acquisition timestamp requires manual ordering');
 const a=[BigInt(log.blockNumber),BigInt(log.transactionIndex),BigInt(log.logIndex)],b=[BigInt(acquisition.blockNumber),BigInt(acquisition.transactionIndex),BigInt(acquisition.logIndex)];for(let i=0;i<3;i++){if(a[i]!==b[i])return a[i]>b[i];}return false;
}
export function economicCapital(history:any[],acquisition?:any):any[]{
 if(!acquisition)return history.map(h=>({...h,usd:h.capitalUsd}));
 const before=(h:any)=>BigInt(h.blockNumber)<BigInt(acquisition.blockNumber)||(BigInt(h.blockNumber)===BigInt(acquisition.blockNumber)&&Number(h.logIndex)<=Number(acquisition.logIndex));
 let balance=BigInt(acquisition.acquiredPrincipalRaw),capital=acquisition.costUsd;const physicalAtPurchase=history.filter(before).reduce((s,h)=>s+BigInt(h.delta),0n);if(physicalAtPurchase!==balance)throw Error('Acquisition principal does not reconcile to physical NFT history');
 const rows=[{timestamp:acquisition.timestamp,blockNumber:Number(acquisition.blockNumber),logIndex:acquisition.logIndex,event:'Acquisition',tx:acquisition.tx,usd:capital,capitalUsd:capital,balanceAero:formatUnits(balance,18)}];
 for(const h of history.filter(h=>!before(h))){capital=capitalAfterChange(Number(formatUnits(balance,18)),capital,Number(h.deltaAero),h.aeroPrice).capitalUsd;balance+=BigInt(h.delta);rows.push({...h,usd:capital,capitalUsd:capital});}return rows;
}
