#pragma once
#include <string>
#include <vector>
#include <iostream>
#include <memory>
#include <functional>
#include <span>
#include <map>
#include <random>
#include <regex>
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
};

struct TrainingExample {
    std::string instruction;
    std::string output;
    std::vector<float> visual_features; // Added support for raw features
};

class Dataset {
    std::vector<TrainingExample> examples;
public:
    void add_example(const std::string& instr, const std::string& out, const std::vector<float>& features = {}) {
        examples.push_back({instr, out, features});
    }
    void clear() { examples.clear(); }
    const std::vector<TrainingExample>& get_examples() const { return examples; }
    size_t size() const { return examples.size(); }
};

class NativeTrainer {
    Dataset dataset;
    double learning_rate;
    int epochs;
    ComputationGraph compute_graph;
    std::shared_ptr<KnowledgeBase> kb;

    std::shared_ptr<Tensor> w1;
    std::shared_ptr<Tensor> b1;
    std::shared_ptr<Tensor> w2;
    std::shared_ptr<Tensor> b2;
    std::shared_ptr<Tensor> w3;
    std::shared_ptr<Tensor> b3;
    std::shared_ptr<Tensor> w_vision; // Dedicated vision projection matrix

public:
    NativeTrainer(std::shared_ptr<KnowledgeBase> kb_ptr, double lr = 0.01, int epochs = 1)
        : kb(kb_ptr), learning_rate(lr), epochs(epochs) {}

    void load_and_extract_memories(const std::string& filepath);
    void init_model();
    void train_system1();
    void save_weights(const std::string& path);
    bool load_weights(const std::string& path);

    std::string generate_response(const std::string& instruction);
    void run_comprehensive_tests();
    void apply_jaynesian_evidence(std::shared_ptr<Tensor> logits, const std::string& logic_constraint);   
};

} // namespace cognos
