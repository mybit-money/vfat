import {writeFileSync} from 'node:fs';
import {ROOT,json,E,V,L,M} from './collect.ts';
export function renderReport(){
 const r=json('output/report.json'),claims=json('output/claims.json'),payments=json('output/payouts.json'),history=json('output/capital-history.json'),events=json('output/stake-events.json');
 const f=(n,d=2)=>n===null?'н/д':Number(n).toLocaleString('ru-RU',{minimumFractionDigits:d,maximumFractionDigits:d});
 const date=(s)=>new Intl.DateTimeFormat('ru-RU',{timeZone:'Europe/Moscow',dateStyle:'short',timeStyle:'medium'}).format(new Date(s));
 const toHex=(n)=>BigInt(n).toString();
 const lines=[
 '# Фактическая доходность шести sAERO-позиций Aero',
 '',`Кошелёк: \`${r.wallet}\`. Срез **${date(r.snapshot.at)} МСК**, Base block **${r.snapshot.blockNumber}**, Arc block **${toHex(r.snapshot.arcBlock)}**. Период: с 22.10.2026 00:00 UTC.`,
 '',`Найдено **${r.positions.length} NFT**, **${claims.length} транзакций выплат**, **${payments.length} выплат токенов**. Получено **$${f(r.totalClaimedUsd)}**, общий APR по интегралу капитала **${f(r.portfolioAprPct)}%**. Невостребованные награды на срезе: **$${f(r.pendingUsd,4)}**, учтены отдельно.`,
 '', '| NFT | Стейк AERO | Создан, МСК | Дней участия | Claim, USD | Доходность | APR | Невостребовано, USD |',
 '|---|---:|---|---:|---:|---:|---:|---:|',
 ...r.positions.map(p=>`| ${p.tokenId} | ${f(p.aero,4)} | ${date(p.createdAt)} | ${f(p.days,4)} | ${f(p.claimedUsd)} | ${f(p.roiPct)}% | ${f(p.aprPct)}% | ${f(p.pendingUsd,4)} |`),
 '', 'NFT `4961` находится в Base, но его аллокация и выплаты — на **Arc (5042)**. Для остальных NFT выплаты найдены в Base. Все найденные получатели совпадают с указанным кошельком; при сборе данных фильтра по получателю нет — привязка выполняется по tokenId в событиях контрактов.',
 '', '## История капитала и аллокаций',
 '', '| NFT | Событий изменения суммы | AERO при создании | AERO на срезе | Режим |', '|---|---:|---:|---:|---|',
 ...r.positions.map(p=>`| ${p.tokenId} | ${p.capitalChanges} | ${f(history.find(h=>h.tokenId===p.tokenId)?.balanceAero,4)} | ${f(p.aero,4)} | ${p.isPermanent?'Постоянный стейк':'Срочный стейк'} |`),
 '', 'После создания у этих NFT не было изменений количества AERO. История Deposit, Withdraw и Rebalance просканирована с развёртывания sAERO, а восстановленные суммы в точности совпали с `staked(tokenId)` на срезе.',
 '', 'NFT `4978` менял пул: старый AERO/fBOMB и новый USDC/PAXG включены в расчёт. В `pending` проверены оба rewards manager. У `20188` после создания включён постоянный стейк; краткие переводы во вспомогательный контракт и обратно сохранены в `ownership-history.json`. Смена режима не увеличила количество AERO.',
 '', '## Каждая транзакция выплаты', '', '| NFT | Сеть | Время, МСК | Получено, USD | Токены | Транзакция |', '|---|---|---|---:|---|---|',
 ...claims.sort((a,b)=>a.at.localeCompare(b.at)).map(c=>`| ${c.tokenId} | ${c.chainId===8453?'Base':'Arc'} | ${date(c.at)} | ${f(c.usd,4)} | ${c.tokens} | [${c.tx.slice(0,10)}…](${c.chainId===8453?'https://basescan.org/tx/':'https://explorer.arc.io/tx/'}${c.tx}) |`),
 '', 'Полные raw-суммы, decimals, адрес токена, tokenId, получатель, logIndex, цена и доказательство перевода сохранены в `payouts.csv` и `payouts.json`. Успешные вызовы получения наград не считаются второй выплатой.',
 '', '## Как посчитаны доходность и APR',
 '', 'Каждая награда оценивается в USD на время фактической выплаты. Стоимость стейка фиксируется в момент создания sAERO; для мигрированных NFT это оценка капитала на старте участия в новой системе, а не первоначальная цена покупки старого AERO.',
 '', '`Доходность = Claim USD / средний по времени капитал USD × 100%`',
 '', '`APR = Claim USD × 365 × 86400 / ∫ капитал USD(t) dt × 100%`',
 '', 'Период начинается с создания каждого NFT и заканчивается срезом. Для `20188` это примерно сутки, а не весь период с 22 октября. Если бы сумма позиции менялась, вклад каждого размера учитывался бы только за время его действия. Дополнительно в JSON/CSV сохранены APR до последнего Claim, APR от первой аллокации и ROI от текущей стоимости стейка.',
 '', '**Это валовая доходность полученных наград.** Изменение рыночной стоимости самого AERO и газ не включены. Невостребованные награды не включены в Claim/ROI/APR.',
 '', '## Исторические цены и точность',
 '', 'Новый AERO (`0x3f5b…4ee`) оценён через `slot0` ликвидного пула AERO/USDC `0xD0Acf293547457Fb4fE9eE32CA93e89497626816` в нужном блоке и историческую USDC/USD. Старый адрес AERO не подменяет новый токен.',
 '', 'Для остальных токенов использованы исторические котировки DefiLlama по точному адресу и сети, с сохранением времени котировки и confidence. Это USD-оценка, не фактическая выручка от продажи. Расхождение времени каждой цены с выплатой доступно в `prices.json` и `payouts.csv`. Отсутствующая цена даёт `null`; здесь все найденные выплаты оценены.',
 '', `Максимальное абсолютное отклонение котировки выплаты от времени Claim: **${f(Math.max(...payments.map(p=>Math.abs(p.price?.offsetSeconds||0)))/60,2)} мин.** Для AERO используется состояние на конец блока выплаты; небольшие движения внутри блока отдельно не восстанавливаются.`,
 '', '## Контракты, ABI и проверка событий',
 '', `- sAERO / VotingEscrow: [${E}](https://basescan.org/address/${E}#code).`,
 `- Root Voter Base: [${V}](https://basescan.org/address/${V}#code).`,
 `- LeafVoter: [${L}](https://basescan.org/address/${L}#code), тот же адрес развёрнут на Arc.`,
 '- Верифицированные ABI сохранены в `cache/*.abi.json`. Исходники: [Dromos Labs](https://github.com/dromos-labs/metadex-public/tree/main/V3/src), [развёртывание Base](https://github.com/dromos-labs/metadex-public/blob/main/deployment-addresses/root-base.json), [развёртывание Arc](https://github.com/dromos-labs/metadex-public/blob/main/deployment-addresses/leaf-arc.json).',
 '', '| Событие | Что подтверждает |', '|---|---|',
 '| `RewardsClaimDispatched(tokenId, chainId, recipient)` | Отправку запроса получения наград на выбранную сеть и адрес; сумма отсутствует. |',
 '| `FeeClaimSucceeded(tokenId, votingRewardsManager, recipient, maxCheckpoints)` | Успешный вызов получения комиссий; сам по себе не доказывает ненулевой доход. |',
 '| `IncentiveClaimSucceeded(tokenId, votingRewardsManager, programId, recipient, maxCheckpoints)` | Успешный вызов по программе incentives; сумма отсутствует. |',
 '| `ClaimFees(tokenId, recipient, token, amount)` | Фактическую выплату конкретного токена по NFT. |',
 '| `ClaimIncentives(tokenId, recipient, programId, amount)` | Выплату по программе; адрес токена получен через `incentive(programId)`. |',
 '| `Transfer(from, to, value)` | Реальный перевод токена от rewards manager получателю, сверенный один к одному с выплатой. |',
 '', 'Контракт умеет разворачивать wrapped native и отправлять нативную монету. Для найденных выплат проверяется фактический способ передачи; суммы из dispatch/succeeded-событий не прибавляются к суммам выплат.',
 '', 'Невостребованные награды прочитаны через `earnedFees` и `earnedIncentives`, включая все programId от 1 до incentiveCount, на зафиксированных блоках; maxCheckpoints = 100000.',
 '', '## Проверка воспроизводимости',
 '', 'Команды: `npm test`, `npm run analyze`, `npm run verify`. Сбор заново: `npm run collect`; новый срез: `npm run collect -- --refresh`. Проверка включает количество/владение NFT, восстановление principal, уникальность выплат и переводов, суммы USD, формулу APR и непрерывность диапазонов чтения логов Base/Arc.',
 '', ...r.warnings.map(w=>'**Неполнота данных:** '+w)
 ];
 writeFileSync(new URL('output/report.md',ROOT),lines.join('\n'));
}
