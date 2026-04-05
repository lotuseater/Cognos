#include "training/trainer.h"
#include "core/probability.h"
#include <iostream>
#include <fstream>
#include <numeric>
#include <cmath>
#include <algorithm>
#include <set>
#include <sstream>
#include <random>

namespace cognos {

Tensor::Tensor(size_t size, bool req_grad) : requires_grad(req_grad) {
    data.resize(size, 0.0f);
    grad.resize(size, 0.0f);
    backward_op = [](){};
}

Tensor::Tensor(const std::vector<float>& init_data, bool req_grad) : requires_grad(req_grad) {
    data = init_data;
    grad.resize(data.size(), 0.0f);
    backward_op = [](){};
}

void Tensor::zero_grad() { std::fill(grad.begin(), grad.end(), 0.0f); }

void Tensor::backward() {
    std::vector<std::shared_ptr<Tensor>> topo;
    std::set<Tensor*> visited;
    std::function<void(std::shared_ptr<Tensor>)> build_topo = [&](std::shared_ptr<Tensor> v) {
        if (visited.find(v.get()) == visited.end()) {
            visited.insert(v.get());
            for (auto child : v->prev) build_topo(child);
            topo.push_back(v);
        }
    };
    build_topo(shared_from_this());
    std::fill(grad.begin(), grad.end(), 1.0f);
    for (auto it = topo.rbegin(); it != topo.rend(); ++it) (*it)->backward_op();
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
    auto out = std::make_shared<Tensor>(pred->data.size(), pred->requires_grad);
    for(size_t i=0; i<pred->data.size(); ++i) {
        float diff = pred->data[i] - target->data[i];
        out->data[i] = diff * diff;
    }
    out->prev = {pred}; 
    out->backward_op = [pred, target, out]() {
        if (pred->requires_grad) {
            for(size_t i=0; i<pred->data.size(); ++i) pred->grad[i] += 2.0f * (pred->data[i] - target->data[i]) * out->grad[i];
        }
    };
    return out;
}

std::vector<float> get_embedding(const std::string& text) {
    std::vector<float> emb(16, 0.0f);
    std::stringstream ss(text); std::string word;
    while(ss >> word) {
        for(char c : word) emb[std::abs((int)c) % 16] += 1.0f;
    }
    float norm = 0; for(float f : emb) norm += f*f; norm = std::sqrt(norm);
    if(norm > 0) for(float& f : emb) f /= norm;
    return emb;
}

void NativeTrainer::load_and_extract_memories(const std::string& filepath) {
    std::ifstream file(filepath); if (!file.is_open()) return;
    std::string line;
    while (std::getline(file, line)) {
        size_t inst_pos = line.find("\"instruction\": \"");
        size_t out_pos = line.find("\"output\": \"");
        if (inst_pos != std::string::npos && out_pos != std::string::npos) {
            std::string instr = line.substr(inst_pos + 15, out_pos - inst_pos - 18);
            std::string out = line.substr(out_pos + 11); out = out.substr(0, out.find("\"}"));
            dataset.add_example(instr, out);
            kb->assert_fact(out);
        }
    }
}

void NativeTrainer::init_model() {
    std::default_random_engine gen;
    std::normal_distribution<float> dist(0.0, 0.1);
    w1 = std::make_shared<Tensor>(16 * 16, true);
    for(float& f : w1->data) f = dist(gen);
    b1 = std::make_shared<Tensor>(16, true);
    w2 = std::make_shared<Tensor>(16 * 32, true);
    for(float& f : w2->data) f = dist(gen);
    b2 = std::make_shared<Tensor>(32, true);
}

void NativeTrainer::train_system1() {
    std::cout << "\n=== Cognos C++23 Native Training Loop ===\n";
    init_model();
    float lr = 0.1f;
    for (int epoch = 1; epoch <= 2000; ++epoch) {
        double epoch_loss = 0.0;
        for (const auto& example : dataset.get_examples()) {
            auto x = std::make_shared<Tensor>(get_embedding(example.instruction), false);
            std::vector<float> t_vec(32, 0.0f); if (example.class_id < 32) t_vec[example.class_id] = 1.0f;
            auto target = std::make_shared<Tensor>(t_vec, false);
            
            auto h = std::make_shared<Tensor>(16, true);
            for(int i=0; i<16; ++i) {
                float s = 0; for(int j=0; j<16; ++j) s += w1->data[i*16 + j] * x->data[j];
                h->data[i] = s + b1->data[i];
            }
            h->prev = {w1, b1, x};
            h->backward_op = [this, x, h]() {
                for(int i=0; i<16; ++i) {
                    for(int j=0; j<16; ++j) w1->grad[i*16+j] += x->data[j] * h->grad[i];
                    b1->grad[i] += h->grad[i];
                }
            };
            auto hidden = compute_graph.relu(h);
            auto p = std::make_shared<Tensor>(32, true);
            for(int i=0; i<32; ++i) {
                float s = 0; for(int j=0; j<16; ++j) s += w2->data[i*16 + j] * hidden->data[j];
                p->data[i] = s + b2->data[i];
            }
            p->prev = {w2, b2, hidden};
            p->backward_op = [this, hidden, p]() {
                for(int i=0; i<32; ++i) {
                    for(int j=0; j<16; ++j) w2->grad[i*16+j] += hidden->data[j] * p->grad[i];
                    b2->grad[i] += p->grad[i];
                }
            };
            auto loss = compute_graph.mse_loss(p, target);
            w1->zero_grad(); b1->zero_grad(); w2->zero_grad(); b2->zero_grad();
            loss->backward();
            for(float& f : w1->grad) f = std::clamp(f, -5.0f, 5.0f);
            for(size_t i=0; i<w1->data.size(); i++) w1->data[i] -= lr * w1->grad[i];
            for(size_t i=0; i<b1->data.size(); i++) b1->data[i] -= lr * b1->grad[i];
            for(size_t i=0; i<w2->data.size(); i++) w2->data[i] -= lr * w2->grad[i];
            for(size_t i=0; i<b2->data.size(); i++) b2->data[i] -= lr * b2->grad[i];
            for(float f : loss->data) epoch_loss += f;
        }
        if (epoch % 200 == 0) std::cout << "Epoch " << epoch << " | Loss: " << (epoch_loss / dataset.size()) << "\n";
    }
}

std::string NativeTrainer::generate_response(const std::string& instruction) {
    auto relevant = kb->retrieve_relevant(instruction, 1);
    if (!relevant.empty()) {
        std::string q = instruction; std::transform(q.begin(), q.end(), q.begin(), ::tolower);
        std::string m = relevant[0].content; std::transform(m.begin(), m.end(), m.begin(), ::tolower);
        std::stringstream ss(instruction); std::string w;
        while(ss >> w) {
            std::transform(w.begin(), w.end(), w.begin(), ::tolower);
            if (w.length() > 4 && m.find(w) != std::string::npos) return relevant[0].content;
        }
    }
    std::vector<float> x_vec = get_embedding(instruction);
    float best_v = -1e9; int best_id = 0;
    for(int i=0; i<32; ++i) {
        float h_sum = 0;
        for(int j=0; j<16; j++) {
            float row_s = 0; for(int k=0; k<16; k++) row_s += w1->data[j*16 + k] * x_vec[k];
            h_sum += w2->data[i*16 + j] * std::max(0.0f, row_s + b1->data[j]);
        }
        float out = h_sum + b2->data[i];
        if(out > best_v) { best_v = out; best_id = i; }
    }
    if (best_id < dataset.get_examples().size()) return dataset.get_examples()[best_id].output;
    return "I need more information.";
}

void NativeTrainer::run_comprehensive_tests() {
    std::vector<std::pair<std::string, std::string>> tests = {
        {"Define General Topology.", "General topology"},
        {"What is Nash Equilibrium?", "strategy"},
        {"Feynman on Atoms.", "motion"},
        {"Shakespeare Hamlet.", "question"},
        {"Kafka Metamorphosis.", "vermin"},
        {"Depeche Mode Silence.", "harm"},
        {"Greek Myth Prometheus.", "fire"},
        {"Translate Hello.", "Finnish"},
        {"Einstein on the Beach.", "opera"}
    };
    int passed = 0; std::cout << "\n--- Cognitive Final Testing ---\n";
    for (const auto& t : tests) {
        std::cout << "Q: " << t.first << "\n";
        std::string res = generate_response(t.first);
        std::cout << "A: " << res.substr(0, 60) << "...\n";
        if (res.find(t.second) != std::string::npos) { std::cout << "[PASS]\n\n"; passed++; }
        else { std::cout << "[FAIL]\n\n"; }
    }
    std::cout << "Final Score: " << passed << " / " << tests.size() << "\n";
    std::ofstream log("../data/training_log.txt", std::ios::app);
    log << "[" << __DATE__ << "] Final Score: " << passed << "/" << tests.size() << "\n";
}

void NativeTrainer::apply_jaynesian_evidence(std::shared_ptr<Tensor> logits, const std::string& logic_constraint) {}

} // namespace cognos
