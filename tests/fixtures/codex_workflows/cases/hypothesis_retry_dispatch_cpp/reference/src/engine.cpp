#include "engine.h"
#include "policy.h"
#include <algorithm>
#include <tuple>
std::string Engine::handle(const std::string& line){
 auto w=words(line);if(w.empty())return "INVALID";
 if(w[0]=="ADD"){
  long long due,limit;if(w.size()!=4||!valid_id(w[1])||!number(w[2],due)||!number(w[3],limit)||limit<1||limit>100)return "INVALID";
  if(jobs.count(w[1]))return "DUPLICATE";
  jobs[w[1]]=Job{"pending",due,0,limit,sequence++};return "ADDED";
 }
 if(w[0]=="TAKE"){
  long long now,cap;if(w.size()!=3||!number(w[1],now)||!number(w[2],cap)||cap>100)return "INVALID";
  std::vector<std::string> ready;for(auto& [id,j]:jobs)if(j.state=="pending"&&j.due<=now)ready.push_back(id);
  std::sort(ready.begin(),ready.end(),[&](const auto&a,const auto&b){return std::tie(jobs[a].due,jobs[a].seq)<std::tie(jobs[b].due,jobs[b].seq);});
  std::string out;for(auto&id:ready){if(cap--==0)break;auto&j=jobs[id];j.state="running";++j.attempts;if(!out.empty())out+=",";out+=id;}
  return out.empty()?"RUN -":"RUN "+out;
 }
 if(w[0]=="FINISH"){
  long long now,delay;if(w.size()!=5||!number(w[3],now)||!number(w[4],delay)||(w[2]!="ok"&&w[2]!="retry"&&w[2]!="fail"))return "INVALID";
  auto it=jobs.find(w[1]);if(it==jobs.end()||it->second.state!="running")return "IGNORED";
  auto&j=it->second;if(w[2]=="ok")j.state="complete";else if(w[2]=="fail"||j.attempts>=j.limit)j.state="failed";else {j.state="pending";j.due=now+delay;}
  return "ACK";
 }
 if(w[0]=="GET"&&w.size()==2){auto it=jobs.find(w[1]);if(it==jobs.end())return "MISSING";auto&j=it->second;return w[1]+":"+j.state+":"+std::to_string(j.due)+":"+std::to_string(j.attempts);}
 return "INVALID";
}
