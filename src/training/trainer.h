#pragma once
#include <string>
#include <vector>
#include <iostream>
#include <memory>
#include <expected> // C++23 feature for error handling
#include <span>

namespace cognos {

// ---------------------------------------------------------
// C++23 Native Tensor Engine (Inspired by GGML, improved with modern C++)
// ---------------------------------------------------------

enum class OpType { ADD, MUL_MAT, RELU, RMS_NORM, CROSS_ENTROPY_LOSS };

// A high-level, RAII-compliant Tensor class.
// In ggml, this is a raw C struct (ggml_tensor) requiring manual memory arenas.
class Tensor {
    std::vector<int64_t> shape;
    std::vector<float> data; // simplified to f32 for prototype
    bool requires_grad;
    
public:
    Tensor(std::vector<int64_t> shape, bool requires_grad = false);
    
    // C++23: std::span for safe, contiguous memory viewing
    std::span<float> get_data() { return data; }
    const std::vector<int64_t>& get_shape() const { return shape; }
    bool is_trainable() const { return requires_grad; }
};

// A modern Computation Graph builder.
// Wraps the complex ggml_cgraph C API into a safe, object-oriented builder.
class ComputationGraph {
    std::vector<std::shared_ptr<Tensor>> nodes;
public:
    std::shared_ptr<Tensor> add(std::shared_ptr<Tensor> a, std::shared_ptr<Tensor> b);
    std::shared_ptr<Tensor> mul_mat(std::shared_ptr<Tensor> w, std::shared_ptr<Tensor> x);
    
    // C++23 std::expected replaces error codes/nullptrs used in ggml
    std::expected<void, std::string> forward();
    std::expected<void, std::string> backward(std::shared_ptr<Tensor> loss_node);
};

// ---------------------------------------------------------
// Trainer Architecture
// ---------------------------------------------------------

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
    ComputationGraph compute_graph;

public:
    NativeTrainer(double lr = 2e-4, int epochs = 3) 
        : learning_rate(lr), epochs(epochs) {}

    void load_dataset();
    void train_system1();
};

} // namespace cognos
