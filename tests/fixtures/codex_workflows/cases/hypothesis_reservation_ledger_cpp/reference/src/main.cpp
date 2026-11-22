#include "engine.h"
#include <iostream>
int main(){Engine engine;std::string line;while(std::getline(std::cin,line)){if(line.empty())continue;std::cout<<engine.handle(line)<<"\n";}}
