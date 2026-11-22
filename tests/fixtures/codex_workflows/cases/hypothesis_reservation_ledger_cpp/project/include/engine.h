#pragma once
#include <map>
#include <string>
struct Reservation{std::string sku,state;long long qty;};
struct Engine{std::map<std::string,long long> stock;std::map<std::string,Reservation> reservations;std::string handle(const std::string&);};
