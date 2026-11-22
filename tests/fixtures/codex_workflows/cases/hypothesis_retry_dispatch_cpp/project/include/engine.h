#pragma once
#include <map>
#include <string>
struct Job {std::string state="pending";long long due=0, attempts=0, limit=0, seq=0;};
struct Engine {std::map<std::string,Job> jobs;long long sequence=0;std::string handle(const std::string&);};
