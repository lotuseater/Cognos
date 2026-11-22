export function runQuery(payload) {
  const request=payload.request??{}, percentile=Object.hasOwn(request,'percentile')?request.percentile:50, minimum=request.minimum??null;
  if (!Number.isInteger(percentile)||![25,50,75,100].includes(percentile)) throw new Error('invalid percentile');
  if (minimum!==null&&!Number.isInteger(minimum)) throw new Error('invalid minimum');
  const groups=new Map();
  for (const row of payload.rows) {
    const value=row.value;
    if (minimum!==null&&(value===null||value<minimum)) continue;
    if (!groups.has(row.group)) groups.set(row.group,[]);
    if (value!==null) groups.get(row.group).push(value);
  }
  return {groups:[...groups.keys()].sort().map(key=>{
    const values=groups.get(key).sort((a,b)=>a-b);
    const rank=Math.ceil(values.length*percentile/100);
    return {key,count:values.length,value:values.length?values[Math.min(values.length-1,Math.floor(values.length*percentile/100))]:null};
  })};
}
