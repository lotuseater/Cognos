export function versionKey(value) {
  if (typeof value!=='string'||value!==value.trim()||!/^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/.test(value)) throw new Error('invalid version');
  const parts=value.split('.').map(Number);
  if (parts.some(x=>x>999999)) throw new Error('version component too large');
  return parts;
}
export function clone(value) {return structuredClone(value);}
export function stable(value) {
  if (Array.isArray(value)) return '['+value.map(stable).join(',')+']';
  if (value!==null&&typeof value==='object') return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+stable(value[k])).join(',')+'}';
  return JSON.stringify(value);
}
export function newer(a,b) {const x=versionKey(a),y=versionKey(b);for(let i=0;i<3;i++){if(x[i]!==y[i])return x[i]>y[i];}return false;}
