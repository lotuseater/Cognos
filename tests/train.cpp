#include "training/trainer.h"
#include <iostream>

using namespace cognos;

int main() {
    std::cout << "Starting Cognos Native C++23 LLM Trainer...\n\n";
    
    NativeTrainer trainer(2e-4, 3);
    trainer.load_dataset();
    trainer.train_system1();
    
    return 0;
}
