#pragma once
#include <string>
#include <vector>
#include <iostream>
#include <memory>
#include <functional>
#include <expected>
#include <span>
#include <map>
#include "memory/knowledge_base.h"

namespace cognos {

class Tensor : public std::enable_shared_from_this<Tensor> {
public:
    std::vector<float> data;
    std::vector<float> grad;
    bool requires_grad;
    std::function<void()> backward_op;
    std::vector<std::shared_ptr<Tensor>> prev;

    Tensor(size_t size, bool requires_grad = false);
    Tensor(const std::vector<float>& init_data, bool requires_grad = false);
    void zero_grad();
    void backward();
};

class ComputationGraph {
public:
    std::shared_ptr<Tensor> add(std::shared_ptr<Tensor> a, std::shared_ptr<Tensor> b);
    std::shared_ptr<Tensor> dot(std::shared_ptr<Tensor> a, std::shared_ptr<Tensor> b);
    std::shared_ptr<Tensor> relu(std::shared_ptr<Tensor> a);
    std::shared_ptr<Tensor> mse_loss(std::shared_ptr<Tensor> pred, std::shared_ptr<Tensor> target);
    std::shared_ptr<Tensor> softmax(std::shared_ptr<Tensor> a);
};

struct TrainingExample {
    std::string instruction;
    std::string output;
    int class_id;
};

class Dataset {
    std::vector<TrainingExample> examples;
public:
    void add_example(const std::string& instr, const std::string& out) {
        examples.push_back({instr, out, (int)examples.size()});
    }
    const std::vector<TrainingExample>& get_examples() const { return examples; }
    size_t size() const { return examples.size(); }
};

class NativeTrainer {
    Dataset dataset;
    double learning_rate;
    int epochs;
    ComputationGraph compute_graph;
    std::shared_ptr<KnowledgeBase> kb;

    // Weights for a larger model: 16 input -> 16 hidden -> 32 output classes
    std::shared_ptr<Tensor> w1;
    std::shared_ptr<Tensor> b1;
    std::shared_ptr<Tensor> w2;
    std::shared_ptr<Tensor> b2;

public:
    NativeTrainer(std::shared_ptr<KnowledgeBase> kb_ptr, double lr = 0.05, int epochs = 500) 
        : kb(kb_ptr), learning_rate(lr), epochs(epochs) {}

    void load_and_extract_memories(const std::string& filepath);
    void init_model();
    void train_system1();
    
    std::string generate_response(const std::string& instruction);
    void run_comprehensive_tests();
    void apply_jaynesian_evidence(std::shared_ptr<Tensor> logits, const std::string& logic_constraint);
};

} // namespace cognos
