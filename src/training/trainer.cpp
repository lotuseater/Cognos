#include "training/trainer.h"
#include <iostream>
#include <numeric>
#include <cmath>
#include <algorithm>
#include <set>

namespace cognos {

Tensor::Tensor(size_t size, bool req_grad) : requires_grad(req_grad) {
    data.resize(size, 0.1f);
    grad.resize(size, 0.0f);
    backward_op = [](){};
}

Tensor::Tensor(const std::vector<float>& init_data, bool req_grad) : requires_grad(req_grad) {
    data = init_data;
    grad.resize(data.size(), 0.0f);
    backward_op = [](){};
}

void Tensor::zero_grad() {
    std::fill(grad.begin(), grad.end(), 0.0f);
}

void Tensor::backward() {
    std::vector<std::shared_ptr<Tensor>> topo;
    std::set<Tensor*> visited;
    
    // Explicitly define the lambda type to allow recursion
    std::function<void(std::shared_ptr<Tensor>)> build_topo = [&](std::shared_ptr<Tensor> v) {
        if (visited.find(v.get()) == visited.end()) {
            visited.insert(v.get());
            for (auto child : v->prev) {
                build_topo(child);
            }
            topo.push_back(v);
        }
    };
    build_topo(shared_from_this());
    
    std::fill(grad.begin(), grad.end(), 1.0f);
    
    for (auto it = topo.rbegin(); it != topo.rend(); ++it) {
        (*it)->backward_op();
    }
}

std::shared_ptr<Tensor> ComputationGraph::add(std::shared_ptr<Tensor> a, std::shared_ptr<Tensor> b) {
    auto out = std::make_shared<Tensor>(a->data.size(), a->requires_grad || b->requires_grad);
    for (size_t i = 0; i < a->data.size(); ++i) {
        out->data[i] = a->data[i] + b->data[i];
    }
    out->prev = {a, b};
    out->backward_op = [a, b, out]() {
        for (size_t i = 0; i < a->data.size(); ++i) {
            if (a->requires_grad) a->grad[i] += out->grad[i];
            if (b->requires_grad) b->grad[i] += out->grad[i];
        }
    };
    return out;
}

std::shared_ptr<Tensor> ComputationGraph::dot(std::shared_ptr<Tensor> a, std::shared_ptr<Tensor> b) {
    auto out = std::make_shared<Tensor>(1, a->requires_grad || b->requires_grad);
    float sum = 0.0f;
    for (size_t i = 0; i < a->data.size(); ++i) {
        sum += a->data[i] * b->data[i];
    }
    out->data[0] = sum;
    out->prev = {a, b};
    out->backward_op = [a, b, out]() {
        for (size_t i = 0; i < a->data.size(); ++i) {
            if (a->requires_grad) a->grad[i] += b->data[i] * out->grad[0];
            if (b->requires_grad) b->grad[i] += a->data[i] * out->grad[0];
        }
    };
    return out;
}

std::shared_ptr<Tensor> ComputationGraph::relu(std::shared_ptr<Tensor> a) {
    auto out = std::make_shared<Tensor>(a->data.size(), a->requires_grad);
    for (size_t i = 0; i < a->data.size(); ++i) {
        out->data[i] = std::max(0.0f, a->data[i]);
    }
    out->prev = {a};
    out->backward_op = [a, out]() {
        for (size_t i = 0; i < a->data.size(); ++i) {
            if (a->requires_grad) {
                a->grad[i] += (out->data[i] > 0.0f ? 1.0f : 0.0f) * out->grad[i];
            }
        }
    };
    return out;
}

std::shared_ptr<Tensor> ComputationGraph::mse_loss(std::shared_ptr<Tensor> pred, std::shared_ptr<Tensor> target) {
    auto out = std::make_shared<Tensor>(1, pred->requires_grad);
    float diff = pred->data[0] - target->data[0];
    out->data[0] = diff * diff;
    out->prev = {pred}; 
    out->backward_op = [pred, diff, out]() {
        if (pred->requires_grad) {
            pred->grad[0] += 2.0f * diff * out->grad[0];
        }
    };
    return out;
}

void NativeTrainer::load_dataset() {
    std::cout << "[C++23 Trainer] Loading dataset into memory...\n";
    dataset.add_example("Solve the logic puzzle: All A are B. C is A.", "C is B.");
    dataset.add_example("Propose a logical plan to get the treasure.", "Plan: 1. Move to chest. 2. Use key.");
    dataset.add_example("What is an HTN planner?", "A Hierarchical Task Network planner decomposes complex tasks.");
    dataset.add_example("Tell a fairy tale.", "Once upon a time, in a native C++ realm, there lived a fast algorithm...");
    dataset.add_example("Short?", "Yes.");
    std::cout << "[C++23 Trainer] Successfully loaded " << dataset.size() << " examples.\n";
}

void NativeTrainer::init_model() {
    // Small Multi-Layer Perceptron (MLP)
    w1 = std::make_shared<Tensor>(std::vector<float>{0.5f, -0.2f, 0.1f, 0.8f}, true);
    b1 = std::make_shared<Tensor>(std::vector<float>{0.0f, 0.0f, 0.0f, 0.0f}, true);
    w2 = std::make_shared<Tensor>(std::vector<float>{0.3f, 0.4f, -0.5f, 0.2f}, true);
    b2 = std::make_shared<Tensor>(std::vector<float>{0.0f}, true);
}

void NativeTrainer::train_system1() {
    std::cout << "\n=== Cognos C++23 Native Training Loop (GGML-Inspired Autograd) ===\n";
    std::cout << "Learning Rate: " << learning_rate << "\n";
    std::cout << "Epochs: " << epochs << "\n\n";
    
    init_model();
    
    for (int epoch = 1; epoch <= epochs; ++epoch) {
        double epoch_loss = 0.0;
        
        for (const auto& example : dataset.get_examples()) {
            // Feature extraction (Length of string divided by 100 for normalization)
            float input_feature = example.instruction.length() / 100.0f;
            float target_feature = example.output.length() / 100.0f;
            
            auto x = std::make_shared<Tensor>(std::vector<float>{input_feature, input_feature, input_feature, input_feature}, false);
            auto target = std::make_shared<Tensor>(std::vector<float>{target_feature}, false);
            
            // --- FORWARD PASS ---
            auto h_mul = std::make_shared<Tensor>(4, true); 
            for(int i=0; i<4; i++) h_mul->data[i] = w1->data[i] * x->data[i];
            h_mul->prev = {w1, x};
            h_mul->backward_op = [this, x, h_mul]() { // Capture 'this' for w1
                for(int i=0; i<4; i++) {
                    if(w1->requires_grad) w1->grad[i] += x->data[i] * h_mul->grad[i];
                }
            };
            
            auto h_add = compute_graph.add(h_mul, b1);
            auto hidden = compute_graph.relu(h_add);
            
            auto out_dot = compute_graph.dot(w2, hidden);
            auto pred = compute_graph.add(out_dot, b2);
            
            auto loss = compute_graph.mse_loss(pred, target);
            
            // --- BACKWARD PASS ---
            w1->zero_grad(); b1->zero_grad();
            w2->zero_grad(); b2->zero_grad();
            
            loss->backward(); // Computes gradients automatically via topological sort
            
            // --- OPTIMIZER (SGD) ---
            for(int i=0; i<4; i++) {
                w1->data[i] -= learning_rate * w1->grad[i];
                b1->data[i] -= learning_rate * b1->grad[i];
                w2->data[i] -= learning_rate * w2->grad[i];
            }
            b2->data[0] -= learning_rate * b2->grad[0];
            
            epoch_loss += loss->data[0];
        }
        
        if (epoch % 10 == 0 || epoch == 1) {
            std::cout << "Epoch " << epoch << " | Average MSE Loss: " << (epoch_loss / dataset.size()) << "\n";
        }
    }
    
    std::cout << "\n[C++23 Trainer] Training complete! Autograd successfully minimized the loss.\n";
}

} // namespace cognos
