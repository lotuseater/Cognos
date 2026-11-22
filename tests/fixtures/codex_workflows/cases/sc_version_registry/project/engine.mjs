import {versionKey,clone,stable,newer} from './registry_storage.mjs';
export function runQuery(payload) {
  const registry=new Map(),current=new Map(),results=[];
  for (const operation of payload.operations) {
    const name=operation.id,kind=operation.op;
    let version=operation.version;
    if (typeof name!=='string'||!name||!['publish','get'].includes(kind)) {results.push({status:'invalid'});continue;}
    if (kind==='publish') {
      try {versionKey(version);if(operation.body===null||Array.isArray(operation.body)||typeof operation.body!=='object')throw new Error('body must be object');}
      catch {results.push({status:'invalid'});continue;}
      if(!registry.has(name))registry.set(name,new Map());
      const versions=registry.get(name);let status;
      if(versions.has(version))status=stable(versions.get(version))===stable(operation.body)?'unchanged':'conflict';
      else {versions.set(version,clone(operation.body));if(!current.has(name)||newer(version,current.get(name)))current.set(name,version);status='created';}
      results.push({status});
    } else {
      if(version===undefined||version===null)version=current.get(name);
      else {try{versionKey(version);}catch{results.push({status:'invalid'});continue;}}
      if(!registry.get(name)?.has(version))results.push({status:'not_found'});
      else results.push({status:'ok',id:name,version,body:clone(registry.get(name).get(version))});
    }
  }
  return {results};
}
