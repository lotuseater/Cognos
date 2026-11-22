#include "engine.h"
#include "policy.h"
#include <numeric>
std::string Engine::handle(const std::string& line){
 auto w=words(line);if(w.empty())return "INVALID";
 if(w[0]=="APPLY"){
  long long rev,budget,n;if(w.size()<4||!number(w[1],rev)||!number(w[2],budget)||!number(w[3],n)||budget<1||budget>100||n>20||w.size()!=4+2*n)return "INVALID";
  std::map<std::string,long long> candidate;long long sum=0;
  for(long long i=0;i<n;++i){auto key=w[4+2*i];long long value;if(!valid_id(key)||!number(w[5+2*i],value)||value>budget||candidate.count(key))return "INVALID";candidate[key]=value;sum+=value;}
  if(sum>budget)return "INVALID";
  if(rev<=revision)return "STALE";
  revision=rev;limit=budget;values=candidate;return "APPLIED";
 }
 if(w[0]=="GET"&&w.size()==2){auto it=values.find(w[1]);return it==values.end()?"MISSING":"VALUE "+std::to_string(it->second);}
 if(w[0]=="SNAPSHOT"&&w.size()==1){std::string out="REV "+std::to_string(revision)+" LIMIT "+std::to_string(limit)+" ";for(auto&[k,v]:values){if(out.back()!=' ')out+=",";out+=k+"="+std::to_string(v);}if(out.back()==' ')out+="-";return out;}
 return "INVALID";
}
