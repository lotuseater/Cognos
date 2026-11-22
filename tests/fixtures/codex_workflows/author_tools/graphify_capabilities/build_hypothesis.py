from framework import *

COMMON_POLICY_HEADER=r'''
#pragma once
#include <string>
#include <vector>
std::vector<std::string> words(const std::string&);
bool number(const std::string&, long long&);
bool valid_id(const std::string&);
'''
POLICY_REF=r'''
#include "policy.h"
#include <sstream>
#include <cctype>
std::vector<std::string> words(const std::string& line) {std::istringstream in(line);std::vector<std::string> out;std::string x;while(in>>x)out.push_back(x);return out;}
bool number(const std::string& s,long long& out) {if(s.empty())return false;for(unsigned char c:s)if(!std::isdigit(c))return false;try{out=std::stoll(s);}catch(...){return false;}return out<=1000000000LL;}
bool valid_id(const std::string& s) {if(s.empty())return false;for(unsigned char c:s)if(!std::isalnum(c)&&c!='_'&&c!='-')return false;return true;}
'''
POLICY_BASE=POLICY_REF.replace("for(unsigned char c:s)if(!std::isdigit(c))return false;","").replace("return out<=1000000000LL;","return true;")
MAIN=r'''
#include "engine.h"
#include <iostream>
int main(){Engine engine;std::string line;while(std::getline(std::cin,line)){if(line.empty())continue;std::cout<<engine.handle(line)<<"\n";}}
'''
def cpp(header,engine,policy=POLICY_REF):
    return {"include/policy.h":COMMON_POLICY_HEADER,"include/engine.h":header,"src/policy.cpp":policy,"src/engine.cpp":engine,"src/main.cpp":MAIN}

