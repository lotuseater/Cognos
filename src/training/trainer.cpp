#include "training/trainer.h"
#include "core/probability.h"
#include <iostream>
#include <fstream>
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
    for (size_t i = 0; i < a->data.size(); ++i) out->data[i] = a->data[i] + b->data[i];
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
    for (size_t i = 0; i < a->data.size(); ++i) sum += a->data[i] * b->data[i];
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
    for (size_t i = 0; i < a->data.size(); ++i) out->data[i] = std::max(0.0f, a->data[i]);
    out->prev = {a};
    out->backward_op = [a, out]() {
        for (size_t i = 0; i < a->data.size(); ++i) {
            if (a->requires_grad) a->grad[i] += (out->data[i] > 0.0f ? 1.0f : 0.0f) * out->grad[i];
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
        if (pred->requires_grad) pred->grad[0] += 2.0f * diff * out->grad[0];
    };
    return out;
}

void NativeTrainer::load_and_extract_memories(const std::string& filepath) {
    std::cout << "\n[C++23] Loading dataset & extracting advanced memories...\n";
    std::ifstream file(filepath);
    if (!file.is_open()) {
        std::cerr << "Failed to open " << filepath << " (Mocking data instead)\n";
        dataset.add_example("Solve the logic puzzle: All A are B. C is A.", "C is B.");
        dataset.add_example("Tell a fairy tale.", "Once upon a time...");
        return;
    }

    std::string line;
    int id = 0;
    while (std::getline(file, line)) {
        size_t inst_pos = line.find("\"instruction\": \"");
        size_t out_pos = line.find("\"output\": \"");
        
        if (inst_pos != std::string::npos && out_pos != std::string::npos) {
            std::string instr = line.substr(inst_pos + 15, out_pos - inst_pos - 18);
            std::string out = line.substr(out_pos + 11);
            out = out.substr(0, out.find("\"}"));
            
            dataset.add_example(instr, out);
            
            // --- MEMORY EXTRACTION (System 2) ---
            if (out.find("Plan:") != std::string::npos) {
                // Procedural Memory (ACT-R Compilation style)
                kb->assert_fact("procedural: " + out); 
                std::cout << "  -> Extracted Procedural Knowledge: " << out.substr(0, 30) << "...\n";
            } else if (out.find("reasoning") != std::string::npos) {
                // Semantic Fact
                kb->assert_fact("semantic: " + out);
                std::cout << "  -> Extracted Semantic Logic: " << out.substr(0, 30) << "...\n";
            } else {
                // Episodic Transcript (Fairy Tale narrative)
                kb->episodic.record_action("read_story", {{"story", out.substr(0, 20)}}, "parsed", true);
            }
        }
    }
    std::cout << "[C++23] Successfully loaded " << dataset.size() << " examples and extracted memory patterns.\n";
}

void NativeTrainer::init_model() {
    w1 = std::make_shared<Tensor>(std::vector<float>{0.5f, -0.2f, 0.1f, 0.8f}, true);
    b1 = std::make_shared<Tensor>(std::vector<float>{0.0f, 0.0f, 0.0f, 0.0f}, true);
    w2 = std::make_shared<Tensor>(std::vector<float>{0.3f, 0.4f, -0.5f, 0.2f}, true);
    b2 = std::make_shared<Tensor>(std::vector<float>{0.0f}, true);
}

void NativeTrainer::apply_jaynesian_evidence(std::shared_ptr<Tensor> logits, const std::string& logic_constraint) {
    // LLM outputs a probability logit. We convert it using Jaynes' theorem to decibels.
    // e = 10 * log10(P / (1-P))
    // If logic (System 2) proves it's invalid, we add -inf dB evidence.
    
    std::cout << "\n[Jaynesian Probability] Applying strict logical priors to LLM logits...\n";
    float mock_prob = 0.85f; // LLM is 85% sure about a token
    double llm_db = JaynesianConfidence::prob_to_db(mock_prob);
    
    std::cout << "  LLM Output Confidence: " << mock_prob * 100 << "% (" << llm_db << " dB)\n";
    
    if (kb->semantic.has_fact(logic_constraint)) {
        std::cout << "  System 2 Logic Match Found! Evidence Weight: +20 dB\n";
        llm_db = JaynesianConfidence::update_belief(llm_db, 20.0);
    } else {
        std::cout << "  System 2 Logic Rejection! Evidence Weight: -inf dB\n";
        llm_db = JaynesianConfidence::update_belief(llm_db, -std::numeric_limits<double>::infinity());
    }
    
    double final_prob = JaynesianConfidence::db_to_prob(llm_db);
    std::cout << "  Final Jaynesian Probability after Logical Evidence: " << final_prob * 100 << "%\n";
}

void NativeTrainer::train_system1() {
    std::cout << "\n=== Cognos C++23 Native Training Loop (System 1) ===\n";
    init_model();
    
    for (int epoch = 1; epoch <= epochs; ++epoch) {
        double epoch_loss = 0.0;
        
        for (const auto& example : dataset.get_examples()) {
            float input_feature = example.instruction.length() / 100.0f;
            float target_feature = example.output.length() / 100.0f;
            
            auto x = std::make_shared<Tensor>(std::vector<float>{input_feature, input_feature, input_feature, input_feature}, false);
            auto target = std::make_shared<Tensor>(std::vector<float>{target_feature}, false);
            
            // Forward
            auto h_mul = std::make_shared<Tensor>(4, true); 
            for(int i=0; i<4; i++) h_mul->data[i] = w1->data[i] * x->data[i];
            h_mul->prev = {w1, x};
            h_mul->backward_op = [this, x, h_mul]() { 
                for(int i=0; i<4; i++) if(w1->requires_grad) w1->grad[i] += x->data[i] * h_mul->grad[i];
            };
            
            auto h_add = compute_graph.add(h_mul, b1);
            auto hidden = compute_graph.relu(h_add);
            auto out_dot = compute_graph.dot(w2, hidden);
            auto pred = compute_graph.add(out_dot, b2);
            auto loss = compute_graph.mse_loss(pred, target);
            
            // Backward
            w1->zero_grad(); b1->zero_grad(); w2->zero_grad(); b2->zero_grad();
            loss->backward();
            
            // SGD Step
            for(int i=0; i<4; i++) {
                w1->data[i] -= learning_rate * w1->grad[i];
                b1->data[i] -= learning_rate * b1->grad[i];
                w2->data[i] -= learning_rate * w2->grad[i];
            }
            b2->data[0] -= learning_rate * b2->grad[0];
            
            epoch_loss += loss->data[0];
        }
        
        if (epoch % 10 == 0 || epoch == 1) {
            std::cout << "Epoch " << epoch << " | MSE Loss: " << (epoch_loss / dataset.size()) << "\n";
        }
    }
    
    // Apply Jaynesian logic to simulate post-training inference validation
    apply_jaynesian_evidence(nullptr, "semantic: C is B. (Deductive reasoning)");
}

} // namespace cognos
