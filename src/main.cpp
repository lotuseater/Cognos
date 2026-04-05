#include "orchestration/consciousness.h"
#include "vision/visual_processor.h"
#include "memory/knowledge_base.h"
#include <iostream>
#include <string>
#include <memory>

using namespace cognos;

int main() {
    std::cout << "=======================================================\n";
    std::cout << "     Cognos v1.0 - Interactive Cognitive AI Terminal     \n";
    std::cout << "=======================================================\n\n";

    // 1. Initialize Global State
    auto kb = std::make_shared<KnowledgeBase>();
    ScreenAnalyzer vision;

    // 2. Pre-load Semantic/Procedural Rules into Long-Term Memory
    kb->assert_fact("semantic: You are Cognos, a high-speed C++23 neuro-symbolic AI.");
    kb->assert_fact("procedural: To click a button, move the mouse to its X, Y coordinates and send a click event.");
    kb->assert_fact("semantic: Red zones usually indicate alerts or destructive actions (close, delete).");
    kb->assert_fact("semantic: Blue zones are often informational or primary actions.");

    std::cout << "[System] Knowledge Base Initialized with core rules.\n";

    // 3. Interactive Loop
    std::string user_input;
    while (true) {
        std::cout << "\nCognos> ";
        if (!std::getline(std::cin, user_input) || user_input == "exit" || user_input == "quit") {
            break;
        }

        if (user_input.empty()) continue;

        // Simulated "Look" command to trigger Vision processing
        if (user_input == "look") {
            std::cout << "[System] Capturing screen...\n";
            ImageBuffer screen(1920, 1080);
            screen.simulate_screen_capture(); 
            
            vision.analyze_screen(screen);
            
            // Encode what it saw into Working/Episodic Memory for the next question
            int detected_elements = 0;
            for (const auto& zone : vision.get_zones()) {
                if (zone.edge_density > 0.05f) { // Significant visual element
                    std::string observation = "visual_observation: Detected [" + zone.label + 
                                              "] at (" + std::to_string(zone.x) + "," + std::to_string(zone.y) + 
                                              "). Avg Color RGB: " + std::to_string(zone.avg_rgb[0]) + "," + 
                                              std::to_string(zone.avg_rgb[1]) + "," + std::to_string(zone.avg_rgb[2]);
                    kb->assert_fact(observation);
                    detected_elements++;
                }
            }
            std::cout << "[Cognos] I have scanned the screen and committed " << detected_elements << " visual elements to Working Memory.\n";
            continue;
        }

        // --- Processing User Input ---
        std::cout << "[Cognos] Thinking...\n";
        
        // 1. Retrieval Phase (RAG from Knowledge Base)
        auto relevant_mems = kb->retrieve_relevant(user_input, 3);
        std::string context = "";
        
        if (!relevant_mems.empty()) {
            std::cout << "  -> [Memory Recall]: Found " << relevant_mems.size() << " related facts/experiences.\n";
            for (const auto& mem : relevant_mems) {
                context += mem.content + "\n";
            }
        }

        // 2. Synthesize Response (Simulating LLM + Logic Bridge)
        // In a full production build, this is where the C++ NativeTrainer's forward pass runs over the context.
        std::string response;

        if (user_input.find("who are you") != std::string::npos) {
            response = "I am Cognos, a high-speed C++23 neuro-symbolic AI.";
        } 
        else if (user_input.find("button") != std::string::npos && context.find("visual_observation") != std::string::npos) {
            // Combining semantic rules with live visual episodic memory
            if (context.find("Red") != std::string::npos || context.find("0.784") != std::string::npos) {
                 response = "I see a red button on the screen. Based on my semantic rules, this is likely an alert or close button. To interact with it, I should move the mouse to its coordinates and click.";
            } else {
                 response = "I see a button, but it is not red. I can interact with it by moving my cursor to its bounds.";
            }
        }
        else if (!context.empty()) {
            response = "Based on my memory:\n" + context;
        } 
        else {
            response = "I don't have enough context in my Knowledge Base to answer that accurately. Try asking me to 'look' at the screen first.";
        }

        std::cout << "\n" << response << "\n";
        
        // 3. Episodic Consolidation (Learning from the interaction)
        MemoryNode ep_node;
        ep_node.id = "chat_ep_" + std::to_string(kb->retrieve_semantic().size());
        ep_node.type = "episodic";
        ep_node.content = "User: " + user_input + " | AI: " + response;
        ep_node.confidence_db = 10.0;
        ep_node.use_count = 1;
        kb->add_node(ep_node);
    }
    
    std::cout << "[System] Shutting down Cognos...\n";
    return 0;
}
