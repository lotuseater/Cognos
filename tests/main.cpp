#include "orchestration/consciousness.h"

#include <iostream>

using namespace cognos;

int main() {
    std::cout << "--- Cognos Orchestration Demo ---\n";
    Consciousness ai;

    const std::string user_input = "Deploy new neuro-symbolic AI model natively.";
    std::cout << "User: " << user_input << "\n\n";

    const std::string response = ai.interact(user_input);
    std::cout << "Cognos: " << response << "\n";
    return 0;
}