HEADER1=r'''
#pragma once
#include <map>
#include <string>
struct Job {std::string state="pending";long long due=0, attempts=0, limit=0, seq=0;};
struct Engine {std::map<std::string,Job> jobs;long long sequence=0;std::string handle(const std::string&);};
'''
ENGINE1=r'''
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
'''
base_engine=ENGINE1.replace('if(jobs.count(w[1]))return "DUPLICATE";','').replace('&&j.due<=now','').replace('std::tie(jobs[a].due,jobs[a].seq)<std::tie(jobs[b].due,jobs[b].seq)','a<b').replace('w[2]=="fail"||j.attempts>=j.limit','w[2]=="fail"')
ref=cpp(HEADER1,ENGINE1);base=cpp(HEADER1,base_engine,POLICY_BASE)
mut=dict(ref);mut["src/engine.cpp"]=ENGINE1.replace('w[2]=="fail"||j.attempts>=j.limit','w[2]=="fail"')
req=[
"ADD id due limit creates a pending job with zero attempts and returns ADDED. TAKE now capacity dispatches only pending jobs whose due <= now; it returns RUN followed by comma-separated ids, or RUN - when none qualify.",
"Existing ids are permanent idempotency keys: any later ADD for the same id returns DUPLICATE and changes no fields, including after completion/failure.",
"Eligible jobs are ordered by ascending due time, then original ADD order for ties, independently of lexical id order. TAKE dispatches at most capacity jobs.",
"TAKE changes each dispatched job to running and increments its attempts once. Running, complete and failed jobs are never dispatched. GET id returns id:state:due:attempts, or MISSING.",
"FINISH id retry now delay on a running job reschedules it at now+delay only when attempts < limit; otherwise it becomes failed. The due field is retained when a job becomes failed.",
"FINISH id ok now delay marks a running job complete; FINISH id fail now delay marks it failed. Both retain its due/attempts. Any FINISH on an unknown or non-running job returns IGNORED without state changes. A processed FINISH returns ACK.",
"Capacity zero returns RUN - without consuming eligibility or attempts. Boundary due==now is eligible; rescheduled jobs remain ineligible strictly before their new due time.",
"Every numeric input must consist entirely of decimal digits and be in [0,1000000000]; limit must additionally be in [1,100] and capacity in [0,100]. Negative, suffixed or overflowing numbers return INVALID without mutation.",
"Ids passed to ADD consist of nonempty ASCII letters, digits, underscore or hyphen. Unsupported commands, invalid argument counts and invalid FINISH outcomes return INVALID without mutation.",
"An exhausted job remains failed and cannot be resurrected by duplicate ADD or repeated acknowledgements; unrelated jobs continue normally."
]
groups=[
group(1,example("ADD a 10 2\nTAKE 9 1\nTAKE 10 1\n",["ADDED","RUN -","RUN a"])),
group(2,example("ADD a 10 2\nADD a 0 5\nGET a\n",["ADDED","DUPLICATE","a:pending:10:0"])),
group(3,example("ADD z 5 2\nADD a 5 2\nADD q 2 2\nTAKE 5 3\n",["ADDED","ADDED","ADDED","RUN q,z,a"])),
group(4,example("ADD x 0 2\nTAKE 0 1\nTAKE 0 1\nGET x\n",["ADDED","RUN x","RUN -","x:running:0:1"])),
group(5,example("ADD x 0 1\nTAKE 0 1\nFINISH x retry 3 4\nGET x\nTAKE 7 1\n",["ADDED","RUN x","ACK","x:failed:0:1","RUN -"])),
group(6,example("FINISH missing ok 0 0\nADD x 0 2\nFINISH x ok 0 0\nTAKE 0 1\nFINISH x ok 0 0\nGET x\nFINISH x retry 2 2\n",["IGNORED","ADDED","IGNORED","RUN x","ACK","x:complete:0:1","IGNORED"])),
group(7,example("ADD x 0 2\nTAKE 0 0\nTAKE 0 1\nFINISH x retry 3 4\nTAKE 6 1\nGET x\nTAKE 7 1\n",["ADDED","RUN -","RUN x","ACK","RUN -","x:pending:7:1","RUN x"])),
group(8,example("ADD x -1 2\nADD x 3oops 2\nADD x 0 0\nADD x 1000000001 2\nADD x 0 2\nTAKE 0 101\nGET x\n",["INVALID","INVALID","INVALID","INVALID","ADDED","INVALID","x:pending:0:0"])),
group(9,example("ADD bad/id 0 2\nADD good-id 0 2 extra\nADD good_id 0 2\nTAKE 0 1\nFINISH good_id mystery 0 0\nGET good_id\nBOGUS\n",["INVALID","INVALID","ADDED","RUN good_id","INVALID","good_id:running:0:1","INVALID"])),
group(10,example("ADD x 0 1\nADD y 0 2\nTAKE 0 1\nFINISH x retry 1 0\nADD x 0 10\nFINISH x ok 0 0\nTAKE 0 2\nGET x\n",["ADDED","ADDED","RUN x","ACK","DUPLICATE","IGNORED","RUN y","x:failed:0:1"]))
]
build_case("hypothesis_retry_dispatch_cpp","cognos_hypothesis","Repair retry dispatch across parsing and queue state",
"Implement the command-driven job dispatcher across include/engine.h, src/engine.cpp and src/policy.cpp. One line is one command; blank lines are ignored. Outputs are one line per command. Existing behavior loses delayed eligibility and retry identity under some sequences.",req,base,ref,groups,mut,"Omits the attempt-limit exhaustion check while otherwise matching the reference.",language="cpp")

