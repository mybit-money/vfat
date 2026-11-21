import {spawnSync} from 'node:child_process';
import {existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
// Existing cache keeps the original pinned snapshot. --refresh selects a fresh block.
const directory=new URL('./',import.meta.url);
const refresh=process.argv.includes('--refresh');
if(!existsSync(new URL('cache/0xbf7977e1521e9a3032bf7243ee4712f311f13915.abi.json',directory)))run('discover.ts');
if(refresh||!existsSync(new URL('cache/initial.json',directory)))run('inspect.ts');
run('collect.ts');run('pending.ts');run('arc.ts');run('analyze.ts');run('verify.ts');
function run(file:string){const r=spawnSync(process.execPath,[fileURLToPath(new URL(file,directory))],{cwd:directory,stdio:'inherit',env:{...process.env,ARC_RPC_URL:process.env.ARC_RPC_URL||'https://rpc.quicknode.mainnet.arc.io'}});if(r.status!==0)process.exit(r.status||1);}
