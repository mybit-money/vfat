export function dedupePayouts<T extends {chainId:number;tx:string;logIndex:number}>(rows:T[]):T[]{
 return [...new Map(rows.map(r=>[`${r.chainId}:${r.tx.toLowerCase()}:${r.logIndex}`,r])).values()];
}
export function capitalAfterChange(balance:number,capitalUsd:number,delta:number,tokenUsd:number){
 if(delta<0&&-delta>balance)throw Error('Withdrawal exceeds principal');
 return {balance:balance+delta,capitalUsd:delta>=0?capitalUsd+delta*tokenUsd:balance?capitalUsd*(balance+delta)/balance:0};
}
export function metrics(rewardUsd:number|null,points:{timestamp:number;usd:number|null}[],from:number,to:number){
 const sorted=points.filter(p=>p.timestamp<=to).sort((a,b)=>a.timestamp-b.timestamp);
 const start=sorted.length?Math.max(from,sorted[0].timestamp):to;
 let exposure=0,unknown=false;
 for(let i=0;i<sorted.length;i++){
  const seconds=Math.max(0,Math.min(to,sorted[i+1]?.timestamp??to)-Math.max(start,sorted[i].timestamp));
  if(seconds&&sorted[i].usd===null)unknown=true;else exposure+=(sorted[i].usd??0)*seconds;
 }
 const seconds=to-start,averageCapitalUsd=unknown||!seconds?null:exposure/seconds;
 return {days:seconds/86400,capitalUsdSeconds:unknown?null:exposure,averageCapitalUsd,roiPct:rewardUsd===null||!averageCapitalUsd?null:100*rewardUsd/averageCapitalUsd,aprPct:rewardUsd===null||unknown||!exposure?null:100*rewardUsd*365*86400/exposure};
}
