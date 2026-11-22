function aggregate(values) {
  const count=values.length, sum=values.reduce((a,b)=>a+b,0);
  return {count,sum,average:count?sum/count:null};
}
export function runQuery(payload) {
  const request=payload.request??{},offset=Object.hasOwn(request,'offset')?request.offset:0,limit=Object.hasOwn(request,'limit')?request.limit:100,minimum=request.minimum??null;
  if (![offset,limit].every(x=>Number.isInteger(x)&&x>=0)||(minimum!==null&&!Number.isInteger(minimum))) throw new Error('invalid request');
  const groups=new Map(),values=[];
  for (const row of payload.rows) {
    if (minimum===null||row.value>=minimum) {
      if (!groups.has(row.team)) groups.set(row.team,[]);
      groups.get(row.team).push(row.value);values.push(row.value);
    }
  }
  const rows=[...groups.keys()].sort().map(team=>({team,...aggregate(groups.get(team))}));
  return {groups:rows.slice(offset,offset+limit),total_groups:rows.length,totals:aggregate(rows.map(r=>r.average))};
}
