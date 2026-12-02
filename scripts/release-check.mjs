import {readFile,readdir} from 'node:fs/promises';
import {resolve,dirname} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
const root=resolve(dirname(fileURLToPath(import.meta.url)),'..');
export function validateVersions(pkg,lock,config,cargo){
  const version=pkg.version;
  if(typeof version!=='string'||!/^\d+\.\d+\.\d+$/.test(version))throw Error('Use a numeric major.minor.patch version');
  const native=cargo.match(/^version\s*=\s*"([^"]+)"/m)?.[1];
  if([lock.version,lock.packages?.['']?.version,config.version,native].some(v=>v!==version))throw Error('Application versions are inconsistent');
  return version;
}
export function validateUpdaterManifest(manifest,version,signatures){
  if(manifest.version!==version)throw Error('Updater version does not match the application');
  const windows=Object.entries(manifest.platforms??{}).filter(([key])=>key.startsWith('windows-'));
  if(!windows.length)throw Error('No Windows updater in latest.json');
  for(const [,value] of windows){
    if(typeof value?.signature!=='string'||value.signature.trim().length<32||!signatures.includes(value.signature.trim()))throw Error('Missing or mismatched updater signature');
    const url=new URL(value.url);
    const prefix='/ValleryJS/T.A.C.O/releases/download/v'+version+'/';
    if(url.protocol!=='https:'||url.hostname!=='github.com'||!url.pathname.startsWith(prefix)||!url.pathname.toLowerCase().endsWith('.exe'))throw Error('Unexpected Windows updater URL');
  }
  return true;
}
async function main(args){
  const readJson=async p=>JSON.parse(await readFile(resolve(root,p),'utf8'));
  const version=validateVersions(await readJson('package.json'),await readJson('package-lock.json'),await readJson('src-tauri/tauri.conf.json'),await readFile(resolve(root,'src-tauri/Cargo.toml'),'utf8'));
  if(args[0]==='manifest'){
    const dir=resolve(args[1]??'');
    const manifest=JSON.parse(await readFile(resolve(dir,'latest.json'),'utf8'));
    const names=(await readdir(dir)).filter(n=>n.endsWith('.sig'));
    const signatures=await Promise.all(names.map(async n=>(await readFile(resolve(dir,n),'utf8')).trim()));
    validateUpdaterManifest(manifest,version,signatures);
    console.log('Updater manifest, version and published signature text match. Cryptographic installation verification remains a separate test.');
  }else if(args.length)throw Error('Unknown release check');
  else console.log('Version manifests agree: '+version);
}
if(process.argv[1]&&pathToFileURL(resolve(process.argv[1])).href===import.meta.url)main(process.argv.slice(2)).catch(e=>{console.error(e.message);process.exitCode=1;});
