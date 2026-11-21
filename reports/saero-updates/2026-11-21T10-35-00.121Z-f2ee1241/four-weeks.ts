import {readFileSync,writeFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {metrics} from './math.ts';
const read=(name:string)=>JSON.parse(readFileSync(new URL('output/'+name,import.meta.url),'utf8'));
const save=(name:string,value:any)=>writeFileSync(new URL('output/'+name,import.meta.url),JSON.stringify(value,null,2));
const report=read('report.json'),payouts=read('payouts.json'),history=read('capital-history.json');
assert.equal(read('verification.json').status,'passed');
const to=Date.parse(report.snapshot.at)/1000,from=to-28*86400;
const iso=(t:number)=>new Date(t*1000).toISOString();
const economic=read('economic-capital-history.json');const points=(id:string)=>economic.filter(h=>h.tokenId===id).map(h=>({timestamp:h.timestamp,usd:h.usd}));
function interval(a:number,b:number,includeEnd=false){
 const rows=payouts.filter(p=>p.timestamp>=a&&(p.timestamp<b||(includeEnd&&p.timestamp===b)));
 assert(rows.every(p=>p.usd!==null));
 const positions=report.positions.map(p=>{const claimedUsd=rows.filter(r=>r.tokenId===p.tokenId).reduce((s,r)=>s+r.usd,0);return {tokenId:p.tokenId,aero:p.aero,claimedUsd,...metrics(claimedUsd,points(p.tokenId),a,b)};});
 const claimedUsd=positions.reduce((s,p)=>s+p.claimedUsd,0),exposure=positions.reduce((s,p)=>s+p.capitalUsdSeconds,0);
 return {fromUtc:iso(a),toUtc:iso(b),claimedUsd,capitalUsdSeconds:exposure,aprPct:exposure?100*claimedUsd*365*86400/exposure:null,payoutCount:rows.length,positions};
}
const period=interval(from,to,true),weeks=Array.from({length:4},(_,i)=>interval(from+i*7*86400,from+(i+1)*7*86400,i===3));
assert(Math.abs(weeks.reduce((s,w)=>s+w.claimedUsd,0)-period.claimedUsd)<1e-8);
const allCreatedInWindow=report.positions.every(p=>Date.parse(p.participationStartedAt??p.createdAt)/1000>=from);
const totalEarnedUsd=allCreatedInWindow&&report.pendingUsd!==null?period.claimedUsd+report.pendingUsd:null;
const totalEarnedAprPct=totalEarnedUsd===null?null:100*totalEarnedUsd*365*86400/period.capitalUsdSeconds;
if(allCreatedInWindow){assert(Math.abs(period.claimedUsd-report.totalClaimedUsd)<1e-8);assert(Math.abs(period.aprPct-report.portfolioAprPct)<1e-8);}
const summary={wallet:report.wallet,snapshot:report.snapshot,requestedDays:28,...period,pendingUsd:report.pendingUsd,totalEarnedUsd,totalEarnedAprPct,allCreatedInWindow,weeks,notes:['APR uses actual capital exposure within each interval.','Weekly claim totals reflect payment dates, not dates when fees accrued.','Pending is valued at the current snapshot and is not split into weeks.','Gross rewards exclude gas and AERO capital price changes.'],latestIncompleteUtcDay:report.periodStatus};
save('four-weeks.json',summary);
const f=(n:any)=>n===null?'н/д':Number(n).toFixed(2);
const lines=['# sAERO: последние 4 недели','',`Окно UTC: ${iso(from)} — ${iso(to)}. Срез МСК: ${new Date(to*1000).toLocaleString('ru-RU',{timeZone:'Europe/Moscow'})}.`,'',`NFT: ${report.positions.length}. Claim: $${f(period.claimedUsd)}. Текущие pending: $${f(report.pendingUsd)}. Всего наград: $${f(totalEarnedUsd)}. APR по Claim: ${f(period.aprPct)}%. APR с pending: ${f(totalEarnedAprPct)}%.`,'',(allCreatedInWindow?'Все текущие позиции начали участие кошелька внутри окна.':'Часть позиций существует дольше окна. Claim/APR рассчитаны за последние 28 дней; доход с pending за окно не определён без остатка наград на начало окна.')+' Купленные NFT учитываются с покупки по фактической оплате с комиссией; остальные — с создания/депозита.','','| NFT | AERO | Claim USD | Pending USD | ROI Claim | APR Claim | APR с pending |','|---|---:|---:|---:|---:|---:|---:|',...period.positions.map(p=>{const original=report.positions.find(r=>r.tokenId===p.tokenId);return `| ${p.tokenId} | ${Number(p.aero).toFixed(4)} | ${f(p.claimedUsd)} | ${f(original.pendingUsd)} | ${f(p.roiPct)}% | ${f(p.aprPct)}% | ${f(Date.parse(original.participationStartedAt??original.createdAt)/1000>=from&&original.pendingUsd!==null?100*(p.claimedUsd+original.pendingUsd)*365*86400/p.capitalUsdSeconds:null)}% |`;}),'','| Неделя UTC | Claim USD | APR по Claim |','|---|---:|---:|',...weeks.map(w=>`| ${w.fromUtc} — ${w.toUtc} | ${f(w.claimedUsd)} | ${f(w.aprPct)}% |`),'','Недели показывают даты выплат. Клейм переносит доход между неделями; pending по неделям не распределён. USD рассчитаны по историческим ценам выплат, pending — по ценам среза. Газ и изменение стоимости AERO исключены.',`Последний UTC-день неполный: ${report.periodStatus.latestUtcDay}, граница ${report.snapshot.at}.`];
writeFileSync(new URL('output/four-weeks.md',import.meta.url),lines.join('\n'));
console.log(JSON.stringify(summary,null,2));
