#pragma once
#include <string>
#include <vector>
#include <iostream>

namespace cognos {

struct TrainingExample {
    std::string instruction;
    std::string output;
};

class Dataset {
    std::vector<TrainingExample> examples;
public:
    void add_example(const std::string& instr, const std::string& out) {
        examples.push_back({instr, out});
    }
    const std::vector<TrainingExample>& get_examples() const { return examples; }
    size_t size() const { return examples.size(); }
};

class NativeTrainer {
    Dataset dataset;
    double learning_rate;
    int epochs;

public:
    NativeTrainer(double lr = 2e-4, int epochs = 3) 
        : learning_rate(lr), epochs(epochs) {}

    void load_dataset();
    void train_system1();
};

} // namespace cognos
