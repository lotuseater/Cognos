#include "orchestration/consciousness.h"
#include <iostream>
#include <sstream>

namespace cognos {

Consciousness::Consciousness() {
    subconscious = std::make_unique<TeamOrchestrator>();
}

std::string Consciousness::interact(const std::string& user_prompt) {
    std::cout << "Cognos: [Internal Subconscious Thinking...]\n";
    
    // Redirect internal debate to a string stream (silent to the user)
    std::streambuf* old_cout = std::cout.rdbuf();
    std::ostringstream internal_dialogue;
    std::cout.rdbuf(internal_dialogue.rdbuf());

    // Run the internal multi-agent reflection, checking, and correcting loop
    std::string internal_result = subconscious->run_mission_silent(user_prompt);

    // Restore standard output so the AI can speak to the user
    std::cout.rdbuf(old_cout);

    // The single consciousness presents the final distilled response
    if (internal_result == "TASK_COMPLETE") {
        return "I have successfully analyzed, validated, and executed your request.";
    } else {
        return "I encountered a logical contradiction while evaluating my own plan, and I've halted to remain safe.";
    }
}

} // namespace cognos
