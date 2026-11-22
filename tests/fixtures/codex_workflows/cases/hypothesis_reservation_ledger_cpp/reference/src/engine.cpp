#include "engine.h"
#include "policy.h"
std::string Engine::handle(const std::string&line){
 auto w=words(line);if(w.empty())return "INVALID";
 if(w[0]=="ADD"){long long n;if(w.size()!=3||!valid_id(w[1])||!number(w[2],n))return "INVALID";stock[w[1]]+=n;return "ADDED";}
 if(w[0]=="BALANCE"&&w.size()==2)return "BALANCE "+std::to_string(stock[w[1]]);
 if(w[0]=="RESERVE"){
  long long n;if(w.size()!=4||!valid_id(w[1])||!valid_id(w[2])||!number(w[3],n)||n==0)return "INVALID";
  auto it=reservations.find(w[1]);if(it!=reservations.end())return it->second.sku==w[2]&&it->second.qty==n?"EXISTS":"CONFLICT";
  if(stock[w[2]]<n)return "SHORT";stock[w[2]]-=n;reservations[w[1]]={w[2],"active",n};return "RESERVED";
 }
 if((w[0]=="RELEASE"||w[0]=="COMMIT")&&w.size()==2){
  auto it=reservations.find(w[1]);if(it==reservations.end())return "MISSING";auto&r=it->second;
  if(w[0]=="RELEASE"){if(r.state=="released")return "ALREADY";if(r.state!="active")return "IGNORED";stock[r.sku]+=r.qty;r.state="released";return "RELEASED";}
  if(r.state=="committed")return "ALREADY";if(r.state!="active")return "IGNORED";r.state="committed";return "COMMITTED";
 }
 return "INVALID";
}
