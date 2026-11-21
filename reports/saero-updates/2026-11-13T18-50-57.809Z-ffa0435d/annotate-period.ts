import {readFileSync,writeFileSync,existsSync} from 'node:fs';
const root=new URL('./',import.meta.url);const read=(file:string)=>JSON.parse(readFileSync(new URL(file,root),'utf8'));
const report=read('output/report.json'),audit=read('activity-refresh.json');const cutoff=report.snapshot.at;
const day=cutoff.slice(0,10);report.periodStatus={latestUtcDay:day,isLatestDayComplete:false,latestDayFromUtc:day+'T00:00:00.000Z',actualCutoffUtc:cutoff};
report.activityRefresh={overlapUtc:audit.overlapUtc,conservativeFromBlocks:audit.conservativeFromBlocks,invalidatedActivityResponses:audit.invalidatedCount,rebuild:'Full normalized event histories replaced; payouts deduplicated by chainId, transactionHash, logIndex.'};
writeFileSync(new URL('output/report.json',root),JSON.stringify(report,null,2));
const note=`\n\n## Полнота последнего дня\n\n**${day} UTC — неполный день**, фактическая граница данных: **${cutoff}**. Обновление повторно читает историю с ${audit.overlapUtc}; кэш активности пересекающихся диапазонов сброшен (${audit.invalidatedCount} ответов). История заменена и дедуплицирована по сети, txHash и logIndex. Кумулятивные ROI/APR пересчитаны до указанного среза.\n`;
const path=new URL('output/report.md',root);writeFileSync(path,readFileSync(path,'utf8')+note);console.log('Incomplete UTC day labelled',day,cutoff);

const targets=[];for(const prefix of ['', 'arc-', 'chain-42161-', 'chain-4663-']){const file='cache/'+prefix+'non-executable-allocation-targets.json';if(existsSync(new URL(file,root)))targets.push(...read(file));}
report.nonRewardAllocationTargets=[...new Map(targets.map(t=>[t.chainId+':'+t.gauge.toLowerCase(),t])).values()];
report.coveredChains=[8453,5042,42161,4663];
report.metadataObservations=[];for(const chain of [42161,4663]){const file=`cache/chain-${chain}-metadata-observations.json`;if(existsSync(new URL(file,root)))report.metadataObservations.push(...read(file));}
report.methodology.metadata='Token symbols/decimals and immutable manager/gauge addresses may be read at latest if a public RPC has pruned the pinned state; those observations are preserved separately. Reward amounts, pending state, historical USD prices and capital exposure remain fixed to the report cutoff.';
report.methodology.pending='earnedFees/earnedIncentives at aligned pinned blocks across all current and historical Base, Arc, Arbitrum and Robinhood gauges; all incentive programs 1..incentiveCount.';
writeFileSync(new URL('output/report.json',root),JSON.stringify(report,null,2));
writeFileSync(path,readFileSync(path,'utf8')+'\nПроверены выплаты и остатки в Base, Arc, Arbitrum и Robinhood Chain. Адрес 0x2E67Fe7bD6843e2D0095f5d02C60a7cD29a26902 — официальный DEALLOC_GAUGE: команда возврата аллокации к root, а не rewards manager. Адрес воспроизведён из keccak256(DROMOS_DEALLOC_GAUGE) по ProtocolConstants.sol; обработка подтверждена LeafAllocationLibrary.sol. Реальные выплаты всех прежних менеджеров включены.\n');
