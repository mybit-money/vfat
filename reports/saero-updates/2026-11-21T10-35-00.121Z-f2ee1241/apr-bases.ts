import {metrics} from './math.ts';
export function currentValueApr(report:any,history:any[],price:number){
 if(!Number.isFinite(price)||price<=0)throw Error('Missing or invalid snapshot AERO price');
 const from=Date.parse(report.from)/1000,to=Date.parse(report.snapshot.at)/1000;
 const positions=report.positions.map(p=>{const points=history.filter(h=>h.tokenId===p.tokenId).map(h=>{const amount=Number(h.balanceAero);if(!Number.isFinite(amount)||amount<0)throw Error('Missing principal history '+p.tokenId);return {timestamp:h.timestamp,usd:amount*price};});if(!points.length)throw Error('No economic principal history '+p.tokenId);const result=metrics(p.claimedUsd,points,from,to);return {tokenId:p.tokenId,...result,aprIncludingPendingPct:p.claimedUsd===null||p.pendingUsd===null?null:metrics(p.claimedUsd+p.pendingUsd,points,from,to).aprPct};});
 const capitalUsdSeconds=positions.every(p=>p.capitalUsdSeconds!==null)?positions.reduce((s,p)=>s+p.capitalUsdSeconds,0):null;
 return {priceUsd:price,capitalUsdSeconds,aprPct:report.totalClaimedUsd===null||!capitalUsdSeconds?null:100*report.totalClaimedUsd*365*86400/capitalUsdSeconds,aprIncludingPendingPct:report.totalClaimedUsd===null||report.pendingUsd===null||!capitalUsdSeconds?null:100*(report.totalClaimedUsd+report.pendingUsd)*365*86400/capitalUsdSeconds,positions};
}