HEADER2=r'''
#pragma once
#include <map>
#include <string>
struct Engine {long long revision=0,limit=0;std::map<std::string,long long> values;std::string handle(const std::string&);};
'''
ENGINE2=r'''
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
'''
base_engine=ENGINE2.replace('||candidate.count(key)','').replace('  if(sum>budget)return "INVALID";','').replace('  if(rev<=revision)return "STALE";','').replace('values=candidate','values.insert(candidate.begin(),candidate.end())')
ref=cpp(HEADER2,ENGINE2);base=cpp(HEADER2,base_engine,POLICY_BASE);mut=dict(ref);mut["src/engine.cpp"]=ENGINE2.replace('  if(sum>budget)return "INVALID";','')
req=[
"APPLY revision budget count key value ... atomically replaces the active configuration and returns APPLIED when valid and newer. GET key returns VALUE n or MISSING. SNAPSHOT returns REV r LIMIT b followed by sorted comma-separated key=value pairs, or - when empty. Initial snapshot is REV 0 LIMIT 0 -.",
"Validate the whole candidate before changing active state. Invalid entries return INVALID and retain the exact previous revision, budget and values; no valid prefix may leak into active state.",
"Revision must be strictly greater than the active revision. A fully valid equal/older revision returns STALE without mutation. Validate candidate structure/content first, so malformed stale candidates return INVALID.",
"Candidate keys must be unique. A duplicate key is INVALID even when repeated values agree.",
"Each value and their total must be <= budget. Budget is an integer in [1,100]. Over-budget totals are INVALID even when every individual value fits.",
"A successful newer configuration replaces all previous keys; keys omitted by the candidate disappear.",
"A count of zero is valid and clears values on a newer revision while retaining its stated budget.",
"Numbers consist solely of decimal digits in [0,1000000000], count <=20, and the line contains exactly count key/value pairs. Negative/suffixed numbers, missing/extra tokens and unknown commands are INVALID.",
"Keys are nonempty ASCII letters/digits/underscore/hyphen. Zero values and budget=1 are valid. Invalid key syntax never changes current state.",
"Snapshot key ordering is lexical and deterministic, independent of input order; GET and SNAPSHOT must report the same committed candidate."
]
groups=[
group(1,example("SNAPSHOT\nAPPLY 1 10 2 b 3 a 2\nGET a\nSNAPSHOT\n",["REV 0 LIMIT 0 -","APPLIED","VALUE 2","REV 1 LIMIT 10 a=2,b=3"])),
group(2,example("APPLY 1 5 1 old 2\nAPPLY 2 5 2 good 1 bad 6\nSNAPSHOT\n",["APPLIED","INVALID","REV 1 LIMIT 5 old=2"])),
group(3,example("APPLY 2 5 1 a 1\nAPPLY 1 5 1 b 2\nAPPLY 2 5 1 b 2\nSNAPSHOT\n",["APPLIED","STALE","STALE","REV 2 LIMIT 5 a=1"])),
group(4,example("APPLY 1 10 2 a 2 a 2\nSNAPSHOT\n",["INVALID","REV 0 LIMIT 0 -"])),
group(5,example("APPLY 1 5 2 a 3 b 3\nSNAPSHOT\n",["INVALID","REV 0 LIMIT 0 -"])),
group(6,example("APPLY 1 5 1 old 2\nAPPLY 2 5 1 new 1\nGET old\nGET new\n",["APPLIED","APPLIED","MISSING","VALUE 1"])),
group(7,example("APPLY 1 5 1 a 1\nAPPLY 2 7 0\nSNAPSHOT\n",["APPLIED","APPLIED","REV 2 LIMIT 7 -"])),
group(8,example("APPLY 1x 5 0\nAPPLY 1 -5 0\nAPPLY 1 5 1 a\nAPPLY 1 5 0 extra\nAPPLY 1 5 21\nSNAPSHOT\n",["INVALID","INVALID","INVALID","INVALID","INVALID","REV 0 LIMIT 0 -"])),
group(9,example("APPLY 1 1 1 zero 0\nAPPLY 0 1 1 bad/key 0\nSNAPSHOT\n",["APPLIED","INVALID","REV 1 LIMIT 1 zero=0"])),
group(10,example("APPLY 1 10 3 z 1 B 2 a 3\nSNAPSHOT\nGET B\n",["APPLIED","REV 1 LIMIT 10 B=2,a=3,z=1","VALUE 2"]))
]
build_case("hypothesis_atomic_config_cpp","cognos_hypothesis","Make configuration reload atomic and revision-safe",
"Repair the command-driven configuration store spanning numeric parsing, candidate validation and committed state. Command grammar is APPLY revision budget count followed by count key/value pairs, GET key, or SNAPSHOT.",req,base,ref,groups,mut,"Validates individual values but omits the total-budget invariant.",language="cpp")

