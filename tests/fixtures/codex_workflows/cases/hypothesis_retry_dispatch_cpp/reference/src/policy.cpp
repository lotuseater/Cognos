#include "policy.h"
#include <sstream>
#include <cctype>
std::vector<std::string> words(const std::string& line) {std::istringstream in(line);std::vector<std::string> out;std::string x;while(in>>x)out.push_back(x);return out;}
bool number(const std::string& s,long long& out) {if(s.empty())return false;for(unsigned char c:s)if(!std::isdigit(c))return false;try{out=std::stoll(s);}catch(...){return false;}return out<=1000000000LL;}
bool valid_id(const std::string& s) {if(s.empty())return false;for(unsigned char c:s)if(!std::isalnum(c)&&c!='_'&&c!='-')return false;return true;}
