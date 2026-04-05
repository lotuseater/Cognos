#include "training/trainer.h"
#include <iostream>
#include <memory>

using namespace cognos;

int main() {
    std::cout << "========================================================\n";
    std::cout << "   Cognos: Native C++23 Cognitive AI Engine\n";
    std::cout << "   Training & Memory Extraction Protocol\n";
    std::cout << "========================================================\n\n";
    
    // Initialize the centralized Knowledge Base
    auto kb = std::make_shared<KnowledgeBase>();
    
    // Initialize Trainer
    NativeTrainer trainer(kb, 2e-4, 50);
    
    // 1. Read dataset, extract structured memories (Procedural/Semantic/Episodic)
    trainer.load_and_extract_memories("../data/training_data.jsonl");
    
    // 2. Train the C++ Autograd Model on the text features
    trainer.train_system1();
    
    return 0;
}