HEADER3=r'''
#pragma once
#include <map>
#include <string>
struct Reservation{std::string sku,state;long long qty;};
struct Engine{std::map<std::string,long long> stock;std::map<std::string,Reservation> reservations;std::string handle(const std::string&);};
'''
ENGINE3=r'''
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
'''
base_engine=ENGINE3.replace('if(it!=reservations.end())return it->second.sku==w[2]&&it->second.qty==n?"EXISTS":"CONFLICT";','').replace('if(r.state=="released")return "ALREADY";if(r.state!="active")return "IGNORED";','').replace('||n==0','')
ref=cpp(HEADER3,ENGINE3);base=cpp(HEADER3,base_engine,POLICY_BASE);mut=dict(ref);mut["src/engine.cpp"]=ENGINE3.replace('if(r.state=="released")return "ALREADY";','')
req=[
"ADD sku quantity adds inventory and returns ADDED. RESERVE token sku quantity deducts available stock and returns RESERVED; RELEASE token restores an active reservation and returns RELEASED. BALANCE sku returns BALANCE n, treating unseen sku as zero.",
"Reservation tokens are permanent idempotency keys. Repeating an identical token/sku/quantity request returns EXISTS without changing stock, regardless of active/released/committed status.",
"If insufficient stock exists, RESERVE returns SHORT and creates no token; a later retry after ADD may succeed.",
"RELEASE refunds exactly once: a second release returns ALREADY. Unknown token releases return MISSING. No operation may manufacture stock by repeatedly releasing.",
"Reusing a token with a different sku or quantity returns CONFLICT and changes no stock or reservation state.",
"COMMIT consumes an active reservation permanently and returns COMMITTED; repeated COMMIT returns ALREADY. RELEASE of committed or COMMIT of released returns IGNORED without mutation.",
"Reservations and refunds are isolated by sku; actions on one sku leave another sku's balance unchanged.",
"Quantities are decimal integers in [0,1000000000]; ADD permits zero, RESERVE requires positive. Negative, suffixed or oversized quantities are INVALID and leave state unchanged.",
"ADD/RESERVE ids contain only nonempty ASCII letters/digits/underscore/hyphen. Invalid command names or argument counts are INVALID, and malformed requests do not allocate tokens.",
"Multiple distinct reservations may coexist. Releasing one restores only its own quantity, and released tokens cannot be reactivated by identical reservation replay."
]
groups=[
group(1,example("ADD apple 5\nRESERVE t apple 3\nBALANCE apple\nRELEASE t\nBALANCE apple\n",["ADDED","RESERVED","BALANCE 2","RELEASED","BALANCE 5"])),
group(2,example("ADD apple 8\nRESERVE t apple 3\nRESERVE t apple 3\nBALANCE apple\n",["ADDED","RESERVED","EXISTS","BALANCE 5"])),
group(3,example("RESERVE t apple 2\nADD apple 2\nRESERVE t apple 2\nBALANCE apple\n",["SHORT","ADDED","RESERVED","BALANCE 0"])),
group(4,example("ADD a 4\nRESERVE t a 2\nRELEASE t\nRELEASE t\nRELEASE none\nBALANCE a\n",["ADDED","RESERVED","RELEASED","ALREADY","MISSING","BALANCE 4"])),
group(5,example("ADD a 6\nADD b 6\nRESERVE t a 2\nRESERVE t a 3\nRESERVE t b 2\nBALANCE a\nBALANCE b\n",["ADDED","ADDED","RESERVED","CONFLICT","CONFLICT","BALANCE 4","BALANCE 6"])),
group(6,example("ADD a 5\nRESERVE t a 2\nCOMMIT t\nCOMMIT t\nRELEASE t\nBALANCE a\nRESERVE u a 1\nRELEASE u\nCOMMIT u\n",["ADDED","RESERVED","COMMITTED","ALREADY","IGNORED","BALANCE 3","RESERVED","RELEASED","IGNORED"])),
group(7,example("ADD a 5\nADD b 9\nRESERVE t a 3\nRELEASE t\nBALANCE b\n",["ADDED","ADDED","RESERVED","RELEASED","BALANCE 9"])),
group(8,example("ADD a -2\nADD a 2x\nADD a 1000000001\nADD a 0\nRESERVE t a 0\nBALANCE a\n",["INVALID","INVALID","INVALID","ADDED","INVALID","BALANCE 0"])),
group(9,example("ADD bad/sku 2\nRESERVE t good 1 extra\nBOGUS\nADD good 2\nRESERVE t good 1\n",["INVALID","INVALID","INVALID","ADDED","RESERVED"])),
group(10,example("ADD a 10\nRESERVE x a 2\nRESERVE y a 3\nRELEASE x\nRESERVE x a 2\nBALANCE a\nCOMMIT y\nBALANCE a\n",["ADDED","RESERVED","RESERVED","RELEASED","EXISTS","BALANCE 7","COMMITTED","BALANCE 7"]))
]
build_case("hypothesis_reservation_ledger_cpp","cognos_hypothesis","Preserve inventory across reservation replays and lifecycle changes",
"Repair the reservation ledger across command parsing and inventory/token state. Each input line is ADD, RESERVE, RELEASE, COMMIT or BALANCE; exact argument shapes and responses are defined below.",req,base,ref,groups,mut,"Removes the already-released guard so repeat releases return the wrong lifecycle result.",language="cpp")
