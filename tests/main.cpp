#include "orchestration/consciousness.h"
#include <iostream>

using namespace cognos;

int main() {
    std::cout << "--- Cognos AI Interface ---\n";
    Consciousness ai;
    
    std::string user_input = "Deploy new neuro-symbolic AI model natively.";
    std::cout << "User: " << user_input << "\n\n";
    
    // The internal debate happens silently
    std::string response = ai.interact(user_input);
    
    std::cout << "\nCognos: " << response << "\n";
    
    return 0;
}
