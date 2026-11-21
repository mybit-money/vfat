import {mkdirSync,cpSync,copyFileSync,readdirSync,readFileSync,writeFileSync,existsSync} from 'node:fs';
import {resolve,join,dirname} from 'node:path';import {fileURLToPath} from 'node:url';import {randomUUID} from 'node:crypto';import {spawnSync} from 'node:child_process';
export const WALLET='0x330d2a845d2df4e329034d72719c7c53f9c1f87a';
const read=(p:string)=>JSON.parse(readFileSync(p,'utf8'));
const save=(p:string,v:any)=>writeFileSync(p,JSON.stringify(v,null,2));
export function prepareUpdate(options:{engineDirectory:string;seedDirectory?:string;outputRoot:string;now?:Date}){
 const root=resolve(options.outputRoot);mkdirSync(root,{recursive:true});
 const stamp=(options.now??new Date()).toISOString().replaceAll(':','-').replace('.000','');const directory=join(root,stamp+'-'+randomUUID().slice(0,8));mkdirSync(directory);
 cpSync(options.engineDirectory,directory,{recursive:true,force:false,errorOnExist:true});mkdirSync(join(directory,'cache','rpc'),{recursive:true});mkdirSync(join(directory,'output'),{recursive:true});
 const seed=options.seedDirectory?resolve(options.seedDirectory):undefined;
 if(seed){if(existsSync(join(seed,'cache','rpc')))cpSync(join(seed,'cache','rpc'),join(directory,'cache','rpc'),{recursive:true});
  if(existsSync(join(seed,'cache')))for(const f of readdirSync(join(seed,'cache')))if(/^price-[a-f0-9]+\.json$/.test(f))copyFileSync(join(seed,'cache',f),join(directory,'cache',f));
  if(existsSync(join(seed,'output','report.json'))){const prior=read(join(seed,'output','report.json'));if(prior.wallet?.toLowerCase()===WALLET)save(join(directory,'baseline-report.json'),prior);}
 }
 save(join(directory,'update-manifest.json'),{status:'prepared',wallet:WALLET,outputRoot:root,directory,seedDirectory:seed??null,preparedAt:new Date().toISOString()});
 return {directory,outputRoot:root};
}
export function compareReports(previous:any,current:any){
 if(previous.wallet?.toLowerCase()!==current.wallet?.toLowerCase())throw Error('Cannot compare different wallets');
 const oldIds=new Set(previous.positions.map((p:any)=>String(p.tokenId))),newIds=new Set(current.positions.map((p:any)=>String(p.tokenId)));
 const added=[...newIds].filter(x=>!oldIds.has(x)).sort(),removed=[...oldIds].filter(x=>!newIds.has(x)).sort();const samePositionSet=!added.length&&!removed.length;
 return {added,removed,claimedUsdChange:samePositionSet&&previous.totalClaimedUsd!==null&&current.totalClaimedUsd!==null?current.totalClaimedUsd-previous.totalClaimedUsd:null,aprPercentagePointChange:samePositionSet&&previous.portfolioAprPct!==null&&current.portfolioAprPct!==null?current.portfolioAprPct-previous.portfolioAprPct:null,samePositionSet};
}
export function completeUpdate(directory:string){
 const report=read(join(directory,'output','report.json')),verified=read(join(directory,'output','verification.json'));
 if(verified.status!=='passed'||report.warnings.length||report.errors.length||report.totalClaimedUsd===null)throw Error('Incomplete report; latest pointer was not updated');
 const manifest=read(join(directory,'update-manifest.json'));const previous=join(directory,'baseline-report.json');const latest=join(manifest.outputRoot,'latest.json');const snapshotTime=Date.parse(report.snapshot.at);if(!Number.isFinite(snapshotTime))throw Error('Invalid snapshot timestamp');
 if(existsSync(previous)){const baseline=read(previous);if(snapshotTime<=Date.parse(baseline.snapshot.at))throw Error('New snapshot must be newer than its baseline');save(join(directory,'output','comparison.json'),compareReports(baseline,report));}
 if(existsSync(latest)&&snapshotTime<=Date.parse(read(latest).snapshot.at))throw Error('Cannot replace a newer successful snapshot with an older snapshot');
 manifest.status='complete';manifest.snapshot=report.snapshot;manifest.completedAt=new Date().toISOString();save(join(directory,'update-manifest.json'),manifest);save(latest,{status:'complete',directory,snapshot:report.snapshot,wallet:WALLET});
 console.log(JSON.stringify({directory,report:join(directory,'output','report.md'),portfolioAprPct:report.portfolioAprPct,totalClaimedUsd:report.totalClaimedUsd,pendingUsd:report.pendingUsd}));
}
function execute(directory:string){
 const command=(exe:string,args:string[])=>{const r=spawnSync(exe,args,{cwd:directory,stdio:'inherit',env:process.env});if(r.error)throw r.error;if(r.status!==0)throw Error(`${exe} exited ${r.status}; resume the same snapshot after resolving the error`);};
 if(!existsSync(join(directory,'node_modules','viem','package.json'))){if(process.platform==='win32')command('cmd.exe',['/d','/s','/c','npm ci --ignore-scripts --no-audit --no-fund']);else command('npm',['ci','--ignore-scripts','--no-audit','--no-fund']);}
 command(process.execPath,['--test','math.test.ts']);command(process.execPath,['run.ts']);completeUpdate(directory);
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 const argv=process.argv.slice(2);const value=(key:string)=>{const i=argv.indexOf(key);if(i<0)return undefined;if(!argv[i+1]||argv[i+1].startsWith('--'))throw Error('Missing value for '+key);return argv[i+1];};
 const resume=value('--resume');let directory;
 if(resume){directory=resolve(resume);const manifest=read(join(directory,'update-manifest.json'));if(manifest.wallet!==WALLET||manifest.directory!==directory)throw Error('Not a sAERO update directory');if(manifest.status==='complete')throw Error('Completed snapshots are immutable; create a new update');}
 else {const outputRoot=resolve(value('--output-root')||join(process.cwd(),'reports','saero-updates'));let seed=value('--seed-cache');const latest=join(outputRoot,'latest.json');if(!seed&&existsSync(latest)){const pointer=read(latest);if(pointer.status==='complete'&&pointer.wallet===WALLET)seed=pointer.directory;}
  if(!seed&&existsSync('C:/Projects/vfat/reports/saero-2026-10-30/cache'))seed='C:/Projects/vfat/reports/saero-2026-10-30';
  directory=prepareUpdate({engineDirectory:fileURLToPath(new URL('../assets/engine/',import.meta.url)),seedDirectory:seed,outputRoot}).directory;
 }
 console.log(JSON.stringify({status:'prepared',directory}));if(!argv.includes('--prepare-only'))execute(directory);
}
